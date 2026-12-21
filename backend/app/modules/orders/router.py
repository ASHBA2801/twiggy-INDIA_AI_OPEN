from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from pydantic import BaseModel, ConfigDict, Field

from app.core.authorization import require_permission
from app.core.permissions import Permission, has_permission
from app.core.security import AuthenticatedUser, InvalidTokenError, verify_access_token
from app.database.db import get_connection
from app.modules.carts.router import CartBillResponse, CartItemResponse, get_cart_state

router = APIRouter(prefix="/customer/orders", tags=["customer-orders"])

TRACKING_STAGES = [
    ("CONFIRMED", "Order Confirmed", "Restaurant received your order", 0.05),
    ("PREPARING", "Preparing Fresh", "Chef is cooking your dishes", 0.15),
    ("PICKED_UP", "Picked Up", "Order collected from kitchen", 0.35),
    ("ON_THE_WAY", "On the Way", "Heading to your doorstep", 0.72),
    ("DELIVERED", "Delivered", "Enjoy your meal", 1.0),
]


class AddressSnapshot(BaseModel):
    label: str
    line1: str
    landmark: str
    area: str
    city: str
    pincode: str
    lat: float
    lng: float


class CustomerOrderResponse(BaseModel):
    """Customer-facing order payload.

    Privacy invariant: exposes ONLY `delivery_partner_name` (and vehicle label)
    for the single partner assigned to this customer's own order. Never exposes
    `delivery_partner_id`, phone numbers, or any other delivery partner users.
    """

    id: str
    restaurant_id: str
    restaurant_name: str
    restaurant_locality: str
    restaurant_lat: float
    restaurant_lng: float
    address: AddressSnapshot
    items: list[CartItemResponse]
    bill: CartBillResponse
    coupon_code: str | None = None
    payment_method: str
    cooking_instructions: str
    opt_out_cutlery: bool
    status: str
    delivery_partner_name: str | None = None
    delivery_vehicle: str | None = None
    placed_at: str
    updated_at: str


class PlaceOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    address_id: str
    payment_method: str = Field(
        default="UPI", pattern="^(UPI|CARD|COD)$"
    )
    item_allergen_notes: dict[str, str] | None = None


