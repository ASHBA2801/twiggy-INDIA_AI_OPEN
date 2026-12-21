from uuid import uuid4

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.core.authorization import (
    get_current_user,
    require_account_type,
    require_delivery_assignment,
    require_permission,
    require_resource_ownership,
    require_restaurant_membership,
    require_restaurant_owner,
    require_workspace_access,
)
from app.core.permissions import AccountType as A, Permission, WorkspaceType as W
from app.core.security import AuthenticatedUser

OWNER_ID = uuid4()


def make_user(account_type, active=True, uid=None):
    return AuthenticatedUser(id=uid or uuid4(), email="u@x.com", account_type=account_type, is_active=active)


def build_app():
    app = FastAPI()

    @app.get("/me")
    def me(user=Depends(get_current_user)):
        return {"id": str(user.id)}

    @app.get("/acct/restaurant")
    def acct(user=Depends(require_account_type(A.RESTAURANT))):
        return {}

    @app.get("/ws/restaurant")
    def ws_r(user=Depends(require_workspace_access(W.RESTAURANT))):
        return {}

    @app.get("/ws/delivery")
    def ws_d(user=Depends(require_workspace_access(W.DELIVERY))):
        return {}

    @app.get("/perm/cart")
    def perm_cart(user=Depends(require_permission(Permission.CUSTOMER_MANAGE_CART))):
        return {}

    @app.get("/perm/menu-admin")
    def perm_admin(user=Depends(require_permission(Permission.RESTAURANT_MANAGE_MENU))):
        return {}

    @app.get("/perm/delivery")
    def perm_delivery(user=Depends(require_permission(Permission.DELIVERY_VIEW_EARNINGS))):
        return {}

    @app.get("/restaurants/{restaurant_id}/x")
    def membership(user=Depends(require_restaurant_membership())):
        return {}

    @app.get("/restaurants/{restaurant_id}/owner")
    def owner(user=Depends(require_restaurant_owner())):
        return {}

    @app.get("/assignments/{assignment_id}")
    def assignment(user=Depends(require_delivery_assignment())):
        return {}

    @app.get("/own/unwired")
    def own_unwired(user=Depends(require_resource_ownership("cart"))):
        return {}

    @app.get("/own/{owner}")
    def own(owner: str, user=Depends(require_resource_ownership("cart", lambda r: OWNER_ID if r.path_params["owner"] == "mine" else uuid4()))):
        return {}

    return app


@pytest.fixture
def app():
    return build_app()


@pytest.fixture
def client(app):
    return TestClient(app)


def login_as(app, user):
    app.dependency_overrides[get_current_user] = lambda: user


def test_no_credentials_is_401(client):
    assert client.get("/me").status_code == 401


def test_invalid_token_rejected_401(client):
    r = client.get("/me", headers={"Authorization": "Bearer anything"})
    assert r.status_code == 401


def test_valid_token_resolves_current_user(client, tmp_path, monkeypatch):
    from app.core.security import create_access_token, hash_password
    from app.database.db import get_connection, init_db

    db_file = tmp_path / "auth_test.sqlite3"
    monkeypatch.setenv("TWIGGY_DB_PATH", str(db_file))
    init_db()
    user = make_user(A.CUSTOMER)
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO users (id, email, full_name, phone, password_hash, account_type, is_active, created_at, updated_at)
            VALUES (?, ?, 'Test User', '', ?, 'CUSTOMER', 1, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z')
            """,
            (str(user.id), user.email, hash_password("secret123")),
        )
    token = create_access_token(user)
    r = client.get("/me", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    assert r.json()["id"] == str(user.id)


def test_account_type(app, client):
    login_as(app, make_user(A.RESTAURANT))
    assert client.get("/acct/restaurant").status_code == 200
    login_as(app, make_user(A.CUSTOMER))
    assert client.get("/acct/restaurant").status_code == 403
    login_as(app, make_user(A.RESTAURANT, active=False))
    assert client.get("/acct/restaurant").status_code == 403


@pytest.mark.parametrize(
    "account,path,status",
    [
        (A.CUSTOMER, "/ws/restaurant", 403),
        (A.CUSTOMER, "/ws/delivery", 403),
        (A.RESTAURANT, "/ws/restaurant", 200),
        (A.RESTAURANT, "/ws/delivery", 403),
        (A.DELIVERY_PARTNER, "/ws/restaurant", 403),
        (A.DELIVERY_PARTNER, "/ws/delivery", 200),
    ],
)
def test_workspace_access(app, client, account, path, status):
    login_as(app, make_user(account))
    assert client.get(path).status_code == status


@pytest.mark.parametrize("account", list(A))
def test_customer_permission_for_all(app, client, account):
    login_as(app, make_user(account))
    assert client.get("/perm/cart").status_code == 200


@pytest.mark.parametrize("account", list(A))
def test_restaurant_permission_denied_at_account_level(app, client, account):
    login_as(app, make_user(account))
    assert client.get("/perm/menu-admin").status_code == 403


def test_delivery_permission(app, client):
    login_as(app, make_user(A.DELIVERY_PARTNER))
    assert client.get("/perm/delivery").status_code == 200
    login_as(app, make_user(A.RESTAURANT))
    assert client.get("/perm/delivery").status_code == 403


@pytest.mark.parametrize("path", ["/restaurants/r1/x", "/restaurants/r1/owner"])
def test_restaurant_membership_fail_closed(app, client, path):
    for account in (A.CUSTOMER, A.DELIVERY_PARTNER):
        login_as(app, make_user(account))
        assert client.get(path).status_code == 403
    login_as(app, make_user(A.RESTAURANT))
    assert client.get(path).status_code == 501


def test_delivery_assignment_fail_closed(app, client):
    for account in (A.CUSTOMER, A.RESTAURANT):
        login_as(app, make_user(account))
        assert client.get("/assignments/a1").status_code == 403
    login_as(app, make_user(A.DELIVERY_PARTNER))
    assert client.get("/assignments/a1").status_code == 501


def test_resource_ownership(app, client):
    login_as(app, make_user(A.CUSTOMER, uid=OWNER_ID))
    assert client.get("/own/mine").status_code == 200
    assert client.get("/own/other").status_code == 403
    assert client.get("/own/unwired").status_code == 501
