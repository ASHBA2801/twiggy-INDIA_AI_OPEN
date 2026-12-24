"""Admin delivery partner payouts, business statistics, audit reports, and GST filing endpoints."""

from __future__ import annotations

import calendar
import json
import re
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.security import AuthenticatedUser
from app.database.db import get_connection
from app.modules.admin.authorization import is_admin_user_id, require_admin
from app.modules.admin.schemas import (
    AdminAuditReport,
    AdminBusinessStatistics,
    AdminDeliveryPartner,
    AdminDeliveryPartnerDetail,
    AdminDeliveryPartnersPayoutSummary,
    AdminGstFilingReport,
    AdminPage,
    AuditBucketRow,
    AuditOrderEntry,
    AuditPeriod,
    BusinessFinancialSummary,
    DeliveryPartnerPayoutAuditRow,
    DeliveryPartnerPayoutRow,
    GstDailyRegisterRow,
    GstDocumentSummary,
    GstEntityInfo,
    GstRestaurantScheduleRow,
    GstTaxLine,
    PartnerDeliveredOrder,
    PartnerOrderRating,
    PartnerTransferWindow,
    PaymentMethodBreakdown,
    RestaurantPayoutAuditRow,
)
from app.modules.restaurants.portal_service import IST, get_ist_business_date

finance_router = APIRouter(dependencies=[Depends(require_admin)])

PageNumber = Annotated[int, Query(ge=1, le=2_147_483_647)]
PageSize = Annotated[int, Query(ge=1, le=100)]

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MONTH_RE = re.compile(r"^\d{4}-\d{2}$")

_DELIVERY_PARTNER_BASE_COLUMNS = """
    dp.id AS partner_id, u.id AS user_id, dp.display_name, u.full_name, u.email, u.phone,
    dp.vehicle_label, dp.rating, dp.rating_count, dp.availability_status,
    u.is_active AS user_is_active, dp.is_active AS partner_is_active,
    dp.location_updated_at, u.created_at, u.updated_at,
    (SELECT COUNT(*) FROM orders o WHERE o.assigned_partner_id = dp.id
        AND o.status IN ('CONFIRMED', 'PREPARING', 'PACKED', 'ORDER_READY', 'PICKED_UP', 'ON_THE_WAY')) AS active_orders_count,
    (SELECT COUNT(*) FROM orders o WHERE o.assigned_partner_id = dp.id
        AND o.status = 'DELIVERED') AS completed_deliveries_count,
    (SELECT COALESCE(SUM(o.partner_payout_amount), 0) FROM orders o WHERE o.assigned_partner_id = dp.id
        AND o.status = 'DELIVERED') AS total_payout_earned,
    (SELECT COALESCE(SUM(o.tip_amount), 0) FROM orders o WHERE o.assigned_partner_id = dp.id
        AND o.status = 'DELIVERED') AS total_tips_earned
"""


def _parse_iso_to_ist(value: str | None) -> datetime | None:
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
        if len(raw) >= 10 and _DATE_RE.match(raw[:10]):
            try:
                parsed = date.fromisoformat(raw[:10])
                return datetime(parsed.year, parsed.month, parsed.day, tzinfo=IST)
            except ValueError:
                return None
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(IST)


def _to_ist_date(value: str | None) -> str | None:
    dt = _parse_iso_to_ist(value)
    return dt.strftime("%Y-%m-%d") if dt is not None else None


def _parse_date_param(raw: str | None, fallback: date) -> date:
    if not raw or not raw.strip():
        return fallback
    val = raw.strip()
    if not _DATE_RE.match(val):
        raise HTTPException(status_code=422, detail="Date must use YYYY-MM-DD format.")
    try:
        return date.fromisoformat(val)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid calendar date.") from exc


def _parse_month_param(raw: str | None, fallback_month: str) -> str:
    if not raw or not raw.strip():
        return fallback_month
    val = raw.strip()
    if not _MONTH_RE.match(val):
        raise HTTPException(status_code=422, detail="Month must use YYYY-MM format.")
    year_str, month_str = val.split("-")
    year_val, month_val = int(year_str), int(month_str)
    if not (2000 <= year_val <= 2100 and 1 <= month_val <= 12):
        raise HTTPException(status_code=422, detail="Month is out of supported range.")
    return f"{year_val:04d}-{month_val:02d}"


def _month_bounds(month_str: str) -> tuple[date, date]:
    year_val, month_val = (int(part) for part in month_str.split("-"))
    last_day = calendar.monthrange(year_val, month_val)[1]
    return date(year_val, month_val, 1), date(year_val, month_val, last_day)


def _format_month_label(month_str: str) -> str:
    start_d, _ = _month_bounds(month_str)
    return start_d.strftime("%B %Y")


def _resolve_period_bounds(
    period: AuditPeriod,
    date_str: str | None,
    month_str: str | None,
) -> tuple[date, date, str]:
    today_str = get_ist_business_date()
    today = date.fromisoformat(today_str)
    if period == "daily":
        anchor = _parse_date_param(date_str, today)
        return anchor, anchor, f"Daily · {anchor.strftime('%d %b %Y')}"
    if period == "weekly":
        anchor = _parse_date_param(date_str, today)
        start_d = anchor - timedelta(days=anchor.weekday())
        end_d = start_d + timedelta(days=6)
        label = f"Weekly · {start_d.strftime('%d %b')} – {end_d.strftime('%d %b %Y')}"
        return start_d, end_d, label
    resolved_month = _parse_month_param(month_str, today_str[:7])
    start_d, end_d = _month_bounds(resolved_month)
    return start_d, end_d, f"Monthly · {_format_month_label(resolved_month)}"


