"""Database CLI utility for Twiggy (PostgreSQL primary).

Usage (from backend/ or via root npm scripts):
    python scripts/db.py init       # Create database (if missing) & apply base schema
    python scripts/db.py generate   # Generate SQL migration snapshot in backend/migrations/
    python scripts/db.py migrate    # Apply pending SQL migrations tracked in schema_migrations
    python scripts/db.py seed       # Idempotently seed the minimal 10-account, 1-restaurant dataset
    python scripts/db.py reset      # Delete all application data and re-seed the clean dataset
    python scripts/db.py status     # Show connection, table counts, and applied migrations
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse, urlunparse

BACKEND_ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS_DIR = BACKEND_ROOT / "migrations"

if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.database.db import (
    POSTGRES_SCHEMA_SQL,
    get_connection,
    init_db,
    resolve_database_url,
    using_postgres,
)
from app.database.demo_reset import (
    DemoResetRefusedError,
    mark_disposable_demo_db,
    safe_demo_reset,
)
from app.database.seed import seed_db


def _ensure_postgres_database_exists() -> None:
    if not using_postgres():
        return
    import psycopg

    db_url = resolve_database_url()
    parsed = urlparse(db_url)
    target_db = (parsed.path or "/twiggy").lstrip("/") or "twiggy"
    admin_url = urlunparse(parsed._replace(path="/postgres"))

    with psycopg.connect(admin_url, autocommit=True) as conn:
        exists = conn.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (target_db,)
        ).fetchone()
        if not exists:
            conn.execute(f'CREATE DATABASE "{target_db}"')
            print(f"[db:init] Created PostgreSQL database '{target_db}'.")
        else:
            print(f"[db:init] PostgreSQL database '{target_db}' already exists.")


def cmd_init() -> None:
    _ensure_postgres_database_exists()
    init_db()
    print("[db:init] Schema initialized successfully.")


def cmd_generate(name: str = "schema_snapshot") -> None:
    MIGRATIONS_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    safe_name = "".join(ch if (ch.isalnum() or ch == "_") else "_" for ch in name.strip()) or "migration"
    out_file = MIGRATIONS_DIR / f"{ts}_{safe_name}.sql"
    header = (
        f"-- Twiggy PostgreSQL migration generated at {datetime.now(timezone.utc).isoformat()}\n"
        f"-- Name: {safe_name}\n\n"
    )
    out_file.write_text(header + POSTGRES_SCHEMA_SQL.strip() + "\n", encoding="utf-8")
    print(f"[db:generate] Created {out_file.relative_to(BACKEND_ROOT)}")


def _ensure_migrations_table(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            filename TEXT PRIMARY KEY,
            applied_at TEXT NOT NULL
        )
        """
    )


def cmd_migrate() -> None:
    _ensure_postgres_database_exists()
    init_db()
    MIGRATIONS_DIR.mkdir(parents=True, exist_ok=True)
    sql_files = sorted(p for p in MIGRATIONS_DIR.glob("*.sql") if p.is_file())
    with get_connection() as conn:
        _ensure_migrations_table(conn)
        applied_rows = conn.execute("SELECT filename FROM schema_migrations").fetchall()
        applied = {str(r["filename"]) for r in applied_rows}
        count = 0
        for sql_file in sql_files:
            if sql_file.name in applied:
                continue
            script = sql_file.read_text(encoding="utf-8")
            conn.executescript(script)
            conn.execute(
                "INSERT INTO schema_migrations (filename, applied_at) VALUES (?, ?)",
                (sql_file.name, datetime.now(timezone.utc).isoformat()),
            )
            print(f"[db:migrate] Applied {sql_file.name}")
            count += 1
        if count == 0:
            print("[db:migrate] Database schema is up to date (0 pending migrations).")


def cmd_seed() -> None:
    init_db()
    seed_db()
    print("[db:seed] Dataset seeded idempotently.")


def cmd_mark_disposable_demo(purpose: str) -> None:
    try:
        res = mark_disposable_demo_db(purpose=purpose)
    except DemoResetRefusedError as exc:
        print(f"[db:mark-disposable-demo] REFUSED: {exc}", file=sys.stderr)
        sys.exit(2)
    print(f"[db:mark-disposable-demo] Marked disposable demo target: {res}")


