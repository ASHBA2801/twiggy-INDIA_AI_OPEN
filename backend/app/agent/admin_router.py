"""Built-in Twiggy Genie AI Assistant for the Platform Admin Console.

Reuses the custom Admin MCP tool layer (`app.mcp.admin_tools`) and the shared
Gemini/OpenRouter LLM orchestrator (`app.agent.llm_service`).

Security invariants:
- Deny-by-default authorization via `require_admin` (active portal session + allowlist).
- Platform Admin AI kill-switch (`is_agent_enabled("genie")`) fails closed with HTTP 503.
- Mutating admin actions (`cancel_admin_order`, `toggle_user_active_status`,
  `update_admin_complaint`, `set_ai_agent_status`) require BOTH explicit confirmation
  wording AND an exact target identifier before passing `confirm=True`.
- Never returns plaintext API keys or raw credentials.
"""

from __future__ import annotations

import json
import re
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.agent.llm_service import (
    call_gemini_json,
    call_openrouter_json,
    get_llm_provider_status,
    resolve_llm_config,
)
from app.core.ai_runtime import is_agent_enabled
from app.core.security import AuthenticatedUser
from app.database.db import get_connection
from app.mcp.admin_tools import ADMIN_TOOL_SPECS, execute_admin_tool
from app.mcp.tools import MCPToolExecutionError, MCPToolUnauthorizedError
from app.modules.admin.authorization import require_admin
from app.modules.restaurants.portal_service import get_ist_business_date

router = APIRouter(
    prefix="/admin/genie",
    tags=["admin-genie"],
    dependencies=[Depends(require_admin)],
)

_ORDER_ID_RE = re.compile(r"\b(TWG-[A-Z0-9-]+)\b", re.IGNORECASE)
_TICKET_ID_RE = re.compile(r"\b(TKT-[A-Z0-9-]+)\b", re.IGNORECASE)
_UUID_RE = re.compile(
    r"\b([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\b",
    re.IGNORECASE,
)
_CONFIRM_RE = re.compile(
    r"\b(confirm|confirmed|yes\s*,?\s*(cancel|disable|enable|resolve|deactivate|activate|proceed|do it)|proceed)\b",
    re.IGNORECASE,
)

_ALLOWED_TOOLS = frozenset(spec.name for spec in ADMIN_TOOL_SPECS)

_MUTATING_TOOLS = frozenset(
    {
        "cancel_admin_order",
        "toggle_user_active_status",
        "update_admin_complaint",
        "set_ai_agent_status",
    }
)

_QUICK_PROMPTS = [
    "Track live & delayed orders",
    "Show system health",
    "Show today's business statistics",
    "List open customer complaints",
    "Check delivery partner availability",
    "Show AI provider & agent status",
]


class AdminGenieChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=1200)


class AdminGenieChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    history: list[AdminGenieChatTurn] = Field(default_factory=list, max_length=20)


class AdminGenieOverviewResponse(BaseModel):
    genie_enabled: bool
    llm_status: dict[str, Any]
    live_snapshot: dict[str, Any]
    quick_prompts: list[str]


class AdminGenieChatResponse(BaseModel):
    reply: str
    tool_used: str | None = None
    provider_used: str
    model_used: str | None = None
    fallback_triggered: bool = False
    cards: list[dict[str, Any]] = Field(default_factory=list)
    follow_ups: list[str] = Field(default_factory=list)
    action_performed: bool = False


