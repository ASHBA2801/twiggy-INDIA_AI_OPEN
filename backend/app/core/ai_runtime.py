"""Database-backed runtime controls for server-run AI agents and credentials."""

from __future__ import annotations

import os
import re
import sqlite3
from datetime import datetime, timezone
from typing import Any, Literal

from cryptography.fernet import Fernet, InvalidToken
from psycopg import Error as PostgresError
from pydantic import BaseModel

from app.database.db import get_connection

ProviderName = Literal["gemini", "openrouter", "anthropic", "openai"]
AgentName = Literal["genie", "mcp"]
KeySource = Literal["environment", "managed", "removed"]

PROVIDERS: dict[ProviderName, tuple[AgentName, ...]] = {
    "gemini": ("genie", "mcp"),
    "openrouter": ("genie",),
    "anthropic": ("mcp",),
    "openai": ("mcp",),
}
AGENTS: tuple[AgentName, ...] = ("genie", "mcp")
MASTER_KEY_ENV = "TWIGGY_AI_KEY_ENCRYPTION_KEY"
_DATABASE_ERRORS = (sqlite3.Error, PostgresError, OSError, RuntimeError)


class AIControlUnavailable(RuntimeError):
    """Raised when stored controls cannot be accessed safely."""


class AIKeyManagementUnavailable(RuntimeError):
    """Raised when the deployment has no valid encryption key."""


class ProviderStatus(BaseModel):
    provider: ProviderName
    enabled: bool
    configured: bool
    key_source: KeySource
    updated_at: str | None
    agents: tuple[AgentName, ...]


class AgentStatus(BaseModel):
    agent: AgentName
    enabled: bool
    updated_at: str | None


def _cipher() -> Fernet | None:
    raw = os.getenv(MASTER_KEY_ENV, "").strip()
    if re.fullmatch(r"[A-Za-z0-9_-]{43}=", raw) is None:
        return None
    try:
        return Fernet(raw.encode("ascii"))
    except ValueError:
        return None


def key_management_available() -> bool:
    return _cipher() is not None


def _key_for_row(provider: ProviderName, row: Any) -> str:
    source = row["key_source"] if row is not None else "environment"
    if source == "environment":
        return os.getenv(f"{provider.upper()}_API_KEY", "").strip()
    if source != "managed":
        return ""
    cipher = _cipher()
    if cipher is None:
        return ""
    try:
        decoded = cipher.decrypt(row["encrypted_key"].encode("ascii")).decode("ascii")
    except (InvalidToken, ValueError):
        return ""
    prefix = f"{provider}:"
    if not decoded.startswith(prefix):
        return ""
    return decoded[len(prefix) :]


def resolve_provider_api_key(provider: ProviderName) -> str:
    """Return the effective credential, or an empty string when unavailable."""
    try:
        with get_connection() as conn:
            row = conn.execute(
                "SELECT enabled, key_source, encrypted_key FROM admin_ai_provider_config WHERE provider = ?",
                (provider,),
            ).fetchone()
    except _DATABASE_ERRORS:
        return ""
    if row is not None and not row["enabled"]:
        return ""
    return _key_for_row(provider, row)


def _provider_status(provider: ProviderName, row: Any) -> ProviderStatus:
    return ProviderStatus(
        provider=provider,
        enabled=bool(row["enabled"]) if row is not None else True,
        configured=bool(_key_for_row(provider, row)),
        key_source=row["key_source"] if row is not None else "environment",
        updated_at=row["updated_at"] if row is not None else None,
        agents=PROVIDERS[provider],
    )


def list_provider_statuses() -> list[ProviderStatus]:
    try:
        with get_connection() as conn:
            rows = {
                row["provider"]: row
                for row in conn.execute("SELECT * FROM admin_ai_provider_config").fetchall()
            }
    except _DATABASE_ERRORS:
        raise AIControlUnavailable from None
    return [_provider_status(provider, rows.get(provider)) for provider in PROVIDERS]


def set_provider_enabled(provider: ProviderName, enabled: bool) -> ProviderStatus:
    try:
        with get_connection() as conn:
            row = conn.execute(
                """
                INSERT INTO admin_ai_provider_config (provider, enabled, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT (provider) DO UPDATE SET
                    enabled = EXCLUDED.enabled, updated_at = EXCLUDED.updated_at
                RETURNING *
                """,
                (provider, enabled, datetime.now(timezone.utc).isoformat()),
            ).fetchone()
    except _DATABASE_ERRORS:
        raise AIControlUnavailable from None
    return _provider_status(provider, row)


def set_provider_key(
    provider: ProviderName,
    source: KeySource,
    *,
    api_key: str | None = None,
) -> ProviderStatus:
    encrypted_key = None
    if source == "managed":
        cipher = _cipher()
        if cipher is None or api_key is None:
            raise AIKeyManagementUnavailable
        encrypted_key = cipher.encrypt(f"{provider}:{api_key}".encode("ascii")).decode("ascii")
    try:
        with get_connection() as conn:
            row = conn.execute(
                """
                INSERT INTO admin_ai_provider_config (provider, key_source, encrypted_key, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT (provider) DO UPDATE SET
                    key_source = EXCLUDED.key_source, encrypted_key = EXCLUDED.encrypted_key,
                    updated_at = EXCLUDED.updated_at
                RETURNING *
                """,
                (provider, source, encrypted_key, datetime.now(timezone.utc).isoformat()),
            ).fetchone()
    except _DATABASE_ERRORS:
        raise AIControlUnavailable from None
    return _provider_status(provider, row)


def _agent_status(agent: AgentName, row: Any) -> AgentStatus:
    return AgentStatus(
        agent=agent,
        enabled=bool(row["enabled"]) if row is not None else True,
        updated_at=row["updated_at"] if row is not None else None,
    )


def list_agent_statuses() -> list[AgentStatus]:
    try:
        with get_connection() as conn:
            rows = {
                row["agent"]: row
                for row in conn.execute("SELECT * FROM admin_ai_agent_config").fetchall()
            }
    except _DATABASE_ERRORS:
        raise AIControlUnavailable from None
    return [_agent_status(agent, rows.get(agent)) for agent in AGENTS]


def is_agent_enabled(agent: AgentName) -> bool:
    try:
        with get_connection() as conn:
            row = conn.execute(
                "SELECT enabled FROM admin_ai_agent_config WHERE agent = ?", (agent,)
            ).fetchone()
    except _DATABASE_ERRORS:
        return False
    return row is None or bool(row["enabled"])


def set_agent_enabled(agent: AgentName, enabled: bool) -> AgentStatus:
    try:
        with get_connection() as conn:
            row = conn.execute(
                """
                INSERT INTO admin_ai_agent_config (agent, enabled, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT (agent) DO UPDATE SET
                    enabled = EXCLUDED.enabled, updated_at = EXCLUDED.updated_at
                RETURNING *
                """,
                (agent, enabled, datetime.now(timezone.utc).isoformat()),
            ).fetchone()
    except _DATABASE_ERRORS:
        raise AIControlUnavailable from None
    return _agent_status(agent, row)
