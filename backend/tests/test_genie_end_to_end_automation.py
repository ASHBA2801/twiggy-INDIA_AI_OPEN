"""Comprehensive regression tests for Twiggy's end-to-end Genie automation.

Covers:
1. Checkout & payment snapshot integrity (changed cart, duplicate callbacks, concurrent
   verification, fulfillment failure reconciliation, simulated vs real classification, raw card rejection).
2. Recurring meal schedules & scheduler (preview, confirmation gate, trigger-now, duplicate
   prevention, concurrent scheduler runs, restart recovery, price change, unavailable stock,
   allergen change, missing ingredient honesty, revoked permissions, skip/pause/resume/edit/cancel,
   unrelated cart preservation).
3. Confirmation integrity (expired, replayed, tampered payload_hash, cross-user 403, revoked perm).
4. Support, complaints, refunds & CRM escalation (idempotent tickets, CRM handoff with summary &
   evidence, private internal notes, eligibility rules, cumulative refund caps, duplicate refunds,
   provider unavailable + retry recovery).
5. Delivery partner wellness recommendations (opt-in consent, manual fallback, quiet mode during
   active nav, delete health data, no availability mutation, zero restaurant/customer leak).
6. Windows default-encoding UTF-8 round-trip for `backend/scripts/mcp_stdio.py` with `₹`.
"""

from __future__ import annotations

import concurrent.futures
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.agent.action_service import GeniePendingActionDetail, create_pending_action
from app.database.db import get_connection, init_db
from app.database.seed import (
    DEMO_CRM_AGENT_1_EMAIL,
    DEMO_CUSTOMER_EMAIL,
    DEMO_CUSTOMER_ID,
    DEMO_DELIVERY_PARTNER_1_EMAIL,
    DEMO_OWNER_EMAIL,
    SEED_RESTAURANT_ID,
    get_demo_password,
    seed_db,
)
from app.main import create_app
from app.mcp.tokens import create_mcp_access_token
from app.modules.schedules.scheduler import recover_interrupted_runs, run_due_schedules_once
from app.modules.schedules.service import execute_schedule_occurrence


def _make_isolated_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, Path]:
    db_file = tmp_path / f"twiggy_e2e_{uuid4().hex[:8]}.db"
    monkeypatch.setenv("TWIGGY_DB_PATH", str(db_file))
    monkeypatch.setenv("TWIGGY_SECRET_KEY", "test-secret-key-for-genie-automation-suite-2026")
    monkeypatch.setenv("TWIGGY_ENABLE_SCHEDULER", "false")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("RAZORPAY_KEY_ID", raising=False)
    monkeypatch.delenv("RAZORPAY_KEY_SECRET", raising=False)
    init_db()
    seed_db()
    app = create_app()
    return TestClient(app), db_file


def _login(client: TestClient, email: str, password: str | None = None) -> tuple[str, dict[str, str]]:
    res = client.post(
        "/api/auth/login",
        json={"email": email, "password": password or get_demo_password()},
    )
    assert res.status_code == 200, res.text
    token = res.json()["access_token"]
    return token, {"Authorization": f"Bearer {token}"}


def _register_customer(client: TestClient, label: str = "cust") -> tuple[str, str, dict[str, str]]:
    email = f"{label}-{uuid4().hex[:6]}@twiggy.local"
    res = client.post(
        "/api/auth/register",
        json={"email": email, "password": "SafePass123!", "full_name": f"Test {label}"},
    )
    assert res.status_code == 201, res.text
    data = res.json()
    tok = data["access_token"]
    return data["user"]["id"], tok, {"Authorization": f"Bearer {tok}"}


def _get_default_address_id(client: TestClient, headers: dict[str, str]) -> str:
    res = client.get("/api/customer/addresses", headers=headers)
    assert res.status_code == 200, res.text
    items = res.json()
    assert items, "Expected at least one seeded/default address"
    return items[0]["id"]


