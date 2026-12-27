from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from pydantic import BaseModel, ConfigDict, Field

from app.core.authorization import require_permission
from app.core.cache import invalidate_restaurant_cache
from app.core.permissions import Permission, has_permission
from app.core.security import AuthenticatedUser, InvalidTokenError, verify_access_token
from app.database.db import get_connection
from app.modules.carts.router import CartBillResponse, CartItemResponse, get_cart_state
from app.modules.delivery_partners.assignment_service import (
    assign_partner_for_order,
    compute_partner_payout,
    rebalance_ready_orders_waitlist,
)
from app.modules.delivery_partners.location_hub import location_hub
from app.modules.delivery_partners.maps_service import estimate_route
from app.modules.restaurants.inventory_service import (
    release_stock_on_order_cancelled,
    reserve_stock_on_order_placed,
)
from app.modules.restaurants.portal_service import IST
from app.modules.restaurants.qr import release_order_qr_key

router = APIRouter(prefix="/customer/orders", tags=["customer-orders"])

_METHOD_TXN_CODE = {
    "UPI": "UPI",
    "CARD": "CRD",
    "COD": "COD",
    "RAZORPAY": "RZP",
    "RAZORPAY_UPI": "RZP",
    "RAZORPAY_CARD": "RZP",
}
_ALNUM_RE = re.compile(r"[^A-Za-z0-9]+")


def _order_ref_suffix(order_id: str) -> str:
    cleaned = order_id.strip().upper()
    if cleaned.startswith("TWG-"):
        cleaned = cleaned[4:]
    cleaned = _ALNUM_RE.sub("", cleaned)
    return cleaned or uuid4().hex[:8].upper()


def generate_transaction_id(order_id: str, payment_method: str) -> str:
    """Return a deterministic simulated payment reference tied to the order and method."""
    code = _METHOD_TXN_CODE.get((payment_method or "UPI").strip().upper(), "PAY")
    return f"TXN-{code}-{_order_ref_suffix(order_id)}"


def generate_invoice_number(order_id: str, placed_at: str | None) -> str:
    """Return an IST-dated invoice number tied to the order ID."""
    date_part = datetime.now(IST).strftime("%Y%m%d")
    if placed_at:
        raw = str(placed_at).strip()
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(raw)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            date_part = dt.astimezone(IST).strftime("%Y%m%d")
        except ValueError:
            if len(raw) >= 10 and raw[4:5] == "-" and raw[7:8] == "-":
                date_part = raw[:10].replace("-", "")
    return f"INV-{date_part}-{_order_ref_suffix(order_id)}"

TRACKING_STAGES = [
    ("CONFIRMED", "Order Confirmed", "Restaurant received your order", 0.05),
    ("PREPARING", "Preparing Fresh", "Chef is cooking your dishes", 0.16),
    ("PACKED", "Packed & Sealed", "Packing QR label generated", 0.28),
    ("ORDER_READY", "Order Ready", "Waiting for delivery partner pickup", 0.36),
    ("PICKED_UP", "Picked Up", "Order collected from kitchen", 0.50),
    ("ON_THE_WAY", "On the Way", "Heading to your doorstep", 0.78),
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
    dispatch_status: str = "ASSIGNED"
    package_tracking_live: bool = False
    delivery_partner_name: str | None = None
    delivery_vehicle: str | None = None
    transaction_id: str = ""
    payment_transaction_id: str | None = None
    scheduled_run_id: str | None = None
    is_simulated_payment: bool = True
    placed_at: str
    updated_at: str
    tracking: dict[str, object] | None = None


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
                   dp.vehicle_label AS delivery_vehicle,
                   dp.current_lat AS partner_current_lat,
                   dp.current_lng AS partner_current_lng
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
        dispatch_status=str(row["dispatch_status"] or "ASSIGNED"),
        package_tracking_live=row["status"] in ("PICKED_UP", "ON_THE_WAY"),
        delivery_partner_name=row["delivery_partner_name"],
        delivery_vehicle=row["delivery_vehicle"],
        transaction_id=str(row["transaction_id"] or ""),
        payment_transaction_id=(
            str(row["payment_transaction_id"])
            if "payment_transaction_id" in row.keys() and row["payment_transaction_id"]
            else None
        ),
        scheduled_run_id=(
            str(row["scheduled_run_id"])
            if "scheduled_run_id" in row.keys() and row["scheduled_run_id"]
            else None
        ),
        is_simulated_payment=(
            bool(row["is_simulated_payment"])
            if "is_simulated_payment" in row.keys() and row["is_simulated_payment"] is not None
            else True
        ),
        placed_at=row["placed_at"],
        updated_at=row["updated_at"],
    )


