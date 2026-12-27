"""Safety & refusal tests for the disposable demo reset CLI guardrails."""

from __future__ import annotations

import pytest

from app.database.db import get_connection, init_db
from app.database.demo_reset import (
    DemoResetRefusedError,
    mark_disposable_demo_db,
    safe_demo_reset,
    verify_disposable_demo_target,
)
from app.database.seed import seed_db


def test_demo_reset_refuses_missing_confirmation_and_env_flags(tmp_path, monkeypatch):
    db_file = tmp_path / "isolated_demo_refusal.sqlite3"
    monkeypatch.setenv("TWIGGY_DB_PATH", str(db_file))
    monkeypatch.setenv("TWIGGY_ENV", "development")
    monkeypatch.setenv("TWIGGY_DEMO_MODE", "true")
    init_db()
    seed_db()
    mark_disposable_demo_db()

    # 1. Missing explicit confirmation
    with pytest.raises(DemoResetRefusedError, match="confirmation"):
        safe_demo_reset(confirm=False)

    # 2. Missing TWIGGY_DEMO_MODE
    monkeypatch.setenv("TWIGGY_DEMO_MODE", "false")
    with pytest.raises(DemoResetRefusedError, match="TWIGGY_DEMO_MODE"):
        safe_demo_reset(confirm=True)

    # 3. Staging / production environment
    monkeypatch.setenv("TWIGGY_DEMO_MODE", "true")
    for bad_env in ("production", "staging", "prod", "unknown"):
        monkeypatch.setenv("TWIGGY_ENV", bad_env)
        with pytest.raises(DemoResetRefusedError, match="TWIGGY_ENV"):
            safe_demo_reset(confirm=True)


def test_demo_reset_refuses_unmarked_db_and_shared_postgres_urls(tmp_path, monkeypatch):
    # Unmarked SQLite DB must be refused even with demo mode & confirm=True
    unmarked = tmp_path / "unmarked_demo_check.sqlite3"
    monkeypatch.setenv("TWIGGY_DB_PATH", str(unmarked))
    monkeypatch.setenv("TWIGGY_ENV", "demo")
    monkeypatch.setenv("TWIGGY_DEMO_MODE", "true")
    init_db()
    with pytest.raises(DemoResetRefusedError, match="marker"):
        verify_disposable_demo_target(confirm=True)

    # Default SQLite filename refused
    monkeypatch.setenv("TWIGGY_DB_PATH", str(tmp_path / "twiggy.db"))
    with pytest.raises(DemoResetRefusedError, match="protected"):
        verify_disposable_demo_target(confirm=True)

    # Simulated shared/cloud/default PostgreSQL URLs refused WITHOUT ever connecting
    monkeypatch.delenv("TWIGGY_DB_PATH", raising=False)
    for bad_url in (
        "postgresql://user:pass@ep-cool-host.neon.tech/twiggy_demo_x",
        "postgresql://user:pass@dpg-abc.render.com/twiggy_demo_x",
        "postgresql://user:pass@10.0.0.5:5432/twiggy_demo_x",
        "postgresql://user:pass@127.0.0.1:5432/twiggy",
        "postgresql://user:pass@127.0.0.1:5432/production",
        "postgresql://user:pass@127.0.0.1:5432/staging",
    ):
        monkeypatch.setenv("DATABASE_URL", bad_url)
        with pytest.raises(DemoResetRefusedError):
            verify_disposable_demo_target(confirm=True)


def test_demo_reset_idempotent_twice_on_marked_disposable_db(tmp_path, monkeypatch):
    db_file = tmp_path / "disposable_demo_twice.sqlite3"
    monkeypatch.setenv("TWIGGY_DB_PATH", str(db_file))
    monkeypatch.setenv("TWIGGY_ENV", "demo")
    monkeypatch.setenv("TWIGGY_DEMO_MODE", "true")
    init_db()
    seed_db()
    mark_disposable_demo_db()

    # Mutate menu price/stock, add dummy schedule, run reset twice
    with get_connection() as conn:
        conn.execute(
            "UPDATE menu_items SET price = 999, stock_quantity = 0 WHERE id = 'dish-ghee-podi-dosa'"
        )
        conn.execute(
            "UPDATE delivery_partner_directory SET availability_status = 'BUSY'"
        )

    res1 = safe_demo_reset(confirm=True)
    res2 = safe_demo_reset(confirm=True)
    assert res1["counts"] == res2["counts"]
    assert res2["counts"]["users"] == 10
    assert res2["counts"]["restaurants"] == 1
    assert res2["counts"]["menu_items"] == 8
    assert res2["counts"]["orders"] == 0
    assert res2["counts"]["meal_schedules"] == 0
    assert res2["counts"]["meal_schedule_runs"] == 0
    assert res2["counts"]["refund_transactions"] == 0
    assert res2["available_delivery_partners"] == 2
