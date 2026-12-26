from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.database.db import get_connection, init_db
from app.database.seed import (
    DEMO_HANDLER_1_EMAIL,
    DEMO_HANDLER_1_PASSWORD,
    DEMO_OWNER_EMAIL,
    DEMO_OWNER_PASSWORD,
    SEED_RESTAURANT_ID,
    seed_db,
)
from app.main import create_app

FORBIDDEN_FINANCIAL_KEYS = {
    "price",
    "unit_price",
    "line_total",
    "item_total",
    "grand_total",
    "gross_amount",
    "net_amount",
    "commission_amount",
    "food_cost_amount",
    "profit_amount",
    "profit_margin_pct",
    "turnover",
    "sales",
    "credited_balance",
    "settlement_status",
    "food_cost_pct",
}


def _collect_keys(obj):
    keys = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            keys.add(k)
            keys |= _collect_keys(v)
    elif isinstance(obj, list):
        for item in obj:
            keys |= _collect_keys(item)
    return keys


@pytest.fixture
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "twiggy_restaurant_test.sqlite3"
    monkeypatch.setenv("TWIGGY_DB_PATH", str(db_path))
    init_db()
    seed_db()
    app = create_app()
    with TestClient(app) as c:
        yield c


def _login(client: TestClient, email: str, password: str) -> dict:
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def _hdr(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _place_customer_order(client: TestClient, email: str, dish_id: str = "dish-ghee-podi-dosa", qty: int = 2) -> str:
    reg = client.post(
        "/api/auth/register",
        json={"email": email, "password": "SafePass123!", "full_name": "Order Customer"},
    )
    assert reg.status_code == 201
    tok = reg.json()["access_token"]
    h = _hdr(tok)
    assert client.put("/api/customer/cart/items", headers=h, json={"menu_item_id": dish_id, "quantity": qty}).status_code == 200
    addrs = client.get("/api/customer/addresses", headers=h).json()
    ord_res = client.post("/api/customer/orders", headers=h, json={"address_id": addrs[0]["id"], "payment_method": "UPI"})
    assert ord_res.status_code == 201
    return ord_res.json()["id"]


def test_handler_strict_financial_isolation_and_owner_only_boundaries(client):
    handler = _login(client, DEMO_HANDLER_1_EMAIL, DEMO_HANDLER_1_PASSWORD)
    hdr = _hdr(handler["access_token"])

    # Handler cannot access ANY owner endpoint
    for path in (
        f"/api/restaurant/{SEED_RESTAURANT_ID}/owner/dashboard",
        f"/api/restaurant/{SEED_RESTAURANT_ID}/owner/orders",
        f"/api/restaurant/{SEED_RESTAURANT_ID}/owner/handlers",
        f"/api/restaurant/{SEED_RESTAURANT_ID}/owner/settlements",
        f"/api/restaurant/{SEED_RESTAURANT_ID}/owner/menu",
    ):
        assert client.get(path, headers=hdr).status_code == 403, path

    assert client.post(f"/api/restaurant/{SEED_RESTAURANT_ID}/owner/settlements/claim", headers=hdr).status_code == 403
    assert client.patch(f"/api/restaurant/{SEED_RESTAURANT_ID}/owner/kitchen-status", headers=hdr, json={"is_open": False}).status_code == 403

    # Handler responses contain ZERO financial keys anywhere in the payload
    for path in (
        f"/api/restaurant/{SEED_RESTAURANT_ID}/handler/overview",
        f"/api/restaurant/{SEED_RESTAURANT_ID}/handler/orders",
        f"/api/restaurant/{SEED_RESTAURANT_ID}/handler/menu",
    ):
        r = client.get(path, headers=hdr)
        assert r.status_code == 200, r.text
        leaked = _collect_keys(r.json()) & FORBIDDEN_FINANCIAL_KEYS
        assert not leaked, f"Leaked financial keys in {path}: {leaked}"


def test_qr_generation_verification_deletion_reallocation_and_order_lifecycle(client, monkeypatch):
    import app.modules.restaurants.qr as qr_mod

    handler = _login(client, DEMO_HANDLER_1_EMAIL, DEMO_HANDLER_1_PASSWORD)
    h_hdr = _hdr(handler["access_token"])
    order_a = _place_customer_order(client, "qr-cust-a@example.com")
    order_b = _place_customer_order(client, "qr-cust-b@example.com")
    order_c = _place_customer_order(client, "qr-cust-c@example.com")

    # Overview no longer exposes manual recycle pool counter
    ov = client.get(f"/api/restaurant/{SEED_RESTAURANT_ID}/handler/overview", headers=h_hdr)
    assert ov.status_code == 200
    assert "recycled_qr_keys_available" not in ov.json()

    # 1. Start cooking
    r1 = client.post(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/orders/{order_a}/status",
        headers=h_hdr,
        json={"status": "PREPARING"},
    )
    assert r1.status_code == 200
    assert r1.json()["status"] == "PREPARING"

    # Manual reuse / reallocation flags are strictly rejected (422)
    assert (
        client.post(
            f"/api/restaurant/{SEED_RESTAURANT_ID}/orders/{order_a}/qr-label",
            headers=h_hdr,
            json={"prefer_recycled": True},
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"/api/restaurant/{SEED_RESTAURANT_ID}/orders/{order_a}/qr-label",
            headers=h_hdr,
            json={"reallocate_from_order_id": order_b},
        ).status_code
        == 422
    )

    # 2. Pack order & generate backend QR code encoding ONLY the 6-char alphanumeric key
    label_res = client.post(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/orders/{order_a}/qr-label",
        headers=h_hdr,
        json={"mark_pasted": False},
    )
    assert label_res.status_code == 200
    label = label_res.json()
    key_a = label["qr_key"]
    assert re.fullmatch(r"[A-Z0-9]{6}", key_a)
    assert label["qr_payload"] == key_a
    assert order_a not in label["qr_payload"]
    assert "<svg" in label["qr_svg"] and "</svg>" in label["qr_svg"]

    svg_res = client.get(f"/api/restaurant/{SEED_RESTAURANT_ID}/orders/{order_a}/label.svg", headers=h_hdr)
    assert svg_res.status_code == 200
    assert "image/svg+xml" in svg_res.headers["content-type"]

    # Scanning the 6-char code looks up the order details from DB
    lookup_res = client.post(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/qr/lookup",
        headers=h_hdr,
        json={"qr_key": key_a.lower()},
    )
    assert lookup_res.status_code == 200
    assert lookup_res.json()["order_id"] == order_a
    assert lookup_res.json()["qr_key"] == key_a

    # While key_a is active, system skips key_a if random generation yields it
    seq_b = iter(list(key_a) + list("Z9Y8X7"))
    monkeypatch.setattr(qr_mod.secrets, "choice", lambda _alpha: next(seq_b))
    label_b_res = client.post(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/orders/{order_b}/qr-label",
        headers=h_hdr,
        json={},
    )
    assert label_b_res.status_code == 200
    assert label_b_res.json()["qr_key"] == "Z9Y8X7"

    # 3. Mark Order Ready -> notifies delivery partners
    ready_res = client.post(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/orders/{order_a}/status",
        headers=h_hdr,
        json={"status": "ORDER_READY"},
    )
    assert ready_res.status_code == 200
    assert ready_res.json()["partner_notified"] is True
    with get_connection() as conn:
        notif = conn.execute(
            "SELECT status FROM delivery_partner_notifications WHERE order_id = ?", (order_a,)
        ).fetchone()
    assert notif is not None and notif["status"] == "NOTIFIED"

    # 4. Bad QR scan fails (400), valid 6-char key succeeds (200 -> PICKED_UP)
    bad_scan = client.post(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/orders/{order_a}/verify-pickup-qr",
        headers=h_hdr,
        json={"scanned_value": "WRONG1"},
    )
    assert bad_scan.status_code == 400

    ok_scan = client.post(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/orders/{order_a}/verify-pickup-qr",
        headers=h_hdr,
        json={"scanned_value": key_a.lower()},
    )
    assert ok_scan.status_code == 200
    assert ok_scan.json()["status"] == "PICKED_UP"

    # 5. Deliver -> QR key DEACTIVATED (deleted from active table), /label.svg & /qr/lookup return 404
    deliv_res = client.post(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/orders/{order_a}/complete-delivery-handoff",
        headers=h_hdr,
    )
    assert deliv_res.status_code == 200
    assert deliv_res.json()["qr_deleted"] is True

    with get_connection() as conn:
        active_qr = conn.execute("SELECT * FROM pickup_qr_keys WHERE order_id = ?", (order_a,)).fetchone()
        cached = conn.execute("SELECT status FROM restaurant_payment_cache WHERE order_id = ?", (order_a,)).fetchone()
    assert active_qr is None
    assert cached is not None and cached["status"] == "CACHED"

    assert client.get(f"/api/restaurant/{SEED_RESTAURANT_ID}/orders/{order_a}/label.svg", headers=h_hdr).status_code == 404
    assert (
        client.post(
            f"/api/restaurant/{SEED_RESTAURANT_ID}/qr/lookup",
            headers=h_hdr,
            json={"qr_key": key_a},
        ).status_code
        == 404
    )

    # 6. After delivery deactivates key_a, random system generation is allowed to reuse key_a
    seq_c = iter(list(key_a))
    monkeypatch.setattr(qr_mod.secrets, "choice", lambda _alpha: next(seq_c))
    label_c_res = client.post(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/orders/{order_c}/qr-label",
        headers=h_hdr,
        json={},
    )
    assert label_c_res.status_code == 200
    assert label_c_res.json()["qr_key"] == key_a


def test_owner_creates_multiple_handlers_and_enforces_deactivation(client):
    owner = _login(client, DEMO_OWNER_EMAIL, DEMO_OWNER_PASSWORD)
    o_hdr = _hdr(owner["access_token"])

    created = client.post(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/owner/handlers",
        headers=o_hdr,
        json={
            "full_name": "Arvind Kumar",
            "email": "arvind.handler@twiggy.local",
            "phone": "+91 98450 99001",
            "password": "HandlerPass123!",
            "station_label": "Idli & Steam Station",
        },
    )
    assert created.status_code == 201
    arvind_id = created.json()["user_id"]

    # Newly created handler logs in and accesses handler queue (cannot access owner analytics)
    h_login = _login(client, "arvind.handler@twiggy.local", "HandlerPass123!")
    h_hdr = _hdr(h_login["access_token"])
    assert h_login["user"]["restaurant_memberships"][0]["role"] == "HANDLER"
    assert client.get(f"/api/restaurant/{SEED_RESTAURANT_ID}/handler/orders", headers=h_hdr).status_code == 200
    assert client.get(f"/api/restaurant/{SEED_RESTAURANT_ID}/owner/dashboard", headers=h_hdr).status_code == 403

    # Owner can filter orders handled by Arvind after Arvind starts cooking
    order_id = _place_customer_order(client, "owner-filter@example.com")
    assert client.post(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/orders/{order_id}/status",
        headers=h_hdr,
        json={"status": "PREPARING"},
    ).status_code == 200

    filtered = client.get(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/owner/orders?handler_id={arvind_id}",
        headers=o_hdr,
    )
    assert filtered.status_code == 200
    assert any(o["id"] == order_id for o in filtered.json())

    # Owner deactivates Arvind -> handler endpoints immediately fail closed (403)
    deact = client.patch(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/owner/handlers/{arvind_id}",
        headers=o_hdr,
        json={"is_active": False},
    )
    assert deact.status_code == 200
    assert client.get(f"/api/restaurant/{SEED_RESTAURANT_ID}/handler/orders", headers=h_hdr).status_code == 403


def test_cached_credit_settlements_max_two_early_claims_and_auto_credit_on_close(client):
    owner = _login(client, DEMO_OWNER_EMAIL, DEMO_OWNER_PASSWORD)
    o_hdr = _hdr(owner["access_token"])

    def deliver_fresh_order(email: str):
        oid = _place_customer_order(client, email)
        assert client.post(f"/api/restaurant/{SEED_RESTAURANT_ID}/orders/{oid}/status", headers=o_hdr, json={"status": "ORDER_READY"}).status_code == 200
        with get_connection() as conn:
            key = conn.execute("SELECT qr_key FROM pickup_qr_keys WHERE order_id = ?", (oid,)).fetchone()["qr_key"]
        assert client.post(f"/api/restaurant/{SEED_RESTAURANT_ID}/orders/{oid}/verify-pickup-qr", headers=o_hdr, json={"scanned_value": key}).status_code == 200
        assert client.post(f"/api/restaurant/{SEED_RESTAURANT_ID}/orders/{oid}/complete-delivery-handoff", headers=o_hdr).status_code == 200
        return oid

    # Deliver fresh order -> Claim #1 -> succeeds
    deliver_fresh_order("claim1@example.com")
    c1 = client.post(f"/api/restaurant/{SEED_RESTAURANT_ID}/owner/settlements/claim", headers=o_hdr)
    assert c1.status_code == 200
    assert c1.json()["batch"]["claim_number"] == 1
    assert c1.json()["early_claims_remaining"] == 1

    # Deliver another order -> Claim #2 -> succeeds
    deliver_fresh_order("claim2@example.com")
    c2 = client.post(f"/api/restaurant/{SEED_RESTAURANT_ID}/owner/settlements/claim", headers=o_hdr)
    assert c2.status_code == 200
    assert c2.json()["batch"]["claim_number"] == 2
    assert c2.json()["early_claims_remaining"] == 0

    # Deliver a 3rd batch of order -> Claim #3 -> BLOCKED (409 Conflict)
    order3 = deliver_fresh_order("claim3@example.com")
    c3 = client.post(f"/api/restaurant/{SEED_RESTAURANT_ID}/owner/settlements/claim", headers=o_hdr)
    assert c3.status_code == 409

    # Closing kitchen automatically credits the remaining cached payment!
    close_res = client.patch(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/owner/kitchen-status",
        headers=o_hdr,
        json={"is_open": False},
    )
    assert close_res.status_code == 200
    assert close_res.json()["is_open"] is False
    assert close_res.json()["auto_settled_batch"]["trigger_type"] == "KITCHEN_CLOSED"

    with get_connection() as conn:
        pc = conn.execute("SELECT status FROM restaurant_payment_cache WHERE order_id = ?", (order3,)).fetchone()
    assert pc["status"] == "CREDITED"


def test_eod_auto_settlement_sweeps_prior_day_cached_payments(client):
    owner = _login(client, DEMO_OWNER_EMAIL, DEMO_OWNER_PASSWORD)
    o_hdr = _hdr(owner["access_token"])

    # Deliver a fresh order so a CACHED payment row exists to backdate
    oid = _place_customer_order(client, "eod-sweep@example.com")
    assert client.post(f"/api/restaurant/{SEED_RESTAURANT_ID}/orders/{oid}/status", headers=o_hdr, json={"status": "ORDER_READY"}).status_code == 200
    with get_connection() as conn:
        key = conn.execute("SELECT qr_key FROM pickup_qr_keys WHERE order_id = ?", (oid,)).fetchone()["qr_key"]
    assert client.post(f"/api/restaurant/{SEED_RESTAURANT_ID}/orders/{oid}/verify-pickup-qr", headers=o_hdr, json={"scanned_value": key}).status_code == 200
    assert client.post(f"/api/restaurant/{SEED_RESTAURANT_ID}/orders/{oid}/complete-delivery-handoff", headers=o_hdr).status_code == 200

    # Backdate the cached payment row to yesterday
    yesterday = (datetime.now(timezone.utc) - timedelta(days=2)).strftime("%Y-%m-%d")
    with get_connection() as conn:
        conn.execute(
            "UPDATE restaurant_payment_cache SET business_date = ? WHERE status = 'CACHED'",
            (yesterday,),
        )

    res = client.get(f"/api/restaurant/{SEED_RESTAURANT_ID}/owner/settlements", headers=o_hdr)
    assert res.status_code == 200
    assert res.json()["cached_total_net"] == 0
    assert any(b["trigger_type"] == "END_OF_DAY" and b["business_date"] == yesterday for b in res.json()["batches"])


def test_ai_nutrition_agent_calculates_macros_veg_allergens_and_dietary_tags_from_quantities(client, monkeypatch):
    monkeypatch.setenv("TWIGGY_DISABLE_ONLINE_NUTRITION", "1")
    owner = _login(client, DEMO_OWNER_EMAIL, DEMO_OWNER_PASSWORD)
    o_hdr = _hdr(owner["access_token"])

    # 1. Dairy Vegetarian High-Protein Gluten-Free dish (and verify quantity scaling)
    base_res = client.post(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/owner/menu/analyze-nutrition",
        headers=o_hdr,
        json={
            "name": "Palak Paneer Bowl",
            "ingredients": [
                {"name": "Paneer", "quantity": "100 g", "note": "Fresh cubes"},
                {"name": "Spinach", "quantity": "100 g", "note": "Blanched"},
                {"name": "Cultured Cow Ghee", "quantity": "10 g", "note": "Tempering"},
            ],
        },
    )
    assert base_res.status_code == 200, base_res.text
    base = base_res.json()
    assert base["is_veg"] is True
    assert base["dietary_classification"] == "Vegetarian"
    assert "Dairy" in base["allergens"]
    assert "High-Protein" in base["dietary_tags"]
    assert "Gluten-Free" in base["dietary_tags"]

    double_res = client.post(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/owner/menu/analyze-nutrition",
        headers=o_hdr,
        json={
            "name": "Double Palak Paneer Bowl",
            "ingredients": [
                {"name": "Paneer", "quantity": "200 g"},
                {"name": "Spinach", "quantity": "200 g"},
                {"name": "Cultured Cow Ghee", "quantity": "20 g"},
            ],
        },
    )
    assert double_res.status_code == 200
    assert double_res.json()["calories"] == pytest.approx(base["calories"] * 2, abs=4)
    assert double_res.json()["protein_g"] == pytest.approx(base["protein_g"] * 2, abs=2)

    # 2. Non-veg ingredient automatically overrides is_veg=False even if owner omits it
    create_nv = client.post(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/owner/menu",
        headers=o_hdr,
        json={
            "name": "Grilled Chicken Bowl",
            "category": "Protein Bowls",
            "price": 249,
            "food_cost_pct": 38,
            "initial_stock_quantity": 12,
            "ingredients": [
                {"name": "Chicken Breast", "quantity": "150 g"},
                {"name": "Peanut", "quantity": "20 g"},
                {"name": "Basmati Rice", "quantity": "150 g"},
            ],
        },
    )
    assert create_nv.status_code == 201, create_nv.text
    created = create_nv.json()
    assert created["is_veg"] is False
    assert "Non-Vegetarian" in created["dietary_tags"]
    assert "High-Protein" in created["dietary_tags"]
    assert "Peanuts" in created["allergens"]
    assert created["stock_quantity"] == 12
    assert len(created["ingredients"]) == 3

    # 3. Verify false-positive avoidance: eggplant + coconut milk is Vegan, Nut-Free, Dairy-Free
    vegan_res = client.post(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/owner/menu/analyze-nutrition",
        headers=o_hdr,
        json={
            "name": "Coconut Eggplant Curry",
            "ingredients": [
                {"name": "Eggplant", "quantity": "150 g"},
                {"name": "Coconut Milk", "quantity": "100 ml"},
                {"name": "Butternut", "quantity": "80 g"},
            ],
        },
    )
    assert vegan_res.status_code == 200
    vegan = vegan_res.json()
    assert vegan["is_veg"] is True
    assert vegan["dietary_classification"] == "Vegan"
    assert vegan["allergens"] == []
    assert "Dairy-Free" in vegan["dietary_tags"]
    assert "Nut-Free" in vegan["dietary_tags"]

    # 4. Customer restaurant menu exposes calculated dietary tags, macros & available_stock
    cust_reg = client.post(
        "/api/auth/register",
        json={"email": "menu-diet-cust@example.com", "password": "SafePass123!", "full_name": "Diet Buyer"},
    )
    cust_hdr = _hdr(cust_reg.json()["access_token"])
    detail = client.get(f"/api/customer/restaurants/{SEED_RESTAURANT_ID}", headers=cust_hdr)
    assert detail.status_code == 200
    dish = next(i for i in detail.json()["menu_items"] if i["id"] == created["id"])
    assert dish["available_stock"] == 12
    assert "High-Protein" in dish["dietary_tags"]
    assert dish["calories"] == created["calories"]


def test_morning_stock_anytime_restock_order_and_pickup_stock_reduction_and_manual_oos(client, monkeypatch):
    monkeypatch.setenv("TWIGGY_DISABLE_ONLINE_NUTRITION", "1")
    owner = _login(client, DEMO_OWNER_EMAIL, DEMO_OWNER_PASSWORD)
    handler = _login(client, DEMO_HANDLER_1_EMAIL, DEMO_HANDLER_1_PASSWORD)
    o_hdr = _hdr(owner["access_token"])
    h_hdr = _hdr(handler["access_token"])

    # Create isolated test dish with 5 initial servings
    dish_res = client.post(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/owner/menu",
        headers=o_hdr,
        json={
            "name": "Limited Ragi Mudde Meal",
            "category": "Daily Specials",
            "price": 179,
            "food_cost_pct": 34,
            "initial_stock_quantity": 5,
            "ingredients": [
                {"name": "Ragi Flour", "quantity": "120 g"},
                {"name": "Toor Dal", "quantity": "60 g"},
            ],
        },
    )
    assert dish_res.status_code == 201
    dish_id = dish_res.json()["id"]

    # Handler records morning opening stock -> sets dish to 4 servings (and zero financial keys leaked)
    morning_res = client.post(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/menu/opening-stock",
        headers=h_hdr,
        json={
            "items": [{"menu_item_id": dish_id, "stock_quantity": 4, "manual_out_of_stock": False}],
            "open_kitchen": False,
        },
    )
    assert morning_res.status_code == 200
    assert morning_res.json()["morning_stock_recorded"] is True
    assert not (_collect_keys(morning_res.json()) & FORBIDDEN_FINANCIAL_KEYS)

    # Stock summary confirms morning stock recorded & zero financial leak
    summary = client.get(f"/api/restaurant/{SEED_RESTAURANT_ID}/menu/stock-summary", headers=h_hdr)
    assert summary.status_code == 200
    assert summary.json()["morning_stock_recorded"] is True
    assert not (_collect_keys(summary.json()) & FORBIDDEN_FINANCIAL_KEYS)

    def _cust_hdr(email: str):
        r = client.post("/api/auth/register", json={"email": email, "password": "SafePass123!", "full_name": "Stock Buyer"})
        return _hdr(r.json()["access_token"])

    c1 = _cust_hdr("stock-c1@example.com")
    c2 = _cust_hdr("stock-c2@example.com")
    c3 = _cust_hdr("stock-c3@example.com")

    # Cannot add 5 to cart when only 4 are in stock
    assert (
        client.put("/api/customer/cart/items", headers=c1, json={"menu_item_id": dish_id, "quantity": 5}).status_code
        == 409
    )

    # Customer 1 orders 3 -> stock_quantity 4 -> 1, reserved_quantity 0 -> 3
    assert client.put("/api/customer/cart/items", headers=c1, json={"menu_item_id": dish_id, "quantity": 3}).status_code == 200
    a1 = client.get("/api/customer/addresses", headers=c1).json()[0]["id"]
    o1 = client.post("/api/customer/orders", headers=c1, json={"address_id": a1, "payment_method": "UPI"})
    assert o1.status_code == 201
    order1_id = o1.json()["id"]

    # Customer 2 cannot order 2 (only 1 left)
    assert client.put("/api/customer/cart/items", headers=c2, json={"menu_item_id": dish_id, "quantity": 2}).status_code == 409

    # Customer 2 orders last 1 -> stock_quantity 0, reserved_quantity 4, is_available False
    assert client.put("/api/customer/cart/items", headers=c2, json={"menu_item_id": dish_id, "quantity": 1}).status_code == 200
    a2 = client.get("/api/customer/addresses", headers=c2).json()[0]["id"]
    o2 = client.post("/api/customer/orders", headers=c2, json={"address_id": a2, "payment_method": "UPI"})
    assert o2.status_code == 201
    order2_id = o2.json()["id"]

    # Customer 3 cannot add even 1 (out of stock)
    assert client.put("/api/customer/cart/items", headers=c3, json={"menu_item_id": dish_id, "quantity": 1}).status_code == 409

    # Handler verifies pickup QR for order 1 (qty 3) -> reserved_quantity 4 -> 1, picked_up_count 3, stock_quantity stays 0
    assert client.post(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/orders/{order1_id}/status",
        headers=h_hdr,
        json={"status": "ORDER_READY"},
    ).status_code == 200
    with get_connection() as conn:
        qr_key = conn.execute("SELECT qr_key FROM pickup_qr_keys WHERE order_id = ?", (order1_id,)).fetchone()["qr_key"]
    assert client.post(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/orders/{order1_id}/verify-pickup-qr",
        headers=h_hdr,
        json={"scanned_value": qr_key},
    ).status_code == 200

    h_menu = client.get(f"/api/restaurant/{SEED_RESTAURANT_ID}/handler/menu", headers=h_hdr).json()
    d_after_pickup = next(i for i in h_menu if i["id"] == dish_id)
    assert d_after_pickup["stock_quantity"] == 0
    assert d_after_pickup["reserved_quantity"] == 1
    assert d_after_pickup["picked_up_count"] == 3
    assert d_after_pickup["is_available"] is False

    # Customer 2 cancels order 2 (qty 1) before pickup -> reservation released back to stock_quantity=1
    assert client.post(f"/api/customer/orders/{order2_id}/cancel", headers=c2).status_code == 200
    h_menu = client.get(f"/api/restaurant/{SEED_RESTAURANT_ID}/handler/menu", headers=h_hdr).json()
    d_after_cancel = next(i for i in h_menu if i["id"] == dish_id)
    assert d_after_cancel["stock_quantity"] == 1
    assert d_after_cancel["reserved_quantity"] == 0
    assert d_after_cancel["is_available"] is True

    # Handler adds +5 stock anytime -> stock_quantity 1 -> 6
    add_res = client.post(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/menu/{dish_id}/stock",
        headers=h_hdr,
        json={"mode": "ADD", "quantity": 5, "clear_manual_out_of_stock": True},
    )
    assert add_res.status_code == 200
    assert add_res.json()["stock_quantity"] == 6

    # Manual Out-of-Stock preserves stock_quantity=6 while blocking customer orders
    oos_res = client.patch(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/menu/{dish_id}/availability",
        headers=h_hdr,
        json={"is_available": False},
    )
    assert oos_res.status_code == 200
    assert oos_res.json()["manual_out_of_stock"] is True
    assert oos_res.json()["is_available"] is False
    assert oos_res.json()["stock_quantity"] == 6
    assert client.put("/api/customer/cart/items", headers=c3, json={"menu_item_id": dish_id, "quantity": 1}).status_code == 409

    # Resume In-Stock restores availability with shelf stock preserved
    resume_res = client.patch(
        f"/api/restaurant/{SEED_RESTAURANT_ID}/menu/{dish_id}/availability",
        headers=h_hdr,
        json={"is_available": True},
    )
    assert resume_res.status_code == 200
    assert resume_res.json()["manual_out_of_stock"] is False
    assert resume_res.json()["is_available"] is True
    assert resume_res.json()["stock_quantity"] == 6
