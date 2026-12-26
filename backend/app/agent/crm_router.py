"""Built-in Twiggy Genie AI Assistants for CRM Agents and CRM Managers.

Both roles get separate Genie endpoints reusing their respective MCP tool layers:
- `/api/crm/agent/genie/{overview,chat}` (`CRM_AGENT_TOOL_SPECS` / `execute_crm_agent_tool`)
- `/api/crm/manager/genie/{overview,chat}` (`CRM_MANAGER_TOOL_SPECS` / `execute_crm_manager_tool`)

Both honor the Platform Admin `genie` kill-switch (`503`) and require explicit confirmation
wording before invoking mutating tools with `confirm=True`.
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
from app.core.authorization import require_crm_agent, require_crm_manager
from app.core.security import AuthenticatedUser
from app.mcp.crm_tools import (
    CRM_AGENT_TOOL_SPECS,
    CRM_MANAGER_TOOL_SPECS,
    execute_crm_agent_tool,
    execute_crm_manager_tool,
)
from app.mcp.tools import MCPToolExecutionError, MCPToolUnauthorizedError
from app.modules.crm.service import get_crm_agent_overview, get_crm_manager_overview

router = APIRouter(tags=["crm-genie"])

_CONV_RE = re.compile(r"\b(CONV-[A-Z0-9-]+)\b", re.IGNORECASE)
_ORDER_RE = re.compile(r"\b(TWG-[A-Z0-9-]+)\b", re.IGNORECASE)
_CONFIRM_RE = re.compile(r"\b(confirm|confirmed|yes\s*,?\s*proceed|proceed|go ahead)\b", re.IGNORECASE)

_AGENT_QUICK_PROMPTS = [
    "Show my active support queue",
    "Track missing or cancelled orders",
    "List unassigned chats waiting for an agent",
    "Show conversation CONV-SEED-001",
]

_MANAGER_QUICK_PROMPTS = [
    "Show CRM team overview & workload",
    "List all escalated agent queries",
    "Find legal assistance for food safety",
    "Find legal counsel for delivery partner misconduct",
    "List active legal referrals",
    "List all Customer Relationship Agents",
]


class CrmGenieTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=1200)


class CrmGenieChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    history: list[CrmGenieTurn] = Field(default_factory=list, max_length=20)


class CrmGenieOverviewResponse(BaseModel):
    role: Literal["AGENT", "MANAGER"]
    genie_enabled: bool
    llm_status: dict[str, Any]
    live_snapshot: dict[str, Any]
    quick_prompts: list[str]


class CrmGenieChatResponse(BaseModel):
    reply: str
    tool_used: str | None = None
    provider_used: str
    model_used: str | None = None
    fallback_triggered: bool = False
    cards: list[dict[str, Any]] = Field(default_factory=list)
    follow_ups: list[str] = Field(default_factory=list)
    action_performed: bool = False


def _ensure_genie_enabled() -> None:
    if not is_agent_enabled("genie"):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Twiggy Genie is currently disabled by platform administrators.",
        )


def _agent_deterministic_route(message: str) -> tuple[str, dict[str, Any]]:
    lower = message.lower()
    conv_match = _CONV_RE.search(message)
    order_match = _ORDER_RE.search(message)
    confirmed = bool(_CONFIRM_RE.search(message))

    if conv_match and any(w in lower for w in ("resolve", "close")):
        return "resolve_support_conversation", {
            "conversation_id": conv_match.group(1).upper(),
            "note": "Resolved via Agent Genie.",
            "confirm": confirmed,
        }
    if conv_match and any(w in lower for w in ("escalate", "manager", "legal")):
        return "escalate_to_crm_manager", {
            "conversation_id": conv_match.group(1).upper(),
            "reason": message.strip()[:300],
            "priority": "URGENT" if "legal" in lower else "HIGH",
            "flag_legal_review": "legal" in lower,
            "confirm": confirmed,
        }
    if conv_match and "claim" in lower:
        return "claim_support_conversation", {"conversation_id": conv_match.group(1).upper()}
    if conv_match:
        return "get_support_conversation", {"conversation_id": conv_match.group(1).upper()}
    if order_match or any(w in lower for w in ("missing", "cancelled", "canceled", "track", "order")):
        args: dict[str, Any] = {}
        if order_match:
            args["order_id"] = order_match.group(1).upper()
        else:
            args["status"] = "MISSING_OR_CANCELLED"
        return "track_missing_or_cancelled_order", args
    if "unassigned" in lower or "waiting" in lower:
        return "list_agent_support_queue", {"scope": "unassigned"}
    if "mine" in lower or "my " in lower:
        return "list_agent_support_queue", {"scope": "mine"}
    return "list_agent_support_queue", {"scope": "all"}


def _manager_deterministic_route(message: str) -> tuple[str, dict[str, Any]]:
    lower = message.lower()
    conv_match = _CONV_RE.search(message)

    if any(w in lower for w in ("legal referral", "referrals", "legal case")):
        return "list_legal_referrals", {}
    if any(w in lower for w in ("legal", "counsel", "lawyer", "fssai", "harass", "fraud", "dispute", "misconduct")):
        cat = None
        if "food" in lower or "fssai" in lower or "safety" in lower:
            cat = "FOOD_SAFETY"
        elif "harass" in lower or "misconduct" in lower or "rude" in lower or "behaviour" in lower:
            cat = "HARASSMENT_OR_MISCONDUCT"
        elif "fraud" in lower or "theft" in lower or "scam" in lower:
            cat = "FRAUD_OR_THEFT"
        elif "consumer" in lower or "refund" in lower or "dispute" in lower:
            cat = "CONSUMER_DISPUTE"
        args: dict[str, Any] = {}
        if cat:
            args["category"] = cat
        return "find_legal_assistance_options", args
    if conv_match:
        return "get_crm_conversation_detail", {"conversation_id": conv_match.group(1).upper()}
    if any(w in lower for w in ("agent", "team", "staff", "roster")):
        return "list_crm_agents", {}
    if any(w in lower for w in ("escalat", "quer", "chat", "queue", "conversation")):
        args = {}
        if "escalat" in lower:
            args["status"] = "ESCALATED_MANAGER"
        elif "legal" in lower:
            args["legal_case_status"] = "REVIEWING"
        return "list_all_agent_queries", args
    return "get_crm_manager_overview", {}


def _try_llm_route(
    role: str,
    message: str,
    tool_names: list[str],
    default_tool: str,
    default_args: dict[str, Any],
) -> tuple[str, dict[str, Any], str, str | None, bool]:
    cfg = resolve_llm_config()
    sys_prompt = (
        f"You are Twiggy {role} Genie. Choose the single best tool from {tool_names}. "
        "Return strict JSON: {\"tool\": \"<name>\", \"arguments\": {...}}. "
        "Never set confirm=true unless the user explicitly wrote 'confirm' or 'proceed'."
    )
    user_prompt = f"Message: {message}\nSuggested fallback: {default_tool} {json.dumps(default_args)}"
    if cfg.gemini_api_key:
        try:
            data = call_gemini_json(sys_prompt, user_prompt, cfg)
            t = str(data.get("tool") or "")
            if t in tool_names:
                args = data.get("arguments") if isinstance(data.get("arguments"), dict) else {}
                return t, args, "gemini", cfg.gemini_model, False
        except Exception:
            pass
    if cfg.openrouter_api_key:
        try:
            data = call_openrouter_json(sys_prompt, user_prompt, cfg)
            t = str(data.get("tool") or "")
            if t in tool_names:
                args = data.get("arguments") if isinstance(data.get("arguments"), dict) else {}
                return t, args, "openrouter", cfg.openrouter_model, bool(cfg.gemini_api_key)
        except Exception:
            pass
    return default_tool, default_args, "deterministic", None, bool(cfg.gemini_api_key or cfg.openrouter_api_key)


def _summarize_result(tool: str, data: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
    cards: list[dict[str, Any]] = []
    if tool in ("list_agent_support_queue", "list_all_agent_queries"):
        rows = data.get("conversations") or data.get("queries") or []
        for r in rows[:5]:
            cards.append({
                "type": "conversation",
                "id": r.get("id"),
                "title": r.get("subject") or r.get("id"),
                "subtitle": f"{r.get('customer_name') or 'Customer'} · {r.get('status')}",
                "badge": r.get("priority") or "NORMAL",
            })
        return f"Found {len(rows)} support conversation(s).", cards
    if tool == "track_missing_or_cancelled_order":
        if "order_id" in data:
            cards.append({
                "type": "order",
                "id": data["order_id"],
                "title": f"{data['order_id']} · {data.get('restaurant_name')}",
                "subtitle": f"Status: {data.get('status')} · Partner: {data.get('delivery_partner_name') or 'Unassigned'}",
                "badge": data.get("status"),
            })
            return f"Order {data['order_id']} is currently {data.get('status')}.", cards
        rows = data.get("orders") or []
        for r in rows[:5]:
            cards.append({
                "type": "order",
                "id": r.get("order_id"),
                "title": f"{r.get('order_id')} · {r.get('restaurant_name')}",
                "subtitle": f"{r.get('status')} · ₹{r.get('grand_total')}",
                "badge": "FLAGGED" if r.get("is_missing_or_cancelled") else r.get("status"),
            })
        return f"Found {len(rows)} missing, cancelled, or awaiting-partner order(s).", cards
    if tool == "find_legal_assistance_options":
        opts = data.get("options") or []
        for o in opts[:4]:
            cards.append({
                "type": "legal",
                "id": o.get("id"),
                "title": o.get("firm_name"),
                "subtitle": f"{o.get('specialty')} · {o.get('contact_email')}",
                "badge": o.get("sla_response"),
            })
        return f"Found {len(opts)} matching legal counsel option(s).", cards
    if tool == "list_crm_agents":
        agents = data.get("agents") or []
        for a in agents[:6]:
            cards.append({
                "type": "agent",
                "id": a.get("id"),
                "title": a.get("full_name"),
                "subtitle": f"{a.get('active_queries_count')} active · {a.get('resolved_queries_count')} resolved",
                "badge": "ACTIVE" if a.get("is_active") else "INACTIVE",
            })
        return f"There are {len(agents)} Customer Relationship Agent account(s).", cards
    if tool == "get_crm_manager_overview":
        return (
            f"Overview: {data.get('active_agents')}/{data.get('total_agents')} agents active, "
            f"{data.get('waiting_agent_chats')} waiting, {data.get('agent_active_chats')} agent-active, "
            f"{data.get('escalated_manager_chats')} escalated to manager, "
            f"{data.get('active_legal_referrals')} active legal referrals.",
            [
                {"type": "metric", "title": "Escalated to Manager", "subtitle": str(data.get("escalated_manager_chats", 0)), "badge": "CRM"},
                {"type": "metric", "title": "Active Legal Referrals", "subtitle": str(data.get("active_legal_referrals", 0)), "badge": "LEGAL"},
            ],
        )
    if tool == "list_legal_referrals":
        refs = data.get("referrals") or []
        for r in refs[:5]:
            cards.append({
                "type": "legal",
                "id": r.get("id"),
                "title": f"{r.get('id')} · {r.get('category')}",
                "subtitle": r.get("counsel_firm") or "Counsel pending",
                "badge": r.get("status"),
            })
        return f"Found {len(refs)} legal referral(s).", cards
    return f"Executed `{tool}` successfully.", cards


@router.get("/crm/agent/genie/overview", response_model=CrmGenieOverviewResponse)
def agent_genie_overview(
    user: AuthenticatedUser = Depends(require_crm_agent(allow_manager=False)),
) -> CrmGenieOverviewResponse:
    return CrmGenieOverviewResponse(
        role="AGENT",
        genie_enabled=is_agent_enabled("genie"),
        llm_status=get_llm_provider_status(),
        live_snapshot=get_crm_agent_overview(str(user.id)).model_dump(),
        quick_prompts=_AGENT_QUICK_PROMPTS,
    )


@router.post("/crm/agent/genie/chat", response_model=CrmGenieChatResponse)
def agent_genie_chat(
    payload: CrmGenieChatRequest,
    user: AuthenticatedUser = Depends(require_crm_agent(allow_manager=False)),
) -> CrmGenieChatResponse:
    _ensure_genie_enabled()
    def_tool, def_args = _agent_deterministic_route(payload.message)
    tool_names = [s.name for s in CRM_AGENT_TOOL_SPECS]
    tool, args, provider, model, fallback = _try_llm_route(
        "Customer Relationship Agent", payload.message, tool_names, def_tool, def_args
    )
    if not _CONFIRM_RE.search(payload.message):
        args.pop("confirm", None)
    try:
        result = execute_crm_agent_tool(user, tool, args)
        reply, cards = _summarize_result(tool, result)
        action_done = tool in ("claim_support_conversation", "reply_to_support_conversation", "register_formal_behaviour_complaint", "escalate_to_crm_manager", "resolve_support_conversation")
    except (MCPToolExecutionError, MCPToolUnauthorizedError) as exc:
        reply = exc.message
        cards = []
        action_done = False
    return CrmGenieChatResponse(
        reply=reply,
        tool_used=tool,
        provider_used=provider,
        model_used=model,
        fallback_triggered=fallback,
        cards=cards,
        follow_ups=_AGENT_QUICK_PROMPTS[:3],
        action_performed=action_done,
    )


@router.get("/crm/manager/genie/overview", response_model=CrmGenieOverviewResponse)
def manager_genie_overview(
    _user: AuthenticatedUser = Depends(require_crm_manager()),
) -> CrmGenieOverviewResponse:
    return CrmGenieOverviewResponse(
        role="MANAGER",
        genie_enabled=is_agent_enabled("genie"),
        llm_status=get_llm_provider_status(),
        live_snapshot=get_crm_manager_overview().model_dump(exclude={"agents"}),
        quick_prompts=_MANAGER_QUICK_PROMPTS,
    )


@router.post("/crm/manager/genie/chat", response_model=CrmGenieChatResponse)
def manager_genie_chat(
    payload: CrmGenieChatRequest,
    user: AuthenticatedUser = Depends(require_crm_manager()),
) -> CrmGenieChatResponse:
    _ensure_genie_enabled()
    def_tool, def_args = _manager_deterministic_route(payload.message)
    tool_names = [s.name for s in CRM_MANAGER_TOOL_SPECS]
    tool, args, provider, model, fallback = _try_llm_route(
        "Customer Relationship Manager", payload.message, tool_names, def_tool, def_args
    )
    if not _CONFIRM_RE.search(payload.message):
        args.pop("confirm", None)
    try:
        result = execute_crm_manager_tool(user, tool, args)
        reply, cards = _summarize_result(tool, result)
        action_done = tool in ("create_crm_agent", "toggle_crm_agent_status", "reassign_agent_query", "create_legal_assistance_referral")
    except (MCPToolExecutionError, MCPToolUnauthorizedError) as exc:
        reply = exc.message
        cards = []
        action_done = False
    return CrmGenieChatResponse(
        reply=reply,
        tool_used=tool,
        provider_used=provider,
        model_used=model,
        fallback_triggered=fallback,
        cards=cards,
        follow_ups=_MANAGER_QUICK_PROMPTS[:3],
        action_performed=action_done,
    )
