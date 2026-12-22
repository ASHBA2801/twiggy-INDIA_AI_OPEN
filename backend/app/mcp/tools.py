"""Customer MCP tool catalog, execution engine, resources, and prompts.

All 14 customer tools execute strictly within the authenticated user's own personal
customer context and verify `can_invoke_mcp_tool(user.account_type, tool_name)`.

Safety rules:
- `place_order` and `cancel_order` require `confirm=true`. Calling them with `confirm`
  omitted or `false` returns a non-mutating confirmation preview with `confirmation_required=true`.
- Cross-user order references return the uniform refusal:
  "I'm sorry, I can't access other user's data."
- Customer tracking payloads expose ONLY `delivery_partner_name` and `delivery_vehicle`
  (never partner IDs, phone numbers, or directory lists), and hide GPS before pickup.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from fastapi import HTTPException

from app.agent.guardrails import CROSS_USER_REFUSAL
from app.agent.recommendation_service import (
    GenieFoodFilters,
    load_user_recommendation_context,
    recommend_food,
)
from app.core.security import AuthenticatedUser
from app.database.db import get_connection
from app.mcp.authorization import ALL_CUSTOMER_MCP_TOOLS, can_invoke_mcp_tool
from app.modules.carts.router import (
    COUPONS,
    get_cart_state,
    set_cart_item_for_user,
)
from app.modules.customers.allergens import (
    get_user_allergen_profile,
    match_dish_allergens,
    normalize_string_list,
)
from app.modules.delivery_partners.assignment_service import (
    rebalance_ready_orders_waitlist,
)
from app.modules.delivery_partners.location_hub import location_hub
from app.modules.orders.router import (
    _fetch_order_row,
    _serialize_order,
    place_order_for_user,
)
from app.modules.restaurants.inventory_service import (
    compute_sellable_stock,
    release_stock_on_order_cancelled,
)
from app.modules.restaurants.nutrition_agent import derive_dietary_tags_for_existing_dish
from app.modules.restaurants.qr import release_order_qr_key
from app.modules.support.service import create_support_ticket_for_user
from app.modules.restaurants.router import (
    _get_user_coords_and_favs,
    _serialize_restaurant,
)

VALID_ISSUE_CATEGORIES = (
    "FOOD_QUALITY",
    "MISSING_ITEM",
    "DAMAGED_PACKAGING",
    "WRONG_ORDER",
    "LATE_DELIVERY",
    "OTHER",
)
VALID_RESOLUTIONS = ("REFUND", "REPLACEMENT", "QUALITY_AUDIT")
VALID_DIETS = ("ANY", "VEG", "VEGAN", "HIGH_PROTEIN", "EGGETARIAN")
VALID_SPICE_LEVELS = ("MILD", "MEDIUM", "HOT")
VALID_PAYMENT_METHODS = ("UPI", "CARD", "COD")


class MCPToolExecutionError(Exception):
    """Structured error surfaced as an MCP tool result with `isError=true`."""

    def __init__(self, message: str, *, code: str = "tool_error") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


class MCPToolUnauthorizedError(MCPToolExecutionError):
    """Raised when an account is not permitted to invoke a requested tool."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="unauthorized_tool")


@dataclass(frozen=True)
class MCPToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]
    read_only: bool = False
    requires_confirmation: bool = False

    def to_mcp_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.input_schema,
            "annotations": {
                "readOnlyHint": self.read_only,
                "destructiveHint": self.name in ("cancel_order", "clear_cart"),
                "confirmationRequired": self.requires_confirmation,
            },
        }


