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
