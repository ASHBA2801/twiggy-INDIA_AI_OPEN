"""Role-scoped Twiggy Genie AI Assistant for Restaurant Owner & Kitchen Handler portals.

Reuses the existing restaurant MCP tool layer (`app.mcp.restaurant_tools`),
owner-only insights (`app.mcp.restaurant_insights`), and the shared Gemini/OpenRouter
LLM orchestrator (`app.agent.llm_service`).

Security invariants:
- Deny-by-default authorization via `require_restaurant_membership` (`OWNER` | `HANDLER`).
- Membership role is read strictly from `request.state.restaurant_membership_role` — never
  from request bodies, query params, or LLM output.
- Handlers NEVER receive financial figures, turnover, profit margins, commissions,
  or settlement metadata in `/overview`, `/chat`, cards, or quick prompts. Financial
  queries from Handlers are deterministically refused before any LLM call.
- Platform Admin AI kill-switch (`is_agent_enabled("genie")`) fails closed with HTTP 503.
- `qr_key` values are never returned by agent tools (delegated to `execute_restaurant_tool`).
"""

from __future__ import annotations

import json
import re
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from app.agent.llm_service import (
    call_gemini_json,
    call_openrouter_json,
    get_llm_provider_status,
    resolve_llm_config,
)
from app.core.ai_runtime import is_agent_enabled
from app.core.authorization import require_restaurant_membership
from app.core.permissions import RestaurantMembershipRole
from app.core.security import AuthenticatedUser
from app.database.db import get_connection
from app.mcp.restaurant_insights import RESTAURANT_INSIGHTS_EXECUTORS
from app.mcp.restaurant_tools import execute_restaurant_tool
from app.mcp.tools import MCPToolExecutionError, MCPToolUnauthorizedError
from app.modules.restaurants.portal_service import (
    MAX_EARLY_CLAIMS_PER_DAY,
    get_ist_business_date,
)

router = APIRouter(prefix="/restaurant", tags=["restaurant-genie"])

RestaurantRoleLiteral = Literal["OWNER", "HANDLER"]

_FINANCIAL_QUERY_RE = re.compile(
    r"\b("
    r"turnover|revenue|sales|profit|margin|margins|commission|settlement|"
    r"settlements|cached\s+credit|cached\s+credits|early\s+claim|early\s+claims|"
    r"payout|payouts|earning|earnings|financial|financials|business\s+insight|"
    r"business\s+insights|monthly\s+insight|monthly\s+insights|monthly\s+report|"
    r"wallet|balance|cost\s+pct|food\s+cost"
    r")\b",
    re.IGNORECASE,
)

_ORDER_ID_RE = re.compile(r"\b(TWG-[A-Z0-9-]+)\b", re.IGNORECASE)
_MONTH_RE = re.compile(r"\b(20\d{2}-(?:0[1-9]|1[0-2]))\b")
_QR_CODE_RE = re.compile(r"\b([A-Z0-9]{6})\b")

_HANDLER_ALLOWED_TOOLS = frozenset(
    {
        "list_restaurant_orders",
        "get_restaurant_order",
        "stock_summary",
        "update_restaurant_order_status",
        "verify_restaurant_pickup",
        "complete_restaurant_delivery",
    }
)

_OWNER_ALLOWED_TOOLS = _HANDLER_ALLOWED_TOOLS | frozenset(
    {
        "get_restaurant_business_insights",
        "get_restaurant_monthly_orders",
        "settlements_summary",
        "handler_workload",
    }
)

_HANDLER_QUICK_PROMPTS = [
    "Show active kitchen orders",
    "Which dishes are low or out of stock?",
    "Show orders ready for pickup",
    "Show incoming orders waiting to cook",
]

_OWNER_QUICK_PROMPTS = [
    "Show active kitchen orders",
    "This month's business insights",
    "Check cached credits & early claims",
    "Which dishes are low or out of stock?",
    "How are handlers performing?",
]

_HANDLER_FINANCIAL_REFUSAL = (
    "I can't share turnover, profit margins, commissions, or payout details in "
    "the Handler Station view. I can help you track the active order queue, check "
    "dish stock, update order prep status, verify pickups, or complete handoffs."
)


class RestaurantGenieChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=1200)


class RestaurantGenieChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    history: list[RestaurantGenieChatTurn] = Field(default_factory=list, max_length=20)


class RestaurantGenieOverviewResponse(BaseModel):
    role: RestaurantRoleLiteral
    restaurant_id: str
    restaurant_name: str
    station_label: str
    is_open: bool
    llm_status: dict[str, Any]
    live_snapshot: dict[str, Any]
    quick_prompts: list[str]


class RestaurantGenieChatResponse(BaseModel):
    reply: str
    tool_used: str | None = None
    role: RestaurantRoleLiteral
    provider_used: str
    model_used: str | None = None
    fallback_triggered: bool = False
    cards: list[dict[str, Any]] = Field(default_factory=list)
    follow_ups: list[str] = Field(default_factory=list)
    action_performed: bool = False


def _get_role(request: Request) -> RestaurantRoleLiteral:
    raw = getattr(request.state, "restaurant_membership_role", None)
    if raw == RestaurantMembershipRole.OWNER or raw == "OWNER":
        return "OWNER"
    if raw == RestaurantMembershipRole.HANDLER or raw == "HANDLER":
        return "HANDLER"
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Active restaurant membership role is required.",
    )


def _is_financial_query(text: str) -> bool:
    return bool(_FINANCIAL_QUERY_RE.search(text or ""))


def _build_live_snapshot(conn: Any, restaurant_id: str, role: RestaurantRoleLiteral) -> dict[str, Any]:
    counts_rows = conn.execute(
        "SELECT status, COUNT(*) AS cnt FROM orders WHERE restaurant_id = ? GROUP BY status",
        (restaurant_id,),
    ).fetchall()
    counts: dict[str, int] = {str(r["status"]): int(r["cnt"]) for r in counts_rows}
    active_orders = sum(
        counts.get(s, 0)
        for s in ("CONFIRMED", "PREPARING", "PACKED", "ORDER_READY", "PICKED_UP", "ON_THE_WAY")
    )

    menu_rows = conn.execute(
        """SELECT is_available, stock_quantity, manual_out_of_stock
           FROM menu_items WHERE restaurant_id = ?""",
        (restaurant_id,),
    ).fetchall()
    out_of_stock = 0
    low_stock = 0
    for row in menu_rows:
        qty = int(row["stock_quantity"] or 0)
        manual_oos = bool(row["manual_out_of_stock"])
        is_avail = bool(row["is_available"])
        if not is_avail or manual_oos or qty <= 0:
            out_of_stock += 1
        elif qty <= 5:
            low_stock += 1

    snapshot: dict[str, Any] = {
        "active_orders": active_orders,
        "incoming_orders": counts.get("CONFIRMED", 0),
        "cooking_orders": counts.get("PREPARING", 0),
        "ready_orders": counts.get("ORDER_READY", 0) + counts.get("PACKED", 0),
        "low_stock_dishes": low_stock,
        "out_of_stock_dishes": out_of_stock,
    }

    if role == "OWNER":
        rest = conn.execute(
            "SELECT credited_balance FROM restaurants WHERE id = ?",
            (restaurant_id,),
        ).fetchone()
        cached_row = conn.execute(
            """SELECT COALESCE(SUM(net_amount), 0) AS cached_net
               FROM restaurant_payment_cache
               WHERE restaurant_id = ? AND status = 'CACHED'""",
            (restaurant_id,),
        ).fetchone()
        business_date = get_ist_business_date()
        bday = conn.execute(
            """SELECT early_claims_used FROM restaurant_business_days
               WHERE restaurant_id = ? AND business_date = ?""",
            (restaurant_id, business_date),
        ).fetchone()
        claims_used = int(bday["early_claims_used"]) if bday else 0
        snapshot["cached_credits"] = int(cached_row["cached_net"]) if cached_row else 0
        snapshot["credited_balance"] = int(rest["credited_balance"]) if rest else 0
        snapshot["early_claims_remaining"] = max(0, MAX_EARLY_CLAIMS_PER_DAY - claims_used)

    return snapshot


