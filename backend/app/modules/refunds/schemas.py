from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

RefundType = Literal["FULL", "PARTIAL", "RECONCILIATION"]
RefundStatus = Literal[
    "REQUESTED",
    "PENDING_APPROVAL",
    "PROCESSING",
    "REFUNDED",
    "PROVIDER_UNAVAILABLE",
    "FAILED",
    "REJECTED",
]


class OrderResolutionOptionsResponse(BaseModel):
    order_id: str
    order_status: str
    grand_total_rupees: int
    payment_method: str
    is_simulated_payment: bool
    can_cancel: bool
    cancellation_reason: str
    can_request_replacement: bool
    can_request_return: bool
    return_note: str
    already_refunded_or_pending_paise: int
    remaining_refundable_paise: int
    proposed_refund_type: RefundType | None = None
    proposed_refund_amount_paise: int = 0
    proposed_destination: str
    requires_human_approval: bool
    eligibility_reason: str


class CreateRefundRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_id: str = Field(min_length=1, max_length=64)
    ticket_id: str | None = Field(default=None, max_length=64)
    refund_type: RefundType = "PARTIAL"
    amount_paise: int = Field(gt=0)
    destination: str = Field(default="ORIGINAL_PAYMENT_METHOD", max_length=64)
    idempotency_key: str = Field(min_length=4, max_length=120)
    reason: str = Field(default="", max_length=500)
    simulate_provider_unavailable: bool = False


class RefundTransactionResponse(BaseModel):
    id: str
    order_id: str
    ticket_id: str | None = None
    user_id: str
    payment_transaction_id: str | None = None
    refund_type: RefundType
    amount_paise: int
    amount_rupees: float
    currency: str
    destination: str
    is_simulated: bool
    provider_mode: str
    status: RefundStatus
    status_label: str
    idempotency_key: str
    requested_by_user_id: str | None = None
    approved_by_user_id: str | None = None
    provider_refund_id: str | None = None
    failure_reason: str
    attempt_count: int
    created_at: str
    updated_at: str
    completed_at: str | None = None
