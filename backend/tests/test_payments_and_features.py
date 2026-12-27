"""Tests for admin live order tracking, restaurant customer-portal removal,
separate delivery/restaurant registration endpoints, and Razorpay test payments portal.
"""

from __future__ import annotations

import hashlib
import hmac
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.database.db import get_connection, init_db
from app.database.seed import seed_db
from app.main import create_app


@pytest.fixture()
def env(tmp_path, monkeypatch):
    db_file = tmp_path / "new_features_test.sqlite3"
    monkeypatch.setenv("TWIGGY_DB_PATH", str(db_file))
    monkeypatch.setenv("TWIGGY_SECRET_KEY", "test-secret-key-for-new-features-123456")
    monkeypatch.delenv("RAZORPAY_KEY_ID", raising=False)
    monkeypatch.delenv("RAZORPAY_KEY_SECRET", raising=False)
    init_db()
    seed_db()
    app = create_app()
    client = TestClient(app)
    return client


def _login(client: TestClient, email: str, password: str = "TwiggyPass123!") -> dict[str, str]:
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_restaurant_roles_blocked_from_customer_portal(env: TestClient):
    client = env
    owner_headers = _login(client, "owner.dakshin@twiggy.local")
    handler_headers = _login(client, "handler.kiran@twiggy.local")

    for headers in (owner_headers, handler_headers):
        me = client.get("/api/auth/me", headers=headers)
        assert me.status_code == 200
        assert me.json()["allowed_workspaces"] == ["RESTAURANT"]
        assert client.get("/api/customer/restaurants", headers=headers).status_code == 403
        assert client.get("/api/customer/cart", headers=headers).status_code == 403
        assert client.get("/api/payments/razorpay/config", headers=headers).status_code == 403


def test_separate_partner_and_owner_registration(env: TestClient):
    client = env

    # Standard public registration still forbids account_type
    bad_reg = client.post(
        "/api/auth/register",
        json={
            "full_name": "Bad Actor",
            "email": "bad@example.com",
            "password": "Password123!",
            "account_type": "RESTAURANT",
        },
    )
    assert bad_reg.status_code == 422

    # Delivery partner registration
    dp_res = client.post(
        "/api/auth/register/delivery-partner",
        json={
            "full_name": "Suresh Rider",
            "display_name": "Suresh R.",
            "email": "suresh.rider@example.com",
            "phone": "+91 98450 99887",
            "password": "Password123!",
            "vehicle_label": "Honda Activa EV",
        },
    )
    assert dp_res.status_code == 201, dp_res.text
    dp_data = dp_res.json()
    assert dp_data["user"]["account_type"] == "DELIVERY_PARTNER"
    assert set(dp_data["user"]["allowed_workspaces"]) == {"CUSTOMER", "DELIVERY"}
    dp_headers = {"Authorization": f"Bearer {dp_data['access_token']}"}
    assert client.get("/api/delivery/dashboard", headers=dp_headers).status_code == 200

    # Duplicate email rejected
    dup_dp = client.post(
        "/api/auth/register/delivery-partner",
        json={
            "full_name": "Suresh Dup",
            "email": "suresh.rider@example.com",
            "phone": "+91 98450 99887",
            "password": "Password123!",
            "vehicle_label": "EV Bike",
        },
    )
    assert dup_dp.status_code == 409

    # Restaurant owner registration
    owner_res = client.post(
        "/api/auth/register/restaurant-owner",
        json={
            "full_name": "Meera Chef",
            "email": "meera.chef@example.com",
            "phone": "+91 98450 44556",
            "password": "Password123!",
            "restaurant_name": "Coastal Spice Table",
            "locality": "Koramangala",
            "cuisine_tags": ["Coastal", "South Indian"],
            "cost_for_two": 650,
            "is_pure_veg": False,
        },
    )
    assert owner_res.status_code == 201, owner_res.text
    owner_data = owner_res.json()
    assert owner_data["user"]["account_type"] == "RESTAURANT"
    assert owner_data["user"]["allowed_workspaces"] == ["RESTAURANT"]
    memberships = owner_data["user"]["restaurant_memberships"]
    assert len(memberships) == 1
    assert memberships[0]["role"] == "OWNER"
    rest_id = memberships[0]["restaurant_id"]
    owner_headers = {"Authorization": f"Bearer {owner_data['access_token']}"}
    assert client.get(f"/api/restaurant/{rest_id}/owner/dashboard", headers=owner_headers).status_code == 200
    assert client.get("/api/customer/restaurants", headers=owner_headers).status_code == 403


