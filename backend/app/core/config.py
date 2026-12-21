"""Application settings (scaffolding phase)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    app_name: str = "Twiggy"
    environment: str = "development"
    api_prefix: str = "/api"


settings = Settings()
