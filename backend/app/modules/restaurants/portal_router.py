"""FastAPI routers for the separated Restaurant Owner & Kitchen Handler portals.

Security invariants:
- `HANDLER` endpoints use dedicated non-financial Pydantic schemas (NO prices, totals,
  sales, turnover, food costs, commissions, profit margins, or settlement data).
- All `/owner/*` endpoints require `require_restaurant_owner` (`HANDLER` -> 403).
- Public registration remains CUSTOMER-only; only `OWNER` can create `HANDLER` accounts.
- QR codes and 6-char alphanumeric keys are generated exclusively by the backend,
  deleted on order delivery or cancellation, and eligible for re-allocation.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field

from app.core.authorization import (
    require_account_type,
    require_restaurant_membership,
    require_restaurant_owner,
)
from app.core.cache import invalidate_restaurant_cache, invalidate_user_cache
from app.core.permissions import AccountType, RestaurantMembershipRole
from app.core.security import AuthenticatedUser, hash_password
from app.database.db import get_connection
from app.modules.delivery_partners.assignment_service import (
    complete_order_delivery,
    confirm_order_pickup,
    rebalance_ready_orders_waitlist,
)
from app.modules.delivery_partners.location_hub import location_hub
from app.modules.restaurants.inventory_service import (
    adjust_menu_item_stock,
    compute_effective_availability,
    finalize_stock_on_partner_pickup,
    record_morning_opening_stock,
    set_manual_dish_availability,
)
from app.modules.restaurants.nutrition_agent import (
    IngredientInput,
    NutritionAnalysisResult,
    analyze_dish_ingredients,
    derive_dietary_tags_for_existing_dish,
)
from app.modules.restaurants.portal_service import (
    IST,
    MAX_EARLY_CLAIMS_PER_DAY,
    compute_order_financials,
    ensure_business_day,
    get_ist_business_date,
    record_order_delivered,
    settle_cached_payments,
    sweep_due_eod_settlements,
)
from app.modules.restaurants.qr import (
    allocate_qr_for_order,
    lookup_order_by_qr_key,
    verify_pickup_qr_scan,
)

router = APIRouter(prefix="/restaurant", tags=["restaurant-portal"])


# ---------------------------------------------------------------------------
# Strict Non-Financial Handler Schemas
# ---------------------------------------------------------------------------

class HandlerOrderItemResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    menu_item_id: str
    name: str
    quantity: int
    is_veg: bool
    has_allergen_warning: bool = False
    matched_allergens: list[str] = []
    allergen_note: str = ""


class QrLabelResponse(BaseModel):
    qr_key: str
    qr_payload: str
    qr_svg: str
    label_pasted: bool
    generated_at: str


class HandlerOrderResponse(BaseModel):
    """Zero financial fields by design (no price, total, turnover, commission, or margin)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    restaurant_id: str
    status: str
    placed_at: str
    updated_at: str
    packed_at: str | None = None
    ready_at: str | None = None
    picked_up_at: str | None = None
    delivered_at: str | None = None
    customer_first_name: str
    drop_area: str
    cooking_instructions: str
    opt_out_cutlery: bool
    has_any_allergen_alert: bool
    items: list[HandlerOrderItemResponse]
    handled_by_user_id: str | None = None
    handled_by_name: str | None = None
    handled_by_role: str | None = None
    assigned_partner_name: str | None = None
    partner_notified: bool = False
    qr_key: str | None = None
    qr_label_pasted: bool = False
    qr_deleted: bool = False


class HandlerMenuItemResponse(BaseModel):
    """Menu stock & dietary view for handlers — deliberately omits price and food cost."""

    model_config = ConfigDict(extra="forbid")

    id: str
    category: str
    name: str
    is_veg: bool
    is_bestseller: bool
    spice_level: str
    calories: int = 0
    protein_g: int = 0
    carbs_g: int = 0
    fat_g: int = 0
    fiber_g: int = 0
    dietary_tags: list[str] = []
    allergens: list[str]
    is_available: bool
    stock_quantity: int = 0
    reserved_quantity: int = 0
    opening_stock_quantity: int = 0
    picked_up_count: int = 0
    manual_out_of_stock: bool = False
    last_stocked_at: str | None = None


class HandlerOverviewResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    restaurant_id: str
    restaurant_name: str
    station_label: str
    is_open: bool
    prep_sla_mins: int
    counts: dict[str, int]
    morning_stock_recorded: bool = False
    out_of_stock_dishes: int = 0
    low_stock_dishes: int = 0


class MenuStockSummaryResponse(BaseModel):
    """Strictly non-financial daily stock summary accessible to both OWNER and HANDLER."""

    model_config = ConfigDict(extra="forbid")

    business_date: str
    is_open: bool
    morning_stock_recorded: bool
    morning_stock_recorded_at: str | None = None
    morning_stock_by_name: str | None = None
    total_dishes: int
    in_stock_dishes: int
    low_stock_dishes: int
    out_of_stock_dishes: int
    total_available_servings: int
    total_reserved_servings: int


class MorningStockItemEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    menu_item_id: str
    stock_quantity: int = Field(ge=0, le=5000)
    manual_out_of_stock: bool = False


class MorningOpeningStockRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[MorningStockItemEntry] = Field(min_length=1, max_length=250)
    open_kitchen: bool = False


class AdjustDishStockRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: str = Field(default="ADD", pattern="^(ADD|SET)$")
    quantity: int = Field(ge=0, le=5000)
    clear_manual_out_of_stock: bool = True


class OperationalStatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str = Field(pattern="^(PREPARING|PACKED|ORDER_READY)$")


class GenerateQrLabelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mark_pasted: bool = False


class QrScanLookupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    qr_key: str = Field(min_length=1, max_length=32)


class MatchedQrOrderResponse(BaseModel):
    """Non-financial order details fetched from DB when a 6-character QR code is scanned."""

    model_config = ConfigDict(extra="forbid")

    qr_key: str
    order_id: str
    restaurant_id: str
    restaurant_name: str
    pickup_locality: str
    drop_area: str
    status: str
    cooking_instructions: str
    opt_out_cutlery: bool
    has_any_allergen_alert: bool
    items: list[HandlerOrderItemResponse]


class VerifyPickupQrRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scanned_value: str = Field(min_length=1, max_length=120)


class ToggleAvailabilityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_available: bool
    restock_quantity: int | None = Field(default=None, ge=1, le=5000)


class OperationalActionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_id: str
    status: str
    qr_key: str | None = None
    qr_deleted: bool = False
    partner_notified: bool = False
    message: str


# ---------------------------------------------------------------------------
# Owner-Only Financial, Analytics & Staff Schemas
# ---------------------------------------------------------------------------

class OwnerOrderItemResponse(BaseModel):
    menu_item_id: str
    name: str
    quantity: int
    unit_price: int
    line_total: int
    is_veg: bool
    has_allergen_warning: bool = False
    matched_allergens: list[str] = []
    allergen_note: str = ""


class OwnerOrderResponse(BaseModel):
    id: str
    restaurant_id: str
    status: str
    placed_at: str
    updated_at: str
    packed_at: str | None = None
    ready_at: str | None = None
    picked_up_at: str | None = None
    delivered_at: str | None = None
    customer_name: str
    drop_area: str
    cooking_instructions: str
    opt_out_cutlery: bool
    has_any_allergen_alert: bool
    items: list[OwnerOrderItemResponse]
    handled_by_user_id: str | None = None
    handled_by_name: str | None = None
    handled_by_role: str | None = None
    assigned_partner_name: str | None = None
    partner_notified: bool = False
    qr_key: str | None = None
    qr_label_pasted: bool = False
    qr_deleted: bool = False
    gross_amount: int
    commission_amount: int
    food_cost_amount: int
    net_amount: int
    profit_amount: int
    profit_margin_pct: float
    settlement_status: str


class CreateHandlerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=5, max_length=255)
    phone: str = Field(default="", max_length=32)
    password: str = Field(min_length=6, max_length=128)
    station_label: str = Field(default="Hot Kitchen Line", min_length=2, max_length=80)


class UpdateHandlerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_active: bool | None = None
    station_label: str | None = Field(default=None, min_length=2, max_length=80)


class KitchenStatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_open: bool


class AnalyzeDishNutritionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(default="New Dish", max_length=120)
    ingredients: list[IngredientInput] = Field(min_length=1, max_length=40)
    prefer_online: bool = False


class OwnerMenuItemCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str = Field(min_length=2, max_length=80)
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=400)
    price: int = Field(ge=10, le=10000)
    food_cost_pct: int = Field(default=35, ge=5, le=90)
    is_veg: bool | None = None
    is_bestseller: bool = False
    spice_level: str = Field(default="MEDIUM", pattern="^(MILD|MEDIUM|SPICY)$")
    initial_stock_quantity: int = Field(default=25, ge=0, le=5000)
    ingredients: list[IngredientInput] = Field(default_factory=list, max_length=40)


class OwnerMenuItemUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=120)
    category: str | None = Field(default=None, min_length=2, max_length=80)
    description: str | None = Field(default=None, max_length=400)
    price: int | None = Field(default=None, ge=10, le=10000)
    food_cost_pct: int | None = Field(default=None, ge=5, le=90)
    spice_level: str | None = Field(default=None, pattern="^(MILD|MEDIUM|SPICY)$")
    is_available: bool | None = None
    is_bestseller: bool | None = None
    stock_quantity: int | None = Field(default=None, ge=0, le=5000)
    ingredients: list[IngredientInput] | None = Field(default=None, max_length=40)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _fetch_order_context(conn, restaurant_id: str, order_id: str):
    return conn.execute(
        """
        SELECT o.*,
               u.full_name AS customer_full_name,
               hu.full_name AS handled_by_name,
               hm.membership_role AS handled_by_role,
               dp.display_name AS assigned_partner_name,
               qr.qr_key AS active_qr_key,
               qr.label_pasted AS qr_label_pasted,
               (SELECT COUNT(*) FROM delivery_partner_notifications dpn
                WHERE dpn.order_id = o.id) AS notified_count
        FROM orders o
        JOIN users u ON u.id = o.user_id
        LEFT JOIN users hu ON hu.id = o.handled_by_user_id
        LEFT JOIN restaurant_memberships hm
               ON hm.user_id = o.handled_by_user_id AND hm.restaurant_id = o.restaurant_id
        LEFT JOIN delivery_partner_directory dp ON dp.id = o.assigned_partner_id
        LEFT JOIN pickup_qr_keys qr ON qr.order_id = o.id
        WHERE o.restaurant_id = ? AND o.id = ?
        """,
        (restaurant_id, order_id),
    ).fetchone()


def _serialize_handler_order(row) -> HandlerOrderResponse:
    raw_items = json.loads(row["items_snapshot_json"])
    items = [
        HandlerOrderItemResponse(
            menu_item_id=str(it.get("menu_item_id", "")),
            name=str(it.get("name", "")),
            quantity=int(it.get("quantity", 1)),
            is_veg=bool(it.get("is_veg", True)),
            has_allergen_warning=bool(it.get("has_allergen_warning", False)),
            matched_allergens=list(it.get("matched_allergens", [])),
            allergen_note=str(it.get("allergen_note", "")),
        )
        for it in raw_items
    ]
    addr = json.loads(row["address_snapshot_json"])
    first_name = (str(row["customer_full_name"]).strip() or "Customer").split()[0]
    has_alert = any(i.has_allergen_warning or bool(i.allergen_note.strip()) for i in items)
    return HandlerOrderResponse(
        id=row["id"],
        restaurant_id=row["restaurant_id"],
        status=row["status"],
        placed_at=row["placed_at"],
        updated_at=row["updated_at"],
        packed_at=row["packed_at"],
        ready_at=row["ready_at"],
        picked_up_at=row["picked_up_at"],
        delivered_at=row["delivered_at"],
        customer_first_name=first_name,
        drop_area=str(addr.get("area", "Nearby")),
        cooking_instructions=str(row["cooking_instructions"] or ""),
        opt_out_cutlery=bool(row["opt_out_cutlery"]),
        has_any_allergen_alert=has_alert,
        items=items,
        handled_by_user_id=row["handled_by_user_id"],
        handled_by_name=row["handled_by_name"],
        handled_by_role=row["handled_by_role"],
        assigned_partner_name=row["assigned_partner_name"],
        partner_notified=int(row["notified_count"] or 0) > 0,
        qr_key=row["active_qr_key"],
        qr_label_pasted=bool(row["qr_label_pasted"]) if row["active_qr_key"] else False,
        qr_deleted=row["status"] in ("DELIVERED", "CANCELLED") and row["active_qr_key"] is None,
    )


def _serialize_owner_order(conn, row) -> OwnerOrderResponse:
    raw_items = json.loads(row["items_snapshot_json"])
    items = [
        OwnerOrderItemResponse(
            menu_item_id=str(it.get("menu_item_id", "")),
            name=str(it.get("name", "")),
            quantity=int(it.get("quantity", 1)),
            unit_price=int(it.get("unit_price", 0)),
            line_total=int(it.get("line_total", int(it.get("unit_price", 0)) * int(it.get("quantity", 1)))),
            is_veg=bool(it.get("is_veg", True)),
            has_allergen_warning=bool(it.get("has_allergen_warning", False)),
            matched_allergens=list(it.get("matched_allergens", [])),
            allergen_note=str(it.get("allergen_note", "")),
        )
        for it in raw_items
    ]
    addr = json.loads(row["address_snapshot_json"])
    has_alert = any(i.has_allergen_warning or bool(i.allergen_note.strip()) for i in items)
    cache_row = conn.execute(
        "SELECT * FROM restaurant_payment_cache WHERE order_id = ?", (row["id"],)
    ).fetchone()
    if cache_row is not None:
        gross = int(cache_row["gross_amount"])
        comm = int(cache_row["commission_amount"])
        food_cost = int(cache_row["food_cost_amount"])
        net = int(cache_row["net_amount"])
        profit = int(cache_row["profit_amount"])
        margin = round((profit / gross) * 100, 1) if gross > 0 else 0.0
        settlement_status = str(cache_row["status"])
    else:
        fin = compute_order_financials(conn, row)
        gross = int(fin["gross_amount"])
        comm = int(fin["commission_amount"])
        food_cost = int(fin["food_cost_amount"])
        net = int(fin["net_amount"])
        profit = int(fin["profit_amount"])
        margin = float(fin["profit_margin_pct"])
        settlement_status = str(row["settlement_status"] or "PENDING")

    return OwnerOrderResponse(
        id=row["id"],
        restaurant_id=row["restaurant_id"],
        status=row["status"],
        placed_at=row["placed_at"],
        updated_at=row["updated_at"],
        packed_at=row["packed_at"],
        ready_at=row["ready_at"],
        picked_up_at=row["picked_up_at"],
        delivered_at=row["delivered_at"],
        customer_name=str(row["customer_full_name"] or "Customer"),
        drop_area=str(addr.get("area", "Nearby")),
        cooking_instructions=str(row["cooking_instructions"] or ""),
        opt_out_cutlery=bool(row["opt_out_cutlery"]),
        has_any_allergen_alert=has_alert,
        items=items,
        handled_by_user_id=row["handled_by_user_id"],
        handled_by_name=row["handled_by_name"],
        handled_by_role=row["handled_by_role"],
        assigned_partner_name=row["assigned_partner_name"],
        partner_notified=int(row["notified_count"] or 0) > 0,
        qr_key=row["active_qr_key"],
        qr_label_pasted=bool(row["qr_label_pasted"]) if row["active_qr_key"] else False,
        qr_deleted=row["status"] in ("DELIVERED", "CANCELLED") and row["active_qr_key"] is None,
        gross_amount=gross,
        commission_amount=comm,
        food_cost_amount=food_cost,
        net_amount=net,
        profit_amount=profit,
        profit_margin_pct=margin,
        settlement_status=settlement_status,
    )


def _serialize_handler_menu_item(r: Any) -> HandlerMenuItemResponse:
    raw_tags = json.loads(r["dietary_tags_json"] or "[]")
    raw_allergens = json.loads(r["allergens_json"] or "[]")
    if not raw_tags:
        raw_ing = json.loads(r["ingredients_json"] or "[]")
        raw_tags = derive_dietary_tags_for_existing_dish(
            is_veg=bool(r["is_veg"]),
            allergens=raw_allergens,
            ingredients=raw_ing,
            calories=int(r["calories"] or 0),
            protein_g=int(r["protein_g"] or 0),
            carbs_g=int(r["carbs_g"] or 0),
            fiber_g=int(r["fiber_g"] or 3),
        )
    return HandlerMenuItemResponse(
        id=r["id"],
        category=r["category"],
        name=r["name"],
        is_veg=bool(r["is_veg"]),
        is_bestseller=bool(r["is_bestseller"]),
        spice_level=r["spice_level"],
        calories=int(r["calories"] or 0),
        protein_g=int(r["protein_g"] or 0),
        carbs_g=int(r["carbs_g"] or 0),
        fat_g=int(r["fat_g"] or 0),
        fiber_g=int(r["fiber_g"] or 0),
        dietary_tags=raw_tags,
        allergens=raw_allergens,
        is_available=bool(r["is_available"]),
        stock_quantity=int(r["stock_quantity"] or 0),
        reserved_quantity=int(r["reserved_quantity"] or 0),
        opening_stock_quantity=int(r["opening_stock_quantity"] or 0),
        picked_up_count=int(r["picked_up_count"] or 0),
        manual_out_of_stock=bool(r["manual_out_of_stock"]),
        last_stocked_at=r["last_stocked_at"],
    )


def _serialize_owner_menu_item(r: Any, comm_rate: int) -> dict[str, Any]:
    price = int(r["price"])
    cost_pct = int(r["food_cost_pct"])
    food_cost = round(price * cost_pct / 100)
    commission = round(price * comm_rate / 100)
    est_profit = price - food_cost - commission
    raw_ingredients = json.loads(r["ingredients_json"] or "[]")
    raw_allergens = json.loads(r["allergens_json"] or "[]")
    raw_tags = json.loads(r["dietary_tags_json"] or "[]")
    if not raw_tags:
        raw_tags = derive_dietary_tags_for_existing_dish(
            is_veg=bool(r["is_veg"]),
            allergens=raw_allergens,
            ingredients=raw_ingredients,
            calories=int(r["calories"] or 0),
            protein_g=int(r["protein_g"] or 0),
            carbs_g=int(r["carbs_g"] or 0),
            fiber_g=int(r["fiber_g"] or 3),
        )
    return {
        "id": r["id"],
        "category": r["category"],
        "name": r["name"],
        "description": r["description"],
        "price": price,
        "food_cost_pct": cost_pct,
        "estimated_profit": est_profit,
        "margin_pct": round((est_profit / price) * 100, 1) if price > 0 else 0.0,
        "is_veg": bool(r["is_veg"]),
        "is_bestseller": bool(r["is_bestseller"]),
        "spice_level": r["spice_level"],
        "is_available": bool(r["is_available"]),
        "rating": float(r["rating"]),
        "rating_count": int(r["rating_count"]),
        "calories": int(r["calories"] or 0),
        "protein_g": int(r["protein_g"] or 0),
        "carbs_g": int(r["carbs_g"] or 0),
        "fat_g": int(r["fat_g"] or 0),
        "fiber_g": int(r["fiber_g"] or 0),
        "serving_weight_g": int(r["serving_weight_g"] or 250),
        "ingredients": raw_ingredients,
        "allergens": raw_allergens,
        "dietary_tags": raw_tags,
        "nutrition_source": str(r["nutrition_source"] or "AI Agent · IFCT & USDA Culinary Reference"),
        "stock_quantity": int(r["stock_quantity"] or 0),
        "reserved_quantity": int(r["reserved_quantity"] or 0),
        "opening_stock_quantity": int(r["opening_stock_quantity"] or 0),
        "picked_up_count": int(r["picked_up_count"] or 0),
        "manual_out_of_stock": bool(r["manual_out_of_stock"]),
        "last_stocked_at": r["last_stocked_at"],
    }


