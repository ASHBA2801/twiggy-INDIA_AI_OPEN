from dataclasses import replace
from sqlite3 import OperationalError

import pytest
from fastapi.testclient import TestClient

from app.core.config import _parse_admin_user_ids, settings
from app.core.permissions import AccountType
from app.core.security import AuthenticatedUser, create_access_token
from app.database.db import get_connection
from app.main import create_app


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _account(client: TestClient, name: str) -> tuple[dict, dict[str, str]]:
    response = client.post(
        "/api/auth/register",
        json={"email": f"{name}@example.test", "full_name": name, "password": "SafePass123!"},
    )
    assert response.status_code == 201, response.text
    return response.json()["user"], _bearer(response.json()["access_token"])


@pytest.fixture
def admin_env(tmp_path, monkeypatch):
    monkeypatch.setenv("TWIGGY_DB_PATH", str(tmp_path / "admin.sqlite3"))
    with TestClient(create_app()) as client:
        admin, admin_headers = _account(client, "admin")
        customer, customer_headers = _account(client, "customer")
        monkeypatch.setattr(
            "app.modules.admin.authorization.settings",
            replace(settings, admin_user_ids=_parse_admin_user_ids(admin["id"])),
        )
        yield client, admin, admin_headers, customer, customer_headers


def test_admin_access_requires_allowlisted_live_portal_session(admin_env):
    client, admin, admin_headers, customer, customer_headers = admin_env
    assert _parse_admin_user_ids("") == frozenset()
    assert _parse_admin_user_ids(f" {admin['id'].upper()}, ") == {admin["id"]}
    with pytest.raises(ValueError, match="only comma-separated user UUIDs"):
        _parse_admin_user_ids(f"{admin['id']},admin@example.test")

    for endpoint in ("access", "users", "health", "reviews", "complaints", "complaints/TKT-TEST"):
        response = client.get(f"/api/admin/{endpoint}")
        assert response.status_code == 401
        assert "no-store" in response.headers["cache-control"]
        if endpoint != "access":
            assert client.get(f"/api/admin/{endpoint}", headers=customer_headers).status_code == 403
    assert client.get("/api/admin/access", headers=customer_headers).json() == {"is_admin": False}
    assert client.get("/api/admin/access", headers=admin_headers).json() == {"is_admin": True}
    assert admin["account_type"] == customer["account_type"] == "CUSTOMER"

    sidless = create_access_token(
        AuthenticatedUser(id=admin["id"], email=admin["email"], account_type=AccountType.CUSTOMER)
    )
    assert client.get("/api/admin/access", headers=_bearer(sidless)).status_code == 401

    result = client.post(
        "/api/auth/register",
        json={
            "email": "injected@example.test",
            "password": "SafePass123!",
            "full_name": "Injected",
            "is_admin": True,
        },
    )
    assert result.status_code == 422
    assert client.post("/api/auth/logout", headers=admin_headers).status_code == 200
    assert client.get("/api/admin/access", headers=admin_headers).status_code == 401


def test_user_activity_changes_revoke_sessions_and_keep_admins_active(admin_env):
    client, admin, admin_headers, customer, customer_headers = admin_env
    customer_path = f"/api/admin/users/{customer['id']}"
    assert client.patch(
        f"/api/admin/users/{admin['id']}", headers=admin_headers, json={"is_active": False}
    ).status_code == 409
    assert client.patch(
        customer_path, headers=customer_headers, json={"is_active": False}
    ).status_code == 403
    assert client.patch(
        customer_path, headers=admin_headers, json={"is_active": False, "account_type": "RESTAURANT"}
    ).status_code == 422

    listing = client.get("/api/admin/users?q=CUSTOMER&page_size=1", headers=admin_headers).json()
    assert listing["total"] == 1
    user = listing["items"][0]
    assert user["id"] == customer["id"]
    assert user["is_admin"] is False
    assert "password_hash" not in user
    assert client.get("/api/admin/users?q=%25", headers=admin_headers).json()["total"] == 0

    login_payload = {"email": customer["email"], "password": "SafePass123!"}
    login = client.post("/api/auth/login", json=login_payload)
    assert login.status_code == 200
    second_session = _bearer(login.json()["access_token"])
    assert client.get("/api/auth/me", headers=second_session).status_code == 200
    assert client.get("/api/auth/me", headers=customer_headers).status_code == 200

    disabled = client.patch(customer_path, headers=admin_headers, json={"is_active": False})
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["is_active"] is False
    assert client.post("/api/auth/login", json=login_payload).status_code == 403
    assert client.get(
        "/api/admin/users?q=customer&is_active=false", headers=admin_headers
    ).json()["total"] == 1

    enabled = client.patch(customer_path, headers=admin_headers, json={"is_active": True})
    assert enabled.status_code == 200, enabled.text
    for old_session in (customer_headers, second_session):
        response = client.get("/api/auth/me", headers=old_session)
        assert response.status_code == 401
        assert response.headers["X-Session-Status"] == "revoked"
    assert client.post("/api/auth/login", json=login_payload).status_code == 200


