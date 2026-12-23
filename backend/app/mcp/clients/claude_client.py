"""Claude (Anthropic Messages API) MCP client adapter & host config builders.

Connects Claude (`POST /v1/messages`) to Twiggy's Customer MCP Server through
`TwiggyMCPClientSession`, supporting multi-tool `tool_use` turns with grouped
`tool_result` responses inside a single subsequent `user` message.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.core.ai_runtime import is_agent_enabled, resolve_provider_api_key
from app.mcp.clients.base import (
    MCPAgentRunResult,
    MCPToolCallRecord,
    TwiggyMCPClientSession,
    _build_default_mcp_system_prompt,
)
from app.mcp.tools import MCPToolSpec

DEFAULT_ANTHROPIC_API_URL = "https://api.anthropic.com/v1/messages"
DEFAULT_ANTHROPIC_MODEL = "claude-sonnet-4-20250514"
ANTHROPIC_API_VERSION = "2023-06-01"

CLAUDE_MCP_SYSTEM_PROMPT = _build_default_mcp_system_prompt("Claude")


class ClaudeConfigError(RuntimeError):
    """Raised when the agent or provider credential is unavailable."""


@dataclass(frozen=True)
class ClaudeMCPConfig:
    api_key: str = field(repr=False)
    model: str
    api_url: str
    timeout_seconds: float


def resolve_claude_config(*, local_credentials: bool = False) -> ClaudeMCPConfig:
    raw_timeout = os.getenv("MCP_LLM_TIMEOUT_SECONDS", "20.0").strip()
    try:
        timeout = max(1.0, min(60.0, float(raw_timeout)))
    except ValueError:
        timeout = 20.0
    return ClaudeMCPConfig(
        api_key=(
            os.getenv("ANTHROPIC_API_KEY", "").strip()
            if local_credentials
            else resolve_provider_api_key("anthropic")
        ),
        model=os.getenv("ANTHROPIC_MODEL", DEFAULT_ANTHROPIC_MODEL).strip()
        or DEFAULT_ANTHROPIC_MODEL,
        api_url=os.getenv("ANTHROPIC_API_URL", DEFAULT_ANTHROPIC_API_URL).strip()
        or DEFAULT_ANTHROPIC_API_URL,
        timeout_seconds=timeout,
    )


def get_claude_provider_status() -> dict[str, Any]:
    cfg = resolve_claude_config()
    return {
        "provider": "claude",
        "label": "Claude (Anthropic)",
        "configured": bool(cfg.api_key),
        "model": cfg.model,
        "env_key": "ANTHROPIC_API_KEY",
    }


def mcp_tools_to_anthropic_tools(tools: list[MCPToolSpec]) -> list[dict[str, Any]]:
    """Convert MCP tool specs (`inputSchema`) to Anthropic Messages API (`input_schema`)."""
    return [
        {
            "name": spec.name,
            "description": spec.description,
            "input_schema": spec.input_schema,
        }
        for spec in tools
    ]


def _normalize_anthropic_messages(
    history: list[dict[str, str]] | None, user_message: str
) -> list[dict[str, Any]]:
    """Build strictly alternating `user`/`assistant` turns for Anthropic Messages API."""
    merged: list[dict[str, Any]] = []

    def _append(role: str, text: str) -> None:
        clean = text.strip()
        if not clean:
            return
        if not merged and role != "user":
            return
        if merged and merged[-1]["role"] == role:
            merged[-1]["content"] = f"{merged[-1]['content']}\n{clean}"
        else:
            merged.append({"role": role, "content": clean})

    for item in history or []:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        if role not in ("user", "assistant"):
            continue
        _append(role, str(item.get("content") or ""))

    _append("user", user_message)
    return merged


class ClaudeMCPAgentClient:
    """Runs an Anthropic Claude tool-calling loop over any `TwiggyMCPClientSession`."""

    def __init__(
        self,
        mcp_session: TwiggyMCPClientSession,
        *,
        config: ClaudeMCPConfig | None = None,
        http_transport: httpx.BaseTransport | None = None,
        max_tool_rounds: int = 6,
    ) -> None:
        self._session = mcp_session
        self._config = config
        self._transport = http_transport
        self._max_tool_rounds = max(1, min(10, int(max_tool_rounds)))

    def run(
        self,
        user_message: str,
        *,
        history: list[dict[str, str]] | None = None,
        system_prompt: str | None = None,
    ) -> MCPAgentRunResult:
        if self._config is None and not is_agent_enabled("mcp"):
            raise ClaudeConfigError("Twiggy built-in MCP chat is unavailable.")
        config = self._config or resolve_claude_config()
        if not config.api_key:
            raise ClaudeConfigError(
                "Anthropic API credentials are unavailable."
            )

        if not self._session.initialized:
            self._session.initialize()
        tool_specs = self._session.list_tools()
        anthropic_tools = mcp_tools_to_anthropic_tools(tool_specs)
        messages = _normalize_anthropic_messages(history, user_message)
        if not messages:
            raise ValueError("user_message must not be empty.")

        headers = {
            "x-api-key": config.api_key,
            "anthropic-version": ANTHROPIC_API_VERSION,
            "content-type": "application/json",
        }
        all_tool_calls: list[MCPToolCallRecord] = []
        rounds = 0
        final_text = ""

        with httpx.Client(
            timeout=config.timeout_seconds, transport=self._transport
        ) as client:
            for round_idx in range(1, self._max_tool_rounds + 1):
                rounds = round_idx
                body = {
                    "model": config.model,
                    "max_tokens": 1024,
                    "system": system_prompt or CLAUDE_MCP_SYSTEM_PROMPT,
                    "tools": anthropic_tools,
                    "messages": messages,
                }
                resp = client.post(config.api_url, headers=headers, json=body)
                if resp.status_code >= 400:
                    raise RuntimeError(
                        f"Anthropic API error HTTP {resp.status_code}"
                    )
                data = resp.json()
                content_blocks = data.get("content") or []
                if not isinstance(content_blocks, list):
                    raise ValueError("Malformed Anthropic response: content is not a list.")

                text_parts: list[str] = []
                tool_use_blocks: list[dict[str, Any]] = []
                for block in content_blocks:
                    if not isinstance(block, dict):
                        continue
                    btype = block.get("type")
                    if btype == "text":
                        text_parts.append(str(block.get("text") or ""))
                    elif btype == "tool_use":
                        tool_use_blocks.append(block)

                final_text = "\n".join(p.strip() for p in text_parts if p.strip()).strip()
                if not tool_use_blocks:
                    break

                messages.append({"role": "assistant", "content": content_blocks})
                tool_result_blocks: list[dict[str, Any]] = []
                for block in tool_use_blocks:
                    tool_use_id = str(block.get("id") or "")
                    tool_name = str(block.get("name") or "")
                    raw_input = block.get("input")
                    args = raw_input if isinstance(raw_input, dict) else {}
                    call_rec = self._session.call_tool(tool_name, args)
                    all_tool_calls.append(call_rec)
                    tool_result_blocks.append(
                        {
                            "type": "tool_result",
                            "tool_use_id": tool_use_id,
                            "content": call_rec.result_text,
                            "is_error": call_rec.is_error,
                        }
                    )

                # Group all tool_result blocks from the same assistant turn into one user message.
                messages.append({"role": "user", "content": tool_result_blocks})

        if not final_text and all_tool_calls:
            final_text = "Completed the requested Twiggy MCP actions."

        return MCPAgentRunResult(
            provider="claude",
            model=config.model,
            reply=final_text,
            tool_calls=all_tool_calls,
            rounds=rounds,
            protocol_version=self._session.protocol_version,
        )


def build_claude_desktop_config(
    repo_root: str,
    token_placeholder: str = "YOUR_TWIGGY_MCP_TOKEN",
    api_url: str | None = None,
) -> dict[str, Any]:
    """Generate `claude_desktop_config.json` snippet using the Twiggy stdio MCP bridge."""
    script_path = f"{repo_root.rstrip('/\\')}/backend/scripts/mcp_stdio.py"
    env_map: dict[str, str] = {"TWIGGY_MCP_TOKEN": token_placeholder}
    if api_url:
        env_map["TWIGGY_API_URL"] = api_url
    return {
        "mcpServers": {
            "twiggy": {
                "command": "python",
                "args": [script_path],
                "env": env_map,
            }
        }
    }


def build_claude_code_config(
    mcp_http_url: str,
    token_placeholder: str = "YOUR_TWIGGY_MCP_TOKEN",
) -> dict[str, Any]:
    """Generate `.mcp.json` snippet for Claude Code using Streamable HTTP transport."""
    return {
        "mcpServers": {
            "twiggy": {
                "type": "http",
                "url": mcp_http_url,
                "headers": {
                    "Authorization": f"Bearer {token_placeholder}",
                },
            }
        }
    }


def build_claude_portable_desktop_config(personal_mcp_url: str) -> dict[str, Any]:
    """Generate a portable `claude_desktop_config.json` requiring no local repo clone."""
    return {
        "mcpServers": {
            "twiggy": {
                "command": "npx",
                "args": ["-y", "mcp-remote", personal_mcp_url],
            }
        }
    }
