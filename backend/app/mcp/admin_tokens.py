"""Admin-only, revocable MCP credentials and portal management endpoints."""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, Field

from app.core.authorization import bearer_scheme
from app.core.permissions import AccountType
from app.core.security import AuthenticatedUser
from app.database.db import get_connection
from app.mcp.tokens import hash_mcp_token
from app.modules.admin.authorization import is_admin_user_id, require_admin

PREFIX = "twg_amcp_"
NO_STORE = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
router = APIRouter(dependencies=[Depends(require_admin)])


class CreateAdminMcpToken(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=80)
    expires_in_days: int = Field(default=90, ge=1, le=365)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _metadata(row) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "token_prefix": row["token_prefix"],
        "created_at": row["created_at"],
        "expires_at": row["expires_at"],
        "last_used_at": row["last_used_at"],
        "revoked_at": row["revoked_at"],
        "is_active": row["revoked_at"] is None and str(row["expires_at"]) > _now(),
    }


def _authenticate(token: str) -> AuthenticatedUser:
    if not token.startswith(PREFIX):
        raise HTTPException(
            401,
            "Invalid admin MCP credential.",
            headers={**NO_STORE, "WWW-Authenticate": "Bearer"},
        )
    with get_connection() as conn:
        row = conn.execute(
            """SELECT t.*, u.email, u.account_type, u.is_active AS user_active
               FROM admin_mcp_tokens t
               JOIN users u ON u.id = t.user_id
               WHERE t.token_hash = ?""",
            (hash_mcp_token(token),),
        ).fetchone()
        if (
            row is None
            or row["revoked_at"] is not None
            or str(row["expires_at"]) <= _now()
            or not row["user_active"]
            or not is_admin_user_id(row["user_id"])
        ):
            raise HTTPException(
                401,
                "Invalid or expired admin MCP credential.",
                headers={**NO_STORE, "WWW-Authenticate": "Bearer"},
            )
        conn.execute(
            "UPDATE admin_mcp_tokens SET last_used_at = ? WHERE id = ?",
            (_now(), row["id"]),
        )
    return AuthenticatedUser(
        id=UUID(str(row["user_id"])),
        email=str(row["email"]),
        account_type=AccountType(str(row["account_type"])),
        is_active=True,
    )


def authenticate_admin_mcp_url_token(
    mcp_token: str,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> AuthenticatedUser:
    token = mcp_token.strip()
    if credentials is not None and credentials.credentials.strip() != token:
        raise HTTPException(401, "Conflicting authentication credentials.", headers=NO_STORE)
    return _authenticate(token)


def authenticate_admin_mcp_request(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> AuthenticatedUser:
    return _authenticate(credentials.credentials.strip() if credentials else "")


@router.get("/mcp/tokens")
def list_admin_mcp_tokens(
    response: Response,
    user: AuthenticatedUser = Depends(require_admin),
) -> list[dict]:
    response.headers["Cache-Control"] = "no-store"
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM admin_mcp_tokens WHERE user_id = ? ORDER BY created_at DESC",
            (str(user.id),),
        ).fetchall()
    return [_metadata(row) for row in rows]


@router.post("/mcp/tokens", status_code=201)
def create_admin_mcp_token(
    payload: CreateAdminMcpToken,
    response: Response,
    user: AuthenticatedUser = Depends(require_admin),
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    name = payload.name.strip()
    if not name:
        raise HTTPException(422, "Connection name is required.")
    token = PREFIX + secrets.token_hex(24)
    now = datetime.now(timezone.utc)
    token_id = "amcpt-" + uuid4().hex
    with get_connection() as conn:
        conn.execute(
            """INSERT INTO admin_mcp_tokens
               (id, user_id, name, token_prefix, token_hash, created_at, expires_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                token_id,
                str(user.id),
                name,
                token[:17],
                hash_mcp_token(token),
                now.isoformat(),
                (now + timedelta(days=payload.expires_in_days)).isoformat(),
            ),
        )
        row = conn.execute(
            "SELECT * FROM admin_mcp_tokens WHERE id = ?",
            (token_id,),
        ).fetchone()
    return {**_metadata(row), "token": token}


@router.delete("/mcp/tokens/{token_id}")
def revoke_admin_mcp_token(
    token_id: str,
    response: Response,
    user: AuthenticatedUser = Depends(require_admin),
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM admin_mcp_tokens WHERE id = ? AND user_id = ?",
            (token_id, str(user.id)),
        ).fetchone()
        if row is None:
            raise HTTPException(404, "Connection not found.")
        if row["revoked_at"] is None:
            conn.execute(
                "UPDATE admin_mcp_tokens SET revoked_at = ? WHERE id = ?",
                (_now(), token_id),
            )
        row = conn.execute(
            "SELECT * FROM admin_mcp_tokens WHERE id = ?",
            (token_id,),
        ).fetchone()
    return _metadata(row)
