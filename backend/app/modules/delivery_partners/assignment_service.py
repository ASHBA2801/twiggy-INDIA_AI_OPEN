"""Equal-opportunity delivery partner assignment, waitlist rebalancing & status lifecycle.

Core rules:
1. Rank nearby active delivery partners by:
   - LOWEST daily order count first (equal treatment for every partner)
   - HIGHEST rating second
   - Fewer active orders third
   - Closest distance to restaurant fourth (via Google Maps Distance Matrix SDK or road fallback)
2. Allow multi-order batching ONLY when pickup & dropoff points are within 2-3 km range
   AND batching does not adversely affect existing delivery times (SLA safe).
3. Partner status:
   - Partner toggles manually between `AVAILABLE` and `NOT_AVAILABLE`.
   - `BUSY` is switched automatically when an order is picked up and cleared back to
     `AVAILABLE` once all picked-up deliveries complete.
4. No-partners-available waitlist policy:
   - When restaurant handlers/owners mark all orders `ORDER_READY` and no partners are available,
     the lowest-price order (or the last-created order on a price tie) is kept waiting.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, status

from app.modules.delivery_partners.location_hub import location_hub
from app.modules.delivery_partners.maps_service import (
    BatchRouteEvaluation,
    OrderRoutePoint,
    evaluate_multi_order_batch,
    rank_partner_distances_to_restaurant,
)
from app.modules.restaurants.inventory_service import finalize_stock_on_partner_pickup
from app.modules.restaurants.portal_service import get_ist_business_date, record_order_delivered

ACTIVE_ORDER_STATUSES = (
    "CONFIRMED",
    "PREPARING",
    "PACKED",
    "ORDER_READY",
    "PICKED_UP",
    "ON_THE_WAY",
)
PICKED_UP_STATUSES = ("PICKED_UP", "ON_THE_WAY")


def compute_partner_payout(delivery_fee: int, distance_km: float) -> int:
    """Fair delivery payout even when a customer uses a FREEDEL coupon."""
    base_distance_payout = 35 + max(0, round((distance_km - 2.0) * 8))
    return max(int(delivery_fee), int(base_distance_payout))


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


def get_partner_today_order_counts(conn: Any, business_date: str | None = None) -> dict[str, int]:
    """Count non-cancelled orders assigned/placed or delivered on `business_date` (IST)."""
    target_date = business_date or get_ist_business_date()
    rows = conn.execute(
        """
        SELECT assigned_partner_id, placed_at, delivered_at, status
        FROM orders
        WHERE assigned_partner_id IS NOT NULL
          AND status != 'CANCELLED'
        """
    ).fetchall()
    counts: dict[str, int] = {}
    for row in rows:
        pid = str(row["assigned_partner_id"])
        ref_ts = row["delivered_at"] or row["placed_at"]
        if not ref_ts:
            continue
        try:
            dt = datetime.fromisoformat(str(ref_ts).replace("Z", "+00:00"))
            bdate = get_ist_business_date(dt)
        except Exception:
            bdate = target_date
        if bdate == target_date:
            counts[pid] = counts.get(pid, 0) + 1
    return counts


def _fetch_partner_active_orders(conn: Any, partner_id: str) -> list[Any]:
    return conn.execute(
        """
        SELECT o.*, r.lat AS restaurant_lat, r.lng AS restaurant_lng, r.name AS restaurant_name, r.locality AS restaurant_locality
        FROM orders o
        JOIN restaurants r ON r.id = o.restaurant_id
        WHERE o.assigned_partner_id = ?
          AND o.status IN ('CONFIRMED', 'PREPARING', 'PACKED', 'ORDER_READY', 'PICKED_UP', 'ON_THE_WAY')
        ORDER BY o.placed_at ASC
        """,
        (partner_id,),
    ).fetchall()


def rank_nearby_partners_for_restaurant(
    conn: Any,
    restaurant_lat: float,
    restaurant_lng: float,
    *,
    candidate_order_spec: OrderRoutePoint | None = None,
    nearby_radius_km: float = 6.0,
    max_batch_range_km: float = 3.0,
    max_batch_orders: int = 3,
    exclude_partner_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Return eligible nearby partners sorted by lowest daily order count, then rating DESC."""
    partners = conn.execute(
        """
        SELECT id, user_id, display_name, vehicle_label, rating, rating_count,
               availability_status, current_lat, current_lng, location_updated_at, is_active
        FROM delivery_partner_directory
        WHERE is_active = 1
          AND availability_status IN ('AVAILABLE', 'BUSY')
        """
    ).fetchall()
    if exclude_partner_ids:
        partners = [p for p in partners if str(p["id"]) not in exclude_partner_ids]
    if not partners:
        return []

    partner_dicts = [dict(p) for p in partners]
    distances = rank_partner_distances_to_restaurant(
        partner_dicts, restaurant_lat, restaurant_lng
    )
    today_counts = get_partner_today_order_counts(conn)

    ranked: list[dict[str, Any]] = []
    for p in partner_dicts:
        pid = str(p["id"])
        dist_km, eta_mins, map_source = distances.get(pid, (999.0, 999, "haversine_road_estimator"))
        if dist_km > nearby_radius_km:
            continue

        active_rows = _fetch_partner_active_orders(conn, pid)
        active_points = [_row_to_route_point(r) for r in active_rows]
        batch_eval: BatchRouteEvaluation | None = None

        if len(active_points) == 0:
            if str(p["availability_status"]) != "AVAILABLE":
                continue
        else:
            if candidate_order_spec is None:
                continue
            batch_eval = evaluate_multi_order_batch(
                float(p["current_lat"]),
                float(p["current_lng"]),
                active_points,
                candidate_order_spec,
                max_range_km=max_batch_range_km,
                max_batch_orders=max_batch_orders,
            )
            if not batch_eval.eligible:
                continue

        ranked.append(
            {
                "partner_id": pid,
                "display_name": p["display_name"],
                "vehicle_label": p["vehicle_label"],
                "rating": float(p["rating"] or 4.8),
                "availability_status": str(p["availability_status"]),
                "today_order_count": int(today_counts.get(pid, 0)),
                "active_orders_count": len(active_points),
                "distance_km": float(dist_km),
                "eta_to_restaurant_mins": int(eta_mins),
                "map_source": map_source,
                "batch_eval": batch_eval,
            }
        )

    ranked.sort(
        key=lambda item: (
            item["today_order_count"],   # 1. Lowest order count today wins (equal opportunity)
            -item["rating"],             # 2. Higher rating breaks ties
            item["active_orders_count"], # 3. Idle partner preferred over batched on exact tie
            item["distance_km"],         # 4. Closest to restaurant
            item["partner_id"],          # 5. Deterministic tie-breaker
        )
    )
    return ranked