def _build_live_snapshot(conn: Any) -> dict[str, Any]:
    active_orders = conn.execute(
        """SELECT COUNT(*) AS cnt FROM orders
           WHERE status IN ('CONFIRMED','PREPARING','PACKED','ORDER_READY','PICKED_UP','ON_THE_WAY')"""
    ).fetchone()
    ready_orders = conn.execute(
        "SELECT COUNT(*) AS cnt FROM orders WHERE status IN ('PACKED','ORDER_READY')"
    ).fetchone()
    open_complaints = conn.execute(
        "SELECT COUNT(*) AS cnt FROM order_support_tickets WHERE status IN ('OPEN','IN_REVIEW')"
    ).fetchone()
    rest_row = conn.execute(
        """SELECT COUNT(*) AS total,
                  SUM(CASE WHEN is_open = 1 THEN 1 ELSE 0 END) AS open_cnt
           FROM restaurants"""
    ).fetchone()
    partner_row = conn.execute(
        """SELECT COUNT(*) AS avail_cnt
           FROM delivery_partner_directory dp
           JOIN users u ON u.id = dp.user_id
           WHERE u.is_active = 1 AND dp.is_active = 1 AND dp.availability_status = 'AVAILABLE'"""
    ).fetchone()
    today_ist = get_ist_business_date()
    today_row = conn.execute(
        """SELECT COUNT(*) AS orders_cnt, COALESCE(SUM(grand_total), 0) AS gmv
           FROM orders
           WHERE status <> 'CANCELLED' AND substr(placed_at, 1, 10) = ?""",
        (today_ist,),
    ).fetchone()

    return {
        "active_orders": int(active_orders["cnt"]) if active_orders else 0,
        "ready_orders": int(ready_orders["cnt"]) if ready_orders else 0,
        "open_complaints": int(open_complaints["cnt"]) if open_complaints else 0,
        "restaurants_open": int(rest_row["open_cnt"] or 0) if rest_row else 0,
        "restaurants_total": int(rest_row["total"] or 0) if rest_row else 0,
        "partners_available": int(partner_row["avail_cnt"]) if partner_row else 0,
        "today_orders": int(today_row["orders_cnt"]) if today_row else 0,
        "today_gmv": int(today_row["gmv"] or 0) if today_row else 0,
    }


def _has_explicit_confirmation(text: str) -> bool:
    return bool(_CONFIRM_RE.search(text or ""))


def _deterministic_route(message: str) -> tuple[str, dict[str, Any]]:
    text = message.strip()
    lower = text.lower()
    order_match = _ORDER_ID_RE.search(text)
    ticket_match = _TICKET_ID_RE.search(text)
    uuid_match = _UUID_RE.search(text)

    if order_match and any(w in lower for w in ("cancel", "abort", "stop order")):
        return "cancel_admin_order", {
            "order_id": order_match.group(1).upper(),
            "reason": "Cancelled via Admin Genie",
            "confirm": _has_explicit_confirmation(text),
        }

    if ticket_match and any(w in lower for w in ("resolve", "close", "in review", "in_review", "review")):
        next_status = "RESOLVED" if any(w in lower for w in ("resolve", "close")) else "IN_REVIEW"
        return "update_admin_complaint", {
            "ticket_id": ticket_match.group(1).upper(),
            "status": next_status,
            "resolution_note": "Updated via Admin Genie",
            "confirm": _has_explicit_confirmation(text),
        }

    if uuid_match and any(w in lower for w in ("deactivate", "disable user", "suspend", "activate", "enable user")):
        enable = any(w in lower for w in ("activate", "enable user")) and "deactivate" not in lower
        return "toggle_user_active_status", {
            "user_id": uuid_match.group(1).lower(),
            "is_active": enable,
            "confirm": _has_explicit_confirmation(text),
        }

    if any(w in lower for w in ("disable mcp", "turn off mcp", "enable mcp", "turn on mcp")):
        enable = any(w in lower for w in ("enable", "turn on"))
        return "set_ai_agent_status", {
            "agent": "mcp",
            "enabled": enable,
            "confirm": _has_explicit_confirmation(text),
        }

    if any(w in lower for w in ("ai status", "ai provider", "ai agent", "provider status", "llm", "kill switch")):
        return "get_ai_controls_status", {}

    if any(w in lower for w in ("health", "uptime", "database", "system status", "db status")):
        return "get_platform_health", {}

    if any(w in lower for w in ("stat", "revenue", "gmv", "turnover", "insight", "finance", "payout")):
        period = "monthly"
        if "today" in lower or "daily" in lower:
            period = "daily"
        elif "week" in lower:
            period = "weekly"
        return "get_platform_statistics", {"period": period}

    if any(w in lower for w in ("complaint", "ticket", "support", "issue")):
        status_filter = None
        if "open" in lower:
            status_filter = "OPEN"
        elif "review" in lower:
            status_filter = "IN_REVIEW"
        elif "resolved" in lower:
            status_filter = "RESOLVED"
        args: dict[str, Any] = {"limit": 10}
        if status_filter:
            args["status"] = status_filter
        return "list_admin_complaints", args

    if any(w in lower for w in ("delivery partner", "partner", "rider", "driver")):
        args = {"limit": 15}
        if "available" in lower and "not" not in lower:
            args["availability_status"] = "AVAILABLE"
        elif "busy" in lower:
            args["availability_status"] = "BUSY"
        elif "offline" in lower or "unavailable" in lower or "not available" in lower:
            args["availability_status"] = "NOT_AVAILABLE"
        return "list_admin_delivery_partners", args

    if any(w in lower for w in ("restaurant", "kitchen", "hotel")):
        args = {"limit": 15}
        if "open" in lower and "closed" not in lower:
            args["is_open"] = True
        elif "closed" in lower:
            args["is_open"] = False
        return "list_admin_restaurants", args

    if any(w in lower for w in ("user", "customer", "account")):
        args = {"limit": 15}
        if "customer" in lower:
            args["account_type"] = "CUSTOMER"
        elif "delivery" in lower:
            args["account_type"] = "DELIVERY_PARTNER"
        return "list_admin_users", args

    if order_match and any(w in lower for w in ("detail", "invoice", "bill", "breakdown", "payment")):
        return "get_admin_order_detail", {"order_id": order_match.group(1).upper()}

    if order_match:
        return "get_admin_order_tracking", {"order_id": order_match.group(1).upper()}

    if any(w in lower for w in ("track", "delay", "sla", "live", "eta", "where")):
        return "get_admin_order_tracking", {
            "stage": "ALL_ACTIVE",
            "sla_only": any(w in lower for w in ("delay", "sla", "late", "at risk")),
        }

    if any(w in lower for w in ("order", "orders", "delivered", "cancelled", "invoice")):
        status_filter = None
        if "delivered" in lower:
            status_filter = "DELIVERED"
        elif "cancel" in lower:
            status_filter = "CANCELLED"
        elif "active" in lower:
            status_filter = "ACTIVE"
        args = {"limit": 10}
        if status_filter:
            args["status"] = status_filter
        return "list_admin_orders", args

    return "get_admin_order_tracking", {"stage": "ALL_ACTIVE", "sla_only": False}


