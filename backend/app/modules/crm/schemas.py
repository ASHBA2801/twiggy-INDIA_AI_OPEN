"""Pydantic schemas for CRM support conversations, agent workflows, manager oversight, and legal referrals."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

ConversationStatus = Literal[
    "AI_ACTIVE",
    "WAITING_AGENT",
    "AGENT_ACTIVE",
    "ESCALATED_MANAGER",
    "LEGAL_ESCALATED",
    "RESOLVED",
]
ConversationSenderType = Literal["CUSTOMER", "AI", "AGENT", "MANAGER", "SYSTEM"]
LegalCaseStatus = Literal[
    "NONE",
    "REVIEWING",
    "LEGAL_COUNSEL_REQUESTED",
    "LEGAL_ASSIGNED",
    "CLOSED",
]
ConversationPriority = Literal["LOW", "NORMAL", "HIGH", "URGENT"]
LegalCategory = Literal[
    "FOOD_SAFETY",
    "HARASSMENT_OR_MISCONDUCT",
    "FRAUD_OR_THEFT",
    "CONSUMER_DISPUTE",
    "REGULATORY_FSSAI",
    "OTHER",
]
LegalSeverity = Literal["MEDIUM", "HIGH", "CRITICAL"]
LegalReferralStatus = Literal[
    "DRAFT",
    "COUNSEL_NOTIFIED",
    "IN_PROGRESS",
    "RESOLVED",
    "CLOSED",
]
FormalComplaintCategory = Literal[
    "RESTAURANT_BEHAVIOUR",
    "DELIVERY_PARTNER_BEHAVIOUR",
    "MISSING_ORDER",
    "CANCELLED_ORDER",
    "FOOD_QUALITY",
    "DAMAGED_PACKAGING",
    "WRONG_ORDER",
    "LATE_DELIVERY",
    "OTHER",
]
FormalComplaintResolution = Literal[
    "REFUND",
    "REPLACEMENT",
    "QUALITY_AUDIT",
    "FORMAL_WARNING",
    "LEGAL_REVIEW",
]
ComplaintTargetType = Literal["ORDER", "RESTAURANT", "DELIVERY_PARTNER"]


class SupportConversationMessageResponse(BaseModel):
    id: str
    conversation_id: str
    sender_type: ConversationSenderType
    sender_user_id: str | None = None
    sender_label: str
    content: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    is_internal: bool = False
    created_at: str


class SupportConversationResponse(BaseModel):
    id: str
    customer_user_id: str
    customer_name: str = ""
    customer_email: str | None = None
    order_id: str | None = None
    order_status: str | None = None
    subject: str
    status: ConversationStatus
    escalation_reason: str = ""
    ai_confusion_count: int = 0
    human_request_count: int = 0
    assigned_agent_id: str | None = None
    assigned_agent_name: str | None = None
    assigned_manager_id: str | None = None
    assigned_manager_name: str | None = None
    linked_ticket_id: str | None = None
    legal_case_status: LegalCaseStatus = "NONE"
    legal_notes: str = ""
    legal_reference_code: str = ""
    priority: ConversationPriority = "NORMAL"
    message_count: int = 0
    last_message_preview: str = ""
    created_at: str
    updated_at: str
    escalated_at: str | None = None
    resolved_at: str | None = None
    messages: list[SupportConversationMessageResponse] = Field(default_factory=list)


class CreateConversationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_id: str | None = Field(default=None, max_length=64)
    subject: str = Field(default="", max_length=140)
    message: str | None = Field(default=None, max_length=1200)


class SendConversationMessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1, max_length=1200)
    is_internal: StrictBool = False


class EscalateConversationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(default="Escalated by agent for manager review.", max_length=500)
    priority: ConversationPriority = "HIGH"
    flag_legal_review: StrictBool = False


class ResolveConversationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str = Field(default="", max_length=600)


class ReassignConversationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_user_id: str | None = Field(default=None, max_length=64)
    note: str = Field(default="", max_length=400)


class RegisterFormalComplaintRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_user_id: str | None = Field(default=None, max_length=64)
    conversation_id: str | None = Field(default=None, max_length=64)
    order_id: str | None = Field(default=None, max_length=64)
    restaurant_id: str | None = Field(default=None, max_length=120)
    target_type: ComplaintTargetType = "ORDER"
    issue_category: FormalComplaintCategory
    requested_resolution: FormalComplaintResolution = "FORMAL_WARNING"
    subject: str = Field(default="", max_length=140)
    description: str = Field(min_length=10, max_length=1000)


class CrmOrderTrackingItem(BaseModel):
    order_id: str
    status: str
    dispatch_status: str = ""
    waitlist_reason: str = ""
    customer_name: str = ""
    restaurant_id: str
    restaurant_name: str
    delivery_partner_name: str | None = None
    delivery_vehicle: str | None = None
    grand_total: int = 0
    payment_method: str = ""
    placed_at: str
    updated_at: str
    delivered_at: str | None = None
    estimated_delivery_mins: int = 28
    is_missing_or_cancelled: bool = False
    open_ticket_count: int = 0


class CrmOrderTrackingDetail(CrmOrderTrackingItem):
    customer_user_id: str
    customer_email: str = ""
    customer_phone: str = ""
    delivery_partner_id: str | None = None
    partner_current_lat: float | None = None
    partner_current_lng: float | None = None
    address_snapshot: dict[str, Any] = Field(default_factory=dict)
    items: list[dict[str, Any]] = Field(default_factory=list)
    cooking_instructions: str = ""
    transaction_id: str = ""
    invoice_number: str = ""
    packed_at: str | None = None
    ready_at: str | None = None
    picked_up_at: str | None = None
    linked_tickets: list[dict[str, Any]] = Field(default_factory=list)


class CrmAgentSummary(BaseModel):
    id: str
    email: str
    full_name: str
    phone: str = ""
    is_active: bool
    active_queries_count: int = 0
    resolved_queries_count: int = 0
    formal_complaints_filed: int = 0
    created_at: str
    updated_at: str


class CreateCrmAgentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=255)
    phone: str = Field(default="", max_length=32)
    temporary_password: str | None = Field(default=None, min_length=8, max_length=128)
    is_active: StrictBool = True


class CreateCrmAgentResponse(BaseModel):
    agent: CrmAgentSummary
    temporary_password: str


class UpdateCrmAgentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str | None = Field(default=None, min_length=1, max_length=120)
    email: str | None = Field(default=None, min_length=3, max_length=255)
    phone: str | None = Field(default=None, max_length=32)
    is_active: StrictBool | None = None
    temporary_password: str | None = Field(default=None, min_length=8, max_length=128)

    @model_validator(mode="after")
    def require_change(self) -> "UpdateCrmAgentRequest":
        if (
            self.full_name is None
            and self.email is None
            and self.phone is None
            and self.is_active is None
            and self.temporary_password is None
        ):
            raise ValueError("Provide at least one field to update.")
        return self


class LegalCounselOption(BaseModel):
    id: str
    firm_name: str
    specialty: str
    categories: list[LegalCategory]
    contact_email: str
    contact_phone: str
    jurisdiction: str
    statutory_guidance: str
    sla_response: str


class CreateLegalReferralRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    conversation_id: str | None = Field(default=None, max_length=64)
    ticket_id: str | None = Field(default=None, max_length=64)
    order_id: str | None = Field(default=None, max_length=64)
    customer_user_id: str | None = Field(default=None, max_length=64)
    category: LegalCategory
    severity: LegalSeverity = "HIGH"
    counsel_firm: str = Field(default="", max_length=160)
    counsel_contact: str = Field(default="", max_length=160)
    summary: str = Field(min_length=10, max_length=1000)
    evidence_notes: str = Field(default="", max_length=1200)


class UpdateLegalReferralRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: LegalReferralStatus | None = None
    counsel_firm: str | None = Field(default=None, max_length=160)
    counsel_contact: str | None = Field(default=None, max_length=160)
    evidence_notes: str | None = Field(default=None, max_length=1200)

    @model_validator(mode="after")
    def require_change(self) -> "UpdateLegalReferralRequest":
        if (
            self.status is None
            and self.counsel_firm is None
            and self.counsel_contact is None
            and self.evidence_notes is None
        ):
            raise ValueError("Provide at least one field to update.")
        return self


class LegalReferralResponse(BaseModel):
    id: str
    conversation_id: str | None = None
    ticket_id: str | None = None
    order_id: str | None = None
    customer_user_id: str | None = None
    customer_name: str | None = None
    created_by_manager_id: str | None = None
    created_by_manager_name: str | None = None
    category: LegalCategory
    severity: LegalSeverity
    counsel_firm: str = ""
    counsel_contact: str = ""
    summary: str
    evidence_notes: str = ""
    status: LegalReferralStatus
    created_at: str
    updated_at: str


class CrmAgentOverviewResponse(BaseModel):
    assigned_active: int
    waiting_unassigned: int
    escalated_manager: int
    resolved_by_me: int
    formal_complaints_filed: int
    missing_or_cancelled_orders: int


class CrmManagerOverviewResponse(BaseModel):
    total_agents: int
    active_agents: int
    ai_active_chats: int
    waiting_agent_chats: int
    agent_active_chats: int
    escalated_manager_chats: int
    legal_escalated_chats: int
    resolved_chats: int
    open_formal_complaints: int
    active_legal_referrals: int
    agents: list[CrmAgentSummary] = Field(default_factory=list)
