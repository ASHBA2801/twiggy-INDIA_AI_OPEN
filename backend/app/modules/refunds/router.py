"""FastAPI router for customer & CRM refund eligibility, requests, approvals, and retries."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict

from app.core.authorization import require_crm_agent, require_permission
from app.core.permissions import Permission
from app.core.security import AuthenticatedUser
from app.modules.refunds.schemas import (
    CreateRefundRequest,
    OrderResolutionOptionsResponse,
    RefundTransactionResponse,
)
from app.modules.refunds.service import (
    create_or_execute_refund,
    evaluate_order_resolution_eligibility,
    list_all_refunds_for_crm,
    list_refunds_for_user,
    retry_refund_transaction,
)

router = APIRouter(tags=["refunds"])


class RetryRefundBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    simulate_provider_unavailable: bool = False


@router.get(
    "/customer/orders/{order_id}/resolution-options",
    response_model=OrderResolutionOptionsResponse,
)
def api_order_resolution_options(
    order_id: str,
    issue_category: str | None = Query(default=None),
    user: AuthenticatedUser = Depends(require_permission(Permission.CUSTOMER_VIEW_ORDER_HISTORY)),
) -> OrderResolutionOptionsResponse:
    return evaluate_order_resolution_eligibility(
        order_id,
        owner_user_id=str(user.id),
        issue_category=issue_category,
    )


@router.get("/customer/refunds", response_model=list[RefundTransactionResponse])
def api_list_my_refunds(
    order_id: str | None = Query(default=None),
    user: AuthenticatedUser = Depends(require_permission(Permission.CUSTOMER_VIEW_ORDER_HISTORY)),
) -> list[RefundTransactionResponse]:
    return list_refunds_for_user(str(user.id), order_id=order_id)


@router.post(
    "/customer/refunds",
    response_model=RefundTransactionResponse,
    status_code=status.HTTP_201_CREATED,
)
def api_request_customer_refund(
    payload: CreateRefundRequest,
    user: AuthenticatedUser = Depends(require_permission(Permission.CUSTOMER_VIEW_ORDER_HISTORY)),
) -> RefundTransactionResponse:
    opts = evaluate_order_resolution_eligibility(
        payload.order_id,
        owner_user_id=str(user.id),
    )
    # Customers only auto-execute refunds on already-CANCELLED orders; discretionary cases go to human approval.
    auto_ok = (opts.order_status == "CANCELLED") and (not opts.requires_human_approval)
    return create_or_execute_refund(
        payload,
        actor_user_id=str(user.id),
        is_staff_approver=False,
        auto_approve=auto_ok,
    )


@router.get("/crm/agent/refunds", response_model=list[RefundTransactionResponse])
def api_crm_list_refunds(
    order_id: str | None = Query(default=None),
    _user: AuthenticatedUser = Depends(require_crm_agent(allow_manager=True)),
) -> list[RefundTransactionResponse]:
    return list_all_refunds_for_crm(order_id=order_id)


@router.post(
    "/crm/agent/refunds",
    response_model=RefundTransactionResponse,
    status_code=status.HTTP_201_CREATED,
)
def api_crm_issue_refund(
    payload: CreateRefundRequest,
    user: AuthenticatedUser = Depends(require_crm_agent(allow_manager=True)),
) -> RefundTransactionResponse:
    return create_or_execute_refund(
        payload,
        actor_user_id=str(user.id),
        is_staff_approver=True,
        auto_approve=True,
    )


@router.post(
    "/crm/agent/refunds/{refund_id}/retry",
    response_model=RefundTransactionResponse,
)
def api_crm_retry_refund(
    refund_id: str,
    payload: RetryRefundBody | None = None,
    user: AuthenticatedUser = Depends(require_crm_agent(allow_manager=True)),
) -> RefundTransactionResponse:
    body = payload or RetryRefundBody()
    return retry_refund_transaction(
        refund_id,
        actor_user_id=str(user.id),
        is_staff=True,
        simulate_provider_unavailable=body.simulate_provider_unavailable,
    )