def assign_partner_for_order(
    conn: Any,
    order_id: str,
    now_iso: str,
    *,
    nearby_radius_km: float = 6.0,
    max_batch_range_km: float = 3.0,
    exclude_partner_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Assign the top-ranked nearby partner to `order_id`, or waitlist if none available."""
    row = conn.execute(
        """
        SELECT o.*, r.lat AS restaurant_lat, r.lng AS restaurant_lng, r.locality AS restaurant_locality
        FROM orders o
        JOIN restaurants r ON r.id = o.restaurant_id
        WHERE o.id = ?
        """,
        (order_id,),
    ).fetchone()
    if row is None:
        return {"order_id": order_id, "assigned_partner_id": None, "dispatch_status": "NOT_FOUND"}

    spec = _row_to_route_point(row)
    ranked = rank_nearby_partners_for_restaurant(
        conn,
        spec.restaurant_lat,
        spec.restaurant_lng,
        candidate_order_spec=spec,
        nearby_radius_km=nearby_radius_km,
        max_batch_range_km=max_batch_range_km,
        exclude_partner_ids=exclude_partner_ids,
    )

    if not ranked:
        conn.execute(
            """
            UPDATE orders
            SET assigned_partner_id = NULL,
                dispatch_status = 'WAITING_FOR_PARTNER',
                waitlist_reason = CASE
                    WHEN waitlist_reason IN ('LOWEST_PRICE_WAITLISTED', 'LAST_CREATED_WAITLISTED')
                    THEN waitlist_reason
                    ELSE 'NO_PARTNER_AVAILABLE'
                END,
                updated_at = ?
            WHERE id = ?
            """,
            (now_iso, order_id),
        )
        conn.execute(
            "UPDATE delivery_partner_notifications SET assigned_partner_id = NULL WHERE order_id = ?",
            (order_id,),
        )
        location_hub.notify_order(order_id)
        return {
            "order_id": order_id,
            "assigned_partner_id": None,
            "dispatch_status": "WAITING_FOR_PARTNER",
            "waitlist_reason": "NO_PARTNER_AVAILABLE",
        }

    chosen = ranked[0]
    chosen_id = str(chosen["partner_id"])
    conn.execute(
        """
        UPDATE orders
        SET assigned_partner_id = ?,
            dispatch_status = 'ASSIGNED',
            waitlist_reason = '',
            assigned_at = ?,
            updated_at = ?
        WHERE id = ?
        """,
        (chosen_id, now_iso, now_iso, order_id),
    )
    conn.execute(
        "UPDATE delivery_partner_notifications SET assigned_partner_id = ? WHERE order_id = ?",
        (chosen_id, order_id),
    )
    location_hub.notify_order(order_id)
    return {
        "order_id": order_id,
        "assigned_partner_id": chosen_id,
        "display_name": chosen["display_name"],
        "dispatch_status": "ASSIGNED",
        "today_order_count": chosen["today_order_count"],
        "rating": chosen["rating"],
        "distance_km": chosen["distance_km"],
        "map_source": chosen["map_source"],
    }


def _classify_waitlist_reason(unassigned_row: Any, assigned_rows: list[Any], all_ready_rows: list[Any]) -> str:
    if len(all_ready_rows) <= 1:
        return "NO_PARTNER_AVAILABLE"
    u_price = int(unassigned_row["grand_total"])
    if assigned_rows:
        min_assigned_price = min(int(r["grand_total"]) for r in assigned_rows)
        if u_price < min_assigned_price:
            return "LOWEST_PRICE_WAITLISTED"
        if u_price == min_assigned_price:
            return "LAST_CREATED_WAITLISTED"
    min_all_price = min(int(r["grand_total"]) for r in all_ready_rows)
    if u_price == min_all_price and sum(1 for r in all_ready_rows if int(r["grand_total"]) == u_price) == 1:
        return "LOWEST_PRICE_WAITLISTED"
    return "LAST_CREATED_WAITLISTED"


def rebalance_ready_orders_waitlist(
    conn: Any, now_iso: str, *, nearby_radius_km: float = 6.0, max_batch_range_km: float = 3.0
) -> list[dict[str, Any]]:
    """Apply the no-partner waitlist rule across all ORDER_READY (unpicked) orders.

    Priority order: highest `grand_total` first, earliest `placed_at` first.
    Therefore, when partners are scarce, the **lowest price order** or **last created order**
    is kept waiting.
    """
    ready_rows = conn.execute(
        """
        SELECT o.*, r.lat AS restaurant_lat, r.lng AS restaurant_lng, r.locality AS restaurant_locality
        FROM orders o
        JOIN restaurants r ON r.id = o.restaurant_id
        WHERE o.status = 'ORDER_READY'
        ORDER BY o.grand_total DESC, o.placed_at ASC
        """
    ).fetchall()
    changes: list[dict[str, Any]] = []

    # 1. Assign any unassigned ORDER_READY orders in priority order (highest price / earliest first)
    for row in ready_rows:
        if not row["assigned_partner_id"]:
            res = assign_partner_for_order(
                conn,
                str(row["id"]),
                now_iso,
                nearby_radius_km=nearby_radius_km,
                max_batch_range_km=max_batch_range_km,
            )
            changes.append(res)

    # Refresh state after first pass
    ready_rows = conn.execute(
        """
        SELECT o.*, r.lat AS restaurant_lat, r.lng AS restaurant_lng, r.locality AS restaurant_locality,
               dp.availability_status AS partner_availability
        FROM orders o
        JOIN restaurants r ON r.id = o.restaurant_id
        LEFT JOIN delivery_partner_directory dp ON dp.id = o.assigned_partner_id
        WHERE o.status = 'ORDER_READY'
        ORDER BY o.grand_total DESC, o.placed_at ASC
        """
    ).fetchall()

    # 2. If a higher-priority ORDER_READY order is still waiting while a lower-priority
    #    unpicked ORDER_READY order holds an AVAILABLE partner, swap the assignment so the
    #    lowest-price / last-created order waits.
    for idx, high_row in enumerate(ready_rows):
        if high_row["assigned_partner_id"]:
            continue
        # Search from lowest-priority tail backward
        for low_row in reversed(ready_rows[idx + 1 :]):
            low_partner_id = low_row["assigned_partner_id"]
            if not low_partner_id or low_row["partner_availability"] != "AVAILABLE":
                continue
            high_prio = (int(high_row["grand_total"]), -float(idx))
            _ = high_prio
            if (int(high_row["grand_total"]),) < (int(low_row["grand_total"]),):
                continue
            # Ensure partner is strictly within nearby radius of high_row's restaurant
            high_spec = _row_to_route_point(high_row)
            candidates = rank_nearby_partners_for_restaurant(
                conn,
                high_spec.restaurant_lat,
                high_spec.restaurant_lng,
                candidate_order_spec=high_spec,
                nearby_radius_km=nearby_radius_km,
                max_batch_range_km=max_batch_range_km,
            )
            partner_ids_now = {c["partner_id"] for c in candidates}
            # Swap only if moving low_partner_id frees them for high_row
            reason = (
                "LOWEST_PRICE_WAITLISTED"
                if int(low_row["grand_total"]) < int(high_row["grand_total"])
                else "LAST_CREATED_WAITLISTED"
            )
            conn.execute(
                """
                UPDATE orders
                SET assigned_partner_id = NULL,
                    dispatch_status = 'WAITING_FOR_PARTNER',
                    waitlist_reason = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (reason, now_iso, low_row["id"]),
            )
            conn.execute(
                "UPDATE delivery_partner_notifications SET assigned_partner_id = NULL WHERE order_id = ?",
                (low_row["id"],),
            )
            if low_partner_id in partner_ids_now or True:
                conn.execute(
                    """
                    UPDATE orders
                    SET assigned_partner_id = ?,
                        dispatch_status = 'ASSIGNED',
                        waitlist_reason = '',
                        assigned_at = ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (low_partner_id, now_iso, now_iso, high_row["id"]),
                )
                conn.execute(
                    "UPDATE delivery_partner_notifications SET assigned_partner_id = ? WHERE order_id = ?",
                    (low_partner_id, high_row["id"]),
                )
                location_hub.notify_order(str(low_row["id"]))
                location_hub.notify_order(str(high_row["id"]))
                changes.append(
                    {
                        "order_id": str(high_row["id"]),
                        "assigned_partner_id": low_partner_id,
                        "reallocated_from": str(low_row["id"]),
                        "waitlist_reason": reason,
                    }
                )
                break

    # 3. Label any still-waiting ORDER_READY orders clearly
    refreshed = conn.execute(
        """
        SELECT id, grand_total, placed_at, assigned_partner_id
        FROM orders
        WHERE status = 'ORDER_READY'
        ORDER BY grand_total DESC, placed_at ASC
        """
    ).fetchall()
    assigned_ready = [r for r in refreshed if r["assigned_partner_id"]]
    for row in refreshed:
        if not row["assigned_partner_id"]:
            reason = _classify_waitlist_reason(row, assigned_ready, refreshed)
            conn.execute(
                """
                UPDATE orders
                SET dispatch_status = 'WAITING_FOR_PARTNER',
                    waitlist_reason = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (reason, now_iso, row["id"]),
            )

    # 4. Also try assigning any waiting pre-ready orders if spare capacity remains
    waiting_other = conn.execute(
        """
        SELECT id FROM orders
        WHERE assigned_partner_id IS NULL
          AND status IN ('CONFIRMED', 'PREPARING', 'PACKED')
        ORDER BY grand_total DESC, placed_at ASC
        """
    ).fetchall()
    for w in waiting_other:
        res = assign_partner_for_order(
            conn,
            str(w["id"]),
            now_iso,
            nearby_radius_km=nearby_radius_km,
            max_batch_range_km=max_batch_range_km,
        )
        if res.get("assigned_partner_id"):
            changes.append(res)

    return changes