def _taxable_food_value(item_total: int, discount_amount: int, coupon_code: str | None) -> int:
    effective_discount = 0 if (coupon_code or "").strip().upper() == "FREEDEL" else discount_amount
    return max(0, item_total - effective_discount)


def _safe_item_count(raw_json: str | None) -> int:
    if not raw_json:
        return 0
    try:
        items = json.loads(raw_json)
        if isinstance(items, list):
            return sum(int(item.get("quantity", 1)) for item in items if isinstance(item, dict))
    except (ValueError, TypeError):
        pass
    return 0


def _safe_drop_area(raw_json: str | None) -> str:
    if not raw_json:
        return "—"
    try:
        addr = json.loads(raw_json)
        if isinstance(addr, dict):
            return str(addr.get("area") or addr.get("locality") or addr.get("city") or "—")
    except (ValueError, TypeError):
        pass
    return "—"


def _get_prepared_by(conn: Any, admin: AuthenticatedUser) -> tuple[str, str]:
    row = conn.execute(
        "SELECT full_name, email FROM users WHERE id = ?",
        (str(admin.id),),
    ).fetchone()
    if row is not None:
        return str(row["full_name"] or admin.email), str(row["email"] or admin.email)
    return admin.email, admin.email


def compute_partner_payout_windows(
    conn: Any,
    *,
    partner_ids: list[str] | None = None,
    today_ist: str | None = None,
    month_ist: str | None = None,
) -> dict[str, dict[str, int]]:
    """Compute today (EOD), month-end, and all-time delivered payouts & tips per partner in IST."""
    today = today_ist or get_ist_business_date()
    month = month_ist or today[:7]

    conditions = ["status = 'DELIVERED'", "assigned_partner_id IS NOT NULL"]
    params: list[Any] = []
    if partner_ids is not None:
        if not partner_ids:
            return {}
        placeholders = ", ".join("?" for _ in partner_ids)
        conditions.append(f"assigned_partner_id IN ({placeholders})")
        params.extend(partner_ids)

    rows = conn.execute(
        f"""
        SELECT assigned_partner_id, partner_payout_amount, tip_amount, delivered_at, placed_at
        FROM orders
        WHERE {' AND '.join(conditions)}
        """,
        tuple(params),
    ).fetchall()

    stats: dict[str, dict[str, int]] = defaultdict(
        lambda: {
            "today_deliveries_count": 0,
            "today_payout_due": 0,
            "today_tips_due": 0,
            "today_transfer_due": 0,
            "month_deliveries_count": 0,
            "month_payout_due": 0,
            "month_tips_due": 0,
            "month_transfer_due": 0,
            "all_time_deliveries_count": 0,
            "all_time_payout": 0,
            "all_time_tips": 0,
            "all_time_total": 0,
        }
    )

    for row in rows:
        pid = str(row["assigned_partner_id"])
        payout = int(row["partner_payout_amount"] or 0)
        tip = int(row["tip_amount"] or 0)
        total = payout + tip
        bdate = _to_ist_date(row["delivered_at"] or row["placed_at"])
        entry = stats[pid]
        entry["all_time_deliveries_count"] += 1
        entry["all_time_payout"] += payout
        entry["all_time_tips"] += tip
        entry["all_time_total"] += total
        if bdate == today:
            entry["today_deliveries_count"] += 1
            entry["today_payout_due"] += payout
            entry["today_tips_due"] += tip
            entry["today_transfer_due"] += total
        if bdate is not None and bdate.startswith(month):
            entry["month_deliveries_count"] += 1
            entry["month_payout_due"] += payout
            entry["month_tips_due"] += tip
            entry["month_transfer_due"] += total

    return dict(stats)


def build_admin_delivery_partner_dto(
    row: Any,
    window: dict[str, int] | None = None,
) -> AdminDeliveryPartner:
    data = dict(row)
    user_active = bool(data.pop("user_is_active"))
    partner_active = bool(data.pop("partner_is_active"))
    w = window or {}
    return AdminDeliveryPartner(
        partner_id=str(data["partner_id"]),
        user_id=str(data["user_id"]),
        display_name=str(data["display_name"]),
        full_name=str(data["full_name"]),
        email=str(data["email"]),
        phone=str(data["phone"] or ""),
        vehicle_label=str(data["vehicle_label"]),
        rating=float(data["rating"]),
        rating_count=int(data["rating_count"]),
        availability_status=data["availability_status"],
        is_active=user_active and partner_active,
        is_admin=is_admin_user_id(data["user_id"]),
        active_orders_count=int(data["active_orders_count"]),
        completed_deliveries_count=int(data["completed_deliveries_count"]),
        total_payout_earned=int(data["total_payout_earned"]),
        total_tips_earned=int(data["total_tips_earned"]),
        today_deliveries_count=int(w.get("today_deliveries_count", 0)),
        today_payout_due=int(w.get("today_payout_due", 0)),
        today_tips_due=int(w.get("today_tips_due", 0)),
        today_transfer_due=int(w.get("today_transfer_due", 0)),
        month_deliveries_count=int(w.get("month_deliveries_count", 0)),
        month_payout_due=int(w.get("month_payout_due", 0)),
        month_tips_due=int(w.get("month_tips_due", 0)),
        month_transfer_due=int(w.get("month_transfer_due", 0)),
        location_updated_at=data["location_updated_at"],
        created_at=str(data["created_at"]),
        updated_at=str(data["updated_at"]),
    )


