"""Admin orders oversight, full lifecycle inspection, invoice metadata, and cancellation endpoints."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.core.cache import invalidate_restaurant_cache
from app.database.db import get_connection
from app.modules.admin.authorization import require_admin
from app.modules.admin.schemas import (
    AdminOrderBill,
    AdminOrderComplaintNote,
    AdminOrderCustomer,
    AdminOrderDeliveryPartner,
    AdminOrderDetail,
    AdminOrderHandler,
    AdminOrderInvoiceStatus,
    AdminOrderItem,
    AdminOrderPayment,
    AdminOrderPaymentStatus,
    AdminOrderRestaurant,
    AdminOrderReviewNote,
    AdminOrdersListResponse,
    AdminOrdersOverviewSummary,
    AdminOrderSummary,
    AdminOrderTiming,
    AdminOrderTrackingResponse,
    AdminOrderTrackingSummary,
    AdminPage,
    AdminTrackedOrder,
    AdminTrackingPoint,
    AdminTrackingTimelineStep,
    CancelAdminOrder,
)
from app.modules.delivery_partners.assignment_service import rebalance_ready_orders_waitlist
from app.modules.delivery_partners.location_hub import location_hub
from app.modules.orders.router import (
    TRACKING_STAGES,
    _build_route_polyline,
    _interpolate_point,
    generate_invoice_number,
    generate_transaction_id,
)
from app.modules.restaurants.inventory_service import release_stock_on_order_cancelled
from app.modules.restaurants.portal_service import IST, get_ist_business_date
from app.modules.restaurants.qr import release_order_qr_key

orders_router = APIRouter(dependencies=[Depends(require_admin)])

PageNumber = Annotated[int, Query(ge=1, le=2_147_483_647)]
PageSize = Annotated[int, Query(ge=1, le=100)]
SearchText = Annotated[str, Query(max_length=120)]

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_VALID_ORDER_STATUSES = {
    "CONFIRMED",
    "PREPARING",
    "PACKED",
    "ORDER_READY",
    "PICKED_UP",
    "ON_THE_WAY",
    "DELIVERED",
    "CANCELLED",
}
_ACTIVE_STATUSES = {
    "CONFIRMED",
    "PREPARING",
    "PACKED",
    "ORDER_READY",
    "PICKED_UP",
    "ON_THE_WAY",
}

_ORDER_SELECT_SQL = """
    SELECT
        o.id, o.user_id, o.restaurant_id, o.address_snapshot_json, o.items_snapshot_json,
        o.item_total, o.delivery_fee, o.platform_fee, o.tax_amount, o.discount_amount,
        o.tip_amount, o.grand_total, o.coupon_code, o.payment_method,
        o.transaction_id, o.invoice_number, o.invoice_generated_at,
        o.cooking_instructions, o.opt_out_cutlery, o.status, o.assigned_partner_id,
        o.handled_by_user_id, o.packed_at, o.ready_at, o.picked_up_at, o.delivered_at,
        o.settlement_status, o.stock_state, o.dispatch_status, o.waitlist_reason,
        o.assigned_at, o.partner_payout_amount, o.estimated_delivery_mins,
        o.placed_at, o.updated_at,
        cu.full_name AS customer_name, cu.email AS customer_email, cu.phone AS customer_phone,
        r.name AS restaurant_name, r.locality AS restaurant_locality,
        r.lat AS restaurant_lat, r.lng AS restaurant_lng,
        r.fssai_license AS restaurant_fssai, r.commission_rate_pct, r.prep_sla_mins,
        pq.qr_key AS pickup_qr_key, pq.label_pasted AS pickup_label_pasted,
        pq.generated_by_user_id AS qr_generated_by_user_id,
        hu.id AS resolved_handler_user_id,
        hu.full_name AS handler_full_name, hu.email AS handler_email, hu.phone AS handler_phone,
        rm.membership_role AS handler_role, rm.station_label AS handler_station,
        dp.id AS dp_partner_id, dp.user_id AS dp_user_id, dp.display_name AS dp_display_name,
        dp.vehicle_label AS dp_vehicle, dp.rating AS dp_rating, dp.rating_count AS dp_rating_count,
        dp.availability_status AS dp_availability_status,
        dp.current_lat AS dp_current_lat, dp.current_lng AS dp_current_lng,
        dp.location_updated_at AS dp_location_updated_at,
        dpu.full_name AS dp_full_name, dpu.email AS dp_email, dpu.phone AS dp_phone,
        pc.business_date AS pc_business_date,
        pc.commission_amount AS pc_commission_amount,
        pc.net_amount AS pc_net_amount,
        pc.status AS pc_status,
        pc.settlement_batch_id AS pc_settlement_batch_id,
        pc.credited_at AS pc_credited_at
    FROM orders o
    JOIN restaurants r ON r.id = o.restaurant_id
    LEFT JOIN users cu ON cu.id = o.user_id
    LEFT JOIN pickup_qr_keys pq ON pq.order_id = o.id
    LEFT JOIN users hu ON hu.id = COALESCE(o.handled_by_user_id, pq.generated_by_user_id)
    LEFT JOIN restaurant_memberships rm ON rm.user_id = hu.id AND rm.restaurant_id = o.restaurant_id
    LEFT JOIN delivery_partner_directory dp ON dp.id = o.assigned_partner_id
    LEFT JOIN users dpu ON dpu.id = dp.user_id
    LEFT JOIN restaurant_payment_cache pc ON pc.order_id = o.id
