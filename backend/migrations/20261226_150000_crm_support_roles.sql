-- CRM Support Roles: Customer Relationship Agent & Manager, AI-first Support Conversations,
-- Formal Complaints against Restaurants/Delivery Partners, Legal Referrals, and CRM MCP Tokens.

ALTER TABLE users DROP CONSTRAINT IF EXISTS users_account_type_check;
ALTER TABLE users ADD CONSTRAINT users_account_type_check
    CHECK (account_type IN (
        'CUSTOMER',
        'RESTAURANT',
        'DELIVERY_PARTNER',
        'CUSTOMER_RELATIONSHIP_AGENT',
        'CUSTOMER_RELATIONSHIP_MANAGER'
    ));

ALTER TABLE order_support_tickets DROP CONSTRAINT IF EXISTS order_support_tickets_issue_category_check;
ALTER TABLE order_support_tickets ADD CONSTRAINT order_support_tickets_issue_category_check
    CHECK (issue_category IN (
        'FOOD_QUALITY',
        'MISSING_ITEM',
        'MISSING_ORDER',
        'CANCELLED_ORDER',
        'DAMAGED_PACKAGING',
        'WRONG_ORDER',
        'LATE_DELIVERY',
        'RESTAURANT_BEHAVIOUR',
        'DELIVERY_PARTNER_BEHAVIOUR',
        'OTHER'
    ));

ALTER TABLE order_support_tickets DROP CONSTRAINT IF EXISTS order_support_tickets_requested_resolution_check;
ALTER TABLE order_support_tickets ADD CONSTRAINT order_support_tickets_requested_resolution_check
    CHECK (requested_resolution IN (
        'REFUND',
        'REPLACEMENT',
        'QUALITY_AUDIT',
        'FORMAL_WARNING',
        'LEGAL_REVIEW'
    ));

ALTER TABLE order_support_tickets ADD COLUMN IF NOT EXISTS filed_by_user_id TEXT REFERENCES users(id) ON DELETE SET NULL;
ALTER TABLE order_support_tickets ADD COLUMN IF NOT EXISTS target_type TEXT NOT NULL DEFAULT 'ORDER';
ALTER TABLE order_support_tickets ADD COLUMN IF NOT EXISTS target_partner_id TEXT REFERENCES delivery_partner_directory(id) ON DELETE SET NULL;
ALTER TABLE order_support_tickets ADD COLUMN IF NOT EXISTS assigned_agent_id TEXT REFERENCES users(id) ON DELETE SET NULL;
ALTER TABLE order_support_tickets ADD COLUMN IF NOT EXISTS conversation_id TEXT;

ALTER TABLE support_ticket_events DROP CONSTRAINT IF EXISTS support_ticket_events_actor_type_check;
ALTER TABLE support_ticket_events ADD CONSTRAINT support_ticket_events_actor_type_check
    CHECK (actor_type IN ('CUSTOMER', 'RESTAURANT', 'SYSTEM', 'AGENT', 'MANAGER'));

CREATE TABLE IF NOT EXISTS support_conversations (
    id TEXT PRIMARY KEY,
    customer_user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    order_id TEXT REFERENCES orders(id) ON DELETE SET NULL,
    subject TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'AI_ACTIVE' CHECK (status IN (
        'AI_ACTIVE',
        'WAITING_AGENT',
        'AGENT_ACTIVE',
        'ESCALATED_MANAGER',
        'LEGAL_ESCALATED',
        'RESOLVED'
    )),
    escalation_reason TEXT NOT NULL DEFAULT '',
    ai_confusion_count INTEGER NOT NULL DEFAULT 0,
    human_request_count INTEGER NOT NULL DEFAULT 0,
    assigned_agent_id TEXT REFERENCES users(id) ON DELETE SET NULL,
    assigned_manager_id TEXT REFERENCES users(id) ON DELETE SET NULL,
    linked_ticket_id TEXT REFERENCES order_support_tickets(id) ON DELETE SET NULL,
    legal_case_status TEXT NOT NULL DEFAULT 'NONE' CHECK (legal_case_status IN (
        'NONE',
        'REVIEWING',
        'LEGAL_COUNSEL_REQUESTED',
        'LEGAL_ASSIGNED',
        'CLOSED'
    )),
    legal_notes TEXT NOT NULL DEFAULT '',
    legal_reference_code TEXT NOT NULL DEFAULT '',
    priority TEXT NOT NULL DEFAULT 'NORMAL' CHECK (priority IN ('LOW', 'NORMAL', 'HIGH', 'URGENT')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    escalated_at TEXT,
    resolved_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_support_conversations_customer ON support_conversations(customer_user_id);
CREATE INDEX IF NOT EXISTS idx_support_conversations_agent ON support_conversations(assigned_agent_id);
CREATE INDEX IF NOT EXISTS idx_support_conversations_status ON support_conversations(status);

CREATE TABLE IF NOT EXISTS support_conversation_messages (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES support_conversations(id) ON DELETE CASCADE,
    sender_type TEXT NOT NULL CHECK (sender_type IN ('CUSTOMER', 'AI', 'AGENT', 'MANAGER', 'SYSTEM')),
    sender_user_id TEXT REFERENCES users(id) ON DELETE SET NULL,
    sender_label TEXT NOT NULL DEFAULT '',
    content TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    is_internal INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_support_conv_messages_conv ON support_conversation_messages(conversation_id);

CREATE TABLE IF NOT EXISTS crm_legal_referrals (
    id TEXT PRIMARY KEY,
    conversation_id TEXT REFERENCES support_conversations(id) ON DELETE SET NULL,
    ticket_id TEXT REFERENCES order_support_tickets(id) ON DELETE SET NULL,
    order_id TEXT REFERENCES orders(id) ON DELETE SET NULL,
    customer_user_id TEXT REFERENCES users(id) ON DELETE SET NULL,
    created_by_manager_id TEXT REFERENCES users(id) ON DELETE SET NULL,
    category TEXT NOT NULL CHECK (category IN (
        'FOOD_SAFETY',
        'HARASSMENT_OR_MISCONDUCT',
        'FRAUD_OR_THEFT',
        'CONSUMER_DISPUTE',
        'REGULATORY_FSSAI',
        'OTHER'
    )),
    severity TEXT NOT NULL DEFAULT 'HIGH' CHECK (severity IN ('MEDIUM', 'HIGH', 'CRITICAL')),
    counsel_firm TEXT NOT NULL DEFAULT '',
    counsel_contact TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL,
    evidence_notes TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'DRAFT' CHECK (status IN (
        'DRAFT',
        'COUNSEL_NOTIFIED',
        'IN_PROGRESS',
        'RESOLVED',
        'CLOSED'
    )),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_crm_legal_referrals_status ON crm_legal_referrals(status);
CREATE INDEX IF NOT EXISTS idx_crm_legal_referrals_conv ON crm_legal_referrals(conversation_id);

CREATE TABLE IF NOT EXISTS crm_mcp_tokens (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role_at_issue TEXT NOT NULL CHECK (role_at_issue IN (
        'CUSTOMER_RELATIONSHIP_AGENT',
        'CUSTOMER_RELATIONSHIP_MANAGER'
    )),
    name TEXT NOT NULL,
    token_prefix TEXT NOT NULL,
    token_hash TEXT UNIQUE NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    last_used_at TEXT,
    revoked_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_crm_mcp_tokens_user ON crm_mcp_tokens(user_id);
