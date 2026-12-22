from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.database.db import init_db
from app.database.seed import seed_db
from app.main import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    db_path = tmp_path / "twiggy_test.sqlite3"
    monkeypatch.setenv("TWIGGY_DB_PATH", str(db_path))
    init_db()
    seed_db()
    app = create_app()
    with TestClient(app) as c:
        yield c


def _register(client: TestClient, email: str, password: str = "SafePass123!", full_name: str = "Priya Nair"):
    r = client.post(
        "/api/auth/register",
        json={"email": email, "password": password, "full_name": full_name},
    )
    assert r.status_code == 201, r.text
    return r.json()


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_registration_creates_customer_only_and_rejects_account_type(client):
    bad = client.post(
        "/api/auth/register",
        json={"email": "hacker@example.com", "password": "Password123", "account_type": "RESTAURANT"},
    )
    assert bad.status_code == 422

    reg = _register(client, "priya@example.com")
    assert reg["user"]["account_type"] == "CUSTOMER"
    assert reg["user"]["allowed_workspaces"] == ["CUSTOMER"]

    me = client.get("/api/auth/me", headers=_headers(reg["access_token"]))
    assert me.status_code == 200
    assert me.json()["email"] == "priya@example.com"


def test_restaurant_sorting_and_full_ingredients(client):
    reg = _register(client, "sort@example.com")
    hdrs = _headers(reg["access_token"])

    by_dist = client.get("/api/customer/restaurants?sort_by=distance", headers=hdrs).json()
    dists = [r["distance_km"] for r in by_dist]
    assert dists == sorted(dists)

    by_rating = client.get("/api/customer/restaurants?sort_by=rating", headers=hdrs).json()
    ratings = [r["rating"] for r in by_rating]
    assert ratings == sorted(ratings, reverse=True)

    by_price_low = client.get("/api/customer/restaurants?sort_by=price_low", headers=hdrs).json()
    costs_low = [r["cost_for_two"] for r in by_price_low]
    assert costs_low == sorted(costs_low)

    by_price_high = client.get("/api/customer/restaurants?sort_by=price_high", headers=hdrs).json()
    costs_high = [r["cost_for_two"] for r in by_price_high]
    assert costs_high == sorted(costs_high, reverse=True)

    veg_only = client.get("/api/customer/restaurants?veg_only=true", headers=hdrs).json()
    assert veg_only and all(r["is_pure_veg"] for r in veg_only)
    assert all(r["image_url"].startswith("/images/restaurants/") for r in by_dist)
    assert all(r["hero_theme"] not in ("emerald-tiffin", "sage-bowl", "coastal-teal") for r in by_dist)

    detail = client.get(f"/api/customer/restaurants/{by_dist[0]['id']}", headers=hdrs)
    assert detail.status_code == 200
    items = detail.json()["menu_items"]
    assert len(items) >= 5
    for item in items:
        assert item["image_url"].startswith("/images/dishes/")
        assert len(item["ingredients"]) >= 5
        assert all("name" in ing and "quantity" in ing for ing in item["ingredients"])


