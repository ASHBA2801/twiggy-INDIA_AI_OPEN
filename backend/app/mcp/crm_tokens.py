"""Revocable MCP credentials for CRM Agents (`twg_cra_*`) and CRM Managers (`twg_crm_*`).

Isolated from portal JWTs, customer MCP tokens (`twg_mcp_*`), restaurant MCP tokens (`twg_rmcp_*`),
and admin MCP tokens (`twg_amcp_*`). Live `users.is_active` and `users.account_type == role_at_issue`
are re-verified on every single MCP call.
"""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, Field

from app.core.authorization import bearer_scheme, require_crm_agent, require_crm_manager
from app.core.permissions import AccountType
from app.core.security import AuthenticatedUser
from app.database.db import get_connection
from app.mcp.tokens import hash_mcp_token

AGENT_PREFIX = "twg_cra_"
MANAGER_PREFIX = "twg_crm_"
NO_STORE = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}

agent_mcp_tokens_router = APIRouter(
    prefix="/crm/agent",
    tags=["crm-agent-mcp"],
    dependencies=[Depends(require_crm_agent(allow_manager=False))],
)
manager_mcp_tokens_router = APIRouter(
    prefix="/crm/manager",
    tags=["crm-manager-mcp"],
    dependencies=[Depends(require_crm_manager())],
)


class CreateCrmMcpToken(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=80)
    expires_in_days: int = Field(default=90, ge=1, le=365)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _metadata(row) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "role_at_issue": row["role_at_issue"],
        "token_prefix": row["token_prefix"],
        "created_at": row["created_at"],
        "expires_at": row["expires_at"],
        "last_used_at": row["last_used_at"],
        "revoked_at": row["revoked_at"],
        "is_active": row["revoked_at"] is None and str(row["expires_at"]) > _now(),
    }


def _authenticate(token: str, *, expected_prefix: str, expected_role: AccountType) -> AuthenticatedUser:
    if not token.startswith(expected_prefix):
        raise HTTPException(
            401,
            "Invalid CRM MCP credential.",
            headers={**NO_STORE, "WWW-Authenticate": "Bearer"},
        )
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT t.*, u.email, u.account_type, u.is_active AS user_active
            FROM crm_mcp_tokens t
            JOIN users u ON u.id = t.user_id
            WHERE t.token_hash = ?
            """,
            (hash_mcp_token(token),),
        ).fetchone()
        if (
            row is None
            or row["revoked_at"] is not None
            or str(row["expires_at"]) <= _now()
            or not row["user_active"]
            or str(row["role_at_issue"]) != expected_role.value
            or str(row["account_type"]) != expected_role.value
        ):
            raise HTTPException(
                401,
                "Invalid or expired CRM MCP credential.",
                headers={**NO_STORE, "WWW-Authenticate": "Bearer"},
            )
        conn.execute(
            "UPDATE crm_mcp_tokens SET last_used_at = ? WHERE id = ?",
            (_now(), row["id"]),
        )
    return AuthenticatedUser(
        id=UUID(str(row["user_id"])),
        email=str(row["email"]),
        account_type=expected_role,
        is_active=True,
    )


def authenticate_crm_agent_mcp_request(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> AuthenticatedUser:
    return _authenticate(
        credentials.credentials.strip() if credentials else "",
        expected_prefix=AGENT_PREFIX,
        expected_role=AccountType.CUSTOMER_RELATIONSHIP_AGENT,
    )


def authenticate_crm_agent_mcp_url_token(
    mcp_token: str,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> AuthenticatedUser:
    token = mcp_token.strip()
    if credentials is not None and credentials.credentials.strip() != token:
        raise HTTPException(401, "Conflicting authentication credentials.", headers=NO_STORE)
    return _authenticate(
        token,
        expected_prefix=AGENT_PREFIX,
        expected_role=AccountType.CUSTOMER_RELATIONSHIP_AGENT,
    )


def authenticate_crm_manager_mcp_request(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> AuthenticatedUser:
    return _authenticate(
        credentials.credentials.strip() if credentials else "",
        expected_prefix=MANAGER_PREFIX,
        expected_role=AccountType.CUSTOMER_RELATIONSHIP_MANAGER,
    )


def authenticate_crm_manager_mcp_url_token(
    mcp_token: str,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> AuthenticatedUser:
    token = mcp_token.strip()
    if credentials is not None and credentials.credentials.strip() != token:
        raise HTTPException(401, "Conflicting authentication credentials.", headers=NO_STORE)
    return _authenticate(
        token,
        expected_prefix=MANAGER_PREFIX,
        expected_role=AccountType.CUSTOMER_RELATIONSHIP_MANAGER,
    )


def _list_tokens(user: AuthenticatedUser, expected_role: AccountType) -> list[dict]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM crm_mcp_tokens
            WHERE user_id = ? AND role_at_issue = ?
            ORDER BY created_at DESC
            """,
            (str(user.id), expected_role.value),
        ).fetchall()
    return [_metadata(r) for r in rows]


