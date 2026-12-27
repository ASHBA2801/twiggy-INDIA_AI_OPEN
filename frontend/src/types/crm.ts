export type ConversationStatus =
  | "AI_ACTIVE"
  | "WAITING_AGENT"
  | "AGENT_ACTIVE"
  | "ESCALATED_MANAGER"
  | "LEGAL_ESCALATED"
  | "RESOLVED";

export type ConversationSenderType = "CUSTOMER" | "AI" | "AGENT" | "MANAGER" | "SYSTEM";
export type LegalCaseStatus =
  | "NONE"
  | "REVIEWING"
  | "LEGAL_COUNSEL_REQUESTED"
  | "LEGAL_ASSIGNED"
  | "CLOSED";
export type ConversationPriority = "LOW" | "NORMAL" | "HIGH" | "URGENT";
export type LegalCategory =
  | "FOOD_SAFETY"
  | "HARASSMENT_OR_MISCONDUCT"
  | "FRAUD_OR_THEFT"
  | "CONSUMER_DISPUTE"
  | "REGULATORY_FSSAI"
  | "OTHER";
export type LegalSeverity = "MEDIUM" | "HIGH" | "CRITICAL";
export type LegalReferralStatus =
  | "DRAFT"
  | "COUNSEL_NOTIFIED"
  | "IN_PROGRESS"
  | "RESOLVED"
  | "CLOSED";

export interface SupportConversationMessage {
  id: string;
  conversation_id: string;
  sender_type: ConversationSenderType;
  sender_user_id: string | null;
  sender_label: string;
  content: string;
  metadata: Record<string, unknown>;
  is_internal: boolean;
  created_at: string;
}

export interface SupportConversation {
  id: string;
  customer_user_id: string;
  customer_name: string;
  customer_email: string | null;
  order_id: string | null;
  order_status: string | null;
  subject: string;
  status: ConversationStatus;
  escalation_reason: string;
  ai_confusion_count: number;
  human_request_count: number;
  assigned_agent_id: string | null;
  assigned_agent_name: string | null;
  assigned_manager_id: string | null;
  assigned_manager_name: string | null;
  linked_ticket_id: string | null;
  legal_case_status: LegalCaseStatus;
  legal_notes: string;
  legal_reference_code: string;
  priority: ConversationPriority;
  message_count: number;
  last_message_preview: string;
  created_at: string;
  updated_at: string;
  escalated_at: string | null;
  resolved_at: string | null;
  messages: SupportConversationMessage[];
}

export interface CrmOrderTrackingItem {
  order_id: string;
  status: string;
  dispatch_status: string;
  waitlist_reason: string;
  customer_name: string;
  restaurant_id: string;
  restaurant_name: string;
  delivery_partner_name: string | null;
  delivery_vehicle: string | null;
  grand_total: number;
  payment_method: string;
  placed_at: string;
  updated_at: string;
  delivered_at: string | null;
  estimated_delivery_mins: number;
  is_missing_or_cancelled: boolean;
  open_ticket_count: number;
}

export interface CrmOrderTrackingDetail extends CrmOrderTrackingItem {
  customer_user_id: string;
  customer_email: string;
  customer_phone: string;
  delivery_partner_id: string | null;
  partner_current_lat: number | null;
  partner_current_lng: number | null;
  address_snapshot: Record<string, unknown>;
  items: Array<Record<string, unknown>>;
  cooking_instructions: string;
  transaction_id: string;
  invoice_number: string;
  packed_at: string | null;
  ready_at: string | null;
  picked_up_at: string | null;
  linked_tickets: Array<Record<string, unknown>>;
}

export interface CrmFormalComplaint {
  id: string;
  order_id: string | null;
  user_id: string;
  restaurant_id: string | null;
  subject: string;
  issue_category: string;
  requested_resolution: string;
  description: string;
  status: string;
  target_type: string;
  target_partner_id: string | null;
  filed_by_user_id: string | null;
  conversation_id: string | null;
  created_at: string;
  updated_at: string;
  restaurant_name: string | null;
  customer_name: string | null;
  filed_by_name: string | null;
  target_partner_name: string | null;
}

export interface CrmAgentSummary {
  id: string;
  email: string;
  full_name: string;
  phone: string;
  is_active: boolean;
  active_queries_count: number;
  resolved_queries_count: number;
  formal_complaints_filed: number;
  created_at: string;
  updated_at: string;
}

export interface CrmAgentOverview {
  assigned_active: number;
  waiting_unassigned: number;
  escalated_manager: number;
  resolved_by_me: number;
  formal_complaints_filed: number;
  missing_or_cancelled_orders: number;
}

export interface CrmManagerOverview {
  total_agents: number;
  active_agents: number;
  ai_active_chats: number;
  waiting_agent_chats: number;
  agent_active_chats: number;
  escalated_manager_chats: number;
  legal_escalated_chats: number;
  resolved_chats: number;
  open_formal_complaints: number;
  active_legal_referrals: number;
  agents: CrmAgentSummary[];
}

export interface LegalCounselOption {
  id: string;
  firm_name: string;
  specialty: string;
  categories: LegalCategory[];
  contact_email: string;
  contact_phone: string;
  jurisdiction: string;
  statutory_guidance: string;
  sla_response: string;
}

export interface LegalReferral {
  id: string;
  conversation_id: string | null;
  ticket_id: string | null;
  order_id: string | null;
  customer_user_id: string | null;
  customer_name: string | null;
  created_by_manager_id: string | null;
  created_by_manager_name: string | null;
  category: LegalCategory;
  severity: LegalSeverity;
  counsel_firm: string;
  counsel_contact: string;
  summary: string;
  evidence_notes: string;
  status: LegalReferralStatus;
  created_at: string;
  updated_at: string;
}

export interface CrmMcpToken {
  id: string;
  name: string;
  role_at_issue: "CUSTOMER_RELATIONSHIP_AGENT" | "CUSTOMER_RELATIONSHIP_MANAGER";
  token_prefix: string;
  created_at: string;
  expires_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
  is_active: boolean;
  token?: string;
}

export interface CrmGenieCard {
  type: string;
  id?: string;
  title?: string;
  subtitle?: string;
  badge?: string;
}

export interface CrmGenieOverview {
  role: "AGENT" | "MANAGER";
  genie_enabled: boolean;
  llm_status: {
    active_provider?: string;
    active_model?: string | null;
    gemini_configured?: boolean;
    openrouter_configured?: boolean;
  };
  live_snapshot: Record<string, number>;
  quick_prompts: string[];
}

export interface CrmGenieChatResponse {
  reply: string;
  tool_used: string | null;
  provider_used: string;
  model_used: string | null;
  fallback_triggered: boolean;
  cards: CrmGenieCard[];
  follow_ups: string[];
  action_performed: boolean;
}

export interface CrmRefundTransaction {
  id: string;
  order_id: string;
  ticket_id: string | null;
  user_id: string;
  refund_type: "FULL" | "PARTIAL" | "RECONCILIATION";
  amount_paise: number;
  amount_rupees: number;
  currency: string;
  destination: string;
  is_simulated: boolean;
  provider_mode: string;
  status: string;
  status_label: string;
  idempotency_key: string;
  provider_refund_id: string | null;
  failure_reason: string;
  attempt_count: number;
  created_at: string;
  updated_at: string;
}