MCP_TOOL_SPECS: tuple[MCPToolSpec, ...] = (
    MCPToolSpec(
        name="search_restaurants",
        description=(
            "Search, filter, and sort open restaurants near the authenticated customer's default "
            "delivery address. Supports cuisine, veg_only, min_rating, max_cost_for_two, "
            "max_delivery_time, and sort_by."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search keyword matching restaurant name, cuisine, locality, or dish name."},
                "cuisine": {"type": "string", "description": "Filter by cuisine tag (e.g. South Indian, North Indian, Bowls)."},
                "veg_only": {"type": "boolean", "description": "If true, return pure vegetarian restaurants only."},
                "min_rating": {"type": "number", "minimum": 0, "maximum": 5, "description": "Minimum restaurant rating."},
                "max_cost_for_two": {"type": "integer", "minimum": 50, "description": "Maximum cost for two in INR."},
                "max_delivery_time": {"type": "integer", "minimum": 5, "description": "Maximum delivery time in minutes."},
                "sort_by": {
                    "type": "string",
                    "enum": ["relevance", "distance", "rating", "price_low", "price_high", "delivery_time"],
                    "description": "Sort order for matching restaurants.",
                },
                "limit": {"type": "integer", "minimum": 1, "maximum": 20, "description": "Max restaurants to return (default 10)."},
            },
            "additionalProperties": False,
        },
        read_only=True,
    ),
    MCPToolSpec(
        name="get_menu",
        description=(
            "Fetch a restaurant's menu with full ingredients, macros, dietary tags, live stock, "
            "and personal allergen warnings. If restaurant_id is omitted, searches matching dishes "
            "across all open restaurants."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "restaurant_id": {"type": "string", "description": "Optional restaurant ID (e.g. rest-vidyarthi-tiffin)."},
                "dish_query": {"type": "string", "description": "Optional dish keyword when searching across menus."},
                "veg_only": {"type": "boolean", "description": "If true, include vegetarian dishes only."},
                "max_price": {"type": "integer", "minimum": 20, "description": "Maximum dish price in INR."},
                "min_protein_g": {"type": "integer", "minimum": 1, "description": "Minimum protein in grams."},
                "spice_level": {"type": "string", "enum": ["MILD", "MEDIUM", "HOT"], "description": "Desired spice level."},
                "limit": {"type": "integer", "minimum": 1, "maximum": 30, "description": "Max dishes to return when searching across menus."},
            },
            "additionalProperties": False,
        },
        read_only=True,
    ),
    MCPToolSpec(
        name="add_to_cart",
        description=(
            "Add, update quantity, or remove (quantity=0) a dish in the customer's personal cart. "
            "Returns updated cart state with bill and allergen warnings."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "menu_item_id": {"type": "string", "description": "ID of the menu item to add/update."},
                "quantity": {"type": "integer", "minimum": 0, "maximum": 30, "description": "Target quantity (0 removes item)."},
                "replace_restaurant": {"type": "boolean", "description": "Set true to clear existing items from a different restaurant."},
                "allergen_note": {"type": "string", "maxLength": 300, "description": "Optional per-dish allergen note for the kitchen."},
            },
            "required": ["menu_item_id", "quantity"],
            "additionalProperties": False,
        },
        read_only=False,
    ),
    MCPToolSpec(
        name="view_cart",
        description="View the customer's current personal cart, itemized bill, allergen warnings, and available coupons.",
        input_schema={
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
        read_only=True,
    ),
    MCPToolSpec(
        name="preview_order",
        description=(
            "Non-mutating checkout preview verifying cart items, live stock, saved delivery address, "
            "allergen warnings, ETA, and final bill before calling place_order."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "address_id": {"type": "string", "description": "Optional saved address ID (defaults to customer's default address)."},
                "payment_method": {"type": "string", "enum": ["UPI", "CARD", "COD"], "description": "Preferred payment method (default UPI)."},
            },
            "additionalProperties": False,
        },
        read_only=True,
    ),
    MCPToolSpec(
        name="place_order",
        description=(
            "Place an order from the customer's personal cart. SAFETY GATE: confirm MUST be true "
            "to actually place the order. If confirm is false or omitted, returns a confirmation "
            "preview without modifying orders or cart."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "address_id": {"type": "string", "description": "Optional saved address ID (defaults to customer's default address)."},
                "payment_method": {"type": "string", "enum": ["UPI", "CARD", "COD"], "description": "Payment method (UPI, CARD, or COD)."},
                "item_allergen_notes": {
                    "type": "object",
                    "description": "Optional map of menu_item_id to allergen note string.",
                    "additionalProperties": {"type": "string"},
                },
                "confirm": {
                    "type": "boolean",
                    "description": "Must be explicitly true after the customer approves the previewed order.",
                },
            },
            "additionalProperties": False,
        },
        read_only=False,
        requires_confirmation=True,
    ),
    MCPToolSpec(
        name="track_order",
        description=(
            "Track one of the authenticated customer's own orders. If order_id is omitted, returns "
            "the latest active order (or most recent order). Partner GPS is only live after pickup."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "order_id": {"type": "string", "description": "Optional own order ID (e.g. TWG-1234ABCD)."},
            },
            "additionalProperties": False,
        },
        read_only=True,
    ),
    MCPToolSpec(
        name="cancel_order",
        description=(
            "Cancel an eligible order owned by the customer (only while CONFIRMED or PREPARING). "
            "SAFETY GATE: confirm MUST be true to cancel; otherwise returns a confirmation preview."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "order_id": {"type": "string", "description": "Own order ID to cancel."},
                "confirm": {
                    "type": "boolean",
                    "description": "Must be explicitly true after the customer confirms cancellation.",
                },
            },
            "required": ["order_id"],
            "additionalProperties": False,
        },
        read_only=False,
        requires_confirmation=True,
    ),
    MCPToolSpec(
        name="manage_cart_options",
        description="Update cart coupon_code (TWIGGY50, HERB20, FREEDEL, or empty string to clear), tip_amount, opt_out_cutlery, or cooking_instructions.",
        input_schema={
            "type": "object",
            "properties": {
                "coupon_code": {"type": "string", "description": "Coupon code to apply (empty string clears coupon)."},
                "tip_amount": {"type": "integer", "minimum": 0, "maximum": 500, "description": "Delivery partner tip in INR."},
                "opt_out_cutlery": {"type": "boolean", "description": "Whether to opt out of disposable cutlery."},
                "cooking_instructions": {"type": "string", "maxLength": 250, "description": "Kitchen instructions."},
            },
            "additionalProperties": False,
        },
        read_only=False,
    ),
    MCPToolSpec(
        name="clear_cart",
        description="Remove all items and reset options in the customer's personal cart.",
        input_schema={
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
        read_only=False,
    ),
    MCPToolSpec(
        name="reorder_past_order",
        description="Reload available dishes from one of the customer's own past orders (or latest delivered order) into the cart.",
        input_schema={
            "type": "object",
            "properties": {
                "order_id": {"type": "string", "description": "Optional past own order ID. Defaults to latest delivered order."},
                "replace_restaurant": {"type": "boolean", "description": "Replace existing cart if from another restaurant (default true)."},
            },
            "additionalProperties": False,
        },
        read_only=False,
    ),
    MCPToolSpec(
        name="submit_review",
        description="Submit a star rating (1-5) and food review for one of the customer's own orders, updating restaurant and dish ratings.",
        input_schema={
            "type": "object",
            "properties": {
                "order_id": {"type": "string", "description": "Own order ID being reviewed."},
                "rating": {"type": "integer", "minimum": 1, "maximum": 5, "description": "Star rating from 1 (worst) to 5 (best)."},
                "comment": {"type": "string", "minLength": 3, "maxLength": 600, "description": "Review text."},
                "dish_highlight": {"type": "string", "maxLength": 120, "description": "Optional dish name highlighted in the review."},
                "menu_item_id": {"type": "string", "description": "Optional menu item ID for updating dish rating."},
            },
            "required": ["order_id", "rating", "comment"],
            "additionalProperties": False,
        },
        read_only=False,
    ),
    MCPToolSpec(
        name="report_order_issue",
        description="Create a customer support ticket for an issue with one of the customer's own orders.",
        input_schema={
            "type": "object",
            "properties": {
                "order_id": {"type": "string", "description": "Own order ID affected by the issue."},
                "issue_category": {
                    "type": "string",
                    "enum": list(VALID_ISSUE_CATEGORIES),
                    "description": "Category of the order issue.",
                },
                "requested_resolution": {
                    "type": "string",
                    "enum": list(VALID_RESOLUTIONS),
                    "description": "Preferred resolution.",
                },
                "description": {"type": "string", "minLength": 5, "maxLength": 600, "description": "Clear description of what went wrong."},
            },
            "required": ["order_id", "issue_category", "requested_resolution", "description"],
            "additionalProperties": False,
        },
        read_only=False,
    ),
    MCPToolSpec(
        name="update_profile_preferences",
        description="Update the authenticated customer's dietary preference, spice level, default budget, allergens, custom allergen ingredients, or toggle a favourite restaurant.",
        input_schema={
            "type": "object",
            "properties": {
                "diet_preference": {"type": "string", "enum": list(VALID_DIETS), "description": "Dietary preference."},
                "spice_level": {"type": "string", "enum": list(VALID_SPICE_LEVELS), "description": "Preferred spice level."},
                "default_budget": {"type": "integer", "minimum": 100, "maximum": 5000, "description": "Default meal budget in INR."},
                "allergens": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Replace list of standard allergens to flag (e.g. Dairy, Peanuts, Gluten).",
                },
                "allergen_ingredients": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Replace list of specific allergen ingredients to flag (e.g. Ghee, Coconut).",
                },
                "toggle_favourite_restaurant_id": {"type": "string", "description": "Restaurant ID to add/remove from favourites."},
            },
            "additionalProperties": False,
        },
        read_only=False,
    ),
)

