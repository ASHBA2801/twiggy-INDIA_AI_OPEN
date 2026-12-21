"""Authentication primitives only (identity). Authorization lives in authorization.py.

Production authentication is a FUTURE phase. `verify_access_token` fails closed.
"""

from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.core.permissions import AccountType


class AuthenticatedUser(BaseModel):
    """Server-established identity. Account type must come from the database."""

    model_config = ConfigDict(frozen=True)

    id: UUID
    email: str
    account_type: AccountType
    is_active: bool = True


def extract_bearer_token(authorization_header: str | None) -> str | None:
    if not authorization_header:
        return None
    scheme, _, token = authorization_header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return None
    return token.strip()


def verify_access_token(token: str) -> AuthenticatedUser:
    raise NotImplementedError("Token verification is not implemented in the initial scaffolding phase.")
