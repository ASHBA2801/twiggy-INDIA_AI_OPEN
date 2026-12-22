"""Standards-compliant MCP JSON-RPC 2.0 protocol dispatcher for Twiggy.

Supports MCP protocol versions `2025-03-26` (Streamable HTTP) and `2024-11-05`
(legacy HTTP+SSE / stdio). Handles single requests, notifications, and batch arrays.
"""

from __future__ import annotations

import json
from typing import Any

from app.core.security import AuthenticatedUser
from app.mcp.tools import (
    MCPToolExecutionError,
    MCPToolUnauthorizedError,
    execute_mcp_tool,
    get_mcp_prompt,
    list_mcp_prompts,
    list_mcp_resources,
    list_mcp_tool_specs,
    read_mcp_resource,
)

SUPPORTED_MCP_PROTOCOL_VERSIONS: tuple[str, ...] = ("2025-03-26", "2024-11-05")
DEFAULT_MCP_PROTOCOL_VERSION = "2025-03-26"
MCP_SERVER_NAME = "twiggy-customer-mcp"
MCP_SERVER_VERSION = "1.0.0"

# Standard JSON-RPC 2.0 & MCP error codes
ERR_PARSE = -32700
ERR_INVALID_REQUEST = -32600
ERR_METHOD_NOT_FOUND = -32601
ERR_INVALID_PARAMS = -32602
ERR_INTERNAL = -32603
ERR_RESOURCE_NOT_FOUND = -32002
ERR_UNAUTHORIZED_TOOL = -32003


