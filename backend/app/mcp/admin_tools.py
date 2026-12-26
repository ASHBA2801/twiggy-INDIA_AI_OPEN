"""Admin-scoped MCP tool definitions and executor backed by platform admin handlers.

Every invocation re-verifies that the authenticated user is active and still present
in `TWIGGY_ADMIN_USER_IDS`. Mutating tools require an explicit `confirm: true` flag.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import HTTPException

from app.core.ai_runtime import (
    AIControlUnavailable,
    key_management_available,
    list_agent_statuses,
    list_provider_statuses,
    set_agent_enabled,
)
from app.core.permissions import AccountType
from app.core.security import AuthenticatedUser
from app.mcp.tools import MCPToolExecutionError, MCPToolSpec, MCPToolUnauthorizedError
from app.modules.admin.authorization import is_admin_user_id
from app.modules.admin.finance import get_admin_business_statistics
from app.modules.admin.orders import (
    cancel_admin_order,
    get_admin_order_detail,
    get_admin_order_tracking_detail,
    list_admin_order_tracking,
    list_admin_orders,
)
from app.modules.admin.router import (
    get_admin_health,
    list_admin_complaints,
    list_admin_delivery_partners,
    list_admin_restaurants,
    list_admin_users,
    update_admin_complaint,
    update_admin_user,
)
from app.modules.admin.schemas import CancelAdminOrder, UpdateAdminComplaint, UpdateAdminUser

ADMIN_TOOL_SPECS: tuple[MCPToolSpec, ...] = (
    MCPToolSpec(
        name="get_platform_health",
        description="Get platform health, database connectivity, uptime, and aggregate counts for users, restaurants, delivery partners, orders, reviews, and complaints.",
        input_schema={"type": "object", "properties": {}, "additionalProperties": False},
        read_only=True,
    ),
    MCPToolSpec(
        name="get_platform_statistics",
        description="Get platform business statistics including GMV, revenue, payouts, payment mix, and timeline for daily, weekly, or monthly period (IST).",
        input_schema={
            "type": "object",
            "properties": {
                "period": {"type": "string", "enum": ["daily", "weekly", "monthly"]},
            },
            "additionalProperties": False,
        },
        read_only=True,
    ),
    MCPToolSpec(
        name="list_admin_orders",
        description="List and filter platform orders by search text (ID, invoice, txn, customer, restaurant, handler, rider), status, or payment method.",
        input_schema={
            "type": "object",
            "properties": {
                "q": {"type": "string", "maxLength": 120},
                "status": {
                    "type": "string",
                    "enum": [
                        "ACTIVE",
                        "CONFIRMED",
                        "PREPARING",
                        "PACKED",
                        "ORDER_READY",
                        "PICKED_UP",
                        "ON_THE_WAY",
                        "DELIVERED",
                        "CANCELLED",
                    ],
                },
                "payment_method": {"type": "string", "enum": ["UPI", "CARD", "COD"]},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
                "offset": {"type": "integer", "minimum": 0, "maximum": 10000},
            },
            "additionalProperties": False,
        },
        read_only=True,
    ),
    MCPToolSpec(
        name="get_admin_order_tracking",
        description="Track live orders across the platform with SLA status, ETA, route coordinates, and stage timeline. Pass order_id for a single order or filters for the live board.",
        input_schema={
            "type": "object",
            "properties": {
                "order_id": {"type": "string", "minLength": 1, "maxLength": 120},
                "q": {"type": "string", "maxLength": 120},
                "stage": {
                    "type": "string",
                    "enum": [
                        "ALL_ACTIVE",
                        "ALL",
                        "CONFIRMED",
                        "PREPARING",
                        "PACKED",
                        "ORDER_READY",
                        "PICKED_UP",
                        "ON_THE_WAY",
                        "DELIVERED",
                        "CANCELLED",
                    ],
                },
                "sla_only": {"type": "boolean"},
                "include_completed": {"type": "boolean"},
            },
            "additionalProperties": False,
        },
        read_only=True,
    ),
    MCPToolSpec(
        name="get_admin_order_detail",
        description="Get full stakeholder, timing, itemized bill, invoice, payment reference, settlement, review, and complaint details for one order.",
        input_schema={
            "type": "object",
            "properties": {
                "order_id": {"type": "string", "minLength": 1, "maxLength": 120},
            },
            "required": ["order_id"],
            "additionalProperties": False,
        },
        read_only=True,
    ),
    MCPToolSpec(
        name="cancel_admin_order",
        description="Cancel an active order, restoring reserved stock, releasing the QR key, freeing idle rider, and rebalancing waitlist. Requires confirm=true.",
        input_schema={
            "type": "object",
            "properties": {
                "order_id": {"type": "string", "minLength": 1, "maxLength": 120},
                "reason": {"type": "string", "maxLength": 300},
                "confirm": {"type": "boolean"},
            },
            "required": ["order_id", "confirm"],
            "additionalProperties": False,
        },
    ),
    MCPToolSpec(
        name="list_admin_restaurants",
        description="List platform restaurants with owner/handler counts, ratings, locality, and open/closed status.",
        input_schema={
            "type": "object",
            "properties": {
                "q": {"type": "string", "maxLength": 120},
                "is_open": {"type": "boolean"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
            },
            "additionalProperties": False,
        },
        read_only=True,
    ),
    MCPToolSpec(
        name="list_admin_delivery_partners",
        description="List delivery partners with availability status, active orders, completed deliveries, and EOD/month transfer amounts.",
        input_schema={
            "type": "object",
            "properties": {
                "q": {"type": "string", "maxLength": 120},
                "availability_status": {
                    "type": "string",
                    "enum": ["AVAILABLE", "BUSY", "NOT_AVAILABLE"],
                },
                "is_active": {"type": "boolean"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
            },
            "additionalProperties": False,
        },
        read_only=True,
    ),
    MCPToolSpec(
        name="list_admin_users",
        description="List platform user accounts across CUSTOMER, RESTAURANT, and DELIVERY_PARTNER roles.",
        input_schema={
            "type": "object",
            "properties": {
                "q": {"type": "string", "maxLength": 120},
                "account_type": {
                    "type": "string",
                    "enum": ["CUSTOMER", "RESTAURANT", "DELIVERY_PARTNER"],
                },
                "is_active": {"type": "boolean"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
            },
            "additionalProperties": False,
        },
        read_only=True,
    ),
    MCPToolSpec(
        name="toggle_user_active_status",
        description="Activate or deactivate a non-admin user account (syncs delivery partner directory status). Requires confirm=true.",
        input_schema={
            "type": "object",
            "properties": {
                "user_id": {"type": "string", "minLength": 1, "maxLength": 120},
                "is_active": {"type": "boolean"},
                "confirm": {"type": "boolean"},
            },
            "required": ["user_id", "is_active", "confirm"],
            "additionalProperties": False,
        },
    ),
    MCPToolSpec(
        name="list_admin_complaints",
        description="List customer support complaints and tickets across the platform.",
        input_schema={
            "type": "object",
            "properties": {
                "q": {"type": "string", "maxLength": 120},
                "status": {"type": "string", "enum": ["OPEN", "IN_REVIEW", "RESOLVED"]},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
            },
            "additionalProperties": False,
        },
        read_only=True,
    ),
    MCPToolSpec(
        name="update_admin_complaint",
        description="Move a customer complaint ticket to IN_REVIEW or RESOLVED with an optional resolution note (adds a customer-visible SYSTEM event). Requires confirm=true.",
        input_schema={
            "type": "object",
            "properties": {
                "ticket_id": {"type": "string", "minLength": 1, "maxLength": 120},
                "status": {"type": "string", "enum": ["IN_REVIEW", "RESOLVED"]},
                "resolution_note": {"type": "string", "maxLength": 500},
                "confirm": {"type": "boolean"},
            },
            "required": ["ticket_id", "status", "confirm"],
            "additionalProperties": False,
        },
    ),
    MCPToolSpec(
        name="get_ai_controls_status",
        description="Get enablement and configuration status (never plaintext API keys) for server-run AI agents and providers.",
        input_schema={"type": "object", "properties": {}, "additionalProperties": False},
        read_only=True,
    ),
    MCPToolSpec(
        name="set_ai_agent_status",
        description="Enable or disable a server-run AI agent ('genie' or 'mcp'). Requires confirm=true.",
        input_schema={
            "type": "object",
            "properties": {
                "agent": {"type": "string", "enum": ["genie", "mcp"]},
                "enabled": {"type": "boolean"},
                "confirm": {"type": "boolean"},
            },
            "required": ["agent", "enabled", "confirm"],
            "additionalProperties": False,
        },
    ),
)

_SPEC_BY_NAME = {spec.name: spec for spec in ADMIN_TOOL_SPECS}


def _validate_args(spec: MCPToolSpec, arguments: dict[str, Any] | None) -> dict[str, Any]:
    if arguments is not None and not isinstance(arguments, dict):
        raise MCPToolExecutionError("Arguments must be an object.")
    args = arguments or {}
    properties = spec.input_schema.get("properties", {})
    extra = set(args) - set(properties)
    if extra:
        raise MCPToolExecutionError(f"Unexpected tool arguments: {', '.join(sorted(extra))}.")
    for req in spec.input_schema.get("required", []):
        if req not in args:
            raise MCPToolExecutionError(f"Missing required argument '{req}'.")
        prop = properties[req]
        if prop["type"] == "string" and (not isinstance(args[req], str) or not args[req].strip()):
            raise MCPToolExecutionError(f"{req} must be a non-empty string.")
    for key, value in args.items():
        prop = properties[key]
        ptype = prop["type"]
        if ptype == "boolean":
            if not isinstance(value, bool):
                raise MCPToolExecutionError(f"Invalid boolean for '{key}'.")
        elif ptype == "integer":
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or value < prop.get("minimum", value)
                or value > prop.get("maximum", value)
            ):
                raise MCPToolExecutionError(f"Invalid integer for '{key}'.")
        elif ptype == "string":
            if not isinstance(value, str):
                raise MCPToolExecutionError(f"Invalid string for '{key}'.")
            if "enum" in prop and value not in prop["enum"]:
                raise MCPToolExecutionError(f"Invalid value '{value}' for '{key}'.")
            if len(value) < prop.get("minLength", 0) or len(value) > prop.get("maxLength", 10000):
                raise MCPToolExecutionError(f"Invalid length for '{key}'.")
    return args


def _require_confirm(tool_name: str, args: dict[str, Any]) -> None:
    if args.get("confirm") is not True:
        raise MCPToolExecutionError(
            f"Confirmation required: pass confirm=true to execute '{tool_name}'.",
            code="confirmation_required",
        )


def _dump(value: Any) -> dict[str, Any]:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if isinstance(value, dict):
        return value
    return {"result": value}


def execute_admin_tool(
    user: AuthenticatedUser,
    tool_name: str,
    arguments: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate authorization and arguments, then invoke the requested admin tool."""
    if not user.is_active or not is_admin_user_id(user.id):
        raise MCPToolUnauthorizedError("Active platform administrator access is required.")
    spec = _SPEC_BY_NAME.get(tool_name)
    if spec is None:
        raise MCPToolUnauthorizedError(f"Unknown admin MCP tool '{tool_name}'.")
    args = _validate_args(spec, arguments)

    try:
        if tool_name == "get_platform_health":
            return _dump(get_admin_health())

        if tool_name == "get_platform_statistics":
            period = args.get("period", "monthly")
            return _dump(get_admin_business_statistics(period=period, date=None, month=None))

        if tool_name == "list_admin_orders":
            limit = args.get("limit", 20)
            offset = args.get("offset", 0)
            page = (offset // limit) + 1
            return _dump(
                list_admin_orders(
                    q=args.get("q", ""),
                    status_filter=args.get("status"),
                    payment_method=args.get("payment_method"),
                    restaurant_id=None,
                    date_from=None,
                    date_to=None,
                    page=page,
                    page_size=limit,
                )
            )

        if tool_name == "get_admin_order_tracking":
            order_id = args.get("order_id")
            if order_id:
                return _dump(get_admin_order_tracking_detail(order_id.strip()))
            return _dump(
                list_admin_order_tracking(
                    q=args.get("q", ""),
                    stage=args.get("stage", "ALL_ACTIVE"),
                    sla_only=bool(args.get("sla_only", False)),
                    include_completed=bool(args.get("include_completed", False)),
                )
            )

        if tool_name == "get_admin_order_detail":
            return _dump(get_admin_order_detail(args["order_id"].strip()))

        if tool_name == "cancel_admin_order":
            _require_confirm(tool_name, args)
            reason = str(args.get("reason") or "").strip()
            return _dump(
                cancel_admin_order(
                    args["order_id"].strip(),
                    CancelAdminOrder(reason=reason),
                )
            )

        if tool_name == "list_admin_restaurants":
            return _dump(
                list_admin_restaurants(
                    q=args.get("q", ""),
                    is_open=args.get("is_open"),
                    page=1,
                    page_size=args.get("limit", 20),
                )
            )

        if tool_name == "list_admin_delivery_partners":
            return _dump(
                list_admin_delivery_partners(
                    q=args.get("q", ""),
                    availability_status=args.get("availability_status"),
                    is_active=args.get("is_active"),
                    page=1,
                    page_size=args.get("limit", 20),
                )
            )

        if tool_name == "list_admin_users":
            raw_type = args.get("account_type")
            acct_type = AccountType(raw_type) if raw_type else None
            return _dump(
                list_admin_users(
                    q=args.get("q", ""),
                    is_active=args.get("is_active"),
                    account_type=acct_type,
                    page=1,
                    page_size=args.get("limit", 20),
                )
            )

        if tool_name == "toggle_user_active_status":
            _require_confirm(tool_name, args)
            try:
                target_uuid = UUID(args["user_id"].strip())
            except ValueError as exc:
                raise MCPToolExecutionError("user_id must be a valid UUID.") from exc
            return _dump(
                update_admin_user(
                    target_uuid,
                    UpdateAdminUser(is_active=bool(args["is_active"])),
                )
            )

        if tool_name == "list_admin_complaints":
            return _dump(
                list_admin_complaints(
                    q=args.get("q", ""),
                    status=args.get("status"),
                    page=1,
                    page_size=args.get("limit", 20),
                )
            )

        if tool_name == "update_admin_complaint":
            _require_confirm(tool_name, args)
            return _dump(
                update_admin_complaint(
                    args["ticket_id"].strip(),
                    UpdateAdminComplaint(
                        status=args["status"],
                        resolution_note=str(args.get("resolution_note") or "").strip(),
                    ),
                )
            )

        if tool_name == "get_ai_controls_status":
            return {
                "agents": [a.model_dump(mode="json") for a in list_agent_statuses()],
                "providers": [p.model_dump(mode="json") for p in list_provider_statuses()],
                "key_management_available": key_management_available(),
            }

        if tool_name == "set_ai_agent_status":
            _require_confirm(tool_name, args)
            updated = set_agent_enabled(args["agent"], bool(args["enabled"]))
            return updated.model_dump(mode="json")

        raise MCPToolUnauthorizedError(f"Unknown admin MCP tool '{tool_name}'.")
    except HTTPException as exc:
        raise MCPToolExecutionError(
            str(exc.detail),
            code=f"http_{exc.status_code}",
        ) from exc
    except AIControlUnavailable as exc:
        raise MCPToolExecutionError(
            "AI controls are temporarily unavailable.",
            code="ai_control_unavailable",
        ) from exc
