"""Google OAuth 2.0 / Google Identity Services verification for Twiggy portal login.

Security invariants:
- Fails closed (503) when `GOOGLE_CLIENT_ID` is not configured. Never bypasses auth.
- Verifies Google ID tokens cryptographically via `google.oauth2.id_token.verify_oauth2_token`
  against Google's live public keys, checking signature, `aud`, `iss`, and `exp`.
- Strictly requires `email_verified == True` before authenticating or linking an account.
- Optional OAuth 2.0 Authorization Code redirect flow signs CSRF `state` with
  `TWIGGY_SECRET_KEY` and passes a single-use, 60-second opaque exchange code back to
  the frontend so access tokens never appear in URLs or Referer headers.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token

from app.core.cache import app_cache
from app.core.config import settings
from app.core.security import _require_secret_key

_GOOGLE_ISSUERS = frozenset({"accounts.google.com", "https://accounts.google.com"})
_GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
_GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
_OAUTH_STATE_TTL_SECONDS = 600
_ONE_TIME_EXCHANGE_TTL_SECONDS = 60
_ONE_TIME_EXCHANGE_NAMESPACE = "google_oauth_exchange"


class GoogleAuthNotConfiguredError(RuntimeError):
    """Raised when Google OAuth environment variables are not configured."""


class GoogleAuthError(ValueError):
    """Raised when a Google credential, state token, or OAuth code is invalid."""


@dataclass(frozen=True)
class GoogleIdentity:
    sub: str
    email: str
    email_verified: bool
    full_name: str
    avatar_url: str


def get_google_client_id() -> str:
    return (os.getenv("GOOGLE_CLIENT_ID") or settings.google_client_id or "").strip()


def get_google_client_secret() -> str:
    return (
        os.getenv("GOOGLE_CLIENT_SECRET") or settings.google_client_secret or ""
    ).strip()


def get_google_redirect_uri() -> str:
    return (
        os.getenv("GOOGLE_REDIRECT_URI") or settings.google_redirect_uri or ""
    ).strip()


def is_google_login_configured() -> bool:
    return bool(get_google_client_id())


def is_google_redirect_oauth_configured() -> bool:
    return bool(get_google_client_id() and get_google_client_secret())


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def verify_google_id_token(
    credential: str, *, client_id: str | None = None
) -> GoogleIdentity:
    """Verify a Google Identity Services ID token (JWT) and return normalized claims."""
    resolved_client_id = (client_id or get_google_client_id()).strip()
    if not resolved_client_id:
        raise GoogleAuthNotConfiguredError(
            "Google sign-in is not configured on the server. Set GOOGLE_CLIENT_ID in backend/.env."
        )

    raw_token = (credential or "").strip()
    if not raw_token or raw_token.count(".") != 2:
        raise GoogleAuthError("Malformed Google credential token.")

    try:
        idinfo = google_id_token.verify_oauth2_token(
            raw_token,
            google_requests.Request(),
            audience=resolved_client_id,
        )
    except Exception as exc:
        raise GoogleAuthError("Invalid or expired Google sign-in token.") from exc

    issuer = str(idinfo.get("iss") or "")
    if issuer not in _GOOGLE_ISSUERS:
        raise GoogleAuthError("Untrusted Google token issuer.")

    aud = str(idinfo.get("aud") or "")
    if aud != resolved_client_id:
        raise GoogleAuthError("Google token audience mismatch.")

    sub = str(idinfo.get("sub") or "").strip()
    email = str(idinfo.get("email") or "").strip().lower()
    email_verified = bool(idinfo.get("email_verified"))

    if not sub or not email or "@" not in email:
        raise GoogleAuthError("Google token is missing required identity claims.")
    if not email_verified:
        raise GoogleAuthError(
            "Your Google email address must be verified before signing in."
        )

    full_name = str(idinfo.get("name") or "").strip() or (
        email.split("@")[0].replace(".", " ").title()
    )
    avatar_url = str(idinfo.get("picture") or "").strip()[:512]
    return GoogleIdentity(
        sub=sub,
        email=email,
        email_verified=True,
        full_name=full_name[:120],
        avatar_url=avatar_url,
    )


def sanitize_relative_redirect(path: str | None, fallback: str = "/login") -> str:
    clean = (path or "").strip()
    if not clean or not clean.startswith("/") or clean.startswith("//"):
        return fallback
    return clean[:200]


def create_oauth_state(redirect_to: str = "/login") -> str:
    """Create a short-lived HMAC-signed CSRF state token for OAuth 2.0 redirect flow."""
    payload = {
        "nonce": secrets.token_hex(12),
        "redirect_to": sanitize_relative_redirect(redirect_to),
        "exp": int(time.time()) + _OAUTH_STATE_TTL_SECONDS,
    }
    encoded = _b64encode(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    sig = hmac.new(
        _require_secret_key().encode("utf-8"),
        encoded.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{encoded}.{_b64encode(sig)}"


def verify_oauth_state(state: str) -> dict[str, Any]:
    if not state or "." not in state:
        raise GoogleAuthError("Invalid OAuth state parameter.")
    parts = state.split(".")
    if len(parts) != 2:
        raise GoogleAuthError("Invalid OAuth state parameter.")
    encoded, sig = parts
    expected = _b64encode(
        hmac.new(
            _require_secret_key().encode("utf-8"),
            encoded.encode("ascii"),
            hashlib.sha256,
        ).digest()
    )
    if not hmac.compare_digest(sig, expected):
        raise GoogleAuthError("OAuth state signature verification failed.")
    try:
        payload = json.loads(_b64decode(encoded).decode("utf-8"))
        exp = int(payload["exp"])
    except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        raise GoogleAuthError("Malformed OAuth state payload.") from exc
    if exp <= int(time.time()):
        raise GoogleAuthError("Google sign-in session timed out. Please try again.")
    return payload


def build_google_authorize_url(redirect_uri: str, state: str) -> str:
    client_id = get_google_client_id()
    if not client_id or not get_google_client_secret():
        raise GoogleAuthNotConfiguredError(
            "Google OAuth redirect flow requires GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET."
        )
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "prompt": "select_account",
        "access_type": "online",
    }
    return f"{_GOOGLE_AUTH_URL}?{urlencode(params)}"


def exchange_google_auth_code(code: str, redirect_uri: str) -> GoogleIdentity:
    """Exchange a Google OAuth 2.0 authorization code for an ID token and verify it."""
    client_id = get_google_client_id()
    client_secret = get_google_client_secret()
    if not client_id or not client_secret:
        raise GoogleAuthNotConfiguredError(
            "Google OAuth redirect flow requires GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET."
        )
    if not code or not code.strip():
        raise GoogleAuthError("Missing Google authorization code.")

    try:
        resp = httpx.post(
            _GOOGLE_TOKEN_URL,
            data={
                "code": code.strip(),
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
            timeout=10.0,
        )
    except httpx.HTTPError as exc:
        raise GoogleAuthError("Could not reach Google authentication service.") from exc

    if resp.status_code != 200:
        raise GoogleAuthError("Google rejected the authorization code. Please try again.")

    data = resp.json()
    raw_id_token = str(data.get("id_token") or "")
    if not raw_id_token:
        raise GoogleAuthError("Google did not return an ID token.")

    return verify_google_id_token(raw_id_token, client_id=client_id)


def store_one_time_exchange_payload(auth_payload: dict[str, Any]) -> str:
    """Store an auth response behind a 60-second, single-use opaque code."""
    code = f"twg_gex_{secrets.token_urlsafe(24)}"
    app_cache.set(
        _ONE_TIME_EXCHANGE_NAMESPACE,
        code,
        auth_payload,
        ttl_seconds=_ONE_TIME_EXCHANGE_TTL_SECONDS,
        tags={"google_oauth_exchange"},
    )
    return code


def consume_one_time_exchange_payload(code: str) -> dict[str, Any] | None:
    clean = (code or "").strip()
    if not clean:
        return None
    hit, payload = app_cache.get(_ONE_TIME_EXCHANGE_NAMESPACE, clean)
    app_cache.delete(_ONE_TIME_EXCHANGE_NAMESPACE, clean)
    if not hit or payload is None:
        return None
    return payload
