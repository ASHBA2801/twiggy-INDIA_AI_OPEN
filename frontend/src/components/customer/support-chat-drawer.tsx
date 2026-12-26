"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import type { CustomerOrder } from "@/types/customer";
import type { SupportConversation } from "@/types/crm";
import { CloseIcon, SendIcon, SupportIcon } from "@/components/customer/icons";

function statusMeta(conv: SupportConversation): { label: string; bg: string; color: string } {
  if (conv.status === "RESOLVED") return { label: "Resolved", bg: "#f2ebe6", color: "#5c4d47" };
  if (conv.status === "LEGAL_ESCALATED") return { label: "Legal Review", bg: "#fde7e3", color: "#9c2411" };
  if (conv.status === "ESCALATED_MANAGER") return { label: "Manager Escalated", bg: "#fdf0de", color: "#8c4b08" };
  if (conv.status === "AGENT_ACTIVE") {
    return {
      label: conv.assigned_agent_name ? `Agent: ${conv.assigned_agent_name}` : "Support Agent Connected",
      bg: "#fdebe6",
      color: "#a82d14",
    };
  }
  if (conv.status === "WAITING_AGENT") {
    return { label: "Connecting to Support Agent…", bg: "#fdf0de", color: "#8c4b08" };
  }
  return { label: "AI Assistant", bg: "#f5ece5", color: "#5c4d47" };
}