MCP_TOOL_SPEC_BY_NAME: dict[str, MCPToolSpec] = {
    spec.name: spec for spec in MCP_TOOL_SPECS
}


def list_mcp_tool_specs(user: AuthenticatedUser | None = None) -> list[MCPToolSpec]:
    if user is None:
        return list(MCP_TOOL_SPECS)
    return [
        spec
        for spec in MCP_TOOL_SPECS
        if can_invoke_mcp_tool(user.account_type, spec.name)
    ]


def _resolve_address_row(user_id: str, address_id: str | None) -> Any:
    with get_connection() as conn:
        if address_id:
            row = conn.execute(
                "SELECT * FROM customer_addresses WHERE id = ? AND user_id = ?",
                (str(address_id).strip(), user_id),
            ).fetchone()
            if row is None:
                # Distinguish cross-user reference from unknown ID without leaking address details
                other = conn.execute(
                    "SELECT user_id FROM customer_addresses WHERE id = ?",
                    (str(address_id).strip(),),
                ).fetchone()
                if other is not None and str(other["user_id"]) != user_id:
                    raise MCPToolExecutionError(CROSS_USER_REFUSAL, code="cross_user_denied")
                raise MCPToolExecutionError("Selected delivery address was not found.")
            return row

        row = conn.execute(
            """
            SELECT * FROM customer_addresses
            WHERE user_id = ?
            ORDER BY is_default DESC, created_at ASC
            LIMIT 1
            """,
            (user_id,),
        ).fetchone()
    if row is None:
        raise MCPToolExecutionError(
            "No saved delivery address found. Please add an address in your Twiggy profile first."
        )
    return row


def _build_order_preview(user_id: str, args: dict[str, Any]) -> dict[str, Any]:
    cart = get_cart_state(user_id)
    if not cart.items or not cart.restaurant_id:
        raise MCPToolExecutionError(
            "Your cart is empty. Add items using add_to_cart before previewing an order."
        )

    payment_method = str(args.get("payment_method") or "UPI").strip().upper()
    if payment_method not in VALID_PAYMENT_METHODS:
        raise MCPToolExecutionError(
            f"payment_method must be one of {', '.join(VALID_PAYMENT_METHODS)}."
        )

    addr = _resolve_address_row(user_id, args.get("address_id"))
    with get_connection() as conn:
        rest = conn.execute(
            "SELECT id, name, locality, delivery_time_mins, is_open FROM restaurants WHERE id = ?",
            (cart.restaurant_id,),
        ).fetchone()
        if rest is None:
            raise MCPToolExecutionError("Restaurant in cart is no longer available.")
        stock_issues: list[str] = []
        for item in cart.items:
            mi = conn.execute(
                "SELECT stock_quantity, manual_out_of_stock, is_available, name FROM menu_items WHERE id = ?",
                (item.menu_item_id,),
            ).fetchone()
            if mi is None:
                stock_issues.append(f"{item.name} is no longer on the menu.")
            else:
                avail = compute_sellable_stock(mi)
                if avail < item.quantity:
                    stock_issues.append(
                        f"Only {avail} serving(s) of {mi['name']} left in stock (cart has {item.quantity})."
                    )

    allergen_warnings = [
        {"menu_item_id": i.menu_item_id, "name": i.name, "matched_allergens": i.matched_allergens}
        for i in cart.items
        if i.has_allergen_warning
    ]
    return {
        "restaurant_id": str(rest["id"]),
        "restaurant_name": str(rest["name"]),
        "restaurant_locality": str(rest["locality"]),
        "estimated_delivery_mins": int(rest["delivery_time_mins"]),
        "payment_method": payment_method,
        "address": {
            "id": str(addr["id"]),
            "label": str(addr["label"]),
            "line1": str(addr["line1"]),
            "area": str(addr["area"]),
            "city": str(addr["city"]),
            "pincode": str(addr["pincode"]),
        },
        "items": [i.model_dump() for i in cart.items],
        "coupon_code": cart.coupon_code,
        "coupon_error": cart.coupon_error,
        "bill": cart.bill.model_dump(),
        "allergen_warnings": allergen_warnings,
        "stock_issues": stock_issues,
        "can_place_order": len(stock_issues) == 0,
        "next_step": "Ask the customer to confirm, then call place_order with confirm=true.",
    }


def _get_owned_order_row(user_id: str, order_id: str) -> Any:
    clean_id = str(order_id or "").strip().upper()
    if not clean_id:
        raise MCPToolExecutionError("order_id is required.")
    row = _fetch_order_row(clean_id)
    if row is None:
        raise MCPToolExecutionError(f"Order '{clean_id}' was not found.")
    if str(row["user_id"]) != user_id:
        raise MCPToolExecutionError(CROSS_USER_REFUSAL, code="cross_user_denied")
    return row


