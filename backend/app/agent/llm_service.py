"""Genie LLM provider service: Gemini Flash-Lite primary with OpenRouter failsafe.

Provider credentials are resolved at call time from server runtime settings.

When neither provider is configured or both fail/timeout, the orchestrator returns
`(None, fallback_triggered, errors)` so `app.agent.router` seamlessly uses the
deterministic DB-grounded recommendation & filtering engine.

[Planned] Future Genie capabilities to layer on top of this service:
- Profile-based automated orders & daily meal habit scheduling
- Customer query/support handling, returns, refunds, and complaint management
- Delivery Partner portal health/fitness rest & refreshment recommendations
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx

from app.core.ai_runtime import is_agent_enabled, resolve_provider_api_key

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"
OPENROUTER_CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"

DEFAULT_GEMINI_MODEL = "gemini-3.1-flash-lite"
GEMINI_FALLBACK_MODELS: tuple[str, ...] = (
    "gemini-2.5-flash-lite",
    "gemini-2.0-flash-lite",
)

DEFAULT_OPENROUTER_MODEL = "google/gemini-2.5-flash-lite"
OPENROUTER_FALLBACK_MODEL = "openrouter/free"


@dataclass(frozen=True)
class LLMConfig:
    gemini_api_key: str = field(repr=False)
    gemini_model: str
    openrouter_api_key: str = field(repr=False)
    openrouter_model: str
    timeout_seconds: float


@dataclass(frozen=True)
class LLMDecisionResult:
    provider: Literal["gemini", "openrouter"]
    model: str
    payload: dict[str, Any]
    fallback_triggered: bool = False
    errors: list[str] = field(default_factory=list)


def resolve_llm_config() -> LLMConfig:
    """Resolve current provider credentials and deployment model defaults."""
    raw_timeout = os.getenv("GENIE_LLM_TIMEOUT_SECONDS", "6.0").strip()
    try:
        timeout = max(0.5, min(30.0, float(raw_timeout)))
    except ValueError:
        timeout = 6.0
    return LLMConfig(
        gemini_api_key=resolve_provider_api_key("gemini"),
        gemini_model=os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip()
        or DEFAULT_GEMINI_MODEL,
        openrouter_api_key=resolve_provider_api_key("openrouter"),
        openrouter_model=os.getenv(
            "OPENROUTER_MODEL", DEFAULT_OPENROUTER_MODEL
        ).strip()
        or DEFAULT_OPENROUTER_MODEL,
        timeout_seconds=timeout,
    )


def get_llm_provider_status() -> dict[str, Any]:
    """Return non-sensitive provider configuration status for the Genie UI."""
    cfg = resolve_llm_config()
    gemini_ok = bool(cfg.gemini_api_key)
    openrouter_ok = bool(cfg.openrouter_api_key)
    if gemini_ok and openrouter_ok:
        mode = "gemini_with_openrouter_failsafe"
    elif gemini_ok:
        mode = "gemini_only"
    elif openrouter_ok:
        mode = "openrouter_only"
    else:
        mode = "local_fallback"
    return {
        "gemini_configured": gemini_ok,
        "primary_model": cfg.gemini_model,
        "openrouter_configured": openrouter_ok,
        "failsafe_model": cfg.openrouter_model,
        "active_mode": mode,
    }


def _dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        clean = item.strip()
        if clean and clean not in seen:
            seen.add(clean)
            out.append(clean)
    return out


def extract_json_object(raw_text: str) -> dict[str, Any]:
    """Parse a JSON object from model text, tolerating optional markdown code fences."""
    text = raw_text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text).strip()

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise ValueError("No JSON object found in LLM response.")
        parsed = json.loads(text[start : end + 1])

    if not isinstance(parsed, dict):
        raise ValueError("Expected top-level JSON object from LLM response.")
    return parsed


def _build_multiturn_messages_from_prompt(
    user_prompt: str,
) -> list[dict[str, str]]:
    """Extract `recent_history` turns from JSON user_prompt if present."""
    try:
        parsed = json.loads(user_prompt)
    except (json.JSONDecodeError, TypeError):
        return []
    if not isinstance(parsed, dict):
        return []
    raw_history = parsed.get("recent_history")
    if not isinstance(raw_history, list):
        return []
    turns: list[dict[str, str]] = []
    for item in raw_history:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        content = str(item.get("content", "")).strip()
        if role in ("user", "assistant") and content:
            turns.append({"role": role, "content": content[:600]})
    return turns[-12:]


def call_gemini_json(
    system_prompt: str,
    user_prompt: str,
    config: LLMConfig,
    transport: httpx.BaseTransport | None = None,
) -> tuple[str, dict[str, Any]]:
    """Invoke Google Gemini generateContent with Flash-Lite model chain on 404 only."""
    candidates = _dedupe([config.gemini_model, *GEMINI_FALLBACK_MODELS])
    headers = {
        "x-goog-api-key": config.gemini_api_key,
        "Content-Type": "application/json",
    }

    history_turns = _build_multiturn_messages_from_prompt(user_prompt)
    gemini_contents: list[dict[str, Any]] = []
    for turn in history_turns:
        g_role = "model" if turn["role"] == "assistant" else "user"
        if not gemini_contents and g_role != "user":
            continue
        if gemini_contents and gemini_contents[-1]["role"] == g_role:
            gemini_contents[-1]["parts"][0]["text"] += f"\n{turn['content']}"
        else:
            gemini_contents.append({"role": g_role, "parts": [{"text": turn["content"]}]})
    if gemini_contents and gemini_contents[-1]["role"] == "user":
        gemini_contents[-1]["parts"][0]["text"] += f"\n\n{user_prompt}"
    else:
        gemini_contents.append({"role": "user", "parts": [{"text": user_prompt}]})

    body = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": gemini_contents,
        "generationConfig": {
            "temperature": 0.2,
            "maxOutputTokens": 600,
            "responseMimeType": "application/json",
        },
    }

    last_error = "Gemini call failed"
    with httpx.Client(timeout=config.timeout_seconds, transport=transport) as client:
        for idx, model in enumerate(candidates):
            url = f"{GEMINI_API_BASE}/{model}:generateContent"
            resp = client.post(url, headers=headers, json=body)
            if resp.status_code == 404 and idx < len(candidates) - 1:
                last_error = f"gemini:{model}:http_404"
                continue
            if resp.status_code >= 400:
                raise RuntimeError(f"gemini:{model}:http_{resp.status_code}")

            data = resp.json()
            try:
                parts = data["candidates"][0]["content"]["parts"]
                text = "".join(
                    str(part.get("text", ""))
                    for part in parts
                    if isinstance(part, dict)
                )
            except (KeyError, IndexError, TypeError) as exc:
                raise ValueError(f"gemini:{model}:malformed_response") from exc

            return model, extract_json_object(text)

    raise RuntimeError(last_error)


def call_openrouter_json(
    system_prompt: str,
    user_prompt: str,
    config: LLMConfig,
    transport: httpx.BaseTransport | None = None,
) -> tuple[str, dict[str, Any]]:
    """Invoke OpenRouter chat completions failsafe (retries openrouter/free on 404/402)."""
    candidates = _dedupe([config.openrouter_model, OPENROUTER_FALLBACK_MODEL])
    headers = {
        "Authorization": f"Bearer {config.openrouter_api_key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "http://127.0.0.1:3000",
        "X-Title": "Twiggy Genie",
    }

    last_error = "OpenRouter call failed"
    history_turns = _build_multiturn_messages_from_prompt(user_prompt)
    messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
    for turn in history_turns:
        messages.append({"role": turn["role"], "content": turn["content"]})
    messages.append({"role": "user", "content": user_prompt})

    with httpx.Client(timeout=config.timeout_seconds, transport=transport) as client:
        for idx, model in enumerate(candidates):
            body = {
                "model": model,
                "messages": messages,
                "temperature": 0.2,
                "max_tokens": 600,
                "response_format": {"type": "json_object"},
            }
            resp = client.post(OPENROUTER_CHAT_URL, headers=headers, json=body)
            if resp.status_code in (402, 404) and idx < len(candidates) - 1:
                last_error = f"openrouter:{model}:http_{resp.status_code}"
                continue
            if resp.status_code >= 400:
                raise RuntimeError(f"openrouter:{model}:http_{resp.status_code}")

            data = resp.json()
            try:
                content = data["choices"][0]["message"]["content"]
                if isinstance(content, list):
                    text = "".join(
                        str(item.get("text", ""))
                        for item in content
                        if isinstance(item, dict)
                    )
                else:
                    text = str(content)
            except (KeyError, IndexError, TypeError) as exc:
                raise ValueError(f"openrouter:{model}:malformed_response") from exc

            return model, extract_json_object(text)

    raise RuntimeError(last_error)


def generate_genie_llm_decision(
    system_prompt: str,
    user_prompt: str,
    transport: httpx.BaseTransport | None = None,
) -> tuple[LLMDecisionResult | None, bool, list[str]]:
    """Call Gemini primary; on error/rate-limit/timeout/unset key, fail over to OpenRouter.

    Returns `(decision_or_none, fallback_triggered, safe_error_summaries)`.
    """
    if not is_agent_enabled("genie"):
        return None, True, []
    cfg = resolve_llm_config()
    errors: list[str] = []
    fallback_triggered = False

    if cfg.gemini_api_key:
        try:
            model_used, payload = call_gemini_json(
                system_prompt, user_prompt, cfg, transport=transport
            )
            return (
                LLMDecisionResult(
                    provider="gemini",
                    model=model_used,
                    payload=payload,
                    fallback_triggered=False,
                    errors=[],
                ),
                False,
                [],
            )
        except Exception as exc:
            errors.append(f"gemini_failed:{type(exc).__name__}")
            fallback_triggered = True
    else:
        fallback_triggered = True

    if cfg.openrouter_api_key:
        try:
            model_used, payload = call_openrouter_json(
                system_prompt, user_prompt, cfg, transport=transport
            )
            return (
                LLMDecisionResult(
                    provider="openrouter",
                    model=model_used,
                    payload=payload,
                    fallback_triggered=True,
                    errors=errors,
                ),
                True,
                errors,
            )
        except Exception as exc:
            errors.append(f"openrouter_failed:{type(exc).__name__}")

    return None, fallback_triggered, errors
