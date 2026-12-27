"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import {
  BagIcon, LinkIcon, MessageSquareIcon, RotateCcwIcon, ShieldCheckIcon,
} from "@/components/customer/icons";
import { GenieFab } from "@/components/common/genie-fab";
import type {
  CrmAgentOverview,
  CrmFormalComplaint,
  CrmOrderTrackingDetail,
  CrmOrderTrackingItem,
  CrmRefundTransaction,
  SupportConversation,
} from "@/types/crm";
import { CrmGeniePanel } from "./crm-genie-panel";
import { CrmMcpConnections } from "./crm-mcp-connections";
import styles from "./crm.module.css";

type AgentSection = "queue" | "orders" | "complaints" | "mcp";

const NAV_ITEMS: Array<{ id: AgentSection; label: string; icon: typeof MessageSquareIcon }> = [
  { id: "queue", label: "Support Queue", icon: MessageSquareIcon },
  { id: "orders", label: "Track Orders", icon: BagIcon },
  { id: "complaints", label: "Formal Complaints", icon: ShieldCheckIcon },
  { id: "mcp", label: "Connect AI (MCP)", icon: LinkIcon },
];

export function CrmAgentConsole() {
  const { user, token, logout, isLoading } = useAuth();
  const router = useRouter();
  const [section, setSection] = useState<AgentSection>("queue");
  const [genieOpen, setGenieOpen] = useState(false);

  const [overview, setOverview] = useState<CrmAgentOverview | null>(null);
  const [conversations, setConversations] = useState<SupportConversation[]>([]);
  const [selectedConv, setSelectedConv] = useState<SupportConversation | null>(null);
  const [scope, setScope] = useState<"all" | "mine" | "unassigned">("all");
  const [replyText, setReplyText] = useState("");
  const [isInternal, setIsInternal] = useState(false);
  const [refundAmountRupees, setRefundAmountRupees] = useState("100");
  const [refundBusy, setRefundBusy] = useState(false);
  const [orderRefunds, setOrderRefunds] = useState<CrmRefundTransaction[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Order tracking state
  const [orderQuery, setOrderQuery] = useState("");
  const [orderFilter, setOrderFilter] = useState("MISSING_OR_CANCELLED");
  const [orders, setOrders] = useState<CrmOrderTrackingItem[]>([]);
  const [orderDetail, setOrderDetail] = useState<CrmOrderTrackingDetail | null>(null);

  // Formal complaints state
  const [complaints, setComplaints] = useState<CrmFormalComplaint[]>([]);
  const [cOrderId, setCOrderId] = useState("");
  const [cConvId, setCConvId] = useState("");
  const [cTarget, setCTarget] = useState<"DELIVERY_PARTNER" | "RESTAURANT" | "ORDER">("DELIVERY_PARTNER");
  const [cCategory, setCCategory] = useState("DELIVERY_PARTNER_BEHAVIOUR");
  const [cResolution, setCResolution] = useState("FORMAL_WARNING");
  const [cSubject, setCSubject] = useState("");
  const [cDesc, setCDesc] = useState("");

  const loadQueue = useCallback(async () => {
    if (!token) return;
    try {
      const [ov, convs] = await Promise.all([
        apiFetch<CrmAgentOverview>("/api/crm/agent/overview", { token, cache: "no-store" }),
        apiFetch<SupportConversation[]>(`/api/crm/agent/conversations?scope=${scope}`, {
          token,
          cache: "no-store",
        }),
      ]);
      setOverview(ov);
      setConversations(convs);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load support queue.");
    }
  }, [token, scope]);

  const loadOrders = useCallback(async () => {
    if (!token) return;
    try {
      const qs = new URLSearchParams();
      if (orderFilter) qs.set("status", orderFilter);
      if (orderQuery.trim()) qs.set("q", orderQuery.trim());
      const rows = await apiFetch<CrmOrderTrackingItem[]>(`/api/crm/agent/orders/track?${qs}`, {
        token,
        cache: "no-store",
      });
      setOrders(rows);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load orders.");
    }
  }, [token, orderFilter, orderQuery]);

  const loadComplaints = useCallback(async () => {
    if (!token) return;
    try {
      const rows = await apiFetch<CrmFormalComplaint[]>("/api/crm/agent/complaints", {
        token,
        cache: "no-store",
      });
      setComplaints(rows);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load complaints.");
    }
  }, [token]);

  useEffect(() => {
    if (!token) return;
    if (section === "queue") void loadQueue();
    if (section === "orders") void loadOrders();
    if (section === "complaints") void loadComplaints();
  }, [token, section, loadQueue, loadOrders, loadComplaints]);

  const openConversation = async (id: string) => {
    if (!token) return;
    try {
      const detail = await apiFetch<SupportConversation>(`/api/crm/agent/conversations/${id}`, {
        token,
        cache: "no-store",
      });
      setSelectedConv(detail);
      setCConvId(detail.id);
      if (detail.order_id) {
        setCOrderId(detail.order_id);
        void apiFetch<CrmRefundTransaction[]>(`/api/crm/agent/refunds?order_id=${encodeURIComponent(detail.order_id)}`, { token })
          .then(setOrderRefunds)
          .catch(() => setOrderRefunds([]));
      } else {
        setOrderRefunds([]);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load conversation.");
    }
  };

  const handleClaim = async (id: string) => {
    if (!token) return;
    setError(null);
    const updated = await apiFetch<SupportConversation>(
      `/api/crm/agent/conversations/${id}/claim`,
      { method: "POST", token },
    );
    setSelectedConv(updated);
    setNotice(`Claimed ${updated.id}.`);
    await loadQueue();
  };

  const handleReply = async (e: FormEvent) => {
    e.preventDefault();
    if (!token || !selectedConv || !replyText.trim()) return;
    setError(null);
    const updated = await apiFetch<SupportConversation>(
      `/api/crm/agent/conversations/${selectedConv.id}/messages`,
      {
        method: "POST",
        token,
        body: JSON.stringify({ content: replyText.trim(), is_internal: isInternal }),
      },
    );
    setSelectedConv(updated);
    setReplyText("");
    await loadQueue();
  };

  const handleEscalate = async (flagLegal: boolean) => {
    if (!token || !selectedConv) return;
    setError(null);
    const updated = await apiFetch<SupportConversation>(
      `/api/crm/agent/conversations/${selectedConv.id}/escalate`,
      {
        method: "POST",
        token,
        body: JSON.stringify({
          reason: flagLegal
            ? "Escalated for manager review and potential legal assistance."
            : "Escalated for Customer Relationship Manager oversight.",
          priority: flagLegal ? "URGENT" : "HIGH",
          flag_legal_review: flagLegal,
        }),
      },
    );
    setSelectedConv(updated);
    setNotice(`Escalated ${updated.id} to Relationship Manager.`);
    await loadQueue();
  };

  const handleResolve = async () => {
    if (!token || !selectedConv) return;
    setError(null);
    const updated = await apiFetch<SupportConversation>(
      `/api/crm/agent/conversations/${selectedConv.id}/resolve`,
      {
        method: "POST",
        token,
        body: JSON.stringify({ note: "Resolved by Customer Relationship Agent." }),
      },
    );
    setSelectedConv(updated);
    setNotice(`Resolved ${updated.id}.`);
    await loadQueue();
  };

  const handleIssueRefund = async () => {
    if (!token || !selectedConv?.order_id) return;
    const rupees = Math.round(Number(refundAmountRupees));
    if (!Number.isFinite(rupees) || rupees <= 0) {
      setError("Enter a valid positive refund amount in ₹.");
      return;
    }
    setRefundBusy(true);
    setError(null);
    setNotice(null);
    try {
      const created = await apiFetch<CrmRefundTransaction>("/api/crm/agent/refunds", {
        method: "POST",
        token,
        body: JSON.stringify({
          order_id: selectedConv.order_id,
          ticket_id: selectedConv.linked_ticket_id,
          refund_type: "PARTIAL",
          amount_paise: rupees * 100,
          idempotency_key: `crm-${selectedConv.id}-${selectedConv.order_id}-${rupees}`,
          reason: `Issued during CRM investigation of ${selectedConv.id}`,
        }),
      });
      setNotice(`Refund ${created.id}: ₹${created.amount_rupees.toFixed(2)} — ${created.status_label}`);
      const list = await apiFetch<CrmRefundTransaction[]>(
        `/api/crm/agent/refunds?order_id=${encodeURIComponent(selectedConv.order_id)}`,
        { token },
      );
      setOrderRefunds(list);
      const detail = await apiFetch<SupportConversation>(
        `/api/crm/agent/conversations/${selectedConv.id}`,
        { token },
      );
      setSelectedConv(detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not issue refund.");
    } finally {
      setRefundBusy(false);
    }
  };

  const handleRetryRefund = async (refundId: string) => {
    if (!token || !selectedConv?.order_id) return;
    setRefundBusy(true);
    setError(null);
    try {
      const updated = await apiFetch<CrmRefundTransaction>(`/api/crm/agent/refunds/${refundId}/retry`, {
        method: "POST",
        token,
        body: JSON.stringify({}),
      });
      setNotice(`Refund ${updated.id} retried → ${updated.status_label}`);
      const list = await apiFetch<CrmRefundTransaction[]>(
        `/api/crm/agent/refunds?order_id=${encodeURIComponent(selectedConv.order_id)}`,
        { token },
      );
      setOrderRefunds(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Retry failed.");
    } finally {
      setRefundBusy(false);
    }
  };

  const handleFileComplaint = async (e: FormEvent) => {
    e.preventDefault();
    if (!token || cDesc.trim().length < 10) return;
    setError(null);
    setNotice(null);
    try {
      const created = await apiFetch<{ id: string }>("/api/crm/agent/complaints/formal", {
        method: "POST",
        token,
        body: JSON.stringify({
          order_id: cOrderId.trim() || null,
          conversation_id: cConvId.trim() || null,
          target_type: cTarget,
          issue_category: cCategory,
          requested_resolution: cResolution,
          subject: cSubject.trim(),
          description: cDesc.trim(),
        }),
      });
      setNotice(`Formal complaint ${created.id} registered.`);
      setCSubject("");
      setCDesc("");
      await loadComplaints();
      await loadQueue();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not register complaint.");
    }
  };

  if (isLoading) {
    return <div className="auth-stage"><p className="muted-copy">Loading Agent Portal…</p></div>;
  }

  if (!user || !token) {
    return (
      <div className="auth-stage">
        <section className="surface-card auth-card">
          <h1>Sign in required</h1>
          <p className="muted-copy">Sign in with your Customer Relationship Agent account.</p>
          <button type="button" className="btn-primary" onClick={() => router.push("/login")}>
            Go to sign in
          </button>
        </section>
      </div>
    );
  }

  if (user.accountType !== "CUSTOMER_RELATIONSHIP_AGENT") {
    return (
      <div className="auth-stage">
        <section className="surface-card auth-card">
          <h1>Access denied</h1>
          <p className="muted-copy">This portal is restricted to Customer Relationship Agents.</p>
          <button type="button" className="btn-secondary" onClick={() => void logout()}>
            Sign out
          </button>
        </section>
      </div>
    );
  }

  return (
    <div className={styles.shell}>
      <header className={styles.topbar}>
        <div className={styles.brandGroup}>
          <div className={styles.brandMark}>T</div>
          <div className={styles.brandMeta}>
            <strong className={styles.brandTitle}>Twiggy Care Desk</strong>
            <span className={styles.muted}>{user.fullName || user.email}</span>
          </div>
          <span className={styles.rolePill}>Relationship Agent</span>
        </div>
        <div className={styles.topbarActions}>
          <button
            type="button"
            className={`${styles.secondaryBtn} ${styles.signOutBtn}`}
            onClick={() => void logout()}
          >
            Sign out
          </button>
        </div>
      </header>

      <div className={styles.layout}>
        <nav className={styles.sidebar} aria-label="Agent navigation">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.id}
                type="button"
                className={`${styles.navBtn} ${section === item.id ? styles.navBtnActive : ""}`}
                onClick={() => setSection(item.id)}
              >
                <Icon size={17} /> {item.label}
              </button>
            );
          })}
        </nav>

        <main className={styles.main}>
          {error && <div className={styles.error} role="alert">{error}</div>}
          {notice && <div className={styles.notice} role="status">{notice}</div>}

          {overview && (
            <div className={styles.kpiGrid}>
              <div className={styles.kpiCard}><span>My Active Chats</span><strong>{overview.assigned_active}</strong></div>
              <div className={styles.kpiCard}><span>Waiting Unassigned</span><strong>{overview.waiting_unassigned}</strong></div>
              <div className={styles.kpiCard}><span>Flagged Missing / Cancelled</span><strong>{overview.missing_or_cancelled_orders}</strong></div>
              <div className={styles.kpiCard}><span>Formal Complaints Filed</span><strong>{overview.formal_complaints_filed}</strong></div>
            </div>
          )}

          {section === "queue" && (
            <div className={styles.split}>
              <div className={styles.card}>
                <div className={styles.row}>
                  <select
                    className={styles.select}
                    style={{ width: "auto" }}
                    value={scope}
                    onChange={(e) => setScope(e.target.value as "all" | "mine" | "unassigned")}
                  >
                    <option value="all">All conversations</option>
                    <option value="mine">Assigned to me</option>
                    <option value="unassigned">Waiting unassigned</option>
                  </select>
                  <button type="button" className={styles.secondaryBtn} onClick={() => void loadQueue()}>
                    <RotateCcwIcon size={14} /> Refresh
                  </button>
                </div>
                <div className={styles.list}>
                  {conversations.length === 0 ? (
                    <p className={styles.muted}>No conversations match this filter.</p>
                  ) : (
                    conversations.map((c) => (
                      <button
                        key={c.id}
                        type="button"
                        className={`${styles.listItem} ${selectedConv?.id === c.id ? styles.listItemActive : ""}`}
                        onClick={() => void openConversation(c.id)}
                      >
                        <div className={styles.row}>
                          <strong style={{ fontSize: 13 }}>{c.subject || c.id}</strong>
                          <span className={`${styles.badge} ${c.status === "WAITING_AGENT" ? styles.badgeWarn : styles.badgeBrand}`}>
                            {c.status.replaceAll("_", " ")}
                          </span>
                        </div>
                        <span className={styles.muted}>
                          {c.customer_name} {c.order_id ? `· ${c.order_id}` : ""}
                        </span>
                      </button>
                    ))
                  )}
                </div>
              </div>

              <div className={styles.card}>
                {!selectedConv ? (
                  <p className={styles.muted}>Select a conversation to view history, reply, escalate, or register a formal complaint.</p>
                ) : (
                  <>
                    <div className={styles.row}>
                      <div>
                        <h3 style={{ margin: 0, fontSize: 16 }}>{selectedConv.subject}</h3>
                        <span className={styles.muted}>
                          {selectedConv.id} · {selectedConv.customer_name} ({selectedConv.customer_email || "customer"})
                          {selectedConv.order_id ? ` · Order ${selectedConv.order_id}` : ""}
                        </span>
                      </div>
                      <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                        <button type="button" className={styles.secondaryBtn} onClick={() => void handleClaim(selectedConv.id)}>
                          Claim
                        </button>
                        <button type="button" className={styles.secondaryBtn} onClick={() => void handleEscalate(false)}>
                          Escalate to Manager
                        </button>
                        <button type="button" className={styles.secondaryBtn} onClick={() => void handleEscalate(true)}>
                          Flag Legal
                        </button>
                        <button type="button" className={styles.primaryBtn} onClick={() => void handleResolve()}>
                          Resolve
                        </button>
                      </div>
                    </div>

                    {selectedConv.escalation_reason && (
                      <div className={styles.notice}>
                        Escalation reason: <strong>{selectedConv.escalation_reason.replaceAll("_", " ")}</strong>
                      </div>
                    )}

                    <div className={styles.chatStream}>
                      {selectedConv.messages.map((m) => (
                        <div
                          key={m.id}
                          className={`${styles.bubble} ${
                            m.sender_type === "SYSTEM"
                              ? styles.bubbleSystem
                              : m.is_internal
                                ? styles.bubbleInternal
                                : m.sender_type === "AGENT" || m.sender_type === "MANAGER"
                                  ? styles.bubbleStaff
                                  : ""
                          }`}
                        >
                          <div style={{ fontSize: 11, fontWeight: 700, opacity: 0.75, marginBottom: 2 }}>
                            {m.sender_label} {m.is_internal ? "(Internal Note)" : ""}
                          </div>
                          {m.content}
                        </div>
                      ))}
                    </div>

                    <form onSubmit={(e) => void handleReply(e)} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                      <textarea
                        className={styles.textarea}
                        rows={2}
                        placeholder="Write a reply to the customer or an internal note…"
                        value={replyText}
                        onChange={(e) => setReplyText(e.target.value)}
                      />
                      <div className={styles.row}>
                        <label style={{ display: "flex", alignItems: "center", gap: 6, fontSize: 13 }}>
                          <input
                            type="checkbox"
                            checked={isInternal}
                            onChange={(e) => setIsInternal(e.target.checked)}
                          />
                          Internal note (hidden from customer)
                        </label>
                        <button type="submit" className={styles.primaryBtn} disabled={!replyText.trim()}>
                          {isInternal ? "Add Note" : "Send Reply"}
                        </button>
                      </div>
                    </form>

                    {selectedConv.order_id && (
                      <div style={{ marginTop: 12, paddingTop: 12, borderTop: "1px solid var(--border)" }} data-testid="crm-refund-panel">
                        <div className={styles.row} style={{ marginBottom: 8 }}>
                          <strong style={{ fontSize: 13.5 }}>Simulated Refund ({selectedConv.order_id})</strong>
                          <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
                            <input
                              className={styles.input}
                              style={{ width: 92 }}
                              type="number"
                              min={1}
                              value={refundAmountRupees}
                              onChange={(e) => setRefundAmountRupees(e.target.value)}
                              aria-label="Refund amount in rupees"
                            />
                            <button
                              type="button"
                              className={styles.primaryBtn}
                              disabled={refundBusy}
                              onClick={() => void handleIssueRefund()}
                              data-testid="crm-issue-refund-btn"
                            >
                              {refundBusy ? "Processing…" : "Issue Simulated Refund"}
                            </button>
                          </div>
                        </div>
                        {orderRefunds.length > 0 && (
                          <ul style={{ margin: "4px 0 0", paddingLeft: 18, fontSize: 12.5 }}>
                            {orderRefunds.map((r) => (
                              <li key={r.id}>
                                <strong>{r.id}</strong>: ₹{r.amount_rupees.toFixed(2)} — {r.status_label}
                                {(r.status === "PROVIDER_UNAVAILABLE" || r.status === "FAILED") && (
                                  <button
                                    type="button"
                                    className={styles.secondaryBtn}
                                    style={{ marginLeft: 8, padding: "2px 8px", fontSize: 11.5 }}
                                    onClick={() => void handleRetryRefund(r.id)}
                                  >
                                    Retry
                                  </button>
                                )}
                              </li>
                            ))}
                          </ul>
                        )}
                      </div>
                    )}
                  </>
                )}
              </div>
            </div>
          )}

          {section === "orders" && (
            <div className={styles.card}>
              <div className={styles.row}>
                <h2 style={{ margin: 0, fontSize: 18 }}>Track Missing, Cancelled &amp; Active Orders</h2>
                <div className={styles.filterBar}>
                  <input
                    className={`${styles.input} ${styles.searchInput}`}
                    placeholder="Order ID, restaurant, partner…"
                    value={orderQuery}
                    onChange={(e) => setOrderQuery(e.target.value)}
                  />
                  <select
                    className={styles.select}
                    style={{ width: "auto" }}
                    value={orderFilter}
                    onChange={(e) => setOrderFilter(e.target.value)}
                  >
                    <option value="MISSING_OR_CANCELLED">Missing / Cancelled</option>
                    <option value="ACTIVE">Active orders</option>
                    <option value="">All orders</option>
                  </select>
                  <button type="button" className={styles.primaryBtn} onClick={() => void loadOrders()}>
                    Search
                  </button>
                </div>
              </div>
              <div className={styles.tableWrap}>
                <table className={styles.table}>
                  <thead>
                    <tr>
                      <th>Order</th>
                      <th>Status</th>
                      <th>Restaurant</th>
                      <th>Partner</th>
                      <th>Total</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {orders.map((o) => (
                      <tr key={o.order_id}>
                        <td data-label="Order" className={styles.mono}>{o.order_id}</td>
                        <td data-label="Status"><span className={`${styles.badge} ${o.is_missing_or_cancelled ? styles.badgeWarn : ""}`}>{o.status}</span></td>
                        <td data-label="Restaurant">{o.restaurant_name}</td>
                        <td data-label="Partner">{o.delivery_partner_name || "Unassigned"}</td>
                        <td data-label="Total">₹{o.grand_total}</td>
                        <td data-label="Action" data-actions="true">
                          <button
                            type="button"
                            className={styles.secondaryBtn}
                            onClick={async () => {
                              const d = await apiFetch<CrmOrderTrackingDetail>(
                                `/api/crm/agent/orders/${o.order_id}/track`,
                                { token, cache: "no-store" },
                              );
                              setOrderDetail(d);
                              setCOrderId(d.order_id);
                            }}
                          >
                            Investigate
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {orderDetail && (
                <div className={styles.notice} style={{ display: "grid", gap: 6 }}>
                  <strong>Order {orderDetail.order_id} — {orderDetail.status}</strong>
                  <span>Customer: {orderDetail.customer_name} ({orderDetail.customer_email})</span>
                  <span>Restaurant: {orderDetail.restaurant_name} · Delivery Partner: {orderDetail.delivery_partner_name || "None"} ({orderDetail.delivery_vehicle || "n/a"})</span>
                  <span>Invoice: {orderDetail.invoice_number || "n/a"} · Txn: {orderDetail.transaction_id || "n/a"}</span>
                  <span>Waitlist / Dispatch: {orderDetail.dispatch_status} {orderDetail.waitlist_reason ? `(${orderDetail.waitlist_reason})` : ""}</span>
                </div>
              )}
            </div>
          )}

          {section === "complaints" && (
            <div style={{ display: "grid", gap: 16 }}>
              <form className={styles.card} onSubmit={(e) => void handleFileComplaint(e)}>
                <h2 style={{ margin: 0, fontSize: 18 }}>Register Formal Complaint</h2>
                <p className={styles.muted} style={{ margin: 0 }}>
                  File a formal complaint about a restaurant or delivery partner&apos;s behaviour, missing order, or unexpected cancellation.
                </p>
                <div className={styles.formGrid}>
                  <label className={styles.fieldLabel}>
                    Order ID
                    <input className={styles.input} value={cOrderId} onChange={(e) => setCOrderId(e.target.value)} placeholder="TWG-..." />
                  </label>
                  <label className={styles.fieldLabel}>
                    Conversation ID (optional)
                    <input className={styles.input} value={cConvId} onChange={(e) => setCConvId(e.target.value)} placeholder="CONV-..." />
                  </label>
                  <label className={styles.fieldLabel}>
                    Complaint Target
                    <select className={styles.select} value={cTarget} onChange={(e) => setCTarget(e.target.value as "DELIVERY_PARTNER" | "RESTAURANT" | "ORDER")}>
                      <option value="DELIVERY_PARTNER">Delivery Partner</option>
                      <option value="RESTAURANT">Restaurant</option>
                      <option value="ORDER">Order / Dispatch</option>
                    </select>
                  </label>
                  <label className={styles.fieldLabel}>
                    Category
                    <select className={styles.select} value={cCategory} onChange={(e) => setCCategory(e.target.value)}>
                      <option value="DELIVERY_PARTNER_BEHAVIOUR">Delivery Partner Behaviour</option>
                      <option value="RESTAURANT_BEHAVIOUR">Restaurant Behaviour</option>
                      <option value="MISSING_ORDER">Missing Order</option>
                      <option value="CANCELLED_ORDER">Cancelled Order</option>
                      <option value="FOOD_QUALITY">Food Quality</option>
                      <option value="LATE_DELIVERY">Late Delivery</option>
                    </select>
                  </label>
                  <label className={styles.fieldLabel}>
                    Requested Action
                    <select className={styles.select} value={cResolution} onChange={(e) => setCResolution(e.target.value)}>
                      <option value="FORMAL_WARNING">Formal Warning</option>
                      <option value="LEGAL_REVIEW">Legal Review</option>
                      <option value="REFUND">Refund</option>
                      <option value="QUALITY_AUDIT">Quality Audit</option>
                    </select>
                  </label>
                  <label className={styles.fieldLabel}>
                    Subject
                    <input className={styles.input} value={cSubject} onChange={(e) => setCSubject(e.target.value)} placeholder="Summary title" />
                  </label>
                </div>
                <label className={styles.fieldLabel}>
                  Detailed description
                  <textarea
                    className={styles.textarea}
                    rows={3}
                    required
                    minLength={10}
                    value={cDesc}
                    onChange={(e) => setCDesc(e.target.value)}
                    placeholder="Document what happened, timestamps, and customer statement…"
                  />
                </label>
                <div>
                  <button type="submit" className={styles.primaryBtn}>Register Formal Complaint</button>
                </div>
              </form>

              <div className={styles.card}>
                <h3 style={{ margin: 0, fontSize: 15 }}>Recent Complaints</h3>
                <div className={styles.tableWrap}>
                  <table className={styles.table}>
                    <thead>
                      <tr>
                        <th>Ticket</th>
                        <th>Target</th>
                        <th>Category</th>
                        <th>Order</th>
                        <th>Status</th>
                        <th>Filed By</th>
                      </tr>
                    </thead>
                    <tbody>
                      {complaints.map((t) => (
                        <tr key={t.id}>
                          <td data-label="Ticket" className={styles.mono}>{t.id}</td>
                          <td data-label="Target">{t.target_type}</td>
                          <td data-label="Category">{t.issue_category.replaceAll("_", " ")}</td>
                          <td data-label="Order" className={styles.mono}>{t.order_id || "—"}</td>
                          <td data-label="Status"><span className={styles.badge}>{t.status}</span></td>
                          <td data-label="Filed By">{t.filed_by_name || "Customer"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}

          {section === "mcp" && <CrmMcpConnections role="AGENT" token={token} />}
        </main>
      </div>

      <nav className={styles.mobileNav} aria-label="Agent mobile navigation">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          return (
            <button
              key={item.id}
              type="button"
              className={`${styles.mobileNavBtn} ${section === item.id ? styles.mobileNavBtnActive : ""}`}
              onClick={() => setSection(item.id)}
            >
              <Icon size={16} />
              {item.label.split(" ")[0]}
            </button>
          );
        })}
      </nav>

      <GenieFab
        open={genieOpen}
        onClick={() => setGenieOpen(true)}
        label="Open Agent Genie assistant"
        testId="agent-genie-toggle"
      />

      <CrmGeniePanel role="AGENT" token={token} open={genieOpen} onClose={() => setGenieOpen(false)} />
    </div>
  );
}
