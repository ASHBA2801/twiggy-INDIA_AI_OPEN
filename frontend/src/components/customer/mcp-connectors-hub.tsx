"use client";

import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import {
  CheckIcon,
  ChevronDownIcon,
  CopyIcon,
  DownloadIcon,
  LinkIcon,
  ShieldCheckIcon,
} from "@/components/customer/icons";
import type {
  McpAccessTokenCreatedDto,
  McpAccessTokenDto,
  McpAgentChatResponse,
  McpAgentProvider,
  McpClientConfigsResponse,
  McpClientTarget,
} from "@/types/customer";

type ChatGptSetupOption = "connectors" | "custom_gpt";

const SERVICE_TABS: {
  id: McpAgentProvider;
  label: string;
  target: McpClientTarget;
  shortHint: string;
  samplePrompt: string;
  tryPrompts: string[];
}[] = [
  {
    id: "openai",
    label: "ChatGPT",
    target: "OPENAI",
    shortHint: "Connectors or Custom GPT",
    samplePrompt: "Track my latest order and share its status.",
    tryPrompts: [
      "Find top-rated vegetarian restaurants near me on Twiggy.",
      "What is currently in my Twiggy cart and which coupon saves the most?",
      "Track my latest Twiggy order and tell me the status.",
    ],
  },
  {
    id: "gemini",
    label: "Google Gemini",
    target: "GEMINI",
    shortHint: "Connected Apps or CLI",
    samplePrompt: "Show my current cart and available coupons.",
    tryPrompts: [
      "Show my Twiggy cart and apply the best coupon if I ask.",
      "Suggest high-protein dishes under ₹350 on Twiggy.",
      "Where is my latest Twiggy order right now?",
    ],
  },
  {
    id: "claude",
    label: "Claude",
    target: "CLAUDE",
    shortHint: "Web, Desktop, or Code",
    samplePrompt: "Find top-rated vegetarian restaurants near me.",
    tryPrompts: [
      "Search pure-veg South Indian kitchens on Twiggy.",
      "Preview my Twiggy cart bill before I confirm an order.",
      "Check the status of my recent Twiggy orders.",
    ],
  },
];

function interpolateToken(value: unknown, liveToken: string | null): string {
  const raw = typeof value === "string" ? value : JSON.stringify(value, null, 2);
  if (!liveToken) return raw;
  return raw.replaceAll("YOUR_TWIGGY_MCP_TOKEN", liveToken);
}