def test_health_reviews_and_complaints_use_live_records(admin_env):
    client, _, admin_headers, customer, customer_headers = admin_env
    with get_connection() as conn:
        restaurant_id = conn.execute("SELECT id FROM restaurants ORDER BY id LIMIT 1").fetchone()["id"]
        conn.execute(
            """
            INSERT INTO restaurant_reviews
                (id, restaurant_id, user_id, customer_name, rating, comment, raw_comment, created_at)
            VALUES ('review-admin-test', ?, ?, 'customer', 3, 'Test review', 'private raw review', ?)
            """,
            (restaurant_id, customer["id"], "2026-01-01T00:00:00+00:00"),
        )

    review_page = client.get("/api/admin/reviews?q=test+review&rating=3", headers=admin_headers).json()
    assert review_page["total"] == 1
    assert review_page["items"][0]["id"] == "review-admin-test"
    assert "raw_comment" not in review_page["items"][0]

    health_before = client.get("/api/admin/health", headers=admin_headers).json()
    baseline_open = health_before["complaints_open"]
    baseline_resolved = health_before["complaints_resolved"]

    create = client.post(
        "/api/customer/support/tickets",
        headers=customer_headers,
        json={
            "issue_category": "FOOD_QUALITY",
            "requested_resolution": "QUALITY_AUDIT",
            "description": "Please check the meal packaging.",
        },
    )
    assert create.status_code == 201, create.text
    tid = create.json()["id"]
    path = f"/api/admin/complaints/{tid}"
    matching = client.get("/api/admin/complaints?q=meal&status=OPEN", headers=admin_headers).json()
    assert matching["total"] == 1
    assert matching["items"][0]["id"] == tid
    assert client.get(path, headers=admin_headers).json()["user_id"] == customer["id"]
    assert client.patch(
        path, headers=customer_headers, json={"status": "IN_REVIEW"}
    ).status_code == 403
    assert client.patch(
        path, headers=admin_headers, json={"status": "IN_REVIEW", "resolution_note": "Review started."}
    ).status_code == 200
    decision = {"status": "RESOLVED", "resolution_note": "Packaging reviewed."}
    assert client.patch(path, headers=admin_headers, json=decision).status_code == 200
    assert client.patch(path, headers=admin_headers, json=decision).status_code == 200
    assert client.patch(path, headers=admin_headers, json={"status": "IN_REVIEW"}).status_code == 409
    ticket = client.get(f"/api/customer/support/tickets/{tid}", headers=customer_headers).json()
    assert ticket["status"] == "RESOLVED"
    assert ticket["resolution_note"] == "Packaging reviewed."
    resolved = [event for event in ticket["events"] if event["event_type"] == "RESOLVED"]
    assert len(resolved) == 1
    assert resolved[0]["actor_label"] == "Twiggy Support"

    health = client.get("/api/admin/health", headers=admin_headers).json()
    assert health["status"] == health["database"] == "ok"
    assert health["uptime_seconds"] >= 0
    assert health["sessions_active"] == 2
    assert health["reviews_total"] >= 1
    assert health["complaints_open"] == baseline_open
    assert health["complaints_resolved"] == baseline_resolved + 1


