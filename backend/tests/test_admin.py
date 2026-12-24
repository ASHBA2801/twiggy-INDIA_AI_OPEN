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
