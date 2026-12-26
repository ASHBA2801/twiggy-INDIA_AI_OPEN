from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.database.db import get_connection, init_db
from app.database.seed import seed_db
from app.main import create_app


@pytest.fixture()
def support_env(tmp_path, monkeypatch):
    db_path = tmp_path / "support_tickets.sqlite3"
    monkeypatch.setenv("TWIGGY_DB_PATH", str(db_path))
    monkeypatch.setenv("TWIGGY_SECRET_KEY", "test-support-secret-key-1234567890")
    monkeypatch.setattr(
        "app.core.security._require_secret_key",
        lambda: "test-support-secret-key-1234567890",
    )
    init_db()
    seed_db()
    app = create_app()
    with TestClient(app) as client:
        yield client


def _login(client: TestClient, email: str, password: str = "TwiggyPass123!") -> str:
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def _register_and_login_customer(client: TestClient, email: str, full_name: str) -> tuple[str, str]:
    reg = client.post(
        "/api/auth/register",
        json={"email": email, "password": "SafePassword123!", "full_name": full_name},
    )
    assert reg.status_code == 201, reg.text
    token = _login(client, email, "SafePassword123!")
    addr = client.post(
        "/api/customer/addresses",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "label": "Home",
            "line1": "12, 10th Main, Indiranagar",
            "area": "Indiranagar",
            "city": "Bengaluru",
            "pincode": "560038",
            "is_default": True,
        },
    )
    assert addr.status_code == 201, addr.text
    return token, addr.json()["id"]


def _place_sample_order(client: TestClient, token: str, address_id: str) -> dict:
    add_res = client.put(
        "/api/customer/cart/items",
        headers={"Authorization": f"Bearer {token}"},
        json={"menu_item_id": "dish-ghee-podi-dosa", "quantity": 1, "replace_restaurant": True},
    )
    assert add_res.status_code == 200, add_res.text
    ord_res = client.post(
        "/api/customer/orders",
        headers={"Authorization": f"Bearer {token}"},
        json={"address_id": address_id, "payment_method": "UPI"},
    )
    assert ord_res.status_code == 201, ord_res.text
    return ord_res.json()