def _exec_search_restaurants(user_id: str, args: dict[str, Any]) -> dict[str, Any]:
    user_lat, user_lng, favs = _get_user_coords_and_favs(user_id)
    query = str(args.get("query") or "").strip()
    cuisine = str(args.get("cuisine") or "").strip()
    veg_only = bool(args.get("veg_only", False))
    min_rating = args.get("min_rating")
    max_cost = args.get("max_cost_for_two")
    max_time = args.get("max_delivery_time")
    sort_by = str(args.get("sort_by") or "relevance").strip()
    limit = max(1, min(20, int(args.get("limit") or 10)))

    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM restaurants WHERE is_open = 1").fetchall()
        dish_hits: set[str] = set()
        if query:
            term = f"%{query.lower()}%"
            matched = conn.execute(
                """
                SELECT DISTINCT restaurant_id FROM menu_items
                WHERE LOWER(name) LIKE ? OR LOWER(description) LIKE ? OR LOWER(ingredients_json) LIKE ?
                """,
                (term, term, term),
            ).fetchall()
            dish_hits = {str(r["restaurant_id"]) for r in matched}

    results = [_serialize_restaurant(row, user_lat, user_lng, favs) for row in rows]
    if veg_only:
        results = [r for r in results if r.is_pure_veg]
    if cuisine:
        c_low = cuisine.lower()
        results = [r for r in results if any(c_low in tag.lower() for tag in r.cuisine_tags)]
    if min_rating is not None:
        results = [r for r in results if r.rating >= float(min_rating)]
    if max_cost is not None:
        results = [r for r in results if r.cost_for_two <= int(max_cost)]
    if max_time is not None:
        results = [r for r in results if r.delivery_time_mins <= int(max_time)]
    if query:
        q_low = query.lower()
        results = [
            r
            for r in results
            if q_low in r.name.lower()
            or q_low in r.locality.lower()
            or any(q_low in tag.lower() for tag in r.cuisine_tags)
            or r.id in dish_hits
        ]

    if sort_by == "distance":
        results.sort(key=lambda r: (r.distance_km, -r.rating))
    elif sort_by == "rating":
        results.sort(key=lambda r: (-r.rating, r.distance_km))
    elif sort_by == "price_low":
        results.sort(key=lambda r: (r.cost_for_two, -r.rating))
    elif sort_by == "price_high":
        results.sort(key=lambda r: (-r.cost_for_two, -r.rating))
    elif sort_by == "delivery_time":
        results.sort(key=lambda r: (r.delivery_time_mins, r.distance_km))
    else:
        results.sort(
            key=lambda r: (
                0 if r.is_favourite else 1,
                round(r.distance_km * 0.45 - r.rating * 1.2, 3),
            )
        )

    trimmed = results[:limit]
    return {
        "count": len(trimmed),
        "total_matching": len(results),
        "restaurants": [r.model_dump() for r in trimmed],
    }


def _exec_get_menu(user_id: str, args: dict[str, Any]) -> dict[str, Any]:
    restaurant_id = str(args.get("restaurant_id") or "").strip()
    dish_query = str(args.get("dish_query") or "").strip()
    veg_only = args.get("veg_only")
    max_price = args.get("max_price")
    min_protein_g = args.get("min_protein_g")
    spice_level = str(args.get("spice_level") or "").strip().upper() or None
    limit = max(1, min(30, int(args.get("limit") or 10)))

    if restaurant_id:
        with get_connection() as conn:
            rest = conn.execute(
                "SELECT id, name, locality, rating, delivery_time_mins, cost_for_two, is_pure_veg, is_open FROM restaurants WHERE id = ?",
                (restaurant_id,),
            ).fetchone()
            if rest is None:
                raise MCPToolExecutionError(f"Restaurant '{restaurant_id}' not found.")
            item_rows = conn.execute(
                "SELECT * FROM menu_items WHERE restaurant_id = ? ORDER BY is_bestseller DESC, name ASC",
                (restaurant_id,),
            ).fetchall()
            profile_allergens, profile_allergen_ingredients = get_user_allergen_profile(
                conn, user_id
            )

        items: list[dict[str, Any]] = []
        for item in item_rows:
            if veg_only is True and not bool(item["is_veg"]):
                continue
            if max_price is not None and int(item["price"]) > int(max_price):
                continue
            if min_protein_g is not None and int(item["protein_g"] or 0) < int(min_protein_g):
                continue
            if spice_level and str(item["spice_level"] or "").upper() != spice_level:
                continue
            if dish_query:
                ql = dish_query.lower()
                if (
                    ql not in str(item["name"]).lower()
                    and ql not in str(item["description"]).lower()
                    and ql not in str(item["category"]).lower()
                ):
                    continue
            raw_ingredients = json.loads(item["ingredients_json"]) if item["ingredients_json"] else []
            raw_allergens = json.loads(item["allergens_json"]) if item["allergens_json"] else []
            raw_tags = json.loads(item["dietary_tags_json"] or "[]")
            if not raw_tags:
                raw_tags = derive_dietary_tags_for_existing_dish(
                    is_veg=bool(item["is_veg"]),
                    allergens=raw_allergens,
                    ingredients=raw_ingredients,
                    calories=int(item["calories"] or 0),
                    protein_g=int(item["protein_g"] or 0),
                    carbs_g=int(item["carbs_g"] or 0),
                    fiber_g=int(item["fiber_g"] or 3),
                )
            matched = match_dish_allergens(
                raw_ingredients, raw_allergens, profile_allergens, profile_allergen_ingredients
            )
            sellable = compute_sellable_stock(item)
            items.append(
                {
                    "id": str(item["id"]),
                    "restaurant_id": str(item["restaurant_id"]),
                    "category": str(item["category"]),
                    "name": str(item["name"]),
                    "description": str(item["description"]),
                    "price": int(item["price"]),
                    "is_veg": bool(item["is_veg"]),
                    "is_bestseller": bool(item["is_bestseller"]),
                    "spice_level": str(item["spice_level"]),
                    "calories": int(item["calories"]),
                    "protein_g": int(item["protein_g"]),
                    "carbs_g": int(item["carbs_g"]),
                    "fat_g": int(item["fat_g"]),
                    "fiber_g": int(item["fiber_g"] or 0),
                    "rating": float(item["rating"]),
                    "ingredients": raw_ingredients,
                    "allergens": raw_allergens,
                    "dietary_tags": raw_tags,
                    "matched_allergens": matched,
                    "has_allergen_warning": bool(matched),
                    "is_available": sellable > 0,
                    "available_stock": sellable,
                }
            )
        return {
            "restaurant": {
                "id": str(rest["id"]),
                "name": str(rest["name"]),
                "locality": str(rest["locality"]),
                "rating": float(rest["rating"]),
                "delivery_time_mins": int(rest["delivery_time_mins"]),
                "cost_for_two": int(rest["cost_for_two"]),
                "is_pure_veg": bool(rest["is_pure_veg"]),
                "is_open": bool(rest["is_open"]),
            },
            "count": len(items),
            "menu_items": items,
        }

    # Cross-restaurant personalized dish search
    ctx = load_user_recommendation_context(user_id)
    filters = GenieFoodFilters(
        search_query=dish_query or None,
        veg_only=True if veg_only is True else None,
        max_price=int(max_price) if max_price is not None else None,
        min_protein_g=int(min_protein_g) if min_protein_g is not None else None,
        spice_level=spice_level,
        exclude_allergens=list(ctx.allergens) + list(ctx.allergen_ingredients),
    )
    recs, applied = recommend_food(ctx, filters, limit=limit)
    return {
        "count": len(recs),
        "applied_filters": applied,
        "dishes": [r.to_dict() for r in recs],
    }


