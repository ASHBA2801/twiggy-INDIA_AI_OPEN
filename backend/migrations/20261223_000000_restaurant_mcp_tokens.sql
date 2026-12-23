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
