"""OpenAI / ChatGPT MCP client adapter, Responses API MCP config, & Custom GPT Actions OpenAPI 3.1 builder.

Supports three ways to connect OpenAI / ChatGPT to Twiggy's Customer MCP Server:
1. `OpenAIMCPAgentClient`: runs `/v1/chat/completions` function-calling loops over any
   `TwiggyMCPClientSession` (Streamable HTTP, stdio, or in-process).
2. `build_chatgpt_mcp_connector_config`: generates ChatGPT Remote MCP connector instructions
   and OpenAI Responses API `{"type": "mcp", ...}` snippet.
3. `build_openai_actions_openapi_schema`: generates an OpenAPI 3.1.0 schema backed by
   `POST /api/mcp/openai/actions/{tool_name}` with Bearer auth for ChatGPT Custom GPT Actions.
"""

from __future__ import annotations

import json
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

DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"

OPENAI_MCP_SYSTEM_PROMPT = _build_default_mcp_system_prompt("ChatGPT")


class OpenAIMCPConfigError(RuntimeError):
    """Raised when the agent or provider credential is unavailable."""


@dataclass(frozen=True)
class OpenAIMCPConfig:
    api_key: str = field(repr=False)
    model: str
    base_url: str
    timeout_seconds: float


def resolve_openai_config(*, local_credentials: bool = False) -> OpenAIMCPConfig:
    raw_timeout = os.getenv("MCP_LLM_TIMEOUT_SECONDS", "20.0").strip()
    try:
        timeout = max(1.0, min(60.0, float(raw_timeout)))
    except ValueError:
        timeout = 20.0
    base_url = (
        os.getenv("OPENAI_BASE_URL", DEFAULT_OPENAI_BASE_URL).strip().rstrip("/")
        or DEFAULT_OPENAI_BASE_URL
    )
    return OpenAIMCPConfig(
        api_key=(
            os.getenv("OPENAI_API_KEY", "").strip()
            if local_credentials
            else resolve_provider_api_key("openai")
        ),
        model=os.getenv("OPENAI_MODEL", DEFAULT_OPENAI_MODEL).strip()
        or DEFAULT_OPENAI_MODEL,
        base_url=base_url,
        timeout_seconds=timeout,
    )


def get_openai_provider_status() -> dict[str, Any]:
    cfg = resolve_openai_config()
    return {
        "provider": "openai",
        "label": "OpenAI ChatGPT",
        "configured": bool(cfg.api_key),
        "model": cfg.model,
        "env_key": "OPENAI_API_KEY",
    }


def mcp_tools_to_openai_chat_tools(tools: list[MCPToolSpec]) -> list[dict[str, Any]]:
    """Convert MCP tool specs into OpenAI Chat Completions `tools` definitions."""
    return [
        {
            "type": "function",
            "function": {
                "name": spec.name,
                "description": spec.description,
                "parameters": spec.input_schema,
            },
        }
        for spec in tools
    ]


def _build_openai_messages(
    history: list[dict[str, str]] | None,
    user_message: str,
    system_prompt: str,
) -> list[dict[str, Any]]:
    messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
    for item in history or []:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        content = str(item.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content})
    clean_user = user_message.strip()
    if clean_user:
        messages.append({"role": "user", "content": clean_user})
    return messages


class OpenAIMCPAgentClient:
    """Runs an OpenAI `/v1/chat/completions` tool loop over any `TwiggyMCPClientSession`."""

    def __init__(
        self,
        mcp_session: TwiggyMCPClientSession,
        *,
        config: OpenAIMCPConfig | None = None,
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
            raise OpenAIMCPConfigError("Twiggy built-in MCP chat is unavailable.")
        config = self._config or resolve_openai_config()
        if not config.api_key:
            raise OpenAIMCPConfigError(
                "OpenAI API credentials are unavailable."
            )

        if not self._session.initialized:
            self._session.initialize()
        tool_specs = self._session.list_tools()
        openai_tools = mcp_tools_to_openai_chat_tools(tool_specs)
        messages = _build_openai_messages(
            history,
            user_message,
            system_prompt or OPENAI_MCP_SYSTEM_PROMPT,
        )
        if len(messages) < 2:
            raise ValueError("user_message must not be empty.")

        endpoint = f"{config.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {config.api_key}",
            "Content-Type": "application/json",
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
                    "messages": messages,
                    "tools": openai_tools,
                    "tool_choice": "auto",
                    "temperature": 0.2,
                }
                resp = client.post(endpoint, headers=headers, json=body)
                if resp.status_code >= 400:
                    raise RuntimeError(
                        f"OpenAI API error HTTP {resp.status_code}"
                    )
                data = resp.json()
                choices = data.get("choices") or []
                if not choices or not isinstance(choices[0], dict):
                    raise ValueError("Malformed OpenAI response: missing choices.")
                message = choices[0].get("message") or {}
                content = message.get("content")
                if isinstance(content, str):
                    final_text = content.strip()
                elif isinstance(content, list):
                    final_text = "\n".join(
                        str(part.get("text") or "").strip()
                        for part in content
                        if isinstance(part, dict)
                    ).strip()

                tool_calls = message.get("tool_calls") or []
                if not isinstance(tool_calls, list) or not tool_calls:
                    break

                messages.append(
                    {
                        "role": "assistant",
                        "content": content,
                        "tool_calls": tool_calls,
                    }
                )
                for tc in tool_calls:
                    if not isinstance(tc, dict):
                        continue
                    tc_id = str(tc.get("id") or "")
                    fn_obj = tc.get("function") or {}
                    fn_name = str(fn_obj.get("name") or "")
                    raw_args = fn_obj.get("arguments")
                    parsed_args: dict[str, Any]
                    parse_error: str | None = None
                    if isinstance(raw_args, dict):
                        parsed_args = raw_args
                    elif isinstance(raw_args, str) and raw_args.strip():
                        try:
                            loaded = json.loads(raw_args)
                            if isinstance(loaded, dict):
                                parsed_args = loaded
                            else:
                                parsed_args = {}
                                parse_error = "Tool arguments must be a JSON object."
                        except json.JSONDecodeError as exc:
                            parsed_args = {}
                            parse_error = f"Malformed JSON tool arguments: {exc.msg}"
                    else:
                        parsed_args = {}

                    if parse_error is not None:
                        err_obj = {"error": parse_error, "code": "invalid_arguments"}
                        call_rec = MCPToolCallRecord(
                            tool_name=fn_name,
                            arguments={},
                            result_text=json.dumps(err_obj),
                            result_data=err_obj,
                            is_error=True,
                        )
                    else:
                        call_rec = self._session.call_tool(fn_name, parsed_args)

                    all_tool_calls.append(call_rec)
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc_id,
                            "content": call_rec.result_text,
                        }
                    )

        if not final_text and all_tool_calls:
            final_text = "Completed the requested Twiggy MCP actions."

        return MCPAgentRunResult(
            provider="openai",
            model=config.model,
            reply=final_text,
            tool_calls=all_tool_calls,
            rounds=rounds,
            protocol_version=self._session.protocol_version,
        )


