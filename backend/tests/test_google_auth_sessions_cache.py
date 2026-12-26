from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.cache import app_cache
from app.core.security import hash_password, verify_password
from app.database.db import get_connection, init_db
from app.database.seed import seed_db
from app.main import create_app
from app.modules.auth.google_oauth import GoogleAuthError, GoogleIdentity
from app.modules.auth.schemas import GoogleLoginRequest


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    db_file = tmp_path / "auth_sessions_cache_test.sqlite3"
    monkeypatch.setenv("TWIGGY_DB_PATH", str(db_file))
    monkeypatch.setenv("TWIGGY_SECRET_KEY", "test-secret-key-for-google-sessions-cache-1234567890")
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("GOOGLE_REDIRECT_URI", raising=False)
    monkeypatch.setenv("TWIGGY_TOKEN_TTL_SECONDS", "86400")
    monkeypatch.setenv("TWIGGY_SESSION_IDLE_TIMEOUT_SECONDS", "3600")
    monkeypatch.setenv("TWIGGY_SESSION_MAX_ACTIVE", "5")
    app_cache.clear_all()
    init_db()
    seed_db()
    app = create_app()
    with TestClient(app) as client:
        yield client
    app_cache.clear_all()


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_reseed_syncs_only_demo_picker_passwords(isolated_client: TestClient, monkeypatch):
    emails = (
        "admin@twiggy.local",
        "arjun@twiggy.local",
        "owner.dakshin@twiggy.local",
        "handler.kiran@twiggy.local",
        "handler.divya@twiggy.local",
        "partner.karthik@twiggy.local",
        "partner.rohan@twiggy.local",
        "crm.manager@twiggy.local",
        "crm.agent1@twiggy.local",
        "crm.agent2@twiggy.local",
    )
    reg = isolated_client.post(
        "/api/auth/register",
        json={
            "full_name": "Non Demo User",
            "email": "nondemo@example.com",
            "password": "PreviouslyChangedPassword!",
        },
    )
    assert reg.status_code == 201, reg.text
    old_hash = hash_password("PreviouslyChangedPassword!")
    with get_connection() as conn:
        for email in (*emails, "nondemo@example.com"):
            conn.execute("UPDATE users SET password_hash = ? WHERE email = ?", (old_hash, email))
    monkeypatch.setenv("TWIGGY_DEMO_PASSWORD", "CustomDemoPassword!99")
    seed_db()
    with get_connection() as conn:
        for email in emails:
            row = conn.execute("SELECT password_hash FROM users WHERE email = ?", (email,)).fetchone()
            assert verify_password("CustomDemoPassword!99", row["password_hash"])
        other = conn.execute("SELECT password_hash FROM users WHERE email = ?", ("nondemo@example.com",)).fetchone()
        assert other["password_hash"] == old_hash
    seed_db()
    with get_connection() as conn:
        row = conn.execute("SELECT password_hash FROM users WHERE email = ?", (emails[0],)).fetchone()
        assert verify_password("CustomDemoPassword!99", row["password_hash"])
    monkeypatch.delenv("TWIGGY_DEMO_PASSWORD", raising=False)
    seed_db()
    for email in emails:
        result = isolated_client.post("/api/auth/login", json={"email": email, "password": "TwiggyPass123!"})
        assert result.status_code == 200