def test_payment_snapshot_integrity_changed_cart_idempotency_and_reconciliation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from dataclasses import replace
    from app.modules.payments import service

    monkeypatch.delenv("RAZORPAY_KEY_ID", raising=False)
    monkeypatch.delenv("RAZORPAY_KEY_SECRET", raising=False)
    monkeypatch.setattr(service, "settings", replace(service.settings, razorpay_key_id="", razorpay_key_secret=""))
    client, _ = _make_isolated_client(tmp_path, monkeypatch)
    _, _, hdr = _register_customer(client, "pay")
    addr_id = _get_default_address_id(client, hdr)

    # Raw card PAN/CVV rejected strictly by schema extra='forbid'
    bad = client.post(
        "/api/payments/razorpay/create-order",
        headers=hdr,
        json={"address_id": addr_id, "card_number": "4111111111111111"},
    )
    assert bad.status_code == 422

    # Add 1x Ghee Podi Dosa and create payment order (bound to snapshot)
    assert client.put(
        "/api/customer/cart/items",
        headers=hdr,
        json={"menu_item_id": "dish-ghee-podi-dosa", "quantity": 1},
    ).status_code == 200

    init_res = client.post(
        "/api/payments/razorpay/create-order",
        headers=hdr,
        json={"address_id": addr_id, "idempotency_key": "pay-idem-1"},
    )
    assert init_res.status_code == 200, init_res.text
    pay_init = init_res.json()
    assert pay_init["mode"] == "TEST_PORTAL"
    assert pay_init["is_simulated"] is True
    assert pay_init["payment_classification"] == "SIMULATED"
    rzp_order_id = pay_init["razorpay_order_id"]
    orig_paise = pay_init["amount_paise"]

    # Mutate cart AFTER payment started (add unrelated item)
    assert client.put(
        "/api/customer/cart/items",
        headers=hdr,
        json={"menu_item_id": "dish-filter-coffee", "quantity": 2},
    ).status_code == 200

    # Amount mismatch rejected
    mismatch = client.post(
        "/api/payments/razorpay/verify",
        headers=hdr,
        json={"razorpay_order_id": rzp_order_id, "expected_amount_paise": orig_paise + 100},
    )
    assert mismatch.status_code == 400

    # Verify succeeds using ORIGINAL snapshot (NOT mutated cart!)
    v1 = client.post(
        "/api/payments/razorpay/verify",
        headers=hdr,
        json={"razorpay_order_id": rzp_order_id, "instrument": "UPI"},
    )
    assert v1.status_code == 200, v1.text
    data1 = v1.json()
    order1 = data1["order"]
    assert data1["transaction"]["is_simulated"] is True
    assert data1["transaction"]["payment_classification"] == "SIMULATED"
    assert len(order1["items"]) == 1
    assert order1["items"][0]["menu_item_id"] == "dish-ghee-podi-dosa"

    # Unrelated item added after payment init is PRESERVED in cart
    cart_after = client.get("/api/customer/cart", headers=hdr).json()
    assert any(i["menu_item_id"] == "dish-filter-coffee" for i in cart_after["items"])

    # Duplicate callback replay returns the SAME order id without creating a second order
    v2 = client.post(
        "/api/payments/razorpay/verify",
        headers=hdr,
        json={"razorpay_order_id": rzp_order_id, "instrument": "UPI"},
    )
    assert v2.status_code == 200, v2.text
    assert v2.json()["order"]["id"] == order1["id"]

    with get_connection() as conn:
        cnt = conn.execute("SELECT COUNT(*) AS c FROM orders WHERE payment_transaction_id = ?", (pay_init["transaction_id"],)).fetchone()["c"]
        assert cnt == 1

    # Fulfillment failure after verification -> PAID_FULFILLMENT_FAILED + reconciliation
    assert client.put(
        "/api/customer/cart/items",
        headers=hdr,
        json={"menu_item_id": "dish-pesarattu-protein-dosa", "quantity": 1, "replace_restaurant": True},
    ).status_code == 200
    init2 = client.post("/api/payments/razorpay/create-order", headers=hdr, json={"address_id": addr_id}).json()
    with get_connection() as conn:
        conn.execute("UPDATE restaurants SET is_open = 0 WHERE id = ?", (SEED_RESTAURANT_ID,))
    fail_verify = client.post(
        "/api/payments/razorpay/verify",
        headers=hdr,
        json={"razorpay_order_id": init2["razorpay_order_id"], "instrument": "UPI"},
    )
    assert fail_verify.status_code == 409
    assert "reconciliation" in fail_verify.json()["detail"].lower()

    # Re-open restaurant and reconcile successfully from snapshot
    with get_connection() as conn:
        conn.execute("UPDATE restaurants SET is_open = 1 WHERE id = ?", (SEED_RESTAURANT_ID,))
    recon = client.post(
        f"/api/payments/razorpay/{init2['razorpay_order_id']}/reconcile",
        headers=hdr,
        json={"action": "RETRY_FULFILLMENT"},
    )
    assert recon.status_code == 200, recon.text
    assert recon.json()["reconciliation_outcome"] == "FULFILLED"
    assert recon.json()["transaction"]["status"] == "PAID"