def _get_stock_cards(conn: Any, restaurant_id: str, only_alerts: bool) -> list[dict[str, Any]]:
    rows = conn.execute(
        """SELECT id, name, category, stock_quantity, reserved_quantity,
                  is_available, manual_out_of_stock, is_veg
           FROM menu_items
           WHERE restaurant_id = ?
           ORDER BY stock_quantity ASC, name ASC""",
        (restaurant_id,),
    ).fetchall()
    cards: list[dict[str, Any]] = []
    for r in rows:
        qty = int(r["stock_quantity"] or 0)
        manual_oos = bool(r["manual_out_of_stock"])
        is_avail = bool(r["is_available"])
        is_alert = (not is_avail) or manual_oos or qty <= 5
        if only_alerts and not is_alert:
            continue
        cards.append(
            {
                "type": "stock",
                "dish_id": str(r["id"]),
                "name": str(r["name"]),
                "category": str(r["category"]),
                "stock_quantity": qty,
                "reserved_quantity": int(r["reserved_quantity"] or 0),
                "is_available": is_avail,
                "manual_out_of_stock": manual_oos,
                "is_veg": bool(r["is_veg"]),
            }
        )
    return cards


def _get_owner_settlements_summary(conn: Any, restaurant_id: str) -> dict[str, Any]:
    rest = conn.execute(
        "SELECT is_open, credited_balance FROM restaurants WHERE id = ?",
        (restaurant_id,),
    ).fetchone()
    cached_row = conn.execute(
        """SELECT COUNT(*) AS cnt,
                  COALESCE(SUM(net_amount), 0) AS cached_net,
                  COALESCE(SUM(gross_amount), 0) AS cached_gross
           FROM restaurant_payment_cache
           WHERE restaurant_id = ? AND status = 'CACHED'""",
        (restaurant_id,),
    ).fetchone()
    business_date = get_ist_business_date()
    bday = conn.execute(
        """SELECT early_claims_used FROM restaurant_business_days
           WHERE restaurant_id = ? AND business_date = ?""",
        (restaurant_id, business_date),
    ).fetchone()
    used = int(bday["early_claims_used"]) if bday else 0
    return {
        "business_date": business_date,
        "is_open": bool(rest["is_open"]) if rest else False,
        "credited_balance": int(rest["credited_balance"]) if rest else 0,
        "cached_total_net": int(cached_row["cached_net"]) if cached_row else 0,
        "cached_total_gross": int(cached_row["cached_gross"]) if cached_row else 0,
        "cached_count": int(cached_row["cnt"]) if cached_row else 0,
        "early_claims_used": used,
        "early_claims_limit": MAX_EARLY_CLAIMS_PER_DAY,
        "early_claims_remaining": max(0, MAX_EARLY_CLAIMS_PER_DAY - used),
    }


def _get_owner_staff_summary(conn: Any, restaurant_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        """SELECT u.id AS user_id, u.full_name, m.membership_role, m.station_label, m.is_active,
                  (SELECT COUNT(*) FROM orders o WHERE o.restaurant_id = m.restaurant_id AND o.handled_by_user_id = u.id) AS orders_handled,
                  (SELECT COUNT(*) FROM orders o WHERE o.restaurant_id = m.restaurant_id AND o.handled_by_user_id = u.id
                      AND o.status IN ('CONFIRMED','PREPARING','PACKED','ORDER_READY','PICKED_UP','ON_THE_WAY')) AS active_orders
           FROM restaurant_memberships m
           JOIN users u ON u.id = m.user_id
           WHERE m.restaurant_id = ?
           ORDER BY orders_handled DESC, m.membership_role DESC, u.full_name ASC""",
        (restaurant_id,),
    ).fetchall()
    return [
        {
            "type": "staff",
            "user_id": str(r["user_id"]),
            "full_name": str(r["full_name"]),
            "role": str(r["membership_role"]),
            "station_label": str(r["station_label"] or ""),
            "is_active": bool(r["is_active"]),
            "orders_handled": int(r["orders_handled"] or 0),
            "active_orders": int(r["active_orders"] or 0),
        }
        for r in rows
    ]


