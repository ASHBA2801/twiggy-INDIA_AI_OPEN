"""Authentication primitives only (identity). Authorization lives in authorization.py.

Uses Python stdlib PBKDF2-SHA256 password hashing and HMAC-SHA256 signed bearer tokens.
Tokens are always re-validated against the SQLite user record so deactivated users or
changed account types cannot rely on stale token claims.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.core.config import settings
from app.core.permissions import AccountType

_PBKDF2_ITERATIONS = 120_000


class InvalidTokenError(ValueError):
    """Raised when a bearer token is malformed, expired, unsigned, revoked, or unknown."""

    def __init__(self, message: str, *, reason: str = "invalid") -> None:
        super().__init__(message)
        self.reason = reason


class AuthenticatedUser(BaseModel):
    """Server-established identity. Account type must come from the database."""

    model_config = ConfigDict(frozen=True)

    id: UUID
    email: str
    account_type: AccountType
    is_active: bool = True
    session_id: str | None = None


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64decode(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        _PBKDF2_ITERATIONS,
    )
    return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${salt}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algorithm, iterations_str, salt, expected_hex = stored_hash.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        iterations = int(iterations_str)
    except ValueError:
        return False
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        iterations,
    )
    return hmac.compare_digest(digest.hex(), expected_hex)


def _require_secret_key() -> str:
    if not settings.secret_key:
        raise RuntimeError(
            "TWIGGY_SECRET_KEY is not configured. Copy backend/.env.example to "
            "backend/.env and set a strong TWIGGY_SECRET_KEY."
        )
    return settings.secret_key


def create_access_token(
    user: AuthenticatedUser,
    ttl_seconds: int | None = None,
    *,
    session_id: str | None = None,
    jti: str | None = None,
) -> str:
    ttl = ttl_seconds if ttl_seconds is not None else settings.access_token_ttl_seconds
    payload: dict[str, object] = {
        "sub": str(user.id),
        "email": user.email,
        "account_type": user.account_type.value,
        "exp": int(time.time()) + ttl,
    }
    if session_id:
        payload["sid"] = session_id
    if jti:
        payload["jti"] = jti
    encoded_payload = _b64encode(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    signature = hmac.new(
        _require_secret_key().encode("utf-8"),
        encoded_payload.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{encoded_payload}.{_b64encode(signature)}"


def extract_bearer_token(authorization_header: str | None) -> str | None:
    if not authorization_header:
        return None
    scheme, _, token = authorization_header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


def verify_access_token(token: str) -> AuthenticatedUser:
    if not token or "." not in token:
        raise InvalidTokenError("Malformed access token.")
    parts = token.split(".")
    if len(parts) != 2:
        raise InvalidTokenError("Malformed access token.")
    encoded_payload, encoded_sig = parts
    expected_sig = _b64encode(
        hmac.new(
            _require_secret_key().encode("utf-8"),
            encoded_payload.encode("ascii"),
            hashlib.sha256,
        ).digest()
    )
    if not hmac.compare_digest(encoded_sig, expected_sig):
        raise InvalidTokenError("Invalid access token signature.")

    try:
        payload = json.loads(_b64decode(encoded_payload).decode("utf-8"))
        user_id = UUID(str(payload["sub"]))
        exp = int(payload["exp"])
    except (KeyError, ValueError, TypeError, json.JSONDecodeError) as exc:
        raise InvalidTokenError("Invalid access token payload.") from exc

    if exp <= int(time.time()):
        raise InvalidTokenError("Access token has expired.", reason="expired")

    session_id = payload.get("sid")
    if session_id:
        from app.modules.auth.sessions import validate_and_touch_session

        return validate_and_touch_session(str(session_id), str(user_id), token)

    # Fallback for direct unit-test tokens without a server session ID:
    # Always re-load authoritative account record from DB; never trust token claims alone.
    from app.database.db import get_connection

    with get_connection() as conn:
        row = conn.execute(
            "SELECT id, email, account_type, is_active FROM users WHERE id = ?",
            (str(user_id),),
        ).fetchone()

    if row is None:
        raise InvalidTokenError("User account no longer exists.", reason="invalid")

    return AuthenticatedUser(
        id=UUID(row["id"]),
        email=row["email"],
        account_type=AccountType(row["account_type"]),
        is_active=bool(row["is_active"]),
    )
