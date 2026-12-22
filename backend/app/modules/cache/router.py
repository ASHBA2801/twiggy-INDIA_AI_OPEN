"""Scoped cache status & cache clearing endpoints.

Security invariants:
- Requires authenticated active user (`get_current_user`).
- Strictly tenant-isolated: clearing `user` or `all` clears ONLY the caller's own
  user-scoped cache entries and public catalog/menu caches — never another user's
  private session/profile cache entries.
- Always returns `Cache-Control: no-store` so cache diagnostics are never cached.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict

from app.core.authorization import get_current_user
from app.core.cache import (
    NO_STORE_HEADERS,
    app_cache,
    invalidate_catalog_cache,
    invalidate_restaurant_cache,
    invalidate_user_cache,
)
from app.core.permissions import AccountType
from app.core.security import AuthenticatedUser
from app.database.db import get_connection

router = APIRouter(prefix="/cache", tags=["cache"])


class ClearCacheRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: Literal["user", "catalog", "all"] = "all"
    restaurant_id: str | None = None


class CacheStatusResponse(BaseModel):
    user_cached_entries: int
    user_namespaces: dict[str, int]
    catalog_cached_entries: int
    owned_restaurant_cached_entries: dict[str, int]
    default_ttl_seconds: int
    max_entries: int
    hit_rate_pct: float
    hits: int
    misses: int
    invalidations: int


class ClearCacheResponse(BaseModel):
    scope: str
    cleared_entries: int
    cleared_namespaces: list[str]
    cleared_at: str


def _owned_restaurant_ids(user: AuthenticatedUser) -> list[str]:
    if user.account_type != AccountType.RESTAURANT:
        return []
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT restaurant_id FROM restaurant_memberships
            WHERE user_id = ? AND membership_role = 'OWNER' AND is_active = 1
            """,
            (str(user.id),),
        ).fetchall()
    return [str(r["restaurant_id"]) for r in rows]


def _apply_no_store(response: Response) -> None:
    for key, value in NO_STORE_HEADERS.items():
        response.headers[key] = value


@router.get("/status", response_model=CacheStatusResponse)
def get_cache_status(
    response: Response,
    user: AuthenticatedUser = Depends(get_current_user),
) -> CacheStatusResponse:
    _apply_no_store(response)
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is inactive.",
        )
    owned = _owned_restaurant_ids(user)
    stats = app_cache.stats_for_user(str(user.id), owned_restaurant_ids=owned)
    return CacheStatusResponse(**stats)


@router.post("/clear", response_model=ClearCacheResponse)
def clear_cache(
    response: Response,
    payload: ClearCacheRequest | None = None,
    user: AuthenticatedUser = Depends(get_current_user),
) -> ClearCacheResponse:
    _apply_no_store(response)
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is inactive.",
        )
    req = payload or ClearCacheRequest()
    cleared_entries = 0
    cleared_namespaces: list[str] = []

    if req.scope in ("user", "all"):
        cleared_entries += invalidate_user_cache(str(user.id))
        cleared_namespaces.extend(["user_profile", "user_memberships", "auth_session"])

    if req.scope in ("catalog", "all"):
        if req.restaurant_id:
            cleared_entries += invalidate_restaurant_cache(req.restaurant_id.strip())
            cleared_namespaces.append(f"restaurant:{req.restaurant_id.strip()}")
        else:
            cleared_entries += invalidate_catalog_cache()
            cleared_namespaces.extend(["restaurants_list", "restaurant_detail"])

    return ClearCacheResponse(
        scope=req.scope,
        cleared_entries=cleared_entries,
        cleared_namespaces=cleared_namespaces,
        cleared_at=datetime.now(timezone.utc).isoformat(),
    )