def test_auth_providers_and_google_fail_closed_when_unconfigured(
    isolated_client: TestClient, monkeypatch
):
    # Extra fields like account_type are forbidden on GoogleLoginRequest
    with pytest.raises(ValidationError):
        GoogleLoginRequest(
            credential="a" * 30,
            account_type="RESTAURANT",
        )

    r1 = isolated_client.get("/api/auth/providers")
    assert r1.status_code == 200
    body = r1.json()
    assert body["password_enabled"] is True
    assert body["google_enabled"] is False
    assert body["google_client_id"] is None
    assert body["google_oauth_redirect_enabled"] is False
    assert body["demo_credentials_enabled"] is True
    assert "etag" in r1.headers
    assert "max-age=60" in r1.headers.get("cache-control", "")

    # Custom deployment demo password hides one-click hardcoded demo password fill
    monkeypatch.setenv("TWIGGY_DEMO_PASSWORD", "CustomDeployOnlyPassword!99")
    r_custom_demo = isolated_client.get("/api/auth/providers")
    assert r_custom_demo.status_code == 200
    assert r_custom_demo.json()["demo_credentials_enabled"] is False
    monkeypatch.delenv("TWIGGY_DEMO_PASSWORD", raising=False)

    # Conditional 304 Not Modified on matching ETag
    r304 = isolated_client.get(
        "/api/auth/providers", headers={"If-None-Match": r1.headers["etag"]}
    )
    assert r304.status_code == 304

    # Fails closed (503) when GOOGLE_CLIENT_ID is unset
    r_unconf = isolated_client.post(
        "/api/auth/google", json={"credential": "header.payload.signature123456"}
    )
    assert r_unconf.status_code == 503

    r_start = isolated_client.get("/api/auth/google/start", follow_redirects=False)
    assert r_start.status_code == 503

    # Once GOOGLE_CLIENT_ID is configured, /providers reports it and malformed token is rejected (401)
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "demo-client-id.apps.googleusercontent.com")
    r_conf = isolated_client.get("/api/auth/providers")
    assert r_conf.status_code == 200
    assert r_conf.json()["google_enabled"] is True
    assert r_conf.json()["google_client_id"] == "demo-client-id.apps.googleusercontent.com"

    r_bad_tok = isolated_client.post(
        "/api/auth/google", json={"credential": "not-a-valid-jwt-token-at-all"}
    )
    assert r_bad_tok.status_code == 401