def _create_token(
    user: AuthenticatedUser,
    payload: CreateCrmMcpToken,
    *,
    prefix: str,
    expected_role: AccountType,
) -> dict:
    name = payload.name.strip()
    if not name:
        raise HTTPException(422, "Connection name is required.")
    token = prefix + secrets.token_hex(24)
    now = datetime.now(timezone.utc)
    token_id = "cmcpt-" + uuid4().hex
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO crm_mcp_tokens
                (id, user_id, role_at_issue, name, token_prefix, token_hash, created_at, expires_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                token_id,
                str(user.id),
                expected_role.value,
                name,
                token[:16],
                hash_mcp_token(token),
                now.isoformat(),
                (now + timedelta(days=payload.expires_in_days)).isoformat(),
            ),
        )
        row = conn.execute("SELECT * FROM crm_mcp_tokens WHERE id = ?", (token_id,)).fetchone()
    return {**_metadata(row), "token": token}


def _revoke_token(user: AuthenticatedUser, token_id: str, expected_role: AccountType) -> dict:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM crm_mcp_tokens WHERE id = ? AND user_id = ? AND role_at_issue = ?",
            (token_id, str(user.id), expected_role.value),
        ).fetchone()
        if row is None:
            raise HTTPException(404, "Connection not found.")
        if row["revoked_at"] is None:
            conn.execute(
                "UPDATE crm_mcp_tokens SET revoked_at = ? WHERE id = ?",
                (_now(), token_id),
            )
        row = conn.execute("SELECT * FROM crm_mcp_tokens WHERE id = ?", (token_id,)).fetchone()
    return _metadata(row)


@agent_mcp_tokens_router.get("/mcp/tokens")
def list_agent_mcp_tokens(
    response: Response,
    user: AuthenticatedUser = Depends(require_crm_agent(allow_manager=False)),
) -> list[dict]:
    response.headers["Cache-Control"] = "no-store"
    return _list_tokens(user, AccountType.CUSTOMER_RELATIONSHIP_AGENT)


@agent_mcp_tokens_router.post("/mcp/tokens", status_code=201)
def create_agent_mcp_token(
    payload: CreateCrmMcpToken,
    response: Response,
    user: AuthenticatedUser = Depends(require_crm_agent(allow_manager=False)),
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return _create_token(
        user,
        payload,
        prefix=AGENT_PREFIX,
        expected_role=AccountType.CUSTOMER_RELATIONSHIP_AGENT,
    )


@agent_mcp_tokens_router.delete("/mcp/tokens/{token_id}")
def revoke_agent_mcp_token(
    token_id: str,
    response: Response,
    user: AuthenticatedUser = Depends(require_crm_agent(allow_manager=False)),
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return _revoke_token(user, token_id, AccountType.CUSTOMER_RELATIONSHIP_AGENT)


@manager_mcp_tokens_router.get("/mcp/tokens")
def list_manager_mcp_tokens(
    response: Response,
    user: AuthenticatedUser = Depends(require_crm_manager()),
) -> list[dict]:
    response.headers["Cache-Control"] = "no-store"
    return _list_tokens(user, AccountType.CUSTOMER_RELATIONSHIP_MANAGER)


@manager_mcp_tokens_router.post("/mcp/tokens", status_code=201)
def create_manager_mcp_token(
    payload: CreateCrmMcpToken,
    response: Response,
    user: AuthenticatedUser = Depends(require_crm_manager()),
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return _create_token(
        user,
        payload,
        prefix=MANAGER_PREFIX,
        expected_role=AccountType.CUSTOMER_RELATIONSHIP_MANAGER,
    )


@manager_mcp_tokens_router.delete("/mcp/tokens/{token_id}")
def revoke_manager_mcp_token(
    token_id: str,
    response: Response,
    user: AuthenticatedUser = Depends(require_crm_manager()),
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return _revoke_token(user, token_id, AccountType.CUSTOMER_RELATIONSHIP_MANAGER)