def test_seeded_admin_demo_account_and_role_seed_data(tmp_path, monkeypatch):
    from app.database.db import init_db
    from app.database.seed import (
        DEMO_ADMIN_EMAIL,
        DEMO_ADMIN_ID,
        DEMO_ADMIN_PASSWORD,
        seed_db,
    )

    monkeypatch.setenv("TWIGGY_DB_PATH", str(tmp_path / "admin_seed.sqlite3"))
    init_db()
    seed_db()
    monkeypatch.setattr(
        "app.modules.admin.authorization.settings",
        replace(settings, admin_user_ids=_parse_admin_user_ids(DEMO_ADMIN_ID)),
    )
    with TestClient(create_app()) as client:
        login = client.post(
            "/api/auth/login",
            json={"email": DEMO_ADMIN_EMAIL, "password": DEMO_ADMIN_PASSWORD},
        )
        assert login.status_code == 200, login.text
        admin_user = login.json()["user"]
        assert admin_user["id"] == DEMO_ADMIN_ID
        assert admin_user["account_type"] == "CUSTOMER"
        hdrs = _bearer(login.json()["access_token"])
        assert client.get("/api/admin/access", headers=hdrs).json() == {"is_admin": True}

        complaints = client.get("/api/admin/complaints", headers=hdrs).json()
        seeded_ids = {item["id"] for item in complaints["items"]}
        assert {"TKT-SEED-001", "TKT-SEED-002", "TKT-SEED-003"}.issubset(seeded_ids)


def test_admin_health_reports_unavailable_metrics_without_database_errors(admin_env, monkeypatch):
    client, _, admin_headers, _, _ = admin_env

    def unavailable():
        raise OperationalError("private connection detail")

    monkeypatch.setattr("app.modules.admin.router.get_connection", unavailable)
    response = client.get("/api/admin/health", headers=admin_headers)
    assert response.status_code == 200
    assert "no-store" in response.headers["cache-control"]
    health = response.json()
    assert health["status"] == "degraded"
    assert health["database"] == "unavailable"
    assert health["users_total"] is None
    assert "private connection detail" not in response.text


def test_admin_restaurants_directory_and_create_restaurant_with_owner(admin_env):
    client, _, admin_headers, _, customer_headers = admin_env

    # Auth guards on new restaurant endpoints
    assert client.get("/api/admin/restaurants").status_code == 401
    assert client.get("/api/admin/restaurants", headers=customer_headers).status_code == 403
    assert client.get("/api/admin/restaurants/rest-unknown/users", headers=customer_headers).status_code == 403
    assert client.get("/api/admin/restaurants/rest-unknown/users", headers=admin_headers).status_code == 404
    assert client.post("/api/admin/restaurants", headers=customer_headers, json={
        "name": "Blocked Kitchen",
        "locality": "Koramangala",
        "owner_full_name": "Blocked",
        "owner_email": "blocked@example.test",
    }).status_code == 403

    # Create restaurant + owner with auto-generated temporary password
    create_auto = client.post(
        "/api/admin/restaurants",
        headers=admin_headers,
        json={
            "name": "Spice Route Kitchen",
            "locality": "Indiranagar",
            "cuisine_tags": ["South Indian", "Coastal"],
            "cost_for_two": 600,
            "delivery_time_mins": 25,
            "prep_sla_mins": 18,
            "commission_rate_pct": 14,
            "is_pure_veg": False,
            "is_open": True,
            "offer_text": "15% off",
            "owner_full_name": "Ravi Menon",
            "owner_email": "ravi.owner@example.test",
            "owner_phone": "9876543210",
        },
    )
    assert create_auto.status_code == 201, create_auto.text
    auto_body = create_auto.json()
    rest = auto_body["restaurant"]
    owner = auto_body["owner"]
    temp_pw = auto_body["temporary_password"]
    assert rest["name"] == "Spice Route Kitchen"
    assert rest["users_count"] == 1
    assert rest["owners_count"] == 1
    assert rest["handlers_count"] == 0
    assert owner["account_type"] == "RESTAURANT"
    assert owner["membership_role"] == "OWNER"
    assert owner["restaurant_id"] == rest["id"]
    assert len(temp_pw) >= 8
    assert "password_hash" not in owner

    # Duplicate owner email returns 409
    dup = client.post(
        "/api/admin/restaurants",
        headers=admin_headers,
        json={
            "name": "Duplicate Owner Kitchen",
            "locality": "HSR",
            "owner_full_name": "Ravi Duplicate",
            "owner_email": "ravi.owner@example.test",
        },
    )
    assert dup.status_code == 409

    # Create restaurant + owner with explicit temporary password
    create_explicit = client.post(
        "/api/admin/restaurants",
        headers=admin_headers,
        json={
            "name": "Saffron Leaf Cafe",
            "locality": "Jayanagar",
            "is_pure_veg": True,
            "is_open": False,
            "owner_full_name": "Meera Nair",
            "owner_email": "meera.owner@example.test",
            "temporary_password": "TempOwnerPassword99!",
        },
    )
    assert create_explicit.status_code == 201, create_explicit.text
    assert create_explicit.json()["temporary_password"] == "TempOwnerPassword99!"

    # Search and open filter on restaurants list
    found = client.get("/api/admin/restaurants?q=spice+route&is_open=true", headers=admin_headers).json()
    assert found["total"] == 1
    assert found["items"][0]["id"] == rest["id"]
    closed = client.get("/api/admin/restaurants?q=saffron+leaf&is_open=false", headers=admin_headers).json()
    assert closed["total"] == 1
    assert closed["items"][0]["is_pure_veg"] is True

    # Add a kitchen handler to Spice Route Kitchen
    handler_res = client.post(
        "/api/admin/users",
        headers=admin_headers,
        json={
            "email": "handler.spice@example.test",
            "full_name": "Kiran Handler",
            "account_type": "RESTAURANT",
            "restaurant_id": rest["id"],
            "membership_role": "HANDLER",
            "station_label": "Tandoor",
            "temporary_password": "TempHandlerPassword1!",
        },
    )
    assert handler_res.status_code == 201, handler_res.text

    # Single restaurant user list includes only that restaurant's members
    all_members = client.get(f"/api/admin/restaurants/{rest['id']}/users", headers=admin_headers).json()
    assert all_members["total"] == 2
    assert all_members["items"][0]["membership_role"] == "OWNER"
    assert all_members["items"][1]["membership_role"] == "HANDLER"
    assert all_members["items"][1]["station_label"] == "Tandoor"

    handlers_only = client.get(
        f"/api/admin/restaurants/{rest['id']}/users?role=HANDLER",
        headers=admin_headers,
    ).json()
    assert handlers_only["total"] == 1
    assert handlers_only["items"][0]["email"] == "handler.spice@example.test"

    detail = client.get(f"/api/admin/restaurants/{rest['id']}", headers=admin_headers).json()
    assert detail["users_count"] == 2
    assert detail["owners_count"] == 1
    assert detail["handlers_count"] == 1

    # Newly created owner can immediately log in with the temporary password and access owner dashboard
    login = client.post(
        "/api/auth/login",
        json={"email": "ravi.owner@example.test", "password": temp_pw},
    )
    assert login.status_code == 200, login.text
    owner_headers = _bearer(login.json()["access_token"])
    dash = client.get(f"/api/restaurant/{rest['id']}/owner/dashboard", headers=owner_headers)
    assert dash.status_code == 200, dash.text