def _order_to_card(order: dict[str, Any], role: RestaurantRoleLiteral) -> dict[str, Any]:
    items = order.get("items") or []
    card: dict[str, Any] = {
        "type": "order",
        "order_id": str(order.get("id", "")),
        "status": str(order.get("status", "")),
        "customer_name": str(
            order.get("customer_name")
            if role == "OWNER"
            else order.get("customer_first_name", "Customer")
        ),
        "drop_area": str(order.get("drop_area", "")),
        "item_count": sum(int(i.get("quantity", 1)) for i in items),
        "items_preview": ", ".join(
            f"{int(i.get('quantity', 1))}× {i.get('name', '')}" for i in items[:3]
        ),
        "handled_by_name": order.get("handled_by_name"),
        "has_any_allergen_alert": bool(order.get("has_any_allergen_alert")),
    }
    if role == "OWNER" and "gross_amount" in order:
        card["gross_amount"] = int(order.get("gross_amount") or 0)
        card["profit_amount"] = int(order.get("profit_amount") or 0)
        card["settlement_status"] = str(order.get("settlement_status", ""))
    return card


def _extract_status_filter(text: str) -> str:
    low = text.lower()
    if any(k in low for k in ("incoming", "confirmed", "new order", "waiting to cook")):
        return "CONFIRMED"
    if any(k in low for k in ("cooking", "preparing", "in kitchen")):
        return "PREPARING"
    if "packed" in low:
        return "PACKED"
    if any(k in low for k in ("ready", "pickup")):
        return "ORDER_READY"
    if "picked up" in low:
        return "PICKED_UP"
    if any(k in low for k in ("delivered", "completed")):
        return "DELIVERED"
    if "cancelled" in low or "canceled" in low:
        return "CANCELLED"
    if "all order" in low:
        return "ALL"
    return "ACTIVE"


def _deterministic_route(message: str, role: RestaurantRoleLiteral) -> tuple[str, dict[str, Any]]:
    text = message.strip()
    low = text.lower()

    order_match = _ORDER_ID_RE.search(text)
    if order_match:
        order_id = order_match.group(1).upper()
        if any(k in low for k in ("start cooking", "cook", "preparing", "prepare")):
            return "update_restaurant_order_status", {"order_id": order_id, "status": "PREPARING"}
        if any(k in low for k in ("mark packed", "pack ", "packed", "pack it")):
            return "update_restaurant_order_status", {"order_id": order_id, "status": "PACKED"}
        if "ready" in low:
            label_attached = bool(
                re.search(r"\b(pasted|attached|labelled|labeled|confirmed)\b", low)
            )
            return "update_restaurant_order_status", {
                "order_id": order_id,
                "status": "ORDER_READY",
                "label_attached": label_attached,
            }
        if any(k in low for k in ("verify", "pickup", "handover", "hand over")):
            # Pick a 6-char alphanumeric token distinct from the order ID segments.
            candidates = [
                m.group(1).upper()
                for m in _QR_CODE_RE.finditer(text.upper())
                if m.group(1).upper() not in order_id
            ]
            if candidates:
                return "verify_restaurant_pickup", {
                    "order_id": order_id,
                    "scanned_value": candidates[-1],
                }
        if any(k in low for k in ("complete delivery", "deliver", "handoff", "hand off")):
            return "complete_restaurant_delivery", {"order_id": order_id}
        return "get_restaurant_order", {"order_id": order_id}

    if any(k in low for k in ("stock", "inventory", "out of stock", "low stock", "oos", "servings")):
        only_alerts = any(k in low for k in ("low", "out", "alert", "oos", "empty"))
        return "stock_summary", {"only_alerts": only_alerts}

    if role == "OWNER":
        if any(k in low for k in ("settlement", "cached credit", "early claim", "wallet", "balance")):
            return "settlements_summary", {}
        if any(k in low for k in ("handler", "staff", "team", "workload", "performing")):
            return "handler_workload", {}
        if any(k in low for k in ("monthly order", "orders this month", "orders for")):
            month_match = _MONTH_RE.search(text)
            return "get_restaurant_monthly_orders", {
                "month": month_match.group(1) if month_match else get_ist_business_date()[:7],
                "limit": 10,
                "offset": 0,
            }
        if any(
            k in low
            for k in (
                "insight",
                "turnover",
                "revenue",
                "sales",
                "profit",
                "margin",
                "monthly report",
                "commission",
                "financial",
            )
        ):
            month_match = _MONTH_RE.search(text)
            return "get_restaurant_business_insights", {
                "month": month_match.group(1) if month_match else get_ist_business_date()[:7],
            }

    return "list_restaurant_orders", {"status_filter": _extract_status_filter(text), "limit": 10}


