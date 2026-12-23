"""Restaurant-only, revocable MCP credentials and portal management."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import secrets
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, Field

from app.core.authorization import bearer_scheme, require_restaurant_membership
from app.core.permissions import AccountType, RestaurantMembershipRole
from app.core.security import AuthenticatedUser
from app.database.db import get_connection
from app.mcp.tokens import hash_mcp_token

PREFIX = "twg_rmcp_"
NO_STORE = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
router = APIRouter()

@dataclass(frozen=True)
class RestaurantMcpPrincipal:
    user: AuthenticatedUser
    restaurant_id: str
    role: RestaurantMembershipRole

class CreateRestaurantToken(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=80)
    expires_in_days: int = Field(default=90, ge=1, le=365)

def _now():
    return datetime.now(timezone.utc).isoformat()

def _metadata(row):
    return {k: row[k] for k in ("id", "name", "membership_role", "token_prefix", "created_at", "expires_at", "last_used_at", "revoked_at")} | {"is_active": row["revoked_at"] is None and str(row["expires_at"]) > _now()}

def _authenticate(token: str) -> RestaurantMcpPrincipal:
    if not token.startswith(PREFIX):
        raise HTTPException(401, "Invalid restaurant MCP credential.", headers={**NO_STORE, "WWW-Authenticate": "Bearer"})
    with get_connection() as conn:
        row = conn.execute("""SELECT t.*, u.email, u.account_type, u.is_active AS user_active,
            m.membership_role AS current_role, m.is_active AS membership_active
            FROM restaurant_mcp_tokens t JOIN users u ON u.id=t.user_id
            LEFT JOIN restaurant_memberships m ON m.user_id=t.user_id AND m.restaurant_id=t.restaurant_id
            WHERE t.token_hash=?""", (hash_mcp_token(token),)).fetchone()
        if (row is None or row["revoked_at"] is not None or str(row["expires_at"]) <= _now()
            or not row["user_active"] or row["account_type"] != "RESTAURANT"
            or not row["membership_active"] or row["current_role"] != row["membership_role"]
            or row["current_role"] not in ("OWNER", "HANDLER")):
            raise HTTPException(401, "Invalid or expired restaurant MCP credential.", headers={**NO_STORE, "WWW-Authenticate": "Bearer"})
        conn.execute("UPDATE restaurant_mcp_tokens SET last_used_at=? WHERE id=?", (_now(), row["id"]))
    return RestaurantMcpPrincipal(AuthenticatedUser(id=UUID(str(row["user_id"])), email=row["email"], account_type=AccountType.RESTAURANT), str(row["restaurant_id"]), RestaurantMembershipRole(row["current_role"]))

def authenticate_restaurant_mcp_url_token(mcp_token: str, credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme)) -> RestaurantMcpPrincipal:
    token = mcp_token.strip()
    if credentials is not None and credentials.credentials.strip() != token:
        raise HTTPException(401, "Conflicting authentication credentials.", headers=NO_STORE)
    return _authenticate(token)

def authenticate_restaurant_mcp_request(credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme)) -> RestaurantMcpPrincipal:
    return _authenticate(credentials.credentials.strip() if credentials else "")

@router.get("/{restaurant_id}/mcp/tokens")
def list_tokens(restaurant_id: str, response: Response, user: AuthenticatedUser = Depends(require_restaurant_membership())):
    response.headers["Cache-Control"] = "no-store"
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM restaurant_mcp_tokens WHERE user_id=? AND restaurant_id=? ORDER BY created_at DESC", (str(user.id), restaurant_id)).fetchall()
    return [_metadata(row) for row in rows]

@router.post("/{restaurant_id}/mcp/tokens", status_code=201)
def create_token(restaurant_id: str, payload: CreateRestaurantToken, request: Request, response: Response, user: AuthenticatedUser = Depends(require_restaurant_membership())):
    response.headers["Cache-Control"] = "no-store"
    name = payload.name.strip()
    if not name:
        raise HTTPException(422, "Connection name is required.")
    role = request.state.restaurant_membership_role
    role = role.value if hasattr(role, "value") else str(role)
    token = PREFIX + secrets.token_hex(24)
    now = datetime.now(timezone.utc)
    token_id = "rmcpt-" + uuid4().hex
    with get_connection() as conn:
        conn.execute("""INSERT INTO restaurant_mcp_tokens (id,user_id,restaurant_id,membership_role,name,token_prefix,token_hash,created_at,expires_at)
            VALUES (?,?,?,?,?,?,?,?,?)""", (token_id,str(user.id),restaurant_id,role,name,token[:17],hash_mcp_token(token),now.isoformat(),(now+timedelta(days=payload.expires_in_days)).isoformat()))
        row = conn.execute("SELECT * FROM restaurant_mcp_tokens WHERE id=?", (token_id,)).fetchone()
    return {**_metadata(row), "token": token}

@router.delete("/{restaurant_id}/mcp/tokens/{token_id}")
def revoke_token(restaurant_id: str, token_id: str, response: Response, user: AuthenticatedUser = Depends(require_restaurant_membership())):
    response.headers["Cache-Control"] = "no-store"
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM restaurant_mcp_tokens WHERE id=? AND user_id=? AND restaurant_id=?", (token_id,str(user.id),restaurant_id)).fetchone()
        if row is None:
            raise HTTPException(404, "Connection not found.")
        if row["revoked_at"] is None:
            conn.execute("UPDATE restaurant_mcp_tokens SET revoked_at=? WHERE id=?", (_now(), token_id))
        row = conn.execute("SELECT * FROM restaurant_mcp_tokens WHERE id=?", (token_id,)).fetchone()
    return _metadata(row)