def _compute_period_analytics(
    conn: Any,
    *,
    period: AuditPeriod,
    date_str: str | None = None,
    month_str: str | None = None,
) -> dict[str, Any]:
    start_d, end_d, period_label = _resolve_period_bounds(period, date_str, month_str)
    start_iso = start_d.isoformat()
    end_iso = end_d.isoformat()
    today_ist = get_ist_business_date()
    generated_at = datetime.now(timezone.utc).isoformat()

    rows = conn.execute(
        """
        SELECT
            o.id, o.user_id, o.restaurant_id, o.assigned_partner_id,
            o.item_total, o.delivery_fee, o.platform_fee, o.tax_amount,
            o.discount_amount, o.tip_amount, o.grand_total, o.coupon_code,
            o.payment_method, o.status, o.partner_payout_amount,
            o.placed_at, o.delivered_at,
            r.name AS restaurant_name, r.locality AS restaurant_locality,
            r.fssai_license AS restaurant_fssai, r.commission_rate_pct,
            u.full_name AS customer_name, u.email AS customer_email,
            dp.display_name AS partner_display_name, dp.vehicle_label AS partner_vehicle,
            dp.rating AS partner_rating, dp.rating_count AS partner_rating_count,
            dpu.email AS partner_email,
            pc.business_date AS pc_business_date,
            pc.commission_amount AS pc_commission_amount,
            pc.net_amount AS pc_net_amount,
            pc.status AS pc_status
        FROM orders o
        JOIN restaurants r ON r.id = o.restaurant_id
        LEFT JOIN users u ON u.id = o.user_id
        LEFT JOIN delivery_partner_directory dp ON dp.id = o.assigned_partner_id
        LEFT JOIN users dpu ON dpu.id = dp.user_id
        LEFT JOIN restaurant_payment_cache pc ON pc.order_id = o.id
        ORDER BY o.placed_at DESC, o.id DESC
        """
    ).fetchall()

    # Initialize timeline with every calendar day in the selected period
    timeline_map: dict[str, dict[str, int]] = {}
    cursor = start_d
    while cursor <= end_d:
        timeline_map[cursor.isoformat()] = {
            "delivered_orders": 0,
            "cancelled_orders": 0,
            "gmv_total": 0,
            "platform_gross_revenue": 0,
            "gst_collected": 0,
            "hotel_owners_payable": 0,
            "delivery_partners_payable": 0,
        }
        cursor += timedelta(days=1)

    total_orders = 0
    delivered_orders = 0
    active_orders = 0
    cancelled_orders = 0
    gmv_total = 0
    gross_food_sales = 0
    total_discounts = 0
    taxable_food_value = 0
    gst_collected = 0
    delivery_fees_collected = 0
    platform_fees_collected = 0
    restaurant_commission_revenue = 0
    hotel_owners_total_payable = 0
    hotel_owners_credited = 0
    hotel_owners_pending = 0
    delivery_partner_payouts_total = 0
    delivery_partner_tips_total = 0
    delivery_partners_eod_due = 0

    restaurant_agg: dict[str, dict[str, Any]] = {}
    partner_agg: dict[str, dict[str, Any]] = {}
    payment_agg: dict[str, dict[str, int]] = defaultdict(lambda: {"orders_count": 0, "amount_total": 0})
    order_entries: list[AuditOrderEntry] = []

    for row in rows:
        row_status = str(row["status"])
        # Compute today's global EOD delivery partner transfer due across all delivered orders today
        delivered_bdate = str(row["pc_business_date"]) if row["pc_business_date"] else _to_ist_date(row["delivered_at"] or row["placed_at"])
        if row_status == "DELIVERED" and row["assigned_partner_id"] and delivered_bdate == today_ist:
            delivery_partners_eod_due += int(row["partner_payout_amount"] or 0) + int(row["tip_amount"] or 0)

        order_bdate = delivered_bdate if row_status == "DELIVERED" else _to_ist_date(row["placed_at"])
        if order_bdate is None or not (start_iso <= order_bdate <= end_iso):
            continue

        total_orders += 1
        item_total = int(row["item_total"] or 0)
        discount_amount = int(row["discount_amount"] or 0)
        coupon_code = row["coupon_code"]
        taxable = _taxable_food_value(item_total, discount_amount, coupon_code)
        tax_amount = int(row["tax_amount"] or 0)
        delivery_fee = int(row["delivery_fee"] or 0)
        platform_fee = int(row["platform_fee"] or 0)
        tip_amount = int(row["tip_amount"] or 0)
        grand_total = int(row["grand_total"] or 0)
        partner_payout = int(row["partner_payout_amount"] or 0)
        commission_rate = int(row["commission_rate_pct"] or 12)
        payment_method = str(row["payment_method"] or "UPI")
        customer_name = str(row["customer_name"] or row["customer_email"] or "Customer")

        commission_amount = 0
        owner_net_payable = 0
        owner_settlement_status = "EXCLUDED" if row_status == "CANCELLED" else "PENDING"

        bucket = timeline_map.get(order_bdate)

        if row_status == "CANCELLED":
            cancelled_orders += 1
            if bucket is not None:
                bucket["cancelled_orders"] += 1
        elif row_status == "DELIVERED":
            delivered_orders += 1
            if row["pc_net_amount"] is not None:
                commission_amount = int(row["pc_commission_amount"] or 0)
                owner_net_payable = int(row["pc_net_amount"] or 0)
                owner_settlement_status = str(row["pc_status"] or "CACHED")
            else:
                gross_after_discount = max(0, item_total - discount_amount)
                commission_amount = round(gross_after_discount * commission_rate / 100)
                owner_net_payable = max(0, gross_after_discount - commission_amount)
                owner_settlement_status = "PENDING"

            gmv_total += grand_total
            gross_food_sales += item_total
            total_discounts += discount_amount
            taxable_food_value += taxable
            gst_collected += tax_amount
            delivery_fees_collected += delivery_fee
            platform_fees_collected += platform_fee
            restaurant_commission_revenue += commission_amount
            hotel_owners_total_payable += owner_net_payable
            if owner_settlement_status == "CREDITED":
                hotel_owners_credited += owner_net_payable
            else:
                hotel_owners_pending += owner_net_payable
            delivery_partner_payouts_total += partner_payout
            delivery_partner_tips_total += tip_amount

            if bucket is not None:
                bucket["delivered_orders"] += 1
                bucket["gmv_total"] += grand_total
                bucket["platform_gross_revenue"] += commission_amount + platform_fee + delivery_fee
                bucket["gst_collected"] += tax_amount
                bucket["hotel_owners_payable"] += owner_net_payable
                bucket["delivery_partners_payable"] += partner_payout + tip_amount

            rid = str(row["restaurant_id"])
            r_entry = restaurant_agg.get(rid)
            if r_entry is None:
                r_entry = {
                    "restaurant_id": rid,
                    "restaurant_name": str(row["restaurant_name"]),
                    "locality": str(row["restaurant_locality"] or ""),
                    "fssai_license": str(row["restaurant_fssai"] or ""),
                    "commission_rate_pct": commission_rate,
                    "delivered_orders": 0,
                    "gross_food_sales": 0,
                    "discounts": 0,
                    "taxable_food_value": 0,
                    "gst_collected": 0,
                    "commission_amount": 0,
                    "net_payable": 0,
                    "credited_amount": 0,
                    "pending_amount": 0,
                }
                restaurant_agg[rid] = r_entry
            r_entry["delivered_orders"] += 1
            r_entry["gross_food_sales"] += item_total
            r_entry["discounts"] += discount_amount
            r_entry["taxable_food_value"] += taxable
            r_entry["gst_collected"] += tax_amount
            r_entry["commission_amount"] += commission_amount
            r_entry["net_payable"] += owner_net_payable
            if owner_settlement_status == "CREDITED":
                r_entry["credited_amount"] += owner_net_payable
            else:
                r_entry["pending_amount"] += owner_net_payable

            if row["assigned_partner_id"]:
                pid = str(row["assigned_partner_id"])
                p_entry = partner_agg.get(pid)
                if p_entry is None:
                    p_entry = {
                        "partner_id": pid,
                        "display_name": str(row["partner_display_name"] or "Delivery Partner"),
                        "email": str(row["partner_email"] or ""),
                        "vehicle_label": str(row["partner_vehicle"] or ""),
                        "rating": float(row["partner_rating"] or 0.0),
                        "rating_count": int(row["partner_rating_count"] or 0),
                        "delivered_orders": 0,
                        "delivery_payouts": 0,
                        "tips": 0,
                        "total_payable": 0,
                    }
                    partner_agg[pid] = p_entry
                p_entry["delivered_orders"] += 1
                p_entry["delivery_payouts"] += partner_payout
                p_entry["tips"] += tip_amount
                p_entry["total_payable"] += partner_payout + tip_amount

            payment_agg[payment_method]["orders_count"] += 1
            payment_agg[payment_method]["amount_total"] += grand_total
        else:
            active_orders += 1

        order_entries.append(
            AuditOrderEntry(
                order_id=str(row["id"]),
                business_date=order_bdate,
                delivered_at=row["delivered_at"],
                placed_at=str(row["placed_at"]),
                status=row_status,
                restaurant_id=str(row["restaurant_id"]),
                restaurant_name=str(row["restaurant_name"]),
                customer_name=customer_name,
                partner_name=str(row["partner_display_name"]) if row["partner_display_name"] else None,
                payment_method=payment_method,
                item_total=item_total,
                discount_amount=discount_amount,
                taxable_food_value=taxable if row_status == "DELIVERED" else 0,
                tax_amount=tax_amount if row_status == "DELIVERED" else 0,
                delivery_fee=delivery_fee if row_status == "DELIVERED" else 0,
                platform_fee=platform_fee if row_status == "DELIVERED" else 0,
                tip_amount=tip_amount if row_status == "DELIVERED" else 0,
                grand_total=grand_total,
                commission_amount=commission_amount,
                owner_net_payable=owner_net_payable,
                owner_settlement_status=owner_settlement_status,
                partner_payout_amount=partner_payout if row_status == "DELIVERED" else 0,
            )
        )

    platform_gross_revenue = (
        restaurant_commission_revenue + platform_fees_collected + delivery_fees_collected
    )
    platform_net_revenue = platform_gross_revenue - delivery_partner_payouts_total
    delivery_partners_total_payable = delivery_partner_payouts_total + delivery_partner_tips_total
    completion_rate_pct = (
        round((delivered_orders / total_orders) * 100, 1) if total_orders > 0 else 0.0
    )
    average_order_value = round(gmv_total / delivered_orders) if delivered_orders > 0 else 0

    summary = BusinessFinancialSummary(
        total_orders=total_orders,
        delivered_orders=delivered_orders,
        active_orders=active_orders,
        cancelled_orders=cancelled_orders,
        completion_rate_pct=completion_rate_pct,
        average_order_value=average_order_value,
        gmv_total=gmv_total,
        gross_food_sales=gross_food_sales,
        total_discounts=total_discounts,
        taxable_food_value=taxable_food_value,
        gst_collected=gst_collected,
        delivery_fees_collected=delivery_fees_collected,
        platform_fees_collected=platform_fees_collected,
        restaurant_commission_revenue=restaurant_commission_revenue,
        platform_gross_revenue=platform_gross_revenue,
        platform_net_revenue=platform_net_revenue,
        hotel_owners_total_payable=hotel_owners_total_payable,
        hotel_owners_credited=hotel_owners_credited,
        hotel_owners_pending=hotel_owners_pending,
        delivery_partners_total_payable=delivery_partners_total_payable,
        delivery_partner_payouts=delivery_partner_payouts_total,
        delivery_partner_tips=delivery_partner_tips_total,
        delivery_partners_eod_due=delivery_partners_eod_due,
    )

    timeline = [
        AuditBucketRow(date=d, **vals)
        for d, vals in sorted(timeline_map.items(), key=lambda item: item[0])
    ]
    restaurant_payouts = [
        RestaurantPayoutAuditRow(**val)
        for val in sorted(restaurant_agg.values(), key=lambda r: (-r["net_payable"], r["restaurant_name"]))
    ]
    delivery_partner_payouts = [
        DeliveryPartnerPayoutAuditRow(**val)
        for val in sorted(partner_agg.values(), key=lambda p: (-p["total_payable"], p["display_name"]))
    ]
    payment_methods = [
        PaymentMethodBreakdown(method=m, orders_count=v["orders_count"], amount_total=v["amount_total"])
        for m, v in sorted(payment_agg.items(), key=lambda item: (-item[1]["amount_total"], item[0]))
    ]

    return {
        "period": period,
        "period_label": period_label,
        "start_date": start_iso,
        "end_date": end_iso,
        "generated_at": generated_at,
        "current_business_date": today_ist,
        "summary": summary,
        "timeline": timeline,
        "restaurant_payouts": restaurant_payouts,
        "delivery_partner_payouts": delivery_partner_payouts,
        "payment_methods": payment_methods,
        "order_entries": order_entries,
    }


