"""Explicit platform admin request and response models."""

from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

from app.core.permissions import AccountType, RestaurantMembershipRole
from app.modules.support.service import SupportIssueCategory, SupportResolutionType, SupportTicketStatus

Item = TypeVar("Item")


class AdminAccess(BaseModel):
    is_admin: bool


class AdminPage(BaseModel, Generic[Item]):
    items: list[Item]
    total: int
    page: int
    page_size: int


class AdminUser(BaseModel):
    id: str
    email: str
    full_name: str
    phone: str = ""
    account_type: AccountType
    is_active: bool
    is_admin: bool
    created_at: str
    updated_at: str


class CreateAdminUser(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(min_length=3, max_length=255)
    full_name: str = Field(min_length=1, max_length=120)
    phone: str = Field(default="", max_length=32)
    account_type: AccountType = AccountType.CUSTOMER
    temporary_password: str | None = Field(default=None, min_length=8, max_length=128)
    is_active: StrictBool = True
    restaurant_id: str | None = Field(default=None, max_length=120)
    membership_role: RestaurantMembershipRole = RestaurantMembershipRole.OWNER
    station_label: str = Field(default="", max_length=80)
    vehicle_label: str = Field(default="", max_length=80)


class CreateAdminUserResponse(BaseModel):
    user: AdminUser
    temporary_password: str


class UpdateAdminUser(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_active: StrictBool | None = None
    full_name: str | None = Field(default=None, min_length=1, max_length=120)
    email: str | None = Field(default=None, min_length=3, max_length=255)
    phone: str | None = Field(default=None, max_length=32)
    temporary_password: str | None = Field(default=None, min_length=8, max_length=128)

    @model_validator(mode="after")
    def require_at_least_one_field(self) -> "UpdateAdminUser":
        if (
            self.is_active is None
            and self.full_name is None
            and self.email is None
            and self.phone is None
            and self.temporary_password is None
        ):
            raise ValueError("Provide at least one field to update.")
        return self


class DeleteAdminUserResponse(BaseModel):
    deleted: bool = True
    id: str


DeliveryPartnerAvailability = Literal["AVAILABLE", "BUSY", "NOT_AVAILABLE"]


class AdminDeliveryPartner(BaseModel):
    partner_id: str
    user_id: str
    display_name: str
    full_name: str
    email: str
    phone: str = ""
    vehicle_label: str
    rating: float
    rating_count: int
    availability_status: DeliveryPartnerAvailability
    is_active: bool
    is_admin: bool
    active_orders_count: int
    completed_deliveries_count: int
    total_payout_earned: int
    total_tips_earned: int
    location_updated_at: str | None = None
    created_at: str
    updated_at: str


class CreateAdminDeliveryPartner(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=1, max_length=120)
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=255)
    phone: str = Field(default="", max_length=32)
    vehicle_label: str = Field(default="Two-Wheeler", min_length=1, max_length=80)
    availability_status: Literal["AVAILABLE", "NOT_AVAILABLE"] = "NOT_AVAILABLE"
    is_active: StrictBool = True
    temporary_password: str | None = Field(default=None, min_length=8, max_length=128)


class CreateAdminDeliveryPartnerResponse(BaseModel):
    partner: AdminDeliveryPartner
    temporary_password: str


class UpdateAdminDeliveryPartner(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(default=None, min_length=1, max_length=120)
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    email: str | None = Field(default=None, min_length=3, max_length=255)
    phone: str | None = Field(default=None, max_length=32)
    vehicle_label: str | None = Field(default=None, min_length=1, max_length=80)
    availability_status: Literal["AVAILABLE", "NOT_AVAILABLE"] | None = None
    is_active: StrictBool | None = None
    temporary_password: str | None = Field(default=None, min_length=8, max_length=128)

    @model_validator(mode="after")
    def require_at_least_one_field(self) -> "UpdateAdminDeliveryPartner":
        if (
            self.full_name is None
            and self.display_name is None
            and self.email is None
            and self.phone is None
            and self.vehicle_label is None
            and self.availability_status is None
            and self.is_active is None
            and self.temporary_password is None
        ):
            raise ValueError("Provide at least one field to update.")
        return self


class DeleteAdminDeliveryPartnerResponse(BaseModel):
    deleted: bool = True
    partner_id: str
    user_id: str


class AdminRestaurant(BaseModel):
    id: str
    name: str
    slug: str
    locality: str
    cuisine_tags: list[str]
    rating: float
    rating_count: int
    delivery_time_mins: int
    cost_for_two: int
    is_pure_veg: bool
    fssai_license: str
    offer_text: str
    is_open: bool
    commission_rate_pct: int
    prep_sla_mins: int
    users_count: int
    owners_count: int
    handlers_count: int


class AdminRestaurantUser(AdminUser):
    membership_id: str
    restaurant_id: str
    membership_role: RestaurantMembershipRole
    station_label: str
    membership_is_active: bool


class CreateAdminRestaurantWithOwner(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=120)
    locality: str = Field(min_length=2, max_length=120)
    cuisine_tags: list[str] = Field(default_factory=lambda: ["Indian"])
    cost_for_two: int = Field(default=450, ge=100, le=10000)
    delivery_time_mins: int = Field(default=30, ge=10, le=120)
    is_pure_veg: StrictBool = False
    fssai_license: str = Field(default="", max_length=32)
    offer_text: str = Field(default="", max_length=120)
    commission_rate_pct: int = Field(default=12, ge=0, le=50)
    prep_sla_mins: int = Field(default=20, ge=5, le=90)
    is_open: StrictBool = True

    owner_full_name: str = Field(min_length=1, max_length=120)
    owner_email: str = Field(min_length=3, max_length=255)
    owner_phone: str = Field(default="", max_length=32)
    temporary_password: str | None = Field(default=None, min_length=8, max_length=128)


class CreateAdminRestaurantWithOwnerResponse(BaseModel):
    restaurant: AdminRestaurant
    owner: AdminRestaurantUser
    temporary_password: str


class AdminReview(BaseModel):
    id: str
    restaurant_id: str
    restaurant_name: str
    order_id: str | None
    user_id: str | None
    menu_item_id: str | None
    customer_name: str
    rating: int
    dish_highlight: str
    comment: str
    created_at: str


class AdminComplaint(BaseModel):
    id: str
    user_id: str
    order_id: str | None
    restaurant_id: str | None
    restaurant_name: str | None
    subject: str
    issue_category: SupportIssueCategory
    requested_resolution: SupportResolutionType
    status: SupportTicketStatus
    created_at: str
    updated_at: str


class UpdateAdminComplaint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["IN_REVIEW", "RESOLVED"]
    resolution_note: str = Field(default="", max_length=500)


class AdminHealth(BaseModel):
    status: Literal["ok", "degraded"]
    database: Literal["ok", "unavailable"]
    uptime_seconds: int
    users_total: int | None = None
    users_active: int | None = None
    sessions_active: int | None = None
    restaurants_total: int | None = None
    delivery_partners_total: int | None = None
    delivery_partners_available: int | None = None
    orders_total: int | None = None
    reviews_total: int | None = None
    complaints_open: int | None = None
    complaints_in_review: int | None = None
    complaints_resolved: int | None = None
