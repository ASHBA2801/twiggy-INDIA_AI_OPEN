"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import { apiFetch } from "@/lib/api";
import { useGenieVoice } from "@/hooks/use-genie-voice";
import { useAuth } from "@/hooks/use-auth";
import type {
  RestaurantGenieCard,
  RestaurantGenieChatResponse,
  RestaurantGenieOverview,
} from "@/types/restaurant-portal";
import {
  BagIcon,
  BarChartIcon,
  CloseIcon,
  ListIcon,
  RotateCcwIcon,
  SendIcon,
  SparkleIcon,
  UserIcon,
  WalletIcon,
} from "@/components/customer/icons";

interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  cards?: RestaurantGenieCard[];
  followUps?: string[];
  isError?: boolean;
}

const HANDLER_INTENTS = [
  {
    id: "active-queue",
    title: "Active queue",
    subtitle: "Incoming, cooking & ready",
    prompt: "Show active kitchen orders",
    icon: BagIcon,
  },
  {
    id: "stock-alerts",
    title: "Stock alerts",
    subtitle: "Low or out-of-stock dishes",
    prompt: "Which dishes are low or out of stock?",
    icon: ListIcon,
  },
  {
    id: "ready-pickup",
    title: "Ready for pickup",
    subtitle: "Waiting for delivery partner",
    prompt: "Show orders ready for pickup",
    icon: SparkleIcon,
  },
  {
    id: "incoming",
    title: "Waiting to cook",
    subtitle: "Newly confirmed tickets",
    prompt: "Show incoming orders waiting to cook",
    icon: BagIcon,
  },
] as const;

