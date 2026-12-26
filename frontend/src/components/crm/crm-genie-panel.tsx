"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { apiFetch } from "@/lib/api";
import { CloseIcon, SendIcon, SparkleIcon } from "@/components/customer/icons";
import type { CrmGenieChatResponse, CrmGenieOverview } from "@/types/crm";

interface GenieTurn {
  id: string;
  role: "user" | "assistant";
  content: string;
  toolUsed?: string | null;
  provider?: string;
  cards?: CrmGenieChatResponse["cards"];
}

export function CrmGeniePanel({
  role,
  token,
  open,
  onClose,
}: {
  role: "AGENT" | "MANAGER";
  token: string;
  open: boolean;
  onClose: () => void;
}) {
  const basePath = role === "MANAGER" ? "/api/crm/manager/genie" : "/api/crm/agent/genie";
  const title = role === "MANAGER" ? "Manager Genie" : "Agent Genie";
  const [overview, setOverview] = useState<CrmGenieOverview | null>(null);
  const [turns, setTurns] = useState<GenieTurn[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);

  const loadOverview = useCallback(async () => {
    try {
      const data = await apiFetch<CrmGenieOverview>(`${basePath}/overview`, {
        token,
        cache: "no-store",
      });
      setOverview(data);
    } catch {
      // Non-fatal
    }
  }, [basePath, token]);

  useEffect(() => {
    if (open) void loadOverview();
  }, [open, loadOverview]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [turns.length]);

  const sendMessage = async (text: string) => {
    const trimmed = text.trim();
    if (!trimmed || sending) return;
    setSending(true);
    setError(null);
    const userTurn: GenieTurn = {
      id: `u-${Date.now()}`,
      role: "user",
      content: trimmed,
    };
    setTurns((prev) => [...prev, userTurn]);
    setInput("");
    try {
      const res = await apiFetch<CrmGenieChatResponse>(`${basePath}/chat`, {
        method: "POST",
        token,
        body: JSON.stringify({
          message: trimmed,
          history: turns.slice(-12).map((t) => ({ role: t.role, content: t.content })),
        }),
      });
      setTurns((prev) => [
        ...prev,
        {
          id: `a-${Date.now()}`,
          role: "assistant",
          content: res.reply,
          toolUsed: res.tool_used,
          provider: res.provider_used,
          cards: res.cards,
        },
      ]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Genie could not respond.");
    } finally {
      setSending(false);
    }
  };

  if (!open) return null;

  return (
    <div
      className="genie-backdrop"
      style={{ zIndex: 105 }}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <aside
        className="genie-panel"
        style={{ zIndex: 110 }}
        aria-label={title}
        data-testid={`crm-${role.toLowerCase()}-genie-panel`}
      >
        <div className="genie-head">
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <div className="genie-avatar-badge">
              <SparkleIcon size={16} />
            </div>
            <div>
              <strong style={{ display: "block", fontSize: 14 }}>{title}</strong>
              <span className="genie-model-pill">
                {overview?.genie_enabled === false
                  ? "Disabled"
                  : overview?.llm_status?.active_provider || "MCP Tools"}
              </span>
            </div>
          </div>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close Genie">
            <CloseIcon size={18} />
          </button>
        </div>

        <div className="genie-body" style={{ padding: 14, flex: 1, overflowY: "auto", display: "flex", flexDirection: "column", gap: 10 }}>
          {error && <div className="error-banner" role="alert">{error}</div>}
          {turns.length === 0 && (
            <div className="genie-welcome-stage">
              <p className="muted-copy" style={{ fontSize: 13 }}>
                Ask {title} to inspect queues, track missing orders, find legal assistance, or run confirm-gated actions using your dedicated MCP tools.
              </p>
              <div className="genie-intent-grid">
                {(overview?.quick_prompts ?? []).map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    className="btn-secondary"
                    style={{ textAlign: "left", justifyContent: "flex-start", fontSize: 12.5, padding: "9px 12px" }}
                    onClick={() => void sendMessage(prompt)}
                  >
                    {prompt}
                  </button>
                ))}
              </div>
            </div>
          )}

          {turns.map((turn) => (
            <div
              key={turn.id}
              className={`genie-turn ${turn.role === "user" ? "is-user" : "is-assistant"}`}
            >
              <div className="genie-msg-bubble">
                <div>{turn.content}</div>
                {turn.toolUsed && (
                  <div style={{ fontSize: 11, opacity: 0.7, marginTop: 4 }}>
                    Tool: <code>{turn.toolUsed}</code> · {turn.provider}
                  </div>
                )}
                {turn.cards && turn.cards.length > 0 && (
                  <div style={{ display: "grid", gap: 6, marginTop: 8 }}>
                    {turn.cards.map((c, idx) => (
                      <div
                        key={`${turn.id}-c-${idx}`}
                        style={{
                          background: "#fff9f5",
                          border: "1px solid rgba(92,77,71,0.16)",
                          borderRadius: 10,
                          padding: "7px 10px",
                          fontSize: 12,
                          color: "#241814",
                        }}
                      >
                        <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                          <strong>{c.title}</strong>
                          {c.badge && (
                            <span style={{ fontSize: 10.5, fontWeight: 700, color: "#a82d14" }}>
                              {c.badge}
                            </span>
                          )}
                        </div>
                        {c.subtitle && <div className="muted-copy" style={{ fontSize: 11.5 }}>{c.subtitle}</div>}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          ))}
          <div ref={endRef} />
        </div>

        <form
          className="genie-composer"
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            void sendMessage(input);
          }}
        >
          <input
            type="text"
            className="genie-composer-input"
            placeholder={`Ask ${title}…`}
            value={input}
            disabled={sending || overview?.genie_enabled === false}
            onChange={(e) => setInput(e.target.value)}
          />
          <button
            type="submit"
            className="genie-send-btn"
            disabled={sending || !input.trim() || overview?.genie_enabled === false}
            aria-label="Send to Genie"
          >
            <SendIcon size={16} />
          </button>
        </form>
      </aside>
    </div>
  );
}
