"""Personal revocable MCP access tokens & MCP-scoped authentication.

Security boundary:
- Personal MCP tokens (`twg_mcp_*`) are stored strictly as SHA-256 hashes in
  `mcp_access_tokens` and returned in plaintext ONLY once at creation time.
- They are accepted ONLY by `authenticate_mcp_token_string` / `authenticate_mcp_request`.
  They are NEVER accepted by `app.core.security.verify_access_token` or `get_current_user`,
  so a `twg_mcp_*` token minted by a RESTAURANT or DELIVERY_PARTNER account can never be
  used against `/api/restaurant/*` or `/api/delivery/*` endpoints.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials

from app.core.authorization import bearer_scheme
from app.core.permissions import AccountType
from app.core.security import AuthenticatedUser, InvalidTokenError, verify_access_token
from app.database.db import get_connection

MCP_TOKEN_PREFIX = "twg_mcp_"
VALID_CLIENT_TARGETS = ("ANY", "CLAUDE", "GEMINI", "OPENAI")


class InactiveAccountError(PermissionError):
    """Raised when an authenticated account is deactivated."""


def hash_mcp_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _is_expired(expires_at: str | None, now_iso: str) -> bool:
    if not expires_at:
        return False
    return str(expires_at) <= now_iso


def _serialize_token_row(row: Any, now_iso: str | None = None) -> dict[str, Any]:
    ref_now = now_iso or datetime.now(timezone.utc).isoformat()
    revoked_at = row["revoked_at"]
    expires_at = row["expires_at"]
    is_active = (revoked_at is None) and (not _is_expired(expires_at, ref_now))
    return {
        "id": str(row["id"]),
        "name": str(row["name"]),
        "client_target": str(row["client_target"]),
        "token_prefix": str(row["token_prefix"]),
        "created_at": str(row["created_at"]),
        "expires_at": str(expires_at) if expires_at else None,
        "last_used_at": str(row["last_used_at"]) if row["last_used_at"] else None,
        "revoked_at": str(revoked_at) if revoked_at else None,
        "is_active": is_active,
    }


def create_mcp_access_token(
    user_id: str,
    name: str,
    client_target: str = "ANY",
    expires_in_days: int | None = 90,
) -> tuple[str, dict[str, Any]]:
    clean_name = name.strip()
    if not clean_name:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Token name is required.",
        )
    if len(clean_name) > 80:
        clean_name = clean_name[:80]

    target = (client_target or "ANY").strip().upper()
    if target not in VALID_CLIENT_TARGETS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"client_target must be one of {', '.join(VALID_CLIENT_TARGETS)}.",
        )

    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    expires_at: str | None = None
    if expires_in_days is not None:
        if expires_in_days < 1 or expires_in_days > 365:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="expires_in_days must be between 1 and 365.",
            )
        expires_at = (now + timedelta(days=int(expires_in_days))).isoformat()

    token_id = f"mcpt-{uuid4().hex[:12]}"
    raw_token = f"{MCP_TOKEN_PREFIX}{secrets.token_hex(24)}"
    token_prefix = raw_token[:16]
    token_hash = hash_mcp_token(raw_token)

    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO mcp_access_tokens (
                id, user_id, name, client_target, token_prefix, token_hash,
                created_at, expires_at, last_used_at, revoked_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL)
            """,
            (
                token_id,
                user_id,
                clean_name,
                target,
                token_prefix,
                token_hash,
                now_iso,
                expires_at,
            ),
        )
        row = conn.execute(
            """
            SELECT id, user_id, name, client_target, token_prefix,
                   created_at, expires_at, last_used_at, revoked_at
            FROM mcp_access_tokens
            WHERE id = ?
            """,
            (token_id,),
        ).fetchone()

    return raw_token, _serialize_token_row(row, now_iso)


