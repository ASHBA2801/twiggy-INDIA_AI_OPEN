-- Permission-gated Genie actions, enhanced food reviews, and order support tickets.

ALTER TABLE restaurant_reviews ADD COLUMN IF NOT EXISTS user_id TEXT REFERENCES users(id) ON DELETE SET NULL;
ALTER TABLE restaurant_reviews ADD COLUMN IF NOT EXISTS menu_item_id TEXT REFERENCES menu_items(id) ON DELETE SET NULL;
ALTER TABLE restaurant_reviews ADD COLUMN IF NOT EXISTS raw_comment TEXT NOT NULL DEFAULT '';

CREATE TABLE IF NOT EXISTS genie_pending_actions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    action_type TEXT NOT NULL,
    tool_name TEXT NOT NULL,
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    preview_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED', 'EXPIRED', 'SUPERSEDED')),
    result_json TEXT,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    resolved_at TEXT
);

CREATE TABLE IF NOT EXISTS order_support_tickets (
    id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    restaurant_id TEXT NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
    issue_category TEXT NOT NULL CHECK (issue_category IN ('FOOD_QUALITY', 'MISSING_ITEM', 'DAMAGED_PACKAGING', 'WRONG_ORDER', 'LATE_DELIVERY', 'OTHER')),
    requested_resolution TEXT NOT NULL CHECK (requested_resolution IN ('REFUND', 'REPLACEMENT', 'QUALITY_AUDIT')),
    description TEXT NOT NULL,
    raw_message TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'IN_REVIEW', 'RESOLVED')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