export function SupportChatDrawer({
  open,
  onClose,
  orders,
  initialOrderId = "",
}: {
  open: boolean;
  onClose: () => void;
  orders: CustomerOrder[];
  initialOrderId?: string;
}) {
  const { token } = useAuth();
  const [conversations, setConversations] = useState<SupportConversation[]>([]);
  const [activeConv, setActiveConv] = useState<SupportConversation | null>(null);
  const [selectedOrderId, setSelectedOrderId] = useState(initialOrderId);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);

  const loadConversations = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const list = await apiFetch<SupportConversation[]>("/api/customer/support/conversations", {
        token,
        cache: "no-store",
      });
      setConversations(list);
      const openOne = list.find((c) => c.status !== "RESOLVED");
      if (openOne) {
        const detail = await apiFetch<SupportConversation>(
          `/api/customer/support/conversations/${openOne.id}`,
          { token, cache: "no-store" },
        );
        setActiveConv(detail);
      } else {
        setActiveConv(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load support chat.");
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    if (open) {
      void loadConversations();
    }
  }, [open, loadConversations]);

  useEffect(() => {
    if (!open || !token || !activeConv) return;
    if (activeConv.status === "AI_ACTIVE" || activeConv.status === "RESOLVED") return;
    const timer = window.setInterval(() => {
      void apiFetch<SupportConversation>(
        `/api/customer/support/conversations/${activeConv.id}`,
        { token, cache: "no-store" },
      )
        .then((fresh) => setActiveConv(fresh))
        .catch(() => {});
    }, 5000);
    return () => window.clearInterval(timer);
  }, [open, token, activeConv]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [activeConv?.messages.length]);

  const startConversation = async () => {
    if (!token) return;
    setSending(true);
    setError(null);
    try {
      const created = await apiFetch<SupportConversation>("/api/customer/support/conversations", {
        method: "POST",
        token,
        body: JSON.stringify({
          order_id: selectedOrderId || null,
          subject: selectedOrderId ? `Support for ${selectedOrderId}` : "Customer Support Chat",
        }),
      });
      setActiveConv(created);
      setConversations((prev) => [created, ...prev.filter((c) => c.id !== created.id)]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not start support chat.");
    } finally {
      setSending(false);
    }
  };

  const sendMessage = async (e: FormEvent) => {
    e.preventDefault();
    const text = input.trim();
    if (!token || !text || sending) return;
    setSending(true);
    setError(null);
    try {
      if (!activeConv) {
        const created = await apiFetch<SupportConversation>("/api/customer/support/conversations", {
          method: "POST",
          token,
          body: JSON.stringify({
            order_id: selectedOrderId || null,
            subject: selectedOrderId ? `Support for ${selectedOrderId}` : "Customer Support Chat",
            message: text,
          }),
        });
        setActiveConv(created);
        setConversations((prev) => [created, ...prev]);
      } else {
        const updated = await apiFetch<SupportConversation>(
          `/api/customer/support/conversations/${activeConv.id}/messages`,
          {
            method: "POST",
            token,
            body: JSON.stringify({ content: text }),
          },
        );
        setActiveConv(updated);
        setConversations((prev) => [updated, ...prev.filter((c) => c.id !== updated.id)]);
      }
      setInput("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Message could not be sent.");
    } finally {
      setSending(false);
    }
  };

  const openThread = async (id: string) => {
    if (!token) return;
    try {
      const detail = await apiFetch<SupportConversation>(
        `/api/customer/support/conversations/${id}`,
        { token, cache: "no-store" },
      );
      setActiveConv(detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not open thread.");
    }
  };

  if (!open) return null;

  const badge = activeConv ? statusMeta(activeConv) : null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Speak with Customer Support"
      data-testid="support-chat-drawer"
      style={{
        position: "fixed",
        inset: 0,
        zIndex: 120,
        background: "rgba(33, 21, 16, 0.45)",
        display: "flex",
        justifyContent: "flex-end",
      }}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        style={{
          width: "min(440px, 100vw)",
          height: "100dvh",
          background: "#fff9f5",
          display: "flex",
          flexDirection: "column",
          borderLeft: "1px solid rgba(92, 77, 71, 0.16)",
          boxShadow: "-12px 0 36px rgba(33, 21, 16, 0.16)",
        }}
      >
        <div
          style={{
            padding: "16px 18px",
            borderBottom: "1px solid rgba(92, 77, 71, 0.14)",
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: 10,
            background: "#fffdfb",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", gap: 10, minWidth: 0 }}>
            <div
              style={{
                width: 36,
                height: 36,
                borderRadius: 10,
                background: "#d13b1f",
                color: "#fff",
                display: "grid",
                placeItems: "center",
                flexShrink: 0,
              }}
            >
              <SupportIcon size={18} />
            </div>
            <div style={{ minWidth: 0 }}>
              <strong style={{ display: "block", fontSize: 15 }}>Customer Support</strong>
              <span className="muted-copy" style={{ fontSize: 12 }}>
                AI first · Escalates to our relationship team
              </span>
            </div>
          </div>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close support chat">
            <CloseIcon size={18} />
          </button>
        </div>

        {activeConv && badge && (
          <div
            style={{
              padding: "8px 18px",
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: 8,
              borderBottom: "1px solid rgba(92, 77, 71, 0.1)",
              background: "#fff6ef",
            }}
          >
            <span
              style={{
                fontSize: 12,
                fontWeight: 700,
                padding: "4px 10px",
                borderRadius: 999,
                background: badge.bg,
                color: badge.color,
              }}
            >
              {badge.label}
            </span>
            <button
              type="button"
              className="btn-secondary"
              style={{ padding: "4px 10px", fontSize: 12, minHeight: 28 }}
              onClick={() => setActiveConv(null)}
            >
              New chat
            </button>
          </div>
        )}

        <div style={{ flex: 1, overflowY: "auto", padding: 16, display: "flex", flexDirection: "column", gap: 10 }}>
          {error && <div className="error-banner" role="alert">{error}</div>}
          {loading && <p className="muted-copy">Loading support chat…</p>}

          {!loading && !activeConv && (
            <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              <div
                style={{
                  background: "#fffdfb",
                  border: "1px solid rgba(92, 77, 71, 0.14)",
                  borderRadius: 14,
                  padding: 14,
                }}
              >
                <strong style={{ display: "block", fontSize: 14, marginBottom: 4 }}>
                  How it works
                </strong>
                <p className="muted-copy" style={{ fontSize: 13, margin: 0, lineHeight: 1.45 }}>
                  You&apos;ll start with our AI Support Assistant. If the AI can&apos;t resolve your issue
                  or if you ask to speak with customer support more than once, we&apos;ll connect you
                  directly with a Customer Relationship Agent.
                </p>
              </div>
              <div className="field-group">
                <label htmlFor="chat-order-select">Related order (optional)</label>
                <select
                  id="chat-order-select"
                  className="field-input"
                  value={selectedOrderId}
                  onChange={(e) => setSelectedOrderId(e.target.value)}
                >
                  <option value="">General question / no order</option>
                  {orders.map((ord) => (
                    <option key={ord.id} value={ord.id}>
                      {ord.id} · {ord.restaurant_name} ({ord.status})
                    </option>
                  ))}
                </select>
              </div>
              <button
                type="button"
                className="btn-primary"
                disabled={sending}
                onClick={() => void startConversation()}
                data-testid="start-support-chat-btn"
              >
                Start chat with AI Support
              </button>

              {conversations.length > 0 && (
                <div style={{ marginTop: 10 }}>
                  <strong style={{ fontSize: 12.5, color: "#5c4d47", display: "block", marginBottom: 6 }}>
                    Recent chats
                  </strong>
                  <div style={{ display: "grid", gap: 6 }}>
                    {conversations.slice(0, 5).map((c) => (
                      <button
                        key={c.id}
                        type="button"
                        className="btn-secondary"
                        style={{ justifyContent: "space-between", textAlign: "left", padding: "8px 12px" }}
                        onClick={() => void openThread(c.id)}
                      >
                        <span style={{ fontSize: 12.5, fontWeight: 600 }}>{c.subject || c.id}</span>
                        <span className="muted-copy" style={{ fontSize: 11 }}>{c.status.replaceAll("_", " ")}</span>
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          {activeConv &&
            activeConv.messages.map((m) => {
              const isCustomer = m.sender_type === "CUSTOMER";
              const isSystem = m.sender_type === "SYSTEM";
              if (isSystem) {
                return (
                  <div
                    key={m.id}
                    style={{
                      alignSelf: "center",
                      maxWidth: "92%",
                      fontSize: 12,
                      color: "#8c4b08",
                      background: "#fdf0de",
                      padding: "6px 12px",
                      borderRadius: 999,
                      textAlign: "center",
                    }}
                  >
                    {m.content}
                  </div>
                );
              }
              return (
                <div
                  key={m.id}
                  style={{
                    alignSelf: isCustomer ? "flex-end" : "flex-start",
                    maxWidth: "86%",
                    background: isCustomer ? "#d13b1f" : "#fffdfb",
                    color: isCustomer ? "#fff" : "#241814",
                    border: isCustomer ? "none" : "1px solid rgba(92, 77, 71, 0.16)",
                    borderRadius: 14,
                    padding: "9px 12px",
                    fontSize: 13.5,
                    lineHeight: 1.45,
                  }}
                >
                  <div style={{ fontSize: 11, fontWeight: 700, opacity: isCustomer ? 0.85 : 0.65, marginBottom: 3 }}>
                    {m.sender_label || m.sender_type}
                  </div>
                  {m.content}
                </div>
              );
            })}
          <div ref={endRef} />
        </div>

        <form
          onSubmit={(e) => void sendMessage(e)}
          style={{
            padding: "12px 14px",
            borderTop: "1px solid rgba(92, 77, 71, 0.14)",
            background: "#fffdfb",
            display: "flex",
            gap: 8,
          }}
        >
          <input
            type="text"
            className="field-input"
            style={{ flex: 1, fontSize: 15 }}
            placeholder={
              activeConv?.status === "RESOLVED"
                ? "Conversation resolved"
                : "Describe your issue or ask for customer support…"
            }
            value={input}
            disabled={sending || activeConv?.status === "RESOLVED"}
            onChange={(e) => setInput(e.target.value)}
            data-testid="support-chat-input"
          />
          <button
            type="submit"
            className="btn-primary"
            disabled={sending || !input.trim() || activeConv?.status === "RESOLVED"}
            aria-label="Send support message"
            data-testid="support-chat-send-btn"
          >
            <SendIcon size={16} />
          </button>
        </form>
      </div>
    </div>
  );
}