def test_cart_coupon_order_privacy_and_websocket_tracking(client):
    user_a = _register(client, "alice@example.com", full_name="Alice Rao")
    user_b = _register(client, "bob@example.com", full_name="Bob Sen")
    hdr_a = _headers(user_a["access_token"])
    hdr_b = _headers(user_b["access_token"])

    # Add items to Alice's cart
    add_res = client.put(
        "/api/customer/cart/items",
        headers=hdr_a,
        json={"menu_item_id": "dish-ghee-podi-dosa", "quantity": 2},
    )
    assert add_res.status_code == 200
    assert add_res.json()["item_count"] == 2
    assert add_res.json()["bill"]["item_total"] == 290

    # Apply coupon + tip
    meta = client.patch(
        "/api/customer/cart/meta",
        headers=hdr_a,
        json={"coupon_code": "TWIGGY50", "tip_amount": 20, "opt_out_cutlery": True},
    )
    assert meta.status_code == 200
    assert meta.json()["coupon_code"] == "TWIGGY50"
    assert meta.json()["bill"]["discount_amount"] == 50
    assert meta.json()["bill"]["tip_amount"] == 20

    # Bob's cart is strictly isolated
    bob_cart = client.get("/api/customer/cart", headers=hdr_b).json()
    assert bob_cart["item_count"] == 0

    # Get Alice's address and place order
    addrs = client.get("/api/customer/addresses", headers=hdr_a).json()
    assert len(addrs) >= 1
    order_res = client.post(
        "/api/customer/orders",
        headers=hdr_a,
        json={"address_id": addrs[0]["id"], "payment_method": "UPI"},
    )
    assert order_res.status_code == 201
    order = order_res.json()

    # Privacy invariant: ONLY delivery_partner_name (and vehicle), NO partner id or list
    assert isinstance(order["delivery_partner_name"], str) and order["delivery_partner_name"]
    assert "assigned_partner_id" not in order
    assert "delivery_partner_id" not in order
    assert "delivery_partners" not in order

    # Bob cannot read Alice's order
    assert client.get(f"/api/customer/orders/{order['id']}", headers=hdr_b).status_code == 403

    # WebSocket rejects invalid token and non-owner
    with pytest.raises(Exception):
        with client.websocket_connect(f"/api/customer/orders/{order['id']}/ws?token=invalid"):
            pass
    with pytest.raises(Exception):
        with client.websocket_connect(f"/api/customer/orders/{order['id']}/ws?token={user_b['access_token']}"):
            pass

    # WebSocket streams live tracking packet to Alice
    with client.websocket_connect(f"/api/customer/orders/{order['id']}/ws?token={user_a['access_token']}") as ws:
        packet = ws.receive_json()
        assert packet["order_id"] == order["id"]
        assert packet["delivery_partner_name"] == order["delivery_partner_name"]
        assert "rider_lat" in packet and "rider_lng" in packet
        assert len(packet["route_polyline"]) >= 4


def test_genie_customer_mcp_tool_flow(client):
    reg = _register(client, "genieuser@example.com")
    hdr = _headers(reg["access_token"])

    search_res = client.post("/api/customer/genie/chat", headers=hdr, json={"message": "Find veg dosa near me"})
    assert search_res.status_code == 200
    assert search_res.json()["tool_used"] == "search_restaurants"
    assert len(search_res.json()["action_cards"]) >= 1

    add_res = client.post("/api/customer/genie/chat", headers=hdr, json={"message": "Add crispy ghee podi dosa"})
    assert add_res.status_code == 200
    add_body = add_res.json()
    assert add_body["tool_used"] == "add_to_cart"
    assert add_body["requires_confirmation"] is True
    assert add_body["cart_updated"] is False
    assert add_body["pending_action"]["action_type"] == "add_to_cart"

    confirm_res = client.post(
        f"/api/customer/genie/actions/{add_body['pending_action']['action_id']}/confirm",
        headers=hdr,
        json={"decision": "APPROVE"},
    )
    assert confirm_res.status_code == 200
    assert confirm_res.json()["tool_used"] == "add_to_cart"
    assert confirm_res.json()["cart_updated"] is True

    ing_res = client.post("/api/customer/genie/chat", headers=hdr, json={"message": "Show ingredients for crispy ghee podi dosa"})
    assert ing_res.status_code == 200
    assert ing_res.json()["tool_used"] == "get_menu"
    assert "Rice Batter" in ing_res.json()["reply"]