def place_order_from_snapshot(
    *,
    user_id: str,
    restaurant_id: str,
    address_id: str,
    items_snapshot: list[dict],
    bill: CartBillResponse,
    coupon_code: str | None = None,
    cooking_instructions: str = "",
    opt_out_cutlery: bool = False,
    payment_method: str = "UPI",
    transaction_id_override: str | None = None,
    payment_transaction_id: str | None = None,
    scheduled_run_id: str | None = None,
    is_simulated_payment: bool = True,
    clear_cart_mode: str = "ALL",
) -> CustomerOrderResponse:
    """Authoritative shared checkout path for UI, Genie, Razorpay, MCP, and scheduled runs.

    Re-checks restaurant availability, address ownership, and stock inside the DB transaction,
    and relies on unique indexes on payment_transaction_id / scheduled_run_id to guarantee
    at most one order per payment or scheduled occurrence.
    """
    if not items_snapshot or not restaurant_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Order snapshot is empty. Add items before placing an order.",
        )

    now = datetime.now(timezone.utc).isoformat()
    order_id = f"TWG-{uuid4().hex[:8].upper()}"
    transaction_id = (
        transaction_id_override.strip()
        if transaction_id_override and transaction_id_override.strip()
        else generate_transaction_id(order_id, payment_method)
    )
    invoice_number = generate_invoice_number(order_id, now)

    with get_connection() as conn:
        # Guard against duplicate payment/scheduled run at application layer before inserting
        if payment_transaction_id:
            existing_pay = conn.execute(
                "SELECT id FROM orders WHERE payment_transaction_id = ?",
                (payment_transaction_id,),
            ).fetchone()
            if existing_pay is not None:
                row = _fetch_order_row(str(existing_pay["id"]))
                if row is not None:
                    return _serialize_order(row)
        if scheduled_run_id:
            existing_run = conn.execute(
                "SELECT id FROM orders WHERE scheduled_run_id = ?",
                (scheduled_run_id,),
            ).fetchone()
            if existing_run is not None:
                row = _fetch_order_row(str(existing_run["id"]))
                if row is not None:
                    return _serialize_order(row)

        addr = conn.execute(
            "SELECT * FROM customer_addresses WHERE id = ? AND user_id = ?",
            (address_id, user_id),
        ).fetchone()
        if addr is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Selected delivery address not found.",
            )

        rest_row = conn.execute(
            "SELECT lat, lng, delivery_time_mins, is_open, name FROM restaurants WHERE id = ?",
            (restaurant_id,),
        ).fetchone()
        if rest_row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Restaurant not found.",
            )
        if not bool(rest_row["is_open"]):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"{rest_row['name']} is currently closed and cannot accept new orders.",
            )

        rest_lat = float(rest_row["lat"])
        rest_lng = float(rest_row["lng"])
        dest_lat = float(addr["lat"])
        dest_lng = float(addr["lng"])
        route_est = estimate_route(rest_lat, rest_lng, dest_lat, dest_lng)
        payout_amount = compute_partner_payout(bill.delivery_fee, route_est.distance_km)
        est_delivery_mins = max(
            int(rest_row["delivery_time_mins"]),
            route_est.duration_mins + 14,
        )

        addr_snapshot = {
            "label": addr["label"],
            "line1": addr["line1"],
            "landmark": addr["landmark"],
            "area": addr["area"],
            "city": addr["city"],
            "pincode": addr["pincode"],
            "lat": dest_lat,
            "lng": dest_lng,
        }
        reserve_stock_on_order_placed(conn, items_snapshot, now)

        try:
            conn.execute(
                """
                INSERT INTO orders (
                    id, user_id, restaurant_id, address_snapshot_json, items_snapshot_json,
                    item_total, delivery_fee, platform_fee, tax_amount, discount_amount,
                    tip_amount, grand_total, coupon_code, payment_method,
                    transaction_id, payment_transaction_id, scheduled_run_id, is_simulated_payment,
                    invoice_number, invoice_generated_at,
                    cooking_instructions, opt_out_cutlery, status, assigned_partner_id,
                    stock_state, dispatch_status, waitlist_reason, partner_payout_amount,
                    estimated_delivery_mins, placed_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'CONFIRMED', NULL, 'RESERVED', 'WAITING_FOR_PARTNER', '', ?, ?, ?, ?)
                """,
                (
                    order_id,
                    user_id,
                    restaurant_id,
                    json.dumps(addr_snapshot),
                    json.dumps(items_snapshot),
                    bill.item_total,
                    bill.delivery_fee,
                    bill.platform_fee,
                    bill.tax_amount,
                    bill.discount_amount,
                    bill.tip_amount,
                    bill.grand_total,
                    coupon_code,
                    payment_method,
                    transaction_id,
                    payment_transaction_id,
                    scheduled_run_id,
                    1 if is_simulated_payment else 0,
                    invoice_number,
                    now,
                    cooking_instructions,
                    1 if opt_out_cutlery else 0,
                    payout_amount,
                    est_delivery_mins,
                    now,
                    now,
                ),
            )
        except Exception as exc:
            # Handle race against unique index for payment_transaction_id / scheduled_run_id
            msg = str(exc).lower()
            if "unique" in msg or "duplicate" in msg:
                # PostgreSQL aborts the transaction block on UniqueViolation; rollback before reading
                conn.rollback()
                if payment_transaction_id:
                    existing_pay = conn.execute(
                        "SELECT id FROM orders WHERE payment_transaction_id = ?",
                        (payment_transaction_id,),
                    ).fetchone()
                    if existing_pay is not None:
                        row = _fetch_order_row(str(existing_pay["id"]))
                        if row is not None:
                            return _serialize_order(row)
                if scheduled_run_id:
                    existing_run = conn.execute(
                        "SELECT id FROM orders WHERE scheduled_run_id = ?",
                        (scheduled_run_id,),
                    ).fetchone()
                    if existing_run is not None:
                        row = _fetch_order_row(str(existing_run["id"]))
                        if row is not None:
                            return _serialize_order(row)
            raise

        assign_partner_for_order(conn, order_id, now)

        if clear_cart_mode == "ALL":
            conn.execute("DELETE FROM cart_items WHERE user_id = ?", (user_id,))
            conn.execute(
                "UPDATE carts SET restaurant_id = NULL, coupon_code = NULL, tip_amount = 0, cooking_instructions = '', updated_at = ? WHERE user_id = ?",
                (now, user_id),
            )
        elif clear_cart_mode == "MATCHING_ONLY":
            cart_row = conn.execute(
                "SELECT restaurant_id FROM carts WHERE user_id = ?", (user_id,)
            ).fetchone()
            if cart_row and str(cart_row["restaurant_id"] or "") == restaurant_id:
                for snap_item in items_snapshot:
                    mid = str(snap_item.get("menu_item_id") or "")
                    qty = int(snap_item.get("quantity") or 0)
                    if not mid or qty <= 0:
                        continue
                    cur = conn.execute(
                        "SELECT quantity FROM cart_items WHERE user_id = ? AND menu_item_id = ?",
                        (user_id, mid),
                    ).fetchone()
                    if cur is None:
                        continue
                    remaining = int(cur["quantity"] or 0) - qty
                    if remaining <= 0:
                        conn.execute(
                            "DELETE FROM cart_items WHERE user_id = ? AND menu_item_id = ?",
                            (user_id, mid),
                        )
                    else:
                        conn.execute(
                            "UPDATE cart_items SET quantity = ? WHERE user_id = ? AND menu_item_id = ?",
                            (remaining, user_id, mid),
                        )
                left_cnt = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM cart_items WHERE user_id = ?", (user_id,)
                ).fetchone()
                if left_cnt and int(left_cnt["cnt"] or 0) == 0:
                    conn.execute(
                        "UPDATE carts SET restaurant_id = NULL, coupon_code = NULL, tip_amount = 0, cooking_instructions = '', updated_at = ? WHERE user_id = ?",
                        (now, user_id),
                    )
        # clear_cart_mode == "NONE" leaves unrelated cart completely untouched

    invalidate_restaurant_cache(restaurant_id)
    row = _fetch_order_row(order_id)
    return _serialize_order(row)