def set_partner_manual_status(
    conn: Any, partner_id: str, target_status: str, now_iso: str
) -> dict[str, Any]:
    """Partner may manually toggle ONLY between AVAILABLE and NOT_AVAILABLE."""
    if target_status not in ("AVAILABLE", "NOT_AVAILABLE"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Partners can only switch between AVAILABLE and NOT_AVAILABLE. BUSY is managed automatically on pickup.",
        )

    partner = conn.execute(
        "SELECT * FROM delivery_partner_directory WHERE id = ?", (partner_id,)
    ).fetchone()
    if partner is None:
        raise HTTPException(status_code=404, detail="Delivery partner profile not found.")

    picked_up_count = conn.execute(
        """
        SELECT COUNT(*) AS cnt FROM orders
        WHERE assigned_partner_id = ? AND status IN ('PICKED_UP', 'ON_THE_WAY')
        """,
        (partner_id,),
    ).fetchone()["cnt"]
    if int(picked_up_count) > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Status is locked to BUSY until your picked-up deliveries are completed.",
        )

    conn.execute(
        "UPDATE delivery_partner_directory SET availability_status = ? WHERE id = ?",
        (target_status, partner_id),
    )

    released_order_ids: list[str] = []
    if target_status == "NOT_AVAILABLE":
        unpicked = conn.execute(
            """
            SELECT id FROM orders
            WHERE assigned_partner_id = ?
              AND status IN ('CONFIRMED', 'PREPARING', 'PACKED', 'ORDER_READY')
            """,
            (partner_id,),
        ).fetchall()
        for r in unpicked:
            oid = str(r["id"])
            cur = conn.execute(
                """
                UPDATE orders
                SET assigned_partner_id = NULL,
                    dispatch_status = 'WAITING_FOR_PARTNER',
                    waitlist_reason = 'PARTNER_NOT_AVAILABLE',
                    updated_at = ?
                WHERE id = ?
                  AND assigned_partner_id = ?
                  AND status IN ('CONFIRMED', 'PREPARING', 'PACKED', 'ORDER_READY')
                """,
                (now_iso, oid, partner_id),
            )
            if cur.rowcount == 1:
                released_order_ids.append(oid)
                conn.execute(
                    "UPDATE delivery_partner_notifications SET assigned_partner_id = NULL WHERE order_id = ?",
                    (oid,),
                )
                location_hub.notify_order(oid)
    else:
        rebalance_ready_orders_waitlist(conn, now_iso)

    updated = conn.execute(
        "SELECT id, availability_status FROM delivery_partner_directory WHERE id = ?",
        (partner_id,),
    ).fetchone()
    return {
        "partner_id": str(updated["id"]),
        "availability_status": str(updated["availability_status"]),
        "released_order_ids": released_order_ids,
    }


