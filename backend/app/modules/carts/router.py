from __future__ import annotations

from datetime import datetime, timezone
import json

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field

from app.core.authorization import require_permission
from app.core.permissions import Permission
from app.core.security import AuthenticatedUser
from app.database.db import get_connection
from app.modules.customers.allergens import get_user_allergen_profile, match_dish_allergens
from app.modules.restaurants.inventory_service import (
    compute_effective_availability,
    compute_sellable_stock,
)

router = APIRouter(prefix="/customer/cart", tags=["customer-cart"])

COUPONS = {
    "TWIGGY50": {"type": "FLAT", "value": 50, "min_order": 199, "label": "₹50 OFF above ₹199"},
    "HERB20": {"type": "PERCENT", "value": 20, "max_discount": 80, "min_order": 149, "label": "20% OFF up to ₹80"},
    "FREEDEL": {"type": "FREEDEL", "value": 0, "min_order": 249, "label": "Free delivery above ₹249"},
}


class CartItemResponse(BaseModel):
    menu_item_id: str
    name: str
    price: int
    quantity: int
    line_total: int
    is_veg: bool
    category: str
    dish_allergens: list[str] = []
    matched_allergens: list[str] = []
    has_allergen_warning: bool = False
    allergen_note: str = ""
    image_url: str = ""
    available_stock: int = 0
    is_available: bool = True


class CartBillResponse(BaseModel):
    item_total: int
    delivery_fee: int
    platform_fee: int
    tax_amount: int
    discount_amount: int
    tip_amount: int
    grand_total: int


class CartResponse(BaseModel):
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    restaurant_locality: str | None = None
    items: list[CartItemResponse]
    item_count: int
    coupon_code: str | None = None
    coupon_error: str | None = None
    tip_amount: int = 0
    opt_out_cutlery: bool = False
    cooking_instructions: str = ""
    bill: CartBillResponse


class UpdateCartItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    menu_item_id: str
    quantity: int = Field(ge=0, le=30)
    replace_restaurant: bool = False
    allergen_note: str | None = Field(default=None, max_length=300)


class UpdateCartItemAllergenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    allergen_note: str = Field(default="", max_length=300)


class UpdateCartMetaRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    coupon_code: str | None = None
    tip_amount: int | None = Field(default=None, ge=0, le=500)
    opt_out_cutlery: bool | None = None
    cooking_instructions: str | None = Field(default=None, max_length=250)


def compute_bill(
    item_total: int, coupon_code: str | None, tip_amount: int
) -> tuple[CartBillResponse, str | None, str | None]:
    if item_total <= 0:
        return (
            CartBillResponse(
                item_total=0,
                delivery_fee=0,
                platform_fee=0,
                tax_amount=0,
                discount_amount=0,
                tip_amount=0,
                grand_total=0,
            ),
            None,
            None,
        )

    delivery_fee = 0 if item_total >= 499 else 35
    platform_fee = 6
    discount_amount = 0
    applied_code: str | None = None
    coupon_error: str | None = None

    if coupon_code:
        code = coupon_code.strip().upper()
        rule = COUPONS.get(code)
        if rule is None:
            coupon_error = f"Coupon '{code}' is not valid."
        elif item_total < rule["min_order"]:
            coupon_error = f"Add ₹{rule['min_order'] - item_total} more to apply {code}."
        else:
            applied_code = code
            if rule["type"] == "FLAT":
                discount_amount = int(rule["value"])
            elif rule["type"] == "PERCENT":
                discount_amount = min(
                    round(item_total * rule["value"] / 100), int(rule["max_discount"])
                )
            elif rule["type"] == "FREEDEL":
                discount_amount = delivery_fee
                delivery_fee = 0

    tax_amount = round(max(item_total - (discount_amount if applied_code != "FREEDEL" else 0), 0) * 0.05)
    grand_total = max(
        item_total
        + delivery_fee
        + platform_fee
        + tax_amount
        + tip_amount
        - (0 if applied_code == "FREEDEL" else discount_amount),
        0,
    )
    return (
        CartBillResponse(
            item_total=item_total,
            delivery_fee=delivery_fee,
            platform_fee=platform_fee,
            tax_amount=tax_amount,
            discount_amount=discount_amount,
            tip_amount=tip_amount,
            grand_total=grand_total,
        ),
        applied_code,
        coupon_error,
    )


