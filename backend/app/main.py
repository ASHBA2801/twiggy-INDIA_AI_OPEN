from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.agent.admin_router import router as admin_genie_router
from app.agent.crm_router import router as crm_genie_router
from app.agent.router import router as genie_router
from app.agent.restaurant_router import router as restaurant_genie_router
from app.agent.voice import router as genie_voice_router
from app.core.cache import NO_STORE_HEADERS
from app.core.config import settings
from app.database.db import init_db
from app.database.seed import seed_db
from app.mcp.crm_tokens import (
    agent_mcp_tokens_router as crm_agent_mcp_tokens_router,
    manager_mcp_tokens_router as crm_manager_mcp_tokens_router,
)
from app.mcp.router import router as mcp_router
from app.modules.admin.router import router as admin_router
from app.modules.auth.router import router as auth_router
from app.modules.cache.router import router as cache_router
from app.modules.carts.router import router as carts_router
from app.modules.crm.router import router as crm_router
from app.modules.customers.router import router as customers_router
from app.modules.delivery_partners.router import router as delivery_partner_router
from app.modules.orders.router import router as orders_router
from app.modules.payments.router import router as payments_router
from app.modules.refunds.router import router as refunds_router
from app.modules.restaurants.portal_router import router as restaurant_portal_router
from app.modules.restaurants.router import router as restaurants_router
from app.modules.schedules.router import router as schedules_router
from app.modules.schedules.scheduler import start_scheduler_loop, stop_scheduler_loop
from app.modules.support.router import router as support_router

_NO_STORE_PREFIXES = (
    "/api/admin/",
    "/api/auth/",
    "/api/cache/",
    "/api/customer/cart",
    "/api/customer/orders",
    "/api/customer/schedules",
    "/api/customer/refunds",
    "/api/payments/",
    "/api/customer/profile",
    "/api/customer/addresses",
    "/api/customer/genie",
    "/api/customer/mcp",
    "/api/customer/support",
    "/api/crm/",
    "/api/restaurant/",
    "/api/delivery/",
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    seed_db()
    start_scheduler_loop()
    try:
        yield
    finally:
        await stop_scheduler_loop()


def create_app() -> FastAPI:
    app = FastAPI(title=settings.app_name, lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["ETag", "X-Twiggy-Cache", "X-Session-Status"],
    )

    @app.middleware("http")
    async def enforce_sensitive_cache_headers(request: Request, call_next):
        response = await call_next(request)
        path = request.url.path
        if "cache-control" not in response.headers and path.startswith(_NO_STORE_PREFIXES):
            for key, value in NO_STORE_HEADERS.items():
                response.headers[key] = value
        return response

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "phase": "delivery-partner-portal"}

    # Auth + Cache + Customer domain + Restaurant Owner/Handler + Delivery Partner portals
    app.include_router(auth_router, prefix=settings.api_prefix)
    app.include_router(admin_router, prefix=settings.api_prefix)
    app.include_router(cache_router, prefix=settings.api_prefix)
    app.include_router(restaurants_router, prefix=settings.api_prefix)
    app.include_router(restaurant_portal_router, prefix=settings.api_prefix)
    app.include_router(delivery_partner_router, prefix=settings.api_prefix)
    app.include_router(customers_router, prefix=settings.api_prefix)
    app.include_router(carts_router, prefix=settings.api_prefix)
    app.include_router(orders_router, prefix=settings.api_prefix)
    app.include_router(schedules_router, prefix=settings.api_prefix)
    app.include_router(payments_router, prefix=settings.api_prefix)
    app.include_router(refunds_router, prefix=settings.api_prefix)
    app.include_router(support_router, prefix=settings.api_prefix)
    app.include_router(crm_router, prefix=settings.api_prefix)
    app.include_router(crm_agent_mcp_tokens_router, prefix=settings.api_prefix)
    app.include_router(crm_manager_mcp_tokens_router, prefix=settings.api_prefix)
    app.include_router(genie_router, prefix=settings.api_prefix)
    app.include_router(admin_genie_router, prefix=settings.api_prefix)
    app.include_router(crm_genie_router, prefix=settings.api_prefix)
    app.include_router(restaurant_genie_router, prefix=settings.api_prefix)
    app.include_router(genie_voice_router, prefix=settings.api_prefix)
    app.include_router(mcp_router, prefix=settings.api_prefix)

    return app


app = create_app()