def test_admin_user_crud_and_protected_guards(admin_env):
    client, admin, admin_headers, _, customer_headers = admin_env

    # Auth guards
    assert client.post("/api/admin/users", json={
        "email": "unauth@example.test",
        "full_name": "Unauth",
    }).status_code == 401
    assert client.post("/api/admin/users", headers=customer_headers, json={
        "email": "forbidden@example.test",
        "full_name": "Forbidden",
    }).status_code == 403
    assert client.delete(f"/api/admin/users/{admin['id']}", headers=customer_headers).status_code == 403

    # Create CUSTOMER with auto-generated password
    created_cust = client.post(
        "/api/admin/users",
        headers=admin_headers,
        json={
            "email": "new.cust@example.test",
            "full_name": "New Customer",
            "phone": "9000011111",
            "account_type": "CUSTOMER",
        },
    )
    assert created_cust.status_code == 201, created_cust.text
    cust_user = created_cust.json()["user"]
    cust_pw = created_cust.json()["temporary_password"]
    assert cust_user["phone"] == "9000011111"
    assert cust_user["account_type"] == "CUSTOMER"

    # Create DELIVERY_PARTNER
    created_dp = client.post(
        "/api/admin/users",
        headers=admin_headers,
        json={
            "email": "new.partner@example.test",
            "full_name": "New Partner",
            "account_type": "DELIVERY_PARTNER",
            "vehicle_label": "EV Scooter",
            "temporary_password": "PartnerTempPass1!",
        },
    )
    assert created_dp.status_code == 201, created_dp.text
    dp_user = created_dp.json()["user"]
    assert dp_user["account_type"] == "DELIVERY_PARTNER"

    # Filter unfiltered users list by account_type
    dp_list = client.get("/api/admin/users?account_type=DELIVERY_PARTNER&q=new.partner", headers=admin_headers).json()
    assert dp_list["total"] == 1
    assert dp_list["items"][0]["id"] == dp_user["id"]

    # GET single user
    fetched = client.get(f"/api/admin/users/{cust_user['id']}", headers=admin_headers)
    assert fetched.status_code == 200
    assert fetched.json()["email"] == "new.cust@example.test"

    # Log in as customer, then reset password + update fields via PATCH (verifies session revocation)
    cust_login = client.post(
        "/api/auth/login",
        json={"email": "new.cust@example.test", "password": cust_pw},
    )
    assert cust_login.status_code == 200
    cust_session = _bearer(cust_login.json()["access_token"])

    assert client.patch(f"/api/admin/users/{cust_user['id']}", headers=admin_headers, json={}).status_code == 422

    patched = client.patch(
        f"/api/admin/users/{cust_user['id']}",
        headers=admin_headers,
        json={
            "full_name": "Updated Customer",
            "phone": "9999988888",
            "temporary_password": "UpdatedTempPassword2!",
        },
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["full_name"] == "Updated Customer"
    assert patched.json()["phone"] == "9999988888"

    # Old session revoked after password reset
    old_me = client.get("/api/auth/me", headers=cust_session)
    assert old_me.status_code == 401
    assert old_me.headers["X-Session-Status"] == "revoked"
    # Old password fails, new temporary password works
    assert client.post("/api/auth/login", json={"email": "new.cust@example.test", "password": cust_pw}).status_code == 401
    assert client.post(
        "/api/auth/login",
        json={"email": "new.cust@example.test", "password": "UpdatedTempPassword2!"},
    ).status_code == 200

    # Protected admin cannot be deleted
    assert client.delete(f"/api/admin/users/{admin['id']}", headers=admin_headers).status_code == 409

    # Delete customer and delivery partner cleanly
    del_cust = client.delete(f"/api/admin/users/{cust_user['id']}", headers=admin_headers)
    assert del_cust.status_code == 200
    assert del_cust.json() == {"deleted": True, "id": cust_user["id"]}
    assert client.get(f"/api/admin/users/{cust_user['id']}", headers=admin_headers).status_code == 404
    assert client.delete(f"/api/admin/users/{cust_user['id']}", headers=admin_headers).status_code == 404

    del_dp = client.delete(f"/api/admin/users/{dp_user['id']}", headers=admin_headers)
    assert del_dp.status_code == 200
    assert del_dp.json() == {"deleted": True, "id": dp_user["id"]}


def test_admin_delivery_partners_crud_and_guards(admin_env):
    client, _, admin_headers, customer, customer_headers = admin_env

    # Auth & RBAC guards
    assert client.get("/api/admin/delivery-partners").status_code == 401
    assert client.get("/api/admin/delivery-partners", headers=customer_headers).status_code == 403
    assert client.post(
        "/api/admin/delivery-partners",
        headers=customer_headers,
        json={"full_name": "Blocked Rider", "email": "blocked.rider@example.test"},
    ).status_code == 403
    assert client.get("/api/admin/delivery-partners/dp-unknown", headers=customer_headers).status_code == 403
    assert client.get("/api/admin/delivery-partners/dp-unknown", headers=admin_headers).status_code == 404
    assert client.patch(
        "/api/admin/delivery-partners/dp-unknown",
        headers=admin_headers,
        json={"vehicle_label": "Cycle"},
    ).status_code == 404
    assert client.delete("/api/admin/delivery-partners/dp-unknown", headers=admin_headers).status_code == 404

    # Reject manual BUSY status on create
    assert client.post(
        "/api/admin/delivery-partners",
        headers=admin_headers,
        json={
            "full_name": "Busy Rider",
            "email": "busy.rider@example.test",
            "availability_status": "BUSY",
        },
    ).status_code == 422

    # Create partner with auto-generated temporary password
    create_auto = client.post(
        "/api/admin/delivery-partners",
        headers=admin_headers,
        json={
            "full_name": "Vikram Rao",
            "display_name": "Vikram R.",
            "email": "vikram.rider@example.test",
            "phone": "9876501234",
            "vehicle_label": "EV Scooter · KA-01",
            "availability_status": "AVAILABLE",
            "is_active": True,
        },
    )
    assert create_auto.status_code == 201, create_auto.text
    auto_body = create_auto.json()
    partner = auto_body["partner"]
    partner_id = partner["partner_id"]
    partner_user_id = partner["user_id"]
    auto_pw = auto_body["temporary_password"]
    assert partner["display_name"] == "Vikram R."
    assert partner["full_name"] == "Vikram Rao"
    assert partner["vehicle_label"] == "EV Scooter · KA-01"
    assert partner["availability_status"] == "AVAILABLE"
    assert partner["is_active"] is True
    assert partner["active_orders_count"] == 0
    assert partner["completed_deliveries_count"] == 0
    assert len(auto_pw) >= 8
    assert "password_hash" not in partner

    # Duplicate email returns 409
    assert client.post(
        "/api/admin/delivery-partners",
        headers=admin_headers,
        json={"full_name": "Dup Rider", "email": "vikram.rider@example.test"},
    ).status_code == 409

    # Create partner with explicit temporary password (inactive forces NOT_AVAILABLE)
    create_explicit = client.post(
        "/api/admin/delivery-partners",
        headers=admin_headers,
        json={
            "full_name": "Suresh Nair",
            "email": "suresh.rider@example.test",
            "vehicle_label": "Motorbike",
            "availability_status": "AVAILABLE",
            "is_active": False,
            "temporary_password": "ExplicitRiderPassword1!",
        },
    )
    assert create_explicit.status_code == 201, create_explicit.text
    explicit_partner = create_explicit.json()["partner"]
    assert explicit_partner["is_active"] is False
    assert explicit_partner["availability_status"] == "NOT_AVAILABLE"
    assert create_explicit.json()["temporary_password"] == "ExplicitRiderPassword1!"

    # Login with generated temporary password works and has DELIVERY_PARTNER role
    rider_login = client.post(
        "/api/auth/login",
        json={"email": "vikram.rider@example.test", "password": auto_pw},
    )
    assert rider_login.status_code == 200, rider_login.text
    assert rider_login.json()["user"]["account_type"] == "DELIVERY_PARTNER"
    rider_session = _bearer(rider_login.json()["access_token"])

    # Seed one DELIVERED order and verify metrics + health counts
    with get_connection() as conn:
        restaurant_id = conn.execute("SELECT id FROM restaurants ORDER BY id LIMIT 1").fetchone()["id"]
        now = "2026-12-24T04:00:00+00:00"
        conn.execute(
            """
            INSERT INTO orders (
                id, user_id, restaurant_id, address_snapshot_json, items_snapshot_json,
                item_total, delivery_fee, platform_fee, tax_amount, discount_amount,
                tip_amount, grand_total, payment_method, status, assigned_partner_id,
                partner_payout_amount, placed_at, updated_at, delivered_at
            )
            VALUES (
                'TWG-DP-DONE-1', ?, ?, '{}', '[]',
                200, 35, 5, 10, 0,
                25, 275, 'UPI', 'DELIVERED', ?,
                42, ?, ?, ?
            )
            """,
            (customer["id"], restaurant_id, partner_id, now, now, now),
        )

    # List filters (search, availability, is_active)
    by_vehicle = client.get(
        "/api/admin/delivery-partners?q=ev+scooter&availability_status=AVAILABLE&is_active=true",
        headers=admin_headers,
    ).json()
    assert by_vehicle["total"] == 1
    assert by_vehicle["items"][0]["partner_id"] == partner_id
    assert by_vehicle["items"][0]["completed_deliveries_count"] == 1
    assert by_vehicle["items"][0]["total_payout_earned"] == 42
    assert by_vehicle["items"][0]["total_tips_earned"] == 25

    disabled_list = client.get(
        "/api/admin/delivery-partners?is_active=false&q=suresh",
        headers=admin_headers,
    ).json()
    assert disabled_list["total"] == 1
    assert disabled_list["items"][0]["partner_id"] == explicit_partner["partner_id"]

    # Health metrics include delivery partner totals
    health = client.get("/api/admin/health", headers=admin_headers).json()
    assert health["delivery_partners_total"] >= 2
    assert health["delivery_partners_available"] >= 1

    # PATCH validation guards
    assert client.patch(
        f"/api/admin/delivery-partners/{partner_id}",
        headers=admin_headers,
        json={},
    ).status_code == 422
    assert client.patch(
        f"/api/admin/delivery-partners/{partner_id}",
        headers=admin_headers,
        json={"availability_status": "BUSY"},
    ).status_code == 422
    assert client.patch(
        f"/api/admin/delivery-partners/{partner_id}",
        headers=admin_headers,
        json={"account_type": "CUSTOMER"},
    ).status_code == 422
    assert client.patch(
        f"/api/admin/delivery-partners/{explicit_partner['partner_id']}",
        headers=admin_headers,
        json={"availability_status": "AVAILABLE"},
    ).status_code == 409

    # PATCH updates fields and resets password (revoking old session)
    patched = client.patch(
        f"/api/admin/delivery-partners/{partner_id}",
        headers=admin_headers,
        json={
            "display_name": "Vikram Express",
            "vehicle_label": "Honda Activa",
            "phone": "9000011111",
            "availability_status": "NOT_AVAILABLE",
            "temporary_password": "NewRiderPassword2!",
        },
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["display_name"] == "Vikram Express"
    assert patched.json()["vehicle_label"] == "Honda Activa"
    assert patched.json()["phone"] == "9000011111"
    assert patched.json()["availability_status"] == "NOT_AVAILABLE"
    old_me = client.get("/api/auth/me", headers=rider_session)
    assert old_me.status_code == 401
    assert old_me.headers["X-Session-Status"] == "revoked"
    assert client.post(
        "/api/auth/login",
        json={"email": "vikram.rider@example.test", "password": "NewRiderPassword2!"},
    ).status_code == 200

    # Sync deactivation via PATCH /api/admin/users/{user_id}
    assert client.patch(
        f"/api/admin/delivery-partners/{partner_id}",
        headers=admin_headers,
        json={"availability_status": "AVAILABLE"},
    ).status_code == 200
    user_disable = client.patch(
        f"/api/admin/users/{partner_user_id}",
        headers=admin_headers,
        json={"is_active": False},
    )
    assert user_disable.status_code == 200
    synced = client.get(f"/api/admin/delivery-partners/{partner_id}", headers=admin_headers).json()
    assert synced["is_active"] is False
    assert synced["availability_status"] == "NOT_AVAILABLE"

    # Reactivate partner before testing picked-up delivery guard
    assert client.patch(
        f"/api/admin/delivery-partners/{partner_id}",
        headers=admin_headers,
        json={"is_active": True, "availability_status": "AVAILABLE"},
    ).status_code == 200

    with get_connection() as conn:
        now = "2026-12-24T04:15:00+00:00"
        conn.execute(
            """
            INSERT INTO orders (
                id, user_id, restaurant_id, address_snapshot_json, items_snapshot_json,
                item_total, delivery_fee, platform_fee, tax_amount, discount_amount,
                tip_amount, grand_total, payment_method, status, assigned_partner_id,
                partner_payout_amount, placed_at, updated_at, picked_up_at
            )
            VALUES (
                'TWG-DP-ACTIVE-1', ?, ?, '{}', '[]',
                180, 35, 5, 9, 0,
                0, 229, 'UPI', 'PICKED_UP', ?,
                35, ?, ?, ?
            )
            """,
            (customer["id"], restaurant_id, partner_id, now, now, now),
        )

    assert client.patch(
        f"/api/admin/delivery-partners/{partner_id}",
        headers=admin_headers,
        json={"availability_status": "NOT_AVAILABLE"},
    ).status_code == 409
    assert client.delete(
        f"/api/admin/delivery-partners/{partner_id}",
        headers=admin_headers,
    ).status_code == 409

    # Mark active order delivered, then delete partner cleanly (nullifies order FK)
    with get_connection() as conn:
        conn.execute(
            "UPDATE orders SET status = 'DELIVERED', delivered_at = ? WHERE id = 'TWG-DP-ACTIVE-1'",
            ("2026-12-24T04:30:00+00:00",),
        )

    deleted = client.delete(
        f"/api/admin/delivery-partners/{partner_id}",
        headers=admin_headers,
    )
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True, "partner_id": partner_id, "user_id": partner_user_id}
    assert client.get(f"/api/admin/delivery-partners/{partner_id}", headers=admin_headers).status_code == 404
    assert client.get(f"/api/admin/users/{partner_user_id}", headers=admin_headers).status_code == 404
    with get_connection() as conn:
        order_row = conn.execute(
            "SELECT assigned_partner_id FROM orders WHERE id = 'TWG-DP-DONE-1'"
        ).fetchone()
        assert order_row["assigned_partner_id"] is None

    # Clean up explicit partner too
    assert client.delete(
        f"/api/admin/delivery-partners/{explicit_partner['partner_id']}",
        headers=admin_headers,
    ).status_code == 200
