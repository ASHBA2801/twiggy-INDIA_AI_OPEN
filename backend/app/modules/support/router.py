from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, ConfigDict, Field

from app.core.authorization import require_permission, require_restaurant_owner
from app.core.permissions import Permission
from app.core.security import AuthenticatedUser
from app.modules.support.service import (
    SupportIssueCategory,
    SupportResolutionType,
    SupportTicketResponse,
    add_customer_ticket_message,
    create_support_ticket_for_user,
    get_support_ticket_for_user,
    list_support_tickets_for_restaurant,
    list_support_tickets_for_user,
    resolve_support_ticket_by_customer,
    update_support_ticket_for_restaurant,
)

router = APIRouter(tags=["support"])


class CreateSupportTicketRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_id: str | None = Field(default=None, max_length=64)
    issue_category: SupportIssueCategory
    requested_resolution: SupportResolutionType
    subject: str = Field(default="", max_length=120)
    description: str = Field(min_length=5, max_length=800)
    idempotency_key: str | None = Field(default=None, max_length=120)
    evidence: dict | None = None
    conversation_summary: str = Field(default="", max_length=1000)
    escalate_to_crm: bool = False


class AddTicketMessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=2, max_length=600)


class ResolveTicketRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str = Field(default="", max_length=500)


class OwnerUpdateSupportTicketRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["IN_REVIEW", "RESOLVED"]
    resolution_note: str = Field(default="", max_length=500)


# ---------------------------------------------------------------------------
# Customer Support & Service Request Tracking Endpoints
# ---------------------------------------------------------------------------

@router.get("/customer/support/tickets", response_model=list[SupportTicketResponse])
def list_my_support_tickets(
    order_id: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    user: AuthenticatedUser = Depends(
        require_permission(Permission.CUSTOMER_VIEW_ORDER_HISTORY)
    ),
) -> list[SupportTicketResponse]:
    return list_support_tickets_for_user(
        str(user.id),
        order_id=order_id,
        status_filter=status_filter,
    )


@router.post(
    "/customer/support/tickets",
    response_model=SupportTicketResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_my_support_ticket(
    payload: CreateSupportTicketRequest,
    user: AuthenticatedUser = Depends(
        require_permission(Permission.CUSTOMER_VIEW_ORDER_HISTORY)
    ),
) -> SupportTicketResponse:
    return create_support_ticket_for_user(
        str(user.id),
        order_id=payload.order_id,
        issue_category=payload.issue_category,
        requested_resolution=payload.requested_resolution,
        subject=payload.subject,
        description=payload.description,
        idempotency_key=payload.idempotency_key,
        evidence=payload.evidence,
        conversation_summary=payload.conversation_summary,
        escalate_to_crm=payload.escalate_to_crm,
    )


@router.get(
    "/customer/support/tickets/{ticket_id}",
    response_model=SupportTicketResponse,
)
def get_my_support_ticket(
    ticket_id: str,
    user: AuthenticatedUser = Depends(
        require_permission(Permission.CUSTOMER_VIEW_ORDER_HISTORY)
    ),
) -> SupportTicketResponse:
    return get_support_ticket_for_user(str(user.id), ticket_id)


@router.post(
    "/customer/support/tickets/{ticket_id}/messages",
    response_model=SupportTicketResponse,
)
def post_my_support_ticket_message(
    ticket_id: str,
    payload: AddTicketMessageRequest,
    user: AuthenticatedUser = Depends(
        require_permission(Permission.CUSTOMER_VIEW_ORDER_HISTORY)
    ),
) -> SupportTicketResponse:
    return add_customer_ticket_message(str(user.id), ticket_id, payload.message)


@router.post(
    "/customer/support/tickets/{ticket_id}/resolve",
    response_model=SupportTicketResponse,
)
def resolve_my_support_ticket(
    ticket_id: str,
    payload: ResolveTicketRequest | None = None,
    user: AuthenticatedUser = Depends(
        require_permission(Permission.CUSTOMER_VIEW_ORDER_HISTORY)
    ),
) -> SupportTicketResponse:
    note = payload.note if payload is not None else ""
    return resolve_support_ticket_by_customer(str(user.id), ticket_id, note)


# ---------------------------------------------------------------------------
# Restaurant Owner Operational Support Ticket Endpoints
# ---------------------------------------------------------------------------

@router.get(
    "/restaurant/{restaurant_id}/owner/support-tickets",
    response_model=list[SupportTicketResponse],
)
def owner_list_support_tickets(
    restaurant_id: str,
    _user: AuthenticatedUser = Depends(require_restaurant_owner()),
) -> list[SupportTicketResponse]:
    return list_support_tickets_for_restaurant(restaurant_id)


@router.patch(
    "/restaurant/{restaurant_id}/owner/support-tickets/{ticket_id}",
    response_model=SupportTicketResponse,
)
def owner_update_support_ticket(
    restaurant_id: str,
    ticket_id: str,
    payload: OwnerUpdateSupportTicketRequest,
    _user: AuthenticatedUser = Depends(require_restaurant_owner()),
) -> SupportTicketResponse:
    return update_support_ticket_for_restaurant(
        restaurant_id,
        ticket_id,
        new_status=payload.status,
        resolution_note=payload.resolution_note,
    )
