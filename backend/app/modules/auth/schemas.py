from pydantic import BaseModel, ConfigDict

from app.core.permissions import AccountType, WorkspaceType


class PublicRegisterRequest(BaseModel):
    """Public registration. Deliberately has NO account_type; extra fields are rejected,
    so clients cannot request RESTAURANT or DELIVERY_PARTNER."""

    model_config = ConfigDict(extra="forbid")

    email: str
    password: str


class CurrentUserResponse(BaseModel):
    """Planned response for GET /api/auth/me (server-derived values only)."""

    id: str
    email: str
    account_type: AccountType
    allowed_workspaces: list[WorkspaceType]