def _try_llm_route(
    message: str,
    history: list[RestaurantGenieChatTurn],
    role: RestaurantRoleLiteral,
) -> tuple[str | None, dict[str, Any], str, str | None, bool]:
    """Attempt LLM JSON tool selection when configured; returns (tool, args, provider, model, fallback)."""
    cfg = resolve_llm_config()
    if not cfg.gemini_api_key and not cfg.openrouter_api_key:
        return None, {}, "local_fallback", None, False

    allowed = sorted(_OWNER_ALLOWED_TOOLS if role == "OWNER" else _HANDLER_ALLOWED_TOOLS)
    system_prompt = (
        f"You are Twiggy Genie, an AI operations assistant inside the Restaurant {role} portal. "
        "Select exactly ONE tool from allowed_tools to answer the user. "
        "Return strict JSON: {\"tool\": \"<name>\", \"args\": { ... }}. "
        "Never invent order IDs or QR codes. For ORDER_READY only set label_attached=true "
        "when the user explicitly confirms the pickup label is pasted/attached."
    )
    user_payload = json.dumps(
        {
            "role": role,
            "allowed_tools": allowed,
            "current_month_ist": get_ist_business_date()[:7],
            "recent_history": [t.model_dump() for t in history[-8:]],
            "message": message,
        }
    )

    fallback_triggered = False
    if cfg.gemini_api_key:
        try:
            model, data = call_gemini_json(system_prompt, user_payload, cfg)
            tool = str(data.get("tool") or "").strip()
            args = data.get("args") if isinstance(data.get("args"), dict) else {}
            if tool in allowed:
                return tool, args, "gemini", model, False
        except Exception:
            fallback_triggered = bool(cfg.openrouter_api_key)

    if cfg.openrouter_api_key:
        try:
            model, data = call_openrouter_json(system_prompt, user_payload, cfg)
            tool = str(data.get("tool") or "").strip()
            args = data.get("args") if isinstance(data.get("args"), dict) else {}
            if tool in allowed:
                return tool, args, "openrouter", model, fallback_triggered
        except Exception:
            return None, {}, "local_fallback", None, True

    return None, {}, "local_fallback", None, fallback_triggered


def _default_follow_ups(role: RestaurantRoleLiteral) -> list[str]:
    if role == "OWNER":
        return [
            "Show active kitchen orders",
            "This month's business insights",
            "Check cached credits & early claims",
            "Which dishes are low or out of stock?",
        ]
    return [
        "Show active kitchen orders",
        "Which dishes are low or out of stock?",
        "Show orders ready for pickup",
        "Show incoming orders waiting to cook",
    ]


@router.get(
    "/{restaurant_id}/genie/overview",
    response_model=RestaurantGenieOverviewResponse,
)
def restaurant_genie_overview(
    restaurant_id: str,
    request: Request,
    user: AuthenticatedUser = Depends(require_restaurant_membership()),
) -> RestaurantGenieOverviewResponse:
    role = _get_role(request)
    with get_connection() as conn:
        rest = conn.execute(
            "SELECT name, is_open FROM restaurants WHERE id = ?",
            (restaurant_id,),
        ).fetchone()
        if not rest:
            raise HTTPException(status_code=404, detail="Restaurant not found.")
        mem = conn.execute(
            "SELECT station_label FROM restaurant_memberships WHERE user_id = ? AND restaurant_id = ?",
            (str(user.id), restaurant_id),
        ).fetchone()
        snapshot = _build_live_snapshot(conn, restaurant_id, role)

    llm_status = get_llm_provider_status()
    llm_status["agent_enabled"] = is_agent_enabled("genie")

    return RestaurantGenieOverviewResponse(
        role=role,
        restaurant_id=restaurant_id,
        restaurant_name=str(rest["name"]),
        station_label=str(mem["station_label"] if mem and mem["station_label"] else role.title()),
        is_open=bool(rest["is_open"]),
        llm_status=llm_status,
        live_snapshot=snapshot,
        quick_prompts=list(_OWNER_QUICK_PROMPTS if role == "OWNER" else _HANDLER_QUICK_PROMPTS),
    )