@finance_router.get(
    "/delivery-partners/payout-summary",
    response_model=AdminDeliveryPartnersPayoutSummary,
)
def get_delivery_partners_payout_summary(
    month: str | None = None,
) -> AdminDeliveryPartnersPayoutSummary:
    today_ist = get_ist_business_date()
    selected_month = _parse_month_param(month, today_ist[:7])

    with get_connection() as conn:
        partners = conn.execute(
            """
            SELECT dp.id AS partner_id, u.id AS user_id, dp.display_name, u.email,
                   dp.vehicle_label, dp.availability_status,
                   u.is_active AS user_is_active, dp.is_active AS partner_is_active
            FROM delivery_partner_directory dp
            JOIN users u ON u.id = dp.user_id
            WHERE u.account_type = 'DELIVERY_PARTNER'
            ORDER BY dp.display_name ASC, dp.id ASC
            """
        ).fetchall()
        windows = compute_partner_payout_windows(
            conn,
            partner_ids=[str(p["partner_id"]) for p in partners],
            today_ist=today_ist,
            month_ist=selected_month,
        )

    breakdown: list[DeliveryPartnerPayoutRow] = []
    eod_deliveries = 0
    eod_payouts = 0
    eod_tips = 0
    eod_total = 0
    partners_with_eod_due = 0
    month_deliveries = 0
    month_payouts = 0
    month_tips = 0
    month_total = 0

    for p in partners:
        pid = str(p["partner_id"])
        w = windows.get(pid, {})
        row = DeliveryPartnerPayoutRow(
            partner_id=pid,
            user_id=str(p["user_id"]),
            display_name=str(p["display_name"]),
            email=str(p["email"]),
            vehicle_label=str(p["vehicle_label"]),
            availability_status=p["availability_status"],
            is_active=bool(p["user_is_active"]) and bool(p["partner_is_active"]),
            eod_deliveries_count=int(w.get("today_deliveries_count", 0)),
            eod_payout=int(w.get("today_payout_due", 0)),
            eod_tips=int(w.get("today_tips_due", 0)),
            eod_transfer_due=int(w.get("today_transfer_due", 0)),
            month_deliveries_count=int(w.get("month_deliveries_count", 0)),
            month_payout=int(w.get("month_payout_due", 0)),
            month_tips=int(w.get("month_tips_due", 0)),
            month_transfer_due=int(w.get("month_transfer_due", 0)),
        )
        breakdown.append(row)
        eod_deliveries += row.eod_deliveries_count
        eod_payouts += row.eod_payout
        eod_tips += row.eod_tips
        eod_total += row.eod_transfer_due
        if row.eod_transfer_due > 0:
            partners_with_eod_due += 1
        month_deliveries += row.month_deliveries_count
        month_payouts += row.month_payout
        month_tips += row.month_tips
        month_total += row.month_transfer_due

    breakdown.sort(key=lambda r: (-r.eod_transfer_due, -r.month_transfer_due, r.display_name))

    return AdminDeliveryPartnersPayoutSummary(
        business_date=today_ist,
        month=selected_month,
        partners_with_eod_due=partners_with_eod_due,
        eod_deliveries_count=eod_deliveries,
        eod_delivery_payouts=eod_payouts,
        eod_tips=eod_tips,
        eod_total_transfer_due=eod_total,
        month_deliveries_count=month_deliveries,
        month_delivery_payouts=month_payouts,
        month_tips=month_tips,
        month_total_transfer_due=month_total,
        partner_eod_breakdown=breakdown,
    )


