"""Environment-driven application configuration.

Loads variables from `backend/.env` (if present) via `python-dotenv` without
overriding already-set OS environment variables. Copy `backend/.env.example`
to `backend/.env` for local development.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from dotenv import load_dotenv

_BACKEND_ROOT = Path(__file__).resolve().parents[2]
_ENV_FILE = _BACKEND_ROOT / ".env"

if _ENV_FILE.exists():
    load_dotenv(dotenv_path=_ENV_FILE, override=False)


def _parse_cors_origins(raw: str) -> tuple[str, ...]:
    return tuple(origin.strip() for origin in raw.split(",") if origin.strip())


def _parse_admin_user_ids(raw: str) -> frozenset[str]:
    try:
        return frozenset(str(UUID(entry.strip())) for entry in raw.split(",") if entry.strip())
    except ValueError:
        raise ValueError("TWIGGY_ADMIN_USER_IDS must contain only comma-separated user UUIDs.") from None


@dataclass(frozen=True)
class Settings:
    app_name: str = "Twiggy"
    environment: str = os.getenv("TWIGGY_ENV", "development")
    api_prefix: str = "/api"
    secret_key: str = os.getenv("TWIGGY_SECRET_KEY", "")
    admin_user_ids: frozenset[str] = _parse_admin_user_ids(os.getenv("TWIGGY_ADMIN_USER_IDS", ""))
    access_token_ttl_seconds: int = int(
        os.getenv("TWIGGY_TOKEN_TTL_SECONDS", "31536000")
    )
    session_idle_timeout_seconds: int = int(
        os.getenv("TWIGGY_SESSION_IDLE_TIMEOUT_SECONDS", "2592000")
    )
    session_max_active: int = int(
        os.getenv("TWIGGY_SESSION_MAX_ACTIVE", "10")
    )
    google_client_id: str = os.getenv("GOOGLE_CLIENT_ID", "")
    google_client_secret: str = os.getenv("GOOGLE_CLIENT_SECRET", "")
    google_redirect_uri: str = os.getenv("GOOGLE_REDIRECT_URI", "")
    cache_default_ttl_seconds: int = int(
        os.getenv("TWIGGY_CACHE_TTL_SECONDS", "30")
    )
    cache_max_entries: int = int(
        os.getenv("TWIGGY_CACHE_MAX_ENTRIES", "2048")
    )
    database_url: str = os.getenv("DATABASE_URL", "")
    database_path: str = os.getenv("TWIGGY_DB_PATH", "")
    google_maps_api_key: str = os.getenv(
        "GOOGLE_MAPS_API_KEY", os.getenv("NEXT_PUBLIC_GOOGLE_MAPS_API_KEY", "")
    )
    gemini_api_key: str = os.getenv("GEMINI_API_KEY", "")
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite")
    openrouter_api_key: str = os.getenv("OPENROUTER_API_KEY", "")
    openrouter_model: str = os.getenv(
        "OPENROUTER_MODEL", "google/gemini-2.5-flash-lite"
    )
    genie_llm_timeout_seconds: float = float(
        os.getenv("GENIE_LLM_TIMEOUT_SECONDS", "6.0")
    )
    # External MCP client agent configuration (server-side only; resolved dynamically at runtime)
    anthropic_api_key: str = os.getenv("ANTHROPIC_API_KEY", "")
    anthropic_model: str = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-20250514")
    gemini_mcp_model: str = os.getenv("GEMINI_MCP_MODEL", "gemini-2.5-flash")
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    openai_model: str = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    mcp_llm_timeout_seconds: float = float(
        os.getenv("MCP_LLM_TIMEOUT_SECONDS", "20.0")
    )
    # Razorpay Test Payments Portal configuration (optional; falls back to built-in test portal)
    razorpay_key_id: str = os.getenv("RAZORPAY_KEY_ID", "")
    razorpay_key_secret: str = os.getenv("RAZORPAY_KEY_SECRET", "")
    cors_origins: tuple[str, ...] = _parse_cors_origins(
        os.getenv(
            "TWIGGY_CORS_ORIGINS",
            "http://127.0.0.1:3000,http://localhost:3000",
        )
    )

    @property
    def is_postgres(self) -> bool:
        return bool(self.database_url)


settings = Settings()