def _exec_add_to_cart(user_id: str, args: dict[str, Any]) -> dict[str, Any]:
    menu_item_id = str(args.get("menu_item_id") or "").strip()
    if not menu_item_id:
        raise MCPToolExecutionError("menu_item_id is required.")
    if "quantity" not in args:
        raise MCPToolExecutionError("quantity is required.")
    try:
        quantity = int(args["quantity"])
    except (TypeError, ValueError) as exc:
        raise MCPToolExecutionError("quantity must be an integer.") from exc
    if quantity < 0 or quantity > 30:
        raise MCPToolExecutionError("quantity must be between 0 and 30.")

    cart = set_cart_item_for_user(
        user_id,
        menu_item_id,
        quantity,
        replace_restaurant=bool(args.get("replace_restaurant", False)),
        allergen_note=args.get("allergen_note"),
    )
    return {
        "cart": cart.model_dump(),
        "available_coupons": [
            {"code": code, **meta} for code, meta in COUPONS.items()
        ],
    }


def _exec_view_cart(user_id: str, _args: dict[str, Any]) -> dict[str, Any]:
    cart = get_cart_state(user_id)
    return {
        "cart": cart.model_dump(),
        "available_coupons": [
            {"code": code, **meta} for code, meta in COUPONS.items()
        ],
    }


def _exec_preview_order(user_id: str, args: dict[str, Any]) -> dict[str, Any]:
    return _build_order_preview(user_id, args)


def _exec_place_order(user_id: str, args: dict[str, Any]) -> dict[str, Any]:
    confirmed = args.get("confirm") is True
    preview = _build_order_preview(user_id, args)
    if not confirmed:
        return {
            "status": "confirmation_required",
            "confirmation_required": True,
            "preview": preview,
            "message": (
                "Order NOT placed yet. Present this bill & address summary to the customer "
                "and re-call place_order with confirm=true only after explicit confirmation."
            ),
        }

    if not preview["can_place_order"]:
        raise MCPToolExecutionError(
            "Cannot place order due to stock issues: " + "; ".join(preview["stock_issues"])
        )

    item_notes = args.get("item_allergen_notes")
    if item_notes is not None and not isinstance(item_notes, dict):
        raise MCPToolExecutionError("item_allergen_notes must be an object mapping menu_item_id to string.")

    order = place_order_for_user(
        user_id=user_id,
        address_id=preview["address"]["id"],
        payment_method=preview["payment_method"],
        item_allergen_notes=item_notes,
    )
    return {
        "status": "order_placed",
        "confirmation_required": False,
        "order": order.model_dump(),
    }


def _exec_track_order(user_id: str, args: dict[str, Any]) -> dict[str, Any]:
    order_id = str(args.get("order_id") or "").strip().upper()
    if order_id:
        row = _get_owned_order_row(user_id, order_id)
    else:
        with get_connection() as conn:
            active_row = conn.execute(
                """
                SELECT id FROM orders
                WHERE user_id = ? AND status NOT IN ('DELIVERED', 'CANCELLED')
                ORDER BY placed_at DESC
                LIMIT 1
                """,
                (user_id,),
            ).fetchone()
            target_row = active_row or conn.execute(
                """
                SELECT id FROM orders
                WHERE user_id = ?
                ORDER BY placed_at DESC
                LIMIT 1
                """,
                (user_id,),
            ).fetchone()
        if target_row is None:
            return {"order": None, "message": "You have no orders yet."}
        row = _fetch_order_row(str(target_row["id"]))

    order = _serialize_order(row)
    payload: dict[str, Any] = order.model_dump()
    if order.package_tracking_live and row["partner_current_lat"] is not None:
        payload["live_location"] = {
            "lat": float(row["partner_current_lat"]),
            "lng": float(row["partner_current_lng"]),
        }
    else:
        payload["live_location"] = None
    return {"order": payload}


def _exec_cancel_order(user_id: str, args: dict[str, Any]) -> dict[str, Any]:
    order_id = str(args.get("order_id") or "").strip().upper()
    if not order_id:
        raise MCPToolExecutionError("order_id is required.")
    row = _get_owned_order_row(user_id, order_id)
    current_status = str(row["status"])
    if current_status not in ("CONFIRMED", "PREPARING"):
        raise MCPToolExecutionError(
            f"Order {order_id} is currently {current_status} and can no longer be cancelled."
        )

    confirmed = args.get("confirm") is True
    if not confirmed:
        return {
            "status": "confirmation_required",
            "confirmation_required": True,
            "order_id": order_id,
            "restaurant_name": str(row["restaurant_name"]),
            "current_status": current_status,
            "grand_total": int(row["grand_total"]),
            "message": (
                "Order NOT cancelled yet. Confirm with the customer and call cancel_order "
                "with confirm=true."
            ),
        }

    now_iso = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        conn.execute(
            "UPDATE orders SET status = 'CANCELLED', dispatch_status = 'CANCELLED', assigned_partner_id = NULL, updated_at = ? WHERE id = ? AND user_id = ?",
            (now_iso, order_id, user_id),
        )
        conn.execute(
            "UPDATE delivery_partner_notifications SET status = 'CANCELLED' WHERE order_id = ?",
            (order_id,),
        )
        release_stock_on_order_cancelled(conn, order_id, now_iso)
        release_order_qr_key(conn, order_id, "CANCELLED", now_iso)
        rebalance_ready_orders_waitlist(conn, now_iso)
        location_hub.notify_order(order_id)

    updated = _serialize_order(_fetch_order_row(order_id))
    return {
        "status": "order_cancelled",
        "confirmation_required": False,
        "order": updated.model_dump(),
    }


