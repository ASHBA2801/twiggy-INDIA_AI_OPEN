from fastapi import FastAPI

from app.core.config import settings


def create_app() -> FastAPI:
    app = FastAPI(title=settings.app_name)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "phase": "rbac-scaffolding"}

    # No placeholder /api/* routes are mounted: planned routes are documented in ARCHITECTURE.md.
    return app


app = create_app()