def test_admin_order_tracking_endpoints(env: TestClient):
    client = env
    # Unauthenticated -> 401
    assert client.get("/api/admin/orders/tracking").status_code == 401

    # Non-admin customer -> 403, and place an active order for tracking assertions
    cust_headers = _login(client, "arjun@twiggy.local")
    assert client.get("/api/admin/orders/tracking", headers=cust_headers).status_code == 403
    addrs = client.get("/api/customer/addresses", headers=cust_headers).json()
    assert client.put(
        "/api/customer/cart/items",
        headers=cust_headers,
        json={"menu_item_id": "dish-ghee-podi-dosa", "quantity": 1},
    ).status_code == 200
    assert client.post(
        "/api/customer/orders",
        headers=cust_headers,
        json={"address_id": addrs[0]["id"], "payment_method": "UPI"},
    ).status_code == 201

    # Allowlist admin demo user
    with patch("app.modules.admin.authorization.is_admin_user_id", return_value=True):
        admin_headers = _login(client, "admin@twiggy.local")
        res = client.get("/api/admin/orders/tracking", headers=admin_headers)
        assert res.status_code == 200, res.text
        payload = res.json()
        assert "summary" in payload
        assert "orders" in payload
        assert payload["summary"]["active_count"] >= 1
        first = payload["orders"][0]
        assert first["route_polyline"]
        assert first["timeline"]

        detail = client.get(f"/api/admin/orders/{first['order_id']}/tracking", headers=admin_headers)
        assert detail.status_code == 200
        assert detail.json()["order_id"] == first["order_id"]

        missing = client.get("/api/admin/orders/TWG-DOESNOTEXIST/tracking", headers=admin_headers)
        assert missing.status_code == 404


