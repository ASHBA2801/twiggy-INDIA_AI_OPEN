"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { apiFetch } from "@/lib/api";
import { useGenieVoice } from "@/hooks/use-genie-voice";
import type {
  AdminGenieCard,
  AdminGenieChatResponse,
  AdminGenieOverview,
} from "@/types/admin";
import {
  BarChartIcon,
  CloseIcon,
  MessageSquareIcon,
  NavigationIcon,
  RotateCcwIcon,
  SendIcon,
  ShieldCheckIcon,
  SparkleIcon,
} from "@/components/customer/icons";

interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  cards?: AdminGenieCard[];
  followUps?: string[];
  isError?: boolean;
}

const ADMIN_INTENTS = [
  {
    id: "tracking",
    title: "Live tracking",
    subtitle: "Active & SLA-delayed orders",
    prompt: "Track live & delayed orders",
    icon: NavigationIcon,
  },
  {
    id: "health",
    title: "System health",
    subtitle: "DB status & live counts",
    prompt: "Show system health",
    icon: ShieldCheckIcon,
  },
  {
    id: "stats",
    title: "Today's stats",
    subtitle: "GMV, revenue & payouts",
    prompt: "Show today's business statistics",
    icon: BarChartIcon,
  },
  {
    id: "complaints",
    title: "Open complaints",
    subtitle: "Tickets awaiting review",
    prompt: "List open customer complaints",
    icon: MessageSquareIcon,
  },
] as const;

function providerBadgeLabel(
  providerUsed?: string,
  fallbackTriggered?: boolean,
  activeMode?: string,
): string {
  if (providerUsed === "gemini") return "Gemini Flash-Lite";
  if (providerUsed === "openrouter") {
    return fallbackTriggered ? "OpenRouter Backup" : "OpenRouter";
  }
  if (providerUsed === "local_fallback") return "Smart Engine";
  if (activeMode === "gemini_with_openrouter_failsafe") return "Gemini + Backup";
  if (activeMode === "gemini_only") return "Gemini Flash-Lite";
  if (activeMode === "openrouter_only") return "OpenRouter Backup";
  return "Smart Engine";
}