def test_direct_complaint_creation_tracking_messaging_and_resolution(support_env):
    client = support_env
    alice_tok, alice_addr = _register_and_login_customer(client, "alice.support@twiggy.local", "Alice")
    bob_tok, _ = _register_and_login_customer(client, "bob.support@twiggy.local", "Bob")
    order = _place_sample_order(client, alice_tok, alice_addr)

    # 1. Unauthenticated requests fail closed (401)
    assert client.get("/api/customer/support/tickets").status_code == 401
    assert (
        client.post(
            "/api/customer/support/tickets",
            json={
                "issue_category": "OTHER",
                "requested_resolution": "QUALITY_AUDIT",
                "description": "Unauthenticated ticket attempt.",
            },
        ).status_code
        == 401
    )

    # 2. MCP token cannot access portal support REST endpoints (401)
    mcp_tok_res = client.post(
        "/api/customer/mcp/tokens",
        headers={"Authorization": f"Bearer {alice_tok}"},
        json={"name": "MCP Scope Check", "client_target": "CLAUDE", "expires_in_days": 7},
    )
    assert mcp_tok_res.status_code == 201
    raw_mcp_tok = mcp_tok_res.json()["token"]
    assert (
        client.get(
            "/api/customer/support/tickets",
            headers={"Authorization": f"Bearer {raw_mcp_tok}"},
        ).status_code
        == 401
    )

    # 3. Create an order-linked complaint directly through the app
    create_order_tkt = client.post(
        "/api/customer/support/tickets",
        headers={"Authorization": f"Bearer {alice_tok}"},
        json={
            "order_id": order["id"],
            "issue_category": "MISSING_ITEM",
            "requested_resolution": "REFUND",
            "subject": "Missing chutney side cup",
            "description": "The coconut chutney cup was missing from the packed dosa box.",
        },
    )
    assert create_order_tkt.status_code == 201, create_order_tkt.text
    t1 = create_order_tkt.json()
    assert t1["id"].startswith("TKT-")
    assert t1["order_id"] == order["id"]
    assert t1["restaurant_id"] == order["restaurant_id"]
    assert t1["status"] == "OPEN"
    assert len(t1["timeline"]) == 3
    assert t1["timeline"][0]["completed"] is True
    assert len(t1["events"]) == 2

    # 4. Create a general service request without an order_id
    create_general_tkt = client.post(
        "/api/customer/support/tickets",
        headers={"Authorization": f"Bearer {alice_tok}"},
        json={
            "issue_category": "OTHER",
            "requested_resolution": "QUALITY_AUDIT",
            "description": "Unable to update delivery landmark pin on checkout screen.",
        },
    )
    assert create_general_tkt.status_code == 201, create_general_tkt.text
    t2 = create_general_tkt.json()
    assert t2["order_id"] is None
    assert t2["restaurant_id"] is None
    assert "Service Request" in t2["subject"]

    # 5. Cross-user security: Bob cannot file against Alice's order or view/message/resolve Alice's ticket
    assert (
        client.post(
            "/api/customer/support/tickets",
            headers={"Authorization": f"Bearer {bob_tok}"},
            json={
                "order_id": order["id"],
                "issue_category": "FOOD_QUALITY",
                "requested_resolution": "REFUND",
                "description": "Trying to complain about someone else's order.",
            },
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/customer/support/tickets/{t1['id']}",
            headers={"Authorization": f"Bearer {bob_tok}"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/customer/support/tickets/{t1['id']}/messages",
            headers={"Authorization": f"Bearer {bob_tok}"},
            json={"message": "Unauthorized follow-up"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/customer/support/tickets/{t1['id']}/resolve",
            headers={"Authorization": f"Bearer {bob_tok}"},
            json={"note": "Unauthorized resolve"},
        ).status_code
        == 403
    )

    # 6. List and filter Alice's tickets
    all_res = client.get(
        "/api/customer/support/tickets",
        headers={"Authorization": f"Bearer {alice_tok}"},
    )
    assert all_res.status_code == 200
    assert len(all_res.json()) == 2

    by_order = client.get(
        f"/api/customer/support/tickets?order_id={order['id']}",
        headers={"Authorization": f"Bearer {alice_tok}"},
    )
    assert by_order.status_code == 200
    assert [x["id"] for x in by_order.json()] == [t1["id"]]

    # 7. Customer posts follow-up message
    msg_res = client.post(
        f"/api/customer/support/tickets/{t1['id']}/messages",
        headers={"Authorization": f"Bearer {alice_tok}"},
        json={"message": "I also attached a photo of the unopened bag on delivery."},
    )
    assert msg_res.status_code == 200
    assert len(msg_res.json()["events"]) == 3

    # 8. Genie tracks Alice's ticket and refuses Bob referencing Alice's ticket ID
    genie_alice = client.post(
        "/api/customer/genie/chat",
        headers={"Authorization": f"Bearer {alice_tok}"},
        json={"message": f"What is the status of ticket {t1['id']}?"},
    )
    assert genie_alice.status_code == 200, genie_alice.text
    g_data = genie_alice.json()
    assert g_data["tool_used"] == "report_order_issue"
    assert t1["id"] in g_data["reply"]
    assert any(c["href"] == f"/support?ticket={t1['id']}" for c in g_data["action_cards"])

    genie_bob = client.post(
        "/api/customer/genie/chat",
        headers={"Authorization": f"Bearer {bob_tok}"},
        json={"message": f"Track ticket {t1['id']}"},
    )
    assert genie_bob.status_code == 200
    assert genie_bob.json()["reply"] == "I'm sorry, I can't access other user's data."

    # 9. Customer resolves general ticket; subsequent message fails with 409
    resolved_t2 = client.post(
        f"/api/customer/support/tickets/{t2['id']}/resolve",
        headers={"Authorization": f"Bearer {alice_tok}"},
        json={"note": "Works fine after refreshing the app."},
    )
    assert resolved_t2.status_code == 200
    assert resolved_t2.json()["status"] == "RESOLVED"
    assert (
        client.post(
            f"/api/customer/support/tickets/{t2['id']}/messages",
            headers={"Authorization": f"Bearer {alice_tok}"},
            json={"message": "One more message after resolve"},
        ).status_code
        == 409
    )


def test_owner_support_ticket_review_and_rbac(support_env):
    client = support_env
    alice_tok, alice_addr = _register_and_login_customer(client, "alice.owner@twiggy.local", "Alice")
    order = _place_sample_order(client, alice_tok, alice_addr)
    rest_id = order["restaurant_id"]
    assert rest_id == "rest-vidyarthi-tiffin"

    tkt = client.post(
        "/api/customer/support/tickets",
        headers={"Authorization": f"Bearer {alice_tok}"},
        json={
            "order_id": order["id"],
            "issue_category": "DAMAGED_PACKAGING",
            "requested_resolution": "REPLACEMENT",
            "description": "Sambar lid popped open inside the delivery bag.",
        },
    ).json()

    owner_tok = _login(client, "owner.dakshin@twiggy.local")
    other_owner_res = client.post(
        "/api/auth/register/restaurant-owner",
        json={
            "full_name": "Other Owner",
            "email": "owner.other.support@twiggy.local",
            "phone": "+91 98450 12002",
            "password": "Password123!",
            "restaurant_name": "Other Support Kitchen",
            "locality": "Jayanagar",
            "cuisine_tags": ["South Indian"],
            "cost_for_two": 350,
            "is_pure_veg": True,
        },
    )
    assert other_owner_res.status_code == 201, other_owner_res.text
    other_owner_tok = other_owner_res.json()["access_token"]
    handler_tok = _login(client, "handler.kiran@twiggy.local")

    # HANDLER and non-member OWNER must receive 403
    assert (
        client.get(
            f"/api/restaurant/{rest_id}/owner/support-tickets",
            headers={"Authorization": f"Bearer {handler_tok}"},
        ).status_code
        == 403
    )
    assert (
        client.get(
            f"/api/restaurant/{rest_id}/owner/support-tickets",
            headers={"Authorization": f"Bearer {other_owner_tok}"},
        ).status_code
        == 403
    )

    # Restaurant owner lists and moves ticket to IN_REVIEW -> RESOLVED
    listed = client.get(
        f"/api/restaurant/{rest_id}/owner/support-tickets",
        headers={"Authorization": f"Bearer {owner_tok}"},
    )
    assert listed.status_code == 200
    assert any(x["id"] == tkt["id"] for x in listed.json())

    in_review = client.patch(
        f"/api/restaurant/{rest_id}/owner/support-tickets/{tkt['id']}",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"status": "IN_REVIEW", "resolution_note": "Checking packaging seal lot with kitchen."},
    )
    assert in_review.status_code == 200
    assert in_review.json()["status"] == "IN_REVIEW"

    resolved = client.patch(
        f"/api/restaurant/{rest_id}/owner/support-tickets/{tkt['id']}",
        headers={"Authorization": f"Bearer {owner_tok}"},
        json={"status": "RESOLVED", "resolution_note": "Replacement sambar pack dispatched and credit issued."},
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "RESOLVED"

    # Customer immediately sees the restaurant's updates and resolution note
    alice_view = client.get(
        f"/api/customer/support/tickets/{tkt['id']}",
        headers={"Authorization": f"Bearer {alice_tok}"},
    )
    assert alice_view.status_code == 200
    body = alice_view.json()
    assert body["status"] == "RESOLVED"
    assert "Replacement sambar pack dispatched" in body["resolution_note"]
    assert any(e["actor_type"] == "RESTAURANT" for e in body["events"])
    assert body["timeline"][2]["completed"] is True
