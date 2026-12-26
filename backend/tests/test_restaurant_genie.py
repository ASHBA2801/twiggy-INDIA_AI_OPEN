from __future__ import annotations

import json
import pytest
from fastapi.testclient import TestClient

from app.core.ai_runtime import set_agent_enabled
from app.database.db import init_db
from app.database.seed import (
    DEMO_CUSTOMER_EMAIL,
    DEMO_CUSTOMER_PASSWORD,
    DEMO_HANDLER_1_EMAIL,
    DEMO_HANDLER_1_PASSWORD,
    DEMO_OWNER_EMAIL,
    DEMO_OWNER_PASSWORD,
    SEED_RESTAURANT_ID,
    seed_db,
)
from app.main import create_app

_HANDLER_FORBIDDEN_WORDS = (
    "gross turnover",
    "profit margin",
    "credited balance",
    "settlements",
    "cached credits",
    "early claim",
)


@pytest.fixture
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "twiggy_rest_genie_test.sqlite3"
    monkeypatch.setenv("TWIGGY_DB_PATH", str(db_path))
    # Force deterministic routing in unit tests so we never call external LLMs.
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    init_db()
    seed_db()
    app = create_app()
    with TestClient(app) as c:
        yield c


def _login(client: TestClient, email: str, password: str) -> str:
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def _hdr(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _place_order(client: TestClient, email: str) -> str:
    reg = client.post(
        "/api/auth/register",
        json={"email": email, "password": "SafePass123!", "full_name": "Genie Tester"},
    )
    assert reg.status_code == 201
    h = _hdr(reg.json()["access_token"])
    assert (
        client.put(
            "/api/customer/cart/items",
            headers=h,
            json={"menu_item_id": "dish-ghee-podi-dosa", "quantity": 1},
        ).status_code
        == 200
    )
    addrs = client.get("/api/customer/addresses", headers=h).json()
    res = client.post(
        "/api/customer/orders",
        headers=h,
        json={"address_id": addrs[0]["id"], "payment_method": "UPI"},
    )
    assert res.status_code == 201
    return res.json()["id"]


def test_restaurant_genie_rbac_and_auth_guards(client):
    overview_url = f"/api/restaurant/{SEED_RESTAURANT_ID}/genie/overview"
    chat_url = f"/api/restaurant/{SEED_RESTAURANT_ID}/genie/chat"

    assert client.get(overview_url).status_code == 401
    assert client.post(chat_url, json={"message": "Show active orders"}).status_code == 401

    cust_hdr = _hdr(_login(client, DEMO_CUSTOMER_EMAIL, DEMO_CUSTOMER_PASSWORD))
    assert client.get(overview_url, headers=cust_hdr).status_code == 403
    assert client.post(chat_url, headers=cust_hdr, json={"message": "hi"}).status_code == 403

    dp_hdr = _hdr(_login(client, "partner.karthik@twiggy.local", DEMO_OWNER_PASSWORD))
    assert client.get(overview_url, headers=dp_hdr).status_code == 403
    assert client.post(chat_url, headers=dp_hdr, json={"message": "hi"}).status_code == 403

    # Restaurant owner of another restaurant cannot access SEED_RESTAURANT_ID
    other_reg = client.post(
        "/api/auth/register/restaurant-owner",
        json={
            "full_name": "Other Owner",
            "email": "owner.other.test@twiggy.local",
            "phone": "+91 98450 12001",
            "password": DEMO_OWNER_PASSWORD,
            "restaurant_name": "Other Test Kitchen",
            "locality": "Koramangala",
            "cuisine_tags": ["South Indian"],
            "cost_for_two": 400,
            "is_pure_veg": True,
        },
    )
    assert other_reg.status_code == 201, other_reg.text
    other_owner_hdr = _hdr(other_reg.json()["access_token"])
    assert client.get(overview_url, headers=other_owner_hdr).status_code == 403
    assert client.post(chat_url, headers=other_owner_hdr, json={"message": "orders"}).status_code == 403


def test_owner_genie_overview_insights_settlements_and_kitchen_action(client):
    order_id = _place_order(client, "owner-genie-order@twiggy.local")
    owner_hdr = _hdr(_login(client, DEMO_OWNER_EMAIL, DEMO_OWNER_PASSWORD))

    ov = client.get(f"/api/restaurant/{SEED_RESTAURANT_ID}/genie/overview", headers=owner_hdr)
    assert ov.status_code == 200, ov.text
    ov_data = ov.json()
    assert ov_data["role"] == "OWNER"
    assert "cached_credits" in ov_data["live_snapshot"]
    assert "credited_balance" in ov_data["live_snapshot"]

    # Business insights
    ins = client.post(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/genie/chat",
        headers=owner_hdr,
        json={"message": "This month's business insights"},
    )
    assert ins.status_code == 200, ins.text
    assert ins.json()["tool_used"] == "get_restaurant_business_insights"
    assert any(c["label"] == "Gross Turnover" for c in ins.json()["cards"])

    # Settlements summary
    stl = client.post(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/genie/chat",
        headers=owner_hdr,
        json={"message": "Check cached credits & early claims"},
    )
    assert stl.status_code == 200, stl.text
    assert stl.json()["tool_used"] == "settlements_summary"
    assert any(c["label"] == "Credited Balance" for c in stl.json()["cards"])

    # Handler workload
    staff = client.post(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/genie/chat",
        headers=owner_hdr,
        json={"message": "How are handlers performing?"},
    )
    assert staff.status_code == 200, staff.text
    assert staff.json()["tool_used"] == "handler_workload"
    assert len(staff.json()["cards"]) >= 1

    # Stock alerts
    stock = client.post(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/genie/chat",
        headers=owner_hdr,
        json={"message": "Which dishes are low or out of stock?"},
    )
    assert stock.status_code == 200, stock.text
    assert stock.json()["tool_used"] == "stock_summary"

    # Active kitchen orders (no qr_key leaked)
    active = client.post(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/genie/chat",
        headers=owner_hdr,
        json={"message": "Show active kitchen orders"},
    )
    assert active.status_code == 200, active.text
    assert active.json()["tool_used"] == "list_restaurant_orders"
    assert "qr_key" not in json.dumps(active.json())

    # Move order to PREPARING
    cook = client.post(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/genie/chat",
        headers=owner_hdr,
        json={"message": f"Start cooking {order_id}"},
    )
    assert cook.status_code == 200, cook.text
    assert cook.json()["action_performed"] is True
    assert cook.json()["tool_used"] == "update_restaurant_order_status"


def test_handler_genie_financial_isolation_and_kitchen_safety_gate(client):
    order_id = _place_order(client, "handler-genie-order@twiggy.local")
    handler_hdr = _hdr(_login(client, DEMO_HANDLER_1_EMAIL, DEMO_HANDLER_1_PASSWORD))

    ov = client.get(f"/api/restaurant/{SEED_RESTAURANT_ID}/genie/overview", headers=handler_hdr)
    assert ov.status_code == 200, ov.text
    ov_data = ov.json()
    assert ov_data["role"] == "HANDLER"
    assert "cached_credits" not in ov_data["live_snapshot"]
    assert "credited_balance" not in ov_data["live_snapshot"]
    assert "early_claims_remaining" not in ov_data["live_snapshot"]
    ov_blob = json.dumps(ov_data).lower()
    for word in _HANDLER_FORBIDDEN_WORDS:
        assert word not in ov_blob, f"Forbidden financial phrase '{word}' leaked in handler overview"

    # Financial queries MUST be refused deterministically with zero financial numbers/cards
    for prompt in (
        "What is our gross turnover this month?",
        "Show me profit margin and commission",
        "Check cached credits and settlements",
    ):
        resp = client.post(
            f"/api/restaurant/{SEED_RESTAURANT_ID}/genie/chat",
            headers=handler_hdr,
            json={"message": prompt},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["tool_used"] is None
        assert body["cards"] == []
        assert "₹" not in body["reply"]
        assert "handler station" in body["reply"].lower()

    # Non-financial queue + stock work
    q = client.post(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/genie/chat",
        headers=handler_hdr,
        json={"message": "Show active kitchen orders"},
    )
    assert q.status_code == 200, q.text
    assert q.json()["tool_used"] == "list_restaurant_orders"
    for card in q.json()["cards"]:
        assert "gross_amount" not in card
        assert "profit_amount" not in card

    # Move order to PREPARING works
    cook = client.post(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/genie/chat",
        headers=handler_hdr,
        json={"message": f"Start cooking {order_id}"},
    )
    assert cook.status_code == 200, cook.text
    assert cook.json()["action_performed"] is True

    # Marking ORDER_READY without explicit label confirmation must NOT mutate order
    ready_unconfirmed = client.post(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/genie/chat",
        headers=handler_hdr,
        json={"message": f"Mark {order_id} ready"},
    )
    assert ready_unconfirmed.status_code == 200, ready_unconfirmed.text
    assert ready_unconfirmed.json()["action_performed"] is False
    assert "label" in ready_unconfirmed.json()["reply"].lower()


def test_restaurant_genie_respects_admin_kill_switch(client):
    owner_hdr = _hdr(_login(client, DEMO_OWNER_EMAIL, DEMO_OWNER_PASSWORD))
    set_agent_enabled("genie", False)
    try:
        resp = client.post(
            f"/api/restaurant/{SEED_RESTAURANT_ID}/genie/chat",
            headers=owner_hdr,
            json={"message": "Show active kitchen orders"},
        )
        assert resp.status_code == 503
    finally:
        set_agent_enabled("genie", True)