def _fetch_order_row(order_id: str):
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT o.*,
                   r.name AS restaurant_name,
                   r.locality AS restaurant_locality,
                   r.lat AS restaurant_lat,
                   r.lng AS restaurant_lng,
                   dp.display_name AS delivery_partner_name,
                   dp.vehicle_label AS delivery_vehicle
            FROM orders o
            JOIN restaurants r ON r.id = o.restaurant_id
            LEFT JOIN delivery_partner_directory dp ON dp.id = o.assigned_partner_id
            WHERE o.id = ?
            """,
            (order_id,),
        ).fetchone()


def _serialize_order(row) -> CustomerOrderResponse:
    return CustomerOrderResponse(
        id=row["id"],
        restaurant_id=row["restaurant_id"],
        restaurant_name=row["restaurant_name"],
        restaurant_locality=row["restaurant_locality"],
        restaurant_lat=float(row["restaurant_lat"]),
        restaurant_lng=float(row["restaurant_lng"]),
        address=AddressSnapshot(**json.loads(row["address_snapshot_json"])),
        items=[CartItemResponse(**i) for i in json.loads(row["items_snapshot_json"])],
        bill=CartBillResponse(
            item_total=int(row["item_total"]),
            delivery_fee=int(row["delivery_fee"]),
            platform_fee=int(row["platform_fee"]),
            tax_amount=int(row["tax_amount"]),
            discount_amount=int(row["discount_amount"]),
            tip_amount=int(row["tip_amount"]),
            grand_total=int(row["grand_total"]),
        ),
        coupon_code=row["coupon_code"],
        payment_method=row["payment_method"],
        cooking_instructions=row["cooking_instructions"],
        opt_out_cutlery=bool(row["opt_out_cutlery"]),
        status=row["status"],
        delivery_partner_name=row["delivery_partner_name"],
        delivery_vehicle=row["delivery_vehicle"],
        placed_at=row["placed_at"],
        updated_at=row["updated_at"],
    )


def place_order_for_user(
    user_id: str,
    address_id: str,
    payment_method: str = "UPI",
    item_allergen_notes: dict[str, str] | None = None,
) -> CustomerOrderResponse:
    if item_allergen_notes:
        with get_connection() as conn:
            for menu_item_id, note in item_allergen_notes.items():
                conn.execute(
                    "UPDATE cart_items SET allergen_note = ? WHERE user_id = ? AND menu_item_id = ?",
                    (str(note).strip()[:300], user_id, menu_item_id),
                )

    cart = get_cart_state(user_id)
    if not cart.items or not cart.restaurant_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Your cart is empty. Add items before placing an order.",
        )

    now = datetime.now(timezone.utc).isoformat()
    order_id = f"TWG-{uuid4().hex[:8].upper()}"

    with get_connection() as conn:
        addr = conn.execute(
            "SELECT * FROM customer_addresses WHERE id = ? AND user_id = ?",
            (address_id, user_id),
        ).fetchone()
        if addr is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Selected delivery address not found.",
            )

        partners = conn.execute(
            "SELECT id FROM delivery_partner_directory WHERE is_active = 1 ORDER BY id ASC"
        ).fetchall()
        assigned_partner_id = None
        if partners:
            idx = sum(ord(ch) for ch in order_id) % len(partners)
            assigned_partner_id = partners[idx]["id"]

        addr_snapshot = {
            "label": addr["label"],
            "line1": addr["line1"],
            "landmark": addr["landmark"],
            "area": addr["area"],
            "city": addr["city"],
            "pincode": addr["pincode"],
            "lat": float(addr["lat"]),
            "lng": float(addr["lng"]),
        }
        items_snapshot = [item.model_dump() for item in cart.items]

        conn.execute(
            """
            INSERT INTO orders (
                id, user_id, restaurant_id, address_snapshot_json, items_snapshot_json,
                item_total, delivery_fee, platform_fee, tax_amount, discount_amount,
                tip_amount, grand_total, coupon_code, payment_method,
                cooking_instructions, opt_out_cutlery, status, assigned_partner_id,
                placed_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'CONFIRMED', ?, ?, ?)
            """,
            (
                order_id,
                user_id,
                cart.restaurant_id,
                json.dumps(addr_snapshot),
                json.dumps(items_snapshot),
                cart.bill.item_total,
                cart.bill.delivery_fee,
                cart.bill.platform_fee,
                cart.bill.tax_amount,
                cart.bill.discount_amount,
                cart.bill.tip_amount,
                cart.bill.grand_total,
                cart.coupon_code,
                payment_method,
                cart.cooking_instructions,
                1 if cart.opt_out_cutlery else 0,
                assigned_partner_id,
                now,
                now,
            ),
        )
        conn.execute("DELETE FROM cart_items WHERE user_id = ?", (user_id,))
        conn.execute(
            "UPDATE carts SET restaurant_id = NULL, coupon_code = NULL, tip_amount = 0, cooking_instructions = '', updated_at = ? WHERE user_id = ?",
            (now, user_id),
        )

    row = _fetch_order_row(order_id)
    return _serialize_order(row)


def _build_route_polyline(
    rest_lat: float, rest_lng: float, dest_lat: float, dest_lng: float, steps: int = 8
) -> list[dict[str, float]]:
    points: list[dict[str, float]] = []
    for i in range(steps + 1):
        t = i / steps
        # Gentle curve to feel like a street route rather than a ruler line
        bend = 0.0018 * (4 * t * (1 - t))
        points.append(
            {
                "lat": round(rest_lat + (dest_lat - rest_lat) * t + bend, 6),
                "lng": round(rest_lng + (dest_lng - rest_lng) * t - bend * 0.7, 6),
            }
        )
    return points


def _interpolate_point(route: list[dict[str, float]], progress: float) -> dict[str, float]:
    clamped = max(0.0, min(1.0, progress))
    pos = clamped * (len(route) - 1)
    idx = min(int(pos), len(route) - 2)
    local_t = pos - idx
    p0, p1 = route[idx], route[idx + 1]
    return {
        "lat": round(p0["lat"] + (p1["lat"] - p0["lat"]) * local_t, 6),
        "lng": round(p0["lng"] + (p1["lng"] - p0["lng"]) * local_t, 6),
    }


def _tracking_packet(order: CustomerOrderResponse, progress: float, status_code: str) -> dict[str, object]:
    route = _build_route_polyline(
        order.restaurant_lat, order.restaurant_lng, order.address.lat, order.address.lng
    )
    rider = _interpolate_point(route, progress)
    eta = 0 if status_code == "DELIVERED" else max(1, round((1.0 - progress) * 24))
    timeline = []
    stage_keys = [s[0] for s in TRACKING_STAGES]
    current_idx = stage_keys.index(status_code) if status_code in stage_keys else 0
    for idx, (key, label, detail, _) in enumerate(TRACKING_STAGES):
        timeline.append(
            {
                "key": key,
                "label": label,
                "detail": detail,
                "completed": idx < current_idx or status_code == "DELIVERED",
                "active": idx == current_idx and status_code != "DELIVERED",
            }
        )
    return {
        "order_id": order.id,
        "status": status_code,
        "progress_pct": round(progress * 100),
        "eta_minutes": eta,
        "rider_lat": rider["lat"],
        "rider_lng": rider["lng"],
        "restaurant_lat": order.restaurant_lat,
        "restaurant_lng": order.restaurant_lng,
        "customer_lat": order.address.lat,
        "customer_lng": order.address.lng,
        "route_polyline": route,
        "delivery_partner_name": order.delivery_partner_name,
        "delivery_vehicle": order.delivery_vehicle,
        "timeline": timeline,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.post("", response_model=CustomerOrderResponse, status_code=status.HTTP_201_CREATED)
def create_order(
    payload: PlaceOrderRequest,
    user: AuthenticatedUser = Depends(
        require_permission(Permission.CUSTOMER_PLACE_ORDER)
    ),
) -> CustomerOrderResponse:
    return place_order_for_user(
        str(user.id),
        payload.address_id,
        payload.payment_method,
        item_allergen_notes=payload.item_allergen_notes,
    )


@router.get("", response_model=list[CustomerOrderResponse])
def list_orders(
    user: AuthenticatedUser = Depends(
        require_permission(Permission.CUSTOMER_VIEW_ORDER_HISTORY)
    ),
) -> list[CustomerOrderResponse]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT o.*,
                   r.name AS restaurant_name,
                   r.locality AS restaurant_locality,
                   r.lat AS restaurant_lat,
                   r.lng AS restaurant_lng,
                   dp.display_name AS delivery_partner_name,
                   dp.vehicle_label AS delivery_vehicle
            FROM orders o
            JOIN restaurants r ON r.id = o.restaurant_id
            LEFT JOIN delivery_partner_directory dp ON dp.id = o.assigned_partner_id
            WHERE o.user_id = ?
            ORDER BY o.placed_at DESC
            """,
            (str(user.id),),
        ).fetchall()
    return [_serialize_order(r) for r in rows]