@router.post(
    "/{restaurant_id}/genie/chat",
    response_model=RestaurantGenieChatResponse,
)
def restaurant_genie_chat(
    restaurant_id: str,
    payload: RestaurantGenieChatRequest,
    request: Request,
    user: AuthenticatedUser = Depends(require_restaurant_membership()),
) -> RestaurantGenieChatResponse:
    if not is_agent_enabled("genie"):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Twiggy Genie is currently disabled by the platform administrator.",
        )

    role = _get_role(request)
    message = payload.message.strip()
    if not message:
        raise HTTPException(status_code=422, detail="Message cannot be empty.")

    # Strict Handler financial isolation before any LLM call or tool dispatch.
    if role == "HANDLER" and _is_financial_query(message):
        return RestaurantGenieChatResponse(
            reply=_HANDLER_FINANCIAL_REFUSAL,
            tool_used=None,
            role="HANDLER",
            provider_used="local_fallback",
            model_used=None,
            fallback_triggered=False,
            cards=[],
            follow_ups=_default_follow_ups("HANDLER"),
            action_performed=False,
        )

    # Prefer deterministic matching for explicit actions/order IDs or guarded lookups,
    # otherwise try LLM routing with seamless fallback.
    det_tool, det_args = _deterministic_route(message, role)
    provider_used = "local_fallback"
    model_used: str | None = None
    fallback_triggered = False

    has_explicit_intent = bool(
        _ORDER_ID_RE.search(message)
        or re.search(
            r"\b(stock|inventory|low|out|oos|settlement|credit|claim|handler|staff|workload|insight|turnover|revenue|sales|profit|margin|monthly|incoming|cooking|packed|ready|delivered|active)\b",
            message,
            re.IGNORECASE,
        )
    )
    if has_explicit_intent:
        tool_name, tool_args = det_tool, det_args
    else:
        llm_tool, llm_args, provider_used, model_used, fallback_triggered = _try_llm_route(
            message, payload.history, role
        )
        if llm_tool:
            tool_name, tool_args = llm_tool, llm_args
        else:
            tool_name, tool_args = det_tool, det_args

    allowed = _OWNER_ALLOWED_TOOLS if role == "OWNER" else _HANDLER_ALLOWED_TOOLS
    if tool_name not in allowed:
        return RestaurantGenieChatResponse(
            reply=_HANDLER_FINANCIAL_REFUSAL
            if role == "HANDLER"
            else "I can't run that action from Genie. Try asking about orders, stock, staff, settlements, or monthly insights.",
            tool_used=None,
            role=role,
            provider_used=provider_used,
            model_used=model_used,
            fallback_triggered=fallback_triggered,
            cards=[],
            follow_ups=_default_follow_ups(role),
            action_performed=False,
        )

    expected_role = (
        RestaurantMembershipRole.OWNER if role == "OWNER" else RestaurantMembershipRole.HANDLER
    )

    try:
        if tool_name == "stock_summary":
            only_alerts = bool(tool_args.get("only_alerts", False))
            with get_connection() as conn:
                all_cards = _get_stock_cards(conn, restaurant_id, only_alerts=only_alerts)
                if only_alerts and not all_cards:
                    all_cards = _get_stock_cards(conn, restaurant_id, only_alerts=False)[:6]
                    reply = "All dishes currently have healthy stock (> 5 servings). Here are the lowest items on the shelf:"
                elif only_alerts:
                    oos = sum(
                        1
                        for c in all_cards
                        if (not c["is_available"]) or c["manual_out_of_stock"] or c["stock_quantity"] <= 0
                    )
                    low = len(all_cards) - oos
                    reply = f"Found {len(all_cards)} stock alert(s): {oos} out of stock and {low} running low (≤ 5 servings)."
                else:
                    reply = f"Showing live stock levels for {len(all_cards)} dish(es)."
            return RestaurantGenieChatResponse(
                reply=reply,
                tool_used="stock_summary",
                role=role,
                provider_used=provider_used,
                model_used=model_used,
                fallback_triggered=fallback_triggered,
                cards=all_cards[:8],
                follow_ups=_default_follow_ups(role),
            )

        if tool_name == "settlements_summary" and role == "OWNER":
            with get_connection() as conn:
                s = _get_owner_settlements_summary(conn, restaurant_id)
            cards = [
                {"type": "metric", "label": "Cached (Unsettled)", "value": f"₹{s['cached_total_net']:,}", "sub": f"{s['cached_count']} order(s)"},
                {"type": "metric", "label": "Credited Balance", "value": f"₹{s['credited_balance']:,}", "sub": "Already settled"},
                {"type": "metric", "label": "Early Claims Left", "value": f"{s['early_claims_remaining']} / {s['early_claims_limit']}", "sub": f"Date {s['business_date']}"},
                {"type": "metric", "label": "Kitchen Status", "value": "Open" if s["is_open"] else "Closed", "sub": "Auto-settles on close"},
            ]
            reply = (
                f"You have ₹{s['cached_total_net']:,} in cached credits across {s['cached_count']} delivered order(s) "
                f"and ₹{s['credited_balance']:,} already credited. "
                f"Early claims remaining today: {s['early_claims_remaining']} of {s['early_claims_limit']}."
            )
            return RestaurantGenieChatResponse(
                reply=reply,
                tool_used="settlements_summary",
                role="OWNER",
                provider_used=provider_used,
                model_used=model_used,
                fallback_triggered=fallback_triggered,
                cards=cards,
                follow_ups=_default_follow_ups("OWNER"),
            )

        if tool_name == "handler_workload" and role == "OWNER":
            with get_connection() as conn:
                staff_cards = _get_owner_staff_summary(conn, restaurant_id)
            reply = (
                f"Your restaurant has {len(staff_cards)} team member(s). "
                "Here is each person's processed and active order count:"
            )
            return RestaurantGenieChatResponse(
                reply=reply,
                tool_used="handler_workload",
                role="OWNER",
                provider_used=provider_used,
                model_used=model_used,
                fallback_triggered=fallback_triggered,
                cards=staff_cards[:8],
                follow_ups=_default_follow_ups("OWNER"),
            )

        if tool_name in RESTAURANT_INSIGHTS_EXECUTORS and role == "OWNER":
            month = str(tool_args.get("month") or get_ist_business_date()[:7])
            if tool_name == "get_restaurant_business_insights":
                data = RESTAURANT_INSIGHTS_EXECUTORS[tool_name](
                    str(user.id), restaurant_id, {"month": month}
                )
                cards = [
                    {"type": "metric", "label": "Gross Turnover", "value": f"₹{data['gross_turnover']:,}", "sub": f"{data['non_cancelled_orders']} orders"},
                    {"type": "metric", "label": "Est. Profit", "value": f"₹{data['estimated_profit']:,}", "sub": f"Margin {data['profit_margin_pct']}%"},
                    {"type": "metric", "label": "Net Payout", "value": f"₹{data['net_payout']:,}", "sub": f"Comm. ₹{data['commission']:,}"},
                    {"type": "metric", "label": "Avg Order Value", "value": f"₹{data['average_order_value']:,}", "sub": f"Month {data['month']}"},
                ]
                reply = (
                    f"Business insights for {data['month']} (IST): {data['non_cancelled_orders']} non-cancelled order(s), "
                    f"₹{data['gross_turnover']:,} turnover, ₹{data['estimated_profit']:,} estimated profit "
                    f"({data['profit_margin_pct']}% margin), and ₹{data['average_order_value']:,} AOV."
                )
                return RestaurantGenieChatResponse(
                    reply=reply,
                    tool_used=tool_name,
                    role="OWNER",
                    provider_used=provider_used,
                    model_used=model_used,
                    fallback_triggered=fallback_triggered,
                    cards=cards,
                    follow_ups=_default_follow_ups("OWNER"),
                )

            data = RESTAURANT_INSIGHTS_EXECUTORS[tool_name](
                str(user.id),
                restaurant_id,
                {"month": month, "limit": int(tool_args.get("limit", 10)), "offset": 0},
            )
            orders = data.get("orders") or []
            cards = [_order_to_card(o, "OWNER") for o in orders[:8]]
            reply = f"Found {data['total']} order(s) placed in {data['month']} (IST)."
            return RestaurantGenieChatResponse(
                reply=reply,
                tool_used=tool_name,
                role="OWNER",
                provider_used=provider_used,
                model_used=model_used,
                fallback_triggered=fallback_triggered,
                cards=cards,
                follow_ups=_default_follow_ups("OWNER"),
            )

        # Kitchen & order operations via existing MCP restaurant_tools (strips qr_key)
        if (
            tool_name == "update_restaurant_order_status"
            and tool_args.get("status") == "ORDER_READY"
            and tool_args.get("label_attached") is not True
        ):
            oid = str(tool_args.get("order_id", ""))
            return RestaurantGenieChatResponse(
                reply=(
                    f"Before marking {oid} as Order Ready, please print and physically paste the "
                    f"pickup QR label on the bag. Then reply: \"Confirm label pasted and mark {oid} ready\"."
                ),
                tool_used=None,
                role=role,
                provider_used=provider_used,
                model_used=model_used,
                fallback_triggered=fallback_triggered,
                cards=[],
                follow_ups=[f"Confirm label pasted and mark {oid} ready", "Show active kitchen orders"],
                action_performed=False,
            )

        result = execute_restaurant_tool(
            user,
            restaurant_id,
            tool_name,
            tool_args,
            expected_role=expected_role,
        )

        if tool_name == "list_restaurant_orders":
            orders = result.get("orders") or []
            status_label = str(tool_args.get("status_filter", "ACTIVE")).replace("_", " ").title()
            cards = [_order_to_card(o, role) for o in orders[:8]]
            reply = (
                f"There are {len(orders)} order(s) in the {status_label} queue."
                if orders
                else f"No orders in the {status_label} queue right now."
            )
            return RestaurantGenieChatResponse(
                reply=reply,
                tool_used=tool_name,
                role=role,
                provider_used=provider_used,
                model_used=model_used,
                fallback_triggered=fallback_triggered,
                cards=cards,
                follow_ups=_default_follow_ups(role),
            )

        if tool_name == "get_restaurant_order":
            order = result.get("order") or {}
            oid = str(order.get("id", ""))
            st = str(order.get("status", "")).replace("_", " ")
            reply = f"Order {oid} is currently {st}."
            return RestaurantGenieChatResponse(
                reply=reply,
                tool_used=tool_name,
                role=role,
                provider_used=provider_used,
                model_used=model_used,
                fallback_triggered=fallback_triggered,
                cards=[_order_to_card(order, role)],
                follow_ups=[
                    f"Start cooking {oid}",
                    f"Pack {oid}",
                    "Show active kitchen orders",
                ],
            )

        # Mutating kitchen status / pickup / delivery handoff
        return RestaurantGenieChatResponse(
            reply=str(result.get("message") or "Order updated."),
            tool_used=tool_name,
            role=role,
            provider_used=provider_used,
            model_used=model_used,
            fallback_triggered=fallback_triggered,
            cards=[],
            follow_ups=_default_follow_ups(role),
            action_performed=True,
        )
    except MCPToolUnauthorizedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except MCPToolExecutionError as exc:
        return RestaurantGenieChatResponse(
            reply=f"Couldn't complete that action: {exc}",
            tool_used=tool_name,
            role=role,
            provider_used=provider_used,
            model_used=model_used,
            fallback_triggered=fallback_triggered,
            cards=[],
            follow_ups=_default_follow_ups(role),
            action_performed=False,
        )
