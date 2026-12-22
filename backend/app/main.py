from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.agent.router import router as genie_router
from app.core.config import settings
from app.database.db import init_db
from app.database.seed import seed_db
from app.mcp.router import router as mcp_router
from app.modules.auth.router import router as auth_router
from app.modules.carts.router import router as carts_router
from app.modules.customers.router import router as customers_router
from app.modules.delivery_partners.router import router as delivery_partner_router
from app.modules.orders.router import router as orders_router
from app.modules.restaurants.portal_router import router as restaurant_portal_router
from app.modules.restaurants.router import router as restaurants_router
from app.modules.support.router import router as support_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    seed_db()
    yield


def create_app() -> FastAPI:
    app = FastAPI(title=settings.app_name, lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "phase": "delivery-partner-portal"}

    # Auth + Customer domain + Restaurant Owner/Handler + Delivery Partner portals
    app.include_router(auth_router, prefix=settings.api_prefix)
    app.include_router(restaurants_router, prefix=settings.api_prefix)
    app.include_router(restaurant_portal_router, prefix=settings.api_prefix)
    app.include_router(delivery_partner_router, prefix=settings.api_prefix)
    app.include_router(customers_router, prefix=settings.api_prefix)
    app.include_router(carts_router, prefix=settings.api_prefix)
    app.include_router(orders_router, prefix=settings.api_prefix)
    app.include_router(support_router, prefix=settings.api_prefix)
    app.include_router(genie_router, prefix=settings.api_prefix)
    app.include_router(mcp_router, prefix=settings.api_prefix)

    return app


app = create_app()
