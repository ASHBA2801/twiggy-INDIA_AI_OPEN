"""Delivery Partner portal API router & live GPS WebSocket endpoint.

REST endpoints handle all standard operations (dashboard, status toggle, assignments,
multi-order batching, QR pickup verification, delivery completion, history, earnings & tips).
WebSocket is used EXCLUSIVELY for live GPS location tracking:
- `WS /api/delivery/location/ws?token=...` streams delivery partner coordinates to DB
  and wakes connected customer tracking WebSockets for picked-up orders.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, WebSocket, WebSocketDisconnect, status
from pydantic import BaseModel, ConfigDict, Field

from app.core.authorization import require_delivery_assignment, require_permission
from app.core.permissions import AccountType, Permission, has_permission
from app.core.security import AuthenticatedUser, InvalidTokenError, verify_access_token
from app.database.db import get_connection
from app.modules.delivery_partners.assignment_service import (
    complete_order_delivery,
    compute_partner_payout,
    confirm_order_pickup,
    get_partner_today_order_counts,
    rebalance_ready_orders_waitlist,
    release_partner_order,
    set_partner_manual_status,
)
from app.modules.delivery_partners.location_hub import location_hub
from app.modules.delivery_partners.maps_service import (
    OrderRoutePoint,
    estimate_navigation_route,
    estimate_route,
    evaluate_multi_order_batch,
    maps_sdk_configured,
)
from app.modules.delivery_partners.wellness_service import (
    WellnessPreferencesUpdate,
    delete_wellness_health_data,
    get_delivery_wellness_recommendations,
    get_wellness_preferences,
    update_wellness_preferences,
)
from app.modules.restaurants.portal_service import get_ist_business_date
from app.modules.restaurants.qr import verify_pickup_qr_scan

router = APIRouter(prefix="/delivery", tags=["delivery-partner"])


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class UpdateAvailabilityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    availability_status: Literal["AVAILABLE", "NOT_AVAILABLE"]


class PickupQrRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    qr_key: str = Field(default="", max_length=32)


class RoutePoint(BaseModel):
    lat: float
    lng: float


class NavigationStepResponse(BaseModel):
    instruction: str
    maneuver: str
    distance_meters: int
    duration_seconds: int
    start_lat: float
    start_lng: float
    end_lat: float
    end_lng: float


class DeliveryNavigationResponse(BaseModel):
    order_id: str
    order_status: str
    leg: Literal["PICKUP", "DELIVERY"]
    origin_lat: float
    origin_lng: float
    destination_name: str
    destination_address: str
    destination_lat: float
    destination_lng: float
    distance_km: float
    eta_mins: int
    map_source: str
    route_polyline: list[RoutePoint]
    steps: list[NavigationStepResponse]
    has_qr_label: bool
    payout_amount: int
    tip_amount: int
    customer_first_name: str
    restaurant_name: str
    restaurant_locality: str
    drop_area: str
    drop_line1: str


class DeliveryOrderCard(BaseModel):
    order_id: str
    restaurant_id: str
    restaurant_name: str
    restaurant_locality: str
    restaurant_lat: float
    restaurant_lng: float
    customer_first_name: str
    drop_area: str
    drop_line1: str
    drop_lat: float
    drop_lng: float
    status: str
    dispatch_status: str
    waitlist_reason: str
    item_count: int
    grand_total: int
    payout_amount: int
    tip_amount: int
    has_qr_label: bool
    distance_km: float
    eta_mins: int
    map_source: str
    route_polyline: list[RoutePoint]
    placed_at: str
    picked_up_at: str | None = None
    delivered_at: str | None = None


class BatchableOrderCard(DeliveryOrderCard):
    pickup_distance_km: float
    drop_distance_km: float
    added_delay_mins: float
    eligibility_reason: str


class WaitingOrderSummary(BaseModel):
    order_id: str
    restaurant_name: str
    restaurant_locality: str = ""
    drop_area: str
    status: str
    item_count: int = 0
    grand_total: int
    payout_amount: int = 0
    tip_amount: int = 0
    waitlist_reason: str
    released_by_partner: bool = False
    placed_at: str


class PartnerProfileSummary(BaseModel):
    partner_id: str
    display_name: str
    vehicle_label: str
    rating: float
    rating_count: int
    availability_status: str
    current_lat: float
    current_lng: float
    location_updated_at: str | None = None
    maps_sdk_enabled: bool
    today_order_count: int


class DeliveryDashboardResponse(BaseModel):
    profile: PartnerProfileSummary
    today_deliveries_count: int
    total_deliveries_count: int
    today_amount_received: int
    total_amount_received: int
    today_delivery_payout: int
    total_delivery_payout: int
    today_tips_count: int
    total_tips_count: int
    today_tips_amount: int
    total_tips_amount: int
    active_orders_count: int
    nearby_batchable_count: int
    waiting_queue_count: int
    requeued_orders_count: int = 0
    active_orders: list[DeliveryOrderCard]


class DeliveryAssignmentsResponse(BaseModel):
    profile: PartnerProfileSummary
    active_orders: list[DeliveryOrderCard]
    nearby_batchable_orders: list[BatchableOrderCard]
    waiting_orders_summary: list[WaitingOrderSummary]


class EarningsLedgerEntry(BaseModel):
    order_id: str
    restaurant_name: str
    drop_area: str
    delivered_at: str
    payout_amount: int
    tip_amount: int
    total_received: int
    has_tip: bool


class DeliveryEarningsResponse(BaseModel):
    deliveries_done_count: int
    today_deliveries_count: int
    total_amount_received: int
    today_amount_received: int
    delivery_payout_total: int
    tips_received_count: int
    today_tips_count: int
    tips_received_amount: int
    today_tips_amount: int
    ledger: list[EarningsLedgerEntry]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_partner_row(conn: Any, user: AuthenticatedUser) -> Any:
    row = conn.execute(
        """
        SELECT * FROM delivery_partner_directory
        WHERE user_id = ? AND is_active = 1
        """,
        (str(user.id),),
    ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No active delivery partner profile is linked to this account.",
        )
    return row


def _build_profile_summary(conn: Any, partner: Any) -> PartnerProfileSummary:
    counts = get_partner_today_order_counts(conn)
    pid = str(partner["id"])
    return PartnerProfileSummary(
        partner_id=pid,
        display_name=str(partner["display_name"]),
        vehicle_label=str(partner["vehicle_label"]),
        rating=float(partner["rating"] or 4.8),
        rating_count=int(partner["rating_count"] or 0),
        availability_status=str(partner["availability_status"]),
        current_lat=float(partner["current_lat"]),
        current_lng=float(partner["current_lng"]),
        location_updated_at=partner["location_updated_at"],
        maps_sdk_enabled=maps_sdk_configured(),
        today_order_count=int(counts.get(pid, 0)),
    )


def _row_to_route_point(row: Any) -> OrderRoutePoint:
    addr = json.loads(row["address_snapshot_json"])
    return OrderRoutePoint(
        order_id=str(row["id"]),
        restaurant_lat=float(row["restaurant_lat"]),
        restaurant_lng=float(row["restaurant_lng"]),
        customer_lat=float(addr["lat"]),
        customer_lng=float(addr["lng"]),
        status=str(row["status"]),
        placed_at=str(row["placed_at"]),
        estimated_delivery_mins=int(row["estimated_delivery_mins"] or 28),
    )


def _serialize_order_card(partner: Any, row: Any) -> DeliveryOrderCard:
    addr = json.loads(row["address_snapshot_json"])
    items = json.loads(row["items_snapshot_json"])
    item_count = sum(int(i.get("quantity", 1)) for i in items)
    first_name = (str(row["customer_full_name"] or "Customer").strip() or "Customer").split()[0]

    p_lat, p_lng = float(partner["current_lat"]), float(partner["current_lng"])
    r_lat, r_lng = float(row["restaurant_lat"]), float(row["restaurant_lng"])
    c_lat, c_lng = float(addr["lat"]), float(addr["lng"])

    if row["status"] in ("PICKED_UP", "ON_THE_WAY"):
        route_est = estimate_route(p_lat, p_lng, c_lat, c_lng)
    else:
        route_est = estimate_route(p_lat, p_lng, c_lat, c_lng, waypoints=[(r_lat, r_lng)])

    payout = int(row["partner_payout_amount"] or 0)
    if payout <= 0:
        payout = compute_partner_payout(int(row["delivery_fee"] or 0), route_est.distance_km)

    return DeliveryOrderCard(
        order_id=str(row["id"]),
        restaurant_id=str(row["restaurant_id"]),
        restaurant_name=str(row["restaurant_name"]),
        restaurant_locality=str(row["restaurant_locality"]),
        restaurant_lat=r_lat,
        restaurant_lng=r_lng,
        customer_first_name=first_name,
        drop_area=str(addr.get("area", "Nearby")),
        drop_line1=str(addr.get("line1", "")),
        drop_lat=c_lat,
        drop_lng=c_lng,
        status=str(row["status"]),
        dispatch_status=str(row["dispatch_status"] or "ASSIGNED"),
        waitlist_reason=str(row["waitlist_reason"] or ""),
        item_count=item_count,
        grand_total=int(row["grand_total"]),
        payout_amount=payout,
        tip_amount=int(row["tip_amount"] or 0),
        has_qr_label=bool(row["active_qr_key"]),
        distance_km=route_est.distance_km,
        eta_mins=route_est.duration_mins,
        map_source=route_est.source,
        route_polyline=[RoutePoint(**pt) for pt in route_est.polyline],
        placed_at=str(row["placed_at"]),
        picked_up_at=row["picked_up_at"],
        delivered_at=row["delivered_at"],
    )


def _fetch_active_orders_for_partner(conn: Any, partner_id: str) -> list[Any]:
    return conn.execute(
        """
        SELECT o.*,
               r.name AS restaurant_name,
               r.locality AS restaurant_locality,
               r.lat AS restaurant_lat,
               r.lng AS restaurant_lng,
               u.full_name AS customer_full_name,
               qr.qr_key AS active_qr_key
        FROM orders o
        JOIN restaurants r ON r.id = o.restaurant_id
        JOIN users u ON u.id = o.user_id
        LEFT JOIN pickup_qr_keys qr ON qr.order_id = o.id
        WHERE o.assigned_partner_id = ?
          AND o.status IN ('CONFIRMED', 'PREPARING', 'PACKED', 'ORDER_READY', 'PICKED_UP', 'ON_THE_WAY')
        ORDER BY o.placed_at ASC
        """,
        (partner_id,),
    ).fetchall()


def _find_batchable_orders(conn: Any, partner: Any, active_rows: list[Any]) -> list[BatchableOrderCard]:
    if str(partner["availability_status"]) == "NOT_AVAILABLE":
        return []
    unassigned = conn.execute(
        """
        SELECT o.*,
               r.name AS restaurant_name,
               r.locality AS restaurant_locality,
               r.lat AS restaurant_lat,
               r.lng AS restaurant_lng,
               u.full_name AS customer_full_name,
               qr.qr_key AS active_qr_key
        FROM orders o
        JOIN restaurants r ON r.id = o.restaurant_id
        JOIN users u ON u.id = o.user_id
        LEFT JOIN pickup_qr_keys qr ON qr.order_id = o.id
        WHERE o.assigned_partner_id IS NULL
          AND o.status IN ('PACKED', 'ORDER_READY')
        ORDER BY o.grand_total DESC, o.placed_at ASC
        """
    ).fetchall()

    active_pts = [_row_to_route_point(r) for r in active_rows]
    batchable: list[BatchableOrderCard] = []
    for row in unassigned:
        cand_pt = _row_to_route_point(row)
        ev = evaluate_multi_order_batch(
            float(partner["current_lat"]),
            float(partner["current_lng"]),
            active_pts,
            cand_pt,
            max_range_km=3.0,
            max_batch_orders=3,
        )
        if not ev.eligible:
            continue
        base_card = _serialize_order_card(partner, row)
        batchable.append(
            BatchableOrderCard(
                **base_card.model_dump(),
                pickup_distance_km=ev.pickup_distance_km,
                drop_distance_km=ev.drop_distance_km,
                added_delay_mins=ev.added_delay_mins,
                eligibility_reason=ev.reason,
            )
        )
    return batchable


def _compute_delivered_metrics(conn: Any, partner_id: str) -> dict[str, int]:
    today_bdate = get_ist_business_date()
    rows = conn.execute(
        """
        SELECT delivery_fee, partner_payout_amount, tip_amount, delivered_at, placed_at
        FROM orders
        WHERE assigned_partner_id = ? AND status = 'DELIVERED'
        """,
        (partner_id,),
    ).fetchall()

    m = {
        "today_deliveries_count": 0,
        "total_deliveries_count": 0,
        "today_delivery_payout": 0,
        "total_delivery_payout": 0,
        "today_tips_count": 0,
        "total_tips_count": 0,
        "today_tips_amount": 0,
        "total_tips_amount": 0,
    }
    for r in rows:
        payout = int(r["partner_payout_amount"] or 0)
        if payout <= 0:
            payout = compute_partner_payout(int(r["delivery_fee"] or 0), 2.0)
        tip = int(r["tip_amount"] or 0)
        ref_ts = r["delivered_at"] or r["placed_at"]
        try:
            bdate = get_ist_business_date(
                datetime.fromisoformat(str(ref_ts).replace("Z", "+00:00"))
            )
        except Exception:
            bdate = ""

        m["total_deliveries_count"] += 1
        m["total_delivery_payout"] += payout
        if tip > 0:
            m["total_tips_count"] += 1
            m["total_tips_amount"] += tip

        if bdate == today_bdate:
            m["today_deliveries_count"] += 1
            m["today_delivery_payout"] += payout
            if tip > 0:
                m["today_tips_count"] += 1
                m["today_tips_amount"] += tip

    m["today_amount_received"] = m["today_delivery_payout"] + m["today_tips_amount"]
    m["total_amount_received"] = m["total_delivery_payout"] + m["total_tips_amount"]
    return m


# ---------------------------------------------------------------------------
# REST Endpoints
# ---------------------------------------------------------------------------

@router.get("/dashboard", response_model=DeliveryDashboardResponse)
def delivery_dashboard(
    user: AuthenticatedUser = Depends(require_permission(Permission.DELIVERY_VIEW_DASHBOARD)),
) -> DeliveryDashboardResponse:
    with get_connection() as conn:
        partner = _get_partner_row(conn, user)
        pid = str(partner["id"])
        profile = _build_profile_summary(conn, partner)
        active_rows = _fetch_active_orders_for_partner(conn, pid)
        active_cards = [_serialize_order_card(partner, r) for r in active_rows]
        batchable = _find_batchable_orders(conn, partner, active_rows)
        waiting_cnt = int(
            conn.execute(
                """
                SELECT COUNT(*) AS cnt FROM orders
                WHERE assigned_partner_id IS NULL
                  AND status IN ('CONFIRMED', 'PREPARING', 'PACKED', 'ORDER_READY')
                """
            ).fetchone()["cnt"]
        )
        requeued_cnt = int(
            conn.execute(
                """
                SELECT COUNT(*) AS cnt FROM orders
                WHERE assigned_partner_id IS NULL
                  AND status IN ('CONFIRMED', 'PREPARING', 'PACKED', 'ORDER_READY')
                  AND waitlist_reason IN ('PARTNER_CANCELLED', 'PARTNER_NOT_AVAILABLE')
                """
            ).fetchone()["cnt"]
        )
        metrics = _compute_delivered_metrics(conn, pid)

    return DeliveryDashboardResponse(
        profile=profile,
        today_deliveries_count=metrics["today_deliveries_count"],
        total_deliveries_count=metrics["total_deliveries_count"],
        today_amount_received=metrics["today_amount_received"],
        total_amount_received=metrics["total_amount_received"],
        today_delivery_payout=metrics["today_delivery_payout"],
        total_delivery_payout=metrics["total_delivery_payout"],
        today_tips_count=metrics["today_tips_count"],
        total_tips_count=metrics["total_tips_count"],
        today_tips_amount=metrics["today_tips_amount"],
        total_tips_amount=metrics["total_tips_amount"],
        active_orders_count=len(active_cards),
        nearby_batchable_count=len(batchable),
        waiting_queue_count=waiting_cnt,
        requeued_orders_count=requeued_cnt,
        active_orders=active_cards,
    )


@router.patch("/status")
def update_availability_status(
    payload: UpdateAvailabilityRequest,
    user: AuthenticatedUser = Depends(require_permission(Permission.DELIVERY_MANAGE_AVAILABILITY)),
) -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        partner = _get_partner_row(conn, user)
        result = set_partner_manual_status(
            conn, str(partner["id"]), payload.availability_status, now
        )
    return result


@router.get("/assignments", response_model=DeliveryAssignmentsResponse)
def list_assignments(
    user: AuthenticatedUser = Depends(require_permission(Permission.DELIVERY_VIEW_ASSIGNMENTS)),
) -> DeliveryAssignmentsResponse:
    with get_connection() as conn:
        partner = _get_partner_row(conn, user)
        profile = _build_profile_summary(conn, partner)
        active_rows = _fetch_active_orders_for_partner(conn, str(partner["id"]))
        active_cards = [_serialize_order_card(partner, r) for r in active_rows]
        batchable = _find_batchable_orders(conn, partner, active_rows)
        waiting_rows = conn.execute(
            """
            SELECT o.id, o.status, o.grand_total, o.delivery_fee, o.partner_payout_amount,
                   o.tip_amount, o.waitlist_reason, o.placed_at,
                   o.address_snapshot_json, o.items_snapshot_json,
                   r.name AS restaurant_name, r.locality AS restaurant_locality
            FROM orders o
            JOIN restaurants r ON r.id = o.restaurant_id
            WHERE o.assigned_partner_id IS NULL
              AND o.status IN ('CONFIRMED', 'PREPARING', 'PACKED', 'ORDER_READY')
            ORDER BY
                CASE WHEN o.waitlist_reason IN ('PARTNER_CANCELLED', 'PARTNER_NOT_AVAILABLE') THEN 0 ELSE 1 END,
                o.grand_total DESC,
                o.placed_at ASC
            """
        ).fetchall()
        waiting_summary: list[WaitingOrderSummary] = []
        for w in waiting_rows:
            items = json.loads(w["items_snapshot_json"] or "[]")
            item_count = sum(int(i.get("quantity", 1)) for i in items)
            payout = int(w["partner_payout_amount"] or 0)
            if payout <= 0:
                payout = compute_partner_payout(int(w["delivery_fee"] or 0), 2.0)
            reason = str(w["waitlist_reason"] or "NO_PARTNER_AVAILABLE")
            waiting_summary.append(
                WaitingOrderSummary(
                    order_id=str(w["id"]),
                    restaurant_name=str(w["restaurant_name"]),
                    restaurant_locality=str(w["restaurant_locality"] or ""),
                    drop_area=str(json.loads(w["address_snapshot_json"]).get("area", "Nearby")),
                    status=str(w["status"]),
                    item_count=item_count,
                    grand_total=int(w["grand_total"]),
                    payout_amount=payout,
                    tip_amount=int(w["tip_amount"] or 0),
                    waitlist_reason=reason,
                    released_by_partner=reason in ("PARTNER_CANCELLED", "PARTNER_NOT_AVAILABLE"),
                    placed_at=str(w["placed_at"]),
                )
            )
    return DeliveryAssignmentsResponse(
        profile=profile,
        active_orders=active_cards,
        nearby_batchable_orders=batchable,
        waiting_orders_summary=waiting_summary,
    )


@router.post("/orders/{order_id}/claim-batch", response_model=DeliveryOrderCard)
def claim_nearby_batch_order(
    order_id: str,
    user: AuthenticatedUser = Depends(require_permission(Permission.DELIVERY_ACCEPT_ASSIGNMENT)),
) -> DeliveryOrderCard:
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        partner = _get_partner_row(conn, user)
        if str(partner["availability_status"]) == "NOT_AVAILABLE":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Switch to Available before claiming orders.",
            )
        row = conn.execute(
            """
            SELECT o.*, r.name AS restaurant_name, r.locality AS restaurant_locality,
                   r.lat AS restaurant_lat, r.lng AS restaurant_lng,
                   u.full_name AS customer_full_name, qr.qr_key AS active_qr_key
            FROM orders o
            JOIN restaurants r ON r.id = o.restaurant_id
            JOIN users u ON u.id = o.user_id
            LEFT JOIN pickup_qr_keys qr ON qr.order_id = o.id
            WHERE o.id = ?
            """,
            (order_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Order not found.")
        if row["assigned_partner_id"] is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Order is already assigned to a delivery partner.",
            )
        if row["status"] not in ("CONFIRMED", "PREPARING", "PACKED", "ORDER_READY"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Order in status {row['status']} cannot be claimed.",
            )

        active_rows = _fetch_active_orders_for_partner(conn, str(partner["id"]))
        active_pts = [_row_to_route_point(r) for r in active_rows]
        cand_pt = _row_to_route_point(row)

        if active_pts:
            ev = evaluate_multi_order_batch(
                float(partner["current_lat"]),
                float(partner["current_lng"]),
                active_pts,
                cand_pt,
                max_range_km=3.0,
                max_batch_orders=3,
            )
            if not ev.eligible:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=ev.reason)

        cur = conn.execute(
            """
            UPDATE orders
            SET assigned_partner_id = ?,
                dispatch_status = 'ASSIGNED',
                waitlist_reason = '',
                assigned_at = ?,
                updated_at = ?
            WHERE id = ?
              AND assigned_partner_id IS NULL
              AND status IN ('CONFIRMED', 'PREPARING', 'PACKED', 'ORDER_READY')
            """,
            (partner["id"], now, now, order_id),
        )
        if cur.rowcount != 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Another delivery partner has already accepted this order.",
            )
        conn.execute(
            "UPDATE delivery_partner_notifications SET assigned_partner_id = ? WHERE order_id = ?",
            (partner["id"], order_id),
        )
        location_hub.notify_order(order_id)

        updated = conn.execute(
            """
            SELECT o.*, r.name AS restaurant_name, r.locality AS restaurant_locality,
                   r.lat AS restaurant_lat, r.lng AS restaurant_lng,
                   u.full_name AS customer_full_name, qr.qr_key AS active_qr_key
            FROM orders o
            JOIN restaurants r ON r.id = o.restaurant_id
            JOIN users u ON u.id = o.user_id
            LEFT JOIN pickup_qr_keys qr ON qr.order_id = o.id
            WHERE o.id = ?
            """,
            (order_id,),
        ).fetchone()
    return _serialize_order_card(partner, updated)


@router.get("/orders/{order_id}/navigation", response_model=DeliveryNavigationResponse)
def partner_order_navigation(
    order_id: str,
    request: Request,
    origin_lat: float | None = Query(default=None, ge=-90.0, le=90.0),
    origin_lng: float | None = Query(default=None, ge=-180.0, le=180.0),
    user: AuthenticatedUser = Depends(require_delivery_assignment("order_id")),
    _perm: AuthenticatedUser = Depends(require_permission(Permission.DELIVERY_VIEW_ASSIGNMENTS)),
) -> DeliveryNavigationResponse:
    """Return turn-by-turn in-app navigation for the active pickup or delivery leg."""
    _ = request.state.delivery_partner_id
    with get_connection() as conn:
        partner = _get_partner_row(conn, user)
        row = conn.execute(
            """
            SELECT o.*,
                   r.name AS restaurant_name,
                   r.locality AS restaurant_locality,
                   r.lat AS restaurant_lat,
                   r.lng AS restaurant_lng,
                   u.full_name AS customer_full_name,
                   qr.qr_key AS active_qr_key
            FROM orders o
            JOIN restaurants r ON r.id = o.restaurant_id
            JOIN users u ON u.id = o.user_id
            LEFT JOIN pickup_qr_keys qr ON qr.order_id = o.id
            WHERE o.id = ?
            """,
            (order_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Order not found.")

    order_status = str(row["status"])
    if order_status in ("DELIVERED", "CANCELLED"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Navigation is unavailable for {order_status} orders.",
        )

    addr = json.loads(row["address_snapshot_json"])
    first_name = (str(row["customer_full_name"] or "Customer").strip() or "Customer").split()[0]
    rest_name = str(row["restaurant_name"])
    rest_locality = str(row["restaurant_locality"])
    drop_line1 = str(addr.get("line1", ""))
    drop_area = str(addr.get("area", "Nearby"))

    o_lat = float(origin_lat) if origin_lat is not None else float(partner["current_lat"])
    o_lng = float(origin_lng) if origin_lng is not None else float(partner["current_lng"])

    if order_status in ("CONFIRMED", "PREPARING", "PACKED", "ORDER_READY"):
        leg: Literal["PICKUP", "DELIVERY"] = "PICKUP"
        dest_name = rest_name
        dest_address = rest_locality
        d_lat = float(row["restaurant_lat"])
        d_lng = float(row["restaurant_lng"])
    else:
        leg = "DELIVERY"
        dest_name = f"Deliver to {first_name}"
        dest_address = f"{drop_line1}, {drop_area}".strip(", ")
        d_lat = float(addr["lat"])
        d_lng = float(addr["lng"])

    nav = estimate_navigation_route(
        o_lat,
        o_lng,
        d_lat,
        d_lng,
        destination_label=dest_name,
    )
    payout = int(row["partner_payout_amount"] or 0)
    if payout <= 0:
        payout = compute_partner_payout(int(row["delivery_fee"] or 0), nav.distance_km)

    return DeliveryNavigationResponse(
        order_id=str(row["id"]),
        order_status=order_status,
        leg=leg,
        origin_lat=round(o_lat, 6),
        origin_lng=round(o_lng, 6),
        destination_name=dest_name,
        destination_address=dest_address,
        destination_lat=d_lat,
        destination_lng=d_lng,
        distance_km=nav.distance_km,
        eta_mins=nav.duration_mins,
        map_source=nav.source,
        route_polyline=[RoutePoint(**pt) for pt in nav.polyline],
        steps=[
            NavigationStepResponse(
                instruction=s.instruction,
                maneuver=s.maneuver,
                distance_meters=s.distance_meters,
                duration_seconds=s.duration_seconds,
                start_lat=s.start_lat,
                start_lng=s.start_lng,
                end_lat=s.end_lat,
                end_lng=s.end_lng,
            )
            for s in nav.steps
        ],
        has_qr_label=bool(row["active_qr_key"]),
        payout_amount=payout,
        tip_amount=int(row["tip_amount"] or 0),
        customer_first_name=first_name,
        restaurant_name=rest_name,
        restaurant_locality=rest_locality,
        drop_area=drop_area,
        drop_line1=drop_line1,
    )


@router.post("/orders/{order_id}/release")
def partner_release_order(
    order_id: str,
    request: Request,
    _user: AuthenticatedUser = Depends(require_delivery_assignment("order_id")),
    _perm: AuthenticatedUser = Depends(require_permission(Permission.DELIVERY_UPDATE_STATUS)),
) -> dict[str, Any]:
    """Cancel/release an assigned unpicked order back into the open queue for all partners."""
    now = datetime.now(timezone.utc).isoformat()
    partner_id = str(request.state.delivery_partner_id)
    with get_connection() as conn:
        result = release_partner_order(
            conn, order_id, partner_id, now, waitlist_reason="PARTNER_CANCELLED"
        )
    return result


@router.post("/orders/{order_id}/pickup")
def partner_confirm_pickup(
    order_id: str,
    payload: PickupQrRequest,
    request: Request,
    _user: AuthenticatedUser = Depends(require_delivery_assignment("order_id")),
    _perm: AuthenticatedUser = Depends(require_permission(Permission.DELIVERY_CONFIRM_PICKUP)),
) -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    _ = request.state.delivery_partner_id
    with get_connection() as conn:
        order = conn.execute(
            "SELECT id, restaurant_id, status FROM orders WHERE id = ?", (order_id,)
        ).fetchone()
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found.")
        if order["status"] not in ("PACKED", "ORDER_READY"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Order must be PACKED or ORDER_READY before pickup (current: {order['status']}).",
            )
        active_qr = conn.execute(
            "SELECT qr_key FROM pickup_qr_keys WHERE order_id = ?", (order_id,)
        ).fetchone()
        if active_qr is not None:
            if not payload.qr_key.strip():
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Please enter the 6-character pickup QR code from the parcel sticker.",
                )
            verify_pickup_qr_scan(conn, order_id, str(order["restaurant_id"]), payload.qr_key)

        result = confirm_order_pickup(conn, order_id, now)
    return result


@router.post("/orders/{order_id}/on-the-way")
def partner_mark_on_the_way(
    order_id: str,
    _user: AuthenticatedUser = Depends(require_delivery_assignment("order_id")),
    _perm: AuthenticatedUser = Depends(require_permission(Permission.DELIVERY_UPDATE_STATUS)),
) -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        order = conn.execute(
            "SELECT status FROM orders WHERE id = ?", (order_id,)
        ).fetchone()
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found.")
        if order["status"] not in ("PICKED_UP", "ON_THE_WAY"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Order must be picked up first.",
            )
        conn.execute(
            "UPDATE orders SET status = 'ON_THE_WAY', updated_at = ? WHERE id = ?",
            (now, order_id),
        )
        location_hub.notify_order(order_id)
    return {"order_id": order_id, "status": "ON_THE_WAY"}


@router.post("/orders/{order_id}/deliver")
def partner_complete_delivery(
    order_id: str,
    _user: AuthenticatedUser = Depends(require_delivery_assignment("order_id")),
    _perm: AuthenticatedUser = Depends(require_permission(Permission.DELIVERY_COMPLETE_DELIVERY)),
) -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        order = conn.execute(
            "SELECT status FROM orders WHERE id = ?", (order_id,)
        ).fetchone()
        if order is None:
            raise HTTPException(status_code=404, detail="Order not found.")
        if order["status"] not in ("PICKED_UP", "ON_THE_WAY"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Order must be picked up before completing delivery.",
            )
        result = complete_order_delivery(conn, order_id, now)
    return result


@router.get("/history", response_model=list[DeliveryOrderCard])
def delivery_history(
    user: AuthenticatedUser = Depends(require_permission(Permission.DELIVERY_VIEW_HISTORY)),
) -> list[DeliveryOrderCard]:
    with get_connection() as conn:
        partner = _get_partner_row(conn, user)
        rows = conn.execute(
            """
            SELECT o.*,
                   r.name AS restaurant_name,
                   r.locality AS restaurant_locality,
                   r.lat AS restaurant_lat,
                   r.lng AS restaurant_lng,
                   u.full_name AS customer_full_name,
                   qr.qr_key AS active_qr_key
            FROM orders o
            JOIN restaurants r ON r.id = o.restaurant_id
            JOIN users u ON u.id = o.user_id
            LEFT JOIN pickup_qr_keys qr ON qr.order_id = o.id
            WHERE o.assigned_partner_id = ? AND o.status = 'DELIVERED'
            ORDER BY COALESCE(o.delivered_at, o.placed_at) DESC
            """,
            (str(partner["id"]),),
        ).fetchall()
    return [_serialize_order_card(partner, r) for r in rows]


@router.get("/earnings", response_model=DeliveryEarningsResponse)
def delivery_earnings(
    user: AuthenticatedUser = Depends(require_permission(Permission.DELIVERY_VIEW_EARNINGS)),
) -> DeliveryEarningsResponse:
    with get_connection() as conn:
        partner = _get_partner_row(conn, user)
        pid = str(partner["id"])
        metrics = _compute_delivered_metrics(conn, pid)
        rows = conn.execute(
            """
            SELECT o.id, o.delivery_fee, o.partner_payout_amount, o.tip_amount,
                   o.delivered_at, o.placed_at, o.address_snapshot_json,
                   r.name AS restaurant_name
            FROM orders o
            JOIN restaurants r ON r.id = o.restaurant_id
            WHERE o.assigned_partner_id = ? AND o.status = 'DELIVERED'
            ORDER BY COALESCE(o.delivered_at, o.placed_at) DESC
            """,
            (pid,),
        ).fetchall()

    ledger: list[EarningsLedgerEntry] = []
    for r in rows:
        payout = int(r["partner_payout_amount"] or 0)
        if payout <= 0:
            payout = compute_partner_payout(int(r["delivery_fee"] or 0), 2.0)
        tip = int(r["tip_amount"] or 0)
        area = str(json.loads(r["address_snapshot_json"]).get("area", "Nearby"))
        ledger.append(
            EarningsLedgerEntry(
                order_id=str(r["id"]),
                restaurant_name=str(r["restaurant_name"]),
                drop_area=area,
                delivered_at=str(r["delivered_at"] or r["placed_at"]),
                payout_amount=payout,
                tip_amount=tip,
                total_received=payout + tip,
                has_tip=tip > 0,
            )
        )

    return DeliveryEarningsResponse(
        deliveries_done_count=metrics["total_deliveries_count"],
        today_deliveries_count=metrics["today_deliveries_count"],
        total_amount_received=metrics["total_amount_received"],
        today_amount_received=metrics["today_amount_received"],
        delivery_payout_total=metrics["total_delivery_payout"],
        tips_received_count=metrics["total_tips_count"],
        today_tips_count=metrics["today_tips_count"],
        tips_received_amount=metrics["total_tips_amount"],
        today_tips_amount=metrics["today_tips_amount"],
        ledger=ledger,
    )


# ---------------------------------------------------------------------------
# WebSocket-ONLY Live Location Tracking
# ---------------------------------------------------------------------------

@router.websocket("/location/ws")
async def delivery_location_ws(
    websocket: WebSocket,
    token: str | None = Query(default=None),
) -> None:
    """Live GPS WebSocket stream exclusively for delivery partner location tracking."""
    if not token:
        await websocket.close(code=1008, reason="Authentication token required.")
        return
    try:
        user = verify_access_token(token)
    except (InvalidTokenError, NotImplementedError):
        await websocket.close(code=1008, reason="Invalid authentication token.")
        return

    if (
        not user.is_active
        or user.account_type != AccountType.DELIVERY_PARTNER
        or not has_permission(user.account_type, Permission.DELIVERY_UPDATE_STATUS)
    ):
        await websocket.close(code=1008, reason="Delivery partner authorization required.")
        return

    with get_connection() as conn:
        partner = conn.execute(
            "SELECT id, availability_status, current_lat, current_lng FROM delivery_partner_directory WHERE user_id = ? AND is_active = 1",
            (str(user.id),),
        ).fetchone()
    if partner is None:
        await websocket.close(code=1008, reason="No active delivery partner profile.")
        return

    partner_id = str(partner["id"])
    await websocket.accept()
    await websocket.send_json(
        {
            "type": "location_connected",
            "partner_id": partner_id,
            "availability_status": str(partner["availability_status"]),
            "lat": float(partner["current_lat"]),
            "lng": float(partner["current_lng"]),
        }
    )

    try:
        while True:
            raw = await websocket.receive_text()
            if raw.strip().lower() == "ping":
                await websocket.send_json({"type": "pong"})
                continue
            try:
                msg = json.loads(raw)
                lat = float(msg["lat"])
                lng = float(msg["lng"])
                heading = float(msg["heading"]) if msg.get("heading") is not None else None
            except Exception:
                await websocket.send_json({"type": "error", "detail": "Invalid lat/lng payload."})
                continue

            if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0):
                await websocket.send_json({"type": "error", "detail": "Coordinates out of range."})
                continue

            now = datetime.now(timezone.utc).isoformat()
            with get_connection() as conn:
                conn.execute(
                    """
                    UPDATE delivery_partner_directory
                    SET current_lat = ?, current_lng = ?, location_updated_at = ?
                    WHERE id = ?
                    """,
                    (round(lat, 6), round(lng, 6), now, partner_id),
                )
                conn.execute(
                    """
                    INSERT INTO delivery_location_logs (id, partner_id, lat, lng, heading, recorded_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (f"loc-{uuid4().hex[:12]}", partner_id, round(lat, 6), round(lng, 6), heading, now),
                )
                location_hub.notify_partner_orders(conn, partner_id)

            await websocket.send_json(
                {
                    "type": "location_ack",
                    "lat": round(lat, 6),
                    "lng": round(lng, 6),
                    "recorded_at": now,
                }
            )
    except WebSocketDisconnect:
        return


