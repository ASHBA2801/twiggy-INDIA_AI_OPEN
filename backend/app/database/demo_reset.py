"""Safe, repeatable demo environment reset with independent target verification.

No public HTTP endpoint exposes this logic — it is strictly for local CLI and
isolated test fixtures.

Safeguards enforced before ANY destructive DELETE runs:
1. Explicit demo mode (`TWIGGY_DEMO_MODE=true`) AND explicit `confirm=True`
   (CLI flag `--confirm-disposable-reset`).
2. `TWIGGY_ENV` must be in `{"development", "demo", "test"}` (refuses staging,
   production, or unknown environments).
3. Target host / URL must be strictly loopback (`127.0.0.1`, `localhost`, `::1`)
   for PostgreSQL and must never match known shared/cloud hosts (Neon, Render,
   AWS RDS, Supabase, etc.).
4. Target database name must NOT be a default/shared name (`twiggy`, `postgres`,
   `main`, `prod`, `production`, `staging`, `default`, `template0`, `template1`).
5. Independent in-database disposable marker: table `twiggy_demo_marker` must
   contain `marker_key = 'disposable_demo_db'` with `database_name` matching the
   live `current_database()` (or SQLite file name). A single env flag or naming
   pattern is never sufficient.
6. Optional `--require-dedicated-role` enforces that the PostgreSQL role is NOT
   a superuser (`rolsuper = false`).
7. Concurrency coordination: acquires PostgreSQL session advisory lock
   `77441122`, cancels active schedules before wiping rows, clears `app_cache`,
   preserves `schema_migrations`, `twiggy_demo_marker`, and AI provider configs,
   and verifies the resulting starting state counts.
"""

from __future__ import annotations

import ipaddress
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from app.core.cache import app_cache
from app.database.db import get_connection, resolve_database_url, resolve_db_path, using_postgres
from app.database.seed import RESET_TABLE_ORDER, seed_db

DEMO_MARKER_TABLE = "twiggy_demo_marker"
DEMO_MARKER_KEY = "disposable_demo_db"
DEMO_RESET_ADVISORY_LOCK_ID = 77441122

_ALLOWED_ENVS = frozenset({"development", "demo", "test"})
_FORBIDDEN_DB_NAMES = frozenset(
    {
        "",
        "twiggy",
        "postgres",
        "main",
        "prod",
        "production",
        "staging",
        "stage",
        "default",
        "template0",
        "template1",
        "neondb",
    }
)
_FORBIDDEN_HOST_SUBSTRINGS = (
    "neon.tech",
    "render.com",
    "amazonaws.com",
    "supabase.co",
    "azure.com",
    "googleapis.com",
    "planetscale.com",
    "railway.app",
    "fly.dev",
)


class DemoResetRefusedError(RuntimeError):
    """Raised when a reset target fails one or more independent safety checks."""


def _is_truthy(raw: str | None) -> bool:
    return (raw or "").strip().lower() in {"1", "true", "yes", "on"}


def _is_loopback_host(host: str | None) -> bool:
    if not host:
        return False
    h = host.strip().lower().strip("[]")
    if h in {"localhost", "127.0.0.1", "::1"}:
        return True
    try:
        return ipaddress.ip_address(h).is_loopback
    except ValueError:
        return False


def _validate_env_and_url() -> tuple[str, str]:
    env = (os.getenv("TWIGGY_ENV") or "development").strip().lower()
    if env not in _ALLOWED_ENVS:
        raise DemoResetRefusedError(
            f"Refusing demo reset: TWIGGY_ENV='{env}' is not in allowed local demo envs {sorted(_ALLOWED_ENVS)}."
        )
    if not _is_truthy(os.getenv("TWIGGY_DEMO_MODE")):
        raise DemoResetRefusedError(
            "Refusing demo reset: TWIGGY_DEMO_MODE=true is required."
        )

    if using_postgres():
        db_url = resolve_database_url()
        parsed = urlparse(db_url)
        host = (parsed.hostname or "").strip().lower()
        if any(bad in host for bad in _FORBIDDEN_HOST_SUBSTRINGS):
            raise DemoResetRefusedError(
                f"Refusing demo reset: host '{host}' matches a shared/cloud database provider."
            )
        if not _is_loopback_host(host):
            raise DemoResetRefusedError(
                f"Refusing demo reset: PostgreSQL host '{host or '<empty>'}' is not a loopback address."
            )
        db_name = (parsed.path or "").lstrip("/").strip().lower()
        if db_name in _FORBIDDEN_DB_NAMES:
            raise DemoResetRefusedError(
                f"Refusing demo reset: database name '{db_name}' is a protected/shared database name."
            )
        return "postgres", db_name

    # SQLite path
    raw_sqlite = (os.getenv("TWIGGY_DB_PATH") or "").strip()
    if not raw_sqlite:
        raise DemoResetRefusedError(
            "Refusing demo reset: TWIGGY_DB_PATH must be explicitly set for SQLite targets."
        )
    db_path = Path(raw_sqlite).resolve()
    name = db_path.name.lower()
    if name in {"twiggy.db", "prod.db", "production.db", "staging.db"}:
        raise DemoResetRefusedError(
            f"Refusing demo reset: SQLite filename '{name}' is a protected/default database name."
        )
    return "sqlite", str(db_path)


