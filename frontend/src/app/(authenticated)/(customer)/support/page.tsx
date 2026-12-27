"use client";

import { Suspense, useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import { useCart } from "@/providers/cart-provider";
import type {
  CustomerOrder,
  RefundTransaction,
  SupportIssueCategory,
  SupportResolutionType,
  SupportTicket,
} from "@/types/customer";
import { CheckIcon, MessageSquareIcon, PlusIcon, SendIcon, SupportIcon } from "@/components/customer/icons";
import { SupportChatDrawer } from "@/components/customer/support-chat-drawer";

const CATEGORY_OPTIONS: { value: SupportIssueCategory; label: string }[] = [
  { value: "FOOD_QUALITY", label: "Food Quality" },
  { value: "MISSING_ITEM", label: "Missing Item" },
  { value: "DAMAGED_PACKAGING", label: "Damaged Packaging" },
  { value: "WRONG_ORDER", label: "Wrong Order" },
  { value: "LATE_DELIVERY", label: "Late Delivery" },
  { value: "UNSAFE_FOOD", label: "Unsafe Food (Priority Escalation)" },
  { value: "OTHER", label: "Other / General" },
];

const RESOLUTION_OPTIONS: { value: SupportResolutionType; label: string }[] = [
  { value: "REFUND", label: "Refund" },
  { value: "PARTIAL_REFUND", label: "Partial Refund" },
  { value: "RETURN", label: "Return / Safety Pickup" },
  { value: "REPLACEMENT", label: "Replacement" },
  { value: "QUALITY_AUDIT", label: "Quality Audit" },
];

function formatDateTime(iso: string): string {
  try {
    return new Date(iso).toLocaleString(undefined, {
      dateStyle: "medium",
      timeStyle: "short",
    });
  } catch {
    return iso;
  }
}

function statusLabel(status: string): string {
  if (status === "IN_REVIEW") return "In Review";
  if (status === "RESOLVED") return "Resolved";
  return "Open";
}

function categoryLabel(category: string): string {
  return CATEGORY_OPTIONS.find((c) => c.value === category)?.label ?? category.replace(/_/g, " ");
}

function resolutionLabel(resolution: string): string {
  return (
    RESOLUTION_OPTIONS.find((r) => r.value === resolution)?.label ??
    resolution.replace(/_/g, " ")
  );
}

function SupportPageInner() {
  const { token } = useAuth();
  const { showToast } = useCart();
  const router = useRouter();
  const searchParams = useSearchParams();

  const initialOrderParam = searchParams.get("orderId") ?? "";
  const initialTicketParam = searchParams.get("ticket") ?? "";
  const initialCompose = searchParams.get("compose") === "1" || Boolean(initialOrderParam);

  const [tickets, setTickets] = useState<SupportTicket[]>([]);
  const [refunds, setRefunds] = useState<RefundTransaction[]>([]);
  const [orders, setOrders] = useState<CustomerOrder[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<"ALL" | "ACTIVE" | "RESOLVED">("ALL");
  const [selectedTicketId, setSelectedTicketId] = useState<string>(initialTicketParam);
  const [showCompose, setShowCompose] = useState(initialCompose);
  const [chatOpen, setChatOpen] = useState(false);

  // Complaint composer state
  const [orderId, setOrderId] = useState(initialOrderParam);
  const [category, setCategory] = useState<SupportIssueCategory>("FOOD_QUALITY");
  const [resolution, setResolution] = useState<SupportResolutionType>("REFUND");
  const [subject, setSubject] = useState("");
  const [description, setDescription] = useState("");
  const [submitting, setSubmitting] = useState(false);

  // Follow-up message / resolve state
  const [replyDraft, setReplyDraft] = useState("");
  const [sendingReply, setSendingReply] = useState(false);
  const [resolving, setResolving] = useState(false);
  const detailRef = useRef<HTMLElement | null>(null);

  const loadData = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError(null);
    try {
      const [ticketRows, orderRows, refundRows] = await Promise.all([
        apiFetch<SupportTicket[]>("/api/customer/support/tickets", { token }),
        apiFetch<CustomerOrder[]>("/api/customer/orders", { token }),
        apiFetch<RefundTransaction[]>("/api/customer/refunds", { token }).catch(() => []),
      ]);
      setTickets(ticketRows);
      setOrders(orderRows);
      setRefunds(refundRows);
      setSelectedTicketId((prev) => {
        if (initialTicketParam && ticketRows.some((t) => t.id === initialTicketParam)) {
          return initialTicketParam;
        }
        if (prev && ticketRows.some((t) => t.id === prev)) return prev;
        return ticketRows[0]?.id ?? "";
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load support requests.");
    } finally {
      setLoading(false);
    }
  }, [token, initialTicketParam]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  useEffect(() => {
    if (initialOrderParam) {
      setOrderId(initialOrderParam);
      setShowCompose(true);
    }
  }, [initialOrderParam]);

  const counts = useMemo(() => {
    let open = 0;
    let inReview = 0;
    let resolved = 0;
    for (const t of tickets) {
      if (t.status === "OPEN") open += 1;
      else if (t.status === "IN_REVIEW") inReview += 1;
      else resolved += 1;
    }
    return { open, inReview, resolved };
  }, [tickets]);

  const filteredTickets = useMemo(() => {
    if (statusFilter === "ACTIVE") return tickets.filter((t) => t.status !== "RESOLVED");
    if (statusFilter === "RESOLVED") return tickets.filter((t) => t.status === "RESOLVED");
    return tickets;
  }, [tickets, statusFilter]);

  const selectedTicket = useMemo(
    () =>
      filteredTickets.find((t) => t.id === selectedTicketId) ??
      tickets.find((t) => t.id === selectedTicketId) ??
      filteredTickets[0] ??
      null,
    [filteredTickets, tickets, selectedTicketId],
  );

  const handleCreateTicket = async (e: FormEvent) => {
    e.preventDefault();
    if (!token || description.trim().length < 5) return;
    setSubmitting(true);
    setError(null);
    try {
      const created = await apiFetch<SupportTicket>("/api/customer/support/tickets", {
        method: "POST",
        token,
        body: JSON.stringify({
          order_id: orderId || null,
          issue_category: category,
          requested_resolution: resolution,
          subject: subject.trim(),
          description: description.trim(),
        }),
      });
      setTickets((prev) => [created, ...prev]);
      setSelectedTicketId(created.id);
      setStatusFilter("ALL");
      setSubject("");
      setDescription("");
      setOrderId("");
      setShowCompose(false);
      router.replace(`/support?ticket=${created.id}`, { scroll: false });
      showToast(`Support ticket ${created.id} submitted`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not submit your complaint.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleSendMessage = async (e: FormEvent) => {
    e.preventDefault();
    if (!token || !selectedTicket || replyDraft.trim().length < 2) return;
    setSendingReply(true);
    setError(null);
    try {
      const updated = await apiFetch<SupportTicket>(
        `/api/customer/support/tickets/${selectedTicket.id}/messages`,
        {
          method: "POST",
          token,
          body: JSON.stringify({ message: replyDraft.trim() }),
        },
      );
      setTickets((prev) => prev.map((t) => (t.id === updated.id ? updated : t)));
      setReplyDraft("");
      showToast("Follow-up message added");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not send message.");
    } finally {
      setSendingReply(false);
    }
  };

  const handleResolveTicket = async () => {
    if (!token || !selectedTicket) return;
    setResolving(true);
    setError(null);
    try {
      const updated = await apiFetch<SupportTicket>(
        `/api/customer/support/tickets/${selectedTicket.id}/resolve`,
        {
          method: "POST",
          token,
          body: JSON.stringify({ note: "Marked resolved by customer." }),
        },
      );
      setTickets((prev) => prev.map((t) => (t.id === updated.id ? updated : t)));
      showToast(`Ticket ${updated.id} marked resolved`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not resolve ticket.");
    } finally {
      setResolving(false);
    }
  };

  return (
    <div className="page-container">
      <div className="page-head">
        <div>
          <h1>Support &amp; Service Requests</h1>
          <p className="muted-copy" style={{ marginTop: 4, fontSize: 14 }}>
            File a complaint directly and track every order or service request through resolution.
          </p>
        </div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <button
            type="button"
            className="btn-primary"
            onClick={() => setChatOpen(true)}
            data-testid="speak-with-support-btn"
          >
            <SupportIcon size={16} />
            Speak with Customer Support
          </button>
          <button
            type="button"
            className={showCompose ? "btn-primary" : "btn-secondary"}
            onClick={() => setShowCompose((prev) => !prev)}
            data-testid="toggle-new-complaint-btn"
          >
            <PlusIcon size={16} />
            {showCompose ? "Hide Complaint Form" : "File New Complaint"}
          </button>
        </div>
      </div>

      {/* Summary Counts */}
      <div className="support-stats-row" aria-label="Support request summary">
        <div className="support-stat-pill">
          <span className="muted-copy">Open</span>
          <strong className="num">{counts.open}</strong>
        </div>
        <div className="support-stat-pill review">
          <span className="muted-copy">In Review</span>
          <strong className="num">{counts.inReview}</strong>
        </div>
        <div className="support-stat-pill resolved">
          <span className="muted-copy">Resolved</span>
          <strong className="num">{counts.resolved}</strong>
        </div>
      </div>

      {error && (
        <div className="error-banner" role="alert" style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
          <span>{error}</span>
          <button type="button" className="btn-ghost" onClick={() => void loadData()} data-testid="support-retry-btn">
            Retry
          </button>
        </div>
      )}

      {/* Direct Complaint / Service Request Composer */}
      {showCompose && (
        <form
          onSubmit={(e) => void handleCreateTicket(e)}
          className="surface-card support-compose-card"
          data-testid="support-compose-form"
        >
          <div className="support-compose-head">
            <h2 style={{ margin: 0, fontSize: 18 }}>File a Complaint or Service Request</h2>
            <span className="muted-copy" style={{ fontSize: 12.5 }}>
              Tracked immediately with a live ticket ID and timeline
            </span>
          </div>

          <div className="support-form-grid">
            <div className="field-group">
              <label htmlFor="support-order-select">Related order</label>
              <select
                id="support-order-select"
                className="field-input"
                value={orderId}
                onChange={(e) => setOrderId(e.target.value)}
                data-testid="support-order-select"
              >
                <option value="">General app / service issue (no specific order)</option>
                {orders.map((ord) => (
                  <option key={ord.id} value={ord.id}>
                    {ord.id} · {ord.restaurant_name} · ₹{ord.bill.grand_total} ({ord.status.replace("_", " ")})
                  </option>
                ))}
              </select>
            </div>

            <div className="field-group">
              <label htmlFor="support-subject">Short title (optional)</label>
              <input
                id="support-subject"
                type="text"
                className="field-input"
                maxLength={120}
                placeholder="e.g., Missing raita with biryani"
                value={subject}
                onChange={(e) => setSubject(e.target.value)}
              />
            </div>
          </div>

          <div className="field-group">
            <span className="support-field-label">Issue category</span>
            <div className="support-pill-group" role="group" aria-label="Issue category">
              {CATEGORY_OPTIONS.map((opt) => (
                <button
                  key={opt.value}
                  type="button"
                  className={`chip${category === opt.value ? " active" : ""}`}
                  onClick={() => setCategory(opt.value)}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>

          <div className="field-group">
            <span className="support-field-label">Requested resolution</span>
            <div className="support-pill-group" role="group" aria-label="Requested resolution">
              {RESOLUTION_OPTIONS.map((opt) => (
                <button
                  key={opt.value}
                  type="button"
                  className={`chip${resolution === opt.value ? " active" : ""}`}
                  onClick={() => setResolution(opt.value)}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>

          <div className="field-group">
            <label htmlFor="support-description">Describe the issue</label>
            <textarea
              id="support-description"
              className="field-input support-textarea"
              rows={4}
              minLength={5}
              maxLength={800}
              required
              placeholder="Share what happened so we can resolve it quickly..."
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              data-testid="support-description-input"
            />
          </div>

          <div style={{ display: "flex", gap: 10, justifyContent: "flex-end", flexWrap: "wrap" }}>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => setShowCompose(false)}
            >
              Cancel
            </button>
            <button
              type="submit"
              className="btn-primary"
              disabled={submitting || description.trim().length < 5}
              data-testid="submit-complaint-btn"
            >
              {submitting ? "Submitting..." : "Submit Complaint"}
            </button>
          </div>
        </form>
      )}

      {/* Tracker Filter & Master-Detail Layout */}
      <div className="support-filter-row" role="tablist" aria-label="Filter service requests">
        {(
          [
            ["ALL", `All (${tickets.length})`],
            ["ACTIVE", `Active (${counts.open + counts.inReview})`],
            ["RESOLVED", `Resolved (${counts.resolved})`],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={statusFilter === key}
            className={`chip num${statusFilter === key ? " active" : ""}`}
            onClick={() => setStatusFilter(key)}
          >
            {label}
          </button>
        ))}
      </div>

      {loading ? (
        <div className="surface-card">Loading service requests…</div>
      ) : filteredTickets.length === 0 ? (
        <div className="surface-card support-empty-state">
          <SupportIcon size={28} />
          <h2 style={{ margin: 0, fontSize: 18 }}>
            {tickets.length === 0 ? "No support requests yet" : "No requests match this filter"}
          </h2>
          <p className="muted-copy" style={{ margin: 0, maxWidth: "46ch", fontSize: 13.5 }}>
            {tickets.length === 0
              ? "Whenever something goes wrong with an order or the app, raise a complaint here and track every status update."
              : "Switch filters above to see your other complaints and service requests."}
          </p>
          {tickets.length === 0 && (
            <button
              type="button"
              className="btn-primary"
              onClick={() => setShowCompose(true)}
            >
              <PlusIcon size={16} />
              File Your First Complaint
            </button>
          )}
        </div>
      ) : (
        <div className="support-workspace-grid">
          {/* Left: Ticket List */}
          <div className="support-ticket-list" aria-label="Your support tickets">
            {filteredTickets.map((tkt) => {
              const isSelected = selectedTicket?.id === tkt.id;
              return (
                <button
                  key={tkt.id}
                  type="button"
                  className={`support-ticket-item${isSelected ? " active" : ""}`}
                  onClick={() => {
                    setSelectedTicketId(tkt.id);
                    router.replace(`/support?ticket=${tkt.id}`, { scroll: false });
                    if (typeof window !== "undefined" && window.innerWidth < 1024) {
                      window.requestAnimationFrame(() => {
                        detailRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
                      });
                    }
                  }}
                  data-testid={`support-ticket-row-${tkt.id}`}
                >
                  <div className="support-ticket-item-top">
                    <span className="num support-ticket-id">{tkt.id}</span>
                    <span className={`support-status-badge status-${tkt.status.toLowerCase()}`}>
                      {statusLabel(tkt.status)}
                    </span>
                  </div>
                  <div className="support-ticket-subject">{tkt.subject}</div>
                  <div className="support-ticket-meta num">
                    <span>{categoryLabel(tkt.issue_category)}</span>
                    <span>·</span>
                    <span>{resolutionLabel(tkt.requested_resolution)}</span>
                  </div>
                </button>
              );
            })}
          </div>

          {/* Right: Selected Ticket Detail & Live Timeline */}
          {selectedTicket && (
            <article
              ref={detailRef}
              className="surface-card support-detail-card"
              data-testid={`support-ticket-detail-${selectedTicket.id}`}
            >
              <div className="support-detail-head">
                <div>
                  <div className="support-detail-ids">
                    <span className="num support-ticket-id">{selectedTicket.id}</span>
                    <span className={`support-status-badge status-${selectedTicket.status.toLowerCase()}`}>
                      {statusLabel(selectedTicket.status)}
                    </span>
                  </div>
                  <h2 style={{ margin: "8px 0 4px", fontSize: 20 }}>{selectedTicket.subject}</h2>
                  <div className="muted-copy num" style={{ fontSize: 12.5 }}>
                    {categoryLabel(selectedTicket.issue_category)} ·{" "}
                    {resolutionLabel(selectedTicket.requested_resolution)} requested · Updated{" "}
                    {formatDateTime(selectedTicket.updated_at)}
                  </div>
                </div>

                {selectedTicket.status !== "RESOLVED" && (
                  <button
                    type="button"
                    className="btn-secondary"
                    disabled={resolving}
                    onClick={() => void handleResolveTicket()}
                    data-testid="resolve-ticket-btn"
                  >
                    <CheckIcon size={15} />
                    {resolving ? "Resolving..." : "Mark Resolved"}
                  </button>
                )}
              </div>

              {selectedTicket.order_id && (
                <div className="support-order-ref">
                  <div>
                    <strong>Linked Order: {selectedTicket.order_id}</strong>
                    {selectedTicket.restaurant_name && (
                      <span className="muted-copy" style={{ marginLeft: 8, fontSize: 13 }}>
                        {selectedTicket.restaurant_name}
                        {selectedTicket.order_grand_total != null
                          ? ` · ₹${selectedTicket.order_grand_total}`
                          : ""}
                      </span>
                    )}
                  </div>
                  <Link href={`/orders/${selectedTicket.order_id}`} className="btn-link-subtle">
                    View Order →
                  </Link>
                </div>
              )}

              {/* 3-Step Visual Progress Tracker */}
              <div className="support-progress-track" aria-label="Request progress timeline">
                {selectedTicket.timeline.map((step) => (
                  <div
                    key={step.key}
                    className={`support-track-step${step.completed ? " completed" : ""}${step.active ? " active" : ""}`}
                  >
                    <div className="support-track-dot" aria-hidden="true">
                      {step.completed ? <CheckIcon size={12} /> : null}
                    </div>
                    <div>
                      <div className="support-track-label">{step.label}</div>
                      <div className="support-track-detail">{step.detail}</div>
                    </div>
                  </div>
                ))}
              </div>

              {selectedTicket.resolution_note && (
                <div className="support-resolution-box">
                  <strong>Resolution Note</strong>
                  <p style={{ margin: "4px 0 0", fontSize: 13.5, lineHeight: 1.5 }}>
                    {selectedTicket.resolution_note}
                  </p>
                </div>
              )}

              {refunds.filter((r) => r.ticket_id === selectedTicket.id || (selectedTicket.order_id && r.order_id === selectedTicket.order_id)).length > 0 && (
                <div className="support-resolution-box" data-testid="ticket-refunds-box" style={{ marginTop: 10 }}>
                  <strong>Refund Updates</strong>
                  <ul style={{ margin: "6px 0 0", paddingLeft: 18, fontSize: 13 }}>
                    {refunds
                      .filter((r) => r.ticket_id === selectedTicket.id || (selectedTicket.order_id && r.order_id === selectedTicket.order_id))
                      .map((r) => (
                        <li key={r.id}>
                          <strong>{r.id}</strong>: ₹{r.amount_rupees.toFixed(2)} — {r.status_label}
                          {r.is_simulated && <span style={{ marginLeft: 6, fontWeight: 700, color: "var(--brand)" }}>[Simulated]</span>}
                          {r.failure_reason && <div className="muted-copy" style={{ fontSize: 12 }}>{r.failure_reason}</div>}
                        </li>
                      ))}
                  </ul>
                </div>
              )}

              {/* Chronological Updates & Conversation */}
              <div className="support-events-section">
                <h3 style={{ margin: 0, fontSize: 14.5, display: "flex", alignItems: "center", gap: 6 }}>
                  <MessageSquareIcon size={15} />
                  Activity &amp; Updates
                </h3>
                <ul className="support-events-list">
                  {selectedTicket.events.map((evt) => (
                    <li
                      key={evt.id}
                      className={`support-event-item actor-${evt.actor_type.toLowerCase()}`}
                    >
                      <div className="support-event-head">
                        <strong>{evt.actor_label}</strong>
                        <span className="muted-copy num" style={{ fontSize: 11.5 }}>
                          {formatDateTime(evt.created_at)}
                        </span>
                      </div>
                      <p className="support-event-msg">{evt.message}</p>
                    </li>
                  ))}
                </ul>
              </div>

              {selectedTicket.status !== "RESOLVED" && (
                <form
                  className="support-reply-form"
                  onSubmit={(e) => void handleSendMessage(e)}
                >
                  <label htmlFor="support-reply-input" className="sr-only">
                    Add a follow-up update
                  </label>
                  <input
                    id="support-reply-input"
                    type="text"
                    className="field-input"
                    maxLength={600}
                    placeholder="Add a follow-up detail for this request..."
                    value={replyDraft}
                    onChange={(e) => setReplyDraft(e.target.value)}
                    disabled={sendingReply}
                    data-testid="support-reply-input"
                  />
                  <button
                    type="submit"
                    className="btn-primary"
                    disabled={sendingReply || replyDraft.trim().length < 2}
                    data-testid="support-reply-send-btn"
                  >
                    <SendIcon size={15} />
                    {sendingReply ? "Sending..." : "Send"}
                  </button>
                </form>
              )}
            </article>
          )}
        </div>
      )}

      <SupportChatDrawer
        open={chatOpen}
        onClose={() => setChatOpen(false)}
        orders={orders}
        initialOrderId={orderId}
      />
    </div>
  );
}

export default function SupportPage() {
  return (
    <Suspense
      fallback={
        <div className="page-container">
          <div className="surface-card">Loading support desk…</div>
        </div>
      }
    >
      <SupportPageInner />
    </Suspense>
  );
}
