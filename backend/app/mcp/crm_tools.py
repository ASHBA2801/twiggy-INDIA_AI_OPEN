"""Separate MCP tool specs and executors for CRM Agents (8 tools) and CRM Managers (10 tools).

All mutating operations require explicit `confirm=true`. Role checks are re-enforced on every call.
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from app.core.permissions import AccountType
from app.core.security import AuthenticatedUser
from app.mcp.tools import MCPToolExecutionError, MCPToolSpec, MCPToolUnauthorizedError
from app.modules.crm.service import (
    claim_conversation,
    create_crm_agent_account,
    create_legal_referral,
    escalate_conversation_to_manager,
    get_crm_conversation_detail,
    get_crm_manager_overview,
    get_order_tracking_detail_for_crm,
    list_all_queries_for_manager,
    list_crm_agents,
    list_crm_conversations_for_agent,
    list_legal_directory,
    list_legal_referrals,
    post_staff_conversation_message,
    reassign_conversation,
    register_formal_complaint_by_agent,
    resolve_conversation,
    search_orders_for_crm,
    update_crm_agent_account,
)

CRM_AGENT_TOOL_SPECS: tuple[MCPToolSpec, ...] = (
    MCPToolSpec(
        name="list_agent_support_queue",
        description="List escalated customer support conversations (mine, unassigned, or all).",
        input_schema={
            "type": "object",
            "properties": {
                "scope": {"type": "string", "enum": ["mine", "unassigned", "all"], "default": "all"},
                "status": {"type": "string"},
                "q": {"type": "string"},
            },
        },
        read_only=True,
    ),
    MCPToolSpec(
        name="get_support_conversation",
        description="Fetch a full support conversation thread including internal agent notes.",
        input_schema={
            "type": "object",
            "properties": {"conversation_id": {"type": "string"}},
            "required": ["conversation_id"],
        },
        read_only=True,
    ),
    MCPToolSpec(
        name="claim_support_conversation",
        description="Claim an unassigned or active support conversation for this agent.",
        input_schema={
            "type": "object",
            "properties": {"conversation_id": {"type": "string"}},
            "required": ["conversation_id"],
        },
    ),
    MCPToolSpec(
        name="reply_to_support_conversation",
        description="Send a customer-visible reply or internal note on a support conversation.",
        input_schema={
            "type": "object",
            "properties": {
                "conversation_id": {"type": "string"},
                "content": {"type": "string"},
                "is_internal": {"type": "boolean", "default": False},
            },
            "required": ["conversation_id", "content"],
        },
    ),
    MCPToolSpec(
        name="track_missing_or_cancelled_order",
        description="Track a specific order ID or list missing/cancelled/active orders for investigation.",
        input_schema={
            "type": "object",
            "properties": {
                "order_id": {"type": "string"},
                "status": {"type": "string"},
                "q": {"type": "string"},
            },
        },
        read_only=True,
    ),
    MCPToolSpec(
        name="register_formal_behaviour_complaint",
        description="Register a formal complaint about a restaurant or delivery partner's behaviour, missing order, or cancellation. Requires confirm=true.",
        input_schema={
            "type": "object",
            "properties": {
                "conversation_id": {"type": "string"},
                "order_id": {"type": "string"},
                "customer_user_id": {"type": "string"},
                "target_type": {"type": "string", "enum": ["ORDER", "RESTAURANT", "DELIVERY_PARTNER"], "default": "DELIVERY_PARTNER"},
                "issue_category": {
                    "type": "string",
                    "enum": ["RESTAURANT_BEHAVIOUR", "DELIVERY_PARTNER_BEHAVIOUR", "MISSING_ORDER", "CANCELLED_ORDER", "FOOD_QUALITY", "LATE_DELIVERY", "OTHER"],
                },
                "requested_resolution": {
                    "type": "string",
                    "enum": ["REFUND", "REPLACEMENT", "QUALITY_AUDIT", "FORMAL_WARNING", "LEGAL_REVIEW"],
                    "default": "FORMAL_WARNING",
                },
                "subject": {"type": "string"},
                "description": {"type": "string"},
                "confirm": {"type": "boolean", "default": False},
            },
            "required": ["issue_category", "description", "confirm"],
        },
    ),
    MCPToolSpec(
        name="escalate_to_crm_manager",
        description="Escalate a support conversation to the Customer Relationship Manager (optionally flagging for legal review). Requires confirm=true.",
        input_schema={
            "type": "object",
            "properties": {
                "conversation_id": {"type": "string"},
                "reason": {"type": "string"},
                "priority": {"type": "string", "enum": ["LOW", "NORMAL", "HIGH", "URGENT"], "default": "HIGH"},
                "flag_legal_review": {"type": "boolean", "default": False},
                "confirm": {"type": "boolean", "default": False},
            },
            "required": ["conversation_id", "reason", "confirm"],
        },
    ),
    MCPToolSpec(
        name="resolve_support_conversation",
        description="Resolve a support conversation with a closing summary. Requires confirm=true.",
        input_schema={
            "type": "object",
            "properties": {
                "conversation_id": {"type": "string"},
                "note": {"type": "string"},
                "confirm": {"type": "boolean", "default": False},
            },
            "required": ["conversation_id", "confirm"],
        },
    ),
)

CRM_MANAGER_TOOL_SPECS: tuple[MCPToolSpec, ...] = (
    MCPToolSpec(
        name="get_crm_manager_overview",
        description="Get CRM team overview, chat volume by stage, open formal complaints, active legal referrals, and agent workload.",
        input_schema={"type": "object", "properties": {}},
        read_only=True,
    ),
    MCPToolSpec(
        name="list_all_agent_queries",
        description="List and filter support queries across all Customer Relationship Agents.",
        input_schema={
            "type": "object",
            "properties": {
                "agent_id": {"type": "string"},
                "status": {"type": "string"},
                "priority": {"type": "string"},
                "legal_case_status": {"type": "string"},
                "q": {"type": "string"},
            },
        },
        read_only=True,
    ),
    MCPToolSpec(
        name="get_crm_conversation_detail",
        description="Inspect a full support conversation including internal notes and escalation metadata.",
        input_schema={
            "type": "object",
            "properties": {"conversation_id": {"type": "string"}},
            "required": ["conversation_id"],
        },
        read_only=True,
    ),
    MCPToolSpec(
        name="list_crm_agents",
        description="List all Customer Relationship Agents with active/resolved workload and formal complaint counts.",
        input_schema={"type": "object", "properties": {}},
        read_only=True,
    ),
    MCPToolSpec(
        name="create_crm_agent",
        description="Create a new Customer Relationship Agent account (no customer portal). Requires confirm=true.",
        input_schema={
            "type": "object",
            "properties": {
                "full_name": {"type": "string"},
                "email": {"type": "string"},
                "phone": {"type": "string"},
                "temporary_password": {"type": "string"},
                "confirm": {"type": "boolean", "default": False},
            },
            "required": ["full_name", "email", "confirm"],
        },
    ),
    MCPToolSpec(
        name="toggle_crm_agent_status",
        description="Activate or deactivate a Customer Relationship Agent. Requires confirm=true.",
        input_schema={
            "type": "object",
            "properties": {
                "agent_user_id": {"type": "string"},
                "is_active": {"type": "boolean"},
                "confirm": {"type": "boolean", "default": False},
            },
            "required": ["agent_user_id", "is_active", "confirm"],
        },
    ),
    MCPToolSpec(
        name="reassign_agent_query",
        description="Reassign a customer support query to a different agent or back to the unassigned queue. Requires confirm=true.",
        input_schema={
            "type": "object",
            "properties": {
                "conversation_id": {"type": "string"},
                "agent_user_id": {"type": "string"},
                "note": {"type": "string"},
                "confirm": {"type": "boolean", "default": False},
            },
            "required": ["conversation_id", "confirm"],
        },
    ),
    MCPToolSpec(
        name="find_legal_assistance_options",
        description="Search Twiggy's legal counsel directory and statutory guidance by category or keyword.",
        input_schema={
            "type": "object",
            "properties": {
                "category": {
                    "type": "string",
                    "enum": ["FOOD_SAFETY", "HARASSMENT_OR_MISCONDUCT", "FRAUD_OR_THEFT", "CONSUMER_DISPUTE", "REGULATORY_FSSAI", "OTHER"],
                },
                "q": {"type": "string"},
            },
        },
        read_only=True,
    ),
    MCPToolSpec(
        name="create_legal_assistance_referral",
        description="Create a legal assistance referral and escalate a conversation to legal review. Requires confirm=true.",
        input_schema={
            "type": "object",
            "properties": {
                "conversation_id": {"type": "string"},
                "ticket_id": {"type": "string"},
                "order_id": {"type": "string"},
                "category": {
                    "type": "string",
                    "enum": ["FOOD_SAFETY", "HARASSMENT_OR_MISCONDUCT", "FRAUD_OR_THEFT", "CONSUMER_DISPUTE", "REGULATORY_FSSAI", "OTHER"],
                },
                "severity": {"type": "string", "enum": ["MEDIUM", "HIGH", "CRITICAL"], "default": "HIGH"},
                "counsel_firm": {"type": "string"},
                "summary": {"type": "string"},
                "evidence_notes": {"type": "string"},
                "confirm": {"type": "boolean", "default": False},
            },
            "required": ["category", "summary", "confirm"],
        },
    ),
    MCPToolSpec(
        name="list_legal_referrals",
        description="List all legal assistance referrals created by Customer Relationship Managers.",
        input_schema={"type": "object", "properties": {}},
        read_only=True,
    ),
)


def _require_confirm(args: dict[str, Any], action: str) -> None:
    if args.get("confirm") is not True:
        raise MCPToolExecutionError(
            f"Confirmation required: call {action} with confirm=true after confirming with the user.",
            code="CONFIRMATION_REQUIRED",
        )


def _handle_http_exc(exc: HTTPException) -> MCPToolExecutionError:
    return MCPToolExecutionError(str(exc.detail), code=f"HTTP_{exc.status_code}")


def execute_crm_agent_tool(user: AuthenticatedUser, name: str, args: dict[str, Any]) -> dict[str, Any]:
    if not user.is_active or user.account_type not in (
        AccountType.CUSTOMER_RELATIONSHIP_AGENT,
        AccountType.CUSTOMER_RELATIONSHIP_MANAGER,
    ):
        raise MCPToolUnauthorizedError("Customer Relationship Agent access required.")

    try:
        if name == "list_agent_support_queue":
            items = list_crm_conversations_for_agent(
                str(user.id),
                scope=str(args.get("scope") or "all"),
                status_filter=args.get("status"),
                q=str(args.get("q") or ""),
            )
            return {"count": len(items), "conversations": [i.model_dump() for i in items]}

        if name == "get_support_conversation":
            conv = get_crm_conversation_detail(str(args.get("conversation_id") or ""))
            return conv.model_dump()

        if name == "claim_support_conversation":
            conv = claim_conversation(str(user.id), str(args.get("conversation_id") or ""))
            return conv.model_dump()

        if name == "reply_to_support_conversation":
            sender = (
                "MANAGER"
                if user.account_type == AccountType.CUSTOMER_RELATIONSHIP_MANAGER
                else "AGENT"
            )
            conv = post_staff_conversation_message(
                str(user.id),
                str(args.get("conversation_id") or ""),
                str(args.get("content") or ""),
                sender_type=sender,
                is_internal=bool(args.get("is_internal", False)),
            )
            return conv.model_dump()

        if name == "track_missing_or_cancelled_order":
            oid = str(args.get("order_id") or "").strip()
            if oid:
                return get_order_tracking_detail_for_crm(oid).model_dump()
            items = search_orders_for_crm(
                q=str(args.get("q") or ""),
                status_filter=args.get("status") or "MISSING_OR_CANCELLED",
                limit=20,
            )
            return {"count": len(items), "orders": [i.model_dump() for i in items]}

        if name == "register_formal_behaviour_complaint":
            _require_confirm(args, name)
            actor = (
                "MANAGER"
                if user.account_type == AccountType.CUSTOMER_RELATIONSHIP_MANAGER
                else "AGENT"
            )
            ticket = register_formal_complaint_by_agent(
                str(user.id),
                conversation_id=args.get("conversation_id"),
                order_id=args.get("order_id"),
                customer_user_id=args.get("customer_user_id"),
                target_type=str(args.get("target_type") or "DELIVERY_PARTNER"),
                issue_category=str(args.get("issue_category") or "OTHER"),
                requested_resolution=str(args.get("requested_resolution") or "FORMAL_WARNING"),
                subject=str(args.get("subject") or ""),
                description=str(args.get("description") or ""),
                actor_type=actor,
            )
            return ticket.model_dump()

        if name == "escalate_to_crm_manager":
            _require_confirm(args, name)
            conv = escalate_conversation_to_manager(
                str(user.id),
                str(args.get("conversation_id") or ""),
                reason=str(args.get("reason") or "Escalated for manager review."),
                priority=str(args.get("priority") or "HIGH"),
                flag_legal_review=bool(args.get("flag_legal_review", False)),
            )
            return conv.model_dump()

        if name == "resolve_support_conversation":
            _require_confirm(args, name)
            sender = (
                "MANAGER"
                if user.account_type == AccountType.CUSTOMER_RELATIONSHIP_MANAGER
                else "AGENT"
            )
            conv = resolve_conversation(
                str(user.id),
                str(args.get("conversation_id") or ""),
                note=str(args.get("note") or ""),
                sender_type=sender,
            )
            return conv.model_dump()

        raise MCPToolExecutionError(f"Unknown CRM agent tool '{name}'.", code="UNKNOWN_TOOL")
    except HTTPException as exc:
        raise _handle_http_exc(exc) from exc


def execute_crm_manager_tool(user: AuthenticatedUser, name: str, args: dict[str, Any]) -> dict[str, Any]:
    if not user.is_active or user.account_type != AccountType.CUSTOMER_RELATIONSHIP_MANAGER:
        raise MCPToolUnauthorizedError("Customer Relationship Manager access required.")

    try:
        if name == "get_crm_manager_overview":
            return get_crm_manager_overview().model_dump()

        if name == "list_all_agent_queries":
            items = list_all_queries_for_manager(
                agent_id=args.get("agent_id"),
                status_filter=args.get("status"),
                priority=args.get("priority"),
                legal_case_status=args.get("legal_case_status"),
                q=str(args.get("q") or ""),
            )
            return {"count": len(items), "queries": [i.model_dump() for i in items]}

        if name == "get_crm_conversation_detail":
            return get_crm_conversation_detail(str(args.get("conversation_id") or "")).model_dump()

        if name == "list_crm_agents":
            agents = list_crm_agents()
            return {"count": len(agents), "agents": [a.model_dump() for a in agents]}

        if name == "create_crm_agent":
            _require_confirm(args, name)
            agent, temp_pw = create_crm_agent_account(
                full_name=str(args.get("full_name") or ""),
                email=str(args.get("email") or ""),
                phone=str(args.get("phone") or ""),
                temporary_password=args.get("temporary_password"),
            )
            return {"agent": agent.model_dump(), "temporary_password": temp_pw}

        if name == "toggle_crm_agent_status":
            _require_confirm(args, name)
            agent = update_crm_agent_account(
                str(args.get("agent_user_id") or ""),
                is_active=bool(args.get("is_active")),
            )
            return agent.model_dump()

        if name == "reassign_agent_query":
            _require_confirm(args, name)
            conv = reassign_conversation(
                str(user.id),
                str(args.get("conversation_id") or ""),
                agent_user_id=args.get("agent_user_id"),
                note=str(args.get("note") or ""),
            )
            return conv.model_dump()

        if name == "find_legal_assistance_options":
            options = list_legal_directory(
                category=args.get("category"),
                q=str(args.get("q") or ""),
            )
            return {"count": len(options), "options": [o.model_dump() for o in options]}

        if name == "create_legal_assistance_referral":
            _require_confirm(args, name)
            ref = create_legal_referral(
                str(user.id),
                conversation_id=args.get("conversation_id"),
                ticket_id=args.get("ticket_id"),
                order_id=args.get("order_id"),
                category=str(args.get("category") or "OTHER"),
                severity=str(args.get("severity") or "HIGH"),
                counsel_firm=str(args.get("counsel_firm") or ""),
                summary=str(args.get("summary") or ""),
                evidence_notes=str(args.get("evidence_notes") or ""),
            )
            return ref.model_dump()

        if name == "list_legal_referrals":
            refs = list_legal_referrals()
            return {"count": len(refs), "referrals": [r.model_dump() for r in refs]}

        raise MCPToolExecutionError(f"Unknown CRM manager tool '{name}'.", code="UNKNOWN_TOOL")
    except HTTPException as exc:
        raise _handle_http_exc(exc) from exc