def test_google_login_creates_customer_links_hybrid_and_preserves_password_login(
    isolated_client: TestClient, monkeypatch
):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "demo-client-id.apps.googleusercontent.com")

    def fake_verify(credential: str, *, client_id: str | None = None) -> GoogleIdentity:
        if credential == "google-token-new-customer-0001":
            return GoogleIdentity(
                sub="google-sub-ananya-001",
                email="ananya.google@example.com",
                email_verified=True,
                full_name="Ananya Rao",
                avatar_url="https://lh3.googleusercontent.com/ananya",
            )
        if credential == "google-token-existing-arjun-0002":
            return GoogleIdentity(
                sub="google-sub-arjun-002",
                email="arjun@twiggy.local",
                email_verified=True,
                full_name="Arjun Mehta",
                avatar_url="https://lh3.googleusercontent.com/arjun",
            )
        if credential == "google-token-conflict-arjun-0003":
            return GoogleIdentity(
                sub="google-sub-different-999",
                email="arjun@twiggy.local",
                email_verified=True,
                full_name="Impostor",
                avatar_url="",
            )
        if credential == "google-token-owner-dakshin-0004":
            return GoogleIdentity(
                sub="google-sub-owner-004",
                email="owner.dakshin@twiggy.local",
                email_verified=True,
                full_name="Dakshin Owner",
                avatar_url="",
            )
        if credential == "google-token-unverified-0005":
            raise GoogleAuthError(
                "Your Google email address must be verified before signing in."
            )
        raise GoogleAuthError("Invalid or expired Google sign-in token.")

    monkeypatch.setattr(
        "app.modules.auth.router.verify_google_id_token", fake_verify
    )

    # 1. Brand-new Google user ALWAYS creates CUSTOMER account only
    r_new = isolated_client.post(
        "/api/auth/google",
        json={"credential": "google-token-new-customer-0001"},
        headers={"User-Agent": "Mozilla/5.0 Chrome/128.0 Windows"},
    )
    assert r_new.status_code == 200
    assert "no-store" in r_new.headers.get("cache-control", "")
    new_data = r_new.json()
    assert new_data["user"]["account_type"] == "CUSTOMER"
    assert new_data["user"]["auth_provider"] == "GOOGLE"
    assert new_data["user"]["email_verified"] is True
    assert new_data["user"]["allowed_workspaces"] == ["CUSTOMER"]
    assert new_data["session"]["auth_method"] == "GOOGLE"
    assert new_data["session"]["device_label"] == "Chrome on Windows"

    # Google-only account cannot be logged into via random password
    r_pw_fail = isolated_client.post(
        "/api/auth/login",
        json={"email": "ananya.google@example.com", "password": "google_oauth_only"},
    )
    assert r_pw_fail.status_code == 401

    # 2. Existing password customer (arjun@twiggy.local) links Google -> HYBRID, BOTH methods work
    r_link = isolated_client.post(
        "/api/auth/google",
        json={"credential": "google-token-existing-arjun-0002"},
    )
    assert r_link.status_code == 200
    link_data = r_link.json()
    assert link_data["user"]["email"] == "arjun@twiggy.local"
    assert link_data["user"]["auth_provider"] == "HYBRID"
    assert link_data["user"]["account_type"] == "CUSTOMER"

    # Password login STILL works seamlessly alongside Google login
    r_pw_ok = isolated_client.post(
        "/api/auth/login",
        json={"email": "arjun@twiggy.local", "password": "TwiggyPass123!"},
    )
    assert r_pw_ok.status_code == 200
    assert r_pw_ok.json()["user"]["auth_provider"] == "HYBRID"
    assert r_pw_ok.json()["session"]["auth_method"] == "PASSWORD"

    # Conflicting google_sub for same email fails closed (409)
    r_conflict = isolated_client.post(
        "/api/auth/google",
        json={"credential": "google-token-conflict-arjun-0003"},
    )
    assert r_conflict.status_code == 409

    # 3. Existing RESTAURANT OWNER email preserves authoritative DB account_type & memberships
    r_owner = isolated_client.post(
        "/api/auth/google",
        json={"credential": "google-token-owner-dakshin-0004"},
    )
    assert r_owner.status_code == 200
    owner_data = r_owner.json()
    assert owner_data["user"]["account_type"] == "RESTAURANT"
    assert owner_data["user"]["auth_provider"] == "HYBRID"
    assert any(m["role"] == "OWNER" for m in owner_data["user"]["restaurant_memberships"])

    # 4. Unverified Google email is rejected (403)
    r_unver = isolated_client.post(
        "/api/auth/google",
        json={"credential": "google-token-unverified-0005"},
    )
    assert r_unver.status_code == 403

    # 5. Inactive account fails closed (403)
    with get_connection() as conn:
        conn.execute(
            "UPDATE users SET is_active = 0 WHERE email = ?",
            ("ananya.google@example.com",),
        )
    r_inactive = isolated_client.post(
        "/api/auth/google",
        json={"credential": "google-token-new-customer-0001"},
    )
    assert r_inactive.status_code == 403