const OWNER_INTENTS = [
  {
    id: "active-queue",
    title: "Active queue",
    subtitle: "Live kitchen & pickup status",
    prompt: "Show active kitchen orders",
    icon: BagIcon,
  },
  {
    id: "insights",
    title: "Monthly insights",
    subtitle: "Turnover, profit & AOV (IST)",
    prompt: "This month's business insights",
    icon: BarChartIcon,
  },
  {
    id: "credits",
    title: "Cached credits",
    subtitle: "Early claims & wallet status",
    prompt: "Check cached credits & early claims",
    icon: WalletIcon,
  },
  {
    id: "handlers",
    title: "Staff workload",
    subtitle: "Orders processed by handler",
    prompt: "How are handlers performing?",
    icon: UserIcon,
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

function GenieCardView({ card }: { card: RestaurantGenieCard }) {
  if (card.type === "metric") {
    return (
      <div className="restaurant-genie-card metric">
        <span className="restaurant-genie-card-label">{card.label}</span>
        <strong className="restaurant-genie-card-value num">{card.value}</strong>
        {card.sub && <span className="restaurant-genie-card-sub">{card.sub}</span>}
      </div>
    );
  }

  if (card.type === "stock") {
    const isOos = !card.is_available || card.manual_out_of_stock || card.stock_quantity <= 0;
    const isLow = !isOos && card.stock_quantity <= 5;
    return (
      <div className="restaurant-genie-card">
        <div className="restaurant-genie-card-row">
          <span style={{ display: "inline-flex", alignItems: "center", gap: 6, minWidth: 0 }}>
            <span className={card.is_veg ? "fssai-mark veg" : "fssai-mark non-veg"} />
            <strong style={{ fontSize: 13 }}>{card.name}</strong>
          </span>
          <span className={`portal-pill small num ${isOos ? "danger" : isLow ? "amber" : "emerald"}`}>
            {card.manual_out_of_stock
              ? `OOS (${card.stock_quantity})`
              : isOos
                ? "0 left"
                : `${card.stock_quantity} left`}
          </span>
        </div>
        <div className="restaurant-genie-card-sub num">
          {card.category} · {card.reserved_quantity} awaiting pickup
        </div>
      </div>
    );
  }

  if (card.type === "staff") {
    return (
      <div className="restaurant-genie-card">
        <div className="restaurant-genie-card-row">
          <strong style={{ fontSize: 13 }}>{card.full_name}</strong>
          <span className={`portal-pill small ${card.role === "OWNER" ? "emerald" : "neutral"}`}>
            {card.role}
          </span>
        </div>
        <div className="restaurant-genie-card-sub num">
          {card.station_label} · {card.orders_handled} processed · {card.active_orders} active
        </div>
      </div>
    );
  }

  return (
    <div className="restaurant-genie-card">
      <div className="restaurant-genie-card-row">
        <strong className="num" style={{ fontSize: 13 }}>
          {card.order_id}
        </strong>
        <span className={`portal-pill small status-${card.status.toLowerCase()}`}>
          {card.status.replace("_", " ")}
        </span>
      </div>
      <div className="restaurant-genie-card-sub">
        {card.customer_name} · {card.drop_area} · {card.item_count} item(s)
      </div>
      {card.items_preview && (
        <div style={{ fontSize: 12, color: "var(--fg)" }}>{card.items_preview}</div>
      )}
      {card.has_any_allergen_alert && (
        <div style={{ fontSize: 11.5, fontWeight: 700, color: "var(--danger)" }}>
          Allergen alert on ticket
        </div>
      )}
      {typeof card.gross_amount === "number" && (
        <div className="restaurant-genie-card-sub num" style={{ fontWeight: 700, color: "var(--brand-strong)" }}>
          ₹{card.gross_amount.toLocaleString("en-IN")}
          {typeof card.profit_amount === "number"
            ? ` · Profit ₹${card.profit_amount.toLocaleString("en-IN")}`
            : ""}
          {card.settlement_status ? ` · ${card.settlement_status}` : ""}
        </div>
      )}
    </div>
  );
}

export function RestaurantGeniePanel({
  restaurantId,
  restaurantName,
  role,
  isOpen,
  onClose,
}: {
  restaurantId: string;
  restaurantName: string;
  role: "OWNER" | "HANDLER";
  isOpen: boolean;
  onClose: () => void;
}) {
  const { token } = useAuth();
  const [overview, setOverview] = useState<RestaurantGenieOverview | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const voice = useGenieVoice((text) => setInput((previous) => [previous, text].filter(Boolean).join(" ")), isOpen);
  const [sending, setSending] = useState(false);
  const [providerUsed, setProviderUsed] = useState<string | undefined>(undefined);
  const [fallbackTriggered, setFallbackTriggered] = useState(false);
  const endRef = useRef<HTMLDivElement | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);

  const loadOverview = useCallback(async () => {
    if (!token || !restaurantId) return;
    try {
      const res = await apiFetch<RestaurantGenieOverview>(
        `/api/restaurant/${encodeURIComponent(restaurantId)}/genie/overview`,
        { token },
      );
      setOverview(res);
    } catch {
      // Keep panel usable even if overview fails temporarily.
    }
  }, [token, restaurantId]);

  useEffect(() => {
    if (!isOpen) return;
    void loadOverview();
  }, [isOpen, loadOverview]);

  useEffect(() => {
    if (!isOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);

    // Prevent background scroll when open as a mobile/tablet sheet.
    const isNarrow = window.innerWidth < 1024;
    const prevOverflow = document.body.style.overflow;
    if (isNarrow) {
      document.body.style.overflow = "hidden";
    }
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      if (isNarrow) {
        document.body.style.overflow = prevOverflow;
      }
    };
  }, [isOpen, onClose]);

  useEffect(() => {
    if (isOpen) {
      endRef.current?.scrollIntoView({ behavior: "smooth" });
    }
  }, [messages, sending, isOpen]);

  const sendMessage = async (rawText: string) => {
    const text = rawText.trim();
    if (!text || !token || !restaurantId || sending) return;

    const userMsg: ChatMessage = {
      id: `u-${Date.now()}`,
      role: "user",
      content: text,
    };
    const history = messages.slice(-12).map((m) => ({
      role: m.role,
      content: m.content,
    }));

    setMessages((prev) => [...prev, userMsg]);
    setInput("");
    setSending(true);
    try {
      const res = await apiFetch<RestaurantGenieChatResponse>(
        `/api/restaurant/${encodeURIComponent(restaurantId)}/genie/chat`,
        {
          method: "POST",
          token,
          body: JSON.stringify({ message: text, history }),
        },
      );
      setProviderUsed(res.provider_used);
      setFallbackTriggered(res.fallback_triggered);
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
      if (res.action_performed && typeof window !== "undefined") {
        window.dispatchEvent(new Event("twiggy:restaurant-updated"));
        void loadOverview();
      }
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          id: `e-${Date.now()}`,
          role: "assistant",
          content:
            err instanceof Error
              ? err.message
              : "Genie couldn't respond right now. Please try again.",
          isError: true,
        },
      ]);
    } finally {
      setSending(false);
    }
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    void sendMessage(input);
  };

  if (!isOpen) return null;

  const intents = role === "OWNER" ? OWNER_INTENTS : HANDLER_INTENTS;
  const snap = overview?.live_snapshot;
  const connectHref =
    role === "OWNER" ? "/restaurant/owner/connect" : "/restaurant/handler/connect";
  const badgeLabel = providerBadgeLabel(
    providerUsed,
    fallbackTriggered,
    overview?.llm_status?.active_mode,
  );
  const agentDisabled = overview?.llm_status?.agent_enabled === false;

  return (
    <>
      <div
        className="genie-backdrop restaurant-genie-backdrop no-print"
        aria-hidden="true"
        onClick={onClose}
      />
      <aside
        className="genie-shell genie-panel restaurant-genie-panel no-print"
        role="dialog"
        aria-modal="false"
        aria-label={`Twiggy Genie ${role === "OWNER" ? "Owner" : "Kitchen"} Assistant`}
        data-testid="restaurant-genie-panel"
      >
        <div className="restaurant-genie-grab" aria-hidden="true" />

        <div className="genie-head">
          <div className="genie-head-identity">
            <span className="genie-avatar-badge" aria-hidden="true">
              <SparkleIcon size={16} />
            </span>
            <div className="genie-head-copy">
              <div className="genie-head-title-row">
                <h2>{role === "OWNER" ? "Genie · Owner" : "Genie · Kitchen"}</h2>
                <span className="genie-model-pill">{badgeLabel}</span>
              </div>
              <p>{restaurantName}</p>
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
              aria-label="Close Genie assistant"
              data-testid="restaurant-genie-close"
              onClick={onClose}
            >
              <CloseIcon size={17} />
            </button>
          </div>
        </div>

        <div className="restaurant-genie-mcp-bar">
          <span>Use Claude, ChatGPT or Gemini?</span>
          <Link href={connectHref} onClick={onClose}>
            Connect AI (MCP) →
          </Link>
        </div>

        {snap && (
          <div className="restaurant-genie-snapshot num" data-testid="restaurant-genie-snapshot">
            <span>
              <strong>{snap.active_orders}</strong> active
            </span>
            <span>
              <strong>{snap.incoming_orders}</strong> incoming
            </span>
            <span>
              <strong>{snap.low_stock_dishes + snap.out_of_stock_dishes}</strong> alerts
            </span>
            {role === "OWNER" && typeof snap.cached_credits === "number" && (
              <span>
                <strong>₹{snap.cached_credits.toLocaleString("en-IN")}</strong> cached
              </span>
            )}
          </div>
        )}

        <div className="genie-messages restaurant-genie-messages">
          {agentDisabled && (
            <div className="error-banner" role="alert">
              Twiggy Genie is currently disabled by the platform administrator.
            </div>
          )}

          {messages.length === 0 ? (
            <div className="genie-welcome-stage">
              <div className="genie-welcome-card">
                <p className="genie-welcome-lead">
                  {role === "OWNER"
                    ? "Ask Genie about live kitchen orders, stock alerts, staff workload, cached credits, or monthly insights."
                    : "Ask Genie about the active order queue, incoming tickets, dish stock alerts, or order prep updates."}
                </p>
              </div>
              <div className="genie-intent-grid">
                {intents.map((item) => {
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
                    {msg.role === "assistant" && <button type="button" onClick={() => voice.speak(msg.content)} aria-label="Read response aloud">🔊</button>}
                    {msg.cards && msg.cards.length > 0 && (
                      <div className="restaurant-genie-card-grid">
                        {msg.cards.map((card, i) => (
                          <GenieCardView key={`${msg.id}-${i}`} card={card} />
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

        {voice.error && <p role="status">{voice.error}</p>}
        <button type="button" aria-pressed={voice.cloud} onClick={() => voice.setCloud(!voice.cloud)} disabled={voice.listening}>Cloud voice: {voice.cloud ? "on" : "off"}. Cloud voice sends audio and text to Gemini. Browser playback may send text to Gemini if it fails.</button>
        <form className="genie-composer restaurant-genie-composer" onSubmit={handleSubmit}>
          <button type="button" style={{ minWidth: 44, minHeight: 44, display: 'grid', placeItems: 'center' }} onClick={voice.toggleListening} disabled={agentDisabled} aria-label={voice.listening ? "Stop recording" : "Speak message"}><svg aria-hidden='true' width='22' height='22' viewBox='0 0 24 24' fill='none' stroke='currentColor' strokeWidth='2' strokeLinecap='round'>
            {voice.listening ? <rect x='5' y='5' width='14' height='14' rx='3' fill='currentColor' /> : <>
              <rect x='9' y='2' width='6' height='13' rx='3' />
              <path d='M5 11a7 7 0 0 0 14 0M12 18v4' />
            </>}
          </svg></button>
          <input
            ref={inputRef}
            type="text"
            className="genie-composer-input"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder={
              role === "OWNER"
                ? "Ask about orders, stock, credits, insights…"
                : "Ask about active orders, queue, or stock…"
            }
            aria-label="Message Twiggy Genie"
            data-testid="restaurant-genie-input"
            disabled={sending || agentDisabled}
          />
          <button
            type="submit"
            className="genie-send-btn"
            aria-label="Send message to Genie"
            data-testid="restaurant-genie-send"
            disabled={sending || agentDisabled || !input.trim()}
          >
            <SendIcon size={16} />
          </button>
        </form>
      </aside>
    </>
  );
}