function AdminGenieCardView({
  card,
  onNavigateSection,
}: {
  card: AdminGenieCard;
  onNavigateSection: (section: "order-tracking" | "orders" | "complaints" | "restaurants" | "delivery-partners" | "users" | "ai") => void;
}) {
  if (card.type === "metric") {
    return (
      <div className="restaurant-genie-card metric">
        <span className="restaurant-genie-card-label">{card.label}</span>
        <strong className="restaurant-genie-card-value num">{card.value}</strong>
        {card.sub && <span className="restaurant-genie-card-sub">{card.sub}</span>}
      </div>
    );
  }
  if (card.type === "tracking") {
    return (
      <button
        type="button"
        className="restaurant-genie-card admin-genie-card-btn"
        onClick={() => onNavigateSection("order-tracking")}
      >
        <div className="restaurant-genie-card-row">
          <strong className="num">{card.order_id}</strong>
          <span className={`badge ${card.sla_status === "DELAYED" || card.sla_status === "AT_RISK" ? "danger" : ""}`}>
            {card.sla_status}
          </span>
        </div>
        <span className="restaurant-genie-card-sub">
          {card.restaurant_name} · {card.status.replaceAll("_", " ")} · {card.progress_pct}%
        </span>
        {card.partner_name && (
          <span className="restaurant-genie-card-sub">Rider: {card.partner_name}</span>
        )}
      </button>
    );
  }
  if (card.type === "order") {
    return (
      <button
        type="button"
        className="restaurant-genie-card admin-genie-card-btn"
        onClick={() => onNavigateSection("orders")}
      >
        <div className="restaurant-genie-card-row">
          <strong className="num">{card.order_id}</strong>
          <strong className="num">₹{card.grand_total.toLocaleString("en-IN")}</strong>
        </div>
        <span className="restaurant-genie-card-sub">
          {card.restaurant_name} · {card.status.replaceAll("_", " ")} · {card.payment_method}
        </span>
      </button>
    );
  }
  if (card.type === "complaint") {
    return (
      <button
        type="button"
        className="restaurant-genie-card admin-genie-card-btn"
        onClick={() => onNavigateSection("complaints")}
      >
        <div className="restaurant-genie-card-row">
          <strong className="num">{card.id}</strong>
          <span>{card.status}</span>
        </div>
        <span className="restaurant-genie-card-sub">{card.subject}</span>
      </button>
    );
  }
  if (card.type === "restaurant") {
    return (
      <button
        type="button"
        className="restaurant-genie-card admin-genie-card-btn"
        onClick={() => onNavigateSection("restaurants")}
      >
        <div className="restaurant-genie-card-row">
          <strong>{card.name}</strong>
          <span>{card.is_open ? "Open" : "Closed"}</span>
        </div>
        <span className="restaurant-genie-card-sub">
          {card.locality} · {card.owners_count} owner, {card.handlers_count} handlers
        </span>
      </button>
    );
  }
  if (card.type === "partner") {
    return (
      <button
        type="button"
        className="restaurant-genie-card admin-genie-card-btn"
        onClick={() => onNavigateSection("delivery-partners")}
      >
        <div className="restaurant-genie-card-row">
          <strong>{card.name}</strong>
          <span>{card.availability_status}</span>
        </div>
        <span className="restaurant-genie-card-sub">
          {card.vehicle} · {card.active_orders_count} active · ₹{card.today_transfer_due} due today
        </span>
      </button>
    );
  }
  if (card.type === "user") {
    return (
      <button
        type="button"
        className="restaurant-genie-card admin-genie-card-btn"
        onClick={() => onNavigateSection("users")}
      >
        <div className="restaurant-genie-card-row">
          <strong>{card.full_name}</strong>
          <span>{card.is_active ? "Active" : "Inactive"}</span>
        </div>
        <span className="restaurant-genie-card-sub">
          {card.email} · {card.account_type}
        </span>
      </button>
    );
  }
  return (
    <button
      type="button"
      className="restaurant-genie-card admin-genie-card-btn"
      onClick={() => onNavigateSection("ai")}
    >
      <div className="restaurant-genie-card-row">
        <strong>
          {card.kind === "agent" ? "Agent" : "Provider"}: {card.name}
        </strong>
        <span>{card.enabled ? "Enabled" : "Disabled"}</span>
      </div>
      <span className="restaurant-genie-card-sub">{card.detail}</span>
    </button>
  );
}

