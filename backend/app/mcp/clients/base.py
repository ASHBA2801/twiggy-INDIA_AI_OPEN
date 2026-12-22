"""Shared MCP client session & transports for Twiggy agent clients.

Supports three transports:
- `InProcessMCPTransport`: executes JSON-RPC payloads directly against `TwiggyMCPServer`
  for a verified `AuthenticatedUser` (used by backend endpoints & fast unit tests).
- `StreamableHTTPMCPTransport`: sends JSON-RPC 2.0 requests over HTTP to `/api/mcp`
  with Bearer authentication and `Mcp-Session-Id` propagation.
- `StdioSubprocessMCPTransport`: spawns `backend/scripts/mcp_stdio.py` and speaks
  newline-delimited JSON-RPC 2.0 over stdin/stdout.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from app.core.security import AuthenticatedUser
from app.mcp.protocol import DEFAULT_MCP_PROTOCOL_VERSION, TwiggyMCPServer, mcp_server
from app.mcp.tools import MCPToolSpec


def _build_default_mcp_system_prompt(agent_label: str) -> str:
    return (
        f"You are {agent_label}, connected to the Twiggy Customer MCP Server. "
        "You operate strictly inside the signed-in user's personal customer account.\n"
        "Rules:\n"
        "1. Use the provided Twiggy MCP tools to search restaurants, inspect menus/ingredients/"
        "allergens, manage the cart, apply coupons, preview orders, track/cancel orders, reorder, "
        "submit reviews, report order issues, and update dietary preferences.\n"
        "2. Always respect dietary preferences and flag any allergen warnings returned by tools.\n"
        "3. SAFETY GATE: Before placing an order, call preview_order (or place_order with "
        "confirm=false) and present the restaurant, dishes, delivery address, ETA, allergen warnings, "
        "and final bill. Only call place_order with confirm=true AFTER the user explicitly confirms.\n"
        "4. SAFETY GATE: Before cancelling an order, call cancel_order with confirm=false first "
        "unless the user explicitly approved cancelling that exact order ID.\n"
        "5. Never fabricate menu items, dish IDs, prices, or order statuses — cite tool output only.\n"
        "6. Keep replies concise, helpful, and structured."
    )


@dataclass
class MCPToolCallRecord:
    tool_name: str
    arguments: dict[str, Any]
    result_text: str
    result_data: Any = None
    is_error: bool = False

    def to_trace_dict(self) -> dict[str, Any]:
        return {
            "tool_name": self.tool_name,
            "arguments": self.arguments,
            "is_error": self.is_error,
            "result": self.result_data if self.result_data is not None else self.result_text,
        }


@dataclass
class MCPAgentRunResult:
    provider: str
    model: str
    reply: str
    tool_calls: list[MCPToolCallRecord] = field(default_factory=list)
    rounds: int = 0
    protocol_version: str = DEFAULT_MCP_PROTOCOL_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "model": self.model,
            "reply": self.reply,
            "rounds": self.rounds,
            "protocol_version": self.protocol_version,
            "tool_calls": [tc.to_trace_dict() for tc in self.tool_calls],
        }


class MCPClientError(RuntimeError):
    """Raised when the MCP transport or server returns a protocol error."""


class MCPTransport(ABC):
    @abstractmethod
    def send(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        """Send one JSON-RPC 2.0 request/notification and return the parsed response (or None)."""

    def close(self) -> None:
        """Release underlying transport resources."""


class InProcessMCPTransport(MCPTransport):
    """Direct in-process MCP transport bound to a server-verified AuthenticatedUser."""

    def __init__(
        self,
        user: AuthenticatedUser,
        server: TwiggyMCPServer | None = None,
    ) -> None:
        self._user = user
        self._server = server or mcp_server

    def send(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        resp = self._server.handle_payload(self._user, payload)
        if isinstance(resp, list):
            return resp[0] if resp else None
        return resp


class StreamableHTTPMCPTransport(MCPTransport):
    """MCP Streamable HTTP client transport (`POST /api/mcp`)."""

    def __init__(
        self,
        url: str,
        bearer_token: str,
        timeout_seconds: float = 20.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._url = url
        self._bearer_token = bearer_token.strip()
        self._session_id: str | None = None
        self._owns_client = http_client is None
        self._client = http_client or httpx.Client(timeout=timeout_seconds)

    @property
    def session_id(self) -> str | None:
        return self._session_id

    def send(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        headers = {
            "Authorization": f"Bearer {self._bearer_token}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if self._session_id:
            headers["Mcp-Session-Id"] = self._session_id

        resp = self._client.post(self._url, headers=headers, json=payload)
        new_sid = resp.headers.get("Mcp-Session-Id") or resp.headers.get("mcp-session-id")
        if new_sid:
            self._session_id = new_sid

        if resp.status_code == 202 or not resp.content:
            return None
        if resp.status_code >= 400:
            raise MCPClientError(
                f"MCP HTTP error {resp.status_code}: {resp.text[:300]}"
            )
        content_type = resp.headers.get("content-type", "")
        if "text/event-stream" in content_type:
            for line in resp.text.splitlines():
                if line.startswith("data:"):
                    raw = line[5:].strip()
                    if raw:
                        return json.loads(raw)
            return None
        data = resp.json()
        if isinstance(data, list):
            return data[0] if data else None
        return data

    def close(self) -> None:
        if self._session_id and self._bearer_token:
            try:
                self._client.delete(
                    self._url,
                    headers={
                        "Authorization": f"Bearer {self._bearer_token}",
                        "Mcp-Session-Id": self._session_id,
                    },
                )
            except Exception:
                pass
        if self._owns_client:
            self._client.close()


class StdioSubprocessMCPTransport(MCPTransport):
    """Spawns `backend/scripts/mcp_stdio.py` and speaks JSON-RPC 2.0 over stdio."""

    def __init__(
        self,
        token: str,
        *,
        script_path: Path | None = None,
        python_executable: str | None = None,
        api_url: str | None = None,
        extra_env: dict[str, str] | None = None,
    ) -> None:
        backend_root = Path(__file__).resolve().parents[3]
        self._script_path = script_path or (backend_root / "scripts" / "mcp_stdio.py")
        self._python = python_executable or sys.executable
        env = os.environ.copy()
        env["TWIGGY_MCP_TOKEN"] = token
        if api_url:
            env["TWIGGY_API_URL"] = api_url
        if extra_env:
            env.update(extra_env)

        self._proc = subprocess.Popen(
            [self._python, str(self._script_path)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            bufsize=1,
            env=env,
        )

    def send(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        if self._proc.stdin is None or self._proc.stdout is None:
            raise MCPClientError("Stdio MCP subprocess pipes are closed.")
        line = json.dumps(payload, ensure_ascii=False)
        self._proc.stdin.write(line + "\n")
        self._proc.stdin.flush()

        is_notification = (
            "id" not in payload
            or str(payload.get("method", "")).startswith("notifications/")
        )
        if is_notification:
            return None

        raw_response = self._proc.stdout.readline()
        if not raw_response:
            stderr_text = ""
            if self._proc.stderr is not None:
                stderr_text = self._proc.stderr.read()[:300]
            raise MCPClientError(
                f"Stdio MCP subprocess terminated unexpectedly. {stderr_text}".strip()
            )
        return json.loads(raw_response)

    def close(self) -> None:
        try:
            if self._proc.stdin:
                self._proc.stdin.close()
        except Exception:
            pass
        if self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self._proc.kill()


class TwiggyMCPClientSession:
    """High-level MCP client session performing handshake, discovery, and tool execution."""

    def __init__(
        self,
        transport: MCPTransport,
        *,
        client_name: str = "twiggy-mcp-client",
        client_version: str = "1.0.0",
    ) -> None:
        self._transport = transport
        self._client_name = client_name
        self._client_version = client_version
        self._next_id = 1
        self.protocol_version: str = DEFAULT_MCP_PROTOCOL_VERSION
        self.server_info: dict[str, Any] = {}
        self.initialized: bool = False

    def _request(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        req_id = self._next_id
        self._next_id += 1
        payload: dict[str, Any] = {"jsonrpc": "2.0", "id": req_id, "method": method}
        if params is not None:
            payload["params"] = params
        resp = self._transport.send(payload)
        if resp is None:
            raise MCPClientError(f"Empty response for MCP request '{method}'.")
        if "error" in resp:
            err = resp["error"]
            raise MCPClientError(
                f"MCP error ({err.get('code')}): {err.get('message')}"
            )
        result = resp.get("result")
        if not isinstance(result, dict):
            raise MCPClientError(f"Malformed MCP result for '{method}'.")
        return result

    def _notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        payload: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        self._transport.send(payload)

    def initialize(self) -> dict[str, Any]:
        result = self._request(
            "initialize",
            {
                "protocolVersion": DEFAULT_MCP_PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {
                    "name": self._client_name,
                    "version": self._client_version,
                },
            },
        )
        self.protocol_version = str(
            result.get("protocolVersion") or DEFAULT_MCP_PROTOCOL_VERSION
        )
        self.server_info = dict(result.get("serverInfo") or {})
        self._notify("notifications/initialized")
        self.initialized = True
        return result

    def list_tools(self) -> list[MCPToolSpec]:
        if not self.initialized:
            self.initialize()
        result = self._request("tools/list")
        specs: list[MCPToolSpec] = []
        for raw in result.get("tools", []):
            annotations = raw.get("annotations") or {}
            specs.append(
                MCPToolSpec(
                    name=str(raw["name"]),
                    description=str(raw.get("description") or ""),
                    input_schema=dict(raw.get("inputSchema") or {"type": "object"}),
                    read_only=bool(annotations.get("readOnlyHint", False)),
                    requires_confirmation=bool(
                        annotations.get("confirmationRequired", False)
                    ),
                )
            )
        return specs

    def call_tool(
        self, name: str, arguments: dict[str, Any] | None = None
    ) -> MCPToolCallRecord:
        if not self.initialized:
            self.initialize()
        safe_args = arguments if isinstance(arguments, dict) else {}
        try:
            result = self._request(
                "tools/call",
                {"name": name, "arguments": safe_args},
            )
        except MCPClientError as exc:
            err_obj = {"error": str(exc)}
            return MCPToolCallRecord(
                tool_name=name,
                arguments=safe_args,
                result_text=json.dumps(err_obj),
                result_data=err_obj,
                is_error=True,
            )

        is_error = bool(result.get("isError", False))
        text_parts = [
            str(block.get("text", ""))
            for block in result.get("content", [])
            if isinstance(block, dict) and block.get("type") == "text"
        ]
        result_text = "\n".join(text_parts).strip()
        structured = result.get("structuredContent")
        if structured is None and result_text:
            try:
                structured = json.loads(result_text)
            except json.JSONDecodeError:
                structured = None
        if not result_text and structured is not None:
            result_text = json.dumps(structured, ensure_ascii=False)
        return MCPToolCallRecord(
            tool_name=name,
            arguments=safe_args,
            result_text=result_text,
            result_data=structured,
            is_error=is_error,
        )

    def list_resources(self) -> list[dict[str, Any]]:
        if not self.initialized:
            self.initialize()
        return list(self._request("resources/list").get("resources", []))

    def read_resource(self, uri: str) -> dict[str, Any]:
        if not self.initialized:
            self.initialize()
        return self._request("resources/read", {"uri": uri})

    def list_prompts(self) -> list[dict[str, Any]]:
        if not self.initialized:
            self.initialize()
        return list(self._request("prompts/list").get("prompts", []))

    def get_prompt(
        self, name: str, arguments: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        if not self.initialized:
            self.initialize()
        return self._request(
            "prompts/get",
            {"name": name, "arguments": arguments or {}},
        )

    def close(self) -> None:
        self._transport.close()

    def __enter__(self) -> "TwiggyMCPClientSession":
        return self

    def __exit__(self, _exc_type, _exc, _tb) -> None:
        self.close()