function downloadJsonFile(filename: string, data: string) {
  const blob = new Blob([data], { type: "application/json;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}

function targetLabel(target: McpClientTarget): string {
  if (target === "OPENAI") return "ChatGPT";
  if (target === "GEMINI") return "Google Gemini";
  if (target === "CLAUDE") return "Claude";
  return "Any AI App";
}

export function McpConnectorsHub() {
  const { token: authToken } = useAuth();
  const [activeAgent, setActiveAgent] = useState<McpAgentProvider>("openai");
  const [chatGptOption, setChatGptOption] = useState<ChatGptSetupOption>("connectors");

  const [tokens, setTokens] = useState<McpAccessTokenDto[]>([]);
  const [configs, setConfigs] = useState<McpClientConfigsResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Quick-connect link generation & custom-label form
  const [creatingToken, setCreatingToken] = useState(false);
  const [newlyCreatedToken, setNewlyCreatedToken] = useState<McpAccessTokenCreatedDto | null>(null);
  const [showCustomTokenForm, setShowCustomTokenForm] = useState(false);
  const [tokenName, setTokenName] = useState("");
  const [clientTarget, setClientTarget] = useState<McpClientTarget>("OPENAI");
  const [revokingId, setRevokingId] = useState<string | null>(null);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  // Collapsible developer sandbox & raw Bearer configs
  const [showDeveloperTools, setShowDeveloperTools] = useState(false);
  const [promptByAgent, setPromptByAgent] = useState<Record<McpAgentProvider, string>>({
    openai: SERVICE_TABS[0].samplePrompt,
    gemini: SERVICE_TABS[1].samplePrompt,
    claude: SERVICE_TABS[2].samplePrompt,
  });
  const [runningAgent, setRunningAgent] = useState<McpAgentProvider | null>(null);
  const [runErrorByAgent, setRunErrorByAgent] = useState<Partial<Record<McpAgentProvider, string>>>({});
  const [runResultByAgent, setRunResultByAgent] = useState<
    Partial<Record<McpAgentProvider, McpAgentChatResponse>>
  >({});

  const activeService = useMemo(
    () => SERVICE_TABS.find((t) => t.id === activeAgent) ?? SERVICE_TABS[0],
    [activeAgent],
  );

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
      setError(err instanceof Error ? err.message : "Could not load AI assistant settings.");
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
      window.setTimeout(() => setCopiedKey((prev) => (prev === key ? null : prev)), 2200);
    } catch {
      setCopiedKey(null);
      setError("Could not copy automatically. Select the link text and copy it manually.");
    }
  };

  const mintToken = async (name: string, target: McpClientTarget) => {
    if (!authToken) return;
    setCreatingToken(true);
    setError(null);
    try {
      const created = await apiFetch<McpAccessTokenCreatedDto>("/api/customer/mcp/tokens", {
        method: "POST",
        token: authToken,
        body: JSON.stringify({
          name: name.trim(),
          client_target: target,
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
      setShowCustomTokenForm(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create your connection link.");
    } finally {
      setCreatingToken(false);
    }
  };

  const handleOneClickCreate = async () => {
    await mintToken(`${activeService.label} Quick Connect`, activeService.target);
  };

  const handleCustomCreate = async (e: FormEvent) => {
    e.preventDefault();
    if (!tokenName.trim()) return;
    await mintToken(tokenName, clientTarget);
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
      setError(err instanceof Error ? err.message : "Could not disconnect this link.");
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
  const quickConnect = configs?.quick_connect ?? null;
  const activeTokenCount = useMemo(() => tokens.filter((t) => t.is_active).length, [tokens]);
  const activeProviderInfo = configs?.providers[activeAgent] ?? null;

  const fallbackOrigin =
    typeof window !== "undefined" ? window.location.origin : "http://127.0.0.1:8000";
  const personalMcpUrl = liveTokenValue
    ? interpolateToken(
        quickConnect?.personal_mcp_url_template ??
          `${fallbackOrigin}/api/mcp/connect/YOUR_TWIGGY_MCP_TOKEN`,
        liveTokenValue,
      )
    : null;
  const personalOpenApiUrl = liveTokenValue
    ? interpolateToken(
        quickConnect?.personal_openai_openapi_url_template ??
          `${fallbackOrigin}/api/mcp/connect/YOUR_TWIGGY_MCP_TOKEN/openai/openapi.json`,
        liveTokenValue,
      )
    : null;
  const oneLineCommand = liveTokenValue && quickConnect
    ? interpolateToken(quickConnect.one_line_commands[activeAgent], liveTokenValue)
    : null;

  const advancedSnippets = useMemo(() => {
    if (!configs) return [];
    if (activeAgent === "claude") {
      return [
        {
          key: "claude_desktop",
          title: "Claude Desktop (local repo stdio bridge)",
          content: interpolateToken(configs.configs.claude_desktop, liveTokenValue),
        },
        {
          key: "claude_code",
          title: "Claude Code (.mcp.json with Bearer header)",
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
          title: "Gemini CLI (.gemini/settings.json with Bearer header)",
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
        title: "ChatGPT & OpenAI Responses API Config (Bearer header)",
        content: interpolateToken(configs.configs.openai_chatgpt, liveTokenValue),
      },
      {
        key: "openai_openapi",
        title: "Public OpenAPI 3.1.0 Schema URL",
        content: configs.openai_openapi_url,
      },
      {
        key: "openai_cli_cmd",
        title: "Twiggy OpenAI CLI Runner",
        content: interpolateToken(configs.cli_commands.openai, liveTokenValue),
      },
    ];
  }, [activeAgent, configs, liveTokenValue]);

  const handleDownloadClaudeDesktop = () => {
    if (!liveTokenValue || !quickConnect) return;
    const content = interpolateToken(quickConnect.portable_configs.claude_desktop, liveTokenValue);
    downloadJsonFile("claude_desktop_config.json", content);
  };

  const handleDownloadGeminiSettings = () => {
    if (!liveTokenValue || !quickConnect) return;
    const content = interpolateToken(quickConnect.portable_configs.gemini_cli, liveTokenValue);
    downloadJsonFile("settings.json", content);
  };

  return (
    <section
      id="mcp-settings"
      className="mcp-hub"
      data-testid="mcp-connectors-hub"
      aria-label="Connect ChatGPT, Gemini, and Claude"
    >
      <div className="mcp-hub-header">
        <div>
          <h2>Connect ChatGPT, Gemini &amp; Claude</h2>
          <p className="muted-copy" style={{ marginTop: 4, fontSize: 13.5, lineHeight: 1.5, maxWidth: "66ch" }}>
            No coding or header setup needed. Create one private link, paste it into your AI app,
            and ask it to browse menus, check your cart, or track orders. Orders and cancellations
            always ask for your confirmation first.
          </p>
        </div>
      </div>

      <div className="mcp-status-strip" aria-label="Connection safety summary">
        <span className="mcp-summary-pill active num">
          <ShieldCheckIcon size={14} />
          {activeTokenCount} Active Connection{activeTokenCount === 1 ? "" : "s"}
        </span>
        <span className="mcp-summary-pill">No Headers Needed</span>
        <span className="mcp-summary-pill">Orders Ask First</span>
      </div>

      {error && (
        <div className="mcp-hub-error" role="alert">
          {error}
        </div>
      )}

      {/* Primary 2-Step Citizen Setup Card */}
      <div className="surface-card mcp-hub-card">
        <div className="mcp-agent-tabs" role="tablist" aria-label="Choose your AI app">
          {SERVICE_TABS.map((tab) => (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={activeAgent === tab.id}
              className={`chip mcp-agent-tab${activeAgent === tab.id ? " active" : ""}`}
              onClick={() => {
                setActiveAgent(tab.id);
                setClientTarget(tab.target);
              }}
            >
              <span>{tab.label}</span>
            </button>
          ))}
        </div>

        {/* Step 1: 1-Click Private Link */}
        <div className="mcp-step-card">
          <div className="mcp-step-head">
            <span className="mcp-step-badge num">1</span>
            <div>
              <h3>Get your private {activeService.label} link</h3>
              <p className="muted-copy" style={{ margin: "2px 0 0", fontSize: 13 }}>
                Works directly in {activeService.shortHint} — no API keys or login headers to type.
              </p>
            </div>
          </div>

          {!newlyCreatedToken ? (
            <div className="mcp-one-click-row">
              <button
                type="button"
                className="btn-primary mcp-one-click-btn"
                data-testid="mcp-one-click-generate"
                disabled={creatingToken || loading}
                onClick={() => void handleOneClickCreate()}
              >
                <LinkIcon size={16} />
                {creatingToken
                  ? "Creating your private link..."
                  : `Create 1-Click Link for ${activeService.label}`}
              </button>
              <span className="muted-copy" style={{ fontSize: 12.5 }}>
                Lasts 90 days · disconnect anytime below
              </span>
            </div>
          ) : (
            <div className="mcp-token-reveal" data-testid="mcp-token-reveal">
              <div className="mcp-token-reveal-top">
                <strong style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                  <CheckIcon size={15} />
                  Your private link is ready (shown once)
                </strong>
                <button
                  type="button"
                  className="btn-link-subtle"
                  onClick={() => setNewlyCreatedToken(null)}
                >
                  Create another link
                </button>
              </div>

              {activeAgent === "openai" && chatGptOption === "custom_gpt" && personalOpenApiUrl ? (
                <>
                  <label htmlFor="mcp-openapi-link-box" className="mcp-link-field-label">
                    Custom GPT Import Link (paste into Import from URL)
                  </label>
                  <div className="mcp-link-copy-row">
                    <input
                      id="mcp-openapi-link-box"
                      type="text"
                      readOnly
                      className="field-input mcp-link-input"
                      value={personalOpenApiUrl}
                      onFocus={(e) => e.currentTarget.select()}
                    />
                    <button
                      type="button"
                      className="btn-primary mcp-copy-primary-btn"
                      data-testid="mcp-copy-personal-link"
                      onClick={() => void copyText("openapi_link", personalOpenApiUrl)}
                    >
                      {copiedKey === "openapi_link" ? (
                        <>
                          <CheckIcon size={15} />
                          Link Copied!
                        </>
                      ) : (
                        <>
                          <CopyIcon size={15} />
                          Copy Import Link
                        </>
                      )}
                    </button>
                  </div>
                </>
              ) : (
                <>
                  <label htmlFor="mcp-personal-link-box" className="mcp-link-field-label">
                    Personal Connection Link
                  </label>
                  <div className="mcp-link-copy-row">
                    <input
                      id="mcp-personal-link-box"
                      type="text"
                      readOnly
                      className="field-input mcp-link-input"
                      value={personalMcpUrl ?? ""}
                      onFocus={(e) => e.currentTarget.select()}
                    />
                    <button
                      type="button"
                      className="btn-primary mcp-copy-primary-btn"
                      data-testid="mcp-copy-personal-link"
                      onClick={() => personalMcpUrl && void copyText("personal_link", personalMcpUrl)}
                    >
                      {copiedKey === "personal_link" ? (
                        <>
                          <CheckIcon size={15} />
                          Link Copied!
                        </>
                      ) : (
                        <>
                          <CopyIcon size={15} />
                          Copy Connection Link
                        </>
                      )}
                    </button>
                  </div>
                </>
              )}

              {/* Service-specific 1-click extras */}
              <div className="mcp-helper-actions">
                {activeAgent === "openai" && personalOpenApiUrl && chatGptOption === "connectors" && (
                  <button
                    type="button"
                    className="btn-secondary mcp-helper-btn"
                    onClick={() => void copyText("openapi_link", personalOpenApiUrl)}
                  >
                    <CopyIcon size={14} />
                    {copiedKey === "openapi_link"
                      ? "Copied Custom GPT Link"
                      : "Copy Custom GPT Import Link"}
                  </button>
                )}

                {activeAgent === "claude" && quickConnect && (
                  <>
                    <button
                      type="button"
                      className="btn-secondary mcp-helper-btn"
                      onClick={handleDownloadClaudeDesktop}
                    >
                      <DownloadIcon size={14} />
                      Download Config File (Claude Free Desktop)
                    </button>
                    {oneLineCommand && (
                      <button
                        type="button"
                        className="btn-secondary mcp-helper-btn"
                        onClick={() => void copyText("one_line", oneLineCommand)}
                      >
                        <CopyIcon size={14} />
                        {copiedKey === "one_line"
                          ? "Command Copied!"
                          : "Copy 1-Line Terminal Command"}
                      </button>
                    )}
                  </>
                )}

                {activeAgent === "gemini" && quickConnect && (
                  <>
                    {oneLineCommand && (
                      <button
                        type="button"
                        className="btn-secondary mcp-helper-btn"
                        onClick={() => void copyText("one_line", oneLineCommand)}
                      >
                        <CopyIcon size={14} />
                        {copiedKey === "one_line"
                          ? "Command Copied!"
                          : "Copy 1-Line Terminal Command (Gemini CLI)"}
                      </button>
                    )}
                    <button
                      type="button"
                      className="btn-secondary mcp-helper-btn"
                      onClick={handleDownloadGeminiSettings}
                    >
                      <DownloadIcon size={14} />
                      Download settings.json
                    </button>
                  </>
                )}
              </div>

              <p className="mcp-safety-line">
                Treat this link like a private key — anyone with it can use your Twiggy customer
                tools. You can disconnect it in 1 click below anytime.
              </p>
            </div>
          )}

          {quickConnect?.is_local_url && (
            <div className="mcp-local-notice" role="note">
              <strong>You are viewing Twiggy on localhost.</strong> Desktop apps on this computer
              work right away, while cloud websites (chatgpt.com, gemini.google.com, claude.ai)
              need Twiggy opened on its public HTTPS website link.
            </div>
          )}
        </div>

        {/* Step 2: Plain-English 1-2-3 Checklist */}
        <div className="mcp-step-card">
          <div className="mcp-step-head">
            <span className="mcp-step-badge num">2</span>
            <div>
              <h3>Paste it into {activeService.label}</h3>
              <p className="muted-copy" style={{ margin: "2px 0 0", fontSize: 13 }}>
                Follow these three quick steps once and you are ready to order by chat.
              </p>
            </div>
          </div>

          {activeAgent === "openai" && (
            <>
              <div className="mcp-subtabs" role="tablist" aria-label="ChatGPT connection method">
                <button
                  type="button"
                  role="tab"
                  aria-selected={chatGptOption === "connectors"}
                  className={`chip mcp-subtab${chatGptOption === "connectors" ? " active" : ""}`}
                  onClick={() => setChatGptOption("connectors")}
                >
                  Option A: ChatGPT Connectors (Fastest)
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={chatGptOption === "custom_gpt"}
                  className={`chip mcp-subtab${chatGptOption === "custom_gpt" ? " active" : ""}`}
                  onClick={() => setChatGptOption("custom_gpt")}
                >
                  Option B: Custom GPT (Works on Standard Plus)
                </button>
              </div>

              {chatGptOption === "connectors" ? (
                <ol className="mcp-checklist">
                  <li>
                    Open <strong>ChatGPT</strong> → <strong>Settings → Apps &amp; Connectors</strong>{" "}
                    (turn on <em>Developer Mode</em> if you see the toggle).
                  </li>
                  <li>
                    Click <strong>Add custom MCP server (+)</strong>, name it <strong>Twiggy</strong>,
                    and paste your <strong>Personal Connection Link</strong> into{" "}
                    <strong>Server URL</strong>. Leave Authentication set to{" "}
                    <strong>No Authentication</strong>.
                  </li>
                  <li>
                    Click <strong>Create</strong>, then ask ChatGPT:{" "}
                    <em>&ldquo;Find top-rated vegetarian restaurants near me on Twiggy.&rdquo;</em>
                  </li>
                </ol>
              ) : (
                <ol className="mcp-checklist">
                  <li>
                    Open <strong>ChatGPT → Explore GPTs → Create → Configure</strong>, then scroll
                    to <strong>Actions → Create new action</strong>.
                  </li>
                  <li>
                    Click <strong>Import from URL</strong>, paste your{" "}
                    <strong>Custom GPT Import Link</strong> from Step 1, and click{" "}
                    <strong>Import</strong>. Leave Authentication set to <strong>None</strong>.
                  </li>
                  <li>
                    Click <strong>Create / Save</strong> with visibility set to{" "}
                    <strong>Only me</strong> so your private link stays just yours, then start
                    chatting.
                  </li>
                </ol>
              )}
            </>
          )}

          {activeAgent === "gemini" && (
            <ol className="mcp-checklist">
              <li>
                Open <strong>gemini.google.com</strong> (signed into your personal Google Account
                with Chat History turned on).
              </li>
              <li>
                Click <strong>Settings</strong> (bottom-left) → <strong>Connected Apps</strong> →{" "}
                <strong>Add Custom App</strong>.
              </li>
              <li>
                Paste your <strong>Personal Connection Link</strong> as the{" "}
                <strong>MCP Server URL</strong> and click <strong>Save</strong>.{" "}
                <span className="muted-copy">
                  Using Gemini CLI instead? Copy the 1-line terminal command in Step 1 and run it
                  once.
                </span>
              </li>
            </ol>
          )}

          {activeAgent === "claude" && (
            <ol className="mcp-checklist">
              <li>
                Open <strong>Claude</strong> (<strong>claude.ai</strong> or Claude Desktop) →{" "}
                <strong>Settings → Connectors</strong>.
              </li>
              <li>
                Click <strong>Add custom connector</strong>, type <strong>Twiggy</strong> as the
                Name, and paste your <strong>Personal Connection Link</strong> into{" "}
                <strong>Remote MCP Server URL</strong>.
              </li>
              <li>
                Click <strong>Add</strong> and start a chat!{" "}
                <span className="muted-copy">
                  Using Claude Desktop Free without Connectors? Click{" "}
                  <strong>Download Config File</strong> in Step 1, place{" "}
                  <code>claude_desktop_config.json</code> inside{" "}
                  <code>%APPDATA%\Claude</code> (Windows) or{" "}
                  <code>~/Library/Application Support/Claude</code> (Mac), and restart Claude.
                </span>
              </li>
            </ol>
          )}

          {/* 1-Tap Copy Example Prompts */}
          <div className="mcp-try-wrap">
            <span className="mcp-try-label">Try saying (tap to copy):</span>
            <div className="mcp-try-pills">
              {activeService.tryPrompts.map((prompt, idx) => {
                const key = `prompt_${activeAgent}_${idx}`;
                return (
                  <button
                    key={key}
                    type="button"
                    className="mcp-try-pill"
                    onClick={() => void copyText(key, prompt)}
                  >
                    {copiedKey === key ? <CheckIcon size={13} /> : <CopyIcon size={13} />}
                    <span>{copiedKey === key ? "Copied!" : prompt}</span>
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      </div>

      {/* Active Connections (1-Click Disconnect) */}
      <div className="surface-card mcp-hub-card">
        <div className="mcp-hub-card-head">
          <h3>Active Connections</h3>
          <button
            type="button"
            className="btn-link-subtle"
            onClick={() => setShowCustomTokenForm((prev) => !prev)}
          >
            {showCustomTokenForm ? "Cancel" : "+ Create link with custom label"}
          </button>
        </div>

        {showCustomTokenForm && (
          <form className="mcp-token-form" onSubmit={(e) => void handleCustomCreate(e)}>
            <div className="field-group mcp-token-name">
              <label htmlFor="mcp-token-name">Connection label</label>
              <input
                id="mcp-token-name"
                type="text"
                className="field-input"
                placeholder="e.g., Home Laptop"
                value={tokenName}
                onChange={(e) => setTokenName(e.target.value)}
                maxLength={80}
                required
              />
            </div>
            <div className="field-group mcp-token-target">
              <label htmlFor="mcp-client-target">AI App</label>
              <select
                id="mcp-client-target"
                className="field-input"
                value={clientTarget}
                onChange={(e) => setClientTarget(e.target.value as McpClientTarget)}
              >
                <option value="OPENAI">ChatGPT</option>
                <option value="GEMINI">Google Gemini</option>
                <option value="CLAUDE">Claude</option>
                <option value="ANY">Any AI app</option>
              </select>
            </div>
            <button
              type="submit"
              className="btn-primary"
              disabled={creatingToken || !tokenName.trim()}
            >
              {creatingToken ? "Creating..." : "Create Link"}
            </button>
          </form>
        )}

        <div className="mcp-token-list">
          {loading ? (
            <p className="muted-copy" style={{ fontSize: 13 }}>Loading connections...</p>
          ) : tokens.length === 0 ? (
            <p className="muted-copy" style={{ fontSize: 13 }}>
              No AI apps connected yet. Click the button in Step 1 above to create your first
              private link.
            </p>
          ) : (
            tokens.map((tok) => (
              <div key={tok.id} className="mcp-token-row">
                <div className="mcp-token-meta">
                  <div className="mcp-token-title">
                    <strong>{tok.name}</strong>
                    <span className="mcp-target-badge">{targetLabel(tok.client_target)}</span>
                    <span
                      className={`mcp-status-badge${tok.is_active ? " active" : " revoked"}`}
                    >
                      {tok.is_active ? "Active" : "Disconnected"}
                    </span>
                  </div>
                  <div className="muted-copy num" style={{ fontSize: 12 }}>
                    Key prefix: <code>{tok.token_prefix}…</code>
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
                    {revokingId === tok.id ? "Disconnecting..." : "Disconnect"}
                  </button>
                )}
              </div>
            ))
          )}
        </div>
      </div>

      {/* Collapsible Developer Sandbox & Advanced Bearer Configs */}
      <div className="surface-card mcp-hub-card">
        <button
          type="button"
          className="mcp-advanced-toggle mcp-accordion-head"
          aria-expanded={showDeveloperTools}
          onClick={() => setShowDeveloperTools((prev) => !prev)}
        >
          <span>In-App Assistant Sandbox &amp; Advanced Bearer Configs</span>
          <ChevronDownIcon
            size={16}
            style={{
              transform: showDeveloperTools ? "rotate(180deg)" : "rotate(0deg)",
              transition: "transform 160ms ease",
            }}
          />
        </button>

        {showDeveloperTools && (
          <div className="mcp-dev-drawer">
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
                  Test prompt for {activeService.label} MCP assistant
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
                  {runningAgent === activeAgent ? "Running..." : `Run ${activeService.label}`}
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
                      {runResultByAgent[activeAgent]!.provider} ·{" "}
                      {runResultByAgent[activeAgent]!.model}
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

            <div className="mcp-snippets-grid">
              {advancedSnippets.map((block) => (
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
          </div>
        )}
      </div>
    </section>
  );
}
