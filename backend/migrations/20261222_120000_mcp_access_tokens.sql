-- Twiggy PostgreSQL migration: Personal revocable MCP access tokens
-- Strictly scoped to the customer MCP server endpoints and never valid as portal bearer tokens.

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