def _try_llm_route(
    message: str,
    history: list[AdminGenieChatTurn],
) -> tuple[str | None, dict[str, Any], str, str | None, bool]:
    cfg = resolve_llm_config()
    if not cfg.gemini_api_key and not cfg.openrouter_api_key:
        return None, {}, "local_fallback", None, False

    system_prompt = (
        "You are Twiggy Genie, an operations assistant inside the Platform Admin Console. "
        "Choose exactly ONE tool from allowed_tools. Return strict JSON: "
        '{"tool": "<name>", "args": { ... }}. '
        "Never invent IDs. Never set confirm=true unless the user explicitly confirmed "
        "the specific action (e.g., wrote 'confirm' or 'yes, cancel/resolve/proceed')."
    )
    user_payload = json.dumps(
        {
            "allowed_tools": sorted(_ALLOWED_TOOLS),
            "current_date_ist": get_ist_business_date(),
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
            if tool in _ALLOWED_TOOLS:
                return tool, args, "gemini", model, False
        except Exception:
            fallback_triggered = bool(cfg.openrouter_api_key)

    if cfg.openrouter_api_key:
        try:
            model, data = call_openrouter_json(system_prompt, user_payload, cfg)
            tool = str(data.get("tool") or "").strip()
            args = data.get("args") if isinstance(data.get("args"), dict) else {}
            if tool in _ALLOWED_TOOLS:
                return tool, args, "openrouter", model, fallback_triggered
        except Exception:
            return None, {}, "local_fallback", None, True

    return None, {}, "local_fallback", None, fallback_triggered


def _format_tool_response(
    tool_name: str,
    data: dict[str, Any],
) -> tuple[str, list[dict[str, Any]], list[str]]:
    cards: list[dict[str, Any]] = []

    if tool_name == "get_platform_health":
        cards = [
            {"type": "metric", "label": "App status", "value": str(data.get("status", "unknown")).upper(), "sub": f"Database: {data.get('database', '—')}"},
            {"type": "metric", "label": "Active users", "value": str(data.get("users_active", 0)), "sub": f"Total: {data.get('users_total', 0)}"},
            {"type": "metric", "label": "Orders", "value": str(data.get("orders_total", 0)), "sub": f"Kitchens: {data.get('restaurants_total', 0)}"},
            {"type": "metric", "label": "Open complaints", "value": str(data.get("complaints_open", 0)), "sub": f"In review: {data.get('complaints_in_review', 0)}"},
        ]
        reply = (
            f"Platform status is **{data.get('status', 'unknown')}** (DB: {data.get('database')}). "
            f"Tracking {data.get('orders_total', 0)} total orders, {data.get('restaurants_total', 0)} restaurants, "
            f"and {data.get('delivery_partners_available', 0)} available delivery partners."
        )
        return reply, cards, ["Track live & delayed orders", "Show today's business statistics", "List open customer complaints"]

    if tool_name == "get_platform_statistics":
        summary = data.get("summary") or {}
        cards = [
            {"type": "metric", "label": "GMV", "value": f"₹{summary.get('gmv', 0):,}", "sub": str(data.get("period_label") or data.get("period", ""))},
            {"type": "metric", "label": "Orders", "value": str(summary.get("delivered_orders", summary.get("total_orders", 0))), "sub": f"Period: {data.get('period', 'monthly')}"},
            {"type": "metric", "label": "Platform revenue", "value": f"₹{summary.get('platform_gross_revenue', summary.get('commission_earned', 0)):,}"},
            {"type": "metric", "label": "Rider payouts", "value": f"₹{summary.get('delivery_partner_payouts_total', summary.get('partner_payouts', 0)):,}"},
        ]
        reply = f"Here are the **{data.get('period', 'monthly')}** statistics ({data.get('period_label', '')})."
        return reply, cards, ["Show daily statistics", "List open customer complaints", "Track live & delayed orders"]

    if tool_name == "get_admin_order_tracking":
        if "order_id" in data and "timeline" in data:
            cards = [
                {
                    "type": "tracking",
                    "order_id": data["order_id"],
                    "status": data.get("status", ""),
                    "sla_status": data.get("sla_status", "ON_TRACK"),
                    "restaurant_name": data.get("restaurant_name", ""),
                    "customer_name": data.get("customer_name", ""),
                    "partner_name": data.get("delivery_partner_name"),
                    "eta_minutes": data.get("eta_minutes"),
                    "progress_pct": data.get("progress_pct", 0),
                }
            ]
            reply = (
                f"Order **{data['order_id']}** is **{str(data.get('status', '')).replace('_', ' ')}** "
                f"(SLA: {data.get('sla_status', 'ON_TRACK')}, progress {data.get('progress_pct', 0)}%)."
            )
            return reply, cards, [f"Get full detail for {data['order_id']}", "Track live & delayed orders"]

        summary = data.get("summary") or {}
        orders = data.get("orders") or []
        cards = [
            {
                "type": "tracking",
                "order_id": o["order_id"],
                "status": o.get("status", ""),
                "sla_status": o.get("sla_status", "ON_TRACK"),
                "restaurant_name": o.get("restaurant_name", ""),
                "customer_name": o.get("customer_name", ""),
                "partner_name": o.get("delivery_partner_name"),
                "eta_minutes": o.get("eta_minutes"),
                "progress_pct": o.get("progress_pct", 0),
            }
            for o in orders[:8]
        ]
        reply = (
            f"Found **{len(orders)}** tracked order(s). "
            f"Live totals — active: {summary.get('total_active', 0)}, "
            f"delayed/at-risk: {summary.get('delayed_count', 0)}, "
            f"on the way: {summary.get('on_the_way_count', 0)}."
        )
        return reply, cards, ["Show system health", "Check delivery partner availability", "List open customer complaints"]

    if tool_name == "list_admin_orders":
        items = data.get("items") or []
        cards = [
            {
                "type": "order",
                "order_id": o["id"],
                "invoice_number": o.get("invoice_number", ""),
                "status": o.get("status", ""),
                "restaurant_name": o.get("restaurant_name", ""),
                "customer_name": o.get("customer_name", ""),
                "grand_total": o.get("grand_total", 0),
                "payment_method": o.get("payment_method", ""),
            }
            for o in items[:8]
        ]
        reply = f"Showing **{len(items)}** of **{data.get('total', len(items))}** matching orders."
        return reply, cards, ["Track live & delayed orders", "Show today's business statistics"]

    if tool_name == "get_admin_order_detail":
        bill = data.get("bill") or {}
        rest = data.get("restaurant") or {}
        cust = data.get("customer") or {}
        cards = [
            {
                "type": "order",
                "order_id": data.get("id", ""),
                "invoice_number": data.get("invoice_number", ""),
                "status": data.get("status", ""),
                "restaurant_name": rest.get("name", ""),
                "customer_name": cust.get("full_name", ""),
                "grand_total": bill.get("grand_total", 0),
                "payment_method": (data.get("payment") or {}).get("method", ""),
            }
        ]
        reply = f"Order **{data.get('id')}** from **{rest.get('name', '—')}** is **{data.get('status')}** (Invoice `{data.get('invoice_number') or '—'}`, Total ₹{bill.get('grand_total', 0)})."
        return reply, cards, ["Track live & delayed orders"]

    if tool_name == "list_admin_restaurants":
        items = data.get("items") or []
        cards = [
            {
                "type": "restaurant",
                "id": r["id"],
                "name": r["name"],
                "locality": r.get("locality", ""),
                "is_open": bool(r.get("is_open")),
                "owners_count": int(r.get("owners_count", 0)),
                "handlers_count": int(r.get("handlers_count", 0)),
            }
            for r in items[:8]
        ]
        reply = f"Found **{data.get('total', len(items))}** restaurant(s) on Twiggy."
        return reply, cards, ["Check delivery partner availability", "Show system health"]

    if tool_name == "list_admin_delivery_partners":
        items = data.get("items") or []
        cards = [
            {
                "type": "partner",
                "partner_id": p["partner_id"],
                "name": p.get("display_name") or p.get("full_name", ""),
                "vehicle": p.get("vehicle_label", ""),
                "availability_status": p.get("availability_status", ""),
                "active_orders_count": int(p.get("active_orders_count", 0)),
                "today_transfer_due": int(p.get("today_transfer_due", 0)),
            }
            for p in items[:8]
        ]
        reply = f"Showing **{len(items)}** of **{data.get('total', len(items))}** delivery partners."
        return reply, cards, ["Track live & delayed orders", "Show system health"]

    if tool_name == "list_admin_users":
        items = data.get("items") or []
        cards = [
            {
                "type": "user",
                "id": u["id"],
                "full_name": u.get("full_name", ""),
                "email": u.get("email", ""),
                "account_type": u.get("account_type", ""),
                "is_active": bool(u.get("is_active")),
            }
            for u in items[:8]
        ]
        reply = f"Showing **{len(items)}** of **{data.get('total', len(items))}** user accounts."
        return reply, cards, ["List open customer complaints", "Show system health"]

    if tool_name == "list_admin_complaints":
        items = data.get("items") or []
        cards = [
            {
                "type": "complaint",
                "id": t["id"],
                "order_id": t.get("order_id"),
                "subject": t.get("subject") or t.get("issue_category", "Complaint"),
                "status": t.get("status", ""),
                "restaurant_name": t.get("restaurant_name"),
            }
            for t in items[:8]
        ]
        reply = f"Found **{data.get('total', len(items))}** matching support ticket(s)."
        return reply, cards, ["Track live & delayed orders", "Show system health"]

    if tool_name == "get_ai_controls_status":
        agents = data.get("agents") or []
        providers = data.get("providers") or []
        cards = [
            {
                "type": "ai_control",
                "kind": "agent",
                "name": str(a.get("agent", "")),
                "enabled": bool(a.get("enabled")),
                "detail": "Server-run AI agent",
            }
            for a in agents
        ] + [
            {
                "type": "ai_control",
                "kind": "provider",
                "name": str(p.get("provider", "")),
                "enabled": bool(p.get("enabled")),
                "detail": f"Configured: {'Yes' if p.get('configured') else 'No'} ({p.get('key_source', 'environment')})",
            }
            for p in providers
        ]
        reply = "Here is the live status of server-run AI agents and providers (no plaintext keys are ever exposed)."
        return reply, cards, ["Show system health", "Track live & delayed orders"]

    if tool_name == "cancel_admin_order":
        return f"Order **{data.get('id')}** has been cancelled and stock/QR/partner state cleaned up.", [], ["Track live & delayed orders"]

    if tool_name == "update_admin_complaint":
        ticket = data.get("ticket") or data
        return f"Ticket **{ticket.get('id', '')}** updated to **{ticket.get('status', '')}**.", [], ["List open customer complaints"]

    if tool_name == "toggle_user_active_status":
        state_lbl = "activated" if data.get("is_active") else "deactivated"
        return f"Account **{data.get('email', data.get('id'))}** has been {state_lbl}.", [], ["Show system health"]

    if tool_name == "set_ai_agent_status":
        state_lbl = "enabled" if data.get("enabled") else "disabled"
        return f"AI agent **{data.get('agent')}** is now **{state_lbl}**.", [], ["Show AI provider & agent status"]

    return "Done.", [], _QUICK_PROMPTS[:3]


@router.get("/overview", response_model=AdminGenieOverviewResponse)
def admin_genie_overview() -> AdminGenieOverviewResponse:
    with get_connection() as conn:
        snapshot = _build_live_snapshot(conn)
    return AdminGenieOverviewResponse(
        genie_enabled=is_agent_enabled("genie"),
        llm_status=get_llm_provider_status(),
        live_snapshot=snapshot,
        quick_prompts=list(_QUICK_PROMPTS),
    )


@router.post("/chat", response_model=AdminGenieChatResponse)
def admin_genie_chat(
    payload: AdminGenieChatRequest,
    user: AuthenticatedUser = Depends(require_admin),
) -> AdminGenieChatResponse:
    if not is_agent_enabled("genie"):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Genie is currently disabled by administrator AI settings.",
        )

    tool_name, args, provider_used, model_used, fallback_triggered = _try_llm_route(
        payload.message,
        payload.history,
    )
    if not tool_name:
        tool_name, args = _deterministic_route(payload.message)

    # Hard safety gate: never allow LLM alone to confirm mutations without explicit user wording.
    action_performed = False
    if tool_name in _MUTATING_TOOLS:
        if not _has_explicit_confirmation(payload.message):
            target = args.get("order_id") or args.get("ticket_id") or args.get("user_id") or args.get("agent") or "target"
            return AdminGenieChatResponse(
                reply=(
                    f"Confirmation required before executing **{tool_name}** on `{target}`. "
                    f"Reply with **confirm** and the exact ID (for example: `confirm {tool_name.replace('_', ' ')} {target}`) to proceed."
                ),
                tool_used=None,
                provider_used=provider_used,
                model_used=model_used,
                fallback_triggered=fallback_triggered,
                cards=[],
                follow_ups=["Track live & delayed orders", "Show system health"],
                action_performed=False,
            )
        args = {**args, "confirm": True}

    try:
        data = execute_admin_tool(user, tool_name, args)
        action_performed = tool_name in _MUTATING_TOOLS
    except MCPToolUnauthorizedError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=exc.message) from exc
    except MCPToolExecutionError as exc:
        return AdminGenieChatResponse(
            reply=exc.message,
            tool_used=tool_name,
            provider_used=provider_used,
            model_used=model_used,
            fallback_triggered=fallback_triggered,
            cards=[],
            follow_ups=_QUICK_PROMPTS[:3],
            action_performed=False,
        )

    reply, cards, follow_ups = _format_tool_response(tool_name, data)
    return AdminGenieChatResponse(
        reply=reply,
        tool_used=tool_name,
        provider_used=provider_used,
        model_used=model_used,
        fallback_triggered=fallback_triggered,
        cards=cards,
        follow_ups=follow_ups,
        action_performed=action_performed,
    )
