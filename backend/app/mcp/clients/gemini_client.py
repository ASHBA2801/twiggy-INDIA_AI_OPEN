"""Google Gemini (`generateContent` function calling) MCP client adapter & CLI config builder.

Connects Gemini to Twiggy's Customer MCP Server through `TwiggyMCPClientSession`:
- Sends API key strictly via the `x-goog-api-key` header (never in URL query strings).
- Sanitizes JSON Schemas recursively for Gemini `functionDeclarations` (strips `$schema`,
  `additionalProperties`, and unsupported keywords).
- Preserves model `content` parts verbatim (including `thought` and `thoughtSignature`).
- Falls back across configured Gemini model candidates on HTTP 404 only.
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

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
DEFAULT_GEMINI_MCP_MODEL = "gemini-2.5-flash"
GEMINI_MCP_FALLBACK_MODELS: tuple[str, ...] = (
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash",
)

GEMINI_MCP_SYSTEM_PROMPT = _build_default_mcp_system_prompt("Gemini")

_ALLOWED_SCHEMA_KEYS = {
    "type",
    "description",
    "properties",
    "required",
    "enum",
    "items",
    "nullable",
}


class GeminiMCPConfigError(RuntimeError):
    """Raised when the agent or provider credential is unavailable."""


@dataclass(frozen=True)
class GeminiMCPConfig:
    api_key: str = field(repr=False)
    model: str
    fallback_models: tuple[str, ...]
    timeout_seconds: float


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        clean = item.strip()
        if clean and clean not in seen:
            seen.add(clean)
            out.append(clean)
    return out


def resolve_gemini_mcp_config(*, local_credentials: bool = False) -> GeminiMCPConfig:
    raw_timeout = os.getenv("MCP_LLM_TIMEOUT_SECONDS", "20.0").strip()
    try:
        timeout = max(1.0, min(60.0, float(raw_timeout)))
    except ValueError:
        timeout = 20.0
    primary = (
        os.getenv("GEMINI_MCP_MODEL", DEFAULT_GEMINI_MCP_MODEL).strip()
        or DEFAULT_GEMINI_MCP_MODEL
    )
    genie_model = os.getenv("GEMINI_MODEL", "").strip()
    fallbacks = tuple(
        _dedupe(
            [
                *([genie_model] if genie_model else []),
                *GEMINI_MCP_FALLBACK_MODELS,
            ]
        )
    )
    return GeminiMCPConfig(
        api_key=(
            os.getenv("GEMINI_API_KEY", "").strip()
            if local_credentials
            else resolve_provider_api_key("gemini")
        ),
        model=primary,
        fallback_models=fallbacks,
        timeout_seconds=timeout,
    )


def get_gemini_provider_status() -> dict[str, Any]:
    cfg = resolve_gemini_mcp_config()
    return {
        "provider": "gemini",
        "label": "Gemini (Google)",
        "configured": bool(cfg.api_key),
        "model": cfg.model,
        "env_key": "GEMINI_API_KEY",
    }


def _sanitize_schema_for_gemini(schema: Any) -> dict[str, Any]:
    """Recursively convert MCP JSON Schema into Gemini-compatible OpenAPI subset."""
    if not isinstance(schema, dict):
        return {"type": "object"}

    result: dict[str, Any] = {}

    # Handle nullable union types like {"type": ["string", "null"]} or {"anyOf": [...]}
    raw_type = schema.get("type")
    if isinstance(raw_type, list):
        non_null = [t for t in raw_type if t != "null"]
        if len(non_null) < len(raw_type):
            result["nullable"] = True
        if non_null:
            result["type"] = str(non_null[0])
    elif isinstance(raw_type, str):
        result["type"] = raw_type

    if "anyOf" in schema and isinstance(schema["anyOf"], list):
        non_null_branches = [
            b for b in schema["anyOf"] if isinstance(b, dict) and b.get("type") != "null"
        ]
        if len(non_null_branches) < len(schema["anyOf"]):
            result["nullable"] = True
        if non_null_branches and "type" not in result:
            merged = _sanitize_schema_for_gemini(non_null_branches[0])
            result.update({k: v for k, v in merged.items() if k not in result})

    for key in _ALLOWED_SCHEMA_KEYS:
        if key in ("type", "nullable") or key not in schema:
            continue
        val = schema[key]
        if key == "properties" and isinstance(val, dict):
            result["properties"] = {
                str(prop_name): _sanitize_schema_for_gemini(prop_schema)
                for prop_name, prop_schema in val.items()
            }
        elif key == "items":
            result["items"] = _sanitize_schema_for_gemini(val)
        elif key == "required" and isinstance(val, list):
            result["required"] = [str(r) for r in val]
        elif key == "enum" and isinstance(val, list):
            result["enum"] = list(val)
        elif key == "description" and val is not None:
            result["description"] = str(val)

    if "type" not in result:
        result["type"] = "object" if "properties" in result else "string"

    return result


def mcp_tools_to_gemini_tools(tools: list[MCPToolSpec]) -> list[dict[str, Any]]:
    """Wrap sanitized MCP tool specs as Gemini `functionDeclarations`."""
    declarations: list[dict[str, Any]] = []
    for spec in tools:
        params = _sanitize_schema_for_gemini(spec.input_schema)
        decl: dict[str, Any] = {
            "name": spec.name,
            "description": spec.description,
        }
        # Gemini permits omitting parameters only when empty; keeping object schema is safest.
        decl["parameters"] = params
        declarations.append(decl)
    return [{"functionDeclarations": declarations}]


def _build_gemini_contents(
    history: list[dict[str, str]] | None, user_message: str
) -> list[dict[str, Any]]:
    contents: list[dict[str, Any]] = []

    def _append(role: str, text: str) -> None:
        clean = text.strip()
        if not clean:
            return
        g_role = "model" if role == "assistant" else "user"
        if not contents and g_role != "user":
            return
        if contents and contents[-1]["role"] == g_role:
            contents[-1]["parts"].append({"text": clean})
        else:
            contents.append({"role": g_role, "parts": [{"text": clean}]})

    for item in history or []:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        if role not in ("user", "assistant"):
            continue
        _append(role, str(item.get("content") or ""))

    _append("user", user_message)
    return contents


class GeminiMCPAgentClient:
    """Runs a Google Gemini function-calling loop over any `TwiggyMCPClientSession`."""

    def __init__(
        self,
        mcp_session: TwiggyMCPClientSession,
        *,
        config: GeminiMCPConfig | None = None,
        http_transport: httpx.BaseTransport | None = None,
        max_tool_rounds: int = 6,
    ) -> None:
        self._session = mcp_session
        self._config = config
        self._transport = http_transport
        self._max_tool_rounds = max(1, min(10, int(max_tool_rounds)))

    def _post_with_model_fallback(
        self,
        client: httpx.Client,
        config: GeminiMCPConfig,
        headers: dict[str, str],
        body: dict[str, Any],
    ) -> tuple[str, dict[str, Any]]:
        candidates = _dedupe([config.model, *config.fallback_models])
        last_error = "Gemini API request failed."
        for idx, model in enumerate(candidates):
            url = f"{GEMINI_API_BASE}/{model}:generateContent"
            resp = client.post(url, headers=headers, json=body)
            if resp.status_code == 404 and idx < len(candidates) - 1:
                last_error = f"gemini:{model}:http_404"
                continue
            if resp.status_code >= 400:
                raise RuntimeError(
                    f"Gemini API error HTTP {resp.status_code} ({model})"
                )
            return model, resp.json()
        raise RuntimeError(last_error)

    def run(
        self,
        user_message: str,
        *,
        history: list[dict[str, str]] | None = None,
        system_prompt: str | None = None,
    ) -> MCPAgentRunResult:
        if self._config is None and not is_agent_enabled("mcp"):
            raise GeminiMCPConfigError("Twiggy built-in MCP chat is unavailable.")
        config = self._config or resolve_gemini_mcp_config()
        if not config.api_key:
            raise GeminiMCPConfigError(
                "Gemini API credentials are unavailable."
            )

        if not self._session.initialized:
            self._session.initialize()
        tool_specs = self._session.list_tools()
        gemini_tools = mcp_tools_to_gemini_tools(tool_specs)
        contents = _build_gemini_contents(history, user_message)
        if not contents:
            raise ValueError("user_message must not be empty.")

        headers = {
            "x-goog-api-key": config.api_key,
            "Content-Type": "application/json",
        }
        all_tool_calls: list[MCPToolCallRecord] = []
        model_used = config.model
        rounds = 0
        final_text = ""

        with httpx.Client(
            timeout=config.timeout_seconds, transport=self._transport
        ) as client:
            for round_idx in range(1, self._max_tool_rounds + 1):
                rounds = round_idx
                body = {
                    "systemInstruction": {
                        "parts": [{"text": system_prompt or GEMINI_MCP_SYSTEM_PROMPT}]
                    },
                    "contents": contents,
                    "tools": gemini_tools,
                    "toolConfig": {"functionCallingConfig": {"mode": "AUTO"}},
                    "generationConfig": {"temperature": 0.2},
                }
                model_used, data = self._post_with_model_fallback(client, config, headers, body)
                candidates = data.get("candidates") or []
                if not candidates or not isinstance(candidates[0], dict):
                    raise ValueError("Malformed Gemini response: missing candidates.")
                content = candidates[0].get("content") or {}
                parts = content.get("parts") or []
                if not isinstance(parts, list):
                    raise ValueError("Malformed Gemini response: parts is not a list.")

                fn_calls: list[dict[str, Any]] = []
                text_parts: list[str] = []
                for part in parts:
                    if not isinstance(part, dict):
                        continue
                    if "functionCall" in part and isinstance(part["functionCall"], dict):
                        fn_calls.append(part["functionCall"])
                    elif "text" in part and not part.get("thought"):
                        text_parts.append(str(part.get("text") or ""))

                final_text = "\n".join(p.strip() for p in text_parts if p.strip()).strip()
                if not fn_calls:
                    break

                # Preserve model content verbatim (keeps `thought` and `thoughtSignature` fields).
                contents.append(
                    {
                        "role": content.get("role") or "model",
                        "parts": parts,
                    }
                )
                response_parts: list[dict[str, Any]] = []
                for fc in fn_calls:
                    fn_name = str(fc.get("name") or "")
                    raw_args = fc.get("args")
                    args = raw_args if isinstance(raw_args, dict) else {}
                    call_rec = self._session.call_tool(fn_name, args)
                    all_tool_calls.append(call_rec)
                    response_parts.append(
                        {
                            "functionResponse": {
                                "name": fn_name,
                                "response": {
                                    "result": (
                                        call_rec.result_data
                                        if call_rec.result_data is not None
                                        else call_rec.result_text
                                    ),
                                    "is_error": call_rec.is_error,
                                },
                            }
                        }
                    )
                contents.append({"role": "user", "parts": response_parts})

        if not final_text and all_tool_calls:
            final_text = "Completed the requested Twiggy MCP actions."

        return MCPAgentRunResult(
            provider="gemini",
            model=model_used,
            reply=final_text,
            tool_calls=all_tool_calls,
            rounds=rounds,
            protocol_version=self._session.protocol_version,
        )


def build_gemini_cli_config(
    mcp_http_url: str,
    repo_root: str,
    token_placeholder: str = "YOUR_TWIGGY_MCP_TOKEN",
) -> dict[str, Any]:
    """Generate `.gemini/settings.json` snippet for Gemini CLI with HTTP & stdio options."""
    script_path = f"{repo_root.rstrip('/\\')}/backend/scripts/mcp_stdio.py"
    return {
        "mcpServers": {
            "twiggy": {
                "httpUrl": mcp_http_url,
                "headers": {
                    "Authorization": f"Bearer {token_placeholder}",
                },
                "timeout": 30000,
            },
            "twiggy-stdio": {
                "command": "python",
                "args": [script_path],
                "env": {
                    "TWIGGY_MCP_TOKEN": token_placeholder,
                },
            },
        }
    }


def build_gemini_portable_config(personal_mcp_url: str) -> dict[str, Any]:
    """Generate a portable `.gemini/settings.json` using the personal zero-header MCP URL."""
    return {
        "mcpServers": {
            "twiggy": {
                "httpUrl": personal_mcp_url,
                "timeout": 30000,
            }
        }
    }
