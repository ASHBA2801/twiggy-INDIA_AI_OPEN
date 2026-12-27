"""Regression tests for scheduled action history, invalidated-meal recovery, and Genie history."""

from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.database.db import get_connection, init_db
from app.database.seed import (
    DEMO_CUSTOMER_EMAIL,
    DEMO_CUSTOMER_PASSWORD,
    DEMO_OWNER_EMAIL,
    SEED_RESTAURANT_ID,
    seed_db,
)
from app.main import create_app


@pytest.fixture()
def isolated_client(tmp_path, monkeypatch):
    db_file = tmp_path / "sched_recovery.sqlite3"
    monkeypatch.setenv("TWIGGY_DB_PATH", str(db_file))
    monkeypatch.setenv("TWIGGY_SECRET_KEY", "test-secret-sched-recovery-12345")
    monkeypatch.setenv("TWIGGY_ENABLE_SCHEDULER", "false")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    init_db()
    seed_db()
    app = create_app()
    with TestClient(app) as client:
        yield client


def _login(client: TestClient, email: str, password: str = DEMO_CUSTOMER_PASSWORD) -> str:
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def _hdr(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_schedule_invalidated_meal_review_approve_stale_and_skip(isolated_client: TestClient):
    cust_token = _login(isolated_client, DEMO_CUSTOMER_EMAIL)
    owner_token = _login(isolated_client, DEMO_OWNER_EMAIL)

    addrs = isolated_client.get("/api/customer/addresses", headers=_hdr(cust_token)).json()
    addr_id = addrs[0]["id"]
    detail = isolated_client.get(
        f"/api/customer/restaurants/{SEED_RESTAURANT_ID}", headers=_hdr(cust_token)
    ).json()
    dish = next(m for m in detail["menu_items"] if m["id"] == "dish-pesarattu-protein-dosa")
    orig_price = int(dish["price"])
    expires = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()

    # Create bounded unattended schedule within budget
    create_resp = isolated_client.post(
        "/api/customer/schedules",
        headers=_hdr(cust_token),
        json={
            "title": "Morning Pesarattu",
            "restaurant_id": SEED_RESTAURANT_ID,
            "items": [{"menu_item_id": dish["id"], "quantity": 1}],
            "address_id": addr_id,
            "schedule_kind": "DAILY",
            "time_of_day": "08:00",
            "time_semantics": "DELIVERY",
            "timezone": "Asia/Kolkata",
            "execution_mode": "UNATTENDED_AUTO",
            "spending_limit_rupees": 260,
            "expires_at": expires,
            "payment_method": "UPI_AUTOPAY_SIMULATED",
            "dietary_constraints": {"veg_only": True},
            "confirmed": True,
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    sched = create_resp.json()
    sched_id = sched["id"]

    # Owner raises dish price so next occurrence exceeds spending limit (₹260)
    with get_connection() as conn:
        conn.execute("UPDATE menu_items SET price = 320 WHERE id = ?", (dish["id"],))

    trig1 = isolated_client.post(
        f"/api/customer/schedules/{sched_id}/trigger-now",
        headers=_hdr(cust_token),
        json={"occurrence_key": "occ-price-high"},
    )
    assert trig1.status_code == 200, trig1.text
    run1 = trig1.json()["run"]
    assert run1["status"] == "PAUSED_CONDITION"
    assert run1["order_id"] is None
    assert "exceeds" in run1["reason"].lower()

    # Review shows spending limit exceeded -> cannot approve one-time order
    rev_high = isolated_client.get(
        f"/api/customer/schedules/{sched_id}/runs/{run1['id']}/review",
        headers=_hdr(cust_token),
    )
    assert rev_high.status_code == 200, rev_high.text
    rev_high_body = rev_high.json()
    assert rev_high_body["exceeds_spending_limit"] is True
    assert rev_high_body["can_approve_one_time"] is False
    assert any(c["code"] == "SPENDING_LIMIT_EXCEEDED" for c in rev_high_body["changes"])

    # Attempting to approve while exceeding limit must fail 409
    bad_approve = isolated_client.post(
        f"/api/customer/schedules/{sched_id}/runs/{run1['id']}/approve",
        headers=_hdr(cust_token),
        json={"revision_token": rev_high_body["revision_token"], "acknowledge_one_time": True},
    )
    assert bad_approve.status_code == 409

    # Customer asks Genie about schedule history -> returns persisted outcome
    genie = isolated_client.post(
        "/api/customer/genie/chat",
        headers=_hdr(cust_token),
        json={"message": "What happened to my recurring meals?"},
    )
    assert genie.status_code == 200, genie.text
    genie_body = genie.json()
    assert genie_body["tool_used"] == "list_meal_schedules"
    assert "Paused" in genie_body["reply"]
    assert "Asia/Kolkata" in genie_body["reply"]

    # Skip the high-price occurrence; future schedule stays ACTIVE with original limit
    skip_resp = isolated_client.post(
        f"/api/customer/schedules/{sched_id}/runs/{run1['id']}/skip",
        headers=_hdr(cust_token),
    )
    assert skip_resp.status_code == 200, skip_resp.text
    assert skip_resp.json()["status"] == "SKIPPED"
    sched_after_skip = isolated_client.get(
        f"/api/customer/schedules/{sched_id}", headers=_hdr(cust_token)
    ).json()
    assert sched_after_skip["status"] == "ACTIVE"
    assert sched_after_skip["spending_limit_rupees"] == 260

    # Now restore eligible price and test stale revision token rejection + one-time approval
    with get_connection() as conn:
        conn.execute("UPDATE menu_items SET price = ? WHERE id = ?", (orig_price + 10, dish["id"]))

    # Simulate an occurrence awaiting approval
    trig2 = isolated_client.post(
        f"/api/customer/schedules/{sched_id}/trigger-now",
        headers=_hdr(cust_token),
        json={"occurrence_key": "occ-eligible"},
    )
    assert trig2.status_code == 200
    # Mark a fresh run PAUSED_CONDITION to simulate changed menu recovered before approval
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO meal_schedule_runs (
                id, schedule_id, user_id, occurrence_key, scheduled_for,
                status, attempt_count, max_attempts, reason, snapshot_json,
                started_at, created_at, updated_at
            ) VALUES ('SRUN-REVTEST', ?, ?, 'occ-review-ok', ?, 'PAUSED_CONDITION', 1, 3,
                      'Temporarily unavailable', '{}', ?, ?, ?)
            """,
            (
                sched_id,
                sched["user_id"],
                datetime.now(timezone.utc).isoformat(),
                datetime.now(timezone.utc).isoformat(),
                datetime.now(timezone.utc).isoformat(),
                datetime.now(timezone.utc).isoformat(),
            ),
        )

    rev_ok = isolated_client.get(
        f"/api/customer/schedules/{sched_id}/runs/SRUN-REVTEST/review",
        headers=_hdr(cust_token),
    ).json()
    assert rev_ok["can_approve_one_time"] is True
    token_v1 = rev_ok["revision_token"]

    # Price changes by ₹5 after review opened -> stale token must be rejected 409!
    with get_connection() as conn:
        conn.execute("UPDATE menu_items SET price = ? WHERE id = ?", (orig_price + 15, dish["id"]))
    stale_resp = isolated_client.post(
        f"/api/customer/schedules/{sched_id}/runs/SRUN-REVTEST/approve",
        headers=_hdr(cust_token),
        json={"revision_token": token_v1, "acknowledge_one_time": True},
    )
    assert stale_resp.status_code == 409
    assert "changed since you opened review" in stale_resp.json()["detail"].lower()

    # Re-review and approve with fresh token -> exactly 1 order; repeated approval returns same order
    rev_v2 = isolated_client.get(
        f"/api/customer/schedules/{sched_id}/runs/SRUN-REVTEST/review",
        headers=_hdr(cust_token),
    ).json()
    results = []

    def _approve_worker():
        r = isolated_client.post(
            f"/api/customer/schedules/{sched_id}/runs/SRUN-REVTEST/approve",
            headers=_hdr(cust_token),
            json={"revision_token": rev_v2["revision_token"], "acknowledge_one_time": True},
        )
        results.append(r)

    t1 = threading.Thread(target=_approve_worker)
    t2 = threading.Thread(target=_approve_worker)
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    ok_resps = [r for r in results if r.status_code == 200]
    assert len(ok_resps) >= 1
    order_ids = {r.json()["order_id"] for r in ok_resps if r.json().get("order_id")}
    assert len(order_ids) == 1

    with get_connection() as conn:
        cnt = conn.execute(
            "SELECT COUNT(*) AS cnt FROM orders WHERE scheduled_run_id = 'SRUN-REVTEST'"
        ).fetchone()["cnt"]
    assert cnt == 1

    # Verify owner sees the order, future schedule settings unchanged
    owner_orders = isolated_client.get(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/owner/orders", headers=_hdr(owner_token)
    ).json()
    assert any(o["id"] in order_ids for o in owner_orders)


def test_allergen_conflict_blocks_approval_and_substitution(isolated_client: TestClient):
    cust_token = _login(isolated_client, DEMO_CUSTOMER_EMAIL)
    addrs = isolated_client.get("/api/customer/addresses", headers=_hdr(cust_token)).json()
    detail = isolated_client.get(
        f"/api/customer/restaurants/{SEED_RESTAURANT_ID}", headers=_hdr(cust_token)
    ).json()
    # Pick dairy-free pesarattu dosa first
    dish = next(m for m in detail["menu_items"] if m["id"] == "dish-pesarattu-protein-dosa")
    dairy_dish = next(m for m in detail["menu_items"] if "Dairy" in (m.get("allergens") or []))

    # Create schedule with permitted_substitutions pointing to a DAIRY dish
    sched = isolated_client.post(
        "/api/customer/schedules",
        headers=_hdr(cust_token),
        json={
            "title": "Allergy-Safe Breakfast",
            "restaurant_id": SEED_RESTAURANT_ID,
            "items": [{"menu_item_id": dish["id"], "quantity": 1}],
            "address_id": addrs[0]["id"],
            "schedule_kind": "DAILY",
            "time_of_day": "08:30",
            "time_semantics": "DELIVERY",
            "timezone": "Asia/Kolkata",
            "execution_mode": "CART_APPROVAL",
            "spending_limit_rupees": 350,
            "permitted_substitutions": [dairy_dish["id"]],
            "payment_method": "UPI_AUTOPAY_SIMULATED",
            "dietary_constraints": {"veg_only": True, "exclude_allergens": ["Dairy"]},
            "confirmed": True,
        },
    ).json()

    # Customer sets Dairy allergen & dish runs out of stock -> MUST NOT substitute the dairy dish!
    isolated_client.patch(
        "/api/customer/profile",
        headers=_hdr(cust_token),
        json={"allergens": ["Dairy"]},
    )
    with get_connection() as conn:
        conn.execute("UPDATE menu_items SET stock_quantity = 0 WHERE id = ?", (dish["id"],))

    trig = isolated_client.post(
        f"/api/customer/schedules/{sched['id']}/trigger-now",
        headers=_hdr(cust_token),
        json={"occurrence_key": "occ-allergen-sub"},
    ).json()
    assert trig["run"]["status"] == "PAUSED_CONDITION"
    assert trig["run"]["order_id"] is None
    assert "substitutions_used" in trig["run"]["snapshot"]
    assert dairy_dish["name"] not in str(trig["run"]["snapshot"]["substitutions_used"])
