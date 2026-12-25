"""FastAPI router for the Razorpay Test Payments Portal."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field

from app.core.authorization import require_permission
from app.core.permissions import Permission
from app.core.security import AuthenticatedUser
from app.modules.orders.router import CustomerOrderResponse
from app.modules.payments.service import (
    create_razorpay_order,
    get_razorpay_config,
    list_user_payment_transactions,
    mark_razorpay_payment_failed,
    verify_razorpay_payment,
)

router = APIRouter(prefix="/payments/razorpay", tags=["payments-razorpay"])


class CreateRazorpayOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    address_id: str = Field(min_length=1, max_length=120)
    item_allergen_notes: dict[str, str] | None = None


class VerifyRazorpayPaymentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    razorpay_order_id: str = Field(min_length=4, max_length=120)
    razorpay_payment_id: str | None = Field(default=None, max_length=120)
    razorpay_signature: str | None = Field(default=None, max_length=256)
    instrument: str = Field(default="UPI", max_length=32)


class FailRazorpayPaymentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    razorpay_order_id: str = Field(min_length=4, max_length=120)
    reason: str = Field(default="Payment cancelled by customer", max_length=300)
    cancelled: bool = False


class VerifyRazorpayPaymentResponse(BaseModel):
    transaction: dict
    order: CustomerOrderResponse


@router.get("/config")
def razorpay_config(
    _user: AuthenticatedUser = Depends(require_permission(Permission.CUSTOMER_PLACE_ORDER)),
) -> dict:
    return get_razorpay_config()


@router.post("/create-order")
def razorpay_create_order(
    payload: CreateRazorpayOrderRequest,
    user: AuthenticatedUser = Depends(require_permission(Permission.CUSTOMER_PLACE_ORDER)),
) -> dict:
    return create_razorpay_order(
        user_id=str(user.id),
        address_id=payload.address_id,
        item_allergen_notes=payload.item_allergen_notes,
    )


@router.post("/verify", response_model=VerifyRazorpayPaymentResponse)
def razorpay_verify_payment(
    payload: VerifyRazorpayPaymentRequest,
    user: AuthenticatedUser = Depends(require_permission(Permission.CUSTOMER_PLACE_ORDER)),
) -> VerifyRazorpayPaymentResponse:
    tx, order = verify_razorpay_payment(
        user_id=str(user.id),
        razorpay_order_id=payload.razorpay_order_id,
        razorpay_payment_id=payload.razorpay_payment_id,
        razorpay_signature=payload.razorpay_signature,
        instrument=payload.instrument,
    )
    return VerifyRazorpayPaymentResponse(transaction=tx, order=order)


@router.post("/fail")
def razorpay_fail_payment(
    payload: FailRazorpayPaymentRequest,
    user: AuthenticatedUser = Depends(require_permission(Permission.CUSTOMER_PLACE_ORDER)),
) -> dict:
    return mark_razorpay_payment_failed(
        user_id=str(user.id),
        razorpay_order_id=payload.razorpay_order_id,
        reason=payload.reason,
        cancelled=payload.cancelled,
    )


@router.get("/transactions")
def razorpay_transactions(
    user: AuthenticatedUser = Depends(require_permission(Permission.CUSTOMER_VIEW_ORDER_HISTORY)),
) -> dict:
    return {"items": list_user_payment_transactions(str(user.id))}