def build_chatgpt_mcp_connector_config(
    mcp_http_url: str,
    mcp_sse_url: str,
    openapi_url: str,
    token_placeholder: str = "YOUR_TWIGGY_MCP_TOKEN",
) -> dict[str, Any]:
    """Generate ChatGPT Remote MCP, OpenAI Responses API MCP, and Custom GPT Actions configs."""
    return {
        "chatgpt_remote_mcp": {
            "name": "Twiggy Customer MCP",
            "mcp_server_url": mcp_http_url,
            "legacy_sse_url": mcp_sse_url,
            "authentication": "Bearer Token",
            "authorization_header": f"Bearer {token_placeholder}",
            "note": (
                "For ChatGPT web Connectors / Developer Mode, expose this server via HTTPS "
                "(e.g. ngrok/cloudflared tunnel in dev) and paste the MCP Server URL."
            ),
        },
        "openai_responses_api_tool": {
            "type": "mcp",
            "server_label": "twiggy",
            "server_url": mcp_http_url,
            "headers": {
                "Authorization": f"Bearer {token_placeholder}",
            },
            "require_approval": {
                "always": {
                    "tool_names": ["place_order", "cancel_order"],
                }
            },
        },
        "chatgpt_custom_gpt_actions": {
            "openapi_schema_url": openapi_url,
            "auth_type": "API Key (Bearer)",
            "token_placeholder": token_placeholder,
        },
    }


def build_openai_actions_openapi_schema(
    base_url: str,
    tools: list[MCPToolSpec],
    *,
    action_path_prefix: str = "/api/mcp/openai/actions",
    require_bearer_header: bool = True,
) -> dict[str, Any]:
    """Build an OpenAPI 3.1.0 schema exposing all customer MCP tools for ChatGPT Custom GPT Actions."""
    clean_base = base_url.rstrip("/")
    clean_prefix = action_path_prefix.rstrip("/")
    paths: dict[str, Any] = {}
    for spec in tools:
        operation: dict[str, Any] = {
            "operationId": spec.name,
            "summary": spec.name.replace("_", " ").title(),
            "description": spec.description,
            "requestBody": {
                "required": False,
                "content": {
                    "application/json": {
                        "schema": spec.input_schema,
                    }
                },
            },
            "responses": {
                "200": {
                    "description": "Structured MCP tool execution result.",
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "properties": {
                                    "tool_name": {"type": "string"},
                                    "is_error": {"type": "boolean"},
                                    "result": {"type": "object"},
                                },
                            }
                        }
                    },
                },
                "401": {"description": "Missing, invalid, expired, or revoked MCP token."},
                "403": {"description": "Tool not authorized for this account."},
            },
        }
        if require_bearer_header:
            operation["security"] = [{"BearerAuth": []}]
        paths[f"{clean_prefix}/{spec.name}"] = {"post": operation}

    schema: dict[str, Any] = {
        "openapi": "3.1.0",
        "info": {
            "title": "Twiggy Customer MCP Actions",
            "version": "1.0.0",
            "description": (
                "Personal customer actions for Twiggy food ordering. All operations run strictly "
                "inside the authenticated MCP token owner's personal customer context. "
                "Safety gate: place_order and cancel_order require confirm=true."
            ),
        },
        "servers": [{"url": clean_base}],
        "paths": paths,
    }
    if require_bearer_header:
        schema["components"] = {
            "securitySchemes": {
                "BearerAuth": {
                    "type": "http",
                    "scheme": "bearer",
                    "bearerFormat": "twg_mcp_token",
                }
            }
        }
        schema["security"] = [{"BearerAuth": []}]
    return schema
