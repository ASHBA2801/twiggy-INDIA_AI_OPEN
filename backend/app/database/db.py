"""Database connection & schema initialization for Twiggy.

Primary runtime database: PostgreSQL (configured via `DATABASE_URL` in `backend/.env`)
using `psycopg` 3 with `dict_row` rows.

Isolated test override: when `TWIGGY_DB_PATH` is explicitly set (e.g. pytest `tmp_path`
fixtures), a short-lived SQLite connection is used so automated tests never mutate the
live PostgreSQL database.
"""

from __future__ import annotations

import os
import re
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from app.core.config import settings

_INSERT_OR_IGNORE_RE = re.compile(r"\bINSERT\s+OR\s+IGNORE\s+INTO\b", re.IGNORECASE)


def _translate_sql_for_postgres(sql: str) -> str:
    """Convert minimal SQLite parameter/insert idioms to PostgreSQL syntax."""
    translated = _INSERT_OR_IGNORE_RE.sub("INSERT INTO", sql)
    needs_on_conflict = translated != sql
    translated = translated.replace("?", "%s")
    if needs_on_conflict and "ON CONFLICT" not in translated.upper():
        stripped = translated.rstrip()
        if stripped.endswith(";"):
            translated = stripped[:-1] + " ON CONFLICT DO NOTHING;"
        else:
            translated = stripped + " ON CONFLICT DO NOTHING"
    return translated


class _PgCompatConnection:
    """Thin adapter giving `psycopg.Connection` the same `.execute()`/`.executescript()` interface."""

    def __init__(self, conn: Any) -> None:
        self._conn = conn

    def execute(self, sql: str, params: Sequence[Any] | None = None) -> Any:
        pg_sql = _translate_sql_for_postgres(sql)
        if params is None:
            return self._conn.execute(pg_sql)
        return self._conn.execute(pg_sql, tuple(params))

    def executescript(self, script: str) -> None:
        for statement in script.split(";"):
            stmt = statement.strip()
            if stmt:
                self._conn.execute(stmt)

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()

    def close(self) -> None:
        self._conn.close()


def using_postgres() -> bool:
    """Use PostgreSQL whenever `TWIGGY_DB_PATH` is not explicitly set for isolated tests."""
    if os.getenv("TWIGGY_DB_PATH"):
        return False
    db_url = os.getenv("DATABASE_URL") or settings.database_url
    if not db_url:
        raise RuntimeError(
            "DATABASE_URL is not configured. Copy backend/.env.example to backend/.env "
            "and set DATABASE_URL to your PostgreSQL connection string."
        )
    return True


def resolve_database_url() -> str:
    db_url = os.getenv("DATABASE_URL") or settings.database_url
    if not db_url:
        raise RuntimeError(
            "DATABASE_URL is not configured. Copy backend/.env.example to backend/.env "
            "and set DATABASE_URL to your PostgreSQL connection string."
        )
    return db_url


def resolve_db_path() -> Path:
    env_override = os.getenv("TWIGGY_DB_PATH") or settings.database_path
    if not env_override:
        raise RuntimeError("TWIGGY_DB_PATH is not set.")
    return Path(env_override)


@contextmanager
def get_connection() -> Iterator[Any]:
    if using_postgres():
        import psycopg
        from psycopg.rows import dict_row

        raw_conn = psycopg.connect(resolve_database_url(), row_factory=dict_row)
        conn = _PgCompatConnection(raw_conn)
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
        return

    db_path = resolve_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn_sqlite = sqlite3.connect(str(db_path), check_same_thread=False)
    conn_sqlite.row_factory = sqlite3.Row
    conn_sqlite.execute("PRAGMA journal_mode=WAL;")
    conn_sqlite.execute("PRAGMA foreign_keys=ON;")
    try:
        yield conn_sqlite
        conn_sqlite.commit()
    except Exception:
        conn_sqlite.rollback()
        raise
    finally:
        conn_sqlite.close()


POSTGRES_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS admin_ai_provider_config (
    provider TEXT PRIMARY KEY CHECK (provider IN ('gemini','openrouter','anthropic','openai')),
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    key_source TEXT NOT NULL DEFAULT 'environment' CHECK (key_source IN ('environment','managed','removed')),
    encrypted_key TEXT,
    updated_at TEXT NOT NULL,
    CHECK ((key_source = 'managed' AND encrypted_key IS NOT NULL)
        OR (key_source <> 'managed' AND encrypted_key IS NULL))
);