def test_google_oauth_redirect_flow_uses_single_use_exchange_code(
    isolated_client: TestClient, monkeypatch
):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "demo-client-id.apps.googleusercontent.com")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "demo-client-secret-xyz")

    r_start = isolated_client.get(
        "/api/auth/google/start?redirect_to=/login", follow_redirects=False
    )
    assert r_start.status_code == 302
    location = r_start.headers["location"]
    parsed = urlparse(location)
    assert parsed.netloc == "accounts.google.com"
    qs = parse_qs(parsed.query)
    state = qs["state"][0]
    assert qs["client_id"][0] == "demo-client-id.apps.googleusercontent.com"

    # Tampered state fails closed without authenticating
    r_bad_state = isolated_client.get(
        "/api/auth/google/callback?code=abc&state=tampered.state",
        follow_redirects=False,
    )
    assert r_bad_state.status_code == 302
    assert "google_error=" in r_bad_state.headers["location"]
    assert "google_code=" not in r_bad_state.headers["location"]

    # Valid state + code returns 60s single-use opaque code (never raw access token)
    monkeypatch.setattr(
        "app.modules.auth.router.exchange_google_auth_code",
        lambda code, redirect_uri: GoogleIdentity(
            sub="google-sub-redirect-777",
            email="redirect.user@example.com",
            email_verified=True,
            full_name="Redirect User",
            avatar_url="",
        ),
    )
    r_cb = isolated_client.get(
        f"/api/auth/google/callback?code=valid-oauth-code&state={state}",
        follow_redirects=False,
    )
    assert r_cb.status_code == 302
    cb_loc = r_cb.headers["location"]
    cb_qs = parse_qs(urlparse(cb_loc).query)
    assert "access_token" not in cb_loc
    one_time_code = cb_qs["google_code"][0]
    assert one_time_code.startswith("twg_gex_")

    # First exchange succeeds
    r_ex1 = isolated_client.post(
        "/api/auth/google/exchange", json={"code": one_time_code}
    )
    assert r_ex1.status_code == 200
    assert r_ex1.json()["user"]["email"] == "redirect.user@example.com"
    assert r_ex1.json()["session"]["auth_method"] == "GOOGLE"

    # Replay of same code fails closed (400)
    r_ex2 = isolated_client.post(
        "/api/auth/google/exchange", json={"code": one_time_code}
    )
    assert r_ex2.status_code == 400


def test_server_sessions_refresh_rotation_logout_and_max_sessions(
    isolated_client: TestClient, monkeypatch
):
    monkeypatch.setenv("TWIGGY_SESSION_MAX_ACTIVE", "2")

    # Login #1 (Device A)
    r1 = isolated_client.post(
        "/api/auth/login",
        json={"email": "arjun@twiggy.local", "password": "TwiggyPass123!"},
        headers={"User-Agent": "Mozilla/5.0 Firefox/130.0 Linux"},
    )
    assert r1.status_code == 200
    tok1 = r1.json()["access_token"]
    sid1 = r1.json()["session"]["session_id"]

    # Login #2 (Device B)
    r2 = isolated_client.post(
        "/api/auth/login",
        json={"email": "arjun@twiggy.local", "password": "TwiggyPass123!"},
        headers={"User-Agent": "Mozilla/5.0 Safari/605.1 iPhone"},
    )
    assert r2.status_code == 200
    tok2 = r2.json()["access_token"]
    sid2 = r2.json()["session"]["session_id"]
    assert sid1 != sid2

    # Active sessions list shows both
    r_list = isolated_client.get("/api/auth/sessions", headers=_auth_header(tok2))
    assert r_list.status_code == 200
    assert len(r_list.json()) == 2
    assert any(s["session_id"] == sid2 and s["is_current"] for s in r_list.json())

    # Cross-user session revocation is denied (403)
    r_other = isolated_client.post(
        "/api/auth/register",
        json={"email": "other.session@example.com", "password": "Password123!"},
    )
    other_tok = r_other.json()["access_token"]
    r_cross = isolated_client.delete(
        f"/api/auth/sessions/{sid1}", headers=_auth_header(other_tok)
    )
    assert r_cross.status_code == 403

    # Refresh rotates token and immediately invalidates previous token
    r_ref = isolated_client.post(
        "/api/auth/session/refresh", headers=_auth_header(tok2)
    )
    assert r_ref.status_code == 200
    tok2_rotated = r_ref.json()["access_token"]
    assert tok2_rotated != tok2
    assert r_ref.json()["session"]["session_id"] == sid2

    r_old_tok2 = isolated_client.get("/api/auth/me", headers=_auth_header(tok2))
    assert r_old_tok2.status_code == 401
    assert r_old_tok2.headers.get("x-session-status") == "revoked"

    r_new_tok2 = isolated_client.get(
        "/api/auth/me", headers=_auth_header(tok2_rotated)
    )
    assert r_new_tok2.status_code == 200
    assert r_new_tok2.json()["session"]["session_id"] == sid2

    # Login #3 exceeds TWIGGY_SESSION_MAX_ACTIVE=2 -> oldest session (sid1) is auto-revoked
    r3 = isolated_client.post(
        "/api/auth/login",
        json={"email": "arjun@twiggy.local", "password": "TwiggyPass123!"},
    )
    assert r3.status_code == 200
    tok3 = r3.json()["access_token"]
    assert isolated_client.get("/api/auth/me", headers=_auth_header(tok1)).status_code == 401
    assert isolated_client.get("/api/auth/me", headers=_auth_header(tok3)).status_code == 200

    # Logout-all keeping current revokes tok2_rotated while preserving tok3
    r_lall_keep = isolated_client.post(
        "/api/auth/logout-all",
        json={"keep_current": True},
        headers=_auth_header(tok3),
    )
    assert r_lall_keep.status_code == 200
    assert r_lall_keep.json()["revoked_count"] == 1
    assert isolated_client.get("/api/auth/me", headers=_auth_header(tok2_rotated)).status_code == 401
    assert isolated_client.get("/api/auth/me", headers=_auth_header(tok3)).status_code == 200

    # Logout revokes tok3 immediately
    r_logout = isolated_client.post("/api/auth/logout", headers=_auth_header(tok3))
    assert r_logout.status_code == 200
    assert r_logout.json()["logged_out"] is True
    r_after = isolated_client.get("/api/auth/me", headers=_auth_header(tok3))
    assert r_after.status_code == 401
    assert r_after.headers.get("x-session-status") == "revoked"