def place_order_for_user(
    user_id: str,
    address_id: str,
    payment_method: str = "UPI",
    item_allergen_notes: dict[str, str] | None = None,
    transaction_id_override: str | None = None,
    payment_transaction_id: str | None = None,
    scheduled_run_id: str | None = None,
    is_simulated_payment: bool = True,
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

    return place_order_from_snapshot(
        user_id=user_id,
        restaurant_id=cart.restaurant_id,
        address_id=address_id,
        items_snapshot=[item.model_dump() for item in cart.items],
        bill=cart.bill,
        coupon_code=cart.coupon_code,
        cooking_instructions=cart.cooking_instructions,
        opt_out_cutlery=cart.opt_out_cutlery,
        payment_method=payment_method,
        transaction_id_override=transaction_id_override,
        payment_transaction_id=payment_transaction_id,
        scheduled_run_id=scheduled_run_id,
        is_simulated_payment=is_simulated_payment,
        clear_cart_mode="ALL",
    )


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


def _tracking_packet(
    order: CustomerOrderResponse,
    status_code: str,
    partner_lat: float | None = None,
    partner_lng: float | None = None,
) -> dict[str, object]:
    """Build a customer-safe tracking packet.

    Privacy & post-pickup gate:
    - Before pickup (`CONFIRMED`, `PREPARING`, `PACKED`, `ORDER_READY`), partner live GPS
      is NEVER exposed; package stays anchored at the restaurant kitchen coordinates.
    - Once picked up (`PICKED_UP`, `ON_THE_WAY`), `package_tracking_live = True` and live
      delivery partner coordinates stream directly over WebSocket.
    """
    is_live_package = status_code in ("PICKED_UP", "ON_THE_WAY")

    if status_code == "DELIVERED":
        rider_lat = order.address.lat
        rider_lng = order.address.lng
        route = _build_route_polyline(
            order.restaurant_lat, order.restaurant_lng, order.address.lat, order.address.lng
        )
        eta = 0
        progress = 1.0
    elif is_live_package and partner_lat is not None and partner_lng is not None:
        rider_lat = round(float(partner_lat), 6)
        rider_lng = round(float(partner_lng), 6)
        route_est = estimate_route(rider_lat, rider_lng, order.address.lat, order.address.lng)
        route = route_est.polyline
        eta = max(1, route_est.duration_mins)
        total_est = estimate_route(
            order.restaurant_lat, order.restaurant_lng, order.address.lat, order.address.lng
        )
        if total_est.distance_km > 0.1:
            ratio = max(0.0, min(1.0, 1.0 - (route_est.distance_km / total_est.distance_km)))
            progress = round(0.50 + ratio * 0.45, 2)
        else:
            progress = 0.85 if status_code == "ON_THE_WAY" else 0.55
    else:
        # Pre-pickup or cancelled: never leak partner GPS coordinates
        rider_lat = order.restaurant_lat
        rider_lng = order.restaurant_lng
        route = _build_route_polyline(
            order.restaurant_lat, order.restaurant_lng, order.address.lat, order.address.lng
        )
        stage_map = {s[0]: s[3] for s in TRACKING_STAGES}
        progress = stage_map.get(status_code, 0.0)
        eta = max(1, round((1.0 - progress) * 24))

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
        "dispatch_status": order.dispatch_status,
        "package_tracking_live": is_live_package,
        "progress_pct": round(progress * 100),
        "eta_minutes": eta,
        "rider_lat": rider_lat,
        "rider_lng": rider_lng,
        "restaurant_lat": order.restaurant_lat,
        "restaurant_lng": order.restaurant_lng,
        "customer_lat": order.address.lat,
        "customer_lng": order.address.lng,
        "route_polyline": route,
        "delivery_partner_name": order.delivery_partner_name,
        "delivery_vehicle": order.delivery_vehicle,
        "timeline": timeline,
        "updated_at": order.updated_at,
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
    order = _serialize_order(row)
    order.tracking = _tracking_packet(
        order,
        order.status,
        partner_lat=row["partner_current_lat"],
        partner_lng=row["partner_current_lng"],
    )
    return order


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
            "UPDATE orders SET status = 'CANCELLED', dispatch_status = 'CANCELLED', assigned_partner_id = NULL, updated_at = ? WHERE id = ?",
            (now, order_id),
        )
        conn.execute(
            "UPDATE delivery_partner_notifications SET status = 'CANCELLED' WHERE order_id = ?",
            (order_id,),
        )
        release_stock_on_order_cancelled(conn, order_id, now)
        release_order_qr_key(conn, order_id, "CANCELLED", now)
        rebalance_ready_orders_waitlist(conn, now)
        location_hub.notify_order(order_id)
    invalidate_restaurant_cache(str(row["restaurant_id"]))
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
    sub = location_hub.subscribe(order_id)
    try:
        fresh_row = _fetch_order_row(order_id)
        if fresh_row is None:
            await websocket.close(code=1008, reason="Order not found.")
            return
        order = _serialize_order(fresh_row)
        await websocket.send_json(
            _tracking_packet(
                order,
                order.status,
                partner_lat=fresh_row["partner_current_lat"],
                partner_lng=fresh_row["partner_current_lng"],
            )
        )
        if order.status in ("CANCELLED", "DELIVERED"):
            await websocket.close(code=1000)
            return

        loop, event = sub
        _ = loop
        while True:
            event.clear()
            wait_event = asyncio.create_task(event.wait())
            wait_msg = asyncio.create_task(websocket.receive_text())
            done, pending = await asyncio.wait(
                {wait_event, wait_msg},
                timeout=2.0,
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()

            if wait_msg in done:
                try:
                    msg = wait_msg.result()
                    if msg.strip().lower() == "ping":
                        await websocket.send_json({"type": "pong"})
                        continue
                except WebSocketDisconnect:
                    break

            fresh_row = _fetch_order_row(order_id)
            if fresh_row is None:
                break
            order = _serialize_order(fresh_row)
            await websocket.send_json(
                _tracking_packet(
                    order,
                    order.status,
                    partner_lat=fresh_row["partner_current_lat"],
                    partner_lng=fresh_row["partner_current_lng"],
                )
            )
            if order.status in ("CANCELLED", "DELIVERED"):
                break
    except WebSocketDisconnect:
        return
    finally:
        location_hub.unsubscribe(order_id, sub)

@router.get("/{order_id}/simulation")
def simulate_order_status(
    order_id: str,
    elapsed_seconds: int = Query(ge=0, le=86400),
    user: AuthenticatedUser = Depends(require_permission(Permission.CUSTOMER_TRACK_ORDER)),
):
    """Preview a demo timeline without changing real dispatch, inventory or payouts."""
    order = get_order(order_id, user)
    stages = ("CONFIRMED", "PREPARING", "PACKED", "ORDER_READY", "PICKED_UP", "ON_THE_WAY", "DELIVERED")
    status_code = stages[min(elapsed_seconds // 60, len(stages) - 1)]
    if order.status in ("CANCELLED", "DELIVERED"):
        status_code = order.status
    return {"order_id": order_id, "simulated": True, "status": status_code}
