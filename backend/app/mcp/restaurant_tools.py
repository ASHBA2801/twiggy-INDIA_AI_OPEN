"""Restaurant-scoped MCP operations backed by the existing portal workflows.

The caller supplies the restaurant bound to the authenticated MCP session, never a
model-supplied tool argument. Membership is checked again on every invocation.
"""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException

from app.core.permissions import AccountType, RestaurantMembershipRole
from app.core.security import AuthenticatedUser
from app.database.db import get_connection
from app.mcp.tools import MCPToolExecutionError, MCPToolSpec, MCPToolUnauthorizedError
from app.modules.restaurants.portal_router import (
    OperationalStatusRequest,
    VerifyPickupQrRequest,
    complete_delivery_handoff,
    _serialize_handler_order,
    _serialize_owner_order,
    _update_kitchen_order_status,
    verify_pickup_qr,
)

_ORDER_ID = {"type": "string", "minLength": 1, "description": "Restaurant order ID."}
RESTAURANT_TOOL_SPECS: tuple[MCPToolSpec, ...] = (
    MCPToolSpec(
        name="list_restaurant_orders",
        description="List orders for the connected restaurant. ACTIVE lists the current kitchen and delivery queue.",
        input_schema={"type": "object", "properties": {
            "status_filter": {"type": "string", "enum": ["ALL", "ACTIVE", "CONFIRMED", "PREPARING", "PACKED", "ORDER_READY", "PICKED_UP", "ON_THE_WAY", "DELIVERED", "CANCELLED"]},
            "limit": {"type": "integer", "minimum": 1, "maximum": 50},
            "offset": {"type": "integer", "minimum": 0, "maximum": 10000},
        }, "additionalProperties": False}, read_only=True,
    ),
    MCPToolSpec(
        name="get_restaurant_order", description="Get details of one order at the connected restaurant.",
        input_schema={"type": "object", "properties": {"order_id": _ORDER_ID}, "required": ["order_id"], "additionalProperties": False}, read_only=True,
    ),
    MCPToolSpec(
        name="update_restaurant_order_status",
        description="Move a kitchen order to PREPARING, PACKED or ORDER_READY. ORDER_READY marks the label pasted and announces the order to delivery partners; use only after the label is pasted.",
        input_schema={"type": "object", "properties": {"order_id": _ORDER_ID, "status": {"type": "string", "enum": ["PREPARING", "PACKED", "ORDER_READY"]}, "label_attached": {"type": "boolean", "description": "Must be true only after physically attaching the pickup label; required for ORDER_READY."}}, "required": ["order_id", "status"], "additionalProperties": False},
    ),
    MCPToolSpec(
        name="verify_restaurant_pickup", description="Verify the scanned pickup QR and mark the order picked up by the delivery partner.",
        input_schema={"type": "object", "properties": {"order_id": _ORDER_ID, "scanned_value": {"type": "string", "minLength": 1, "maxLength": 120}}, "required": ["order_id", "scanned_value"], "additionalProperties": False},
    ),
    MCPToolSpec(
        name="complete_restaurant_delivery", description="Complete delivery handoff for a picked-up order, updating stock and settlement through the existing workflow.",
        input_schema={"type": "object", "properties": {"order_id": _ORDER_ID}, "required": ["order_id"], "additionalProperties": False},
    ),
)


