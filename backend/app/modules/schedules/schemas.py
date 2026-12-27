from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ScheduleKind = Literal["ONE_TIME", "DAILY", "WEEKDAYS", "WEEKENDS", "WEEKLY"]
ScheduleStatus = Literal["ACTIVE", "PAUSED", "CANCELLED", "EXPIRED"]
TimeSemantics = Literal["PLACEMENT", "DELIVERY"]
ExecutionMode = Literal["CART_APPROVAL", "UNATTENDED_AUTO"]
RunStatus = Literal[
    "RUNNING",
    "ORDERED",
    "AWAITING_APPROVAL",
    "CHECKOUT_REQUIRED",
    "PAUSED_CONDITION",
    "SKIPPED",
    "RETRYING",
    "FAILED",
]

ELIGIBLE_UNATTENDED_METHODS = frozenset(
    {"SIMULATED_AUTOPAY", "UPI_AUTOPAY_SIMULATED", "COD"}
)
INTERACTIVE_PAYMENT_METHODS = frozenset({"RAZORPAY", "RAZORPAY_UPI", "RAZORPAY_CARD", "CARD", "UPI"})


class ScheduleItemInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    menu_item_id: str = Field(min_length=1, max_length=120)
    quantity: int = Field(default=1, ge=1, le=20)
    allergen_note: str = Field(default="", max_length=300)


class ScheduleDietaryConstraints(BaseModel):
    model_config = ConfigDict(extra="forbid")

    veg_only: bool = False
    exclude_allergens: list[str] = Field(default_factory=list)
    min_protein_g: int | None = Field(default=None, ge=0, le=200)
    max_calories: int | None = Field(default=None, ge=0, le=4000)


class MealSchedulePreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(default="Scheduled Meal", min_length=1, max_length=120)
    restaurant_id: str = Field(min_length=1, max_length=120)
    items: list[ScheduleItemInput] = Field(min_length=1, max_length=20)
    address_id: str = Field(min_length=1, max_length=120)
    schedule_kind: ScheduleKind = "WEEKDAYS"
    days_of_week: list[int] = Field(default_factory=list, max_length=7)
    time_of_day: str = Field(default="08:00", pattern=r"^\d{2}:\d{2}$")
    time_semantics: TimeSemantics = "DELIVERY"
    timezone: str = Field(default="Asia/Kolkata", min_length=1, max_length=64)
    execution_mode: ExecutionMode = "CART_APPROVAL"
    spending_limit_rupees: int = Field(default=250, gt=0, le=10000)
    permitted_substitutions: list[str] = Field(default_factory=list, max_length=20)
    expires_at: str | None = Field(default=None, max_length=64)
    payment_method: str = Field(default="UPI_AUTOPAY_SIMULATED", min_length=1, max_length=40)
    dietary_constraints: ScheduleDietaryConstraints = Field(default_factory=ScheduleDietaryConstraints)
    coupon_code: str | None = Field(default=None, max_length=32)


class MealScheduleCreateRequest(MealSchedulePreviewRequest):
    confirmed: bool = False


class MealScheduleUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=120)
    items: list[ScheduleItemInput] | None = Field(default=None, min_length=1, max_length=20)
    address_id: str | None = Field(default=None, min_length=1, max_length=120)
    schedule_kind: ScheduleKind | None = None
    days_of_week: list[int] | None = Field(default=None, max_length=7)
    time_of_day: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    time_semantics: TimeSemantics | None = None
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    execution_mode: ExecutionMode | None = None
    spending_limit_rupees: int | None = Field(default=None, gt=0, le=10000)
    permitted_substitutions: list[str] | None = Field(default=None, max_length=20)
    expires_at: str | None = Field(default=None, max_length=64)
    payment_method: str | None = Field(default=None, min_length=1, max_length=40)
    dietary_constraints: ScheduleDietaryConstraints | None = None


class MealScheduleTriggerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    occurrence_key: str | None = Field(default=None, max_length=64)
    ignore_skip: bool = False