def _exec_manage_cart_options(user_id: str, args: dict[str, Any]) -> dict[str, Any]:
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        cart = conn.execute("SELECT * FROM carts WHERE user_id = ?", (user_id,)).fetchone()
        if cart is None:
            conn.execute(
                """
                INSERT INTO carts (user_id, restaurant_id, coupon_code, tip_amount, opt_out_cutlery, cooking_instructions, updated_at)
                VALUES (?, NULL, NULL, 0, 0, '', ?)
                """,
                (user_id, now_iso),
            )
            cart = conn.execute("SELECT * FROM carts WHERE user_id = ?", (user_id,)).fetchone()

        if "coupon_code" in args and args["coupon_code"] is not None:
            raw_coupon = str(args["coupon_code"]).strip().upper()
            coupon = raw_coupon or None
        else:
            coupon = cart["coupon_code"]

        tip = int(cart["tip_amount"])
        if "tip_amount" in args and args["tip_amount"] is not None:
            tip = int(args["tip_amount"])
            if tip < 0 or tip > 500:
                raise MCPToolExecutionError("tip_amount must be between 0 and 500.")

        cutlery = int(cart["opt_out_cutlery"])
        if "opt_out_cutlery" in args and args["opt_out_cutlery"] is not None:
            cutlery = 1 if bool(args["opt_out_cutlery"]) else 0

        instructions = str(cart["cooking_instructions"])
        if "cooking_instructions" in args and args["cooking_instructions"] is not None:
            instructions = str(args["cooking_instructions"]).strip()[:250]

        conn.execute(
            """
            UPDATE carts
            SET coupon_code = ?, tip_amount = ?, opt_out_cutlery = ?, cooking_instructions = ?, updated_at = ?
            WHERE user_id = ?
            """,
            (coupon, tip, cutlery, instructions, now_iso, user_id),
        )
    return {"cart": get_cart_state(user_id).model_dump()}


def _exec_clear_cart(user_id: str, _args: dict[str, Any]) -> dict[str, Any]:
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        conn.execute("DELETE FROM cart_items WHERE user_id = ?", (user_id,))
        conn.execute(
            "UPDATE carts SET restaurant_id = NULL, coupon_code = NULL, tip_amount = 0, cooking_instructions = '', updated_at = ? WHERE user_id = ?",
            (now_iso, user_id),
        )
    return {"cart": get_cart_state(user_id).model_dump(), "cleared": True}


def _exec_reorder_past_order(user_id: str, args: dict[str, Any]) -> dict[str, Any]:
    order_id = str(args.get("order_id") or "").strip().upper()
    replace_rest = bool(args.get("replace_restaurant", True))
    if order_id:
        row = _get_owned_order_row(user_id, order_id)
    else:
        with get_connection() as conn:
            found = conn.execute(
                """
                SELECT id FROM orders
                WHERE user_id = ? AND status = 'DELIVERED'
                ORDER BY placed_at DESC
                LIMIT 1
                """,
                (user_id,),
            ).fetchone()
            if found is None:
                found = conn.execute(
                    "SELECT id FROM orders WHERE user_id = ? ORDER BY placed_at DESC LIMIT 1",
                    (user_id,),
                ).fetchone()
        if found is None:
            raise MCPToolExecutionError("No past orders found to reorder.")
        row = _fetch_order_row(str(found["id"]))

    items_snapshot = json.loads(row["items_snapshot_json"] or "[]")
    loaded: list[str] = []
    skipped: list[str] = []
    for idx, item in enumerate(items_snapshot):
        mid = str(item.get("menu_item_id") or "")
        qty = max(1, int(item.get("quantity") or 1))
        name = str(item.get("name") or mid)
        try:
            set_cart_item_for_user(
                user_id,
                mid,
                qty,
                replace_restaurant=(replace_rest and idx == 0 and len(loaded) == 0),
                allergen_note=str(item.get("allergen_note") or "") or None,
            )
            loaded.append(f"{qty}x {name}")
        except HTTPException as exc:
            skipped.append(f"{name} ({exc.detail})")

    if not loaded:
        raise MCPToolExecutionError(
            "None of the dishes from that past order could be added: " + "; ".join(skipped)
        )
    return {
        "source_order_id": str(row["id"]),
        "restaurant_name": str(row["restaurant_name"]),
        "loaded_items": loaded,
        "skipped_items": skipped,
        "cart": get_cart_state(user_id).model_dump(),
    }