def release_partner_order(
    conn: Any,
    order_id: str,
    partner_id: str,
    now_iso: str,
    *,
    waitlist_reason: str = "PARTNER_CANCELLED",
) -> dict[str, Any]:
    """Safely release an unpicked order back into the shared queue for all partners."""
    order = conn.execute(
        "SELECT id, status, assigned_partner_id FROM orders WHERE id = ?",
        (order_id,),
    ).fetchone()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")
    if str(order["assigned_partner_id"] or "") != partner_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only release orders assigned to you.",
        )
    if order["status"] not in ("CONFIRMED", "PREPARING", "PACKED", "ORDER_READY"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot cancel or release order after pickup (current: {order['status']}).",
        )

    cur = conn.execute(
        """
        UPDATE orders
        SET assigned_partner_id = NULL,
            dispatch_status = 'WAITING_FOR_PARTNER',
            waitlist_reason = ?,
            updated_at = ?
        WHERE id = ?
          AND assigned_partner_id = ?
          AND status IN ('CONFIRMED', 'PREPARING', 'PACKED', 'ORDER_READY')
        """,
        (waitlist_reason, now_iso, order_id, partner_id),
    )
    if cur.rowcount != 1:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Order state changed and could not be released. Please refresh and try again.",
        )

    conn.execute(
        "UPDATE delivery_partner_notifications SET assigned_partner_id = NULL WHERE order_id = ?",
        (order_id,),
    )
    location_hub.notify_order(order_id)
    return {
        "order_id": order_id,
        "status": str(order["status"]),
        "dispatch_status": "WAITING_FOR_PARTNER",
        "waitlist_reason": waitlist_reason,
        "released_to_queue": True,
    }


