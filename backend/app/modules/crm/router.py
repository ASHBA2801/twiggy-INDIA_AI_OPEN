"""FastAPI routes for customer support chat, CRM Agent workflows, and CRM Manager oversight."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, status

from app.core.authorization import require_crm_agent, require_crm_manager, require_permission
from app.core.permissions import AccountType, Permission
from app.core.security import AuthenticatedUser
from app.modules.crm.schemas import (
    CreateConversationRequest,
    CreateCrmAgentRequest,
    CreateCrmAgentResponse,
    CreateLegalReferralRequest,
    CrmAgentOverviewResponse,
    CrmAgentSummary,
    CrmManagerOverviewResponse,
    CrmOrderTrackingDetail,
    CrmOrderTrackingItem,
    EscalateConversationRequest,
    LegalCounselOption,
    LegalReferralResponse,
    ReassignConversationRequest,
    RegisterFormalComplaintRequest,
    ResolveConversationRequest,
    SendConversationMessageRequest,
    SupportConversationResponse,
    UpdateCrmAgentRequest,
    UpdateLegalReferralRequest,
)
from app.modules.crm.service import (
    claim_conversation,
    create_crm_agent_account,
    create_customer_conversation,
    create_legal_referral,
    escalate_conversation_to_manager,
    get_crm_agent_overview,
    get_crm_conversation_detail,
    get_crm_manager_overview,
    get_customer_conversation,
    get_order_tracking_detail_for_crm,
    list_all_queries_for_manager,
    list_crm_agents,
    list_crm_conversations_for_agent,
    list_customer_conversations,
    list_formal_complaints_for_crm,
    list_legal_directory,
    list_legal_referrals,
    post_customer_conversation_message,
    post_staff_conversation_message,
    reassign_conversation,
    register_formal_complaint_by_agent,
    resolve_conversation,
    search_orders_for_crm,
    update_crm_agent_account,
    update_legal_referral,
)
from app.modules.support.service import SupportTicketResponse

router = APIRouter(tags=["crm"])


# ---------------------------------------------------------------------------
# Customer Support Chat ("Speak with Customer Support")
# ---------------------------------------------------------------------------

@router.get("/customer/support/conversations", response_model=list[SupportConversationResponse])
def api_list_customer_conversations(
    user: AuthenticatedUser = Depends(require_permission(Permission.CUSTOMER_VIEW_ORDER_HISTORY)),
) -> list[SupportConversationResponse]:
    return list_customer_conversations(str(user.id))


@router.post(
    "/customer/support/conversations",
    response_model=SupportConversationResponse,
    status_code=status.HTTP_201_CREATED,
)
def api_create_customer_conversation(
    payload: CreateConversationRequest,
    user: AuthenticatedUser = Depends(require_permission(Permission.CUSTOMER_VIEW_ORDER_HISTORY)),
) -> SupportConversationResponse:
    return create_customer_conversation(
        str(user.id),
        order_id=payload.order_id,
        subject=payload.subject,
        initial_message=payload.message,
    )


@router.get(
    "/customer/support/conversations/{conversation_id}",
    response_model=SupportConversationResponse,
)
def api_get_customer_conversation(
    conversation_id: str,
    user: AuthenticatedUser = Depends(require_permission(Permission.CUSTOMER_VIEW_ORDER_HISTORY)),
) -> SupportConversationResponse:
    return get_customer_conversation(str(user.id), conversation_id)


@router.post(
    "/customer/support/conversations/{conversation_id}/messages",
    response_model=SupportConversationResponse,
)
def api_post_customer_conversation_message(
    conversation_id: str,
    payload: SendConversationMessageRequest,
    user: AuthenticatedUser = Depends(require_permission(Permission.CUSTOMER_VIEW_ORDER_HISTORY)),
) -> SupportConversationResponse:
    return post_customer_conversation_message(str(user.id), conversation_id, payload.content)


# ---------------------------------------------------------------------------
# Customer Relationship Agent Portal (`/api/crm/agent/*`)
# ---------------------------------------------------------------------------

@router.get("/crm/agent/overview", response_model=CrmAgentOverviewResponse)
def api_agent_overview(
    user: AuthenticatedUser = Depends(require_crm_agent(allow_manager=True)),
) -> CrmAgentOverviewResponse:
    return get_crm_agent_overview(str(user.id))


@router.get("/crm/agent/conversations", response_model=list[SupportConversationResponse])
def api_agent_list_conversations(
    scope: str = Query(default="all"),
    status_filter: str | None = Query(default=None, alias="status"),
    q: str = Query(default="", max_length=120),
    user: AuthenticatedUser = Depends(require_crm_agent(allow_manager=True)),
) -> list[SupportConversationResponse]:
    return list_crm_conversations_for_agent(
        str(user.id), scope=scope, status_filter=status_filter, q=q
    )


@router.get(
    "/crm/agent/conversations/{conversation_id}",
    response_model=SupportConversationResponse,
)
def api_agent_get_conversation(
    conversation_id: str,
    _user: AuthenticatedUser = Depends(require_crm_agent(allow_manager=True)),
) -> SupportConversationResponse:
    return get_crm_conversation_detail(conversation_id)


@router.post(
    "/crm/agent/conversations/{conversation_id}/claim",
    response_model=SupportConversationResponse,
)
def api_agent_claim_conversation(
    conversation_id: str,
    user: AuthenticatedUser = Depends(require_crm_agent(allow_manager=True)),
) -> SupportConversationResponse:
    return claim_conversation(str(user.id), conversation_id)


@router.post(
    "/crm/agent/conversations/{conversation_id}/messages",
    response_model=SupportConversationResponse,
)
def api_agent_post_message(
    conversation_id: str,
    payload: SendConversationMessageRequest,
    user: AuthenticatedUser = Depends(require_crm_agent(allow_manager=True)),
) -> SupportConversationResponse:
    sender_type = (
        "MANAGER"
        if user.account_type == AccountType.CUSTOMER_RELATIONSHIP_MANAGER
        else "AGENT"
    )
    return post_staff_conversation_message(
        str(user.id),
        conversation_id,
        payload.content,
        sender_type=sender_type,
        is_internal=payload.is_internal,
    )


@router.post(
    "/crm/agent/conversations/{conversation_id}/escalate",
    response_model=SupportConversationResponse,
)
def api_agent_escalate_conversation(
    conversation_id: str,
    payload: EscalateConversationRequest,
    user: AuthenticatedUser = Depends(require_crm_agent(allow_manager=True)),
) -> SupportConversationResponse:
    return escalate_conversation_to_manager(
        str(user.id),
        conversation_id,
        reason=payload.reason,
        priority=payload.priority,
        flag_legal_review=payload.flag_legal_review,
    )


@router.post(
    "/crm/agent/conversations/{conversation_id}/resolve",
    response_model=SupportConversationResponse,
)
def api_agent_resolve_conversation(
    conversation_id: str,
    payload: ResolveConversationRequest,
    user: AuthenticatedUser = Depends(require_crm_agent(allow_manager=True)),
) -> SupportConversationResponse:
    sender_type = (
        "MANAGER"
        if user.account_type == AccountType.CUSTOMER_RELATIONSHIP_MANAGER
        else "AGENT"
    )
    return resolve_conversation(
        str(user.id), conversation_id, note=payload.note, sender_type=sender_type
    )


@router.get("/crm/agent/orders/track", response_model=list[CrmOrderTrackingItem])
def api_agent_search_orders(
    q: str = Query(default="", max_length=120),
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=40, ge=1, le=100),
    _user: AuthenticatedUser = Depends(require_crm_agent(allow_manager=True)),
) -> list[CrmOrderTrackingItem]:
    return search_orders_for_crm(q=q, status_filter=status_filter, limit=limit)


@router.get("/crm/agent/orders/{order_id}/track", response_model=CrmOrderTrackingDetail)
def api_agent_get_order_tracking(
    order_id: str,
    _user: AuthenticatedUser = Depends(require_crm_agent(allow_manager=True)),
) -> CrmOrderTrackingDetail:
    return get_order_tracking_detail_for_crm(order_id)


@router.get("/crm/agent/complaints")
def api_agent_list_complaints(
    q: str = Query(default="", max_length=120),
    limit: int = Query(default=50, ge=1, le=100),
    _user: AuthenticatedUser = Depends(require_crm_agent(allow_manager=True)),
) -> list[dict[str, Any]]:
    return list_formal_complaints_for_crm(q=q, limit=limit)


@router.post(
    "/crm/agent/complaints/formal",
    response_model=SupportTicketResponse,
    status_code=status.HTTP_201_CREATED,
)
def api_agent_register_formal_complaint(
    payload: RegisterFormalComplaintRequest,
    user: AuthenticatedUser = Depends(require_crm_agent(allow_manager=True)),
) -> SupportTicketResponse:
    actor_type = (
        "MANAGER"
        if user.account_type == AccountType.CUSTOMER_RELATIONSHIP_MANAGER
        else "AGENT"
    )
    return register_formal_complaint_by_agent(
        str(user.id),
        customer_user_id=payload.customer_user_id,
        conversation_id=payload.conversation_id,
        order_id=payload.order_id,
        restaurant_id=payload.restaurant_id,
        target_type=payload.target_type,
        issue_category=payload.issue_category,
        requested_resolution=payload.requested_resolution,
        subject=payload.subject,
        description=payload.description,
        actor_type=actor_type,
    )


# ---------------------------------------------------------------------------
# Customer Relationship Manager Portal (`/api/crm/manager/*`)
# ---------------------------------------------------------------------------

@router.get("/crm/manager/overview", response_model=CrmManagerOverviewResponse)
def api_manager_overview(
    _user: AuthenticatedUser = Depends(require_crm_manager()),
) -> CrmManagerOverviewResponse:
    return get_crm_manager_overview()


@router.get("/crm/manager/conversations", response_model=list[SupportConversationResponse])
def api_manager_list_conversations(
    agent_id: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    priority: str | None = Query(default=None),
    legal_case_status: str | None = Query(default=None),
    q: str = Query(default="", max_length=120),
    _user: AuthenticatedUser = Depends(require_crm_manager()),
) -> list[SupportConversationResponse]:
    return list_all_queries_for_manager(
        agent_id=agent_id,
        status_filter=status_filter,
        priority=priority,
        legal_case_status=legal_case_status,
        q=q,
    )


@router.get(
    "/crm/manager/conversations/{conversation_id}",
    response_model=SupportConversationResponse,
)
def api_manager_get_conversation(
    conversation_id: str,
    _user: AuthenticatedUser = Depends(require_crm_manager()),
) -> SupportConversationResponse:
    return get_crm_conversation_detail(conversation_id)


@router.post(
    "/crm/manager/conversations/{conversation_id}/reassign",
    response_model=SupportConversationResponse,
)
def api_manager_reassign_conversation(
    conversation_id: str,
    payload: ReassignConversationRequest,
    user: AuthenticatedUser = Depends(require_crm_manager()),
) -> SupportConversationResponse:
    return reassign_conversation(
        str(user.id),
        conversation_id,
        agent_user_id=payload.agent_user_id,
        note=payload.note,
    )


@router.post(
    "/crm/manager/conversations/{conversation_id}/messages",
    response_model=SupportConversationResponse,
)
def api_manager_post_message(
    conversation_id: str,
    payload: SendConversationMessageRequest,
    user: AuthenticatedUser = Depends(require_crm_manager()),
) -> SupportConversationResponse:
    return post_staff_conversation_message(
        str(user.id),
        conversation_id,
        payload.content,
        sender_type="MANAGER",
        is_internal=payload.is_internal,
    )


@router.post(
    "/crm/manager/conversations/{conversation_id}/resolve",
    response_model=SupportConversationResponse,
)
def api_manager_resolve_conversation(
    conversation_id: str,
    payload: ResolveConversationRequest,
    user: AuthenticatedUser = Depends(require_crm_manager()),
) -> SupportConversationResponse:
    return resolve_conversation(
        str(user.id), conversation_id, note=payload.note, sender_type="MANAGER"
    )


@router.get("/crm/manager/agents", response_model=list[CrmAgentSummary])
def api_manager_list_agents(
    _user: AuthenticatedUser = Depends(require_crm_manager()),
) -> list[CrmAgentSummary]:
    return list_crm_agents()


@router.post(
    "/crm/manager/agents",
    response_model=CreateCrmAgentResponse,
    status_code=status.HTTP_201_CREATED,
)
def api_manager_create_agent(
    payload: CreateCrmAgentRequest,
    _user: AuthenticatedUser = Depends(require_crm_manager()),
) -> CreateCrmAgentResponse:
    agent, temp_pw = create_crm_agent_account(
        full_name=payload.full_name,
        email=payload.email,
        phone=payload.phone,
        temporary_password=payload.temporary_password,
        is_active=payload.is_active,
    )
    return CreateCrmAgentResponse(agent=agent, temporary_password=temp_pw)


@router.patch("/crm/manager/agents/{agent_user_id}", response_model=CrmAgentSummary)
def api_manager_update_agent(
    agent_user_id: str,
    payload: UpdateCrmAgentRequest,
    _user: AuthenticatedUser = Depends(require_crm_manager()),
) -> CrmAgentSummary:
    return update_crm_agent_account(
        agent_user_id,
        full_name=payload.full_name,
        email=payload.email,
        phone=payload.phone,
        is_active=payload.is_active,
        temporary_password=payload.temporary_password,
    )


@router.get("/crm/manager/legal/directory", response_model=list[LegalCounselOption])
def api_manager_legal_directory(
    category: str | None = Query(default=None),
    q: str = Query(default="", max_length=120),
    _user: AuthenticatedUser = Depends(require_crm_manager()),
) -> list[LegalCounselOption]:
    return list_legal_directory(category=category, q=q)


@router.get("/crm/manager/legal/referrals", response_model=list[LegalReferralResponse])
def api_manager_list_legal_referrals(
    _user: AuthenticatedUser = Depends(require_crm_manager()),
) -> list[LegalReferralResponse]:
    return list_legal_referrals()


@router.post(
    "/crm/manager/legal/referrals",
    response_model=LegalReferralResponse,
    status_code=status.HTTP_201_CREATED,
)
def api_manager_create_legal_referral(
    payload: CreateLegalReferralRequest,
    user: AuthenticatedUser = Depends(require_crm_manager()),
) -> LegalReferralResponse:
    return create_legal_referral(
        str(user.id),
        conversation_id=payload.conversation_id,
        ticket_id=payload.ticket_id,
        order_id=payload.order_id,
        customer_user_id=payload.customer_user_id,
        category=payload.category,
        severity=payload.severity,
        counsel_firm=payload.counsel_firm,
        counsel_contact=payload.counsel_contact,
        summary=payload.summary,
        evidence_notes=payload.evidence_notes,
    )


@router.patch(
    "/crm/manager/legal/referrals/{referral_id}",
    response_model=LegalReferralResponse,
)
def api_manager_update_legal_referral(
    referral_id: str,
    payload: UpdateLegalReferralRequest,
    _user: AuthenticatedUser = Depends(require_crm_manager()),
) -> LegalReferralResponse:
    return update_legal_referral(
        referral_id,
        status_value=payload.status,
        counsel_firm=payload.counsel_firm,
        counsel_contact=payload.counsel_contact,
        evidence_notes=payload.evidence_notes,
    )
