"use client";

import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import { ChevronDownIcon, ShieldCheckIcon } from "@/components/customer/icons";
import type {
  McpAccessTokenCreatedDto,
  McpAccessTokenDto,
  McpAgentChatResponse,
  McpAgentProvider,
  McpClientConfigsResponse,
  McpClientTarget,
} from "@/types/customer";

const AGENT_TABS: { id: McpAgentProvider; label: string; samplePrompt: string }[] = [
  {
    id: "claude",
    label: "Claude",
    samplePrompt: "Find top-rated vegetarian restaurants near me.",
  },
  {
    id: "gemini",
    label: "Gemini",
    samplePrompt: "Show my current cart and available coupons.",
  },
  {
    id: "openai",
    label: "OpenAI ChatGPT",
    samplePrompt: "Track my latest order and share its status.",
  },
];

function interpolateToken(value: unknown, liveToken: string | null): string {
  const raw = typeof value === "string" ? value : JSON.stringify(value, null, 2);
  if (!liveToken) return raw;
  return raw.replaceAll("YOUR_TWIGGY_MCP_TOKEN", liveToken);
}

export function McpConnectorsHub() {
  const { token: authToken } = useAuth();
  const [activeAgent, setActiveAgent] = useState<McpAgentProvider>("claude");
  const [tokens, setTokens] = useState<McpAccessTokenDto[]>([]);
  const [configs, setConfigs] = useState<McpClientConfigsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showSetupConfigs, setShowSetupConfigs] = useState(false);

  // Token creation form
  const [tokenName, setTokenName] = useState("My AI Assistant");
  const [clientTarget, setClientTarget] = useState<McpClientTarget>("CLAUDE");
  const [creatingToken, setCreatingToken] = useState(false);
  const [newlyCreatedToken, setNewlyCreatedToken] = useState<McpAccessTokenCreatedDto | null>(null);
  const [revokingId, setRevokingId] = useState<string | null>(null);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  // Interactive test runner state per agent
  const [promptByAgent, setPromptByAgent] = useState<Record<McpAgentProvider, string>>({
    claude: AGENT_TABS[0].samplePrompt,
    gemini: AGENT_TABS[1].samplePrompt,
    openai: AGENT_TABS[2].samplePrompt,
  });
  const [runningAgent, setRunningAgent] = useState<McpAgentProvider | null>(null);
  const [runErrorByAgent, setRunErrorByAgent] = useState<Partial<Record<McpAgentProvider, string>>>({});
  const [runResultByAgent, setRunResultByAgent] = useState<
    Partial<Record<McpAgentProvider, McpAgentChatResponse>>
  >({});

  const loadData = useCallback(async () => {
    if (!authToken) return;
    setLoading(true);
    setError(null);
    try {
      const [tokenRows, configPayload] = await Promise.all([
        apiFetch<McpAccessTokenDto[]>("/api/customer/mcp/tokens", { token: authToken }),
        apiFetch<McpClientConfigsResponse>("/api/customer/mcp/clients/configs", {
          token: authToken,
        }),
      ]);
      setTokens(tokenRows);
      setConfigs(configPayload);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load MCP settings.");
    } finally {
      setLoading(false);
    }
  }, [authToken]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const copyText = async (key: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(key);
      window.setTimeout(() => setCopiedKey((prev) => (prev === key ? null : prev)), 2000);
    } catch {
      setCopiedKey(null);
    }
  };

  const handleCreateToken = async (e: FormEvent) => {
    e.preventDefault();
    if (!authToken || !tokenName.trim()) return;
    setCreatingToken(true);
    setError(null);
    try {
      const created = await apiFetch<McpAccessTokenCreatedDto>("/api/customer/mcp/tokens", {
        method: "POST",
        token: authToken,
        body: JSON.stringify({
          name: tokenName.trim(),
          client_target: clientTarget,
          expires_in_days: 90,
        }),
      });
      setNewlyCreatedToken(created);
      setTokens((prev) => [
        {
          id: created.id,
          name: created.name,
          client_target: created.client_target,
          token_prefix: created.token_prefix,
          created_at: created.created_at,
          expires_at: created.expires_at,
          last_used_at: created.last_used_at,
          revoked_at: created.revoked_at,
          is_active: created.is_active,
        },
        ...prev,
      ]);
      setTokenName("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate MCP token.");
    } finally {
      setCreatingToken(false);
    }
  };

  const handleRevokeToken = async (tokenId: string) => {
    if (!authToken) return;
    setRevokingId(tokenId);
    setError(null);
    try {
      const updated = await apiFetch<McpAccessTokenDto>(`/api/customer/mcp/tokens/${tokenId}`, {
        method: "DELETE",
        token: authToken,
      });
      setTokens((prev) => prev.map((t) => (t.id === tokenId ? updated : t)));
      if (newlyCreatedToken?.id === tokenId) {
        setNewlyCreatedToken(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to revoke MCP token.");
    } finally {
      setRevokingId(null);
    }
  };

  const handleRunTest = async (provider: McpAgentProvider) => {
    if (!authToken) return;
    const message = promptByAgent[provider].trim();
    if (!message) return;
    setRunningAgent(provider);
    setRunErrorByAgent((prev) => ({ ...prev, [provider]: undefined }));
    try {
      const result = await apiFetch<McpAgentChatResponse>(
        `/api/customer/mcp/clients/${provider}/chat`,
        {
          method: "POST",
          token: authToken,
          body: JSON.stringify({ message }),
        },
      );
      setRunResultByAgent((prev) => ({ ...prev, [provider]: result }));
    } catch (err) {
      setRunErrorByAgent((prev) => ({
        ...prev,
        [provider]: err instanceof Error ? err.message : "Assistant request failed.",
      }));
    } finally {
      setRunningAgent(null);
    }
  };

  const liveTokenValue = newlyCreatedToken?.token ?? null;
  const activeProviderInfo = configs?.providers[activeAgent] ?? null;
  const activeTokenCount = useMemo(() => tokens.filter((t) => t.is_active).length, [tokens]);

  const snippetBlocks = useMemo(() => {
    if (!configs) return [];
    if (activeAgent === "claude") {
      return [
        {
          key: "claude_desktop",
          title: "Claude Desktop (claude_desktop_config.json)",
          content: interpolateToken(configs.configs.claude_desktop, liveTokenValue),
        },
        {
          key: "claude_code",
          title: "Claude Code (.mcp.json)",
          content: interpolateToken(configs.configs.claude_code, liveTokenValue),
        },
        {
          key: "claude_cli",
          title: "Twiggy Claude CLI Runner",
          content: interpolateToken(configs.cli_commands.claude, liveTokenValue),
        },
      ];
    }
    if (activeAgent === "gemini") {
      return [
        {
          key: "gemini_cli",
          title: "Gemini CLI (.gemini/settings.json)",
          content: interpolateToken(configs.configs.gemini_cli, liveTokenValue),
        },
        {
          key: "gemini_cli_cmd",
          title: "Twiggy Gemini CLI Runner",
          content: interpolateToken(configs.cli_commands.gemini, liveTokenValue),
        },
      ];
    }
    return [
      {
        key: "openai_chatgpt",
        title: "ChatGPT Connector & OpenAI Responses Config",
        content: interpolateToken(configs.configs.openai_chatgpt, liveTokenValue),
      },
      {
        key: "openai_openapi",
        title: "Custom GPT Actions Schema Reference",
        content: configs.openai_openapi_url,
      },
      {
        key: "openai_cli_cmd",
        title: "Twiggy OpenAI CLI Runner",
        content: interpolateToken(configs.cli_commands.openai, liveTokenValue),
      },
    ];
  }, [activeAgent, configs, liveTokenValue]);

  return (
    <section
      id="mcp-settings"
      className="mcp-hub"
      data-testid="mcp-connectors-hub"
      aria-label="In-App MCP Settings"
    >
      <div className="mcp-hub-header">
        <div>
          <h2>MCP Assistant Settings</h2>
          <p className="muted-copy" style={{ marginTop: 4, fontSize: 13.5, lineHeight: 1.5, maxWidth: "66ch" }}>
            Manage personal MCP access directly inside Twiggy. Run connected assistants for{" "}
            <strong>Claude</strong>, <strong>Gemini</strong>, and <strong>OpenAI ChatGPT</strong>{" "}
            with strict account isolation and explicit approval gates on orders and cancellations.
          </p>
        </div>
      </div>

      {/* Clean In-App Status Summary (zero raw endpoint URLs in the header) */}
      <div className="mcp-status-strip" aria-label="MCP status summary">
        <span className="mcp-summary-pill active num">
          <ShieldCheckIcon size={14} />
          {activeTokenCount} Active Token{activeTokenCount === 1 ? "" : "s"}
        </span>
        <span className="mcp-summary-pill num">
          {configs?.tool_count ?? 14} Scoped Customer Tools
        </span>
        <span className="mcp-summary-pill">
          Order Approval Gate Active
        </span>
      </div>

      {error && (
        <div className="mcp-hub-error" role="alert">
          {error}
        </div>
      )}

      {/* In-App Assistant Selector & Test Console (Primary Focus) */}
      <div className="surface-card mcp-hub-card">
        <div className="mcp-hub-card-head">
          <h3>Connected AI Assistants</h3>
          <span className="muted-copy" style={{ fontSize: 12.5 }}>
            Test directly inside Twiggy without leaving the app
          </span>
        </div>

        <div className="mcp-agent-tabs" role="tablist" aria-label="MCP Assistant Providers">
          {AGENT_TABS.map((tab) => {
            const pInfo = configs?.providers[tab.id];
            return (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={activeAgent === tab.id}
                className={`chip mcp-agent-tab${activeAgent === tab.id ? " active" : ""}`}
                onClick={() => setActiveAgent(tab.id)}
              >
                <span>{tab.label}</span>
                {pInfo && (
                  <span
                    className={`mcp-dot${pInfo.configured ? " online" : ""}`}
                    title={pInfo.configured ? "Ready for in-app testing" : `${pInfo.env_key} not set`}
                  />
                )}
              </button>
            );
          })}
        </div>

        {activeProviderInfo && (
          <div className="mcp-provider-status-row">
            <div>
              <strong>{activeProviderInfo.label}</strong>
              <span className="muted-copy" style={{ fontSize: 13, marginLeft: 8 }}>
                Model: <code>{activeProviderInfo.model}</code>
              </span>
            </div>
            <span
              className={`mcp-status-badge${activeProviderInfo.configured ? " active" : " neutral"}`}
            >
              {activeProviderInfo.configured
                ? "Ready for in-app testing"
                : `Configure ${activeProviderInfo.env_key} on server`}
            </span>
          </div>
        )}

        <div className="mcp-test-runner" style={{ borderTop: 0, paddingTop: 0 }}>
          <div className="mcp-test-form">
            <label htmlFor={`mcp-test-input-${activeAgent}`} className="sr-only">
              Test prompt for {activeAgent} MCP assistant
            </label>
            <input
              id={`mcp-test-input-${activeAgent}`}
              type="text"
              className="field-input"
              value={promptByAgent[activeAgent]}
              onChange={(e) =>
                setPromptByAgent((prev) => ({ ...prev, [activeAgent]: e.target.value }))
              }
              placeholder="Ask the assistant to browse food, check your cart, or track your order..."
            />
            <button
              type="button"
              className="btn-primary"
              disabled={runningAgent === activeAgent || !promptByAgent[activeAgent].trim()}
              onClick={() => void handleRunTest(activeAgent)}
            >
              {runningAgent === activeAgent
                ? "Running..."
                : `Run ${AGENT_TABS.find((t) => t.id === activeAgent)?.label}`}
            </button>
          </div>

          {runErrorByAgent[activeAgent] && (
            <div className="mcp-test-note" role="status">
              {runErrorByAgent[activeAgent]}
            </div>
          )}

          {runResultByAgent[activeAgent] && (
            <div className="mcp-test-output">
              <div className="mcp-test-output-head">
                <strong>
                  {runResultByAgent[activeAgent]!.provider} · {runResultByAgent[activeAgent]!.model}
                </strong>
                <span className="muted-copy num" style={{ fontSize: 12 }}>
                  MCP {runResultByAgent[activeAgent]!.protocol_version} ·{" "}
                  {runResultByAgent[activeAgent]!.rounds} round(s) ·{" "}
                  {runResultByAgent[activeAgent]!.tool_calls.length} tool call(s)
                </span>
              </div>
              <p className="mcp-test-reply">{runResultByAgent[activeAgent]!.reply}</p>
              {runResultByAgent[activeAgent]!.tool_calls.length > 0 && (
                <div className="mcp-trace-list">
                  {runResultByAgent[activeAgent]!.tool_calls.map((tc, idx) => (
                    <div key={`${tc.tool_name}-${idx}`} className="mcp-trace-item">
                      <span
                        className={`mcp-status-badge${tc.is_error ? " revoked" : " active"}`}
                      >
                        {tc.is_error ? "ERR" : "OK"}
                      </span>
                      <code>
                        {tc.tool_name}({JSON.stringify(tc.arguments)})
                      </code>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

        {/* Collapsible Desktop / CLI Configs — hidden by default so raw URLs/JSON never clutter the app */}
        <div className="mcp-advanced-wrap">
          <button
            type="button"
            className="mcp-advanced-toggle"
            aria-expanded={showSetupConfigs}
            onClick={() => setShowSetupConfigs((prev) => !prev)}
          >
            <span>
              {showSetupConfigs ? "Hide Desktop / CLI Setup Configs" : "Show Desktop / CLI Setup Configs"}
            </span>
            <ChevronDownIcon
              size={15}
              style={{
                transform: showSetupConfigs ? "rotate(180deg)" : "rotate(0deg)",
                transition: "transform 160ms ease",
              }}
            />
          </button>

          {showSetupConfigs && (
            <div className="mcp-snippets-grid" style={{ marginTop: 12 }}>
              {snippetBlocks.map((block) => (
                <div key={block.key} className="mcp-snippet-card">
                  <div className="mcp-snippet-head">
                    <span className="mcp-snippet-title">{block.title}</span>
                    <button
                      type="button"
                      className="btn-secondary mcp-copy-btn"
                      onClick={() => void copyText(block.key, block.content)}
                    >
                      {copiedKey === block.key ? "Copied" : "Copy"}
                    </button>
                  </div>
                  <pre className="mcp-code-block">{block.content}</pre>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Personal MCP Access Tokens */}
      <div className="surface-card mcp-hub-card">
        <div className="mcp-hub-card-head">
          <h3>Personal Access Tokens</h3>
          <span className="muted-copy" style={{ fontSize: 12.5 }}>
            SHA-256 hashed at rest · revocable anytime
          </span>
        </div>

        <form className="mcp-token-form" onSubmit={(e) => void handleCreateToken(e)}>
          <div className="field-group mcp-token-name">
            <label htmlFor="mcp-token-name">Token label</label>
            <input
              id="mcp-token-name"
              type="text"
              className="field-input"
              placeholder="e.g., Laptop Assistant"
              value={tokenName}
              onChange={(e) => setTokenName(e.target.value)}
              maxLength={80}
              required
            />
          </div>
          <div className="field-group mcp-token-target">
            <label htmlFor="mcp-client-target">Assistant</label>
            <select
              id="mcp-client-target"
              className="field-input"
              value={clientTarget}
              onChange={(e) => setClientTarget(e.target.value as McpClientTarget)}
            >
              <option value="CLAUDE">Claude</option>
              <option value="GEMINI">Gemini</option>
              <option value="OPENAI">OpenAI ChatGPT</option>
              <option value="ANY">Any MCP client</option>
            </select>
          </div>
          <button
            type="submit"
            className="btn-primary"
            disabled={creatingToken || !tokenName.trim()}
          >
            {creatingToken ? "Generating..." : "Generate Token"}
          </button>
        </form>

        {newlyCreatedToken && (
          <div className="mcp-token-reveal" data-testid="mcp-token-reveal">
            <div className="mcp-token-reveal-top">
              <strong>Copy your new token now (shown once)</strong>
              <button
                type="button"
                className="btn-secondary mcp-copy-btn"
                onClick={() => void copyText("new_token", newlyCreatedToken.token)}
              >
                {copiedKey === "new_token" ? "Copied" : "Copy Token"}
              </button>
            </div>
            <pre className="mcp-code-block">{newlyCreatedToken.token}</pre>
            <p className="muted-copy" style={{ margin: 0, fontSize: 12 }}>
              If you open Desktop / CLI Setup Configs above, this token is temporarily filled into the templates until you leave this page.
            </p>
          </div>
        )}

        <div className="mcp-token-list">
          {loading ? (
            <p className="muted-copy" style={{ fontSize: 13 }}>Loading tokens...</p>
          ) : tokens.length === 0 ? (
            <p className="muted-copy" style={{ fontSize: 13 }}>
              No MCP tokens created yet. Generate one above if you also want to connect a desktop or CLI assistant.
            </p>
          ) : (
            tokens.map((tok) => (
              <div key={tok.id} className="mcp-token-row">
                <div className="mcp-token-meta">
                  <div className="mcp-token-title">
                    <strong>{tok.name}</strong>
                    <span className="mcp-target-badge">{tok.client_target}</span>
                    <span
                      className={`mcp-status-badge${tok.is_active ? " active" : " revoked"}`}
                    >
                      {tok.is_active ? "Active" : "Revoked"}
                    </span>
                  </div>
                  <div className="muted-copy num" style={{ fontSize: 12 }}>
                    Prefix: <code>{tok.token_prefix}…</code>
                    {tok.last_used_at
                      ? ` · Last used ${new Date(tok.last_used_at).toLocaleDateString()}`
                      : " · Not used yet"}
                  </div>
                </div>
                {tok.is_active && (
                  <button
                    type="button"
                    className="btn-danger mcp-revoke-btn"
                    disabled={revokingId === tok.id}
                    onClick={() => void handleRevokeToken(tok.id)}
                  >
                    {revokingId === tok.id ? "Revoking..." : "Revoke"}
                  </button>
                )}
              </div>
            ))
          )}
        </div>
      </div>
    </section>
  );
}