def _fetch_all_order_rows(conn, restaurant_id: str):
    return conn.execute(
        """
        SELECT o.*,
               u.full_name AS customer_full_name,
               hu.full_name AS handled_by_name,
               hm.membership_role AS handled_by_role,
               dp.display_name AS assigned_partner_name,
               qr.qr_key AS active_qr_key,
               qr.label_pasted AS qr_label_pasted,
               (SELECT COUNT(*) FROM delivery_partner_notifications dpn
                WHERE dpn.order_id = o.id) AS notified_count
        FROM orders o
        JOIN users u ON u.id = o.user_id
        LEFT JOIN users hu ON hu.id = o.handled_by_user_id
        LEFT JOIN restaurant_memberships hm
               ON hm.user_id = o.handled_by_user_id AND hm.restaurant_id = o.restaurant_id
        LEFT JOIN delivery_partner_directory dp ON dp.id = o.assigned_partner_id
        LEFT JOIN pickup_qr_keys qr ON qr.order_id = o.id
        WHERE o.restaurant_id = ?
        ORDER BY o.placed_at DESC
        """,
        (restaurant_id,),
    ).fetchall()


# ---------------------------------------------------------------------------
# Memberships (RESTAURANT account)
# ---------------------------------------------------------------------------

@router.get("/memberships")
def list_memberships(
    user: AuthenticatedUser = Depends(require_account_type(AccountType.RESTAURANT)),
) -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT rm.restaurant_id, r.name AS restaurant_name, r.locality,
                   rm.membership_role, rm.station_label, r.is_open
            FROM restaurant_memberships rm
            JOIN restaurants r ON r.id = rm.restaurant_id
            WHERE rm.user_id = ? AND rm.is_active = 1
            ORDER BY rm.membership_role DESC, r.name ASC
            """,
            (str(user.id),),
        ).fetchall()
    return [
        {
            "restaurant_id": r["restaurant_id"],
            "restaurant_name": r["restaurant_name"],
            "locality": r["locality"],
            "role": r["membership_role"],
            "station_label": r["station_label"],
            "is_open": bool(r["is_open"]),
        }
        for r in rows
    ]


# ---------------------------------------------------------------------------
# Handler-Accessible Operational Endpoints (ZERO financial data)
# ---------------------------------------------------------------------------

@router.get("/{restaurant_id}/handler/overview", response_model=HandlerOverviewResponse)
def handler_overview(
    restaurant_id: str,
    user: AuthenticatedUser = Depends(require_restaurant_membership()),
) -> HandlerOverviewResponse:
    with get_connection() as conn:
        rest = conn.execute(
            "SELECT id, name, is_open, prep_sla_mins FROM restaurants WHERE id = ?",
            (restaurant_id,),
        ).fetchone()
        if rest is None:
            raise HTTPException(status_code=404, detail="Restaurant not found.")
        mem = conn.execute(
            "SELECT station_label FROM restaurant_memberships WHERE user_id = ? AND restaurant_id = ?",
            (str(user.id), restaurant_id),
        ).fetchone()
        status_rows = conn.execute(
            "SELECT status, COUNT(*) AS cnt FROM orders WHERE restaurant_id = ? GROUP BY status",
            (restaurant_id,),
        ).fetchall()
        counts = {
            "CONFIRMED": 0,
            "PREPARING": 0,
            "PACKED": 0,
            "ORDER_READY": 0,
            "PICKED_UP": 0,
            "DELIVERED": 0,
            "CANCELLED": 0,
        }
        for sr in status_rows:
            counts[sr["status"]] = int(sr["cnt"])

        today_bdate = get_ist_business_date()
        bday = conn.execute(
            "SELECT opening_stock_recorded_at FROM restaurant_business_days WHERE restaurant_id = ? AND business_date = ?",
            (restaurant_id, today_bdate),
        ).fetchone()
        stock_rows = conn.execute(
            "SELECT stock_quantity, manual_out_of_stock, is_available FROM menu_items WHERE restaurant_id = ?",
            (restaurant_id,),
        ).fetchall()
        out_of_stock = sum(
            1 for sr in stock_rows if not bool(sr["is_available"]) or int(sr["stock_quantity"] or 0) <= 0
        )
        low_stock = sum(
            1 for sr in stock_rows if bool(sr["is_available"]) and 0 < int(sr["stock_quantity"] or 0) <= 5
        )

    return HandlerOverviewResponse(
        restaurant_id=rest["id"],
        restaurant_name=rest["name"],
        station_label=str(mem["station_label"]) if mem else "General Kitchen",
        is_open=bool(rest["is_open"]),
        prep_sla_mins=int(rest["prep_sla_mins"]),
        counts=counts,
        morning_stock_recorded=bool(bday and bday["opening_stock_recorded_at"]),
        out_of_stock_dishes=out_of_stock,
        low_stock_dishes=low_stock,
    )


@router.get("/{restaurant_id}/handler/orders", response_model=list[HandlerOrderResponse])
def handler_list_orders(
    restaurant_id: str,
    status_filter: str | None = Query(default=None),
    _user: AuthenticatedUser = Depends(require_restaurant_membership()),
) -> list[HandlerOrderResponse]:
    with get_connection() as conn:
        rows = _fetch_all_order_rows(conn, restaurant_id)
    orders = [_serialize_handler_order(r) for r in rows]
    if status_filter and status_filter != "ALL":
        if status_filter == "ACTIVE":
            orders = [
                o
                for o in orders
                if o.status in ("CONFIRMED", "PREPARING", "PACKED", "ORDER_READY", "PICKED_UP", "ON_THE_WAY")
            ]
        else:
            orders = [o for o in orders if o.status == status_filter]
    return orders


@router.get("/{restaurant_id}/handler/menu", response_model=list[HandlerMenuItemResponse])
def handler_list_menu(
    restaurant_id: str,
    _user: AuthenticatedUser = Depends(require_restaurant_membership()),
) -> list[HandlerMenuItemResponse]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, category, name, is_veg, is_bestseller, spice_level,
                   calories, protein_g, carbs_g, fat_g, fiber_g,
                   ingredients_json, allergens_json, dietary_tags_json,
                   is_available, stock_quantity, reserved_quantity,
                   opening_stock_quantity, picked_up_count, manual_out_of_stock,
                   last_stocked_at
            FROM menu_items
            WHERE restaurant_id = ?
            ORDER BY category ASC, name ASC
            """,
            (restaurant_id,),
        ).fetchall()
    return [_serialize_handler_menu_item(r) for r in rows]


@router.get("/{restaurant_id}/menu/stock-summary", response_model=MenuStockSummaryResponse)
def get_menu_stock_summary(
    restaurant_id: str,
    _user: AuthenticatedUser = Depends(require_restaurant_membership()),
) -> MenuStockSummaryResponse:
    today_bdate = get_ist_business_date()
    with get_connection() as conn:
        ensure_business_day(conn, restaurant_id, today_bdate)
        rest = conn.execute(
            "SELECT is_open FROM restaurants WHERE id = ?", (restaurant_id,)
        ).fetchone()
        if rest is None:
            raise HTTPException(status_code=404, detail="Restaurant not found.")
        bday = conn.execute(
            """
            SELECT bd.opening_stock_recorded_at, u.full_name AS recorded_by_name
            FROM restaurant_business_days bd
            LEFT JOIN users u ON u.id = bd.opening_stock_by_user_id
            WHERE bd.restaurant_id = ? AND bd.business_date = ?
            """,
            (restaurant_id, today_bdate),
        ).fetchone()
        rows = conn.execute(
            "SELECT stock_quantity, reserved_quantity, manual_out_of_stock, is_available FROM menu_items WHERE restaurant_id = ?",
            (restaurant_id,),
        ).fetchall()

    total_dishes = len(rows)
    out_of_stock = sum(
        1 for r in rows if not bool(r["is_available"]) or bool(r["manual_out_of_stock"]) or int(r["stock_quantity"] or 0) <= 0
    )
    low_stock = sum(
        1 for r in rows if bool(r["is_available"]) and not bool(r["manual_out_of_stock"]) and 0 < int(r["stock_quantity"] or 0) <= 5
    )
    in_stock = total_dishes - out_of_stock
    total_avail_servings = sum(
        int(r["stock_quantity"] or 0) for r in rows if bool(r["is_available"]) and not bool(r["manual_out_of_stock"])
    )
    total_reserved = sum(int(r["reserved_quantity"] or 0) for r in rows)

    return MenuStockSummaryResponse(
        business_date=today_bdate,
        is_open=bool(rest["is_open"]),
        morning_stock_recorded=bool(bday and bday["opening_stock_recorded_at"]),
        morning_stock_recorded_at=bday["opening_stock_recorded_at"] if bday else None,
        morning_stock_by_name=bday["recorded_by_name"] if bday else None,
        total_dishes=total_dishes,
        in_stock_dishes=in_stock,
        low_stock_dishes=low_stock,
        out_of_stock_dishes=out_of_stock,
        total_available_servings=total_avail_servings,
        total_reserved_servings=total_reserved,
    )