def execute_restaurant_tool(user: AuthenticatedUser, restaurant_id: str, tool_name: str, arguments: dict[str, Any] | None = None, *, expected_role: RestaurantMembershipRole | None = None) -> dict[str, Any]:
    """Execute against a trusted session restaurant after checking current membership."""
    if not user.is_active or user.account_type != AccountType.RESTAURANT or not restaurant_id:
        raise MCPToolUnauthorizedError("Active restaurant account and membership required.")
    with get_connection() as conn:
        membership = conn.execute(
            "SELECT membership_role, is_active FROM restaurant_memberships WHERE user_id = ? AND restaurant_id = ?",
            (str(user.id), restaurant_id),
        ).fetchone()
    if not membership or not membership["is_active"] or membership["membership_role"] not in ("OWNER", "HANDLER"):
        raise MCPToolUnauthorizedError("Active restaurant membership required.")
    if expected_role is not None and membership["membership_role"] != expected_role.value:
        raise MCPToolUnauthorizedError("Restaurant membership role changed; reconnect required.")
    spec = next( (s for s in RESTAURANT_TOOL_SPECS if s.name == tool_name), None)
    if spec is None:
        raise MCPToolUnauthorizedError(f"Unknown restaurant MCP tool '{tool_name}'.")
    if arguments is not None and not isinstance(arguments, dict):
        raise MCPToolExecutionError("Arguments must be an object.")
    args = arguments or {}
    properties = spec.input_schema["properties"]
    if set(args) - set(properties):
        raise MCPToolExecutionError("Unexpected tool arguments.")
    for key in spec.input_schema.get("required", []):
        if not isinstance(args.get(key), str) or not args[key].strip():
            raise MCPToolExecutionError(f"{key} is required and must be a non-empty string.")
    for key, value in args.items():
        prop = properties[key]
        if prop["type"] == "boolean":
            if not isinstance(value, bool):
                raise MCPToolExecutionError(f"Invalid {key}.")
            continue
        if prop["type"] == "integer":
            if isinstance(value, bool) or not isinstance(value, int) or not prop["minimum"] <= value <= prop["maximum"]:
                raise MCPToolExecutionError(f"Invalid {key}.")
            continue
        if not isinstance(value, str) or ("enum" in prop and value not in prop["enum"]):
            raise MCPToolExecutionError(f"Invalid {key}.")
        if len(value) < prop.get("minLength", 0) or len(value) > prop.get("maxLength", 10000):
            raise MCPToolExecutionError(f"Invalid {key} length.")
    try:
        if tool_name in ("list_restaurant_orders", "get_restaurant_order"):
            conditions = ["o.restaurant_id = ?"]
            values: list[Any] = [restaurant_id]
            if tool_name == "get_restaurant_order":
                conditions.append("o.id = ?")
                values.append(args["order_id"].strip())
            else:
                status_filter = args.get("status_filter", "ALL")
                if status_filter == "ACTIVE":
                    conditions.append("o.status IN ('CONFIRMED','PREPARING','PACKED','ORDER_READY','PICKED_UP','ON_THE_WAY')")
                elif status_filter != "ALL":
                    conditions.append("o.status = ?")
                    values.append(status_filter)
            limit, offset = args.get("limit", 20), args.get("offset", 0)
            query = """SELECT o.*, u.full_name AS customer_full_name,
                hu.full_name AS handled_by_name, hm.membership_role AS handled_by_role,
                dp.display_name AS assigned_partner_name, qr.qr_key AS active_qr_key,
                qr.label_pasted AS qr_label_pasted,
                (SELECT COUNT(*) FROM delivery_partner_notifications dpn WHERE dpn.order_id = o.id) AS notified_count
                FROM orders o JOIN users u ON u.id = o.user_id
                LEFT JOIN users hu ON hu.id = o.handled_by_user_id
                LEFT JOIN restaurant_memberships hm ON hm.user_id = o.handled_by_user_id AND hm.restaurant_id = o.restaurant_id
                LEFT JOIN delivery_partner_directory dp ON dp.id = o.assigned_partner_id
                LEFT JOIN pickup_qr_keys qr ON qr.order_id = o.id
                WHERE """ + " AND ".join(conditions) + " ORDER BY o.placed_at DESC, o.id DESC LIMIT ? OFFSET ?"
            with get_connection() as conn:
                rows = conn.execute(query, (*values, 1 if tool_name == "get_restaurant_order" else limit + 1, offset)).fetchall()
                orders = [(_serialize_owner_order(conn, r) if membership["membership_role"] == "OWNER" else _serialize_handler_order(r)).model_dump() for r in rows]
            for order in orders:
                order.pop("qr_key", None)
            if tool_name == "get_restaurant_order":
                if not orders:
                    raise HTTPException(status_code=404, detail="Order not found.")
                return {"order": orders[0]}
            return {"orders": orders[:limit], "next_offset": offset + limit if len(orders) > limit else None}
        order_id = args["order_id"].strip()
        if tool_name == "update_restaurant_order_status":
            if args["status"] == "ORDER_READY" and args.get("label_attached") is not True:
                raise MCPToolExecutionError("Confirm the pickup label is physically attached with label_attached=true.")
            result = _update_kitchen_order_status(restaurant_id, order_id, OperationalStatusRequest(status=args["status"]), user, agent_guard=True)
        elif tool_name == "verify_restaurant_pickup":
            result = verify_pickup_qr(restaurant_id, order_id, VerifyPickupQrRequest(scanned_value=args["scanned_value"]), _user=user)
        else:
            result = complete_delivery_handoff(restaurant_id, order_id, _user=user)
        data = result.model_dump()
        data.pop("qr_key", None)
        if tool_name == "update_restaurant_order_status":
            if result.message == "Order already has this status.":
                data["message"] = result.message
            elif result.status == "PREPARING":
                data["message"] = "Order moved to the cooking queue."
            elif result.status == "PACKED":
                data["message"] = "Order packed. Print and attach the pickup label in the restaurant portal."
            else:
                data["message"] = ("Order ready; delivery partners notified."
                                   if result.partner_notified else "Order ready.")
        elif tool_name == "verify_restaurant_pickup":
            data["message"] = "Pickup verified and order handed over."
        return data
    except HTTPException as exc:
        raise MCPToolExecutionError(str(exc.detail), code=f"http_{exc.status_code}") from exc
