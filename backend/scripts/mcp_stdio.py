"""Stdio MCP bridge for Twiggy Customer MCP Server.

Enables desktop/CLI MCP hosts (Claude Desktop, Claude Code, Gemini CLI, OpenAI MCP tooling)
to connect to Twiggy using newline-delimited JSON-RPC 2.0 over stdin/stdout.

Usage:
    # Direct DB mode (uses backend/.env DATABASE_URL or TWIGGY_DB_PATH)
    TWIGGY_MCP_TOKEN=twg_mcp_... python backend/scripts/mcp_stdio.py

    # Remote HTTP proxy mode (forwards JSON-RPC calls to a running Twiggy FastAPI server)
    TWIGGY_MCP_TOKEN=twg_mcp_... TWIGGY_API_URL=http://127.0.0.1:8000 python backend/scripts/mcp_stdio.py

All diagnostics go to stderr; stdout carries ONLY JSON-RPC 2.0 messages.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
from pathlib import Path
from typing import Any


def _ensure_utf8_stdio() -> None:
    """Force UTF-8 on stdin/stdout/stderr so symbols like '₹' round-trip cleanly on Windows."""
    for name in ("stdin", "stdout", "stderr"):
        stream = getattr(sys, name, None)
        if stream is None:
            continue
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
                continue
            except Exception:
                pass
        buf = getattr(stream, "buffer", None)
        if buf is not None:
            try:
                if name == "stdin":
                    setattr(sys, name, io.TextIOWrapper(buf, encoding="utf-8", errors="replace", line_buffering=True))
                else:
                    setattr(sys, name, io.TextIOWrapper(buf, encoding="utf-8", errors="replace", line_buffering=True))
            except Exception:
                pass


_ensure_utf8_stdio()

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

import httpx

from app.core.security import InvalidTokenError
from app.mcp.protocol import ERR_INVALID_REQUEST, ERR_PARSE, jsonrpc_error, mcp_server
from app.mcp.tokens import InactiveAccountError, authenticate_mcp_token_string


def _log(msg: str) -> None:
    sys.stderr.write(f"[twiggy-mcp-stdio] {msg}\n")
    sys.stderr.flush()


def _write_json(payload: dict[str, Any] | list[dict[str, Any]]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _forward_remote(
    client: httpx.Client,
    endpoint_url: str,
    token: str,
    session_holder: dict[str, str | None],
    payload: Any,
) -> dict[str, Any] | list[dict[str, Any]] | None:
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    if session_holder["id"]:
        headers["Mcp-Session-Id"] = session_holder["id"]
    resp = client.post(endpoint_url, headers=headers, json=payload)
    new_sid = resp.headers.get("Mcp-Session-Id") or resp.headers.get("mcp-session-id")
    if new_sid:
        session_holder["id"] = new_sid
    if resp.status_code == 202 or not resp.content:
        return None
    if resp.status_code >= 400:
        req_id = payload.get("id") if isinstance(payload, dict) else None
        return jsonrpc_error(
            req_id,
            ERR_INVALID_REQUEST,
            f"Remote MCP server returned HTTP {resp.status_code}",
        )
    return resp.json()


def main() -> int:
    _ensure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Twiggy Customer MCP stdio bridge")
    parser.add_argument(
        "--token",
        default=os.getenv("TWIGGY_MCP_TOKEN", ""),
        help="Personal Twiggy MCP token (twg_mcp_...) or bearer token. Defaults to TWIGGY_MCP_TOKEN env.",
    )
    parser.add_argument(
        "--api-url",
        default=os.getenv("TWIGGY_API_URL", ""),
        help="Optional Twiggy backend origin (e.g. http://127.0.0.1:8000) to proxy via /api/mcp.",
    )
    args = parser.parse_args()

    token = (args.token or "").strip()
    if not token:
        _log("Missing MCP token. Set TWIGGY_MCP_TOKEN or pass --token.")
        return 1

    api_url = (args.api_url or "").strip().rstrip("/")
    remote_client: httpx.Client | None = None
    session_holder: dict[str, str | None] = {"id": None}
    local_user = None

    if api_url:
        endpoint_url = api_url if api_url.endswith("/api/mcp") else f"{api_url}/api/mcp"
        remote_client = httpx.Client(timeout=30.0)
        _log(f"Running in remote proxy mode -> {endpoint_url}")
    else:
        try:
            local_user = authenticate_mcp_token_string(token)
        except (InvalidTokenError, InactiveAccountError) as exc:
            _log(f"Authentication failed: {exc}")
            return 1
        _log(f"Authenticated direct stdio session for {local_user.email}")

    try:
        for raw_line in sys.stdin:
            line = raw_line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                _write_json(jsonrpc_error(None, ERR_PARSE, "Invalid JSON payload."))
                continue

            if remote_client is not None:
                endpoint_url = api_url if api_url.endswith("/api/mcp") else f"{api_url}/api/mcp"
                response = _forward_remote(
                    remote_client, endpoint_url, token, session_holder, payload
                )
            else:
                try:
                    # Re-verify token per call so revoked/expired tokens fail immediately.
                    fresh_user = authenticate_mcp_token_string(token)
                except (InvalidTokenError, InactiveAccountError) as exc:
                    req_id = payload.get("id") if isinstance(payload, dict) else None
                    _write_json(jsonrpc_error(req_id, -32001, str(exc)))
                    continue
                response = mcp_server.handle_payload(fresh_user, payload)

            if response is not None:
                _write_json(response)
    finally:
        if remote_client is not None:
            remote_client.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