@router.post("/{restaurant_id}/menu/opening-stock")
def submit_morning_opening_stock(
    restaurant_id: str,
    payload: MorningOpeningStockRequest,
    request: Request,
    user: AuthenticatedUser = Depends(require_restaurant_membership()),
) -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    today_bdate = get_ist_business_date()
    role = getattr(request.state, "restaurant_membership_role", None)
    can_open_kitchen = role == RestaurantMembershipRole.OWNER
    with get_connection() as conn:
        result = record_morning_opening_stock(
            conn,
            restaurant_id=restaurant_id,
            user_id=str(user.id),
            business_date=today_bdate,
            entries=[e.model_dump() for e in payload.items],
            open_kitchen=payload.open_kitchen,
            can_open_kitchen=can_open_kitchen,
            now_iso=now,
        )
    return result


@router.post("/{restaurant_id}/menu/{menu_item_id}/stock", response_model=HandlerMenuItemResponse)
def adjust_dish_stock_endpoint(
    restaurant_id: str,
    menu_item_id: str,
    payload: AdjustDishStockRequest,
    _user: AuthenticatedUser = Depends(require_restaurant_membership()),
) -> HandlerMenuItemResponse:
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        adjust_menu_item_stock(
            conn,
            restaurant_id=restaurant_id,
            menu_item_id=menu_item_id,
            mode=payload.mode,
            quantity=payload.quantity,
            clear_manual_out_of_stock=payload.clear_manual_out_of_stock,
            now_iso=now,
        )
        updated = conn.execute(
            """
            SELECT id, category, name, is_veg, is_bestseller, spice_level,
                   calories, protein_g, carbs_g, fat_g, fiber_g,
                   ingredients_json, allergens_json, dietary_tags_json,
                   is_available, stock_quantity, reserved_quantity,
                   opening_stock_quantity, picked_up_count, manual_out_of_stock,
                   last_stocked_at
            FROM menu_items WHERE id = ?
            """,
            (menu_item_id,),
        ).fetchone()
    return _serialize_handler_menu_item(updated)


@router.patch("/{restaurant_id}/menu/{menu_item_id}/availability", response_model=HandlerMenuItemResponse)
def toggle_dish_availability(
    restaurant_id: str,
    menu_item_id: str,
    payload: ToggleAvailabilityRequest,
    _user: AuthenticatedUser = Depends(require_restaurant_membership()),
) -> HandlerMenuItemResponse:
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        set_manual_dish_availability(
            conn,
            restaurant_id=restaurant_id,
            menu_item_id=menu_item_id,
            is_available=payload.is_available,
            restock_quantity=payload.restock_quantity,
            now_iso=now,
        )
        updated = conn.execute(
            """
            SELECT id, category, name, is_veg, is_bestseller, spice_level,
                   calories, protein_g, carbs_g, fat_g, fiber_g,
                   ingredients_json, allergens_json, dietary_tags_json,
                   is_available, stock_quantity, reserved_quantity,
                   opening_stock_quantity, picked_up_count, manual_out_of_stock,
                   last_stocked_at
            FROM menu_items WHERE id = ?
            """,
            (menu_item_id,),
        ).fetchone()
    return _serialize_handler_menu_item(updated)


@router.post("/{restaurant_id}/orders/{order_id}/status", response_model=OperationalActionResult)
def update_kitchen_order_status(
    restaurant_id: str,
    order_id: str,
    payload: OperationalStatusRequest,
    user: AuthenticatedUser = Depends(require_restaurant_membership()),
) -> OperationalActionResult:
    return _update_kitchen_order_status(restaurant_id, order_id, payload, user)


def _update_kitchen_order_status(
    restaurant_id: str, order_id: str, payload: OperationalStatusRequest,
    user: AuthenticatedUser, *, agent_guard: bool = False,
) -> OperationalActionResult:
    from app.database.db import using_postgres

    now = datetime.now(timezone.utc).isoformat()
    target = payload.status
    with get_connection() as conn:
        if agent_guard and not using_postgres():
            conn.execute("BEGIN IMMEDIATE")
        query = "SELECT * FROM orders WHERE id = ? AND restaurant_id = ?"
        if agent_guard and using_postgres():
            query += " FOR UPDATE"
        row = conn.execute(query, (order_id, restaurant_id)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Order not found.")
        current = str(row["status"])
        if agent_guard:
            allowed = {
                "PREPARING": ("CONFIRMED",),
                "PACKED": ("CONFIRMED", "PREPARING"),
                "ORDER_READY": ("PACKED",),
            }
            if current == target:
                return OperationalActionResult(
                    order_id=order_id, status=current, qr_key=None, qr_deleted=False,
                    partner_notified=current == "ORDER_READY", message="Order already has this status.",
                )
            if current not in allowed[target]:
                raise HTTPException(status_code=409, detail=f"Cannot transition order from {current} to {target}.")
        if current in ("PICKED_UP", "ON_THE_WAY", "DELIVERED", "CANCELLED"):
            raise HTTPException(
                status_code=409,
                detail=f"Cannot transition order from {current} to {target}.",
            )

        qr_key: str | None = None
        partner_notified = False

        if target == "PREPARING":
            conn.execute(
                """
                UPDATE orders
                SET status = 'PREPARING',
                    handled_by_user_id = COALESCE(handled_by_user_id, ?),
                    updated_at = ?
                WHERE id = ?
                """,
                (str(user.id), now, order_id),
            )
            message = "Order moved to cooking queue."

        elif target == "PACKED":
            qr_data = allocate_qr_for_order(
                conn,
                order_id=order_id,
                restaurant_id=restaurant_id,
                user_id=str(user.id),
                now_iso=now,
            )
            qr_key = str(qr_data["qr_key"])
            conn.execute(
                """
                UPDATE orders
                SET status = 'PACKED',
                    handled_by_user_id = COALESCE(handled_by_user_id, ?),
                    packed_at = COALESCE(packed_at, ?),
                    updated_at = ?
                WHERE id = ?
                """,
                (str(user.id), now, now, order_id),
            )
            message = f"Food packed. Generated QR pickup label with key {qr_key}."

        else:  # ORDER_READY
            qr_data = allocate_qr_for_order(
                conn,
                order_id=order_id,
                restaurant_id=restaurant_id,
                user_id=str(user.id),
                now_iso=now,
            )
            qr_key = str(qr_data["qr_key"])
            conn.execute(
                "UPDATE pickup_qr_keys SET label_pasted = 1 WHERE order_id = ?",
                (order_id,),
            )
            conn.execute(
                """
                UPDATE orders
                SET status = 'ORDER_READY',
                    handled_by_user_id = COALESCE(handled_by_user_id, ?),
                    packed_at = COALESCE(packed_at, ?),
                    ready_at = COALESCE(ready_at, ?),
                    updated_at = ?
                WHERE id = ?
                """,
                (str(user.id), now, now, now, order_id),
            )

            existing_notif = conn.execute(
                "SELECT id FROM delivery_partner_notifications WHERE order_id = ?",
                (order_id,),
            ).fetchone()
            if existing_notif is None:
                rest_loc = conn.execute(
                    "SELECT locality FROM restaurants WHERE id = ?", (restaurant_id,)
                ).fetchone()
                addr = json.loads(row["address_snapshot_json"])
                conn.execute(
                    """
                    INSERT INTO delivery_partner_notifications (
                        id, order_id, restaurant_id, assigned_partner_id,
                        status, pickup_locality, drop_area, notified_at
                    ) VALUES (?, ?, ?, ?, 'NOTIFIED', ?, ?, ?)
                    """,
                    (
                        f"dpn-{uuid4().hex[:10]}",
                        order_id,
                        restaurant_id,
                        row["assigned_partner_id"],
                        str(rest_loc["locality"]) if rest_loc else "Indiranagar",
                        str(addr.get("area", "Nearby")),
                        now,
                    ),
                )
            rebalance_ready_orders_waitlist(conn, now)
            location_hub.notify_order(order_id)
            partner_notified = True
            message = "Order marked Ready. Label pasted and delivery partners notified."

    return OperationalActionResult(
        order_id=order_id,
        status=target,
        qr_key=qr_key,
        qr_deleted=False,
        partner_notified=partner_notified,
        message=message,
    )


@router.post("/{restaurant_id}/orders/{order_id}/qr-label", response_model=QrLabelResponse)
def generate_or_reallocate_qr_label(
    restaurant_id: str,
    order_id: str,
    payload: GenerateQrLabelRequest = GenerateQrLabelRequest(),
    user: AuthenticatedUser = Depends(require_restaurant_membership()),
) -> QrLabelResponse:
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT id, status FROM orders WHERE id = ? AND restaurant_id = ?",
            (order_id, restaurant_id),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Order not found.")
        if row["status"] in ("DELIVERED", "CANCELLED"):
            raise HTTPException(
                status_code=409,
                detail="Cannot generate a QR label for a delivered or cancelled order.",
            )

        qr_data = allocate_qr_for_order(
            conn,
            order_id=order_id,
            restaurant_id=restaurant_id,
            user_id=str(user.id),
            now_iso=now,
        )
        if payload.mark_pasted:
            conn.execute(
                "UPDATE pickup_qr_keys SET label_pasted = 1 WHERE order_id = ?",
                (order_id,),
            )
            qr_data["label_pasted"] = 1

        conn.execute(
            """
            UPDATE orders
            SET handled_by_user_id = COALESCE(handled_by_user_id, ?),
                packed_at = COALESCE(packed_at, ?),
                status = CASE WHEN status = 'CONFIRMED' OR status = 'PREPARING' THEN 'PACKED' ELSE status END,
                updated_at = ?
            WHERE id = ?
            """,
            (str(user.id), now, now, order_id),
        )

    return QrLabelResponse(
        qr_key=str(qr_data["qr_key"]),
        qr_payload=str(qr_data["qr_payload"]),
        qr_svg=str(qr_data["qr_svg"]),
        label_pasted=bool(qr_data["label_pasted"]),
        generated_at=str(qr_data["generated_at"]),
    )


@router.get("/{restaurant_id}/orders/{order_id}/label.svg")
def get_order_qr_svg(
    restaurant_id: str,
    order_id: str,
    _user: AuthenticatedUser = Depends(require_restaurant_membership()),
) -> Response:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT qr_svg FROM pickup_qr_keys WHERE order_id = ? AND restaurant_id = ?",
            (order_id, restaurant_id),
        ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=404,
            detail="Active QR label not found (may have been deleted upon delivery or cancellation).",
        )
    return Response(content=str(row["qr_svg"]), media_type="image/svg+xml")