@finance_router.get(
    "/delivery-partners/{partner_id}/details",
    response_model=AdminDeliveryPartnerDetail,
)
def get_admin_delivery_partner_details(
    partner_id: str,
    month: str | None = None,
    page: PageNumber = 1,
    page_size: PageSize = 20,
) -> AdminDeliveryPartnerDetail:
    today_ist = get_ist_business_date()
    selected_month = _parse_month_param(month, today_ist[:7])

    with get_connection() as conn:
        partner_row = conn.execute(
            f"""
            SELECT {_DELIVERY_PARTNER_BASE_COLUMNS}
            FROM delivery_partner_directory dp
            JOIN users u ON u.id = dp.user_id
            WHERE dp.id = ?
            """,
            (partner_id,),
        ).fetchone()
        if partner_row is None:
            raise HTTPException(status_code=404, detail="Delivery partner not found.")

        windows = compute_partner_payout_windows(
            conn,
            partner_ids=[partner_id],
            today_ist=today_ist,
            month_ist=selected_month,
        )
        w = windows.get(partner_id, {})
        partner_dto = build_admin_delivery_partner_dto(partner_row, w)

        total_delivered = conn.execute(
            "SELECT COUNT(*) AS total FROM orders WHERE assigned_partner_id = ? AND status = 'DELIVERED'",
            (partner_id,),
        ).fetchone()["total"]
        order_rows = conn.execute(
            """
            SELECT o.id, o.restaurant_id, r.name AS restaurant_name,
                   u.full_name AS customer_name, u.email AS customer_email,
                   o.address_snapshot_json, o.items_snapshot_json,
                   o.grand_total, o.delivery_fee, o.partner_payout_amount,
                   o.tip_amount, o.payment_method, o.placed_at, o.picked_up_at,
                   o.delivered_at
            FROM orders o
            JOIN restaurants r ON r.id = o.restaurant_id
            LEFT JOIN users u ON u.id = o.user_id
            WHERE o.assigned_partner_id = ? AND o.status = 'DELIVERED'
            ORDER BY COALESCE(o.delivered_at, o.placed_at) DESC, o.id DESC
            LIMIT ? OFFSET ?
            """,
            (partner_id, page_size, (page - 1) * page_size),
        ).fetchall()

        rating_rows = conn.execute(
            """
            SELECT v.id AS review_id, v.order_id, r.name AS restaurant_name,
                   v.customer_name, v.rating, v.comment, v.created_at
            FROM restaurant_reviews v
            JOIN orders o ON o.id = v.order_id
            JOIN restaurants r ON r.id = v.restaurant_id
            WHERE o.assigned_partner_id = ?
            ORDER BY v.created_at DESC, v.id DESC
            LIMIT 20
            """,
            (partner_id,),
        ).fetchall()

    delivered_items = [
        PartnerDeliveredOrder(
            order_id=str(row["id"]),
            restaurant_id=str(row["restaurant_id"]),
            restaurant_name=str(row["restaurant_name"]),
            customer_name=str(row["customer_name"] or row["customer_email"] or "Customer"),
            drop_area=_safe_drop_area(row["address_snapshot_json"]),
            item_count=_safe_item_count(row["items_snapshot_json"]),
            grand_total=int(row["grand_total"] or 0),
            delivery_fee=int(row["delivery_fee"] or 0),
            partner_payout_amount=int(row["partner_payout_amount"] or 0),
            tip_amount=int(row["tip_amount"] or 0),
            total_payable=int(row["partner_payout_amount"] or 0) + int(row["tip_amount"] or 0),
            payment_method=str(row["payment_method"] or "UPI"),
            placed_at=str(row["placed_at"]),
            picked_up_at=row["picked_up_at"],
            delivered_at=row["delivered_at"],
            business_date=_to_ist_date(row["delivered_at"] or row["placed_at"]) or today_ist,
        )
        for row in order_rows
    ]

    recent_ratings = [
        PartnerOrderRating(
            review_id=str(r["review_id"]),
            order_id=r["order_id"],
            restaurant_name=str(r["restaurant_name"]),
            customer_name=str(r["customer_name"]),
            rating=int(r["rating"]),
            comment=str(r["comment"] or ""),
            created_at=str(r["created_at"]),
        )
        for r in rating_rows
    ]

    return AdminDeliveryPartnerDetail(
        partner=partner_dto,
        business_date=today_ist,
        selected_month=selected_month,
        eod_summary=PartnerTransferWindow(
            deliveries_count=int(w.get("today_deliveries_count", 0)),
            delivery_payout=int(w.get("today_payout_due", 0)),
            tips=int(w.get("today_tips_due", 0)),
            total_transfer_due=int(w.get("today_transfer_due", 0)),
        ),
        monthly_summary=PartnerTransferWindow(
            deliveries_count=int(w.get("month_deliveries_count", 0)),
            delivery_payout=int(w.get("month_payout_due", 0)),
            tips=int(w.get("month_tips_due", 0)),
            total_transfer_due=int(w.get("month_transfer_due", 0)),
        ),
        all_time_summary=PartnerTransferWindow(
            deliveries_count=int(w.get("all_time_deliveries_count", 0)),
            delivery_payout=int(w.get("all_time_payout", 0)),
            tips=int(w.get("all_time_tips", 0)),
            total_transfer_due=int(w.get("all_time_total", 0)),
        ),
        recent_ratings=recent_ratings,
        delivered_orders=AdminPage(
            items=delivered_items,
            total=int(total_delivered),
            page=page,
            page_size=page_size,
        ),
    )