def jsonrpc_result(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def jsonrpc_error(
    req_id: Any, code: int, message: str, data: Any = None
) -> dict[str, Any]:
    err: dict[str, Any] = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": "2.0", "id": req_id, "error": err}


class TwiggyMCPServer:
    """Stateless JSON-RPC 2.0 MCP server scoped to a single authenticated user."""

    def handle_payload(
        self, user: AuthenticatedUser, payload: Any
    ) -> dict[str, Any] | list[dict[str, Any]] | None:
        if isinstance(payload, list):
            if not payload:
                return jsonrpc_error(None, ERR_INVALID_REQUEST, "Empty JSON-RPC batch.")
            responses: list[dict[str, Any]] = []
            for item in payload:
                resp = self._handle_single(user, item)
                if resp is not None:
                    responses.append(resp)
            return responses or None
        return self._handle_single(user, payload)

    def _handle_single(
        self, user: AuthenticatedUser, message: Any
    ) -> dict[str, Any] | None:
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            req_id = message.get("id") if isinstance(message, dict) else None
            return jsonrpc_error(
                req_id, ERR_INVALID_REQUEST, "Expected JSON-RPC 2.0 object."
            )

        method = message.get("method")
        has_id = "id" in message
        req_id = message.get("id")
        params = message.get("params") or {}

        if not isinstance(method, str) or not method:
            return jsonrpc_error(req_id, ERR_INVALID_REQUEST, "Missing method name.")

        # Notifications have no `id` and never emit a response frame.
        if method.startswith("notifications/") or not has_id:
            return None

        if not isinstance(params, dict):
            return jsonrpc_error(
                req_id, ERR_INVALID_PARAMS, "Params must be a JSON object."
            )

        try:
            if method == "initialize":
                requested_version = str(params.get("protocolVersion") or "").strip()
                negotiated = (
                    requested_version
                    if requested_version in SUPPORTED_MCP_PROTOCOL_VERSIONS
                    else DEFAULT_MCP_PROTOCOL_VERSION
                )
                return jsonrpc_result(
                    req_id,
                    {
                        "protocolVersion": negotiated,
                        "capabilities": {
                            "tools": {"listChanged": False},
                            "resources": {"subscribe": False, "listChanged": False},
                            "prompts": {"listChanged": False},
                        },
                        "serverInfo": {
                            "name": MCP_SERVER_NAME,
                            "version": MCP_SERVER_VERSION,
                        },
                        "instructions": (
                            "Twiggy Customer MCP Server. All tools run strictly in the "
                            "authenticated user's personal customer context. Always run "
                            "preview_order and get explicit user approval before calling "
                            "place_order with confirm=true. Confirm before cancel_order with confirm=true."
                        ),
                    },
                )

            if method == "ping":
                return jsonrpc_result(req_id, {})

            if method == "tools/list":
                specs = list_mcp_tool_specs(user)
                return jsonrpc_result(
                    req_id, {"tools": [spec.to_mcp_dict() for spec in specs]}
                )

            if method == "tools/call":
                tool_name = params.get("name")
                arguments = params.get("arguments")
                if not isinstance(tool_name, str) or not tool_name:
                    return jsonrpc_error(
                        req_id, ERR_INVALID_PARAMS, "tools/call requires string 'name'."
                    )
                if arguments is not None and not isinstance(arguments, dict):
                    return jsonrpc_error(
                        req_id,
                        ERR_INVALID_PARAMS,
                        "tools/call 'arguments' must be an object.",
                    )
                try:
                    data = execute_mcp_tool(user, tool_name, arguments or {})
                    return jsonrpc_result(
                        req_id,
                        {
                            "content": [
                                {"type": "text", "text": json.dumps(data, ensure_ascii=False)}
                            ],
                            "structuredContent": data,
                            "isError": False,
                        },
                    )
                except MCPToolUnauthorizedError as exc:
                    return jsonrpc_error(req_id, ERR_UNAUTHORIZED_TOOL, exc.message)
                except MCPToolExecutionError as exc:
                    err_payload = {"error": exc.message, "code": exc.code}
                    return jsonrpc_result(
                        req_id,
                        {
                            "content": [
                                {"type": "text", "text": json.dumps(err_payload, ensure_ascii=False)}
                            ],
                            "structuredContent": err_payload,
                            "isError": True,
                        },
                    )

            if method == "resources/list":
                return jsonrpc_result(req_id, {"resources": list_mcp_resources()})

            if method == "resources/templates/list":
                return jsonrpc_result(req_id, {"resourceTemplates": []})

            if method == "resources/read":
                uri = params.get("uri")
                if not isinstance(uri, str) or not uri:
                    return jsonrpc_error(
                        req_id, ERR_INVALID_PARAMS, "resources/read requires string 'uri'."
                    )
                try:
                    data = read_mcp_resource(user, uri)
                except MCPToolExecutionError as exc:
                    return jsonrpc_error(req_id, ERR_RESOURCE_NOT_FOUND, exc.message)
                return jsonrpc_result(
                    req_id,
                    {
                        "contents": [
                            {
                                "uri": uri,
                                "mimeType": "application/json",
                                "text": json.dumps(data, ensure_ascii=False),
                            }
                        ]
                    },
                )

            if method == "prompts/list":
                return jsonrpc_result(req_id, {"prompts": list_mcp_prompts()})

            if method == "prompts/get":
                prompt_name = params.get("name")
                arguments = params.get("arguments")
                if not isinstance(prompt_name, str) or not prompt_name:
                    return jsonrpc_error(
                        req_id, ERR_INVALID_PARAMS, "prompts/get requires string 'name'."
                    )
                try:
                    result = get_mcp_prompt(
                        prompt_name,
                        arguments if isinstance(arguments, dict) else {},
                    )
                except MCPToolExecutionError as exc:
                    return jsonrpc_error(req_id, ERR_INVALID_PARAMS, exc.message)
                return jsonrpc_result(req_id, result)

            return jsonrpc_error(
                req_id, ERR_METHOD_NOT_FOUND, f"Method '{method}' not found."
            )
        except Exception as exc:
            return jsonrpc_error(
                req_id,
                ERR_INTERNAL,
                f"Internal MCP server error: {type(exc).__name__}",
            )


mcp_server = TwiggyMCPServer()