export function AdminGeniePanel({
  token,
  open,
  onClose,
  onOpenMcp,
  onNavigateSection,
}: {
  token: string;
  open: boolean;
  onClose: () => void;
  onOpenMcp: () => void;
  onNavigateSection: (
    section:
      | "order-tracking"
      | "orders"
      | "complaints"
      | "restaurants"
      | "delivery-partners"
      | "users"
      | "ai",
  ) => void;
}) {
  const [overview, setOverview] = useState<AdminGenieOverview | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [agentDisabled, setAgentDisabled] = useState(false);
  const [lastProvider, setLastProvider] = useState<string | undefined>(undefined);
  const [lastFallback, setLastFallback] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const voice = useGenieVoice((text) => setInput(text), open);

  const loadOverview = useCallback(async () => {
    if (!token) return;
    try {
      const data = await apiFetch<AdminGenieOverview>("/api/admin/genie/overview", { token });
      setOverview(data);
      setAgentDisabled(!data.genie_enabled);
    } catch {
      // Keep UI usable; chat endpoint reports actionable error details.
    }
  }, [token]);

  useEffect(() => {
    if (open) {
      void loadOverview();
      const timer = window.setTimeout(() => inputRef.current?.focus(), 80);
      return () => window.clearTimeout(timer);
    }
  }, [open, loadOverview]);

  useEffect(() => {
    if (!open || typeof window === "undefined") return;
    const isMobile = window.matchMedia("(max-width: 680px)").matches;
    if (!isMobile) return;
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = prev;
    };
  }, [open]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, sending]);

  async function sendMessage(rawText: string) {
    const text = rawText.trim();
    if (!text || sending || !token) return;
    setSending(true);
    setInput("");
    const userMsg: ChatMessage = {
      id: `u-${Date.now()}`,
      role: "user",
      content: text,
    };
    const historyPayload = messages.slice(-12).map((m) => ({
      role: m.role,
      content: m.content.slice(0, 1000),
    }));
    setMessages((prev) => [...prev, userMsg]);

    try {
      const res = await apiFetch<AdminGenieChatResponse>("/api/admin/genie/chat", {
        method: "POST",
        token,
        body: JSON.stringify({ message: text, history: historyPayload }),
      });
      setLastProvider(res.provider_used);
      setLastFallback(res.fallback_triggered);
      setAgentDisabled(false);
      setMessages((prev) => [
        ...prev,
        {
          id: `a-${Date.now()}`,
          role: "assistant",
          content: res.reply,
          cards: res.cards,
          followUps: res.follow_ups,
        },
      ]);
      if (res.action_performed) {
        void loadOverview();
      }
    } catch (err) {
      const message = err instanceof Error ? err.message : "Admin Genie request failed.";
      if (message.toLowerCase().includes("disabled by administrator")) {
        setAgentDisabled(true);
      }
      setMessages((prev) => [
        ...prev,
        {
          id: `e-${Date.now()}`,
          role: "assistant",
          content: message,
          isError: true,
        },
      ]);
    } finally {
      setSending(false);
    }
  }

  function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    void sendMessage(input);
  }

  if (!open) return null;

  const snap = overview?.live_snapshot;
  const badgeLabel = providerBadgeLabel(
    lastProvider,
    lastFallback,
    overview?.llm_status?.active_mode,
  );

  return (
    <>
      <div
        className="genie-backdrop restaurant-genie-backdrop"
        aria-hidden="true"
        onClick={onClose}
      />
      <aside
        className="genie-shell genie-panel restaurant-genie-panel no-print"
        role="dialog"
        aria-modal="false"
        aria-label="Twiggy Genie Admin Assistant"
        data-testid="admin-genie-panel"
      >
        <div className="restaurant-genie-grab" aria-hidden="true" />

        <div className="genie-head">
          <div className="genie-head-identity">
            <span className="genie-avatar-badge" aria-hidden="true">
              <SparkleIcon size={16} />
            </span>
            <div className="genie-head-copy">
              <div className="genie-head-title-row">
                <h2>Genie · Admin</h2>
                <span className="genie-model-pill">{badgeLabel}</span>
              </div>
              <p>Platform Operations Console</p>
            </div>
          </div>
          <div className="genie-head-actions">
            {messages.length > 0 && (
              <button
                type="button"
                className="genie-head-icon-btn"
                aria-label="Reset Genie chat"
                title="New chat"
                onClick={() => setMessages([])}
              >
                <RotateCcwIcon size={15} />
              </button>
            )}
            <button
              type="button"
              className="genie-head-icon-btn"
              aria-label="Close Admin Genie assistant"
              data-testid="admin-genie-close"
              onClick={onClose}
            >
              <CloseIcon size={17} />
            </button>
          </div>
        </div>

        <div className="restaurant-genie-mcp-bar">
          <span>Use Claude, ChatGPT or Gemini?</span>
          <button
            type="button"
            className="admin-genie-link-btn"
            onClick={() => {
              onOpenMcp();
              onClose();
            }}
          >
            Connect AI (MCP) →
          </button>
        </div>

        {snap && (
          <div className="restaurant-genie-snapshot num" data-testid="admin-genie-snapshot">
            <span>
              <strong>{snap.active_orders}</strong> active
            </span>
            <span>
              <strong>{snap.open_complaints}</strong> tickets
            </span>
            <span>
              <strong>
                {snap.restaurants_open}/{snap.restaurants_total}
              </strong>{" "}
              open
            </span>
            <span>
              <strong>{snap.partners_available}</strong> riders free
            </span>
          </div>
        )}

        <div className="genie-messages restaurant-genie-messages">
          {agentDisabled && (
            <div className="error-banner" role="alert">
              Twiggy Genie is currently disabled in AI settings.
            </div>
          )}

          {messages.length === 0 ? (
            <div className="genie-welcome-stage">
              <div className="genie-welcome-card">
                <p className="genie-welcome-lead">
                  Ask Genie to track live orders, check platform health, inspect stats, review
                  complaints, check riders, or run confirm-gated admin actions.
                </p>
              </div>
              <div className="genie-intent-grid">
                {ADMIN_INTENTS.map((item) => {
                  const Icon = item.icon;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      className="genie-intent-btn"
                      disabled={sending || agentDisabled}
                      onClick={() => void sendMessage(item.prompt)}
                    >
                      <span className="genie-intent-icon" aria-hidden="true">
                        <Icon size={15} />
                      </span>
                      <span className="genie-intent-text">
                        <strong>{item.title}</strong>
                        <span>{item.subtitle}</span>
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          ) : (
            <div className="genie-thread">
              {messages.map((msg) => (
                <div key={msg.id} className={`genie-turn ${msg.role}`}>
                  {msg.role === "assistant" && (
                    <span className="genie-turn-avatar" aria-hidden="true">
                      <SparkleIcon size={13} />
                    </span>
                  )}
                  <div
                    className={`genie-msg-bubble ${msg.role}${msg.isError ? " is-error" : ""}`}
                  >
                    <div className="genie-msg-text">{msg.content}</div>
                    {msg.cards && msg.cards.length > 0 && (
                      <div className="restaurant-genie-card-grid">
                        {msg.cards.map((card, i) => (
                          <AdminGenieCardView
                            key={`${msg.id}-${i}`}
                            card={card}
                            onNavigateSection={onNavigateSection}
                          />
                        ))}
                      </div>
                    )}
                    {msg.followUps && msg.followUps.length > 0 && (
                      <div className="restaurant-genie-followups">
                        {msg.followUps.slice(0, 3).map((prompt) => (
                          <button
                            key={prompt}
                            type="button"
                            className="chip"
                            disabled={sending || agentDisabled}
                            onClick={() => void sendMessage(prompt)}
                          >
                            {prompt}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}

          {sending && (
            <div className="genie-turn assistant">
              <span className="genie-turn-avatar" aria-hidden="true">
                <SparkleIcon size={13} />
              </span>
              <div className="genie-msg-bubble assistant">
                <div className="genie-dot-pulse" aria-label="Genie is thinking">
                  <span />
                  <span />
                  <span />
                </div>
              </div>
            </div>
          )}
          <div ref={endRef} />
        </div>

        {voice.error && <p role="status" className="admin-genie-voice-note">{voice.error}</p>}
        <form className="genie-composer restaurant-genie-composer" onSubmit={handleSubmit}>
          <button
            type="button"
            style={{ minWidth: 44, minHeight: 44, display: 'grid', placeItems: 'center' }} onClick={voice.toggleListening}
            disabled={agentDisabled}
            aria-label={voice.listening ? "Stop recording" : "Speak message"}
            title={voice.listening ? "Stop listening" : "Voice input (browser)"}
          >
            <svg aria-hidden='true' width='22' height='22' viewBox='0 0 24 24' fill='none' stroke='currentColor' strokeWidth='2' strokeLinecap='round'>
            {voice.listening ? <rect x='5' y='5' width='14' height='14' rx='3' fill='currentColor' /> : <>
              <rect x='9' y='2' width='6' height='13' rx='3' />
              <path d='M5 11a7 7 0 0 0 14 0M12 18v4' />
            </>}
          </svg>
          </button>
          <input
            ref={inputRef}
            type="text"
            className="genie-composer-input"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask about orders, tracking, stats, complaints…"
            aria-label="Message Admin Genie"
            data-testid="admin-genie-input"
            disabled={sending || agentDisabled}
          />
          <button
            type="submit"
            className="genie-send-btn"
            aria-label="Send message to Admin Genie"
            data-testid="admin-genie-send"
            disabled={sending || agentDisabled || !input.trim()}
          >
            <SendIcon size={16} />
          </button>
        </form>
      </aside>
    </>
  );
}