# ---------------------------------------------------------------------------
# Optional Break, Hydration & Refreshment Wellness Endpoints (Advisory Only)
# ---------------------------------------------------------------------------

@router.get("/wellness/recommendations")
def api_delivery_wellness_recommendations(
    user: AuthenticatedUser = Depends(require_permission(Permission.DELIVERY_VIEW_DASHBOARD)),
) -> dict[str, Any]:
    return get_delivery_wellness_recommendations(str(user.id))


@router.get("/wellness/preferences")
def api_get_delivery_wellness_preferences(
    user: AuthenticatedUser = Depends(require_permission(Permission.DELIVERY_VIEW_DASHBOARD)),
) -> dict[str, Any]:
    return get_wellness_preferences(str(user.id))


@router.patch("/wellness/preferences")
def api_update_delivery_wellness_preferences(
    payload: WellnessPreferencesUpdate,
    user: AuthenticatedUser = Depends(require_permission(Permission.DELIVERY_VIEW_DASHBOARD)),
) -> dict[str, Any]:
    return update_wellness_preferences(str(user.id), payload)


@router.delete("/wellness/health-data")
def api_delete_delivery_wellness_health_data(
    user: AuthenticatedUser = Depends(require_permission(Permission.DELIVERY_VIEW_DASHBOARD)),
) -> dict[str, Any]:
    return delete_wellness_health_data(str(user.id))