@router.get("/{order_id}", response_model=CustomerOrderResponse)
def get_order(
    order_id: str,
    user: AuthenticatedUser = Depends(
        require_permission(Permission.CUSTOMER_TRACK_ORDER)
    ),
) -> CustomerOrderResponse:
    row = _fetch_order_row(order_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    if row["user_id"] != str(user.id):
        raise HTTPException(status_code=403, detail="You do not own this order.")
    return _serialize_order(row)


@router.post("/{order_id}/cancel", response_model=CustomerOrderResponse)
def cancel_order(
    order_id: str,
    user: AuthenticatedUser = Depends(
        require_permission(Permission.CUSTOMER_CANCEL_ORDER)
    ),
) -> CustomerOrderResponse:
    row = _fetch_order_row(order_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    if row["user_id"] != str(user.id):
        raise HTTPException(status_code=403, detail="You do not own this order.")
    if row["status"] not in ("CONFIRMED", "PREPARING"):
        raise HTTPException(
            status_code=409,
            detail="This order can no longer be cancelled after pickup.",
        )
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        conn.execute(
            "UPDATE orders SET status = 'CANCELLED', updated_at = ? WHERE id = ?",
            (now, order_id),
        )
    return _serialize_order(_fetch_order_row(order_id))


@router.websocket("/{order_id}/ws")
async def order_tracking_ws(
    websocket: WebSocket,
    order_id: str,
    token: str | None = Query(default=None),
) -> None:
    """Authenticated live WebSocket tracking stream for the customer's OWN order."""
    if not token:
        await websocket.close(code=1008, reason="Authentication token required.")
        return

    try:
        user = verify_access_token(token)
    except (InvalidTokenError, NotImplementedError):
        await websocket.close(code=1008, reason="Invalid authentication token.")
        return

    if not user.is_active or not has_permission(user.account_type, Permission.CUSTOMER_TRACK_ORDER):
        await websocket.close(code=1008, reason="Not authorized to track orders.")
        return

    row = _fetch_order_row(order_id)
    if row is None or row["user_id"] != str(user.id):
        await websocket.close(code=1008, reason="Order not found or access denied.")
        return

    await websocket.accept()
    order = _serialize_order(row)

    if order.status == "CANCELLED":
        await websocket.send_json(_tracking_packet(order, 0.0, "CANCELLED"))
        await websocket.close(code=1000)
        return

    stage_keys = [s[0] for s in TRACKING_STAGES]
    stage_idx = stage_keys.index(order.status) if order.status in stage_keys else 0
    progress = TRACKING_STAGES[stage_idx][3]

    try:
        # Send initial packet immediately
        await websocket.send_json(
            _tracking_packet(order, progress, stage_keys[stage_idx])
        )
        while stage_keys[stage_idx] != "DELIVERED":
            try:
                msg = await asyncio.wait_for(websocket.receive_text(), timeout=2.0)
                if msg.strip().lower() == "ping":
                    await websocket.send_json({"type": "pong"})
                    continue
            except asyncio.TimeoutError:
                pass

            # Smooth step progression
            progress = min(1.0, round(progress + 0.14, 2))
            if progress >= 1.0:
                stage_idx = len(stage_keys) - 1
            elif progress >= 0.65:
                stage_idx = 3
            elif progress >= 0.35:
                stage_idx = 2
            elif progress >= 0.15:
                stage_idx = 1

            new_status = stage_keys[stage_idx]
            now = datetime.now(timezone.utc).isoformat()
            with get_connection() as conn:
                conn.execute(
                    "UPDATE orders SET status = ?, updated_at = ? WHERE id = ? AND status != 'CANCELLED'",
                    (new_status, now, order_id),
                )
                fresh = conn.execute(
                    "SELECT status FROM orders WHERE id = ?", (order_id,)
                ).fetchone()
            if fresh and fresh["status"] == "CANCELLED":
                await websocket.send_json(_tracking_packet(order, progress, "CANCELLED"))
                break

            await websocket.send_json(_tracking_packet(order, progress, new_status))
    except WebSocketDisconnect:
        return
