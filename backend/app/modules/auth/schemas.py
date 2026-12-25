from __future__ import annotations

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


class DeliveryPartnerRegisterRequest(BaseModel):
    """Dedicated public registration payload for Delivery Partners."""

    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=3, max_length=255)
    phone: str = Field(min_length=7, max_length=32)
    password: str = Field(min_length=6, max_length=128)
    display_name: str = Field(default="", max_length=120)
    vehicle_label: str = Field(min_length=2, max_length=80)


class RestaurantOwnerRegisterRequest(BaseModel):
    """Dedicated public registration payload for Restaurant Owners + their restaurant."""

    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=2, max_length=120)
    email: str = Field(min_length=3, max_length=255)
    phone: str = Field(min_length=7, max_length=32)
    password: str = Field(min_length=6, max_length=128)
    restaurant_name: str = Field(min_length=2, max_length=140)
    locality: str = Field(min_length=2, max_length=120)
    cuisine_tags: list[str] = Field(default_factory=list, max_length=8)
    fssai_license: str = Field(default="", max_length=64)
    cost_for_two: int = Field(default=500, ge=100, le=10000)
    is_pure_veg: bool = False


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)


class GoogleLoginRequest(BaseModel):
    """Google Identity Services login payload. Extra fields (like account_type) are forbidden."""

    model_config = ConfigDict(extra="forbid")

    credential: str = Field(min_length=20, max_length=4096)


class GoogleExchangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=8, max_length=256)


class LogoutAllRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    keep_current: bool = False


class RestaurantMembershipSummary(BaseModel):
    restaurant_id: str
    restaurant_name: str
    role: RestaurantMembershipRole
    station_label: str = "General Kitchen"
    is_open: bool = True


class SessionInfoResponse(BaseModel):
    session_id: str
    auth_method: str
    device_label: str
    ip_address: str = ""
    created_at: str
    last_activity_at: str
    expires_at: str
    idle_expires_at: str
    expires_in_seconds: int
    idle_expires_in_seconds: int
    idle_timeout_seconds: int
    is_active: bool = True
    is_current: bool = False


class AuthProvidersResponse(BaseModel):
    password_enabled: bool = True
    google_enabled: bool
    google_client_id: str | None = None
    google_oauth_redirect_enabled: bool = False
    demo_credentials_enabled: bool = True
    session_ttl_seconds: int
    idle_timeout_seconds: int


class CurrentUserResponse(BaseModel):
    """Response for GET /api/auth/me (server-derived values only)."""

    id: str
    email: str
    full_name: str = ""
    phone: str = ""
    account_type: AccountType
    auth_provider: str = "PASSWORD"
    avatar_url: str = ""
    email_verified: bool = False
    allowed_workspaces: list[WorkspaceType]
    restaurant_memberships: list[RestaurantMembershipSummary] = []
    session: SessionInfoResponse | None = None


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    session: SessionInfoResponse | None = None
    user: CurrentUserResponse


class LogoutResponse(BaseModel):
    logged_out: bool
    session_id: str | None = None
    cleared_cache_entries: int = 0


class LogoutAllResponse(BaseModel):
    revoked_count: int
    kept_current: bool
    cleared_cache_entries: int = 0