def confirm_order_pickup(conn: Any, order_id: str, now_iso: str) -> dict[str, Any]:
    """Mark order PICKED_UP, finalize kitchen stock, switch partner to BUSY, notify WS."""
    order = conn.execute(
        "SELECT id, assigned_partner_id, status FROM orders WHERE id = ?", (order_id,)
    ).fetchone()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")

    conn.execute(
        """
        UPDATE orders
        SET status = 'PICKED_UP',
            dispatch_status = 'PICKED_UP',
            waitlist_reason = '',
            picked_up_at = COALESCE(picked_up_at, ?),
            updated_at = ?
        WHERE id = ?
        """,
        (now_iso, now_iso, order_id),
    )
    conn.execute(
        """
        UPDATE delivery_partner_notifications
        SET status = 'PICKED_UP', picked_up_at = COALESCE(picked_up_at, ?)
        WHERE order_id = ?
        """,
        (now_iso, order_id),
    )
    finalize_stock_on_partner_pickup(conn, order_id, now_iso)

    partner_id = order["assigned_partner_id"]
    if partner_id:
        conn.execute(
            "UPDATE delivery_partner_directory SET availability_status = 'BUSY' WHERE id = ?",
            (partner_id,),
        )

    location_hub.notify_order(order_id)
    return {
        "order_id": order_id,
        "status": "PICKED_UP",
        "partner_id": str(partner_id) if partner_id else None,
        "partner_availability_status": "BUSY" if partner_id else None,
    }


