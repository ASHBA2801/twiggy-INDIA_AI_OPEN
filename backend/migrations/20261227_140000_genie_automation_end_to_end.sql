-- Genie Automation End-to-End: Checkout Snapshot Integrity, Recurring Meal Schedules,
-- Refund Transactions, Support Idempotency & Evidence, and Delivery Partner Wellness Prefs.

-- 1. Payment transactions: checkout snapshot binding, classification, reconciliation
ALTER TABLE payment_transactions ADD COLUMN IF NOT EXISTS checkout_snapshot_json TEXT NOT NULL DEFAULT '{}';
ALTER TABLE payment_transactions ADD COLUMN IF NOT EXISTS cart_fingerprint TEXT NOT NULL DEFAULT '';
ALTER TABLE payment_transactions ADD COLUMN IF NOT EXISTS payment_classification TEXT NOT NULL DEFAULT 'SIMULATED';
ALTER TABLE payment_transactions ADD COLUMN IF NOT EXISTS is_simulated INTEGER NOT NULL DEFAULT 1;
ALTER TABLE payment_transactions ADD COLUMN IF NOT EXISTS reconciliation_status TEXT NOT NULL DEFAULT 'NONE';
ALTER TABLE payment_transactions ADD COLUMN IF NOT EXISTS reconciliation_note TEXT NOT NULL DEFAULT '';
ALTER TABLE payment_transactions ADD COLUMN IF NOT EXISTS idempotency_key TEXT;

ALTER TABLE payment_transactions DROP CONSTRAINT IF EXISTS payment_transactions_status_check;
ALTER TABLE payment_transactions ADD CONSTRAINT payment_transactions_status_check
    CHECK (status IN ('CREATED', 'VERIFYING', 'PAID', 'PAID_FULFILLMENT_FAILED', 'FAILED', 'CANCELLED'));

-- 2. Orders: enforce at most one order per payment transaction and per scheduled run
ALTER TABLE orders ADD COLUMN IF NOT EXISTS payment_transaction_id TEXT;
ALTER TABLE orders ADD COLUMN IF NOT EXISTS scheduled_run_id TEXT;
ALTER TABLE orders ADD COLUMN IF NOT EXISTS is_simulated_payment INTEGER NOT NULL DEFAULT 1;

CREATE UNIQUE INDEX IF NOT EXISTS idx_orders_payment_tx_unique
    ON orders(payment_transaction_id) WHERE payment_transaction_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS idx_orders_scheduled_run_unique
    ON orders(scheduled_run_id) WHERE scheduled_run_id IS NOT NULL;

-- 3. Genie pending actions: payload binding hash
ALTER TABLE genie_pending_actions ADD COLUMN IF NOT EXISTS payload_hash TEXT NOT NULL DEFAULT '';

-- 4. Support tickets: idempotency, evidence, conversation summary, UNSAFE_FOOD & RETURN/PARTIAL_REFUND
ALTER TABLE order_support_tickets ADD COLUMN IF NOT EXISTS idempotency_key TEXT;
ALTER TABLE order_support_tickets ADD COLUMN IF NOT EXISTS evidence_json TEXT NOT NULL DEFAULT '{}';
ALTER TABLE order_support_tickets ADD COLUMN IF NOT EXISTS conversation_summary TEXT NOT NULL DEFAULT '';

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
        'UNSAFE_FOOD',
        'RESTAURANT_BEHAVIOUR',
        'DELIVERY_PARTNER_BEHAVIOUR',
        'OTHER'
    ));

ALTER TABLE order_support_tickets DROP CONSTRAINT IF EXISTS order_support_tickets_requested_resolution_check;
ALTER TABLE order_support_tickets ADD CONSTRAINT order_support_tickets_requested_resolution_check
    CHECK (requested_resolution IN (
        'REFUND',
        'PARTIAL_REFUND',
        'RETURN',
        'REPLACEMENT',
        'QUALITY_AUDIT',
        'FORMAL_WARNING',
        'LEGAL_REVIEW'
    ));

CREATE UNIQUE INDEX IF NOT EXISTS idx_support_tickets_idempotency
    ON order_support_tickets(user_id, idempotency_key) WHERE idempotency_key IS NOT NULL;