"""


def _parse_iso_to_utc(value: str | None) -> datetime | None:
    if not value:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _to_ist_date(value: str | None) -> str:
    dt = _parse_iso_to_utc(value)
    if dt is not None:
        return dt.astimezone(IST).strftime("%Y-%m-%d")
    if value and len(str(value)) >= 10 and _DATE_RE.match(str(value)[:10]):
        return str(value)[:10]
    return get_ist_business_date()


def _diff_mins(start_iso: str | None, end_iso: str | None) -> int | None:
    start_dt = _parse_iso_to_utc(start_iso)
    end_dt = _parse_iso_to_utc(end_iso)
    if start_dt is None or end_dt is None:
        return None
    delta_secs = (end_dt - start_dt).total_seconds()
    return max(0, int(round(delta_secs / 60)))


def _resolve_invoice_status(order_status: str) -> AdminOrderInvoiceStatus:
    if order_status == "DELIVERED":
        return "TAX_INVOICE_ISSUED"
    if order_status == "CANCELLED":
        return "VOID"
    return "PROFORMA"


def _resolve_payment_status(order_status: str, payment_method: str) -> AdminOrderPaymentStatus:
    if order_status == "CANCELLED":
        return "VOID"
    method = (payment_method or "").strip().upper()
    if method == "COD":
        return "COLLECTED_ON_DELIVERY" if order_status == "DELIVERED" else "PENDING_COD"
    return "PAID"


def _taxable_food_value(item_total: int, discount_amount: int, coupon_code: str | None) -> int:
    effective_discount = 0 if (coupon_code or "").strip().upper() == "FREEDEL" else discount_amount
    return max(0, item_total - effective_discount)


def _parse_json_dict(raw_json: str | None) -> dict[str, Any]:
    if not raw_json:
        return {}
    try:
        parsed = json.loads(raw_json)
        return parsed if isinstance(parsed, dict) else {}
    except (ValueError, TypeError):
        return {}


def _parse_order_items(raw_json: str | None) -> list[AdminOrderItem]:
    if not raw_json:
        return []
    try:
        parsed = json.loads(raw_json)
    except (ValueError, TypeError):
        return []
    if not isinstance(parsed, list):
        return []
    items: list[AdminOrderItem] = []
    for raw in parsed:
        if not isinstance(raw, dict):
            continue
        qty = int(raw.get("quantity", 1) or 1)
        unit_price = int(raw.get("price", raw.get("unit_price", 0)) or 0)
        line_total = int(raw.get("line_total", unit_price * qty) or 0)
        matched = raw.get("matched_allergens")
        matched_list = [str(a) for a in matched] if isinstance(matched, list) else []
        items.append(
            AdminOrderItem(
                menu_item_id=str(raw.get("menu_item_id") or ""),
                name=str(raw.get("name") or "Item"),
                quantity=qty,
                unit_price=unit_price,
                line_total=line_total,
                is_veg=bool(raw.get("is_veg", True)),
                allergen_note=str(raw.get("allergen_note") or ""),
                matched_allergens=matched_list,
            )
        )
    return items


def _resolved_refs(row: Any) -> tuple[str, str, str | None]:
    oid = str(row["id"])
    placed_at = str(row["placed_at"] or "")
    payment_method = str(row["payment_method"] or "UPI")
    inv = str(row["invoice_number"] or "").strip() or generate_invoice_number(oid, placed_at)
    txn = str(row["transaction_id"] or "").strip() or generate_transaction_id(oid, payment_method)
    inv_at = row["invoice_generated_at"] or row["delivered_at"] or placed_at or None
    return inv, txn, inv_at


def _build_order_summary(row: Any, now_iso: str) -> AdminOrderSummary:
    order_status = str(row["status"])
    payment_method = str(row["payment_method"] or "UPI")
    invoice_number, transaction_id, invoice_generated_at = _resolved_refs(row)
    items = _parse_order_items(row["items_snapshot_json"])
    item_count = sum(it.quantity for it in items)

    placed_at = str(row["placed_at"])
    packed_at = row["packed_at"]
    picked_up_at = row["picked_up_at"]
    delivered_at = row["delivered_at"]
    est_mins = int(row["estimated_delivery_mins"] or 28)

    prep_duration = _diff_mins(placed_at, packed_at or row["ready_at"])
    delivery_duration = _diff_mins(picked_up_at, delivered_at)
    total_duration = _diff_mins(placed_at, delivered_at) if order_status == "DELIVERED" else None
    elapsed = (
        _diff_mins(placed_at, now_iso)
        if order_status in _ACTIVE_STATUSES
        else total_duration
    )

    owner_settlement_status = str(row["pc_status"] or row["settlement_status"] or "PENDING")
    if order_status == "CANCELLED":
        owner_settlement_status = "CANCELLED"

    return AdminOrderSummary(
        order_id=str(row["id"]),
        invoice_number=invoice_number,
        invoice_status=_resolve_invoice_status(order_status),
        invoice_generated_at=invoice_generated_at,
        status=order_status,  # type: ignore[arg-type]
        dispatch_status=str(row["dispatch_status"] or "ASSIGNED"),
        settlement_status=owner_settlement_status,
        customer_id=str(row["user_id"]),
        customer_name=str(row["customer_name"] or "Customer"),
        customer_email=str(row["customer_email"] or ""),
        customer_phone=str(row["customer_phone"] or ""),
        restaurant_id=str(row["restaurant_id"]),
        restaurant_name=str(row["restaurant_name"]),
        restaurant_locality=str(row["restaurant_locality"] or ""),
        handler_user_id=str(row["resolved_handler_user_id"]) if row["resolved_handler_user_id"] else None,
        handler_name=str(row["handler_full_name"]) if row["handler_full_name"] else None,
        handler_role=str(row["handler_role"]) if row["handler_role"] else None,
        handler_station=str(row["handler_station"]) if row["handler_station"] else None,
        delivery_partner_id=str(row["dp_partner_id"]) if row["dp_partner_id"] else None,
        delivery_partner_name=str(row["dp_display_name"]) if row["dp_display_name"] else None,
        delivery_partner_vehicle=str(row["dp_vehicle"]) if row["dp_vehicle"] else None,
        item_count=item_count,
        item_total=int(row["item_total"] or 0),
        discount_amount=int(row["discount_amount"] or 0),
        tax_amount=int(row["tax_amount"] or 0),
        delivery_fee=int(row["delivery_fee"] or 0),
        platform_fee=int(row["platform_fee"] or 0),
        tip_amount=int(row["tip_amount"] or 0),
        grand_total=int(row["grand_total"] or 0),
        coupon_code=row["coupon_code"],
        payment_method=payment_method,
        transaction_id=transaction_id,
        payment_status=_resolve_payment_status(order_status, payment_method),
        placed_at=placed_at,
        delivered_at=delivered_at,
        estimated_delivery_mins=est_mins,
        total_duration_mins=total_duration,
        elapsed_mins=elapsed,
        prep_duration_mins=prep_duration,
        delivery_duration_mins=delivery_duration,
    )


def _build_order_detail(conn: Any, row: Any, now_iso: str) -> AdminOrderDetail:
    order_id = str(row["id"])
    order_status = str(row["status"])
    payment_method = str(row["payment_method"] or "UPI")
    invoice_number, transaction_id, invoice_generated_at = _resolved_refs(row)
    items = _parse_order_items(row["items_snapshot_json"])
    address = _parse_json_dict(row["address_snapshot_json"])

    placed_at = str(row["placed_at"])
    assigned_at = row["assigned_at"]
    packed_at = row["packed_at"]
    ready_at = row["ready_at"]
    picked_up_at = row["picked_up_at"]
    delivered_at = row["delivered_at"]
    est_mins = int(row["estimated_delivery_mins"] or 28)

    prep_duration = _diff_mins(placed_at, packed_at or ready_at)
    pickup_wait = _diff_mins(ready_at or packed_at, picked_up_at)
    delivery_duration = _diff_mins(picked_up_at, delivered_at)
    total_duration = _diff_mins(placed_at, delivered_at) if order_status == "DELIVERED" else None
    elapsed = (
        _diff_mins(placed_at, now_iso)
        if order_status in _ACTIVE_STATUSES
        else total_duration
    )
    sla_met = (total_duration <= est_mins) if total_duration is not None else None

    item_total = int(row["item_total"] or 0)
    discount_amount = int(row["discount_amount"] or 0)
    coupon_code = row["coupon_code"]
    taxable = _taxable_food_value(item_total, discount_amount, coupon_code)
    tax_amount = int(row["tax_amount"] or 0)
    cgst = round(tax_amount / 2, 2)
    sgst = round(tax_amount - cgst, 2)
    delivery_fee = int(row["delivery_fee"] or 0)
    platform_fee = int(row["platform_fee"] or 0)
    tip_amount = int(row["tip_amount"] or 0)
    grand_total = int(row["grand_total"] or 0)

    comm_rate = int(row["commission_rate_pct"] or 12)
    if order_status == "CANCELLED":
        comm_amount = 0
        owner_net = 0
        owner_settle_status = "CANCELLED"
        partner_payout = 0
        partner_tip = 0
    else:
        if row["pc_commission_amount"] is not None:
            comm_amount = int(row["pc_commission_amount"])
        else:
            comm_amount = int(round(taxable * comm_rate / 100))
        if row["pc_net_amount"] is not None:
            owner_net = int(row["pc_net_amount"])
        else:
            owner_net = max(0, taxable - comm_amount)
        owner_settle_status = str(row["pc_status"] or row["settlement_status"] or "PENDING")
        partner_payout = int(row["partner_payout_amount"] or 0)
        partner_tip = tip_amount

    handler: AdminOrderHandler | None = None
    if row["resolved_handler_user_id"]:
        handler = AdminOrderHandler(
            user_id=str(row["resolved_handler_user_id"]),
            full_name=str(row["handler_full_name"] or row["handler_email"] or "Kitchen staff"),
            email=str(row["handler_email"] or ""),
            phone=str(row["handler_phone"] or ""),
            membership_role=str(row["handler_role"] or "HANDLER"),
            station_label=str(row["handler_station"] or ""),
        )

    delivery_partner: AdminOrderDeliveryPartner | None = None
    if row["dp_partner_id"]:
        delivery_partner = AdminOrderDeliveryPartner(
            partner_id=str(row["dp_partner_id"]),
            user_id=str(row["dp_user_id"]) if row["dp_user_id"] else None,
            display_name=str(row["dp_display_name"] or "Delivery partner"),
            full_name=str(row["dp_full_name"] or row["dp_display_name"] or "Delivery partner"),
            email=str(row["dp_email"] or ""),
            phone=str(row["dp_phone"] or ""),
            vehicle_label=str(row["dp_vehicle"] or ""),
            rating=float(row["dp_rating"] or 0.0),
            rating_count=int(row["dp_rating_count"] or 0),
            availability_status=str(row["dp_availability_status"] or "AVAILABLE"),
        )

    rev_row = conn.execute(
        """
        SELECT id, rating, dish_highlight, comment, created_at
        FROM restaurant_reviews
        WHERE order_id = ?
        ORDER BY created_at DESC
        LIMIT 1
        """,
        (order_id,),
    ).fetchone()
    review = (
        AdminOrderReviewNote(
            review_id=str(rev_row["id"]),
            rating=int(rev_row["rating"]),
            dish_highlight=str(rev_row["dish_highlight"] or ""),
            comment=str(rev_row["comment"] or ""),
            created_at=str(rev_row["created_at"]),
        )
        if rev_row is not None
        else None
    )

    ticket_rows = conn.execute(
        """
        SELECT id, subject, issue_category, status, created_at
        FROM order_support_tickets
        WHERE order_id = ?
        ORDER BY created_at DESC
        """,
        (order_id,),
    ).fetchall()
    complaints = [
        AdminOrderComplaintNote(
            ticket_id=str(t["id"]),
            subject=str(t["subject"] or ""),
            issue_category=str(t["issue_category"]),
            status=str(t["status"]),
            created_at=str(t["created_at"]),
        )
        for t in ticket_rows
    ]

    business_date = str(row["pc_business_date"] or _to_ist_date(delivered_at or placed_at))
    payment_ref_note = (
        "Simulated checkout payment reference (real payment gateway integration is planned)."
        if payment_method in ("UPI", "CARD")
        else "Cash on Delivery reference (collected by delivery partner at doorstep)."
    )

    return AdminOrderDetail(
        order_id=order_id,
        invoice_number=invoice_number,
        invoice_status=_resolve_invoice_status(order_status),
        invoice_generated_at=invoice_generated_at,
        business_date=business_date,
        status=order_status,  # type: ignore[arg-type]
        dispatch_status=str(row["dispatch_status"] or "ASSIGNED"),
        waitlist_reason=str(row["waitlist_reason"] or ""),
        stock_state=str(row["stock_state"] or "NONE"),
        cooking_instructions=str(row["cooking_instructions"] or ""),
        opt_out_cutlery=bool(row["opt_out_cutlery"]),
        pickup_qr_active=bool(row["pickup_qr_key"]),
        label_pasted=bool(row["pickup_label_pasted"]),
        customer=AdminOrderCustomer(
            id=str(row["user_id"]),
            full_name=str(row["customer_name"] or "Customer"),
            email=str(row["customer_email"] or ""),
            phone=str(row["customer_phone"] or ""),
            address=address,
        ),
        restaurant=AdminOrderRestaurant(
            id=str(row["restaurant_id"]),
            name=str(row["restaurant_name"]),
            locality=str(row["restaurant_locality"] or ""),
            fssai_license=str(row["restaurant_fssai"] or ""),
            commission_rate_pct=comm_rate,
            prep_sla_mins=int(row["prep_sla_mins"] or 20),
        ),
        handler=handler,
        delivery_partner=delivery_partner,
        timing=AdminOrderTiming(
            placed_at=placed_at,
            assigned_at=assigned_at,
            packed_at=packed_at,
            ready_at=ready_at,
            picked_up_at=picked_up_at,
            delivered_at=delivered_at,
            updated_at=str(row["updated_at"]),
            estimated_delivery_mins=est_mins,
            prep_duration_mins=prep_duration,
            pickup_wait_mins=pickup_wait,
            delivery_duration_mins=delivery_duration,
            total_duration_mins=total_duration,
            elapsed_mins=elapsed,
            sla_met=sla_met,
        ),
        items=items,
        bill=AdminOrderBill(
            item_total=item_total,
            discount_amount=discount_amount,
            coupon_code=coupon_code,
            taxable_food_value=taxable,
            cgst_amount=cgst,
            sgst_amount=sgst,
            tax_amount=tax_amount,
            delivery_fee=delivery_fee,
            platform_fee=platform_fee,
            tip_amount=tip_amount,
            grand_total=grand_total,
        ),
        payment=AdminOrderPayment(
            payment_method=payment_method,
            transaction_id=transaction_id,
            payment_status=_resolve_payment_status(order_status, payment_method),
            payment_reference_note=payment_ref_note,
            commission_rate_pct=comm_rate,
            commission_amount=comm_amount,
            owner_net_payable=owner_net,
            owner_settlement_status=owner_settle_status,
            settlement_batch_id=str(row["pc_settlement_batch_id"]) if row["pc_settlement_batch_id"] else None,
            credited_at=str(row["pc_credited_at"]) if row["pc_credited_at"] else None,
            partner_payout_amount=partner_payout,
            partner_tip_amount=partner_tip,
            partner_total_payable=partner_payout + partner_tip,
        ),
        review=review,
        complaints=complaints,
    )


def _validate_date_filter(raw: str | None, label: str) -> str | None:
    if not raw or not raw.strip():
        return None
    val = raw.strip()
    if not _DATE_RE.match(val):
        raise HTTPException(status_code=422, detail=f"{label} must use YYYY-MM-DD format.")
    try:
        datetime.strptime(val, "%Y-%m-%d")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"Invalid {label} calendar date.") from exc
    return val


@orders_router.get("/orders", response_model=AdminOrdersListResponse)
def list_admin_orders(
    q: SearchText = "",
    status_filter: str | None = Query(default=None, alias="status", max_length=32),
    payment_method: str | None = Query(default=None, max_length=16),
    restaurant_id: str | None = Query(default=None, max_length=120),
    date_from: str | None = Query(default=None, max_length=16),
    date_to: str | None = Query(default=None, max_length=16),
    page: PageNumber = 1,
    page_size: PageSize = 20,
) -> AdminOrdersListResponse:
    norm_status = status_filter.strip().upper() if status_filter and status_filter.strip() else None
    if norm_status and norm_status != "ACTIVE" and norm_status not in _VALID_ORDER_STATUSES:
        raise HTTPException(status_code=422, detail="Invalid order status filter.")
    norm_payment = payment_method.strip().upper() if payment_method and payment_method.strip() else None
    if norm_payment and norm_payment not in ("UPI", "CARD", "COD"):
        raise HTTPException(status_code=422, detail="Invalid payment method filter.")
    from_iso = _validate_date_filter(date_from, "date_from")
    to_iso = _validate_date_filter(date_to, "date_to")
    query_text = q.strip().lower()
    now_iso = datetime.now(timezone.utc).isoformat()

    with get_connection() as conn:
        rows = conn.execute(
            f"{_ORDER_SELECT_SQL} ORDER BY o.placed_at DESC, o.id DESC"
        ).fetchall()

    matched: list[AdminOrderSummary] = []
    for row in rows:
        item = _build_order_summary(row, now_iso)
        if norm_status == "ACTIVE" and item.status not in _ACTIVE_STATUSES:
            continue
        if norm_status and norm_status != "ACTIVE" and item.status != norm_status:
            continue
        if norm_payment and item.payment_method.upper() != norm_payment:
            continue
        if restaurant_id and restaurant_id.strip() and item.restaurant_id != restaurant_id.strip():
            continue
        bdate = _to_ist_date(item.delivered_at or item.placed_at)
        if from_iso and bdate < from_iso:
            continue
        if to_iso and bdate > to_iso:
            continue
        if query_text:
            haystack = " ".join(
                [
                    item.order_id,
                    item.invoice_number,
                    item.transaction_id,
                    item.customer_name,
                    item.customer_email,
                    item.customer_phone,
                    item.restaurant_name,
                    item.handler_name or "",
                    str(row["handler_email"] or ""),
                    item.delivery_partner_name or "",
                    str(row["dp_email"] or ""),
                ]
            ).lower()
            if query_text not in haystack:
                continue
        matched.append(item)

    delivered_items = [m for m in matched if m.status == "DELIVERED"]
    active_count = sum(1 for m in matched if m.status in _ACTIVE_STATUSES)
    cancelled_count = sum(1 for m in matched if m.status == "CANCELLED")
    delivered_gmv = sum(m.grand_total for m in delivered_items)
    durations = [m.total_duration_mins for m in delivered_items if m.total_duration_mins is not None]
    avg_delivery_mins = round(sum(durations) / len(durations), 1) if durations else None

    total = len(matched)
    offset = (page - 1) * page_size
    page_items = matched[offset : offset + page_size]

    return AdminOrdersListResponse(
        summary=AdminOrdersOverviewSummary(
            total_orders=total,
            active_orders=active_count,
            delivered_orders=len(delivered_items),
            cancelled_orders=cancelled_count,
            delivered_gmv=delivered_gmv,
            avg_delivery_mins=avg_delivery_mins,
        ),
        orders=AdminPage(items=page_items, total=total, page=page, page_size=page_size),
    )


def _build_tracked_order(row: Any, now_iso: str) -> AdminTrackedOrder:
    order_id = str(row["id"])
    order_status = str(row["status"])
    placed_at = str(row["placed_at"] or "")
    delivered_at = row["delivered_at"]
    invoice_number, _, _ = _resolved_refs(row)
    items = _parse_order_items(row["items_snapshot_json"])
    item_count = sum(it.quantity for it in items)
    address = _parse_json_dict(row["address_snapshot_json"])

    rest_lat = float(row["restaurant_lat"] if row["restaurant_lat"] is not None else 12.9716)
    rest_lng = float(row["restaurant_lng"] if row["restaurant_lng"] is not None else 77.6412)
    cust_lat = float(address.get("lat") if address.get("lat") is not None else rest_lat + 0.012)
    cust_lng = float(address.get("lng") if address.get("lng") is not None else rest_lng + 0.012)
    route = _build_route_polyline(rest_lat, rest_lng, cust_lat, cust_lng)

    stage_keys = [s[0] for s in TRACKING_STAGES]
    if order_status in stage_keys:
        stage_idx = stage_keys.index(order_status)
        _, stage_label, stage_desc, base_progress = TRACKING_STAGES[stage_idx]
    elif order_status == "CANCELLED":
        stage_idx = -1
        stage_label = "Cancelled"
        stage_desc = str(row["waitlist_reason"] or "Order cancelled")
        base_progress = 0.0
    else:
        stage_idx = 0
        stage_label = order_status.replace("_", " ").title()
        stage_desc = "Processing order"
        base_progress = 0.05

    is_live = order_status in ("PICKED_UP", "ON_THE_WAY")
    partner_id = str(row["dp_partner_id"]) if row["dp_partner_id"] else None
    rider_updated_at = str(row["dp_location_updated_at"]) if row["dp_location_updated_at"] else None

    if order_status == "DELIVERED":
        rider_lat, rider_lng = cust_lat, cust_lng
    elif is_live:
        live_pos = location_hub.get_latest_location(partner_id) if partner_id else None
        if live_pos is not None:
            rider_lat = float(live_pos["lat"])
            rider_lng = float(live_pos["lng"])
            rider_updated_at = str(live_pos.get("updated_at") or rider_updated_at or now_iso)
        elif row["dp_current_lat"] is not None and row["dp_current_lng"] is not None:
            rider_lat = float(row["dp_current_lat"])
            rider_lng = float(row["dp_current_lng"])
        else:
            pt = _interpolate_point(route, base_progress)
            rider_lat, rider_lng = pt["lat"], pt["lng"]
    else:
        rider_lat, rider_lng = rest_lat, rest_lng

    est_mins = int(row["estimated_delivery_mins"] or 28)
    elapsed = (
        _diff_mins(placed_at, now_iso)
        if order_status in _ACTIVE_STATUSES
        else _diff_mins(placed_at, delivered_at) if order_status == "DELIVERED" else None
    )
    if order_status in ("DELIVERED", "CANCELLED"):
        eta_minutes = 0
    elif elapsed is not None:
        eta_minutes = max(1, est_mins - elapsed)
    else:
        eta_minutes = max(1, int(round(est_mins * (1.0 - base_progress))))

    if order_status == "CANCELLED":
        sla_status = "CANCELLED"
    elif elapsed is not None and elapsed > est_mins + 5:
        sla_status = "DELAYED"
    elif elapsed is not None and elapsed > est_mins:
        sla_status = "AT_RISK"
    else:
        sla_status = "ON_TRACK"

    timeline = [
        AdminTrackingTimelineStep(
            status=s_code,
            label=s_label,
            description=s_desc,
            completed=(stage_idx >= 0 and idx <= stage_idx),
            current=(idx == stage_idx),
        )
        for idx, (s_code, s_label, s_desc, _) in enumerate(TRACKING_STAGES)
    ]

    drop_parts = [
        str(address.get("line1") or "").strip(),
        str(address.get("area") or "").strip(),
        str(address.get("city") or "").strip(),
    ]
    drop_address = ", ".join(p for p in drop_parts if p)

    return AdminTrackedOrder(
        order_id=order_id,
        invoice_number=invoice_number,
        status=order_status,  # type: ignore[arg-type]
        dispatch_status=str(row["dispatch_status"] or "ASSIGNED"),
        waitlist_reason=str(row["waitlist_reason"] or ""),
        customer_name=str(row["customer_name"] or "Customer"),
        customer_phone=str(row["customer_phone"] or ""),
        drop_area=str(address.get("area") or ""),
        drop_address=drop_address,
        restaurant_id=str(row["restaurant_id"]),
        restaurant_name=str(row["restaurant_name"]),
        restaurant_locality=str(row["restaurant_locality"] or ""),
        handler_name=str(row["handler_full_name"]) if row["handler_full_name"] else None,
        handler_station=str(row["handler_station"]) if row["handler_station"] else None,
        delivery_partner_id=partner_id,
        delivery_partner_name=str(row["dp_display_name"]) if row["dp_display_name"] else None,
        delivery_partner_vehicle=str(row["dp_vehicle"]) if row["dp_vehicle"] else None,
        delivery_partner_phone=str(row["dp_phone"]) if row["dp_phone"] else None,
        delivery_partner_availability=str(row["dp_availability_status"]) if row["dp_availability_status"] else None,
        item_count=item_count,
        grand_total=int(row["grand_total"] or 0),
        payment_method=str(row["payment_method"] or "UPI"),
        placed_at=placed_at,
        packed_at=row["packed_at"],
        ready_at=row["ready_at"],
        picked_up_at=row["picked_up_at"],
        delivered_at=delivered_at,
        estimated_delivery_mins=est_mins,
        elapsed_mins=elapsed,
        eta_minutes=eta_minutes,
        sla_status=sla_status,
        progress_pct=int(round(base_progress * 100)),
        stage_label=stage_label,
        stage_description=stage_desc,
        package_tracking_live=is_live,
        restaurant_lat=rest_lat,
        restaurant_lng=rest_lng,
        customer_lat=cust_lat,
        customer_lng=cust_lng,
        rider_lat=rider_lat,
        rider_lng=rider_lng,
        rider_location_updated_at=rider_updated_at,
        route_polyline=[AdminTrackingPoint(lat=p["lat"], lng=p["lng"]) for p in route],
        timeline=timeline,
    )


@orders_router.get("/orders/tracking", response_model=AdminOrderTrackingResponse)
def list_admin_order_tracking(
    q: SearchText = "",
    stage: str = "ALL_ACTIVE",
    sla_only: bool = False,
    include_completed: bool = False,
) -> AdminOrderTrackingResponse:
    now_iso = datetime.now(timezone.utc).isoformat()
    norm_stage = stage.strip().upper()
    query_text = q.strip().lower()

    if norm_stage and norm_stage not in ("ALL_ACTIVE", "ALL") and norm_stage not in _VALID_ORDER_STATUSES:
        raise HTTPException(status_code=422, detail="Invalid tracking stage filter.")

    with get_connection() as conn:
        rows = conn.execute(
            f"{_ORDER_SELECT_SQL} ORDER BY o.placed_at DESC, o.id DESC"
        ).fetchall()

    all_tracked = [_build_tracked_order(row, now_iso) for row in rows]
    active_orders = [o for o in all_tracked if o.status in _ACTIVE_STATUSES]

    summary = AdminOrderTrackingSummary(
        active_count=len(active_orders),
        kitchen_stage_count=sum(1 for o in active_orders if o.status in ("CONFIRMED", "PREPARING", "PACKED")),
        ready_for_pickup_count=sum(1 for o in active_orders if o.status == "ORDER_READY"),
        in_transit_count=sum(1 for o in active_orders if o.status in ("PICKED_UP", "ON_THE_WAY")),
        unassigned_count=sum(1 for o in active_orders if not o.delivery_partner_id),
        delayed_count=sum(1 for o in active_orders if o.sla_status in ("DELAYED", "AT_RISK")),
        on_track_count=sum(1 for o in active_orders if o.sla_status == "ON_TRACK"),
    )

    filtered: list[AdminTrackedOrder] = []
    for item in all_tracked:
        if norm_stage == "ALL_ACTIVE" or not norm_stage:
            if not include_completed and item.status not in _ACTIVE_STATUSES:
                continue
        elif norm_stage == "ALL":
            if not include_completed and item.status not in _ACTIVE_STATUSES:
                continue
        elif item.status != norm_stage:
            continue

        if sla_only and item.sla_status not in ("DELAYED", "AT_RISK"):
            continue

        if query_text:
            haystack = " ".join(
                [
                    item.order_id,
                    item.invoice_number,
                    item.customer_name,
                    item.restaurant_name,
                    item.handler_name or "",
                    item.delivery_partner_name or "",
                    item.drop_area,
                ]
            ).lower()
            if query_text not in haystack:
                continue
        filtered.append(item)

    return AdminOrderTrackingResponse(summary=summary, orders=filtered)


@orders_router.get("/orders/{order_id}/tracking", response_model=AdminTrackedOrder)
def get_admin_order_tracking_detail(order_id: str) -> AdminTrackedOrder:
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        row = conn.execute(
            f"{_ORDER_SELECT_SQL} WHERE o.id = ?",
            (order_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
        return _build_tracked_order(row, now_iso)


@orders_router.get("/orders/{order_id}", response_model=AdminOrderDetail)
def get_admin_order_detail(order_id: str) -> AdminOrderDetail:
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        row = conn.execute(
            f"{_ORDER_SELECT_SQL} WHERE o.id = ?",
            (order_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")
        return _build_order_detail(conn, row, now_iso)


@orders_router.post("/orders/{order_id}/cancel", response_model=AdminOrderDetail)
def cancel_admin_order(
    order_id: str,
    payload: CancelAdminOrder,
) -> AdminOrderDetail:
    now_iso = datetime.now(timezone.utc).isoformat()
    cancel_reason = payload.reason.strip() or "Cancelled by platform administrator"

    with get_connection() as conn:
        existing = conn.execute(
            "SELECT id, status, restaurant_id, assigned_partner_id, stock_state FROM orders WHERE id = ?",
            (order_id,),
        ).fetchone()
        if existing is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found.")

        current_status = str(existing["status"])
        if current_status in ("DELIVERED", "CANCELLED"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Orders with status '{current_status}' cannot be cancelled.",
            )

        restaurant_id = str(existing["restaurant_id"])
        partner_id = str(existing["assigned_partner_id"]) if existing["assigned_partner_id"] else None
        stock_state = str(existing["stock_state"] or "NONE")

        if stock_state == "RESERVED":
            release_stock_on_order_cancelled(conn, order_id, now_iso)

        release_order_qr_key(conn, order_id, "CANCELLED", now_iso)

        conn.execute(
            """
            UPDATE orders
            SET status = 'CANCELLED',
                dispatch_status = 'CANCELLED',
                waitlist_reason = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (cancel_reason, now_iso, order_id),
        )
        conn.execute(
            "UPDATE delivery_partner_notifications SET status = 'CANCELLED' WHERE order_id = ?",
            (order_id,),
        )

        if partner_id:
            remaining = conn.execute(
                """
                SELECT COUNT(*) AS cnt FROM orders
                WHERE assigned_partner_id = ?
                  AND id <> ?
                  AND status IN ('PICKED_UP', 'ON_THE_WAY')
                """,
                (partner_id, order_id),
            ).fetchone()
            if remaining is not None and int(remaining["cnt"]) == 0:
                conn.execute(
                    """
                    UPDATE delivery_partner_directory
                    SET availability_status = CASE
                        WHEN availability_status = 'BUSY' THEN 'AVAILABLE'
                        ELSE availability_status
                    END
                    WHERE id = ?
                    """,
                    (partner_id,),
                )

        rebalance_ready_orders_waitlist(conn, now_iso)
        invalidate_restaurant_cache(restaurant_id)

        refreshed = conn.execute(
            f"{_ORDER_SELECT_SQL} WHERE o.id = ?",
            (order_id,),
        ).fetchone()
        assert refreshed is not None
        detail = _build_order_detail(conn, refreshed, now_iso)

    location_hub.notify_order(order_id)
    return detail