class SchedulePreviewDish(BaseModel):
    menu_item_id: str
    name: str
    quantity: int
    unit_price: int
    line_total: int
    is_veg: bool
    protein_g: int
    calories: int
    is_available: bool
    ingredient_data_complete: bool
    matched_allergens: list[str] = Field(default_factory=list)
    safety_warnings: list[str] = Field(default_factory=list)


class MealSchedulePreviewResponse(BaseModel):
    title: str
    restaurant_id: str
    restaurant_name: str
    restaurant_is_open: bool
    items: list[SchedulePreviewDish]
    substitutions: list[str] = Field(default_factory=list)
    address_id: str
    address_summary: str
    schedule_kind: ScheduleKind
    days_of_week: list[int]
    time_of_day: str
    time_semantics: TimeSemantics
    timezone: str
    estimated_delivery_mins: int
    next_run_at: str
    next_target_time: str
    execution_mode: ExecutionMode
    spending_limit_rupees: int
    expires_at: str | None = None
    payment_method: str
    payment_requires_interaction: bool
    is_simulated_payment: bool
    bill: dict[str, int]
    safety_warnings: list[str] = Field(default_factory=list)
    blocking_issues: list[str] = Field(default_factory=list)
    can_activate: bool
    requires_explicit_confirmation: bool = True


class MealScheduleResponse(BaseModel):
    id: str
    user_id: str
    title: str
    status: ScheduleStatus
    restaurant_id: str
    restaurant_name: str = ""
    items: list[dict[str, Any]]
    address_id: str
    address_summary: str = ""
    schedule_kind: ScheduleKind
    days_of_week: list[int]
    time_of_day: str
    time_semantics: TimeSemantics
    timezone: str
    next_run_at: str | None = None
    skip_next_occurrence: bool
    execution_mode: ExecutionMode
    spending_limit_rupees: int
    permitted_substitutions: list[str]
    expires_at: str | None = None
    payment_method: str
    dietary_constraints: dict[str, Any]
    confirmed_at: str
    created_at: str
    updated_at: str
    last_run: dict[str, Any] | None = None


class MealScheduleRunResponse(BaseModel):
    id: str
    schedule_id: str
    occurrence_key: str
    scheduled_for: str
    timezone: str = "Asia/Kolkata"
    status: RunStatus
    attempt_count: int
    max_attempts: int
    next_retry_at: str | None = None
    order_id: str | None = None
    pending_action_id: str | None = None
    reason: str
    snapshot: dict[str, Any]
    started_at: str
    completed_at: str | None = None
    created_at: str
    updated_at: str


class ScheduleChangeItem(BaseModel):
    code: str
    severity: Literal["INFO", "WARNING", "BLOCKING"]
    message: str


class ScheduleRunReviewResponse(BaseModel):
    run_id: str
    schedule_id: str
    occurrence_key: str
    scheduled_for: str
    timezone: str = "Asia/Kolkata"
    status: RunStatus
    reason: str
    restaurant_id: str
    restaurant_name: str
    restaurant_is_open: bool
    changes: list[ScheduleChangeItem] = Field(default_factory=list)
    original_items: list[dict[str, Any]] = Field(default_factory=list)
    revised_items: list[SchedulePreviewDish] = Field(default_factory=list)
    bill: dict[str, int]
    spending_limit_rupees: int
    exceeds_spending_limit: bool
    can_approve_one_time: bool
    blocking_issues: list[str] = Field(default_factory=list)
    safety_warnings: list[str] = Field(default_factory=list)
    revision_token: str
    one_time_notice: str = (
        "One-time approval applies only to this occurrence and does not change "
        "future schedule permissions, items, or spending limit."
    )


class ScheduleRunApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision_token: str = Field(min_length=8, max_length=128)
    items: list[ScheduleItemInput] | None = Field(default=None, min_length=1, max_length=20)
    acknowledge_one_time: bool = True