def test_session_absolute_expiry_and_sliding_idle_expiry(
    isolated_client: TestClient, monkeypatch
):
    # 1. Absolute expiry test
    token_time = datetime.now(timezone.utc).timestamp()
    monkeypatch.setattr("app.core.security.time", SimpleNamespace(time=lambda: token_time))
    monkeypatch.setenv("TWIGGY_TOKEN_TTL_SECONDS", "60")
    monkeypatch.setenv("TWIGGY_SESSION_IDLE_TIMEOUT_SECONDS", "60")
    r_abs = isolated_client.post(
        "/api/auth/login",
        json={"email": "arjun@twiggy.local", "password": "TwiggyPass123!"},
    )
    assert r_abs.status_code == 200
    tok_abs = r_abs.json()["access_token"]
    assert isolated_client.get("/api/auth/me", headers=_auth_header(tok_abs)).status_code == 200

    token_time += 61
    r_abs_exp = isolated_client.get("/api/auth/me", headers=_auth_header(tok_abs))
    assert r_abs_exp.status_code == 401
    assert r_abs_exp.headers.get("x-session-status") == "expired"

    # 2. Sliding idle timeout expiry test (long absolute TTL, short idle timeout)
    monkeypatch.setenv("TWIGGY_TOKEN_TTL_SECONDS", "3600")
    monkeypatch.setenv("TWIGGY_SESSION_IDLE_TIMEOUT_SECONDS", "2")
    r_idle = isolated_client.post(
        "/api/auth/login",
        json={"email": "arjun@twiggy.local", "password": "TwiggyPass123!"},
    )
    assert r_idle.status_code == 200
    tok_idle = r_idle.json()["access_token"]
    sid_idle = r_idle.json()["session"]["session_id"]

    # Backdate idle_expires_at in DB to simulate inactivity without long sleeps.
    past_iso = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat()
    with get_connection() as conn:
        conn.execute(
            "UPDATE user_sessions SET idle_expires_at = ? WHERE id = ?",
            (past_iso, sid_idle),
        )

    r_idle_exp = isolated_client.get("/api/auth/me", headers=_auth_header(tok_idle))
    assert r_idle_exp.status_code == 401
    assert r_idle_exp.headers.get("x-session-status") == "idle_expired"

    # 3. Default Settings policy provides 30-day sliding idle timeout and resets on activity
    monkeypatch.delenv("TWIGGY_TOKEN_TTL_SECONDS", raising=False)
    monkeypatch.delenv("TWIGGY_SESSION_IDLE_TIMEOUT_SECONDS", raising=False)
    from dataclasses import replace
    from app.core.config import settings as current_settings

    assert current_settings.session_idle_timeout_seconds >= 30 * 86400
    assert current_settings.access_token_ttl_seconds >= current_settings.session_idle_timeout_seconds
    monkeypatch.setattr(
        "app.modules.auth.sessions.settings",
        replace(
            current_settings,
            access_token_ttl_seconds=31536000,
            session_idle_timeout_seconds=2592000,
        ),
    )
    r_long = isolated_client.post(
        "/api/auth/login",
        json={"email": "arjun@twiggy.local", "password": "TwiggyPass123!"},
    )
    assert r_long.status_code == 200
    long_tok = r_long.json()["access_token"]
    long_sid = r_long.json()["session"]["session_id"]
    assert r_long.json()["session"]["idle_timeout_seconds"] == 2592000

    # Simulate user returning after 10 days idle (still inside 30-day window)
    ten_days_ago = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()
    twenty_days_ahead = (datetime.now(timezone.utc) + timedelta(days=20)).isoformat()
    with get_connection() as conn:
        conn.execute(
            "UPDATE user_sessions SET last_activity_at = ?, idle_expires_at = ? WHERE id = ?",
            (ten_days_ago, twenty_days_ahead, long_sid),
        )
    r_touch = isolated_client.get("/api/auth/me", headers=_auth_header(long_tok))
    assert r_touch.status_code == 200
    touched_idle_str = r_touch.json()["session"]["idle_expires_at"]
    touched_idle_dt = datetime.fromisoformat(touched_idle_str.replace("Z", "+00:00"))
    assert (touched_idle_dt - datetime.now(timezone.utc)).total_seconds() > 29 * 86400


