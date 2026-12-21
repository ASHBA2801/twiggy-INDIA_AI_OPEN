from __future__ import annotations

import json
import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.core.authorization import require_permission
from app.core.permissions import Permission
from app.core.security import AuthenticatedUser
from app.database.db import get_connection
from app.mcp.authorization import can_invoke_mcp_tool
from app.modules.carts.router import get_cart_state, set_cart_item_for_user
from app.modules.orders.router import place_order_for_user

router = APIRouter(prefix="/customer/genie", tags=["customer-genie"])


class GenieChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=600)


class GenieActionCard(BaseModel):
    type: str
    id: str
    title: str
    subtitle: str
    meta: str = ""
    href: str = ""


class GenieChatResponse(BaseModel):
    reply: str
    tool_used: str
    action_cards: list[GenieActionCard] = []
    cart_updated: bool = False


def _ensure_mcp_allowed(user: AuthenticatedUser, tool_name: str) -> None:
    if not can_invoke_mcp_tool(user.account_type, tool_name):
        raise HTTPException(
            status_code=403, detail=f"Tool '{tool_name}' is not permitted."
        )


@router.post("/chat", response_model=GenieChatResponse)
def genie_chat(
    payload: GenieChatRequest,
    user: AuthenticatedUser = Depends(
        require_permission(Permission.CUSTOMER_USE_GENIE)
    ),
) -> GenieChatResponse:
    """Personal customer Genie assistant routed strictly through the 8 MCP customer tools."""
    text = payload.message.strip()
    lower = text.lower()
    uid = str(user.id)

    # 1. Track order
    if any(k in lower for k in ("track", "where is my order", "status", "delivery")):
        _ensure_mcp_allowed(user, "track_order")
        with get_connection() as conn:
            row = conn.execute(
                """
                SELECT o.id, o.status, r.name AS restaurant_name,
                       dp.display_name AS delivery_partner_name
                FROM orders o
                JOIN restaurants r ON r.id = o.restaurant_id
                LEFT JOIN delivery_partner_directory dp ON dp.id = o.assigned_partner_id
                WHERE o.user_id = ?
                ORDER BY o.placed_at DESC LIMIT 1
                """,
                (uid,),
            ).fetchone()
        if row is None:
            return GenieChatResponse(
                reply="You don't have any active orders yet. Tell me what you're craving and I'll find a great kitchen nearby.",
                tool_used="track_order",
                action_cards=[],
            )
        rider_info = (
            f" Assigned delivery partner: {row['delivery_partner_name']}."
            if row["delivery_partner_name"]
            else ""
        )
        return GenieChatResponse(
            reply=f"Order {row['id']} from {row['restaurant_name']} is currently {row['status'].replace('_', ' ')}.{rider_info}",
            tool_used="track_order",
            action_cards=[
                GenieActionCard(
                    type="order",
                    id=row["id"],
                    title=f"Order {row['id']}",
                    subtitle=f"{row['restaurant_name']} · {row['status'].replace('_', ' ')}",
                    meta=row["delivery_partner_name"] or "Assigning",
                    href=f"/orders/{row['id']}",
                )
            ],
        )

    # 2. View / preview cart
    if any(k in lower for k in ("view cart", "my cart", "show cart", "preview order", "bill", "checkout")):
        tool = "preview_order" if "preview" in lower or "bill" in lower else "view_cart"
        _ensure_mcp_allowed(user, tool)
        cart = get_cart_state(uid)
        if not cart.items:
            return GenieChatResponse(
                reply="Your cart is empty right now. Ask me for top-rated dishes, biryani, dosa, or healthy bowls to get started.",
                tool_used=tool,
            )
        summary = ", ".join(f"{i.quantity}× {i.name}" for i in cart.items)
        return GenieChatResponse(
            reply=f"Your cart from {cart.restaurant_name} has {summary}. Total to pay: ₹{cart.bill.grand_total} (including ₹{cart.bill.tax_amount} GST & ₹{cart.bill.delivery_fee} delivery).",
            tool_used=tool,
            action_cards=[
                GenieActionCard(
                    type="cart",
                    id="cart",
                    title="Open Cart & Checkout",
                    subtitle=f"{cart.item_count} item(s) from {cart.restaurant_name}",
                    meta=f"₹{cart.bill.grand_total}",
                    href="/cart",
                )
            ],
        )

    # 3. Add item to cart
    if lower.startswith("add ") or "add to cart" in lower:
        _ensure_mcp_allowed(user, "add_to_cart")
        cleaned = re.sub(r"\b(add|to|my|cart|please|some|a|an)\b", " ", lower).strip()
        with get_connection() as conn:
            items = conn.execute(
                "SELECT id, restaurant_id, name, price FROM menu_items WHERE is_available = 1 AND stock_quantity > 0 AND manual_out_of_stock = 0"
            ).fetchall()
        best = None
        for it in items:
            if it["name"].lower() in lower or (cleaned and all(tok in it["name"].lower() for tok in cleaned.split() if len(tok) > 2)):
                best = it
                break
        if best is None:
            for it in items:
                if any(tok in it["name"].lower() for tok in cleaned.split() if len(tok) > 3):
                    best = it
                    break
        if best is None:
            return GenieChatResponse(
                reply="I couldn't find an exact dish match for that. Try asking for 'Add crispy ghee podi dosa' or 'Add burrata margherita'.",
                tool_used="add_to_cart",
            )
        cart = set_cart_item_for_user(uid, best["id"], 1, replace_restaurant=True)
        added_item = next(
            (i for i in cart.items if i.menu_item_id == best["id"]), None
        )
        warning_text = ""
        if added_item and added_item.has_allergen_warning and added_item.matched_allergens:
            warning_text = f" Allergen warning: contains {', '.join(added_item.matched_allergens)}."
        return GenieChatResponse(
            reply=f"Added 1× {best['name']} (₹{best['price']}) to your cart. Current total: ₹{cart.bill.grand_total}.{warning_text}",
            tool_used="add_to_cart",
            cart_updated=True,
            action_cards=[
                GenieActionCard(
                    type="cart",
                    id=best["id"],
                    title=best["name"],
                    subtitle="Added to your cart",
                    meta=f"₹{cart.bill.grand_total}",
                    href="/cart",
                )
            ],
        )

    # 4. Place order shortcut
    if "place order" in lower or "order now" in lower:
        _ensure_mcp_allowed(user, "place_order")
        cart = get_cart_state(uid)
        if not cart.items:
            return GenieChatResponse(
                reply="Your cart is empty, so I can't place an order yet. Let's pick something tasty first!",
                tool_used="place_order",
            )
        with get_connection() as conn:
            addr = conn.execute(
                "SELECT id FROM customer_addresses WHERE user_id = ? ORDER BY is_default DESC LIMIT 1",
                (uid,),
            ).fetchone()
        if addr is None:
            return GenieChatResponse(
                reply="Please add a delivery address in Profile or Cart before placing an order.",
                tool_used="place_order",
                action_cards=[
                    GenieActionCard(type="profile", id="addr", title="Add Delivery Address", subtitle="Open Profile", href="/profile")
                ],
            )
        order = place_order_for_user(uid, addr["id"], "UPI")
        return GenieChatResponse(
            reply=f"Done! Order {order.id} placed from {order.restaurant_name} (₹{order.bill.grand_total}). Assigned delivery partner: {order.delivery_partner_name}.",
            tool_used="place_order",
            cart_updated=True,
            action_cards=[
                GenieActionCard(
                    type="order",
                    id=order.id,
                    title=f"Track Order {order.id}",
                    subtitle=f"{order.restaurant_name} · Live Map",
                    meta=order.delivery_partner_name or "",
                    href=f"/orders/{order.id}",
                )
            ],
        )

    # 5. Menu / ingredient lookup
    if any(k in lower for k in ("ingredient", "menu", "allergen", "calories", "protein")):
        _ensure_mcp_allowed(user, "get_menu")
        with get_connection() as conn:
            rows = conn.execute(
                """
                SELECT m.id, m.restaurant_id, m.name, m.price, m.calories, m.protein_g,
                       m.ingredients_json, m.allergens_json, m.dietary_tags_json,
                       m.stock_quantity, m.is_available, m.manual_out_of_stock,
                       r.name AS restaurant_name
                FROM menu_items m
                JOIN restaurants r ON r.id = m.restaurant_id
                ORDER BY m.rating DESC
                """
            ).fetchall()
        matched = [r for r in rows if any(tok in r["name"].lower() or tok in r["restaurant_name"].lower() for tok in lower.split() if len(tok) > 3)]
        pick = matched[0] if matched else rows[0]
        ing_names = [i["name"] for i in json.loads(pick["ingredients_json"])]
        allergens = json.loads(pick["allergens_json"])
        tags = json.loads(pick["dietary_tags_json"] or "[]")
        stock_left = int(pick["stock_quantity"] or 0) if (bool(pick["is_available"]) and not bool(pick["manual_out_of_stock"])) else 0
        tag_text = f" Dietary tags: {', '.join(tags)}." if tags else ""
        allergen_text = f" Allergens: {', '.join(allergens)}." if allergens else " No major allergens listed."
        stock_text = f" Stock: {stock_left} serving(s) available." if stock_left > 0 else " Currently out of stock."
        return GenieChatResponse(
            reply=f"{pick['name']} ({pick['restaurant_name']}, ₹{pick['price']}, {pick['calories']} kcal, {pick['protein_g']}g protein) contains: {', '.join(ing_names)}.{tag_text}{allergen_text}{stock_text}",
            tool_used="get_menu",
            action_cards=[
                GenieActionCard(
                    type="restaurant",
                    id=pick["restaurant_id"],
                    title=pick["name"],
                    subtitle=f"Open {pick['restaurant_name']} menu",
                    meta=f"₹{pick['price']}",
                    href=f"/restaurants/{pick['restaurant_id']}",
                )
            ],
        )

    # 6. Default: Search restaurants
    _ensure_mcp_allowed(user, "search_restaurants")
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM restaurants WHERE is_open = 1 ORDER BY rating DESC").fetchall()

    results = []
    veg_requested = "veg" in lower and "non" not in lower
    for r in rows:
        if veg_requested and not r["is_pure_veg"]:
            continue
        blob = f"{r['name']} {r['locality']} {r['cuisine_tags_json']}".lower()
        tokens = [t for t in lower.split() if len(t) > 3 and t not in ("find", "show", "near", "best", "food", "with", "under", "cheap")]
        if not tokens or any(t in blob for t in tokens):
            results.append(r)

    if not results:
        results = rows[:3]
    elif "price" in lower or "cheap" in lower or "budget" in lower:
        results.sort(key=lambda r: int(r["cost_for_two"]))
    elif "near" in lower or "closest" in lower or "distance" in lower:
        results.sort(key=lambda r: float(r["distance_base_km"]))

    top = results[:3]
    cards = [
        GenieActionCard(
            type="restaurant",
            id=r["id"],
            title=r["name"],
            subtitle=f"{' · '.join(json.loads(r['cuisine_tags_json'])[:2])} · {r['distance_base_km']} km",
            meta=f"★ {r['rating']} · ₹{r['cost_for_two']} for two",
            href=f"/restaurants/{r['id']}",
        )
        for r in top
    ]
    names = ", ".join(r["name"] for r in top)
    return GenieChatResponse(
        reply=f"Here are top nearby matches for you: {names}. Tap any card to explore its full menu and ingredients.",
        tool_used="search_restaurants",
        action_cards=cards,
    )