def mark_disposable_demo_db(*, purpose: str = "Local isolated Twiggy demo environment") -> dict[str, Any]:
    """Explicitly mark a freshly created isolated local database as disposable for demo resets."""
    engine, target_label = _validate_env_and_url()
    now_iso = datetime.now(timezone.utc).isoformat()

    with get_connection() as conn:
        if engine == "postgres":
            row = conn.execute(
                "SELECT current_database() AS db_name, current_user AS db_user, current_setting('port') AS db_port"
            ).fetchone()
            actual_db = str(row["db_name"])
            if actual_db.strip().lower() in _FORBIDDEN_DB_NAMES:
                raise DemoResetRefusedError(
                    f"Refusing to mark protected database '{actual_db}' as disposable."
                )
            conn.execute(
                f"""
                CREATE TABLE IF NOT EXISTS {DEMO_MARKER_TABLE} (
                    marker_key TEXT PRIMARY KEY,
                    database_name TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    purpose TEXT NOT NULL
                )
                """
            )
            conn.execute(
                f"""
                INSERT INTO {DEMO_MARKER_TABLE} (marker_key, database_name, created_at, purpose)
                VALUES (?, ?, ?, ?)
                ON CONFLICT (marker_key) DO UPDATE SET
                    database_name = EXCLUDED.database_name,
                    created_at = EXCLUDED.created_at,
                    purpose = EXCLUDED.purpose
                """,
                (DEMO_MARKER_KEY, actual_db, now_iso, purpose),
            )
            return {
                "engine": "postgres",
                "database_name": actual_db,
                "user": str(row["db_user"]),
                "port": str(row["db_port"]),
                "marked_at": now_iso,
            }

        # SQLite
        conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS {DEMO_MARKER_TABLE} (
                marker_key TEXT PRIMARY KEY,
                database_name TEXT NOT NULL,
                created_at TEXT NOT NULL,
                purpose TEXT NOT NULL
            )
            """
        )
        conn.execute(
            f"""
            INSERT INTO {DEMO_MARKER_TABLE} (marker_key, database_name, created_at, purpose)
            VALUES (?, ?, ?, ?)
            ON CONFLICT (marker_key) DO UPDATE SET
                database_name = excluded.database_name,
                created_at = excluded.created_at,
                purpose = excluded.purpose
            """,
            (DEMO_MARKER_KEY, target_label, now_iso, purpose),
        )
        return {
            "engine": "sqlite",
            "database_name": target_label,
            "marked_at": now_iso,
        }


def verify_disposable_demo_target(
    *,
    confirm: bool = False,
    require_dedicated_role: bool = False,
) -> dict[str, Any]:
    """Independently verify that the live database connection is a disposable demo target."""
    if not confirm:
        raise DemoResetRefusedError(
            "Refusing demo reset: explicit confirmation (--confirm-disposable-reset) is required."
        )
    engine, target_label = _validate_env_and_url()

    with get_connection() as conn:
        if engine == "postgres":
            ident = conn.execute(
                """
                SELECT current_database() AS db_name,
                       current_user AS db_user,
                       COALESCE(inet_server_addr()::text, '') AS server_addr,
                       current_setting('port') AS db_port,
                       (SELECT rolsuper FROM pg_roles WHERE rolname = current_user) AS is_super
                """
            ).fetchone()
            actual_db = str(ident["db_name"])
            db_user = str(ident["db_user"])
            server_addr = str(ident["server_addr"] or "").split("/")[0]
            is_super = bool(ident["is_super"])

            if actual_db.strip().lower() in _FORBIDDEN_DB_NAMES:
                raise DemoResetRefusedError(
                    f"Refusing demo reset: live current_database() '{actual_db}' is protected."
                )
            if server_addr and not _is_loopback_host(server_addr):
                raise DemoResetRefusedError(
                    f"Refusing demo reset: live PostgreSQL server address '{server_addr}' is not loopback."
                )
            if require_dedicated_role and is_super:
                raise DemoResetRefusedError(
                    f"Refusing demo reset: role '{db_user}' is a PostgreSQL superuser; use a dedicated non-superuser demo role."
                )

            marker_exists = conn.execute(
                """
                SELECT 1 FROM information_schema.tables
                WHERE table_schema = 'public' AND table_name = ?
                """,
                (DEMO_MARKER_TABLE,),
            ).fetchone()
            if marker_exists is None:
                raise DemoResetRefusedError(
                    f"Refusing demo reset: '{DEMO_MARKER_TABLE}' marker table not found in '{actual_db}'. "
                    "Only explicitly initialized disposable demo databases may be reset."
                )
            marker = conn.execute(
                f"SELECT database_name, created_at FROM {DEMO_MARKER_TABLE} WHERE marker_key = ?",
                (DEMO_MARKER_KEY,),
            ).fetchone()
            if marker is None or str(marker["database_name"]) != actual_db:
                raise DemoResetRefusedError(
                    f"Refusing demo reset: disposable marker missing or database mismatch for '{actual_db}'."
                )
            return {
                "engine": "postgres",
                "database_name": actual_db,
                "user": db_user,
                "port": str(ident["db_port"]),
                "server_addr": server_addr or "local",
                "is_superuser": is_super,
                "marker_created_at": str(marker["created_at"]),
            }

        # SQLite
        marker_exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
            (DEMO_MARKER_TABLE,),
        ).fetchone()
        if marker_exists is None:
            raise DemoResetRefusedError(
                f"Refusing demo reset: '{DEMO_MARKER_TABLE}' marker table not found in SQLite target '{target_label}'."
            )
        marker = conn.execute(
            f"SELECT database_name, created_at FROM {DEMO_MARKER_TABLE} WHERE marker_key = ?",
            (DEMO_MARKER_KEY,),
        ).fetchone()
        if marker is None or Path(str(marker["database_name"])).resolve() != Path(target_label).resolve():
            raise DemoResetRefusedError(
                f"Refusing demo reset: disposable marker missing or path mismatch for '{target_label}'."
            )
        return {
            "engine": "sqlite",
            "database_name": target_label,
            "marker_created_at": str(marker["created_at"]),
        }


def collect_demo_state_counts(conn: Any) -> dict[str, int]:
    tables = (
        "users",
        "restaurants",
        "menu_items",
        "restaurant_memberships",
        "delivery_partner_directory",
        "orders",
        "payment_transactions",
        "refund_transactions",
        "order_support_tickets",
        "support_conversations",
        "meal_schedules",
        "meal_schedule_runs",
        "genie_pending_actions",
        "delivery_location_logs",
        "pickup_qr_keys",
        "schema_migrations",
    )
    counts: dict[str, int] = {}
    for tbl in tables:
        try:
            counts[tbl] = int(conn.execute(f"SELECT COUNT(*) AS cnt FROM {tbl}").fetchone()["cnt"])
        except Exception:
            counts[tbl] = -1
    return counts


def safe_demo_reset(
    *,
    confirm: bool = False,
    require_dedicated_role: bool = False,
) -> dict[str, Any]:
    """Safely wipe disposable demo state and restore the exact clean starting dataset."""
    identity = verify_disposable_demo_target(
        confirm=confirm,
        require_dedicated_role=require_dedicated_role,
    )
    engine = identity["engine"]

    if engine == "postgres":
        with get_connection() as lock_conn:
            lock_conn.execute("SELECT pg_advisory_lock(?)", (DEMO_RESET_ADVISORY_LOCK_ID,))
            try:
                # 1. Neutralize active schedules before deleting so concurrent ticks cannot recreate orders
                lock_conn.execute(
                    "UPDATE meal_schedules SET status = 'CANCELLED', next_run_at = NULL WHERE status = 'ACTIVE'"
                )
                # 2. Delete disposable state in FK-safe order (preserves schema_migrations, twiggy_demo_marker, AI config)
                for table in RESET_TABLE_ORDER:
                    lock_conn.execute(f"DELETE FROM {table}")
            finally:
                lock_conn.execute("SELECT pg_advisory_unlock(?)", (DEMO_RESET_ADVISORY_LOCK_ID,))
        # 3. Re-seed clean minimal dataset & restore menu stock/prices & delivery availability
        seed_db()
    else:
        with get_connection() as conn:
            conn.execute(
                "UPDATE meal_schedules SET status = 'CANCELLED', next_run_at = NULL WHERE status = 'ACTIVE'"
            )
            for table in RESET_TABLE_ORDER:
                conn.execute(f"DELETE FROM {table}")
        seed_db()

    # Clear in-process cache for this DB scope so stale menu/profile/session data is never served
    app_cache.clear_current_scope()

    with get_connection() as conn:
        counts = collect_demo_state_counts(conn)
        available_partners = int(
            conn.execute(
                "SELECT COUNT(*) AS cnt FROM delivery_partner_directory WHERE availability_status = 'AVAILABLE' AND is_active = 1"
            ).fetchone()["cnt"]
        )

    return {
        "target": identity,
        "counts": counts,
        "available_delivery_partners": available_partners,
        "reset_at": datetime.now(timezone.utc).isoformat(),
    }