def _exec_submit_review(user_id: str, args: dict[str, Any]) -> dict[str, Any]:
    order_id = str(args.get("order_id") or "").strip().upper()
    row = _get_owned_order_row(user_id, order_id)
    try:
        rating = int(args["rating"])
    except (KeyError, TypeError, ValueError) as exc:
        raise MCPToolExecutionError("rating must be an integer between 1 and 5.") from exc
    if rating < 1 or rating > 5:
        raise MCPToolExecutionError("rating must be between 1 and 5.")
    comment = str(args.get("comment") or "").strip()[:600]
    if len(comment) < 3:
        raise MCPToolExecutionError("comment must be at least 3 characters.")

    dish_highlight = str(args.get("dish_highlight") or "").strip()[:120]
    menu_item_id = str(args.get("menu_item_id") or "").strip() or None
    rest_id = str(row["restaurant_id"])
    review_id = f"rev-{uuid4().hex[:10]}"
    now_iso = datetime.now(timezone.utc).isoformat()

    with get_connection() as conn:
        user_row = conn.execute(
            "SELECT full_name, email FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        customer_name = (
            str(user_row["full_name"]).strip()
            if user_row and user_row["full_name"]
            else (str(user_row["email"]).split("@")[0] if user_row else "Twiggy Customer")
        )
        conn.execute(
            """
            INSERT INTO restaurant_reviews (
                id, restaurant_id, order_id, user_id, menu_item_id,
                customer_name, rating, dish_highlight, comment, raw_comment, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                review_id,
                rest_id,
                order_id,
                user_id,
                menu_item_id,
                customer_name,
                rating,
                dish_highlight,
                comment,
                comment,
                now_iso,
            ),
        )
        rest_row = conn.execute(
            "SELECT rating, rating_count FROM restaurants WHERE id = ?", (rest_id,)
        ).fetchone()
        if rest_row is not None:
            rc = max(0, int(rest_row["rating_count"] or 0))
            new_r = round(((float(rest_row["rating"] or 4.0) * rc) + rating) / (rc + 1), 2)
            conn.execute(
                "UPDATE restaurants SET rating = ?, rating_count = ? WHERE id = ?",
                (new_r, rc + 1, rest_id),
            )
        if menu_item_id:
            mi_row = conn.execute(
                "SELECT rating, rating_count FROM menu_items WHERE id = ?", (menu_item_id,)
            ).fetchone()
            if mi_row is not None:
                mc = max(0, int(mi_row["rating_count"] or 0))
                new_m = round(((float(mi_row["rating"] or 4.0) * mc) + rating) / (mc + 1), 2)
                conn.execute(
                    "UPDATE menu_items SET rating = ?, rating_count = ? WHERE id = ?",
                    (new_m, mc + 1, menu_item_id),
                )

    from app.core.cache import invalidate_restaurant_cache

    invalidate_restaurant_cache(rest_id)
    return {
        "review_id": review_id,
        "order_id": order_id,
        "restaurant_id": rest_id,
        "restaurant_name": str(row["restaurant_name"]),
        "rating": rating,
        "dish_highlight": dish_highlight,
        "comment": comment,
    }


def _exec_report_order_issue(user_id: str, args: dict[str, Any]) -> dict[str, Any]:
    order_id = str(args.get("order_id") or "").strip().upper()
    row = _get_owned_order_row(user_id, order_id)
    category = str(args.get("issue_category") or "").strip().upper()
    if category not in VALID_ISSUE_CATEGORIES:
        raise MCPToolExecutionError(
            f"issue_category must be one of {', '.join(VALID_ISSUE_CATEGORIES)}."
        )
    resolution = str(args.get("requested_resolution") or "").strip().upper()
    if resolution not in VALID_RESOLUTIONS:
        raise MCPToolExecutionError(
            f"requested_resolution must be one of {', '.join(VALID_RESOLUTIONS)}."
        )
    description = str(args.get("description") or "").strip()[:600]
    if len(description) < 5:
        raise MCPToolExecutionError("description must be at least 5 characters.")

    ticket = create_support_ticket_for_user(
        user_id,
        order_id=order_id,
        issue_category=category,
        requested_resolution=resolution,
        description=description,
        raw_message=description,
    )
    return {
        "ticket_id": ticket.id,
        "order_id": ticket.order_id,
        "issue_category": ticket.issue_category,
        "requested_resolution": ticket.requested_resolution,
        "status": ticket.status,
        "description": ticket.description,
    }


def _exec_update_profile_preferences(user_id: str, args: dict[str, Any]) -> dict[str, Any]:
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        prof = conn.execute(
            "SELECT * FROM customer_profiles WHERE user_id = ?", (user_id,)
        ).fetchone()
        if prof is None:
            conn.execute(
                """
                INSERT INTO customer_profiles (
                    user_id, diet_preference, allergens_json, allergen_ingredients_json,
                    spice_level, default_budget, favourite_restaurant_ids_json, updated_at
                ) VALUES (?, 'ANY', '[]', '[]', 'MEDIUM', 450, '[]', ?)
                """,
                (user_id, now_iso),
            )
            prof = conn.execute(
                "SELECT * FROM customer_profiles WHERE user_id = ?", (user_id,)
            ).fetchone()

        diet = str(prof["diet_preference"])
        if "diet_preference" in args and args["diet_preference"] is not None:
            cand = str(args["diet_preference"]).strip().upper()
            if cand not in VALID_DIETS:
                raise MCPToolExecutionError(f"diet_preference must be one of {', '.join(VALID_DIETS)}.")
            diet = cand

        spice = str(prof["spice_level"])
        if "spice_level" in args and args["spice_level"] is not None:
            cand = str(args["spice_level"]).strip().upper()
            if cand not in VALID_SPICE_LEVELS:
                raise MCPToolExecutionError(f"spice_level must be one of {', '.join(VALID_SPICE_LEVELS)}.")
            spice = cand

        budget = int(prof["default_budget"] or 450)
        if "default_budget" in args and args["default_budget"] is not None:
            budget = int(args["default_budget"])
            if budget < 100 or budget > 5000:
                raise MCPToolExecutionError("default_budget must be between 100 and 5000.")

        allergens = json.loads(prof["allergens_json"] or "[]")
        if "allergens" in args and args["allergens"] is not None:
            if not isinstance(args["allergens"], list):
                raise MCPToolExecutionError("allergens must be an array of strings.")
            allergens = normalize_string_list([str(x) for x in args["allergens"]])

        allergen_ings = json.loads(prof["allergen_ingredients_json"] or "[]")
        if "allergen_ingredients" in args and args["allergen_ingredients"] is not None:
            if not isinstance(args["allergen_ingredients"], list):
                raise MCPToolExecutionError("allergen_ingredients must be an array of strings.")
            allergen_ings = normalize_string_list([str(x) for x in args["allergen_ingredients"]])

        favs = list(json.loads(prof["favourite_restaurant_ids_json"] or "[]"))
        toggle_rid = str(args.get("toggle_favourite_restaurant_id") or "").strip()
        if toggle_rid:
            rest = conn.execute(
                "SELECT id FROM restaurants WHERE id = ?", (toggle_rid,)
            ).fetchone()
            if rest is None:
                raise MCPToolExecutionError(f"Restaurant '{toggle_rid}' not found.")
            if toggle_rid in favs:
                favs = [x for x in favs if x != toggle_rid]
            else:
                favs.append(toggle_rid)

        conn.execute(
            """
            UPDATE customer_profiles
            SET diet_preference = ?, spice_level = ?, default_budget = ?,
                allergens_json = ?, allergen_ingredients_json = ?,
                favourite_restaurant_ids_json = ?, updated_at = ?
            WHERE user_id = ?
            """,
            (
                diet,
                spice,
                budget,
                json.dumps(allergens),
                json.dumps(allergen_ings),
                json.dumps(favs),
                now_iso,
                user_id,
            ),
        )

    from app.core.cache import invalidate_user_cache

    invalidate_user_cache(user_id)
    return {
        "diet_preference": diet,
        "spice_level": spice,
        "default_budget": budget,
        "allergens": allergens,
        "allergen_ingredients": allergen_ings,
        "favourite_restaurant_ids": favs,
    }


_TOOL_HANDLERS = {
    "search_restaurants": _exec_search_restaurants,
    "get_menu": _exec_get_menu,
    "add_to_cart": _exec_add_to_cart,
    "view_cart": _exec_view_cart,
    "preview_order": _exec_preview_order,
    "place_order": _exec_place_order,
    "track_order": _exec_track_order,
    "cancel_order": _exec_cancel_order,
    "manage_cart_options": _exec_manage_cart_options,
    "clear_cart": _exec_clear_cart,
    "reorder_past_order": _exec_reorder_past_order,
    "submit_review": _exec_submit_review,
    "report_order_issue": _exec_report_order_issue,
    "update_profile_preferences": _exec_update_profile_preferences,
}


def execute_mcp_tool(
    user: AuthenticatedUser,
    tool_name: str,
    arguments: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not user.is_active:
        raise MCPToolUnauthorizedError("Account is inactive.")
    if tool_name not in ALL_CUSTOMER_MCP_TOOLS or not can_invoke_mcp_tool(
        user.account_type, tool_name
    ):
        raise MCPToolUnauthorizedError(
            f"Tool '{tool_name}' is not permitted for this account."
        )
    handler = _TOOL_HANDLERS.get(tool_name)
    if handler is None:
        raise MCPToolUnauthorizedError(f"Unknown MCP tool '{tool_name}'.")

    safe_args = arguments if isinstance(arguments, dict) else {}
    try:
        return handler(str(user.id), safe_args)
    except HTTPException as exc:
        raise MCPToolExecutionError(str(exc.detail), code=f"http_{exc.status_code}") from exc


# --- User-scoped MCP Resources & Prompts ---

MCP_RESOURCES: tuple[dict[str, str], ...] = (
    {
        "uri": "twiggy://customer/profile",
        "name": "Customer Profile & Allergens",
        "description": "Authenticated customer's dietary preferences, allergens, budget, and saved addresses.",
        "mimeType": "application/json",
    },
    {
        "uri": "twiggy://customer/cart",
        "name": "Customer Cart",
        "description": "Authenticated customer's current shopping cart, bill, and allergen warnings.",
        "mimeType": "application/json",
    },
    {
        "uri": "twiggy://customer/coupons",
        "name": "Available Coupons",
        "description": "Currently active Twiggy promo codes and minimum order rules.",
        "mimeType": "application/json",
    },
)


def list_mcp_resources() -> list[dict[str, str]]:
    return [dict(r) for r in MCP_RESOURCES]


def read_mcp_resource(user: AuthenticatedUser, uri: str) -> dict[str, Any]:
    user_id = str(user.id)
    if uri == "twiggy://customer/coupons":
        return {"coupons": [{"code": k, **v} for k, v in COUPONS.items()]}
    if uri == "twiggy://customer/cart":
        return get_cart_state(user_id).model_dump()
    if uri == "twiggy://customer/profile":
        with get_connection() as conn:
            u = conn.execute(
                "SELECT id, email, full_name, phone FROM users WHERE id = ?", (user_id,)
            ).fetchone()
            p = conn.execute(
                "SELECT * FROM customer_profiles WHERE user_id = ?", (user_id,)
            ).fetchone()
            addrs = conn.execute(
                "SELECT id, label, line1, area, city, pincode, is_default FROM customer_addresses WHERE user_id = ? ORDER BY is_default DESC, created_at ASC",
                (user_id,),
            ).fetchall()
        return {
            "id": str(u["id"]) if u else user_id,
            "email": str(u["email"]) if u else user.email,
            "full_name": str(u["full_name"]) if u else "",
            "diet_preference": str(p["diet_preference"]) if p else "ANY",
            "spice_level": str(p["spice_level"]) if p else "MEDIUM",
            "default_budget": int(p["default_budget"]) if p else 450,
            "allergens": json.loads(p["allergens_json"]) if p else [],
            "allergen_ingredients": json.loads(p["allergen_ingredients_json"]) if p else [],
            "addresses": [
                {
                    "id": str(a["id"]),
                    "label": str(a["label"]),
                    "line1": str(a["line1"]),
                    "area": str(a["area"]),
                    "city": str(a["city"]),
                    "pincode": str(a["pincode"]),
                    "is_default": bool(a["is_default"]),
                }
                for a in addrs
            ],
        }
    raise MCPToolExecutionError(f"Unknown MCP resource URI: {uri}", code="resource_not_found")


MCP_PROMPTS: tuple[dict[str, Any], ...] = (
    {
        "name": "order_meal_by_preferences",
        "description": "Find dishes matching the customer's craving, budget, and allergens, preview the bill, and ask before ordering.",
        "arguments": [
            {"name": "craving", "description": "Dish or cuisine craving (e.g. spicy high-protein bowl).", "required": True},
            {"name": "budget", "description": "Optional max budget in INR.", "required": False},
        ],
    },
    {
        "name": "track_my_delivery",
        "description": "Check the status, ETA, and assigned delivery partner name for the customer's latest order.",
        "arguments": [
            {"name": "order_id", "description": "Optional order ID (e.g. TWG-1234ABCD).", "required": False},
        ],
    },
)


def list_mcp_prompts() -> list[dict[str, Any]]:
    return [dict(p) for p in MCP_PROMPTS]


def get_mcp_prompt(name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
    args = arguments or {}
    if name == "order_meal_by_preferences":
        craving = str(args.get("craving") or "a delicious meal").strip()
        budget = str(args.get("budget") or "").strip()
        budget_clause = f" under ₹{budget}" if budget else ""
        return {
            "description": "Find and preview a meal tailored to the customer's preferences.",
            "messages": [
                {
                    "role": "user",
                    "content": {
                        "type": "text",
                        "text": (
                            f"Find {craving}{budget_clause} on Twiggy using get_menu/search_restaurants. "
                            "Flag any allergen warnings, add the best match to my cart only if safe, "
                            "run preview_order, and ask for my explicit confirmation before calling place_order with confirm=true."
                        ),
                    },
                }
            ],
        }
    if name == "track_my_delivery":
        order_id = str(args.get("order_id") or "").strip()
        target = f"order {order_id}" if order_id else "my latest active order"
        return {
            "description": "Check live order status and ETA.",
            "messages": [
                {
                    "role": "user",
                    "content": {
                        "type": "text",
                        "text": f"Call track_order to check {target} and summarize status, ETA, and assigned delivery partner name if available.",
                    },
                }
            ],
        }
    raise MCPToolExecutionError(f"Unknown MCP prompt: {name}", code="prompt_not_found")