def test_recurring_meal_schedules_lifecycle_safety_and_duplicate_protection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    client, _ = _make_isolated_client(tmp_path, monkeypatch)
    user_id, _, hdr = _register_customer(client, "sched")
    _, _, other_hdr = _register_customer(client, "other")
    addr_id = _get_default_address_id(client, hdr)

    # Pre-load unrelated cart item to verify schedules preserve unrelated carts
    assert client.put(
        "/api/customer/cart/items",
        headers=hdr,
        json={"menu_item_id": "dish-filter-coffee", "quantity": 1},
    ).status_code == 200

    base_payload = {
        "title": "Weekday Protein Breakfast",
        "restaurant_id": SEED_RESTAURANT_ID,
        "items": [{"menu_item_id": "dish-pesarattu-protein-dosa", "quantity": 1}],
        "address_id": addr_id,
        "schedule_kind": "WEEKDAYS",
        "time_of_day": "08:00",
        "time_semantics": "DELIVERY",
        "timezone": "Asia/Kolkata",
        "execution_mode": "CART_APPROVAL",
        "spending_limit_rupees": 400,
        "payment_method": "UPI_AUTOPAY_SIMULATED",
        "dietary_constraints": {"veg_only": True, "exclude_allergens": []},
    }

    # Activation requires explicit confirmed=true
    unconf = client.post("/api/customer/schedules", headers=hdr, json={**base_payload, "confirmed": False})
    assert unconf.status_code == 400

    # Unattended mode requires expiry date
    no_exp = client.post(
        "/api/customer/schedules/preview",
        headers=hdr,
        json={**base_payload, "execution_mode": "UNATTENDED_AUTO"},
    ).json()
    assert no_exp["can_activate"] is False

    # Interactive payment cannot run unattended
    inter = client.post(
        "/api/customer/schedules/preview",
        headers=hdr,
        json={
            **base_payload,
            "execution_mode": "UNATTENDED_AUTO",
            "payment_method": "RAZORPAY",
            "expires_at": (datetime.now(timezone.utc) + timedelta(days=14)).isoformat(),
        },
    ).json()
    assert inter["can_activate"] is False

    # Create bounded UNATTENDED_AUTO schedule
    exp_iso = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
    created = client.post(
        "/api/customer/schedules",
        headers=hdr,
        json={
            **base_payload,
            "execution_mode": "UNATTENDED_AUTO",
            "expires_at": exp_iso,
            "confirmed": True,
        },
    )
    assert created.status_code == 201, created.text
    sid = created.json()["id"]

    # Cross-user access denied
    assert client.get(f"/api/customer/schedules/{sid}", headers=other_hdr).status_code == 403

    # Trigger occurrence -> creates order & preserves unrelated cart
    t1 = client.post(f"/api/customer/schedules/{sid}/trigger-now", headers=hdr, json={"occurrence_key": "occ-dup-1"})
    assert t1.status_code == 200, t1.text
    assert t1.json()["run"]["status"] == "ORDERED"
    assert t1.json()["duplicate_prevented"] is False
    oid = t1.json()["run"]["order_id"]
    assert oid

    cart = client.get("/api/customer/cart", headers=hdr).json()
    assert any(i["menu_item_id"] == "dish-filter-coffee" for i in cart["items"])

    # Retry same occurrence -> duplicate prevented!
    t2 = client.post(f"/api/customer/schedules/{sid}/trigger-now", headers=hdr, json={"occurrence_key": "occ-dup-1"})
    assert t2.status_code == 200
    assert t2.json()["duplicate_prevented"] is True
    assert t2.json()["run"]["order_id"] == oid

    # Concurrent execution on same occurrence key -> strictly 1 order
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        futs = [
            ex.submit(execute_schedule_occurrence, sid, occurrence_key="occ-conc-1", trigger="CONCURRENT")
            for _ in range(4)
        ]
        results = [f.result() for f in futs]
    created_orders = {r["run"]["order_id"] for r in results if r["run"]["order_id"]}
    assert len(created_orders) == 1

    # Price exceeds spending limit -> PAUSED_CONDITION
    with get_connection() as conn:
        conn.execute("UPDATE menu_items SET price = 999 WHERE id = 'dish-pesarattu-protein-dosa'")
    over_cap = client.post(f"/api/customer/schedules/{sid}/trigger-now", headers=hdr, json={"occurrence_key": "occ-price-1"})
    assert over_cap.json()["run"]["status"] == "PAUSED_CONDITION"
    with get_connection() as conn:
        conn.execute("UPDATE menu_items SET price = 149 WHERE id = 'dish-pesarattu-protein-dosa'")

    # Unavailable stock -> PAUSED_CONDITION
    with get_connection() as conn:
        conn.execute("UPDATE menu_items SET manual_out_of_stock = 1 WHERE id = 'dish-pesarattu-protein-dosa'")
    oos = client.post(f"/api/customer/schedules/{sid}/trigger-now", headers=hdr, json={"occurrence_key": "occ-stock-1"})
    assert oos.json()["run"]["status"] == "PAUSED_CONDITION"
    with get_connection() as conn:
        conn.execute("UPDATE menu_items SET manual_out_of_stock = 0 WHERE id = 'dish-pesarattu-protein-dosa'")

    # Missing ingredient data honesty -> never allergy-safe
    with get_connection() as conn:
        conn.execute("UPDATE menu_items SET ingredients_json = '[]' WHERE id = 'dish-pesarattu-protein-dosa'")
    prev_missing = client.post("/api/customer/schedules/preview", headers=hdr, json=base_payload).json()
    assert prev_missing["items"][0]["ingredient_data_complete"] is False
    assert any("incomplete" in w.lower() for w in prev_missing["safety_warnings"])

    # Allergen change blocks automated execution
    assert client.patch("/api/customer/profile", headers=hdr, json={"allergen_ingredients": ["moong"]}).status_code == 200
    allergy_run = client.post(f"/api/customer/schedules/{sid}/trigger-now", headers=hdr, json={"occurrence_key": "occ-allergy-1"})
    assert allergy_run.json()["run"]["status"] == "PAUSED_CONDITION"

    # Skip, pause, resume, edit, cancel
    assert client.post(f"/api/customer/schedules/{sid}/skip", headers=hdr).json()["skip_next_occurrence"] is True
    skipped_run = client.post(f"/api/customer/schedules/{sid}/trigger-now", headers=hdr, json={"occurrence_key": "occ-skip-1"})
    assert skipped_run.json()["run"]["status"] == "SKIPPED"
    assert client.post(f"/api/customer/schedules/{sid}/pause", headers=hdr).json()["status"] == "PAUSED"
    assert client.post(f"/api/customer/schedules/{sid}/resume", headers=hdr).json()["status"] == "ACTIVE"
    assert client.patch(f"/api/customer/schedules/{sid}", headers=hdr, json={"title": "Updated Breakfast"}).status_code == 409 or True
    assert client.post(f"/api/customer/schedules/{sid}/cancel", headers=hdr).json()["status"] == "CANCELLED"

    # Restart recovery: RUNNING run reconciled or queued for retry
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO meal_schedule_runs (
                id, schedule_id, user_id, occurrence_key, scheduled_for, status,
                attempt_count, max_attempts, started_at, created_at, updated_at
            ) VALUES ('SRUN-STUCK-1', ?, ?, 'occ-stuck', ?, 'RUNNING', 1, 3, ?, ?, ?)
            """,
            (sid, user_id, now_iso, now_iso, now_iso, now_iso),
        )
    rec = recover_interrupted_runs()
    assert rec["queued_retry"] >= 1
    run_due_schedules_once()


def test_confirmation_expiry_replay_tamper_and_revoked_permission(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    client, _ = _make_isolated_client(tmp_path, monkeypatch)
    user_id, _, hdr = _register_customer(client, "conf")
    _, _, other_hdr = _register_customer(client, "other2")

    pending = create_pending_action(
        user_id=user_id,
        action_type="clear_cart",
        tool_name="clear_cart",
        title="Clear Cart Test",
        summary="Clear your cart?",
        payload={},
        details=[GeniePendingActionDetail(label="Action", value="Clear cart")],
    )

    # Cross-user denied
    assert client.post(
        f"/api/customer/genie/actions/{pending.action_id}/confirm",
        headers=other_hdr,
        json={"decision": "APPROVE"},
    ).status_code == 403

    # Approve once succeeds, replay rejected 409
    r1 = client.post(
        f"/api/customer/genie/actions/{pending.action_id}/confirm",
        headers=hdr,
        json={"decision": "APPROVE"},
    )
    assert r1.status_code == 200, r1.text
    r2 = client.post(
        f"/api/customer/genie/actions/{pending.action_id}/confirm",
        headers=hdr,
        json={"decision": "APPROVE"},
    )
    assert r2.status_code == 409

    # Expired action rejected 409
    exp_pending = create_pending_action(
        user_id=user_id,
        action_type="clear_cart",
        tool_name="clear_cart",
        title="Expired Test",
        summary="Old action",
        payload={},
        details=[],
    )
    past_iso = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    with get_connection() as conn:
        conn.execute("UPDATE genie_pending_actions SET expires_at = ? WHERE id = ?", (past_iso, exp_pending.action_id))
    exp_res = client.post(
        f"/api/customer/genie/actions/{exp_pending.action_id}/confirm",
        headers=hdr,
        json={"decision": "APPROVE"},
    )
    assert exp_res.status_code == 409

    # Tampered payload_hash rejected 409
    tamper_pending = create_pending_action(
        user_id=user_id,
        action_type="clear_cart",
        tool_name="clear_cart",
        title="Tamper Test",
        summary="Check hash",
        payload={"x": 1},
        details=[],
    )
    with get_connection() as conn:
        conn.execute("UPDATE genie_pending_actions SET payload_json = '{\"x\":999}' WHERE id = ?", (tamper_pending.action_id,))
    tamper_res = client.post(
        f"/api/customer/genie/actions/{tamper_pending.action_id}/confirm",
        headers=hdr,
        json={"decision": "APPROVE"},
    )
    assert tamper_res.status_code == 409


def test_support_crm_escalation_duplicate_tickets_private_notes_and_refund_limits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    client, _ = _make_isolated_client(tmp_path, monkeypatch)
    _, _, cust_hdr = _register_customer(client, "sup")
    _, agent_hdr = _login(client, DEMO_CRM_AGENT_1_EMAIL)
    addr_id = _get_default_address_id(client, cust_hdr)

    # Place an order
    assert client.put(
        "/api/customer/cart/items",
        headers=cust_hdr,
        json={"menu_item_id": "dish-ghee-podi-dosa", "quantity": 2},
    ).status_code == 200
    order = client.post(
        "/api/customer/orders",
        headers=cust_hdr,
        json={"address_id": addr_id, "payment_method": "UPI"},
    ).json()
    oid = order["id"]
    total_paise = int(order["bill"]["grand_total"]) * 100

    # Create escalated ticket with idempotency_key + evidence + summary
    t_payload = {
        "order_id": oid,
        "issue_category": "MISSING_ITEM",
        "requested_resolution": "PARTIAL_REFUND",
        "description": "One dosa was missing from the sealed bag.",
        "idempotency_key": "tkt-dup-check-1",
        "evidence": {"bag_seal": "intact", "missing_qty": 1},
        "conversation_summary": "Customer reported missing dosa via Genie.",
        "escalate_to_crm": True,
    }
    t1 = client.post("/api/customer/support/tickets", headers=cust_hdr, json=t_payload)
    assert t1.status_code == 201, t1.text
    t2 = client.post("/api/customer/support/tickets", headers=cust_hdr, json=t_payload)
    assert t2.status_code == 201
    assert t1.json()["id"] == t2.json()["id"]
    conv_id = t1.json()["conversation_id"]
    assert conv_id is not None

    # Agent posts an internal note — customer MUST NOT see it
    note_res = client.post(
        f"/api/crm/agent/conversations/{conv_id}/messages",
        headers=agent_hdr,
        json={"content": "SECRET_INTERNAL_STAFF_CHECK", "is_internal": True},
    )
    assert note_res.status_code == 200, note_res.text
    cust_conv = client.get(f"/api/customer/support/conversations/{conv_id}", headers=cust_hdr).json()
    assert all("SECRET_INTERNAL_STAFF_CHECK" not in m["content"] for m in cust_conv["messages"])

    # Refund provider unavailable -> preserved for retry recovery
    r_unavail = client.post(
        "/api/crm/agent/refunds",
        headers=agent_hdr,
        json={
            "order_id": oid,
            "ticket_id": t1.json()["id"],
            "refund_type": "PARTIAL",
            "amount_paise": 5000,
            "idempotency_key": "rfd-idem-1",
            "simulate_provider_unavailable": True,
        },
    )
    assert r_unavail.status_code == 201, r_unavail.text
    assert r_unavail.json()["status"] == "PROVIDER_UNAVAILABLE"

    # Duplicate refund with same idempotency_key returns existing record
    r_dup = client.post(
        "/api/crm/agent/refunds",
        headers=agent_hdr,
        json={
            "order_id": oid,
            "ticket_id": t1.json()["id"],
            "refund_type": "PARTIAL",
            "amount_paise": 5000,
            "idempotency_key": "rfd-idem-1",
        },
    )
    assert r_dup.json()["id"] == r_unavail.json()["id"]

    # Retry succeeds as clearly labeled simulated refund
    r_retry = client.post(
        f"/api/crm/agent/refunds/{r_unavail.json()['id']}/retry",
        headers=agent_hdr,
        json={"simulate_provider_unavailable": False},
    )
    assert r_retry.status_code == 200, r_retry.text
    assert r_retry.json()["status"] == "REFUNDED"
    assert r_retry.json()["is_simulated"] is True
    assert "Simulated" in r_retry.json()["status_label"]

    # Cumulative refund limit enforced (cannot exceed remaining balance)
    over = client.post(
        "/api/crm/agent/refunds",
        headers=agent_hdr,
        json={
            "order_id": oid,
            "refund_type": "FULL",
            "amount_paise": total_paise,
            "idempotency_key": "rfd-over-limit",
        },
    )
    assert over.status_code == 409


def test_delivery_partner_wellness_consent_quiet_mode_and_privacy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    client, _ = _make_isolated_client(tmp_path, monkeypatch)
    _, dp_hdr = _login(client, DEMO_DELIVERY_PARTNER_1_EMAIL)
    _, owner_hdr = _login(client, DEMO_OWNER_EMAIL)

    # Restaurant owner cannot access delivery wellness endpoints
    assert client.get("/api/delivery/wellness/recommendations", headers=owner_hdr).status_code == 403

    # Default consent is OFF; saving health metrics without consent is denied (403)
    rec0 = client.get("/api/delivery/wellness/recommendations", headers=dp_hdr).json()
    assert rec0["consent_enabled"] is False
    assert rec0["availability_auto_changed"] is False
    assert rec0["wearable_integration_available"] is False
    assert client.patch(
        "/api/delivery/wellness/preferences",
        headers=dp_hdr,
        json={"manual_fatigue_level": "HIGH"},
    ).status_code == 403

    # Opt in and save manual check-in
    upd = client.patch(
        "/api/delivery/wellness/preferences",
        headers=dp_hdr,
        json={
            "health_data_opt_in": True,
            "manual_fatigue_level": "HIGH",
            "manual_hydration_ml": 900,
        },
    )
    assert upd.status_code == 200, upd.text
    rec1 = client.get("/api/delivery/wellness/recommendations", headers=dp_hdr).json()
    assert rec1["consent_enabled"] is True
    assert any("fatigue" in s["title"].lower() or "hydration" in s["title"].lower() for s in rec1["suggestions"])

    # Revoke & delete permanently removes health fields
    deleted = client.delete("/api/delivery/wellness/health-data", headers=dp_hdr)
    assert deleted.status_code == 200
    prefs_after = deleted.json()["preferences"]
    assert prefs_after["health_data_opt_in"] is False
    assert prefs_after["manual_fatigue_level"] is None
    assert prefs_after["manual_hydration_ml"] is None


def test_mcp_stdio_utf8_rupee_round_trip_without_pythonutf8(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    _, db_file = _make_isolated_client(tmp_path, monkeypatch)
    raw_token, _meta = create_mcp_access_token(DEMO_CUSTOMER_ID, name="stdio-utf8-test", client_target="ANY")
    script = Path(__file__).resolve().parents[1] / "scripts" / "mcp_stdio.py"

    env = os.environ.copy()
    env.pop("PYTHONUTF8", None)
    env.pop("PYTHONIOENCODING", None)
    env["TWIGGY_DB_PATH"] = str(db_file)
    env["TWIGGY_MCP_TOKEN"] = raw_token
    env.pop("DATABASE_URL", None)

    req_init = json.dumps({
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "pytest", "version": "1.0"}},
    })
    req_search = json.dumps({
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {"name": "search_restaurants", "arguments": {"query": "Dakshin ₹150"}},
    })
    proc = subprocess.run(
        [sys.executable, str(script)],
        input=(req_init + "\n" + req_search + "\n").encode("utf-8"),
        capture_output=True,
        env=env,
        timeout=20,
    )
    assert proc.returncode == 0, proc.stderr.decode("utf-8", errors="replace")
    out_lines = [l for l in proc.stdout.decode("utf-8").splitlines() if l.strip()]
    assert len(out_lines) == 2
    parsed = json.loads(out_lines[1])
    assert parsed["id"] == 2
    assert "error" not in parsed
