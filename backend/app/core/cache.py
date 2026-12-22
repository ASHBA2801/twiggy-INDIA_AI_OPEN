"""Thread-safe, DB-scoped, namespaced TTL + LRU cache for Twiggy.

Design invariants:
- Every key is automatically scoped to the active database (`TWIGGY_DB_PATH` or
  `DATABASE_URL`) so isolated pytest temp databases never cross-contaminate.
- Every user-specific entry is tagged with `user:{user_id}` and/or `session:{session_id}`
  so logout, session revocation, and profile/address edits evict stale data immediately.
- Every restaurant/menu/stock entry is tagged with `catalog` and `restaurant:{restaurant_id}`
  so menu updates, stock changes, orders, cancellations, reviews, and kitchen toggles
  invalidate stale reads immediately.
- Sensitive transactional data (cart mutations, live GPS, QR codes, settlements) is
  never cached here.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any

from app.core.config import settings

NO_STORE_HEADERS: dict[str, str] = {
    "Cache-Control": "no-store, no-cache, must-revalidate, private",
    "Pragma": "no-cache",
}


def _current_db_scope() -> str:
    env_db_path = os.getenv("TWIGGY_DB_PATH")
    if env_db_path:
        return f"sqlite:{env_db_path}"
    env_db_url = os.getenv("DATABASE_URL") or settings.database_url
    if env_db_url:
        # Hash the URL so credentials are never stored in plain memory keys
        digest = hashlib.sha256(env_db_url.encode("utf-8")).hexdigest()[:12]
        return f"pg:{digest}"
    return "default"


def compute_etag(payload: Any) -> str:
    """Compute a deterministic strong ETag from a JSON-serializable payload."""
    serialized = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")
    digest = hashlib.sha256(serialized).hexdigest()[:24]
    return f'"{digest}"'


@dataclass
class _CacheEntry:
    namespace: str
    full_key: str
    value: Any
    expires_at: float
    created_at: float
    tags: frozenset[str] = field(default_factory=frozenset)


class TwiggyCache:
    """Bounded, thread-safe LRU + TTL cache with namespace & tag invalidation."""

    def __init__(self, max_entries: int = 2048, default_ttl_seconds: int = 30) -> None:
        self._max_entries = max(64, int(max_entries))
        self._default_ttl = max(1, int(default_ttl_seconds))
        self._lock = threading.RLock()
        self._entries: OrderedDict[str, _CacheEntry] = OrderedDict()
        self._tag_index: dict[str, set[str]] = {}
        self._hits = 0
        self._misses = 0
        self._sets = 0
        self._invalidations = 0
        self._evictions = 0

    @staticmethod
    def _build_key(namespace: str, key: str) -> str:
        return f"{_current_db_scope()}::{namespace}::{key}"

    @staticmethod
    def _scoped_tag(tag: str) -> str:
        return f"{_current_db_scope()}::{tag}"

    def _remove_entry_locked(self, full_key: str) -> bool:
        entry = self._entries.pop(full_key, None)
        if entry is None:
            return False
        for tag in entry.tags:
            bucket = self._tag_index.get(tag)
            if bucket is not None:
                bucket.discard(full_key)
                if not bucket:
                    self._tag_index.pop(tag, None)
        return True

    def _prune_expired_locked(self, now: float) -> int:
        expired_keys = [
            k for k, entry in self._entries.items() if entry.expires_at <= now
        ]
        for k in expired_keys:
            self._remove_entry_locked(k)
        return len(expired_keys)

    def get(self, namespace: str, key: str) -> tuple[bool, Any]:
        full_key = self._build_key(namespace, key)
        now = time.monotonic()
        with self._lock:
            entry = self._entries.get(full_key)
            if entry is None:
                self._misses += 1
                return False, None
            if entry.expires_at <= now:
                self._remove_entry_locked(full_key)
                self._misses += 1
                return False, None
            self._entries.move_to_end(full_key)
            self._hits += 1
            return True, entry.value

    def set(
        self,
        namespace: str,
        key: str,
        value: Any,
        *,
        ttl_seconds: float | None = None,
        tags: set[str] | tuple[str, ...] | list[str] | None = None,
    ) -> None:
        ttl = float(self._default_ttl if ttl_seconds is None else ttl_seconds)
        if ttl <= 0:
            self.delete(namespace, key)
            return
        full_key = self._build_key(namespace, key)
        now = time.monotonic()
        scoped_tags = frozenset(
            {self._scoped_tag(f"ns:{namespace}")}
            | {self._scoped_tag(t) for t in (tags or ())}
        )
        with self._lock:
            self._remove_entry_locked(full_key)
            entry = _CacheEntry(
                namespace=namespace,
                full_key=full_key,
                value=value,
                expires_at=now + ttl,
                created_at=now,
                tags=scoped_tags,
            )
            self._entries[full_key] = entry
            for tag in scoped_tags:
                self._tag_index.setdefault(tag, set()).add(full_key)
            self._sets += 1

            if len(self._entries) > self._max_entries:
                self._prune_expired_locked(now)
            while len(self._entries) > self._max_entries:
                oldest_key = next(iter(self._entries))
                self._remove_entry_locked(oldest_key)
                self._evictions += 1

    def delete(self, namespace: str, key: str) -> bool:
        full_key = self._build_key(namespace, key)
        with self._lock:
            removed = self._remove_entry_locked(full_key)
            if removed:
                self._invalidations += 1
            return removed

    def invalidate_tag(self, tag: str) -> int:
        scoped = self._scoped_tag(tag)
        with self._lock:
            keys = list(self._tag_index.get(scoped, ()))
            removed = 0
            for k in keys:
                if self._remove_entry_locked(k):
                    removed += 1
            self._invalidations += removed
            return removed

    def invalidate_namespace(self, namespace: str) -> int:
        return self.invalidate_tag(f"ns:{namespace}")

    def clear_current_scope(self) -> int:
        prefix = f"{_current_db_scope()}::"
        with self._lock:
            keys = [k for k in self._entries if k.startswith(prefix)]
            removed = 0
            for k in keys:
                if self._remove_entry_locked(k):
                    removed += 1
            self._invalidations += removed
            return removed

    def clear_all(self) -> int:
        with self._lock:
            count = len(self._entries)
            self._entries.clear()
            self._tag_index.clear()
            self._invalidations += count
            return count

    def stats_for_user(
        self,
        user_id: str,
        *,
        owned_restaurant_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        """Return safe, tenant-isolated cache statistics for a signed-in user."""
        now = time.monotonic()
        user_tag = self._scoped_tag(f"user:{user_id}")
        catalog_tag = self._scoped_tag("catalog")
        with self._lock:
            self._prune_expired_locked(now)
            user_keys = self._tag_index.get(user_tag, set())
            catalog_keys = self._tag_index.get(catalog_tag, set())

            user_namespaces: dict[str, int] = {}
            for k in user_keys:
                entry = self._entries.get(k)
                if entry is not None:
                    user_namespaces[entry.namespace] = user_namespaces.get(entry.namespace, 0) + 1

            owned_rest_counts: dict[str, int] = {}
            for rid in owned_restaurant_ids or []:
                rtag = self._scoped_tag(f"restaurant:{rid}")
                owned_rest_counts[rid] = len(self._tag_index.get(rtag, set()))

            total_requests = self._hits + self._misses
            hit_rate = round((self._hits / total_requests) * 100, 1) if total_requests > 0 else 0.0
            return {
                "user_cached_entries": len(user_keys),
                "user_namespaces": user_namespaces,
                "catalog_cached_entries": len(catalog_keys),
                "owned_restaurant_cached_entries": owned_rest_counts,
                "default_ttl_seconds": self._default_ttl,
                "max_entries": self._max_entries,
                "hit_rate_pct": hit_rate,
                "hits": self._hits,
                "misses": self._misses,
                "invalidations": self._invalidations,
            }


app_cache = TwiggyCache(
    max_entries=settings.cache_max_entries,
    default_ttl_seconds=settings.cache_default_ttl_seconds,
)


def invalidate_user_cache(user_id: str) -> int:
    """Evict all cached entries scoped to a single user (profile, coords, sessions, views)."""
    return app_cache.invalidate_tag(f"user:{user_id}")


def invalidate_session_cache(session_id: str) -> int:
    """Evict a single session's cached auth lookup immediately."""
    return app_cache.invalidate_tag(f"session:{session_id}")


def invalidate_restaurant_cache(restaurant_id: str | None = None) -> int:
    """Evict catalog listing cache and (optionally) a specific restaurant's detail cache."""
    cleared = app_cache.invalidate_namespace("restaurants_list")
    cleared += app_cache.invalidate_tag("catalog")
    if restaurant_id:
        cleared += app_cache.invalidate_tag(f"restaurant:{restaurant_id}")
    else:
        cleared += app_cache.invalidate_namespace("restaurant_detail")
    return cleared


def invalidate_catalog_cache() -> int:
    """Evict all restaurant catalog & menu detail caches."""
    return invalidate_restaurant_cache(None)