@router.post("/{restaurant_id}/orders/{order_id}/verify-pickup-qr", response_model=OperationalActionResult)
def verify_pickup_qr(
    restaurant_id: str,
    order_id: str,
    payload: VerifyPickupQrRequest,
    _user: AuthenticatedUser = Depends(require_restaurant_membership()),
) -> OperationalActionResult:
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        order = conn.execute(
            "SELECT id, status FROM orders WHERE id = ? AND restaurant_id = ?",
            (order_id, restaurant_id),
        ).fetchone()
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found.")
        if order["status"] not in ("PACKED", "ORDER_READY"):
            raise HTTPException(
                status_code=409,
                detail=f"Order is in status {order['status']} and cannot be picked up.",
            )

        verified_key = verify_pickup_qr_scan(
            conn, order_id, restaurant_id, payload.scanned_value
        )
        confirm_order_pickup(conn, order_id, now)

    return OperationalActionResult(
        order_id=order_id,
        status="PICKED_UP",
        qr_key=verified_key,
        qr_deleted=False,
        partner_notified=True,
        message=f"Pickup QR {verified_key} verified. Order handed over to delivery partner.",
    )


@router.post("/{restaurant_id}/qr/lookup", response_model=MatchedQrOrderResponse)
def lookup_order_by_scanned_qr(
    restaurant_id: str,
    payload: QrScanLookupRequest,
    _user: AuthenticatedUser = Depends(require_restaurant_membership()),
) -> MatchedQrOrderResponse:
    """Match a scanned 6-character code against active DB keys to fetch order details."""
    with get_connection() as conn:
        row = lookup_order_by_qr_key(conn, payload.qr_key, restaurant_id=restaurant_id)
    raw_items = json.loads(row["items_snapshot_json"])
    items = [
        HandlerOrderItemResponse(
            menu_item_id=str(it.get("menu_item_id", "")),
            name=str(it.get("name", "")),
            quantity=int(it.get("quantity", 1)),
            is_veg=bool(it.get("is_veg", True)),
            has_allergen_warning=bool(it.get("has_allergen_warning", False)),
            matched_allergens=list(it.get("matched_allergens", [])),
            allergen_note=str(it.get("allergen_note", "")),
        )
        for it in raw_items
    ]
    addr = json.loads(row["address_snapshot_json"])
    return MatchedQrOrderResponse(
        qr_key=str(row["qr_key"]),
        order_id=str(row["id"]),
        restaurant_id=str(row["restaurant_id"]),
        restaurant_name=str(row["restaurant_name"]),
        pickup_locality=str(row["pickup_locality"]),
        drop_area=str(addr.get("area", "Nearby")),
        status=str(row["status"]),
        cooking_instructions=str(row["cooking_instructions"] or ""),
        opt_out_cutlery=bool(row["opt_out_cutlery"]),
        has_any_allergen_alert=any(i.has_allergen_warning or bool(i.allergen_note.strip()) for i in items),
        items=items,
    )


@router.post("/{restaurant_id}/qr/pickup", response_model=OperationalActionResult)
def pickup_order_by_scanned_qr(
    restaurant_id: str,
    payload: QrScanLookupRequest,
    _user: AuthenticatedUser = Depends(require_restaurant_membership()),
) -> OperationalActionResult:
    """Match a scanned 6-character code in DB and confirm handover (PICKED_UP)."""
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        row = lookup_order_by_qr_key(conn, payload.qr_key, restaurant_id=restaurant_id)
        order_id = str(row["id"])
        qr_key = str(row["qr_key"])
        if row["status"] not in ("PACKED", "ORDER_READY"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Order is in status {row['status']} and cannot be picked up.",
            )
        confirm_order_pickup(conn, order_id, now)
    return OperationalActionResult(
        order_id=order_id,
        status="PICKED_UP",
        qr_key=qr_key,
        qr_deleted=False,
        partner_notified=True,
        message=f"Code {qr_key} matched order {order_id}. Handed over to delivery partner.",
    )


@router.post("/{restaurant_id}/orders/{order_id}/complete-delivery-handoff", response_model=OperationalActionResult)
def complete_delivery_handoff(
    restaurant_id: str,
    order_id: str,
    _user: AuthenticatedUser = Depends(require_restaurant_membership()),
) -> OperationalActionResult:
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        order = conn.execute(
            "SELECT id, status FROM orders WHERE id = ? AND restaurant_id = ?",
            (order_id, restaurant_id),
        ).fetchone()
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found.")
        if order["status"] == "CANCELLED":
            raise HTTPException(status_code=409, detail="Cancelled orders cannot be delivered.")
        if order["status"] not in ("PICKED_UP", "ON_THE_WAY", "DELIVERED"):
            raise HTTPException(
                status_code=409,
                detail="Order must be picked up by the delivery partner before completing delivery.",
            )
        finalize_stock_on_partner_pickup(conn, order_id, now)
        complete_order_delivery(conn, order_id, now)

    return OperationalActionResult(
        order_id=order_id,
        status="DELIVERED",
        qr_key=None,
        qr_deleted=True,
        partner_notified=True,
        message="Order marked delivered. Unique pickup QR key deleted from active registry.",
    )


# ---------------------------------------------------------------------------
# Owner-Only Endpoints (HANDLER -> HTTP 403 Forbidden)
# ---------------------------------------------------------------------------

@router.get("/{restaurant_id}/owner/orders", response_model=list[OwnerOrderResponse])
def owner_list_orders(
    restaurant_id: str,
    handler_id: str | None = Query(default=None),
    status_filter: str | None = Query(default=None),
    _user: AuthenticatedUser = Depends(require_restaurant_owner()),
) -> list[OwnerOrderResponse]:
    with get_connection() as conn:
        now = datetime.now(timezone.utc).isoformat()
        sweep_due_eod_settlements(conn, restaurant_id, get_ist_business_date(), now)
        rows = _fetch_all_order_rows(conn, restaurant_id)
        orders = [_serialize_owner_order(conn, r) for r in rows]

    if handler_id and handler_id != "ALL":
        if handler_id == "UNASSIGNED":
            orders = [o for o in orders if o.handled_by_user_id is None]
        else:
            orders = [o for o in orders if o.handled_by_user_id == handler_id]
    if status_filter and status_filter != "ALL":
        if status_filter == "ACTIVE":
            orders = [
                o
                for o in orders
                if o.status in ("CONFIRMED", "PREPARING", "PACKED", "ORDER_READY", "PICKED_UP", "ON_THE_WAY")
            ]
        else:
            orders = [o for o in orders if o.status == status_filter]
    return orders


