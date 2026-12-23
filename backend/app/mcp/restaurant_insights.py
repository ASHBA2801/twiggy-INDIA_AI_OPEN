"""Read-only restaurant-owner MCP tools, scoped to the token's restaurant."""
from __future__ import annotations

from datetime import datetime, timedelta
import re
from typing import Any

from app.database.db import get_connection
from app.mcp.tools import MCPToolExecutionError, MCPToolSpec, MCPToolUnauthorizedError
from app.modules.restaurants.portal_router import _serialize_owner_order
from app.modules.restaurants.portal_service import get_ist_business_date

_MONTH = {"type": "string", "pattern": "^[0-9]{4}-(0[1-9]|1[0-2])$", "description": "Calendar month YYYY-MM in India Standard Time, based on order placement."}
RESTAURANT_INSIGHTS_TOOL_SPECS = (
    MCPToolSpec(
        name="get_restaurant_monthly_orders",
        description="List the token restaurant's orders placed in an IST calendar month, including cancelled orders and restaurant financial details. Results are paginated newest first.",
        input_schema={"type": "object", "properties": {"month": _MONTH, "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 25}, "offset": {"type": "integer", "minimum": 0, "default": 0}}, "required": ["month"], "additionalProperties": False},
        read_only=True,
    ),
    MCPToolSpec(
        name="get_restaurant_business_insights",
        description=("Summarize the token restaurant's orders placed in an IST calendar month. Financial metrics exclude cancelled orders but include active orders. "
                     "Gross turnover is item total less discount, floored at zero; net payout subtracts commission; estimated profit subtracts food cost from net payout. "
                     "Amounts use recorded settlement values when available, otherwise current commission and food-cost estimates. Profit margin is profit divided by turnover; average order value is turnover divided by non-cancelled orders. Currency is INR."),
        input_schema={"type": "object", "properties": {"month": _MONTH}, "required": ["month"], "additionalProperties": False},
        read_only=True,
    ),
)


def _month(args: dict[str, Any]) -> str:
    value = args.get("month")
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", value) or value.startswith("0000"):
        raise MCPToolExecutionError("month must be a valid YYYY-MM calendar month.")
    return value


def _validate_args(args: dict[str, Any], allowed: set[str]) -> None:
    if set(args) - allowed:
        raise MCPToolExecutionError("Unexpected tool arguments.")


def _page_integer(args: dict[str, Any], name: str, default: int, minimum: int, maximum: int | None = None) -> int:
    value = args.get(name, default)
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum or (maximum is not None and value > maximum):
        raise MCPToolExecutionError(f"Invalid {name}.")
    return value


def _rows(conn: Any, user_id: str, restaurant_id: str, month: str) -> list[Any]:
    membership = conn.execute(
        """SELECT 1 FROM restaurant_memberships m JOIN users u ON u.id = m.user_id
           WHERE m.user_id = ? AND m.restaurant_id = ? AND m.membership_role = 'OWNER'
             AND m.is_active = 1 AND u.is_active = 1 AND u.account_type = 'RESTAURANT'""",
        (user_id, restaurant_id),
    ).fetchone()
    if membership is None:
        raise MCPToolUnauthorizedError("Active restaurant owner membership required.")
    # Include a one-day buffer for ISO timestamps with UTC offsets, then apply IST
    # precisely in Python. The stored timestamp is text in both supported databases.
    start = datetime.strptime(month, "%Y-%m")
    end = (start.replace(day=28) + timedelta(days=4)).replace(day=1) if month != "9999-12" else None
    first_candidate = (start - timedelta(days=1)).date().isoformat() if month != "0001-01" else "0001-01-01"
    last_candidate = (end + timedelta(days=1)).date().isoformat() if end is not None else "9999-12-31"
    rows = conn.execute(
        """SELECT o.*, u.full_name AS customer_full_name,
                  hu.full_name AS handled_by_name, hm.membership_role AS handled_by_role,
                  dp.display_name AS assigned_partner_name, qr.qr_key AS active_qr_key,
                  qr.label_pasted AS qr_label_pasted,
                  (SELECT COUNT(*) FROM delivery_partner_notifications n WHERE n.order_id = o.id) AS notified_count
           FROM orders o JOIN users u ON u.id = o.user_id
           LEFT JOIN users hu ON hu.id = o.handled_by_user_id
           LEFT JOIN restaurant_memberships hm ON hm.user_id = o.handled_by_user_id AND hm.restaurant_id = o.restaurant_id
           LEFT JOIN delivery_partner_directory dp ON dp.id = o.assigned_partner_id
           LEFT JOIN pickup_qr_keys qr ON qr.order_id = o.id
           WHERE o.restaurant_id = ? AND substr(o.placed_at, 1, 10) >= ? AND substr(o.placed_at, 1, 10) <= ?""",
        (restaurant_id, first_candidate, last_candidate),
    ).fetchall()
    matching = [row for row in rows if get_ist_business_date(datetime.fromisoformat(str(row["placed_at"]).replace("Z", "+00:00"))).startswith(month + "-")]
    return sorted(matching, key=lambda row: (datetime.fromisoformat(str(row["placed_at"]).replace("Z", "+00:00")).timestamp(), str(row["id"])), reverse=True)


def _monthly_orders(user_id: str, restaurant_id: str, args: dict[str, Any]) -> dict[str, Any]:
    _validate_args(args, {"month", "limit", "offset"})
    month = _month(args)
    limit = _page_integer(args, "limit", 25, 1, 100)
    offset = _page_integer(args, "offset", 0, 0)
    with get_connection() as conn:
        rows = _rows(conn, user_id, restaurant_id, month)
        orders = [_serialize_owner_order(conn, row).model_dump() for row in rows[offset:offset + limit]]
        for order in orders:
            for field in ("customer_name", "drop_area", "cooking_instructions", "qr_key", "qr_label_pasted", "qr_deleted"):
                order.pop(field, None)
            for item in order.get("items", []):
                for field in ("has_allergen_warning", "matched_allergens", "allergen_note"):
                    item.pop(field, None)
            order.pop("has_any_allergen_alert", None)
    next_offset = offset + len(orders)
    return {"restaurant_id": restaurant_id, "month": month, "timezone": "Asia/Kolkata", "total": len(rows), "limit": limit, "offset": offset, "next_offset": next_offset if next_offset < len(rows) else None, "orders": orders}


def _business_insights(user_id: str, restaurant_id: str, args: dict[str, Any]) -> dict[str, Any]:
    _validate_args(args, {"month"})
    month = _month(args)
    with get_connection() as conn:
        rows = _rows(conn, user_id, restaurant_id, month)
        orders = [_serialize_owner_order(conn, row) for row in rows]
    included = [order for order in orders if order.status != "CANCELLED"]
    gross = sum(order.gross_amount for order in included)
    profit = sum(order.profit_amount for order in included)
    statuses: dict[str, int] = {}
    for order in orders:
        statuses[order.status] = statuses.get(order.status, 0) + 1
    return {
        "restaurant_id": restaurant_id, "month": month, "timezone": "Asia/Kolkata", "currency": "INR",
        "total_orders": len(orders), "non_cancelled_orders": len(included), "orders_by_status": statuses,
        "gross_turnover": gross, "commission": sum(o.commission_amount for o in included),
        "food_cost": sum(o.food_cost_amount for o in included), "net_payout": sum(o.net_amount for o in included),
        "estimated_profit": profit, "profit_margin_pct": round(profit / gross * 100, 1) if gross else 0.0,
        "average_order_value": round(gross / len(included)) if included else 0,
    }


RESTAURANT_INSIGHTS_EXECUTORS = {
    "get_restaurant_monthly_orders": _monthly_orders,
    "get_restaurant_business_insights": _business_insights,
}