def cmd_demo_reset(*, confirm: bool, require_dedicated_role: bool) -> None:
    try:
        res = safe_demo_reset(
            confirm=confirm,
            require_dedicated_role=require_dedicated_role,
        )
    except DemoResetRefusedError as exc:
        print(f"[db:demo-reset] REFUSED: {exc}", file=sys.stderr)
        sys.exit(2)
    print(f"[db:demo-reset] Reset complete on {res['target']['engine']}:{res['target']['database_name']}")
    for k, v in res["counts"].items():
        print(f"  - {k}: {v}")
    print(f"  - available_delivery_partners: {res['available_delivery_partners']}")


def cmd_reset(*, confirm: bool = False, require_dedicated_role: bool = False) -> None:
    cmd_demo_reset(confirm=confirm, require_dedicated_role=require_dedicated_role)


def cmd_status() -> None:
    engine = "PostgreSQL" if using_postgres() else "SQLite"
    with get_connection() as conn:
        _ensure_migrations_table(conn)
        tables = [
            "users",
            "restaurants",
            "menu_items",
            "restaurant_memberships",
            "delivery_partner_directory",
            "orders",
            "restaurant_reviews",
            "order_support_tickets",
            "support_conversations",
            "schema_migrations",
        ]
        print(f"[db:status] Engine: {engine}")
        for tbl in tables:
            cnt = conn.execute(f"SELECT COUNT(*) AS cnt FROM {tbl}").fetchone()["cnt"]
            print(f"  - {tbl}: {cnt}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Twiggy database management CLI")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init", help="Create database if missing and initialize schema")
    gen = sub.add_parser("generate", help="Generate a timestamped SQL migration file")
    gen.add_argument("name", nargs="?", default="schema_snapshot", help="Migration label")
    sub.add_parser("migrate", help="Apply pending SQL migrations")
    sub.add_parser("seed", help="Idempotently seed sample data")
    mark_p = sub.add_parser(
        "mark-disposable-demo",
        help="Mark an isolated local disposable demo DB (requires TWIGGY_DEMO_MODE=true)",
    )
    mark_p.add_argument(
        "--purpose",
        default="Local isolated Twiggy demo environment",
        help="Reason recorded in twiggy_demo_marker",
    )
    dreset_p = sub.add_parser(
        "demo-reset",
        help="Safely reset a verified disposable demo DB and re-seed clean demo state",
    )
    dreset_p.add_argument(
        "--confirm-disposable-reset",
        action="store_true",
        help="Explicitly confirm wiping disposable demo state",
    )
    dreset_p.add_argument(
        "--require-dedicated-role",
        action="store_true",
        help="Refuse reset if connected as a PostgreSQL superuser role",
    )
    reset_p = sub.add_parser(
        "reset",
        help="Alias for demo-reset (safeguarded; requires disposable marker and confirmation)",
    )
    reset_p.add_argument(
        "--confirm-disposable-reset",
        action="store_true",
        help="Explicitly confirm wiping disposable demo state",
    )
    reset_p.add_argument(
        "--require-dedicated-role",
        action="store_true",
        help="Refuse reset if connected as a PostgreSQL superuser role",
    )
    sub.add_parser("status", help="Show database engine and table counts")

    args = parser.parse_args()
    if args.command == "init":
        cmd_init()
    elif args.command == "generate":
        cmd_generate(args.name)
    elif args.command == "migrate":
        cmd_migrate()
    elif args.command == "seed":
        cmd_seed()
    elif args.command == "mark-disposable-demo":
        cmd_mark_disposable_demo(args.purpose)
    elif args.command == "demo-reset":
        cmd_demo_reset(
            confirm=args.confirm_disposable_reset,
            require_dedicated_role=args.require_dedicated_role,
        )
    elif args.command == "reset":
        cmd_reset(
            confirm=args.confirm_disposable_reset,
            require_dedicated_role=args.require_dedicated_role,
        )
    elif args.command == "status":
        cmd_status()


if __name__ == "__main__":
    main()