def get_cart_state(user_id: str) -> CartResponse:
    with get_connection() as conn:
        cart = conn.execute(
            "SELECT * FROM carts WHERE user_id = ?", (user_id,)
        ).fetchone()
        if cart is None:
            return CartResponse(
                items=[],
                item_count=0,
                bill=CartBillResponse(
                    item_total=0,
                    delivery_fee=0,
                    platform_fee=0,
                    tax_amount=0,
                    discount_amount=0,
                    tip_amount=0,
                    grand_total=0,
                ),
            )

        rows = conn.execute(
            """
            SELECT ci.menu_item_id, ci.quantity, ci.allergen_note,
                   m.name, m.price, m.is_veg, m.category, m.image_url,
                   m.ingredients_json, m.allergens_json,
                   m.stock_quantity, m.manual_out_of_stock, m.is_available
            FROM cart_items ci
            JOIN menu_items m ON m.id = ci.menu_item_id
            WHERE ci.user_id = ?
            ORDER BY m.name ASC
            """,
            (user_id,),
        ).fetchall()
        profile_allergens, profile_allergen_ingredients = get_user_allergen_profile(
            conn, user_id
        )
        rest = None
        if cart["restaurant_id"]:
            rest = conn.execute(
                "SELECT id, name, locality FROM restaurants WHERE id = ?",
                (cart["restaurant_id"],),
            ).fetchone()

    items: list[CartItemResponse] = []
    for r in rows:
        raw_ingredients = json.loads(r["ingredients_json"]) if r["ingredients_json"] else []
        raw_allergens = json.loads(r["allergens_json"]) if r["allergens_json"] else []
        matched = match_dish_allergens(
            raw_ingredients,
            raw_allergens,
            profile_allergens,
            profile_allergen_ingredients,
        )
        items.append(
            CartItemResponse(
                menu_item_id=r["menu_item_id"],
                name=r["name"],
                price=int(r["price"]),
                quantity=int(r["quantity"]),
                line_total=int(r["price"]) * int(r["quantity"]),
                is_veg=bool(r["is_veg"]),
                category=r["category"],
                dish_allergens=raw_allergens,
                matched_allergens=matched,
                has_allergen_warning=bool(matched),
                allergen_note=r["allergen_note"] or "",
                image_url=str(r["image_url"] or "") if "image_url" in r.keys() else "",
                available_stock=compute_sellable_stock(r),
                is_available=compute_effective_availability(
                    int(r["stock_quantity"] or 0), r["manual_out_of_stock"]
                ),
            )
        )
    item_total = sum(i.line_total for i in items)
    bill, applied_code, coupon_error = compute_bill(
        item_total, cart["coupon_code"], int(cart["tip_amount"])
    )
    return CartResponse(
        restaurant_id=rest["id"] if rest and items else None,
        restaurant_name=rest["name"] if rest and items else None,
        restaurant_locality=rest["locality"] if rest and items else None,
        items=items,
        item_count=sum(i.quantity for i in items),
        coupon_code=applied_code if items else None,
        coupon_error=coupon_error if items else None,
        tip_amount=int(cart["tip_amount"]) if items else 0,
        opt_out_cutlery=bool(cart["opt_out_cutlery"]),
        cooking_instructions=cart["cooking_instructions"],
        bill=bill,
    )