@router.get("/{restaurant_id}/owner/dashboard")
def owner_dashboard(
    restaurant_id: str,
    range_key: str = Query(default="7d", pattern="^(today|7d|30d)$"),
    _user: AuthenticatedUser = Depends(require_restaurant_owner()),
) -> dict[str, Any]:
    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.isoformat()
    today_bdate = get_ist_business_date(now_dt)
    days = 1 if range_key == "today" else (7 if range_key == "7d" else 30)
    cutoff_date = (now_dt.astimezone(IST) - timedelta(days=days - 1)).strftime("%Y-%m-%d")

    with get_connection() as conn:
        sweep_due_eod_settlements(conn, restaurant_id, today_bdate, now_iso)
        ensure_business_day(conn, restaurant_id, today_bdate)

        rest = conn.execute(
            "SELECT * FROM restaurants WHERE id = ?", (restaurant_id,)
        ).fetchone()
        if rest is None:
            raise HTTPException(status_code=404, detail="Restaurant not found.")

        bday = conn.execute(
            "SELECT * FROM restaurant_business_days WHERE restaurant_id = ? AND business_date = ?",
            (restaurant_id, today_bdate),
        ).fetchone()

        all_rows = _fetch_all_order_rows(conn, restaurant_id)
        all_orders = [_serialize_owner_order(conn, r) for r in all_rows]

        # Filter non-cancelled orders in requested range
        range_orders = []
        for o in all_orders:
            bdate = get_ist_business_date(datetime.fromisoformat(o.placed_at.replace("Z", "+00:00")))
            if bdate >= cutoff_date and o.status != "CANCELLED":
                range_orders.append((bdate, o))

        gross_turnover = sum(o.gross_amount for _, o in range_orders)
        net_profit = sum(o.profit_amount for _, o in range_orders)
        net_payout = sum(o.net_amount for _, o in range_orders)
        total_commission = sum(o.commission_amount for _, o in range_orders)
        total_orders_count = len(range_orders)
        profit_margin_pct = (
            round((net_profit / gross_turnover) * 100, 1) if gross_turnover > 0 else 0.0
        )
        avg_order_value = round(gross_turnover / total_orders_count) if total_orders_count else 0

        # Active kitchen counts
        active_counts = {
            "CONFIRMED": 0,
            "PREPARING": 0,
            "PACKED": 0,
            "ORDER_READY": 0,
            "PICKED_UP": 0,
        }
        for o in all_orders:
            if o.status in active_counts:
                active_counts[o.status] += 1

        # Cached balance
        cached_row = conn.execute(
            """
            SELECT COALESCE(SUM(net_amount), 0) AS cached_total, COUNT(*) AS cached_count
            FROM restaurant_payment_cache
            WHERE restaurant_id = ? AND status = 'CACHED'
            """,
            (restaurant_id,),
        ).fetchone()

        # Time-series trend points
        date_buckets: dict[str, dict[str, Any]] = {}
        for i in range(days - 1, -1, -1):
            d = (now_dt.astimezone(IST) - timedelta(days=i))
            key = d.strftime("%Y-%m-%d")
            date_buckets[key] = {
                "date": key,
                "label": d.strftime("%d %b") if days > 1 else "Today",
                "turnover": 0,
                "net_payout": 0,
                "profit": 0,
                "orders": 0,
                "margin_pct": 0.0,
            }
        for bdate, o in range_orders:
            if bdate in date_buckets:
                date_buckets[bdate]["turnover"] += o.gross_amount
                date_buckets[bdate]["net_payout"] += o.net_amount
                date_buckets[bdate]["profit"] += o.profit_amount
                date_buckets[bdate]["orders"] += 1
        trend_series = []
        for bucket in date_buckets.values():
            t = bucket["turnover"]
            bucket["margin_pct"] = round((bucket["profit"] / t) * 100, 1) if t > 0 else 0.0
            trend_series.append(bucket)

        # Handler performance breakdown (including Owner & created Handlers)
        staff_rows = conn.execute(
            """
            SELECT rm.user_id, u.full_name, u.email, rm.membership_role, rm.station_label, rm.is_active
            FROM restaurant_memberships rm
            JOIN users u ON u.id = rm.user_id
            WHERE rm.restaurant_id = ?
            ORDER BY rm.membership_role DESC, u.full_name ASC
            """,
            (restaurant_id,),
        ).fetchall()
        by_handler: dict[str, dict[str, Any]] = {
            sr["user_id"]: {
                "user_id": sr["user_id"],
                "full_name": sr["full_name"],
                "email": sr["email"],
                "role": sr["membership_role"],
                "station_label": sr["station_label"],
                "is_active": bool(sr["is_active"]),
                "orders_processed": 0,
                "active_orders": 0,
                "turnover": 0,
            }
            for sr in staff_rows
        }
        for o in all_orders:
            if o.status == "CANCELLED" or not o.handled_by_user_id:
                continue
            entry = by_handler.get(o.handled_by_user_id)
            if entry is not None:
                entry["orders_processed"] += 1
                entry["turnover"] += o.gross_amount
                if o.status in ("CONFIRMED", "PREPARING", "PACKED", "ORDER_READY", "PICKED_UP", "ON_THE_WAY"):
                    entry["active_orders"] += 1

        # Top dishes breakdown
        dish_stats: dict[str, dict[str, Any]] = {}
        menu_costs = {
            mr["id"]: int(mr["food_cost_pct"])
            for mr in conn.execute(
                "SELECT id, food_cost_pct FROM menu_items WHERE restaurant_id = ?",
                (restaurant_id,),
            ).fetchall()
        }
        for _, o in range_orders:
            for it in o.items:
                ds = dish_stats.setdefault(
                    it.menu_item_id,
                    {
                        "menu_item_id": it.menu_item_id,
                        "name": it.name,
                        "is_veg": it.is_veg,
                        "quantity_sold": 0,
                        "turnover": 0,
                        "estimated_profit": 0,
                        "food_cost_pct": menu_costs.get(it.menu_item_id, 36),
                    },
                )
                ds["quantity_sold"] += it.quantity
                ds["turnover"] += it.line_total
                comm_share = round(it.line_total * int(rest["commission_rate_pct"]) / 100)
                cost_share = round(it.line_total * ds["food_cost_pct"] / 100)
                ds["estimated_profit"] += it.line_total - comm_share - cost_share
        top_dishes = sorted(
            [
                {
                    **d,
                    "margin_pct": round((d["estimated_profit"] / d["turnover"]) * 100, 1)
                    if d["turnover"] > 0
                    else 0.0,
                }
                for d in dish_stats.values()
            ],
            key=lambda x: x["turnover"],
            reverse=True,
        )[:6]

        # Reviews & rating distribution
        review_rows = conn.execute(
            """
            SELECT * FROM restaurant_reviews
            WHERE restaurant_id = ?
            ORDER BY created_at DESC
            """,
            (restaurant_id,),
        ).fetchall()
        dist = {5: 0, 4: 0, 3: 0, 2: 0, 1: 0}
        for rr in review_rows:
            dist[int(rr["rating"])] = dist.get(int(rr["rating"]), 0) + 1
        avg_review_rating = (
            round(sum(int(rr["rating"]) for rr in review_rows) / len(review_rows), 2)
            if review_rows
            else float(rest["rating"])
        )

    early_claims_used = int(bday["early_claims_used"]) if bday else 0
    return {
        "restaurant": {
            "id": rest["id"],
            "name": rest["name"],
            "locality": rest["locality"],
            "is_open": bool(rest["is_open"]),
            "rating": float(rest["rating"]),
            "rating_count": int(rest["rating_count"]),
            "commission_rate_pct": int(rest["commission_rate_pct"]),
            "credited_balance": int(rest["credited_balance"]),
        },
        "range_key": range_key,
        "business_date": today_bdate,
        "kpis": {
            "gross_turnover": gross_turnover,
            "net_payout": net_payout,
            "net_profit": net_profit,
            "profit_margin_pct": profit_margin_pct,
            "total_commission": total_commission,
            "orders_count": total_orders_count,
            "avg_order_value": avg_order_value,
            "cached_credits": int(cached_row["cached_total"]),
            "cached_orders_count": int(cached_row["cached_count"]),
            "credited_balance": int(rest["credited_balance"]),
            "early_claims_used": early_claims_used,
            "early_claims_remaining": max(0, MAX_EARLY_CLAIMS_PER_DAY - early_claims_used),
        },
        "active_counts": active_counts,
        "trend_series": trend_series,
        "handler_breakdown": list(by_handler.values()),
        "top_dishes": top_dishes,
        "reviews_summary": {
            "average_rating": avg_review_rating,
            "total_reviews": len(review_rows),
            "distribution": [
                {"stars": s, "count": dist[s]} for s in (5, 4, 3, 2, 1)
            ],
            "recent": [
                {
                    "id": rr["id"],
                    "customer_name": rr["customer_name"],
                    "rating": int(rr["rating"]),
                    "dish_highlight": rr["dish_highlight"],
                    "comment": rr["comment"],
                    "created_at": rr["created_at"],
                }
                for rr in review_rows[:6]
            ],
        },
    }


@router.get("/{restaurant_id}/owner/handlers")
def owner_list_handlers(
    restaurant_id: str,
    _user: AuthenticatedUser = Depends(require_restaurant_owner()),
) -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT rm.user_id, u.full_name, u.email, u.phone, rm.membership_role,
                   rm.station_label, rm.is_active, rm.created_at,
                   COUNT(o.id) AS orders_handled,
                   SUM(CASE WHEN o.status IN ('CONFIRMED','PREPARING','PACKED','ORDER_READY','PICKED_UP','ON_THE_WAY') THEN 1 ELSE 0 END) AS active_orders
            FROM restaurant_memberships rm
            JOIN users u ON u.id = rm.user_id
            LEFT JOIN orders o
                   ON o.handled_by_user_id = rm.user_id
                  AND o.restaurant_id = rm.restaurant_id
                  AND o.status != 'CANCELLED'
            WHERE rm.restaurant_id = ?
            GROUP BY rm.user_id, u.full_name, u.email, u.phone,
                     rm.membership_role, rm.station_label, rm.is_active, rm.created_at
            ORDER BY rm.membership_role DESC, rm.created_at ASC
            """,
            (restaurant_id,),
        ).fetchall()
    return [
        {
            "user_id": r["user_id"],
            "full_name": r["full_name"],
            "email": r["email"],
            "phone": r["phone"],
            "role": r["membership_role"],
            "station_label": r["station_label"],
            "is_active": bool(r["is_active"]),
            "created_at": r["created_at"],
            "orders_handled": int(r["orders_handled"] or 0),
            "active_orders": int(r["active_orders"] or 0),
        }
        for r in rows
    ]


@router.post("/{restaurant_id}/owner/handlers", status_code=status.HTTP_201_CREATED)
def owner_create_handler(
    restaurant_id: str,
    payload: CreateHandlerRequest,
    owner: AuthenticatedUser = Depends(require_restaurant_owner()),
) -> dict[str, Any]:
    email = payload.email.strip().lower()
    if "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Please enter a valid email address for the handler.",
        )

    now = datetime.now(timezone.utc).isoformat()
    handler_user_id = str(uuid4())
    mem_id = f"mem-{uuid4().hex[:10]}"

    with get_connection() as conn:
        existing = conn.execute(
            "SELECT id FROM users WHERE email = ?", (email,)
        ).fetchone()
        if existing is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists.",
            )

        conn.execute(
            """
            INSERT INTO users (id, email, full_name, phone, password_hash, account_type, is_active, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, 'RESTAURANT', 1, ?, ?)
            """,
            (
                handler_user_id,
                email,
                payload.full_name.strip(),
                payload.phone.strip(),
                hash_password(payload.password),
                now,
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO customer_profiles (user_id, diet_preference, allergens_json, allergen_ingredients_json, spice_level, default_budget, favourite_restaurant_ids_json, updated_at)
            VALUES (?, 'ANY', '[]', '[]', 'MEDIUM', 450, '[]', ?)
            """,
            (handler_user_id, now),
        )
        conn.execute(
            """
            INSERT INTO restaurant_memberships (
                id, user_id, restaurant_id, membership_role, station_label,
                is_active, created_by_user_id, created_at, updated_at
            ) VALUES (?, ?, ?, 'HANDLER', ?, 1, ?, ?, ?)
            """,
            (
                mem_id,
                handler_user_id,
                restaurant_id,
                payload.station_label.strip(),
                str(owner.id),
                now,
                now,
            ),
        )

    return {
        "user_id": handler_user_id,
        "full_name": payload.full_name.strip(),
        "email": email,
        "phone": payload.phone.strip(),
        "role": RestaurantMembershipRole.HANDLER.value,
        "station_label": payload.station_label.strip(),
        "is_active": True,
        "created_at": now,
        "orders_handled": 0,
        "active_orders": 0,
    }


