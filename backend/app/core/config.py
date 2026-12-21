import os
from dataclasses import dataclass
from pathlib import Path

_BACKEND_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    app_name: str = "Twiggy"
    environment: str = os.getenv("TWIGGY_ENV", "development")
    api_prefix: str = "/api"
    secret_key: str = os.getenv(
        "TWIGGY_SECRET_KEY", "twiggy-local-dev-secret-change-in-production"
    )
    access_token_ttl_seconds: int = int(
        os.getenv("TWIGGY_TOKEN_TTL_SECONDS", "86400")
    )
    database_path: str = os.getenv(
        "TWIGGY_DB_PATH", str(_BACKEND_ROOT / "twiggy.sqlite3")
    )
    cors_origins: tuple[str, ...] = tuple(
        origin.strip()
        for origin in os.getenv(
            "TWIGGY_CORS_ORIGINS",
            "http://127.0.0.1:3000,http://localhost:3000",
        ).split(",")
        if origin.strip()
    )


settings = Settings()