def set_cart_item_for_user(
    user_id: str,
    menu_item_id: str,
    quantity: int,
    replace_restaurant: bool = False,
    allergen_note: str | None = None,
) -> CartResponse:
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        item = conn.execute(
            "SELECT id, name, restaurant_id, is_available, stock_quantity, manual_out_of_stock FROM menu_items WHERE id = ?",
            (menu_item_id,),
        ).fetchone()
        if item is None:
            raise HTTPException(status_code=404, detail="Menu item not found.")
        if quantity > 0:
            sellable = compute_sellable_stock(item)
            if sellable <= 0:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="This dish is currently out of stock.",
                )
            if quantity > sellable:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Only {sellable} serving(s) of {item['name']} available in stock.",
                )

        cart = conn.execute(
            "SELECT * FROM carts WHERE user_id = ?", (user_id,)
        ).fetchone()
        if cart is None:
            conn.execute(
                """
                INSERT INTO carts (user_id, restaurant_id, coupon_code, tip_amount, opt_out_cutlery, cooking_instructions, updated_at)
                VALUES (?, NULL, NULL, 0, 0, '', ?)
                """,
                (user_id, now),
            )
            current_rest_id = None
        else:
            current_rest_id = cart["restaurant_id"]

        if quantity > 0 and current_rest_id and current_rest_id != item["restaurant_id"]:
            item_count = conn.execute(
                "SELECT COUNT(*) AS c FROM cart_items WHERE user_id = ?", (user_id,)
            ).fetchone()["c"]
            if item_count > 0:
                if not replace_restaurant:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Your cart contains items from another restaurant. Confirm to replace your cart.",
                    )
                conn.execute("DELETE FROM cart_items WHERE user_id = ?", (user_id,))
                conn.execute(
                    "UPDATE carts SET restaurant_id = ?, coupon_code = NULL, updated_at = ? WHERE user_id = ?",
                    (item["restaurant_id"], now, user_id),
                )

        if quantity == 0:
            conn.execute(
                "DELETE FROM cart_items WHERE user_id = ? AND menu_item_id = ?",
                (user_id, menu_item_id),
            )
        else:
            if allergen_note is not None:
                cleaned_note = allergen_note.strip()[:300]
                conn.execute(
                    """
                    INSERT INTO cart_items (user_id, menu_item_id, quantity, allergen_note)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(user_id, menu_item_id) DO UPDATE
                    SET quantity = excluded.quantity,
                        allergen_note = excluded.allergen_note
                    """,
                    (user_id, menu_item_id, quantity, cleaned_note),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO cart_items (user_id, menu_item_id, quantity, allergen_note)
                    VALUES (?, ?, ?, '')
                    ON CONFLICT(user_id, menu_item_id) DO UPDATE
                    SET quantity = excluded.quantity
                    """,
                    (user_id, menu_item_id, quantity),
                )
            conn.execute(
                "UPDATE carts SET restaurant_id = ?, updated_at = ? WHERE user_id = ?",
                (item["restaurant_id"], now, user_id),
            )

        remaining = conn.execute(
            "SELECT COUNT(*) AS c FROM cart_items WHERE user_id = ?", (user_id,)
        ).fetchone()["c"]
        if remaining == 0:
            conn.execute(
                "UPDATE carts SET restaurant_id = NULL, coupon_code = NULL, tip_amount = 0, updated_at = ? WHERE user_id = ?",
                (now, user_id),
            )

    return get_cart_state(user_id)


@router.get("", response_model=CartResponse)
def view_cart(
    user: AuthenticatedUser = Depends(
        require_permission(Permission.CUSTOMER_MANAGE_CART)
    ),
) -> CartResponse:
    return get_cart_state(str(user.id))


@router.put("/items", response_model=CartResponse)
def update_cart_item(
    payload: UpdateCartItemRequest,
    user: AuthenticatedUser = Depends(
        require_permission(Permission.CUSTOMER_MANAGE_CART)
    ),
) -> CartResponse:
    return set_cart_item_for_user(
        str(user.id),
        payload.menu_item_id,
        payload.quantity,
        replace_restaurant=payload.replace_restaurant,
        allergen_note=payload.allergen_note,
    )


@router.patch("/items/{menu_item_id}/allergen", response_model=CartResponse)
def update_cart_item_allergen_note(
    menu_item_id: str,
    payload: UpdateCartItemAllergenRequest,
    user: AuthenticatedUser = Depends(
        require_permission(Permission.CUSTOMER_MANAGE_CART)
    ),
) -> CartResponse:
    uid = str(user.id)
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        existing = conn.execute(
            "SELECT 1 FROM cart_items WHERE user_id = ? AND menu_item_id = ?",
            (uid, menu_item_id),
        ).fetchone()
        if existing is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Item not found in your cart.",
            )
        conn.execute(
            "UPDATE cart_items SET allergen_note = ? WHERE user_id = ? AND menu_item_id = ?",
            (payload.allergen_note.strip()[:300], uid, menu_item_id),
        )
        conn.execute(
            "UPDATE carts SET updated_at = ? WHERE user_id = ?",
            (now, uid),
        )
    return get_cart_state(uid)


@router.patch("/meta", response_model=CartResponse)
def update_cart_meta(
    payload: UpdateCartMetaRequest,
    user: AuthenticatedUser = Depends(
        require_permission(Permission.CUSTOMER_MANAGE_CART)
    ),
) -> CartResponse:
    now = datetime.now(timezone.utc).isoformat()
    uid = str(user.id)
    with get_connection() as conn:
        cart = conn.execute("SELECT * FROM carts WHERE user_id = ?", (uid,)).fetchone()
        if cart is None:
            conn.execute(
                """
                INSERT INTO carts (user_id, restaurant_id, coupon_code, tip_amount, opt_out_cutlery, cooking_instructions, updated_at)
                VALUES (?, NULL, NULL, 0, 0, '', ?)
                """,
                (uid, now),
            )
            cart = conn.execute("SELECT * FROM carts WHERE user_id = ?", (uid,)).fetchone()

        coupon = (
            (payload.coupon_code.strip().upper() or None)
            if payload.coupon_code is not None
            else cart["coupon_code"]
        )
        if payload.coupon_code == "":
            coupon = None
        tip = payload.tip_amount if payload.tip_amount is not None else int(cart["tip_amount"])
        cutlery = (
            (1 if payload.opt_out_cutlery else 0)
            if payload.opt_out_cutlery is not None
            else int(cart["opt_out_cutlery"])
        )
        instructions = (
            payload.cooking_instructions.strip()
            if payload.cooking_instructions is not None
            else cart["cooking_instructions"]
        )
        conn.execute(
            """
            UPDATE carts
            SET coupon_code = ?, tip_amount = ?, opt_out_cutlery = ?, cooking_instructions = ?, updated_at = ?
            WHERE user_id = ?
            """,
            (coupon, tip, cutlery, instructions, now, uid),
        )
    return get_cart_state(uid)


@router.delete("", response_model=CartResponse)
def clear_cart(
    user: AuthenticatedUser = Depends(
        require_permission(Permission.CUSTOMER_MANAGE_CART)
    ),
) -> CartResponse:
    uid = str(user.id)
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        conn.execute("DELETE FROM cart_items WHERE user_id = ?", (uid,))
        conn.execute(
            "UPDATE carts SET restaurant_id = NULL, coupon_code = NULL, tip_amount = 0, cooking_instructions = '', updated_at = ? WHERE user_id = ?",
            (now, uid),
        )
    return get_cart_state(uid)