@router.patch("/{restaurant_id}/owner/handlers/{handler_user_id}")
def owner_update_handler(
    restaurant_id: str,
    handler_user_id: str,
    payload: UpdateHandlerRequest,
    _owner: AuthenticatedUser = Depends(require_restaurant_owner()),
) -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT rm.*, u.full_name, u.email, u.phone
            FROM restaurant_memberships rm
            JOIN users u ON u.id = rm.user_id
            WHERE rm.restaurant_id = ? AND rm.user_id = ?
            """,
            (restaurant_id, handler_user_id),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Staff member not found.")
        if row["membership_role"] == "OWNER" and payload.is_active is False:
            raise HTTPException(
                status_code=400, detail="Cannot deactivate the restaurant owner account."
            )

        new_active = int(payload.is_active) if payload.is_active is not None else int(row["is_active"])
        new_station = payload.station_label.strip() if payload.station_label else str(row["station_label"])
        conn.execute(
            """
            UPDATE restaurant_memberships
            SET is_active = ?, station_label = ?, updated_at = ?
            WHERE restaurant_id = ? AND user_id = ?
            """,
            (new_active, new_station, now, restaurant_id, handler_user_id),
        )

    invalidate_user_cache(handler_user_id)
    return {
        "user_id": handler_user_id,
        "full_name": row["full_name"],
        "email": row["email"],
        "phone": row["phone"],
        "role": row["membership_role"],
        "station_label": new_station,
        "is_active": bool(new_active),
    }


@router.get("/{restaurant_id}/owner/settlements")
def owner_get_settlements(
    restaurant_id: str,
    _owner: AuthenticatedUser = Depends(require_restaurant_owner()),
) -> dict[str, Any]:
    now_iso = datetime.now(timezone.utc).isoformat()
    today_bdate = get_ist_business_date()
    with get_connection() as conn:
        sweep_due_eod_settlements(conn, restaurant_id, today_bdate, now_iso)
        ensure_business_day(conn, restaurant_id, today_bdate)

        rest = conn.execute(
            "SELECT is_open, credited_balance, commission_rate_pct FROM restaurants WHERE id = ?",
            (restaurant_id,),
        ).fetchone()
        bday = conn.execute(
            "SELECT * FROM restaurant_business_days WHERE restaurant_id = ? AND business_date = ?",
            (restaurant_id, today_bdate),
        ).fetchone()
        cached_rows = conn.execute(
            """
            SELECT pc.*, o.placed_at, u.full_name AS customer_name
            FROM restaurant_payment_cache pc
            JOIN orders o ON o.id = pc.order_id
            JOIN users u ON u.id = o.user_id
            WHERE pc.restaurant_id = ? AND pc.status = 'CACHED'
            ORDER BY pc.cached_at DESC
            """,
            (restaurant_id,),
        ).fetchall()
        batch_rows = conn.execute(
            """
            SELECT sb.*, u.full_name AS initiated_by_name
            FROM restaurant_settlement_batches sb
            LEFT JOIN users u ON u.id = sb.initiated_by_user_id
            WHERE sb.restaurant_id = ?
            ORDER BY sb.created_at DESC
            LIMIT 25
            """,
            (restaurant_id,),
        ).fetchall()

    claims_used = int(bday["early_claims_used"]) if bday else 0
    return {
        "business_date": today_bdate,
        "is_open": bool(rest["is_open"]),
        "credited_balance": int(rest["credited_balance"]),
        "commission_rate_pct": int(rest["commission_rate_pct"]),
        "early_claims_used": claims_used,
        "early_claims_limit": MAX_EARLY_CLAIMS_PER_DAY,
        "early_claims_remaining": max(0, MAX_EARLY_CLAIMS_PER_DAY - claims_used),
        "cached_total_net": sum(int(r["net_amount"]) for r in cached_rows),
        "cached_total_gross": sum(int(r["gross_amount"]) for r in cached_rows),
        "cached_payments": [
            {
                "id": r["id"],
                "order_id": r["order_id"],
                "business_date": r["business_date"],
                "customer_name": r["customer_name"],
                "gross_amount": int(r["gross_amount"]),
                "commission_amount": int(r["commission_amount"]),
                "food_cost_amount": int(r["food_cost_amount"]),
                "net_amount": int(r["net_amount"]),
                "profit_amount": int(r["profit_amount"]),
                "cached_at": r["cached_at"],
            }
            for r in cached_rows
        ],
        "batches": [
            {
                "id": b["id"],
                "business_date": b["business_date"],
                "trigger_type": b["trigger_type"],
                "claim_number": b["claim_number"],
                "order_count": int(b["order_count"]),
                "gross_total": int(b["gross_total"]),
                "commission_total": int(b["commission_total"]),
                "net_credited_amount": int(b["net_credited_amount"]),
                "initiated_by_name": b["initiated_by_name"] or "System Auto-Settlement",
                "created_at": b["created_at"],
            }
            for b in batch_rows
        ],
    }


@router.post("/{restaurant_id}/owner/settlements/claim")
def owner_claim_cached_credits(
    restaurant_id: str,
    owner: AuthenticatedUser = Depends(require_restaurant_owner()),
) -> dict[str, Any]:
    now_iso = datetime.now(timezone.utc).isoformat()
    today_bdate = get_ist_business_date()
    with get_connection() as conn:
        sweep_due_eod_settlements(conn, restaurant_id, today_bdate, now_iso)
        batch = settle_cached_payments(
            conn,
            restaurant_id=restaurant_id,
            business_date=today_bdate,
            trigger_type="EARLY_CLAIM",
            initiated_by_user_id=str(owner.id),
            now_iso=now_iso,
        )
        rest = conn.execute(
            "SELECT credited_balance FROM restaurants WHERE id = ?", (restaurant_id,)
        ).fetchone()
        bday = conn.execute(
            "SELECT early_claims_used FROM restaurant_business_days WHERE restaurant_id = ? AND business_date = ?",
            (restaurant_id, today_bdate),
        ).fetchone()

    claims_used = int(bday["early_claims_used"]) if bday else 0
    return {
        "batch": batch,
        "credited_balance": int(rest["credited_balance"]),
        "early_claims_used": claims_used,
        "early_claims_remaining": max(0, MAX_EARLY_CLAIMS_PER_DAY - claims_used),
    }


@router.post("/{restaurant_id}/owner/settlements/run-eod")
def owner_run_eod_settlement(
    restaurant_id: str,
    owner: AuthenticatedUser = Depends(require_restaurant_owner()),
) -> dict[str, Any]:
    now_iso = datetime.now(timezone.utc).isoformat()
    today_bdate = get_ist_business_date()
    with get_connection() as conn:
        batch = settle_cached_payments(
            conn,
            restaurant_id=restaurant_id,
            business_date=today_bdate,
            trigger_type="END_OF_DAY",
            initiated_by_user_id=str(owner.id),
            now_iso=now_iso,
        )
        rest = conn.execute(
            "SELECT credited_balance FROM restaurants WHERE id = ?", (restaurant_id,)
        ).fetchone()

    return {
        "batch": batch,
        "credited_balance": int(rest["credited_balance"]),
        "message": (
            f"End-of-day auto-settlement credited ₹{batch['net_credited_amount']}."
            if batch
            else "No cached credits pending for end-of-day settlement."
        ),
    }


@router.patch("/{restaurant_id}/owner/kitchen-status")
def owner_update_kitchen_status(
    restaurant_id: str,
    payload: KitchenStatusRequest,
    owner: AuthenticatedUser = Depends(require_restaurant_owner()),
) -> dict[str, Any]:
    now_iso = datetime.now(timezone.utc).isoformat()
    today_bdate = get_ist_business_date()
    auto_batch = None
    with get_connection() as conn:
        conn.execute(
            "UPDATE restaurants SET is_open = ? WHERE id = ?",
            (1 if payload.is_open else 0, restaurant_id),
        )
        if not payload.is_open:
            auto_batch = settle_cached_payments(
                conn,
                restaurant_id=restaurant_id,
                business_date=today_bdate,
                trigger_type="KITCHEN_CLOSED",
                initiated_by_user_id=str(owner.id),
                now_iso=now_iso,
            )
        rest = conn.execute(
            "SELECT is_open, credited_balance FROM restaurants WHERE id = ?",
            (restaurant_id,),
        ).fetchone()

    invalidate_restaurant_cache(restaurant_id)
    return {
        "is_open": bool(rest["is_open"]),
        "credited_balance": int(rest["credited_balance"]),
        "auto_settled_batch": auto_batch,
    }


@router.post(
    "/{restaurant_id}/owner/menu/analyze-nutrition",
    response_model=NutritionAnalysisResult,
)
def owner_analyze_dish_nutrition(
    restaurant_id: str,
    payload: AnalyzeDishNutritionRequest,
    _owner: AuthenticatedUser = Depends(require_restaurant_owner()),
) -> NutritionAnalysisResult:
    return analyze_dish_ingredients(
        payload.name,
        payload.ingredients,
        allow_online=True,
        prefer_online=payload.prefer_online,
    )


@router.get("/{restaurant_id}/owner/menu")
def owner_list_menu(
    restaurant_id: str,
    _owner: AuthenticatedUser = Depends(require_restaurant_owner()),
) -> list[dict[str, Any]]:
    with get_connection() as conn:
        rest = conn.execute(
            "SELECT commission_rate_pct FROM restaurants WHERE id = ?", (restaurant_id,)
        ).fetchone()
        comm_rate = int(rest["commission_rate_pct"]) if rest else 12
        rows = conn.execute(
            """
            SELECT * FROM menu_items
            WHERE restaurant_id = ?
            ORDER BY category ASC, name ASC
            """,
            (restaurant_id,),
        ).fetchall()
    return [_serialize_owner_menu_item(r, comm_rate) for r in rows]


@router.post("/{restaurant_id}/owner/menu", status_code=status.HTTP_201_CREATED)
def owner_create_menu_item(
    restaurant_id: str,
    payload: OwnerMenuItemCreateRequest,
    _owner: AuthenticatedUser = Depends(require_restaurant_owner()),
) -> dict[str, Any]:
    dish_id = f"dish-{uuid4().hex[:8]}"
    now = datetime.now(timezone.utc).isoformat()
    initial_stock = max(0, int(payload.initial_stock_quantity))
    is_available = 1 if initial_stock > 0 else 0

    if payload.ingredients:
        analysis = analyze_dish_ingredients(
            payload.name,
            payload.ingredients,
            allow_online=True,
            prefer_online=False,
        )
        is_veg = analysis.is_veg
        calories = analysis.calories
        protein_g = analysis.protein_g
        carbs_g = analysis.carbs_g
        fat_g = analysis.fat_g
        fiber_g = analysis.fiber_g
        serving_weight_g = analysis.serving_weight_g
        ingredients_payload = [
            {
                "name": ing.name,
                "quantity": ing.quantity,
                "note": ing.note,
                "is_allergen": ing.is_allergen,
            }
            for ing in analysis.ingredients
        ]
        allergens_payload = analysis.allergens
        dietary_tags = analysis.dietary_tags
        nutrition_source = analysis.nutrition_source
        description = payload.description.strip() or analysis.suggested_description
    else:
        is_veg = True if payload.is_veg is None else bool(payload.is_veg)
        calories, protein_g, carbs_g, fat_g, fiber_g, serving_weight_g = 380, 12, 46, 14, 3, 250
        ingredients_payload = []
        allergens_payload = []
        dietary_tags = ["Vegetarian" if is_veg else "Non-Vegetarian"]
        nutrition_source = "Pending ingredient entry"
        description = payload.description.strip() or "Freshly prepared in our kitchen."

    with get_connection() as conn:
        rest = conn.execute(
            "SELECT commission_rate_pct FROM restaurants WHERE id = ?", (restaurant_id,)
        ).fetchone()
        comm_rate = int(rest["commission_rate_pct"]) if rest else 12
        conn.execute(
            """
            INSERT INTO menu_items (
                id, restaurant_id, category, name, description, price,
                is_veg, is_bestseller, spice_level, calories, protein_g, carbs_g, fat_g,
                fiber_g, serving_weight_g, rating, rating_count, ingredients_json,
                allergens_json, dietary_tags_json, nutrition_source, is_available,
                food_cost_pct, stock_quantity, reserved_quantity, opening_stock_quantity,
                picked_up_count, manual_out_of_stock, last_stocked_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 4.5, 1, ?, ?, ?, ?, ?, ?, ?, 0, ?, 0, 0, ?)
            """,
            (
                dish_id,
                restaurant_id,
                payload.category.strip(),
                payload.name.strip(),
                description,
                payload.price,
                1 if is_veg else 0,
                1 if payload.is_bestseller else 0,
                payload.spice_level,
                calories,
                protein_g,
                carbs_g,
                fat_g,
                fiber_g,
                serving_weight_g,
                json.dumps(ingredients_payload),
                json.dumps(allergens_payload),
                json.dumps(dietary_tags),
                nutrition_source,
                is_available,
                payload.food_cost_pct,
                initial_stock,
                initial_stock,
                now,
            ),
        )
        created = conn.execute("SELECT * FROM menu_items WHERE id = ?", (dish_id,)).fetchone()
    invalidate_restaurant_cache(restaurant_id)
    return _serialize_owner_menu_item(created, comm_rate)


@router.patch("/{restaurant_id}/owner/menu/{menu_item_id}")
def owner_update_menu_item(
    restaurant_id: str,
    menu_item_id: str,
    payload: OwnerMenuItemUpdateRequest,
    _owner: AuthenticatedUser = Depends(require_restaurant_owner()),
) -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        rest = conn.execute(
            "SELECT commission_rate_pct FROM restaurants WHERE id = ?", (restaurant_id,)
        ).fetchone()
        comm_rate = int(rest["commission_rate_pct"]) if rest else 12
        row = conn.execute(
            "SELECT * FROM menu_items WHERE id = ? AND restaurant_id = ?",
            (menu_item_id, restaurant_id),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Menu item not found.")

        new_name = payload.name.strip() if payload.name is not None else str(row["name"])
        new_category = payload.category.strip() if payload.category is not None else str(row["category"])
        new_description = payload.description.strip() if payload.description is not None else str(row["description"])
        new_price = payload.price if payload.price is not None else int(row["price"])
        new_cost = payload.food_cost_pct if payload.food_cost_pct is not None else int(row["food_cost_pct"])
        new_spice = payload.spice_level if payload.spice_level is not None else str(row["spice_level"])
        new_best = int(payload.is_bestseller) if payload.is_bestseller is not None else int(row["is_bestseller"])

        if payload.ingredients is not None and len(payload.ingredients) > 0:
            analysis = analyze_dish_ingredients(
                new_name, payload.ingredients, allow_online=True, prefer_online=False
            )
            conn.execute(
                """
                UPDATE menu_items
                SET name = ?, category = ?, description = ?, price = ?, food_cost_pct = ?,
                    spice_level = ?, is_bestseller = ?, is_veg = ?, calories = ?, protein_g = ?,
                    carbs_g = ?, fat_g = ?, fiber_g = ?, serving_weight_g = ?,
                    ingredients_json = ?, allergens_json = ?, dietary_tags_json = ?,
                    nutrition_source = ?
                WHERE id = ? AND restaurant_id = ?
                """,
                (
                    new_name,
                    new_category,
                    new_description or analysis.suggested_description,
                    new_price,
                    new_cost,
                    new_spice,
                    new_best,
                    1 if analysis.is_veg else 0,
                    analysis.calories,
                    analysis.protein_g,
                    analysis.carbs_g,
                    analysis.fat_g,
                    analysis.fiber_g,
                    analysis.serving_weight_g,
                    json.dumps(
                        [
                            {
                                "name": ing.name,
                                "quantity": ing.quantity,
                                "note": ing.note,
                                "is_allergen": ing.is_allergen,
                            }
                            for ing in analysis.ingredients
                        ]
                    ),
                    json.dumps(analysis.allergens),
                    json.dumps(analysis.dietary_tags),
                    analysis.nutrition_source,
                    menu_item_id,
                    restaurant_id,
                ),
            )
        else:
            conn.execute(
                """
                UPDATE menu_items
                SET name = ?, category = ?, description = ?, price = ?, food_cost_pct = ?,
                    spice_level = ?, is_bestseller = ?
                WHERE id = ? AND restaurant_id = ?
                """,
                (
                    new_name,
                    new_category,
                    new_description,
                    new_price,
                    new_cost,
                    new_spice,
                    new_best,
                    menu_item_id,
                    restaurant_id,
                ),
            )

        if payload.stock_quantity is not None:
            adjust_menu_item_stock(
                conn,
                restaurant_id=restaurant_id,
                menu_item_id=menu_item_id,
                mode="SET",
                quantity=payload.stock_quantity,
                clear_manual_out_of_stock=payload.is_available is not False,
                now_iso=now,
            )

        if payload.is_available is not None:
            set_manual_dish_availability(
                conn,
                restaurant_id=restaurant_id,
                menu_item_id=menu_item_id,
                is_available=payload.is_available,
                restock_quantity=None,
                now_iso=now,
            )

        updated = conn.execute("SELECT * FROM menu_items WHERE id = ?", (menu_item_id,)).fetchone()
    invalidate_restaurant_cache(restaurant_id)
    return _serialize_owner_menu_item(updated, comm_rate)

# Restaurant MCP connection management shares portal membership authorization.
from app.mcp.restaurant_tokens import router as restaurant_mcp_tokens_router
router.include_router(restaurant_mcp_tokens_router)