def test_caching_etag_auto_invalidation_and_manual_cache_clear(
    isolated_client: TestClient,
):
    # Sign in as customer and restaurant owner
    cust_login = isolated_client.post(
        "/api/auth/login",
        json={"email": "arjun@twiggy.local", "password": "TwiggyPass123!"},
    )
    cust_tok = cust_login.json()["access_token"]

    owner_login = isolated_client.post(
        "/api/auth/login",
        json={"email": "owner.dakshin@twiggy.local", "password": "TwiggyPass123!"},
    )
    owner_tok = owner_login.json()["access_token"]

    # Sensitive endpoints enforce no-store
    r_cart = isolated_client.get("/api/customer/cart", headers=_auth_header(cust_tok))
    assert r_cart.status_code == 200
    assert "no-store" in r_cart.headers.get("cache-control", "")

    # Unauthenticated cache endpoints fail closed (401)
    assert isolated_client.get("/api/cache/status").status_code == 401
    assert isolated_client.post("/api/cache/clear", json={"scope": "all"}).status_code == 401

    # 1. Restaurant list MISS -> HIT -> 304 Not Modified
    r_list_1 = isolated_client.get(
        "/api/customer/restaurants", headers=_auth_header(cust_tok)
    )
    assert r_list_1.status_code == 200
    assert r_list_1.headers.get("x-twiggy-cache") == "MISS"
    assert "private, max-age=15" in r_list_1.headers.get("cache-control", "")
    assert "Authorization" in r_list_1.headers.get("vary", "")
    list_etag = r_list_1.headers["etag"]

    r_list_2 = isolated_client.get(
        "/api/customer/restaurants", headers=_auth_header(cust_tok)
    )
    assert r_list_2.status_code == 200
    assert r_list_2.headers.get("x-twiggy-cache") == "HIT"
    assert r_list_2.headers["etag"] == list_etag

    r_list_304 = isolated_client.get(
        "/api/customer/restaurants",
        headers={**_auth_header(cust_tok), "If-None-Match": list_etag},
    )
    assert r_list_304.status_code == 304

    # 2. Restaurant detail MISS -> HIT -> auto-invalidated on owner menu price mutation
    r_det_1 = isolated_client.get(
        "/api/customer/restaurants/rest-vidyarthi-tiffin",
        headers=_auth_header(cust_tok),
    )
    assert r_det_1.status_code == 200
    assert r_det_1.headers.get("x-twiggy-cache") == "MISS"
    det_etag_1 = r_det_1.headers["etag"]

    r_det_2 = isolated_client.get(
        "/api/customer/restaurants/rest-vidyarthi-tiffin",
        headers=_auth_header(cust_tok),
    )
    assert r_det_2.status_code == 200
    assert r_det_2.headers.get("x-twiggy-cache") == "HIT"

    # Owner updates dish price -> cache automatically invalidated!
    r_patch_dish = isolated_client.patch(
        "/api/restaurant/rest-vidyarthi-tiffin/owner/menu/dish-ghee-podi-dosa",
        json={"price": 195},
        headers=_auth_header(owner_tok),
    )
    assert r_patch_dish.status_code == 200

    r_det_3 = isolated_client.get(
        "/api/customer/restaurants/rest-vidyarthi-tiffin",
        headers=_auth_header(cust_tok),
    )
    assert r_det_3.status_code == 200
    assert r_det_3.headers.get("x-twiggy-cache") == "MISS"
    assert r_det_3.headers["etag"] != det_etag_1
    updated_dosa = next(
        i for i in r_det_3.json()["menu_items"] if i["id"] == "dish-ghee-podi-dosa"
    )
    assert updated_dosa["price"] == 195

    # 3. Profile allergen edit automatically invalidates user profile cache
    r_patch_prof = isolated_client.patch(
        "/api/customer/profile",
        json={"allergen_ingredients": ["Ghee"]},
        headers=_auth_header(cust_tok),
    )
    assert r_patch_prof.status_code == 200
    r_det_4 = isolated_client.get(
        "/api/customer/restaurants/rest-vidyarthi-tiffin",
        headers=_auth_header(cust_tok),
    )
    assert r_det_4.status_code == 200
    dosa_after_allergen = next(
        i for i in r_det_4.json()["menu_items"] if i["id"] == "dish-ghee-podi-dosa"
    )
    assert dosa_after_allergen["has_allergen_warning"] is True
    assert any("ghee" in m.lower() for m in dosa_after_allergen["matched_allergens"])

    # 4. Cache status & explicit manual cache clear (/api/cache/status & /api/cache/clear)
    r_status = isolated_client.get("/api/cache/status", headers=_auth_header(cust_tok))
    assert r_status.status_code == 200
    assert "no-store" in r_status.headers.get("cache-control", "")
    assert r_status.json()["catalog_cached_entries"] >= 1

    # Owner cache status includes owned restaurant cache counts
    r_owner_status = isolated_client.get(
        "/api/cache/status", headers=_auth_header(owner_tok)
    )
    assert r_owner_status.status_code == 200
    assert "rest-vidyarthi-tiffin" in r_owner_status.json()["owned_restaurant_cached_entries"]

    # Manual clear of catalog cache forces next GET to be a MISS
    r_clear = isolated_client.post(
        "/api/cache/clear",
        json={"scope": "all"},
        headers=_auth_header(cust_tok),
    )
    assert r_clear.status_code == 200
    assert r_clear.json()["cleared_entries"] >= 1

    r_after_clear = isolated_client.get(
        "/api/customer/restaurants", headers=_auth_header(cust_tok)
    )
    assert r_after_clear.status_code == 200
    assert r_after_clear.headers.get("x-twiggy-cache") == "MISS"