def list_mcp_access_tokens(user_id: str) -> list[dict[str, Any]]:
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, user_id, name, client_target, token_prefix,
                   created_at, expires_at, last_used_at, revoked_at
            FROM mcp_access_tokens
            WHERE user_id = ?
            ORDER BY created_at DESC
            """,
            (user_id,),
        ).fetchall()
    return [_serialize_token_row(row, now_iso) for row in rows]


def revoke_mcp_access_token(user_id: str, token_id: str) -> dict[str, Any]:
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT id, user_id, name, client_target, token_prefix,
                   created_at, expires_at, last_used_at, revoked_at
            FROM mcp_access_tokens
            WHERE id = ?
            """,
            (token_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="MCP token not found.",
            )
        if str(row["user_id"]) != str(user_id):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not own this MCP token.",
            )
        if row["revoked_at"] is None:
            conn.execute(
                "UPDATE mcp_access_tokens SET revoked_at = ? WHERE id = ?",
                (now_iso, token_id),
            )
            row = conn.execute(
                """
                SELECT id, user_id, name, client_target, token_prefix,
                       created_at, expires_at, last_used_at, revoked_at
                FROM mcp_access_tokens
                WHERE id = ?
                """,
                (token_id,),
            ).fetchone()
    return _serialize_token_row(row, now_iso)


def verify_mcp_access_token(raw_token: str) -> AuthenticatedUser:
    if not raw_token or not raw_token.startswith(MCP_TOKEN_PREFIX):
        raise InvalidTokenError("Invalid MCP access token prefix.")

    token_hash = hash_mcp_token(raw_token)
    now_iso = datetime.now(timezone.utc).isoformat()

    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT t.id AS token_id, t.expires_at, t.revoked_at,
                   u.id AS user_id, u.email, u.account_type, u.is_active
            FROM mcp_access_tokens t
            JOIN users u ON u.id = t.user_id
            WHERE t.token_hash = ?
            """,
            (token_hash,),
        ).fetchone()
        if row is None:
            raise InvalidTokenError("Unknown MCP access token.")
        if row["revoked_at"] is not None:
            raise InvalidTokenError("MCP access token has been revoked.")
        if _is_expired(row["expires_at"], now_iso):
            raise InvalidTokenError("MCP access token has expired.")

        conn.execute(
            "UPDATE mcp_access_tokens SET last_used_at = ? WHERE id = ?",
            (now_iso, row["token_id"]),
        )

    return AuthenticatedUser(
        id=UUID(str(row["user_id"])),
        email=str(row["email"]),
        account_type=AccountType(str(row["account_type"])),
        is_active=bool(row["is_active"]),
    )


def authenticate_mcp_token_string(raw_token: str) -> AuthenticatedUser:
    token = (raw_token or "").strip()
    if not token:
        raise InvalidTokenError("Authentication token is required.")

    if token.startswith(MCP_TOKEN_PREFIX):
        user = verify_mcp_access_token(token)
    else:
        user = verify_access_token(token)

    if not user.is_active:
        raise InactiveAccountError("Account is inactive.")
    return user


def authenticate_mcp_request(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> AuthenticatedUser:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        return authenticate_mcp_token_string(credentials.credentials)
    except InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc) or "Invalid or expired MCP token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except InactiveAccountError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is inactive.",
        ) from exc


def authenticate_mcp_url_token(
    mcp_token: str,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> AuthenticatedUser:
    """Authenticate a personal `twg_mcp_*` token carried in a `/api/mcp/connect/{mcp_token}` path.

    Security invariants:
    - Portal JWTs are strictly rejected (401) in URL paths; only `twg_mcp_*` tokens are allowed.
    - If an Authorization: Bearer header is also supplied, it must match the URL token or fail closed (401).
    - Every request re-verifies SHA-256 hash, expiry, revocation status, and active account status in DB.
    """
    clean_token = (mcp_token or "").strip()
    if not clean_token or not clean_token.startswith(MCP_TOKEN_PREFIX):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid MCP connection link token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if credentials is not None and credentials.credentials:
        if credentials.credentials.strip() != clean_token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Conflicting Authorization header and MCP connection URL token.",
                headers={"WWW-Authenticate": "Bearer"},
            )
    try:
        user = verify_mcp_access_token(clean_token)
    except InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc) or "Invalid or expired MCP token.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is inactive.",
        )
    return user
