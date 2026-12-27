"""PostgreSQL-specific runtime, concurrency, scheduler, payment & refund integrity tests.

Skipped unless TWIGGY_TEST_POSTGRES_URL is explicitly set to an isolated disposable
local PostgreSQL database (never touches backend/.env or Neon).
"""

from __future__ import annotations

import os
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.database.db import get_connection, init_db, using_postgres
from app.database.demo_reset import (
    DemoResetRefusedError,
    mark_disposable_demo_db,
    safe_demo_reset,
    verify_disposable_demo_target,
)
from app.database.seed import (
    DEMO_CUSTOMER_EMAIL,
    DEMO_CUSTOMER_PASSWORD,
    DEMO_CRM_AGENT_1_EMAIL,
    SEED_RESTAURANT_ID,
    seed_db,
)
from app.main import create_app
from app.modules.schedules.scheduler import recover_interrupted_runs, run_due_schedules_once
from app.modules.schedules.service import execute_schedule_occurrence

PG_URL = os.getenv("TWIGGY_TEST_POSTGRES_URL", "").strip()

pytestmark = pytest.mark.skipif(
    not PG_URL,
    reason="TWIGGY_TEST_POSTGRES_URL not set; skipping isolated PostgreSQL runtime tests.",
)


@pytest.fixture()
def pg_client(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", PG_URL)
    monkeypatch.delenv("TWIGGY_DB_PATH", raising=False)
    monkeypatch.setenv("TWIGGY_ENV", "demo")
    monkeypatch.setenv("TWIGGY_DEMO_MODE", "true")
    monkeypatch.setenv("TWIGGY_SECRET_KEY", "test-secret-pg-runtime-998877")
    monkeypatch.setenv("TWIGGY_ENABLE_SCHEDULER", "false")
    init_db()
    mark_disposable_demo_db(purpose="Isolated PostgreSQL runtime test suite")
    safe_demo_reset(confirm=True, require_dedicated_role=True)
    assert using_postgres() is True
    app = create_app()
    with TestClient(app) as client:
        yield client


def _login(client: TestClient, email: str) -> str:
    r = client.post("/api/auth/login", json={"email": email, "password": DEMO_CUSTOMER_PASSWORD})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def _hdr(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_pg_identity_and_non_superuser_reset_guard(pg_client: TestClient):
    info = verify_disposable_demo_target(confirm=True, require_dedicated_role=True)
    assert info["engine"] == "postgres"
    assert info["is_superuser"] is False
    with get_connection() as conn:
        ver = conn.execute("SELECT version() AS v, current_database() AS db").fetchone()
    assert "PostgreSQL" in ver["v"]
    assert ver["db"] == info["database_name"]

    # Confirm missing confirmation refused even on real marked PG DB
    with pytest.raises(DemoResetRefusedError):
        safe_demo_reset(confirm=False, require_dedicated_role=True)


def test_pg_concurrent_schedule_execution_and_restart_recovery(pg_client: TestClient):
    cust_token = _login(pg_client, DEMO_CUSTOMER_EMAIL)
    addrs = pg_client.get("/api/customer/addresses", headers=_hdr(cust_token)).json()
    expires = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()

    sched = pg_client.post(
        "/api/customer/schedules",
        headers=_hdr(cust_token),
        json={
            "title": "PG Concurrent Breakfast",
            "restaurant_id": SEED_RESTAURANT_ID,
            "items": [{"menu_item_id": "dish-pesarattu-protein-dosa", "quantity": 1}],
            "address_id": addrs[0]["id"],
            "schedule_kind": "DAILY",
            "time_of_day": "08:00",
            "time_semantics": "DELIVERY",
            "timezone": "Asia/Kolkata",
            "execution_mode": "UNATTENDED_AUTO",
            "spending_limit_rupees": 350,
            "expires_at": expires,
            "payment_method": "UPI_AUTOPAY_SIMULATED",
            "dietary_constraints": {"veg_only": True},
            "confirmed": True,
        },
    )
    assert sched.status_code == 201, sched.text
    sid = sched.json()["id"]

    # Fire 4 parallel worker threads against separate PG connections for the same occurrence
    barrier = threading.Barrier(4)
    outcomes = []

    def _worker():
        barrier.wait()
        res = execute_schedule_occurrence(sid, occurrence_key="pg-occ-race-1", trigger="SCHEDULER")
        outcomes.append(res)

    threads = [threading.Thread(target=_worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(outcomes) == 4
    dup_flags = [o["duplicate_prevented"] for o in outcomes]
    assert dup_flags.count(False) == 1
    assert dup_flags.count(True) == 3

    with get_connection() as conn:
        run_cnt = conn.execute(
            "SELECT COUNT(*) AS c FROM meal_schedule_runs WHERE schedule_id = ? AND occurrence_key = 'pg-occ-race-1'",
            (sid,),
        ).fetchone()["c"]
        order_cnt = conn.execute("SELECT COUNT(*) AS c FROM orders").fetchone()["c"]
    assert run_cnt == 1
    assert order_cnt == 1

    # Simulate an interrupted RUNNING row and verify recover_interrupted_runs reconciles it
    with get_connection() as conn:
        existing_run = conn.execute(
            "SELECT id, order_id FROM meal_schedule_runs WHERE schedule_id = ?", (sid,)
        ).fetchone()
        conn.execute(
            "UPDATE meal_schedule_runs SET status = 'RUNNING', order_id = NULL WHERE id = ?",
            (existing_run["id"],),
        )
    rec = recover_interrupted_runs()
    assert rec["reconciled"] == 1
    with get_connection() as conn:
        recovered = conn.execute(
            "SELECT status, order_id FROM meal_schedule_runs WHERE id = ?", (existing_run["id"],)
        ).fetchone()
    assert recovered["status"] == "ORDERED"
    assert recovered["order_id"] == existing_run["order_id"]


def test_pg_real_scheduler_loop_executes_due_occurrence_without_trigger(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", PG_URL)
    monkeypatch.delenv("TWIGGY_DB_PATH", raising=False)
    monkeypatch.setenv("TWIGGY_ENV", "demo")
    monkeypatch.setenv("TWIGGY_DEMO_MODE", "true")
    monkeypatch.setenv("TWIGGY_SECRET_KEY", "test-secret-pg-sched-loop-1122")
    monkeypatch.setenv("TWIGGY_ENABLE_SCHEDULER", "true")
    monkeypatch.setenv("TWIGGY_SCHEDULER_INTERVAL_SECONDS", "5")
    init_db()
    mark_disposable_demo_db()
    safe_demo_reset(confirm=True, require_dedicated_role=True)

    app = create_app()
    with TestClient(app) as client:
        cust_token = _login(client, DEMO_CUSTOMER_EMAIL)
        addrs = client.get("/api/customer/addresses", headers=_hdr(cust_token)).json()
        expires = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()
        sched = client.post(
            "/api/customer/schedules",
            headers=_hdr(cust_token),
            json={
                "title": "Due Auto Occurrence PG",
                "restaurant_id": SEED_RESTAURANT_ID,
                "items": [{"menu_item_id": "dish-pesarattu-protein-dosa", "quantity": 1}],
                "address_id": addrs[0]["id"],
                "schedule_kind": "DAILY",
                "time_of_day": "08:00",
                "time_semantics": "DELIVERY",
                "timezone": "Asia/Kolkata",
                "execution_mode": "UNATTENDED_AUTO",
                "spending_limit_rupees": 350,
                "expires_at": expires,
                "payment_method": "UPI_AUTOPAY_SIMULATED",
                "dietary_constraints": {"veg_only": True},
                "confirmed": True,
            },
        ).json()
        sid = sched["id"]

        # Set next_run_at slightly in the past to simulate an actually due occurrence
        due_iso = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat()
        with get_connection() as conn:
            conn.execute(
                "UPDATE meal_schedules SET next_run_at = ? WHERE id = ?",
                (due_iso, sid),
            )

        # Wait up to 8s for the real background scheduler loop (interval 5s) to execute it
        deadline = time.time() + 10.0
        runs = []
        while time.time() < deadline:
            runs = client.get(f"/api/customer/schedules/{sid}/runs", headers=_hdr(cust_token)).json()
            if runs and runs[0]["status"] == "ORDERED":
                break
            time.sleep(0.4)

        assert runs, "Background scheduler did not execute due occurrence in time"
        assert runs[0]["status"] == "ORDERED"
        assert runs[0]["order_id"]

        # Re-running sweep and re-executing same occurrence_key MUST NOT duplicate the order
        run_due_schedules_once()
        dup = execute_schedule_occurrence(sid, occurrence_key=runs[0]["occurrence_key"], trigger="SCHEDULER")
        assert dup["duplicate_prevented"] is True

        with get_connection() as conn:
            oc = conn.execute("SELECT COUNT(*) AS c FROM orders").fetchone()["c"]
        assert oc == 1


def test_pg_concurrent_payment_verify_cart_change_and_refund_cap(pg_client: TestClient):
    cust_token = _login(pg_client, DEMO_CUSTOMER_EMAIL)
    agent_token = _login(pg_client, DEMO_CRM_AGENT_1_EMAIL)
    addrs = pg_client.get("/api/customer/addresses", headers=_hdr(cust_token)).json()

    pg_client.put(
        "/api/customer/cart/items",
        headers=_hdr(cust_token),
        json={"menu_item_id": "dish-pesarattu-protein-dosa", "quantity": 1},
    )
    pay_init = pg_client.post(
        "/api/payments/razorpay/create-order",
        headers=_hdr(cust_token),
        json={"address_id": addrs[0]["id"], "idempotency_key": "pg-pay-idem-1"},
    )
    assert pay_init.status_code == 200, pay_init.text
    rz_order_id = pay_init.json()["razorpay_order_id"]

    # Concurrent payment verifications must create at most 1 order
    barrier = threading.Barrier(3)
    resps = []

    def _verify():
        barrier.wait()
        r = pg_client.post(
            "/api/payments/razorpay/verify",
            headers=_hdr(cust_token),
            json={"razorpay_order_id": rz_order_id, "instrument": "UPI"},
        )
        resps.append(r)

    threads = [threading.Thread(target=_verify) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    ok = [r for r in resps if r.status_code == 200]
    assert len(ok) >= 1
    order_id = ok[0].json()["order"]["id"]
    with get_connection() as conn:
        order_cnt = conn.execute("SELECT COUNT(*) AS c FROM orders").fetchone()["c"]
        tx_status = conn.execute(
            "SELECT status FROM payment_transactions WHERE razorpay_order_id = ?", (rz_order_id,)
        ).fetchone()["status"]
    assert order_cnt == 1
    assert tx_status == "PAID"

    # Refund cap check on PostgreSQL
    grand_total_paise = int(ok[0].json()["order"]["bill"]["grand_total"]) * 100
    r1 = pg_client.post(
        "/api/crm/agent/refunds",
        headers=_hdr(agent_token),
        json={
            "order_id": order_id,
            "refund_type": "PARTIAL",
            "amount_paise": grand_total_paise - 1000,
            "idempotency_key": "pg-rfd-1",
        },
    )
    assert r1.status_code == 201, r1.text
    # Replay same idempotency_key -> no duplicate
    r1_dup = pg_client.post(
        "/api/crm/agent/refunds",
        headers=_hdr(agent_token),
        json={
            "order_id": order_id,
            "refund_type": "PARTIAL",
            "amount_paise": grand_total_paise - 1000,
            "idempotency_key": "pg-rfd-1",
        },
    )
    assert r1_dup.status_code in (200, 201)
    assert r1_dup.json()["id"] == r1.json()["id"]

    # Exceeding cumulative order total must fail
    r_over = pg_client.post(
        "/api/crm/agent/refunds",
        headers=_hdr(agent_token),
        json={
            "order_id": order_id,
            "refund_type": "PARTIAL",
            "amount_paise": 2000,
            "idempotency_key": "pg-rfd-over",
        },
    )
    assert r_over.status_code in (400, 409)
    with get_connection() as conn:
        rc = conn.execute("SELECT COUNT(*) AS c FROM refund_transactions").fetchone()["c"]
    assert rc == 1
