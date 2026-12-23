"""Explicit platform admin request and response models."""

from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field, StrictBool

from app.core.permissions import AccountType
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
    account_type: AccountType
    is_active: bool
    is_admin: bool
    created_at: str
    updated_at: str


class UpdateAdminUser(BaseModel):
    model_config = ConfigDict(extra="forbid")

    is_active: StrictBool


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
    orders_total: int | None = None
    reviews_total: int | None = None
    complaints_open: int | None = None
    complaints_in_review: int | None = None
    complaints_resolved: int | None = None