def test_razorpay_test_payments_portal_and_hmac_verification(env: TestClient, monkeypatch):
    from dataclasses import replace
    from app.modules.payments import service

    monkeypatch.delenv("RAZORPAY_KEY_ID", raising=False)
    monkeypatch.delenv("RAZORPAY_KEY_SECRET", raising=False)
    monkeypatch.setattr(service, "settings", replace(service.settings, razorpay_key_id="", razorpay_key_secret=""))
    client = env
    cust_headers = _login(client, "arjun@twiggy.local")
    other_reg = client.post(
        "/api/auth/register",
        json={"full_name": "Other User", "email": "other.rzp@example.com", "password": "Password123!"},
    )
    assert other_reg.status_code == 201
    other_headers = {"Authorization": f"Bearer {other_reg.json()['access_token']}"}

    # Config defaults to built-in test portal when keys unset
    cfg = client.get("/api/payments/razorpay/config", headers=cust_headers)
    assert cfg.status_code == 200
    assert cfg.json()["mode"] == "TEST_PORTAL"
    assert cfg.json()["test_mode"] is True

    # Add an item to cart & fetch default address
    rest_list = client.get("/api/customer/restaurants", headers=cust_headers).json()
    rest_id = rest_list[0]["id"]
    detail = client.get(f"/api/customer/restaurants/{rest_id}", headers=cust_headers).json()
    item_id = detail["menu_items"][0]["id"]
    assert client.put(
        "/api/customer/cart/items",
        headers=cust_headers,
        json={"menu_item_id": item_id, "quantity": 1},
    ).status_code == 200
    addrs = client.get("/api/customer/addresses", headers=cust_headers).json()
    address_id = addrs[0]["id"]

    # 1. Create order + fail preserves cart
    created_fail = client.post(
        "/api/payments/razorpay/create-order",
        headers=cust_headers,
        json={"address_id": address_id},
    )
    assert created_fail.status_code == 200, created_fail.text
    fail_order_id = created_fail.json()["razorpay_order_id"]
    fail_res = client.post(
        "/api/payments/razorpay/fail",
        headers=cust_headers,
        json={"razorpay_order_id": fail_order_id, "reason": "Simulated decline"},
    )
    assert fail_res.status_code == 200
    assert fail_res.json()["status"] == "FAILED"
    assert client.get("/api/customer/cart", headers=cust_headers).json()["item_count"] == 1

    # 2. Create order + verify success creates order and records transaction
    created_ok = client.post(
        "/api/payments/razorpay/create-order",
        headers=cust_headers,
        json={"address_id": address_id},
    )
    assert created_ok.status_code == 200
    rzp_order_id = created_ok.json()["razorpay_order_id"]

    # Cross-user verify denied (403)
    cross = client.post(
        "/api/payments/razorpay/verify",
        headers=other_headers,
        json={"razorpay_order_id": rzp_order_id},
    )
    assert cross.status_code == 403

    verified = client.post(
        "/api/payments/razorpay/verify",
        headers=cust_headers,
        json={"razorpay_order_id": rzp_order_id, "instrument": "UPI"},
    )
    assert verified.status_code == 200, verified.text
    v_data = verified.json()
    assert v_data["transaction"]["status"] == "PAID"
    assert v_data["transaction"]["razorpay_payment_id"].startswith("pay_test_")
    assert v_data["order"]["id"] == v_data["transaction"]["order_id"]

    # Verify transaction persisted with payment_id as orders.transaction_id
    with get_connection() as conn:
        row = conn.execute(
            "SELECT transaction_id FROM orders WHERE id = ?", (v_data["order"]["id"],)
        ).fetchone()
        assert row["transaction_id"] == v_data["transaction"]["razorpay_payment_id"]

    # Transactions history scoped to user
    tx_list = client.get("/api/payments/razorpay/transactions", headers=cust_headers).json()["items"]
    assert len(tx_list) == 2
    assert client.get("/api/payments/razorpay/transactions", headers=other_headers).json()["items"] == []

    # 3. Live Razorpay Test API mode HMAC-SHA256 verification (mocked HTTP)
    monkeypatch.setenv("RAZORPAY_KEY_ID", "rzp_test_mock123")
    monkeypatch.setenv("RAZORPAY_KEY_SECRET", "mock_secret_xyz")
    assert client.put(
        "/api/customer/cart/items",
        headers=cust_headers,
        json={"menu_item_id": item_id, "quantity": 1},
    ).status_code == 200

    fake_resp = MagicMock(status_code=200)
    fake_resp.json.return_value = {"id": "order_RzpMock001"}
    with patch("app.modules.payments.service.requests.post", return_value=fake_resp):
        live_create = client.post(
            "/api/payments/razorpay/create-order",
            headers=cust_headers,
            json={"address_id": address_id},
        )
    assert live_create.status_code == 200
    assert live_create.json()["mode"] == "RAZORPAY_TEST"
    assert live_create.json()["razorpay_order_id"] == "order_RzpMock001"

    # Tampered signature -> 400
    bad_sig = client.post(
        "/api/payments/razorpay/verify",
        headers=cust_headers,
        json={
            "razorpay_order_id": "order_RzpMock001",
            "razorpay_payment_id": "pay_RzpMock999",
            "razorpay_signature": "bad_signature",
        },
    )
    assert bad_sig.status_code == 400

    # Valid HMAC-SHA256 signature -> 200
    valid_sig = hmac.new(
        b"mock_secret_xyz",
        b"order_RzpMock001|pay_RzpMock999",
        hashlib.sha256,
    ).hexdigest()
    good_sig = client.post(
        "/api/payments/razorpay/verify",
        headers=cust_headers,
        json={
            "razorpay_order_id": "order_RzpMock001",
            "razorpay_payment_id": "pay_RzpMock999",
            "razorpay_signature": valid_sig,
        },
    )
    assert good_sig.status_code == 200, good_sig.text
    assert good_sig.json()["transaction"]["status"] == "PAID"