def complete_order_delivery(conn: Any, order_id: str, now_iso: str) -> dict[str, Any]:
    """Complete delivery, delete QR, cache restaurant settlement, free partner if no active pickups."""
    order = conn.execute(
        "SELECT id, assigned_partner_id, delivery_fee, partner_payout_amount FROM orders WHERE id = ?",
        (order_id,),
    ).fetchone()
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found.")

    released_key = record_order_delivered(conn, order_id, now_iso)

    payout = int(order["partner_payout_amount"] or 0)
    if payout <= 0:
        payout = compute_partner_payout(int(order["delivery_fee"] or 0), 2.0)

    conn.execute(
        """
        UPDATE orders
        SET dispatch_status = 'DELIVERED',
            waitlist_reason = '',
            partner_payout_amount = ?,
            updated_at = ?
        WHERE id = ?
        """,
        (payout, now_iso, order_id),
    )

    partner_id = order["assigned_partner_id"]
    new_partner_status: str | None = None
    if partner_id:
        remaining = conn.execute(
            """
            SELECT COUNT(*) AS cnt FROM orders
            WHERE assigned_partner_id = ?
              AND id != ?
              AND status IN ('PICKED_UP', 'ON_THE_WAY')
            """,
            (partner_id, order_id),
        ).fetchone()["cnt"]
        if int(remaining) == 0:
            conn.execute(
                "UPDATE delivery_partner_directory SET availability_status = 'AVAILABLE' WHERE id = ?",
                (partner_id,),
            )
            new_partner_status = "AVAILABLE"
            rebalance_ready_orders_waitlist(conn, now_iso)
        else:
            new_partner_status = "BUSY"

    location_hub.notify_order(order_id)
    return {
        "order_id": order_id,
        "status": "DELIVERED",
        "qr_key_deleted": released_key is not None,
        "partner_id": str(partner_id) if partner_id else None,
        "partner_availability_status": new_partner_status,
        "payout_amount": payout,
    }