def test_profile_allergen_ingredients_greyed_menu_cart_warning_and_per_dish_checkout_notes(client):
    from app.modules.customers.allergens import match_dish_allergens

    # Boundary precision: "egg" must not match "eggplant", "nut" must not match "coconut"
    assert match_dish_allergens([{"name": "Roasted Eggplant"}], [], [], ["egg"]) == []
    assert match_dish_allergens([{"name": "Fresh Grated Coconut"}], [], [], ["nut"]) == []

    reg = _register(client, "allergen@example.com", full_name="Meera Iyer")
    hdr = _headers(reg["access_token"])

    # Update separate allergen_ingredients field
    patch_prof = client.patch(
        "/api/customer/profile",
        headers=hdr,
        json={"allergen_ingredients": ["  Ghee ", "Pineapple", "ghee"]},
    )
    assert patch_prof.status_code == 200
    assert patch_prof.json()["allergen_ingredients"] == ["Ghee", "Pineapple"]

    get_prof = client.get("/api/customer/profile", headers=hdr)
    assert get_prof.status_code == 200
    assert get_prof.json()["allergen_ingredients"] == ["Ghee", "Pineapple"]

    # Menu marks dishes containing Ghee or Pineapple with warnings (still orderable)
    menu = client.get("/api/customer/restaurants/rest-vidyarthi-tiffin", headers=hdr).json()
    by_id = {m["id"]: m for m in menu["menu_items"]}
    assert by_id["dish-ghee-podi-dosa"]["has_allergen_warning"] is True
    assert any("Ghee" in m for m in by_id["dish-ghee-podi-dosa"]["matched_allergens"])
    assert by_id["dish-kesari-bath"]["has_allergen_warning"] is True
    assert any("Pineapple" in m for m in by_id["dish-kesari-bath"]["matched_allergens"])

    # Remove Ghee so only Pineapple remains flagged
    client.patch(
        "/api/customer/profile",
        headers=hdr,
        json={"allergen_ingredients": ["Pineapple"]},
    )
    menu_after = client.get("/api/customer/restaurants/rest-vidyarthi-tiffin", headers=hdr).json()
    by_id_after = {m["id"]: m for m in menu_after["menu_items"]}
    assert by_id_after["dish-ghee-podi-dosa"]["has_allergen_warning"] is False
    assert by_id_after["dish-kesari-bath"]["has_allergen_warning"] is True

    # Customer can STILL add flagged dish to cart and receives allergen warning metadata
    add_flagged = client.put(
        "/api/customer/cart/items",
        headers=hdr,
        json={"menu_item_id": "dish-kesari-bath", "quantity": 1},
    )
    assert add_flagged.status_code == 200
    add_other = client.put(
        "/api/customer/cart/items",
        headers=hdr,
        json={"menu_item_id": "dish-ghee-podi-dosa", "quantity": 1},
    )
    assert add_other.status_code == 200
    cart_items = {i["menu_item_id"]: i for i in add_other.json()["items"]}
    assert cart_items["dish-kesari-bath"]["has_allergen_warning"] is True
    assert cart_items["dish-ghee-podi-dosa"]["has_allergen_warning"] is False

    # Add per-dish allergen note to ONLY ONE dish
    note_text = "For Rohan: severe pineapple allergy — prepare separately"
    note_res = client.patch(
        "/api/customer/cart/items/dish-kesari-bath/allergen",
        headers=hdr,
        json={"allergen_note": note_text},
    )
    assert note_res.status_code == 200
    note_items = {i["menu_item_id"]: i for i in note_res.json()["items"]}
    assert note_items["dish-kesari-bath"]["allergen_note"] == note_text
    assert note_items["dish-ghee-podi-dosa"]["allergen_note"] == ""

    # Increment quantity on that dish — allergen_note MUST be preserved
    inc_res = client.put(
        "/api/customer/cart/items",
        headers=hdr,
        json={"menu_item_id": "dish-kesari-bath", "quantity": 2},
    )
    assert inc_res.status_code == 200
    inc_items = {i["menu_item_id"]: i for i in inc_res.json()["items"]}
    assert inc_items["dish-kesari-bath"]["quantity"] == 2
    assert inc_items["dish-kesari-bath"]["allergen_note"] == note_text

    # Place order and confirm per-dish allergen_note & warning are snapshotted
    addrs = client.get("/api/customer/addresses", headers=hdr).json()
    order_res = client.post(
        "/api/customer/orders",
        headers=hdr,
        json={"address_id": addrs[0]["id"], "payment_method": "UPI"},
    )
    assert order_res.status_code == 201
    order_items = {i["menu_item_id"]: i for i in order_res.json()["items"]}
    assert order_items["dish-kesari-bath"]["allergen_note"] == note_text
    assert order_items["dish-kesari-bath"]["has_allergen_warning"] is True
    assert order_items["dish-ghee-podi-dosa"]["allergen_note"] == ""
    assert order_items["dish-ghee-podi-dosa"]["has_allergen_warning"] is False