CREATE TABLE IF NOT EXISTS admin_ai_agent_config (
    agent TEXT PRIMARY KEY CHECK (agent IN ('genie','mcp')),
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT UNIQUE NOT NULL,
    full_name TEXT NOT NULL DEFAULT '',
    phone TEXT NOT NULL DEFAULT '',
    password_hash TEXT NOT NULL,
    account_type TEXT NOT NULL CHECK (account_type IN ('CUSTOMER', 'RESTAURANT', 'DELIVERY_PARTNER', 'CUSTOMER_RELATIONSHIP_AGENT', 'CUSTOMER_RELATIONSHIP_MANAGER')),
    is_active INTEGER NOT NULL DEFAULT 1,
    google_sub TEXT,
    auth_provider TEXT NOT NULL DEFAULT 'PASSWORD',
    avatar_url TEXT NOT NULL DEFAULT '',
    email_verified INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS user_sessions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash TEXT UNIQUE NOT NULL,
    auth_method TEXT NOT NULL DEFAULT 'PASSWORD' CHECK (auth_method IN ('PASSWORD', 'GOOGLE')),
    user_agent TEXT NOT NULL DEFAULT '',
    ip_address TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    last_activity_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    idle_expires_at TEXT NOT NULL,
    revoked_at TEXT,
    revoked_reason TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_user_sessions_user_id ON user_sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_user_sessions_expires_at ON user_sessions(expires_at);

CREATE TABLE IF NOT EXISTS customer_profiles (
    user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    diet_preference TEXT NOT NULL DEFAULT 'ANY',
    allergens_json TEXT NOT NULL DEFAULT '[]',
    allergen_ingredients_json TEXT NOT NULL DEFAULT '[]',
    spice_level TEXT NOT NULL DEFAULT 'MEDIUM',
    default_budget INTEGER NOT NULL DEFAULT 450,
    favourite_restaurant_ids_json TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS customer_addresses (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    label TEXT NOT NULL,
    line1 TEXT NOT NULL,
    landmark TEXT NOT NULL DEFAULT '',
    area TEXT NOT NULL,
    city TEXT NOT NULL DEFAULT 'Bengaluru',
    pincode TEXT NOT NULL DEFAULT '560038',
    lat DOUBLE PRECISION NOT NULL,
    lng DOUBLE PRECISION NOT NULL,
    is_default INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS restaurants (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    slug TEXT UNIQUE NOT NULL,
    cuisine_tags_json TEXT NOT NULL,
    rating DOUBLE PRECISION NOT NULL,
    rating_count INTEGER NOT NULL,
    delivery_time_mins INTEGER NOT NULL,
    cost_for_two INTEGER NOT NULL,
    distance_base_km DOUBLE PRECISION NOT NULL,
    lat DOUBLE PRECISION NOT NULL,
    lng DOUBLE PRECISION NOT NULL,
    locality TEXT NOT NULL,
    offer_text TEXT NOT NULL DEFAULT '',
    is_pure_veg INTEGER NOT NULL DEFAULT 0,
    fssai_license TEXT NOT NULL,
    hero_theme TEXT NOT NULL,
    image_url TEXT NOT NULL DEFAULT '',
    is_open INTEGER NOT NULL DEFAULT 1,
    credited_balance INTEGER NOT NULL DEFAULT 0,
    commission_rate_pct INTEGER NOT NULL DEFAULT 12,
    prep_sla_mins INTEGER NOT NULL DEFAULT 20
);

CREATE TABLE IF NOT EXISTS menu_items (
    id TEXT PRIMARY KEY,
    restaurant_id TEXT NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
    category TEXT NOT NULL,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    price INTEGER NOT NULL,
    is_veg INTEGER NOT NULL,
    is_bestseller INTEGER NOT NULL DEFAULT 0,
    spice_level TEXT NOT NULL DEFAULT 'MEDIUM',
    calories INTEGER NOT NULL,
    protein_g INTEGER NOT NULL,
    carbs_g INTEGER NOT NULL,
    fat_g INTEGER NOT NULL,
    fiber_g INTEGER NOT NULL DEFAULT 3,
    serving_weight_g INTEGER NOT NULL DEFAULT 250,
    rating DOUBLE PRECISION NOT NULL,
    rating_count INTEGER NOT NULL,
    ingredients_json TEXT NOT NULL,
    allergens_json TEXT NOT NULL,
    dietary_tags_json TEXT NOT NULL DEFAULT '[]',
    nutrition_source TEXT NOT NULL DEFAULT 'AI Agent · IFCT & USDA Culinary Reference',
    image_url TEXT NOT NULL DEFAULT '',
    is_available INTEGER NOT NULL DEFAULT 1,
    food_cost_pct INTEGER NOT NULL DEFAULT 36,
    stock_quantity INTEGER NOT NULL DEFAULT 35,
    reserved_quantity INTEGER NOT NULL DEFAULT 0,
    opening_stock_quantity INTEGER NOT NULL DEFAULT 35,
    picked_up_count INTEGER NOT NULL DEFAULT 0,
    manual_out_of_stock INTEGER NOT NULL DEFAULT 0,
    last_stocked_at TEXT
);

CREATE TABLE IF NOT EXISTS carts (
    user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    restaurant_id TEXT REFERENCES restaurants(id) ON DELETE SET NULL,
    coupon_code TEXT,
    tip_amount INTEGER NOT NULL DEFAULT 0,
    opt_out_cutlery INTEGER NOT NULL DEFAULT 0,
    cooking_instructions TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cart_items (
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    menu_item_id TEXT NOT NULL REFERENCES menu_items(id) ON DELETE CASCADE,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    allergen_note TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (user_id, menu_item_id)
);

CREATE TABLE IF NOT EXISTS delivery_partner_directory (
    id TEXT PRIMARY KEY,
    user_id TEXT UNIQUE REFERENCES users(id),
    display_name TEXT NOT NULL,
    vehicle_label TEXT NOT NULL,
    rating DOUBLE PRECISION NOT NULL DEFAULT 4.8,
    rating_count INTEGER NOT NULL DEFAULT 120,
    availability_status TEXT NOT NULL DEFAULT 'AVAILABLE' CHECK (availability_status IN ('AVAILABLE', 'BUSY', 'NOT_AVAILABLE')),
    current_lat DOUBLE PRECISION NOT NULL DEFAULT 12.9716,
    current_lng DOUBLE PRECISION NOT NULL DEFAULT 77.6412,
    location_updated_at TEXT,
    is_active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS delivery_location_logs (
    id TEXT PRIMARY KEY,
    partner_id TEXT NOT NULL REFERENCES delivery_partner_directory(id) ON DELETE CASCADE,
    lat DOUBLE PRECISION NOT NULL,
    lng DOUBLE PRECISION NOT NULL,
    heading DOUBLE PRECISION,
    recorded_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    restaurant_id TEXT NOT NULL REFERENCES restaurants(id),
    address_snapshot_json TEXT NOT NULL,
    items_snapshot_json TEXT NOT NULL,
    item_total INTEGER NOT NULL,
    delivery_fee INTEGER NOT NULL,
    platform_fee INTEGER NOT NULL,
    tax_amount INTEGER NOT NULL,
    discount_amount INTEGER NOT NULL,
    tip_amount INTEGER NOT NULL,
    grand_total INTEGER NOT NULL,
    coupon_code TEXT,
    payment_method TEXT NOT NULL,
    transaction_id TEXT NOT NULL DEFAULT '',
    payment_transaction_id TEXT,
    scheduled_run_id TEXT,
    is_simulated_payment INTEGER NOT NULL DEFAULT 1,
    invoice_number TEXT NOT NULL DEFAULT '',
    invoice_generated_at TEXT,
    cooking_instructions TEXT NOT NULL DEFAULT '',
    opt_out_cutlery INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL CHECK (status IN ('CONFIRMED', 'PREPARING', 'PACKED', 'ORDER_READY', 'PICKED_UP', 'ON_THE_WAY', 'DELIVERED', 'CANCELLED')),
    assigned_partner_id TEXT REFERENCES delivery_partner_directory(id),
    handled_by_user_id TEXT REFERENCES users(id),
    packed_at TEXT,
    ready_at TEXT,
    picked_up_at TEXT,
    delivered_at TEXT,
    settlement_status TEXT NOT NULL DEFAULT 'PENDING',
    stock_state TEXT NOT NULL DEFAULT 'NONE',
    dispatch_status TEXT NOT NULL DEFAULT 'ASSIGNED',
    waitlist_reason TEXT NOT NULL DEFAULT '',
    assigned_at TEXT,
    partner_payout_amount INTEGER NOT NULL DEFAULT 0,
    estimated_delivery_mins INTEGER NOT NULL DEFAULT 28,
    placed_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS restaurant_memberships (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    restaurant_id TEXT NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
    membership_role TEXT NOT NULL CHECK (membership_role IN ('OWNER', 'HANDLER')),
    station_label TEXT NOT NULL DEFAULT 'General Kitchen',
    is_active INTEGER NOT NULL DEFAULT 1,
    created_by_user_id TEXT REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (user_id, restaurant_id)
);

CREATE TABLE IF NOT EXISTS pickup_qr_keys (
    qr_key TEXT PRIMARY KEY CHECK (length(qr_key) = 6),
    order_id TEXT UNIQUE NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    restaurant_id TEXT NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
    qr_payload TEXT NOT NULL,
    qr_svg TEXT NOT NULL,
    label_pasted INTEGER NOT NULL DEFAULT 0,
    generated_by_user_id TEXT REFERENCES users(id),
    generated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS qr_key_recycle_pool (
    qr_key TEXT PRIMARY KEY CHECK (length(qr_key) = 6),
    last_order_id TEXT NOT NULL,
    release_reason TEXT NOT NULL,
    released_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS delivery_partner_notifications (
    id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    restaurant_id TEXT NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
    assigned_partner_id TEXT REFERENCES delivery_partner_directory(id),
    status TEXT NOT NULL CHECK (status IN ('NOTIFIED', 'PICKED_UP', 'CANCELLED')),
    pickup_locality TEXT NOT NULL,
    drop_area TEXT NOT NULL,
    notified_at TEXT NOT NULL,
    picked_up_at TEXT
);

CREATE TABLE IF NOT EXISTS restaurant_business_days (
    id TEXT PRIMARY KEY,
    restaurant_id TEXT NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
    business_date TEXT NOT NULL,
    early_claims_used INTEGER NOT NULL DEFAULT 0 CHECK (early_claims_used BETWEEN 0 AND 2),
    auto_credited_at TEXT,
    closed_at TEXT,
    opening_stock_recorded_at TEXT,
    opening_stock_by_user_id TEXT REFERENCES users(id),
    UNIQUE (restaurant_id, business_date)
);

CREATE TABLE IF NOT EXISTS restaurant_settlement_batches (
    id TEXT PRIMARY KEY,
    restaurant_id TEXT NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
    business_date TEXT NOT NULL,
    trigger_type TEXT NOT NULL CHECK (trigger_type IN ('EARLY_CLAIM', 'KITCHEN_CLOSED', 'END_OF_DAY')),
    claim_number INTEGER,
    order_count INTEGER NOT NULL,
    gross_total INTEGER NOT NULL,
    commission_total INTEGER NOT NULL,
    net_credited_amount INTEGER NOT NULL,
    initiated_by_user_id TEXT REFERENCES users(id),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS restaurant_payment_cache (
    id TEXT PRIMARY KEY,
    restaurant_id TEXT NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
    business_date TEXT NOT NULL,
    order_id TEXT UNIQUE NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    gross_amount INTEGER NOT NULL,
    commission_amount INTEGER NOT NULL,
    food_cost_amount INTEGER NOT NULL,
    net_amount INTEGER NOT NULL,
    profit_amount INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('CACHED', 'CREDITED')),
    settlement_batch_id TEXT REFERENCES restaurant_settlement_batches(id),
    cached_at TEXT NOT NULL,
    credited_at TEXT
);

CREATE TABLE IF NOT EXISTS restaurant_reviews (
    id TEXT PRIMARY KEY,
    restaurant_id TEXT NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
    order_id TEXT,
    user_id TEXT REFERENCES users(id) ON DELETE SET NULL,
    menu_item_id TEXT REFERENCES menu_items(id) ON DELETE SET NULL,
    customer_name TEXT NOT NULL,
    rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
    dish_highlight TEXT NOT NULL DEFAULT '',
    comment TEXT NOT NULL,
    raw_comment TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS genie_pending_actions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    action_type TEXT NOT NULL,
    tool_name TEXT NOT NULL,
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    payload_hash TEXT NOT NULL DEFAULT '',
    preview_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED', 'EXPIRED', 'SUPERSEDED')),
    result_json TEXT,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    resolved_at TEXT
);

CREATE TABLE IF NOT EXISTS order_support_tickets (
    id TEXT PRIMARY KEY,
    order_id TEXT REFERENCES orders(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    restaurant_id TEXT REFERENCES restaurants(id) ON DELETE CASCADE,
    subject TEXT NOT NULL DEFAULT '',
    issue_category TEXT NOT NULL CHECK (issue_category IN ('FOOD_QUALITY', 'MISSING_ITEM', 'MISSING_ORDER', 'CANCELLED_ORDER', 'DAMAGED_PACKAGING', 'WRONG_ORDER', 'LATE_DELIVERY', 'UNSAFE_FOOD', 'RESTAURANT_BEHAVIOUR', 'DELIVERY_PARTNER_BEHAVIOUR', 'OTHER')),
    requested_resolution TEXT NOT NULL CHECK (requested_resolution IN ('REFUND', 'PARTIAL_REFUND', 'RETURN', 'REPLACEMENT', 'QUALITY_AUDIT', 'FORMAL_WARNING', 'LEGAL_REVIEW')),
    description TEXT NOT NULL,
    raw_message TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'IN_REVIEW', 'RESOLVED')),
    resolution_note TEXT NOT NULL DEFAULT '',
    filed_by_user_id TEXT REFERENCES users(id) ON DELETE SET NULL,
    target_type TEXT NOT NULL DEFAULT 'ORDER',
    target_partner_id TEXT REFERENCES delivery_partner_directory(id) ON DELETE SET NULL,
    assigned_agent_id TEXT REFERENCES users(id) ON DELETE SET NULL,
    conversation_id TEXT,
    idempotency_key TEXT,
    evidence_json TEXT NOT NULL DEFAULT '{}',
    conversation_summary TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    resolved_at TEXT
);

CREATE TABLE IF NOT EXISTS support_ticket_events (
    id TEXT PRIMARY KEY,
    ticket_id TEXT NOT NULL REFERENCES order_support_tickets(id) ON DELETE CASCADE,
    actor_type TEXT NOT NULL CHECK (actor_type IN ('CUSTOMER', 'RESTAURANT', 'SYSTEM', 'AGENT', 'MANAGER')),
    actor_label TEXT NOT NULL,
    event_type TEXT NOT NULL CHECK (event_type IN ('CREATED', 'STATUS_CHANGED', 'MESSAGE', 'RESOLVED')),
    message TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_order_support_tickets_user_id ON order_support_tickets(user_id);
CREATE INDEX IF NOT EXISTS idx_order_support_tickets_order_id ON order_support_tickets(order_id);
CREATE INDEX IF NOT EXISTS idx_support_ticket_events_ticket_id ON support_ticket_events(ticket_id);

CREATE TABLE IF NOT EXISTS genie_user_memory (
    user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    exclude_allergens_json TEXT NOT NULL DEFAULT '[]',
    dietary_tags_json TEXT NOT NULL DEFAULT '[]',
    veg_only INTEGER,
    pure_veg_kitchen_only INTEGER NOT NULL DEFAULT 0,
    spice_level TEXT,
    recent_turns_json TEXT NOT NULL DEFAULT '[]',
    last_recommended_dish_ids_json TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS mcp_access_tokens (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    client_target TEXT NOT NULL DEFAULT 'ANY' CHECK (client_target IN ('ANY', 'CLAUDE', 'GEMINI', 'OPENAI')),
    token_prefix TEXT NOT NULL,
    token_hash TEXT UNIQUE NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT,
    last_used_at TEXT,
    revoked_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_mcp_access_tokens_user_id ON mcp_access_tokens(user_id);

CREATE TABLE IF NOT EXISTS restaurant_mcp_tokens (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    restaurant_id TEXT NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
    membership_role TEXT NOT NULL CHECK (membership_role IN ('OWNER', 'HANDLER')),
    name TEXT NOT NULL,
    token_prefix TEXT NOT NULL,
    token_hash TEXT UNIQUE NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    last_used_at TEXT,
    revoked_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_restaurant_mcp_tokens_user ON restaurant_mcp_tokens(user_id, restaurant_id);

CREATE TABLE IF NOT EXISTS admin_mcp_tokens (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    token_prefix TEXT NOT NULL,
    token_hash TEXT UNIQUE NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    last_used_at TEXT,
    revoked_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_admin_mcp_tokens_user ON admin_mcp_tokens(user_id);

CREATE TABLE IF NOT EXISTS payment_transactions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    order_id TEXT REFERENCES orders(id) ON DELETE SET NULL,
    gateway TEXT NOT NULL DEFAULT 'RAZORPAY',
    mode TEXT NOT NULL CHECK (mode IN ('RAZORPAY_TEST', 'TEST_PORTAL')),
    razorpay_order_id TEXT UNIQUE NOT NULL,
    razorpay_payment_id TEXT,
    razorpay_signature TEXT,
    amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
    currency TEXT NOT NULL DEFAULT 'INR',
    payment_method TEXT NOT NULL DEFAULT 'RAZORPAY',
    status TEXT NOT NULL CHECK (status IN ('CREATED', 'VERIFYING', 'PAID', 'PAID_FULFILLMENT_FAILED', 'FAILED', 'CANCELLED')),
    address_id TEXT NOT NULL,
    item_allergen_notes_json TEXT NOT NULL DEFAULT '{}',
    checkout_snapshot_json TEXT NOT NULL DEFAULT '{}',
    cart_fingerprint TEXT NOT NULL DEFAULT '',
    payment_classification TEXT NOT NULL DEFAULT 'SIMULATED',
    is_simulated INTEGER NOT NULL DEFAULT 1,
    reconciliation_status TEXT NOT NULL DEFAULT 'NONE',
    reconciliation_note TEXT NOT NULL DEFAULT '',
    idempotency_key TEXT,
    failure_reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    verified_at TEXT,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_payment_transactions_user_id ON payment_transactions(user_id);
CREATE INDEX IF NOT EXISTS idx_payment_transactions_order_id ON payment_transactions(order_id);

CREATE TABLE IF NOT EXISTS support_conversations (
    id TEXT PRIMARY KEY,
    customer_user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    order_id TEXT REFERENCES orders(id) ON DELETE SET NULL,
    subject TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'AI_ACTIVE' CHECK (status IN ('AI_ACTIVE', 'WAITING_AGENT', 'AGENT_ACTIVE', 'ESCALATED_MANAGER', 'LEGAL_ESCALATED', 'RESOLVED')),
    escalation_reason TEXT NOT NULL DEFAULT '',
    ai_confusion_count INTEGER NOT NULL DEFAULT 0,
    human_request_count INTEGER NOT NULL DEFAULT 0,
    assigned_agent_id TEXT REFERENCES users(id) ON DELETE SET NULL,
    assigned_manager_id TEXT REFERENCES users(id) ON DELETE SET NULL,
    linked_ticket_id TEXT REFERENCES order_support_tickets(id) ON DELETE SET NULL,
    legal_case_status TEXT NOT NULL DEFAULT 'NONE' CHECK (legal_case_status IN ('NONE', 'REVIEWING', 'LEGAL_COUNSEL_REQUESTED', 'LEGAL_ASSIGNED', 'CLOSED')),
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
    category TEXT NOT NULL CHECK (category IN ('FOOD_SAFETY', 'HARASSMENT_OR_MISCONDUCT', 'FRAUD_OR_THEFT', 'CONSUMER_DISPUTE', 'REGULATORY_FSSAI', 'OTHER')),
    severity TEXT NOT NULL DEFAULT 'HIGH' CHECK (severity IN ('MEDIUM', 'HIGH', 'CRITICAL')),
    counsel_firm TEXT NOT NULL DEFAULT '',
    counsel_contact TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL,
    evidence_notes TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'DRAFT' CHECK (status IN ('DRAFT', 'COUNSEL_NOTIFIED', 'IN_PROGRESS', 'RESOLVED', 'CLOSED')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_crm_legal_referrals_status ON crm_legal_referrals(status);
CREATE INDEX IF NOT EXISTS idx_crm_legal_referrals_conv ON crm_legal_referrals(conversation_id);

CREATE TABLE IF NOT EXISTS crm_mcp_tokens (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role_at_issue TEXT NOT NULL CHECK (role_at_issue IN ('CUSTOMER_RELATIONSHIP_AGENT', 'CUSTOMER_RELATIONSHIP_MANAGER')),
    name TEXT NOT NULL,
    token_prefix TEXT NOT NULL,
    token_hash TEXT UNIQUE NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    last_used_at TEXT,
    revoked_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_crm_mcp_tokens_user ON crm_mcp_tokens(user_id);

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

CREATE TABLE IF NOT EXISTS meal_schedule_runs (
    id TEXT PRIMARY KEY,
    schedule_id TEXT NOT NULL REFERENCES meal_schedules(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    occurrence_key TEXT NOT NULL,
    scheduled_for TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN (
        'RUNNING', 'ORDERED', 'AWAITING_APPROVAL', 'CHECKOUT_REQUIRED',
        'PAUSED_CONDITION', 'SKIPPED', 'RETRYING', 'FAILED'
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
"""

SCHEMA_SQL = POSTGRES_SCHEMA_SQL.replace("DOUBLE PRECISION", "REAL")

POSTGRES_ALTER_MIGRATIONS_SQL = """
ALTER TABLE menu_items ADD COLUMN IF NOT EXISTS fiber_g INTEGER NOT NULL DEFAULT 3;
ALTER TABLE menu_items ADD COLUMN IF NOT EXISTS serving_weight_g INTEGER NOT NULL DEFAULT 250;
ALTER TABLE menu_items ADD COLUMN IF NOT EXISTS dietary_tags_json TEXT NOT NULL DEFAULT '[]';
ALTER TABLE menu_items ADD COLUMN IF NOT EXISTS nutrition_source TEXT NOT NULL DEFAULT 'AI Agent · IFCT & USDA Culinary Reference';
ALTER TABLE menu_items ADD COLUMN IF NOT EXISTS stock_quantity INTEGER NOT NULL DEFAULT 35;
ALTER TABLE menu_items ADD COLUMN IF NOT EXISTS reserved_quantity INTEGER NOT NULL DEFAULT 0;
ALTER TABLE menu_items ADD COLUMN IF NOT EXISTS opening_stock_quantity INTEGER NOT NULL DEFAULT 35;
ALTER TABLE menu_items ADD COLUMN IF NOT EXISTS picked_up_count INTEGER NOT NULL DEFAULT 0;
ALTER TABLE menu_items ADD COLUMN IF NOT EXISTS manual_out_of_stock INTEGER NOT NULL DEFAULT 0;
ALTER TABLE menu_items ADD COLUMN IF NOT EXISTS last_stocked_at TEXT;

ALTER TABLE orders ADD COLUMN IF NOT EXISTS stock_state TEXT NOT NULL DEFAULT 'NONE';

ALTER TABLE restaurant_business_days ADD COLUMN IF NOT EXISTS opening_stock_recorded_at TEXT;
ALTER TABLE restaurant_business_days ADD COLUMN IF NOT EXISTS opening_stock_by_user_id TEXT REFERENCES users(id);

ALTER TABLE delivery_partner_directory ADD COLUMN IF NOT EXISTS user_id TEXT UNIQUE REFERENCES users(id);
ALTER TABLE delivery_partner_directory ADD COLUMN IF NOT EXISTS rating DOUBLE PRECISION NOT NULL DEFAULT 4.8;
ALTER TABLE delivery_partner_directory ADD COLUMN IF NOT EXISTS rating_count INTEGER NOT NULL DEFAULT 120;
ALTER TABLE delivery_partner_directory ADD COLUMN IF NOT EXISTS availability_status TEXT NOT NULL DEFAULT 'AVAILABLE';
ALTER TABLE delivery_partner_directory ADD COLUMN IF NOT EXISTS current_lat DOUBLE PRECISION NOT NULL DEFAULT 12.9716;
ALTER TABLE delivery_partner_directory ADD COLUMN IF NOT EXISTS current_lng DOUBLE PRECISION NOT NULL DEFAULT 77.6412;
ALTER TABLE delivery_partner_directory ADD COLUMN IF NOT EXISTS location_updated_at TEXT;

ALTER TABLE orders ADD COLUMN IF NOT EXISTS dispatch_status TEXT NOT NULL DEFAULT 'ASSIGNED';
ALTER TABLE orders ADD COLUMN IF NOT EXISTS waitlist_reason TEXT NOT NULL DEFAULT '';
ALTER TABLE orders ADD COLUMN IF NOT EXISTS assigned_at TEXT;
ALTER TABLE orders ADD COLUMN IF NOT EXISTS partner_payout_amount INTEGER NOT NULL DEFAULT 0;
ALTER TABLE orders ADD COLUMN IF NOT EXISTS estimated_delivery_mins INTEGER NOT NULL DEFAULT 28;
ALTER TABLE orders ADD COLUMN IF NOT EXISTS transaction_id TEXT NOT NULL DEFAULT '';
ALTER TABLE orders ADD COLUMN IF NOT EXISTS invoice_number TEXT NOT NULL DEFAULT '';
ALTER TABLE orders ADD COLUMN IF NOT EXISTS invoice_generated_at TEXT;

ALTER TABLE restaurant_reviews ADD COLUMN IF NOT EXISTS user_id TEXT REFERENCES users(id) ON DELETE SET NULL;
ALTER TABLE restaurant_reviews ADD COLUMN IF NOT EXISTS menu_item_id TEXT REFERENCES menu_items(id) ON DELETE SET NULL;
ALTER TABLE restaurant_reviews ADD COLUMN IF NOT EXISTS raw_comment TEXT NOT NULL DEFAULT '';

ALTER TABLE order_support_tickets ALTER COLUMN order_id DROP NOT NULL;
ALTER TABLE order_support_tickets ALTER COLUMN restaurant_id DROP NOT NULL;
ALTER TABLE order_support_tickets ADD COLUMN IF NOT EXISTS subject TEXT NOT NULL DEFAULT '';
ALTER TABLE order_support_tickets ADD COLUMN IF NOT EXISTS resolution_note TEXT NOT NULL DEFAULT '';
ALTER TABLE order_support_tickets ADD COLUMN IF NOT EXISTS resolved_at TEXT;

ALTER TABLE restaurants ADD COLUMN IF NOT EXISTS image_url TEXT NOT NULL DEFAULT '';
ALTER TABLE menu_items ADD COLUMN IF NOT EXISTS image_url TEXT NOT NULL DEFAULT '';

ALTER TABLE users ADD COLUMN IF NOT EXISTS google_sub TEXT;
ALTER TABLE users ADD COLUMN IF NOT EXISTS auth_provider TEXT NOT NULL DEFAULT 'PASSWORD';
ALTER TABLE users ADD COLUMN IF NOT EXISTS avatar_url TEXT NOT NULL DEFAULT '';
ALTER TABLE users ADD COLUMN IF NOT EXISTS email_verified INTEGER NOT NULL DEFAULT 0;
CREATE UNIQUE INDEX IF NOT EXISTS idx_users_google_sub ON users(google_sub) WHERE google_sub IS NOT NULL;

ALTER TABLE users DROP CONSTRAINT IF EXISTS users_account_type_check;
ALTER TABLE users ADD CONSTRAINT users_account_type_check CHECK (account_type IN ('CUSTOMER', 'RESTAURANT', 'DELIVERY_PARTNER', 'CUSTOMER_RELATIONSHIP_AGENT', 'CUSTOMER_RELATIONSHIP_MANAGER'));

ALTER TABLE order_support_tickets DROP CONSTRAINT IF EXISTS order_support_tickets_issue_category_check;
ALTER TABLE order_support_tickets ADD CONSTRAINT order_support_tickets_issue_category_check CHECK (issue_category IN ('FOOD_QUALITY', 'MISSING_ITEM', 'MISSING_ORDER', 'CANCELLED_ORDER', 'DAMAGED_PACKAGING', 'WRONG_ORDER', 'LATE_DELIVERY', 'RESTAURANT_BEHAVIOUR', 'DELIVERY_PARTNER_BEHAVIOUR', 'OTHER'));

ALTER TABLE order_support_tickets DROP CONSTRAINT IF EXISTS order_support_tickets_requested_resolution_check;
ALTER TABLE order_support_tickets ADD CONSTRAINT order_support_tickets_requested_resolution_check CHECK (requested_resolution IN ('REFUND', 'REPLACEMENT', 'QUALITY_AUDIT', 'FORMAL_WARNING', 'LEGAL_REVIEW'));

ALTER TABLE order_support_tickets ADD COLUMN IF NOT EXISTS filed_by_user_id TEXT REFERENCES users(id) ON DELETE SET NULL;
ALTER TABLE order_support_tickets ADD COLUMN IF NOT EXISTS target_type TEXT NOT NULL DEFAULT 'ORDER';
ALTER TABLE order_support_tickets ADD COLUMN IF NOT EXISTS target_partner_id TEXT REFERENCES delivery_partner_directory(id) ON DELETE SET NULL;
ALTER TABLE order_support_tickets ADD COLUMN IF NOT EXISTS assigned_agent_id TEXT REFERENCES users(id) ON DELETE SET NULL;
ALTER TABLE order_support_tickets ADD COLUMN IF NOT EXISTS conversation_id TEXT;

ALTER TABLE support_ticket_events DROP CONSTRAINT IF EXISTS support_ticket_events_actor_type_check;
ALTER TABLE support_ticket_events ADD CONSTRAINT support_ticket_events_actor_type_check CHECK (actor_type IN ('CUSTOMER', 'RESTAURANT', 'SYSTEM', 'AGENT', 'MANAGER'));

ALTER TABLE payment_transactions ADD COLUMN IF NOT EXISTS checkout_snapshot_json TEXT NOT NULL DEFAULT '{}';
ALTER TABLE payment_transactions ADD COLUMN IF NOT EXISTS cart_fingerprint TEXT NOT NULL DEFAULT '';
ALTER TABLE payment_transactions ADD COLUMN IF NOT EXISTS payment_classification TEXT NOT NULL DEFAULT 'SIMULATED';
ALTER TABLE payment_transactions ADD COLUMN IF NOT EXISTS is_simulated INTEGER NOT NULL DEFAULT 1;
ALTER TABLE payment_transactions ADD COLUMN IF NOT EXISTS reconciliation_status TEXT NOT NULL DEFAULT 'NONE';
ALTER TABLE payment_transactions ADD COLUMN IF NOT EXISTS reconciliation_note TEXT NOT NULL DEFAULT '';
ALTER TABLE payment_transactions ADD COLUMN IF NOT EXISTS idempotency_key TEXT;
ALTER TABLE payment_transactions DROP CONSTRAINT IF EXISTS payment_transactions_status_check;
ALTER TABLE payment_transactions ADD CONSTRAINT payment_transactions_status_check CHECK (status IN ('CREATED', 'VERIFYING', 'PAID', 'PAID_FULFILLMENT_FAILED', 'FAILED', 'CANCELLED'));

ALTER TABLE orders ADD COLUMN IF NOT EXISTS payment_transaction_id TEXT;
ALTER TABLE orders ADD COLUMN IF NOT EXISTS scheduled_run_id TEXT;
ALTER TABLE orders ADD COLUMN IF NOT EXISTS is_simulated_payment INTEGER NOT NULL DEFAULT 1;
CREATE UNIQUE INDEX IF NOT EXISTS idx_orders_payment_tx_unique ON orders(payment_transaction_id) WHERE payment_transaction_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS idx_orders_scheduled_run_unique ON orders(scheduled_run_id) WHERE scheduled_run_id IS NOT NULL;

ALTER TABLE genie_pending_actions ADD COLUMN IF NOT EXISTS payload_hash TEXT NOT NULL DEFAULT '';

ALTER TABLE order_support_tickets ADD COLUMN IF NOT EXISTS idempotency_key TEXT;
ALTER TABLE order_support_tickets ADD COLUMN IF NOT EXISTS evidence_json TEXT NOT NULL DEFAULT '{}';
ALTER TABLE order_support_tickets ADD COLUMN IF NOT EXISTS conversation_summary TEXT NOT NULL DEFAULT '';
ALTER TABLE order_support_tickets DROP CONSTRAINT IF EXISTS order_support_tickets_issue_category_check;
ALTER TABLE order_support_tickets ADD CONSTRAINT order_support_tickets_issue_category_check CHECK (issue_category IN ('FOOD_QUALITY', 'MISSING_ITEM', 'MISSING_ORDER', 'CANCELLED_ORDER', 'DAMAGED_PACKAGING', 'WRONG_ORDER', 'LATE_DELIVERY', 'UNSAFE_FOOD', 'RESTAURANT_BEHAVIOUR', 'DELIVERY_PARTNER_BEHAVIOUR', 'OTHER'));
ALTER TABLE order_support_tickets DROP CONSTRAINT IF EXISTS order_support_tickets_requested_resolution_check;
ALTER TABLE order_support_tickets ADD CONSTRAINT order_support_tickets_requested_resolution_check CHECK (requested_resolution IN ('REFUND', 'PARTIAL_REFUND', 'RETURN', 'REPLACEMENT', 'QUALITY_AUDIT', 'FORMAL_WARNING', 'LEGAL_REVIEW'));
CREATE UNIQUE INDEX IF NOT EXISTS idx_support_tickets_idempotency ON order_support_tickets(user_id, idempotency_key) WHERE idempotency_key IS NOT NULL;
"""


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, ddl: str) -> None:
    cols = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")


def _migrate_orders_table_if_needed(conn: sqlite3.Connection) -> None:
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'orders'"
    ).fetchone()
    if row is None or not row["sql"]:
        return
    if "ORDER_READY" in row["sql"]:
        return

    existing_cols = {
        r["name"] for r in conn.execute("PRAGMA table_info(orders)").fetchall()
    }
    base_cols = [
        "id", "user_id", "restaurant_id", "address_snapshot_json", "items_snapshot_json",
        "item_total", "delivery_fee", "platform_fee", "tax_amount", "discount_amount",
        "tip_amount", "grand_total", "coupon_code", "payment_method",
        "cooking_instructions", "opt_out_cutlery", "status", "assigned_partner_id",
        "placed_at", "updated_at",
    ]
    copy_cols = [c for c in base_cols if c in existing_cols]
    col_list = ", ".join(copy_cols)

    conn.execute("PRAGMA foreign_keys=OFF;")
    try:
        conn.execute("DROP TABLE IF EXISTS orders_new")
        conn.execute(
            """
            CREATE TABLE orders_new (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                restaurant_id TEXT NOT NULL REFERENCES restaurants(id),
                address_snapshot_json TEXT NOT NULL,
                items_snapshot_json TEXT NOT NULL,
                item_total INTEGER NOT NULL,
                delivery_fee INTEGER NOT NULL,
                platform_fee INTEGER NOT NULL,
                tax_amount INTEGER NOT NULL,
                discount_amount INTEGER NOT NULL,
                tip_amount INTEGER NOT NULL,
                grand_total INTEGER NOT NULL,
                coupon_code TEXT,
                payment_method TEXT NOT NULL,
                transaction_id TEXT NOT NULL DEFAULT '',
                invoice_number TEXT NOT NULL DEFAULT '',
                invoice_generated_at TEXT,
                cooking_instructions TEXT NOT NULL DEFAULT '',
                opt_out_cutlery INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL CHECK (status IN ('CONFIRMED', 'PREPARING', 'PACKED', 'ORDER_READY', 'PICKED_UP', 'ON_THE_WAY', 'DELIVERED', 'CANCELLED')),
                assigned_partner_id TEXT REFERENCES delivery_partner_directory(id),
                handled_by_user_id TEXT REFERENCES users(id),
                packed_at TEXT,
                ready_at TEXT,
                picked_up_at TEXT,
                delivered_at TEXT,
                settlement_status TEXT NOT NULL DEFAULT 'PENDING',
                stock_state TEXT NOT NULL DEFAULT 'NONE',
                dispatch_status TEXT NOT NULL DEFAULT 'ASSIGNED',
                waitlist_reason TEXT NOT NULL DEFAULT '',
                assigned_at TEXT,
                partner_payout_amount INTEGER NOT NULL DEFAULT 0,
                estimated_delivery_mins INTEGER NOT NULL DEFAULT 28,
                placed_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(f"INSERT INTO orders_new ({col_list}) SELECT {col_list} FROM orders")
        conn.execute("DROP TABLE orders")
        conn.execute("ALTER TABLE orders_new RENAME TO orders")
    finally:
        conn.execute("PRAGMA foreign_keys=ON;")


def _migrate_payment_transactions_table_if_needed(conn: sqlite3.Connection) -> None:
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'payment_transactions'"
    ).fetchone()
    if row is None or not row["sql"] or "PAID_FULFILLMENT_FAILED" in row["sql"]:
        return
    cols = [
        "id", "user_id", "order_id", "gateway", "mode", "razorpay_order_id",
        "razorpay_payment_id", "razorpay_signature", "amount_paise", "currency",
        "payment_method", "status", "address_id", "item_allergen_notes_json",
        "checkout_snapshot_json", "cart_fingerprint", "payment_classification",
        "is_simulated", "reconciliation_status", "reconciliation_note",
        "idempotency_key", "failure_reason", "created_at", "verified_at", "updated_at",
    ]
    existing = {r["name"] for r in conn.execute("PRAGMA table_info(payment_transactions)").fetchall()}
    copy_cols = ", ".join(c for c in cols if c in existing)
    conn.execute("PRAGMA foreign_keys=OFF;")
    try:
        conn.execute("DROP TABLE IF EXISTS payment_transactions_new")
        conn.execute(
            """
            CREATE TABLE payment_transactions_new (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                order_id TEXT REFERENCES orders(id) ON DELETE SET NULL,
                gateway TEXT NOT NULL DEFAULT 'RAZORPAY',
                mode TEXT NOT NULL CHECK (mode IN ('RAZORPAY_TEST', 'TEST_PORTAL')),
                razorpay_order_id TEXT UNIQUE NOT NULL,
                razorpay_payment_id TEXT,
                razorpay_signature TEXT,
                amount_paise INTEGER NOT NULL CHECK (amount_paise > 0),
                currency TEXT NOT NULL DEFAULT 'INR',
                payment_method TEXT NOT NULL DEFAULT 'RAZORPAY',
                status TEXT NOT NULL CHECK (status IN ('CREATED', 'VERIFYING', 'PAID', 'PAID_FULFILLMENT_FAILED', 'FAILED', 'CANCELLED')),
                address_id TEXT NOT NULL,
                item_allergen_notes_json TEXT NOT NULL DEFAULT '{}',
                checkout_snapshot_json TEXT NOT NULL DEFAULT '{}',
                cart_fingerprint TEXT NOT NULL DEFAULT '',
                payment_classification TEXT NOT NULL DEFAULT 'SIMULATED',
                is_simulated INTEGER NOT NULL DEFAULT 1,
                reconciliation_status TEXT NOT NULL DEFAULT 'NONE',
                reconciliation_note TEXT NOT NULL DEFAULT '',
                idempotency_key TEXT,
                failure_reason TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                verified_at TEXT,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(f"INSERT INTO payment_transactions_new ({copy_cols}) SELECT {copy_cols} FROM payment_transactions")
        conn.execute("DROP TABLE payment_transactions")
        conn.execute("ALTER TABLE payment_transactions_new RENAME TO payment_transactions")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_payment_transactions_user_id ON payment_transactions(user_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_payment_transactions_order_id ON payment_transactions(order_id)")
    finally:
        conn.execute("PRAGMA foreign_keys=ON;")


def _migrate_support_tickets_table_if_needed(conn: sqlite3.Connection) -> None:
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'order_support_tickets'"
    ).fetchone()
    if row is None or not row["sql"] or "UNSAFE_FOOD" in row["sql"]:
        return
    cols = [
        "id", "order_id", "user_id", "restaurant_id", "subject", "issue_category",
        "requested_resolution", "description", "raw_message", "status",
        "resolution_note", "filed_by_user_id", "target_type", "target_partner_id",
        "assigned_agent_id", "conversation_id", "idempotency_key", "evidence_json",
        "conversation_summary", "created_at", "updated_at", "resolved_at",
    ]
    existing = {r["name"] for r in conn.execute("PRAGMA table_info(order_support_tickets)").fetchall()}
    copy_cols = ", ".join(c for c in cols if c in existing)
    conn.execute("PRAGMA foreign_keys=OFF;")
    try:
        conn.execute("DROP TABLE IF EXISTS order_support_tickets_new")
        conn.execute(
            """
            CREATE TABLE order_support_tickets_new (
                id TEXT PRIMARY KEY,
                order_id TEXT REFERENCES orders(id) ON DELETE CASCADE,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                restaurant_id TEXT REFERENCES restaurants(id) ON DELETE CASCADE,
                subject TEXT NOT NULL DEFAULT '',
                issue_category TEXT NOT NULL CHECK (issue_category IN ('FOOD_QUALITY', 'MISSING_ITEM', 'MISSING_ORDER', 'CANCELLED_ORDER', 'DAMAGED_PACKAGING', 'WRONG_ORDER', 'LATE_DELIVERY', 'UNSAFE_FOOD', 'RESTAURANT_BEHAVIOUR', 'DELIVERY_PARTNER_BEHAVIOUR', 'OTHER')),
                requested_resolution TEXT NOT NULL CHECK (requested_resolution IN ('REFUND', 'PARTIAL_REFUND', 'RETURN', 'REPLACEMENT', 'QUALITY_AUDIT', 'FORMAL_WARNING', 'LEGAL_REVIEW')),
                description TEXT NOT NULL,
                raw_message TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'IN_REVIEW', 'RESOLVED')),
                resolution_note TEXT NOT NULL DEFAULT '',
                filed_by_user_id TEXT REFERENCES users(id) ON DELETE SET NULL,
                target_type TEXT NOT NULL DEFAULT 'ORDER',
                target_partner_id TEXT REFERENCES delivery_partner_directory(id) ON DELETE SET NULL,
                assigned_agent_id TEXT REFERENCES users(id) ON DELETE SET NULL,
                conversation_id TEXT,
                idempotency_key TEXT,
                evidence_json TEXT NOT NULL DEFAULT '{}',
                conversation_summary TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                resolved_at TEXT
            )
            """
        )
        conn.execute(f"INSERT INTO order_support_tickets_new ({copy_cols}) SELECT {copy_cols} FROM order_support_tickets")
        conn.execute("DROP TABLE order_support_tickets")
        conn.execute("ALTER TABLE order_support_tickets_new RENAME TO order_support_tickets")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_order_support_tickets_user_id ON order_support_tickets(user_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_order_support_tickets_order_id ON order_support_tickets(order_id)")
    finally:
        conn.execute("PRAGMA foreign_keys=ON;")


def init_db() -> None:
    if using_postgres():
        with get_connection() as conn:
            conn.executescript(POSTGRES_SCHEMA_SQL)
            conn.executescript(POSTGRES_ALTER_MIGRATIONS_SQL)
        return

    with get_connection() as conn:
        conn.executescript(SCHEMA_SQL)
        _ensure_column(conn, "customer_profiles", "allergen_ingredients_json", "TEXT NOT NULL DEFAULT '[]'")
        _ensure_column(conn, "cart_items", "allergen_note", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "restaurants", "credited_balance", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "restaurants", "commission_rate_pct", "INTEGER NOT NULL DEFAULT 12")
        _ensure_column(conn, "restaurants", "prep_sla_mins", "INTEGER NOT NULL DEFAULT 20")
        _ensure_column(conn, "menu_items", "food_cost_pct", "INTEGER NOT NULL DEFAULT 36")
        _ensure_column(conn, "menu_items", "fiber_g", "INTEGER NOT NULL DEFAULT 3")
        _ensure_column(conn, "menu_items", "serving_weight_g", "INTEGER NOT NULL DEFAULT 250")
        _ensure_column(conn, "menu_items", "dietary_tags_json", "TEXT NOT NULL DEFAULT '[]'")
        _ensure_column(conn, "menu_items", "nutrition_source", "TEXT NOT NULL DEFAULT 'AI Agent · IFCT & USDA Culinary Reference'")
        _ensure_column(conn, "menu_items", "stock_quantity", "INTEGER NOT NULL DEFAULT 35")
        _ensure_column(conn, "menu_items", "reserved_quantity", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "menu_items", "opening_stock_quantity", "INTEGER NOT NULL DEFAULT 35")
        _ensure_column(conn, "menu_items", "picked_up_count", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "menu_items", "manual_out_of_stock", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "menu_items", "last_stocked_at", "TEXT")
        _migrate_orders_table_if_needed(conn)
        _ensure_column(conn, "orders", "handled_by_user_id", "TEXT REFERENCES users(id)")
        _ensure_column(conn, "orders", "packed_at", "TEXT")
        _ensure_column(conn, "orders", "ready_at", "TEXT")
        _ensure_column(conn, "orders", "picked_up_at", "TEXT")
        _ensure_column(conn, "orders", "delivered_at", "TEXT")
        _ensure_column(conn, "orders", "settlement_status", "TEXT NOT NULL DEFAULT 'PENDING'")
        _ensure_column(conn, "orders", "stock_state", "TEXT NOT NULL DEFAULT 'NONE'")
        _ensure_column(conn, "orders", "dispatch_status", "TEXT NOT NULL DEFAULT 'ASSIGNED'")
        _ensure_column(conn, "orders", "waitlist_reason", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "orders", "assigned_at", "TEXT")
        _ensure_column(conn, "orders", "partner_payout_amount", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "orders", "estimated_delivery_mins", "INTEGER NOT NULL DEFAULT 28")
        _ensure_column(conn, "orders", "transaction_id", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "orders", "invoice_number", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "orders", "invoice_generated_at", "TEXT")
        _ensure_column(conn, "delivery_partner_directory", "user_id", "TEXT")
        _ensure_column(conn, "delivery_partner_directory", "rating", "REAL NOT NULL DEFAULT 4.8")
        _ensure_column(conn, "delivery_partner_directory", "rating_count", "INTEGER NOT NULL DEFAULT 120")
        _ensure_column(conn, "delivery_partner_directory", "availability_status", "TEXT NOT NULL DEFAULT 'AVAILABLE'")
        _ensure_column(conn, "delivery_partner_directory", "current_lat", "REAL NOT NULL DEFAULT 12.9716")
        _ensure_column(conn, "delivery_partner_directory", "current_lng", "REAL NOT NULL DEFAULT 77.6412")
        _ensure_column(conn, "delivery_partner_directory", "location_updated_at", "TEXT")
        _ensure_column(conn, "restaurant_business_days", "opening_stock_recorded_at", "TEXT")
        _ensure_column(conn, "restaurant_business_days", "opening_stock_by_user_id", "TEXT REFERENCES users(id)")
        _ensure_column(conn, "restaurant_reviews", "user_id", "TEXT")
        _ensure_column(conn, "restaurant_reviews", "menu_item_id", "TEXT")
        _ensure_column(conn, "restaurant_reviews", "raw_comment", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "order_support_tickets", "subject", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "order_support_tickets", "resolution_note", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "order_support_tickets", "resolved_at", "TEXT")
        _ensure_column(conn, "order_support_tickets", "filed_by_user_id", "TEXT REFERENCES users(id)")
        _ensure_column(conn, "order_support_tickets", "target_type", "TEXT NOT NULL DEFAULT 'ORDER'")
        _ensure_column(conn, "order_support_tickets", "target_partner_id", "TEXT REFERENCES delivery_partner_directory(id)")
        _ensure_column(conn, "order_support_tickets", "assigned_agent_id", "TEXT REFERENCES users(id)")
        _ensure_column(conn, "order_support_tickets", "conversation_id", "TEXT")
        _ensure_column(conn, "order_support_tickets", "idempotency_key", "TEXT")
        _ensure_column(conn, "order_support_tickets", "evidence_json", "TEXT NOT NULL DEFAULT '{}'")
        _ensure_column(conn, "order_support_tickets", "conversation_summary", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "genie_pending_actions", "payload_hash", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "orders", "payment_transaction_id", "TEXT")
        _ensure_column(conn, "orders", "scheduled_run_id", "TEXT")
        _ensure_column(conn, "orders", "is_simulated_payment", "INTEGER NOT NULL DEFAULT 1")
        _ensure_column(conn, "payment_transactions", "checkout_snapshot_json", "TEXT NOT NULL DEFAULT '{}'")
        _ensure_column(conn, "payment_transactions", "cart_fingerprint", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "payment_transactions", "payment_classification", "TEXT NOT NULL DEFAULT 'SIMULATED'")
        _ensure_column(conn, "payment_transactions", "is_simulated", "INTEGER NOT NULL DEFAULT 1")
        _ensure_column(conn, "payment_transactions", "reconciliation_status", "TEXT NOT NULL DEFAULT 'NONE'")
        _ensure_column(conn, "payment_transactions", "reconciliation_note", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "payment_transactions", "idempotency_key", "TEXT")
        _migrate_payment_transactions_table_if_needed(conn)
        _migrate_support_tickets_table_if_needed(conn)
        _ensure_column(conn, "restaurants", "image_url", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "menu_items", "image_url", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "users", "google_sub", "TEXT")
        _ensure_column(conn, "users", "auth_provider", "TEXT NOT NULL DEFAULT 'PASSWORD'")
        _ensure_column(conn, "users", "avatar_url", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "users", "email_verified", "INTEGER NOT NULL DEFAULT 0")
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_google_sub ON users(google_sub) WHERE google_sub IS NOT NULL"
        )
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_orders_payment_tx_unique ON orders(payment_transaction_id) WHERE payment_transaction_id IS NOT NULL"
        )
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_orders_scheduled_run_unique ON orders(scheduled_run_id) WHERE scheduled_run_id IS NOT NULL"
        )
        conn.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_support_tickets_idempotency ON order_support_tickets(user_id, idempotency_key) WHERE idempotency_key IS NOT NULL"
        )