-- 5. Recurring meal schedules
CREATE TABLE IF NOT EXISTS meal_schedules (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'PAUSED', 'CANCELLED', 'EXPIRED')),
    restaurant_id TEXT NOT NULL REFERENCES restaurants(id),
    items_json TEXT NOT NULL,
    address_id TEXT NOT NULL REFERENCES customer_addresses(id),
    schedule_kind TEXT NOT NULL CHECK (schedule_kind IN ('ONE_TIME', 'DAILY', 'WEEKDAYS', 'WEEKENDS', 'WEEKLY')),
    days_of_week_json TEXT NOT NULL DEFAULT '[]',
    time_of_day TEXT NOT NULL,
    time_semantics TEXT NOT NULL DEFAULT 'DELIVERY' CHECK (time_semantics IN ('PLACEMENT', 'DELIVERY')),
    timezone TEXT NOT NULL DEFAULT 'Asia/Kolkata',
    next_run_at TEXT,
    skip_next_occurrence INTEGER NOT NULL DEFAULT 0,
    execution_mode TEXT NOT NULL DEFAULT 'CART_APPROVAL' CHECK (execution_mode IN ('CART_APPROVAL', 'UNATTENDED_AUTO')),
    spending_limit_rupees INTEGER NOT NULL CHECK (spending_limit_rupees > 0),
    permitted_substitutions_json TEXT NOT NULL DEFAULT '[]',
    expires_at TEXT,
    payment_method TEXT NOT NULL DEFAULT 'UPI_AUTOPAY_SIMULATED',
    dietary_constraints_json TEXT NOT NULL DEFAULT '{}',
    confirmed_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_meal_schedules_user_status ON meal_schedules(user_id, status);
CREATE INDEX IF NOT EXISTS idx_meal_schedules_status_next_run ON meal_schedules(status, next_run_at);

-- 6. Meal schedule execution history & duplicate protection
CREATE TABLE IF NOT EXISTS meal_schedule_runs (
    id TEXT PRIMARY KEY,
    schedule_id TEXT NOT NULL REFERENCES meal_schedules(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    occurrence_key TEXT NOT NULL,
    scheduled_for TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN (
        'RUNNING',
        'ORDERED',
        'AWAITING_APPROVAL',
        'CHECKOUT_REQUIRED',
        'PAUSED_CONDITION',
        'SKIPPED',
        'RETRYING',
        'FAILED'
    )),
    attempt_count INTEGER NOT NULL DEFAULT 1,
    max_attempts INTEGER NOT NULL DEFAULT 3,
    next_retry_at TEXT,
    order_id TEXT REFERENCES orders(id) ON DELETE SET NULL,
    pending_action_id TEXT,
    reason TEXT NOT NULL DEFAULT '',
    snapshot_json TEXT NOT NULL DEFAULT '{}',
    started_at TEXT NOT NULL,
    completed_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(schedule_id, occurrence_key)
);

CREATE INDEX IF NOT EXISTS idx_meal_schedule_runs_schedule ON meal_schedule_runs(schedule_id);
CREATE INDEX IF NOT EXISTS idx_meal_schedule_runs_status_retry ON meal_schedule_runs(status, next_retry_at);

-- 7. Refund transactions ledger & idempotency
CREATE TABLE IF NOT EXISTS refund_transactions (
    id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    ticket_id TEXT REFERENCES order_support_tickets(id) ON DELETE SET NULL,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    payment_transaction_id TEXT REFERENCES payment_transactions(id) ON DELETE SET NULL,
    refund_type TEXT NOT NULL CHECK (refund_type IN ('FULL', 'PARTIAL', 'RECONCILIATION')),
    amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
    currency TEXT NOT NULL DEFAULT 'INR',
    destination TEXT NOT NULL DEFAULT 'ORIGINAL_PAYMENT_METHOD',
    is_simulated INTEGER NOT NULL DEFAULT 1,
    provider_mode TEXT NOT NULL DEFAULT 'SIMULATED' CHECK (provider_mode IN ('SIMULATED', 'RAZORPAY_TEST')),
    status TEXT NOT NULL CHECK (status IN ('REQUESTED', 'PENDING_APPROVAL', 'PROCESSING', 'REFUNDED', 'PROVIDER_UNAVAILABLE', 'FAILED', 'REJECTED')),
    idempotency_key TEXT UNIQUE NOT NULL,
    requested_by_user_id TEXT REFERENCES users(id) ON DELETE SET NULL,
    approved_by_user_id TEXT REFERENCES users(id) ON DELETE SET NULL,
    provider_refund_id TEXT,
    provider_response_json TEXT NOT NULL DEFAULT '{}',
    failure_reason TEXT NOT NULL DEFAULT '',
    attempt_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    completed_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_refund_transactions_order ON refund_transactions(order_id);
CREATE INDEX IF NOT EXISTS idx_refund_transactions_user ON refund_transactions(user_id);

-- 8. Delivery partner optional wellness & consent preferences (never exposed to restaurants/customers/dispatch)
CREATE TABLE IF NOT EXISTS delivery_partner_wellness_prefs (
    partner_id TEXT PRIMARY KEY REFERENCES delivery_partner_directory(id) ON DELETE CASCADE,
    user_id TEXT UNIQUE NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    health_data_opt_in INTEGER NOT NULL DEFAULT 0,
    consent_granted_at TEXT,
    consent_revoked_at TEXT,
    preferred_break_interval_mins INTEGER NOT NULL DEFAULT 120,
    dietary_preference TEXT NOT NULL DEFAULT 'ANY',
    hydration_goal_ml INTEGER NOT NULL DEFAULT 2500,
    manual_fatigue_level TEXT,
    manual_steps_today INTEGER,
    manual_hydration_ml INTEGER,
    manual_last_break_at TEXT,
    updated_at TEXT NOT NULL
);