@finance_router.get("/statistics", response_model=AdminBusinessStatistics)
def get_admin_business_statistics(
    period: AuditPeriod = "monthly",
    date: str | None = None,
    month: str | None = None,
) -> AdminBusinessStatistics:
    with get_connection() as conn:
        analytics = _compute_period_analytics(conn, period=period, date_str=date, month_str=month)
    return AdminBusinessStatistics(
        period=analytics["period"],
        period_label=analytics["period_label"],
        start_date=analytics["start_date"],
        end_date=analytics["end_date"],
        generated_at=analytics["generated_at"],
        current_business_date=analytics["current_business_date"],
        summary=analytics["summary"],
        timeline=analytics["timeline"],
        restaurant_payouts=analytics["restaurant_payouts"],
        delivery_partner_payouts=analytics["delivery_partner_payouts"],
        payment_methods=analytics["payment_methods"],
    )


@finance_router.get("/audit", response_model=AdminAuditReport)
def get_admin_audit_report(
    period: AuditPeriod = "monthly",
    date: str | None = None,
    month: str | None = None,
    page: PageNumber = 1,
    page_size: PageSize = 50,
    include_all_orders: bool = False,
    admin: AuthenticatedUser = Depends(require_admin),
) -> AdminAuditReport:
    with get_connection() as conn:
        analytics = _compute_period_analytics(conn, period=period, date_str=date, month_str=month)
        prepared_by_name, prepared_by_email = _get_prepared_by(conn, admin)

    all_entries: list[AuditOrderEntry] = analytics["order_entries"]
    total = len(all_entries)
    if include_all_orders:
        paged_entries = all_entries[:2000]
        resp_page = 1
        resp_page_size = max(1, len(paged_entries))
    else:
        offset = (page - 1) * page_size
        paged_entries = all_entries[offset : offset + page_size]
        resp_page = page
        resp_page_size = page_size

    return AdminAuditReport(
        period=analytics["period"],
        period_label=analytics["period_label"],
        start_date=analytics["start_date"],
        end_date=analytics["end_date"],
        generated_at=analytics["generated_at"],
        prepared_by_email=prepared_by_email,
        prepared_by_name=prepared_by_name,
        summary=analytics["summary"],
        timeline=analytics["timeline"],
        restaurant_payouts=analytics["restaurant_payouts"],
        delivery_partner_payouts=analytics["delivery_partner_payouts"],
        orders=AdminPage(
            items=paged_entries,
            total=total,
            page=resp_page,
            page_size=resp_page_size,
        ),
    )


