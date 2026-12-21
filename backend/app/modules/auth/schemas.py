from pydantic import BaseModel, ConfigDict, Field

from app.core.permissions import AccountType, RestaurantMembershipRole, WorkspaceType


class PublicRegisterRequest(BaseModel):
    """Public registration. Deliberately has NO account_type; extra fields are rejected,
    so clients cannot request RESTAURANT or DELIVERY_PARTNER."""

    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=6, max_length=128)
    full_name: str = Field(default="", max_length=120)
    phone: str = Field(default="", max_length=32)


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)


class RestaurantMembershipSummary(BaseModel):
    restaurant_id: str
    restaurant_name: str
    role: RestaurantMembershipRole
    station_label: str = "General Kitchen"
    is_open: bool = True


class CurrentUserResponse(BaseModel):
    """Response for GET /api/auth/me (server-derived values only)."""

    id: str
    email: str
    full_name: str = ""
    phone: str = ""
    account_type: AccountType
    allowed_workspaces: list[WorkspaceType]
    restaurant_memberships: list[RestaurantMembershipSummary] = []


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: CurrentUserResponse