@finance_router.get("/gst-filing", response_model=AdminGstFilingReport)
def get_admin_gst_filing_report(
    month: str | None = None,
    admin: AuthenticatedUser = Depends(require_admin),
) -> AdminGstFilingReport:
    today_ist = get_ist_business_date()
    resolved_month = _parse_month_param(month, today_ist[:7])

    with get_connection() as conn:
        analytics = _compute_period_analytics(conn, period="monthly", month_str=resolved_month)
        prepared_by_name, prepared_by_email = _get_prepared_by(conn, admin)

    summary: BusinessFinancialSummary = analytics["summary"]
    order_entries: list[AuditOrderEntry] = analytics["order_entries"]
    delivered_entries = [e for e in order_entries if e.status == "DELIVERED"]
    delivered_entries_sorted = sorted(delivered_entries, key=lambda e: (e.business_date, e.order_id))

    first_invoice = delivered_entries_sorted[0].order_id if delivered_entries_sorted else None
    last_invoice = delivered_entries_sorted[-1].order_id if delivered_entries_sorted else None

    food_tax_total = float(sum(e.tax_amount for e in delivered_entries))
    food_cgst = round(food_tax_total / 2, 2)
    food_sgst = round(food_tax_total - food_cgst, 2)
    food_line = GstTaxLine(
        sac_code="996331",
        description="Restaurant food delivery services (ECO Section 9(5))",
        rate_pct=5.0,
        orders_count=summary.delivered_orders,
        taxable_value=float(summary.taxable_food_value),
        cgst_amount=food_cgst,
        sgst_amount=food_sgst,
        igst_amount=0.0,
        total_tax=round(food_tax_total, 2),
    )

    platform_taxable = float(summary.restaurant_commission_revenue + summary.platform_fees_collected)
    platform_cgst = round(platform_taxable * 0.09, 2)
    platform_sgst = round(platform_taxable * 0.09, 2)
    platform_line = GstTaxLine(
        sac_code="998599",
        description="Marketplace commission & platform service fees",
        rate_pct=18.0,
        orders_count=summary.delivered_orders,
        taxable_value=round(platform_taxable, 2),
        cgst_amount=platform_cgst,
        sgst_amount=platform_sgst,
        igst_amount=0.0,
        total_tax=round(platform_cgst + platform_sgst, 2),
    )

    delivery_taxable = float(summary.delivery_fees_collected)
    delivery_cgst = round(delivery_taxable * 0.09, 2)
    delivery_sgst = round(delivery_taxable * 0.09, 2)
    delivery_line = GstTaxLine(
        sac_code="996812",
        description="Courier / food delivery logistics fees",
        rate_pct=18.0,
        orders_count=sum(1 for e in delivered_entries if e.delivery_fee > 0),
        taxable_value=round(delivery_taxable, 2),
        cgst_amount=delivery_cgst,
        sgst_amount=delivery_sgst,
        igst_amount=0.0,
        total_tax=round(delivery_cgst + delivery_sgst, 2),
    )

    combined_cgst = round(food_line.cgst_amount + platform_line.cgst_amount + delivery_line.cgst_amount, 2)
    combined_sgst = round(food_line.sgst_amount + platform_line.sgst_amount + delivery_line.sgst_amount, 2)
    combined_igst = 0.0
    combined_total = round(combined_cgst + combined_sgst + combined_igst, 2)

    restaurant_schedule: list[GstRestaurantScheduleRow] = []
    for r in analytics["restaurant_payouts"]:
        r_tax = float(r.gst_collected)
        r_cgst = round(r_tax / 2, 2)
        r_sgst = round(r_tax - r_cgst, 2)
        restaurant_schedule.append(
            GstRestaurantScheduleRow(
                restaurant_id=r.restaurant_id,
                restaurant_name=r.restaurant_name,
                locality=r.locality,
                fssai_license=r.fssai_license,
                orders_count=r.delivered_orders,
                gross_value=r.gross_food_sales,
                discounts=r.discounts,
                taxable_value=r.taxable_food_value,
                cgst_amount=r_cgst,
                sgst_amount=r_sgst,
                total_food_gst=round(r_tax, 2),
                commission_amount=r.commission_amount,
                net_payable_to_owner=r.net_payable,
            )
        )

    daily_register: list[GstDailyRegisterRow] = []
    for bucket in analytics["timeline"]:
        if bucket.delivered_orders <= 0:
            continue
        b_tax = float(bucket.gst_collected)
        b_cgst = round(b_tax / 2, 2)
        b_sgst = round(b_tax - b_cgst, 2)
        day_taxable = sum(e.taxable_food_value for e in delivered_entries if e.business_date == bucket.date)
        daily_register.append(
            GstDailyRegisterRow(
                date=bucket.date,
                orders_count=bucket.delivered_orders,
                taxable_value=day_taxable,
                cgst_amount=b_cgst,
                sgst_amount=b_sgst,
                total_food_gst=round(b_tax, 2),
                grand_total=bucket.gmv_total,
            )
        )

    return AdminGstFilingReport(
        month=resolved_month,
        period_label=_format_month_label(resolved_month),
        start_date=analytics["start_date"],
        end_date=analytics["end_date"],
        generated_at=analytics["generated_at"],
        prepared_by_email=prepared_by_email,
        prepared_by_name=prepared_by_name,
        entity=GstEntityInfo(
            legal_name="Twiggy Food Technologies Pvt. Ltd.",
            trade_name="Twiggy",
            state_name="Karnataka",
            state_code="29",
            gst_regime_note=(
                "Worksheet prepared under Section 9(5) of the CGST Act, 2017 for e-commerce "
                "operator restaurant services. Intra-state supply assumed (CGST + SGST)."
            ),
        ),
        document_summary=GstDocumentSummary(
            invoice_prefix="TWG-",
            delivered_invoices_count=summary.delivered_orders,
            cancelled_orders_count=summary.cancelled_orders,
            first_invoice_id=first_invoice,
            last_invoice_id=last_invoice,
        ),
        food_section_9_5=food_line,
        platform_commission_service=platform_line,
        delivery_service=delivery_line,
        exempt_tips_total=summary.delivery_partner_tips,
        combined_cgst=combined_cgst,
        combined_sgst=combined_sgst,
        combined_igst=combined_igst,
        combined_total_gst=combined_total,
        hsn_sac_summary=[food_line, platform_line, delivery_line],
        restaurant_schedule=restaurant_schedule,
        daily_register=daily_register,
        tcs_note=(
            "Section 52 TCS reminder: Verify ECO TCS applicability separately for non-9(5) "
            "supplies (if any). Restaurant food supplies taxed under Section 9(5) are "
            "discharged directly by the operator in GSTR-3B Table 3.1.1(i)."
        ),
    )
