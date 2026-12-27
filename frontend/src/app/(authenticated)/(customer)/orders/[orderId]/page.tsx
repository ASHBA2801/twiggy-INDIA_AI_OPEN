"use client";

import { use, useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import { ApiError, apiFetch, getOrderWebSocketUrl } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import { useCart } from "@/providers/cart-provider";
import type {
  CustomerOrder,
  SupportIssueCategory,
  SupportResolutionType,
  SupportTicket,
  TrackingConnectionState,
  TrackingPacket,
} from "@/types/customer";
import { OrderTrackingMap } from "@/components/customer/order-tracking-map";
import { ArrowLeftIcon, BikeIcon, SupportIcon } from "@/components/customer/icons";

const STATUS_RANK: Record<string, number> = {
  CONFIRMED: 1,
  PREPARING: 2,
  PACKED: 3,
  ORDER_READY: 4,
  PICKED_UP: 5,
  ON_THE_WAY: 6,
  DELIVERED: 7,
  CANCELLED: 7,
};
const TERMINAL_STATUSES = new Set(["DELIVERED", "CANCELLED"]);
const POLL_BACKOFF_MS = [1500, 3000, 6000, 10000];
const WS_RECONNECT_BACKOFF_MS = [1500, 3000, 6000, 12000];
const STALE_THRESHOLD_MS = 20000;

function parseTimeMs(iso?: string | null): number {
  if (!iso) return 0;
  const ms = Date.parse(iso);
  return Number.isFinite(ms) ? ms : 0;
}

export default function OrderTrackingPage({
  params,
}: {
  params: Promise<{ orderId: string }>;
}) {
  const { orderId } = use(params);
  const { token } = useAuth();
  const { showToast } = useCart();
  const [order, setOrder] = useState<CustomerOrder | null>(null);
  const [packet, setPacket] = useState<TrackingPacket | null>(null);
  const [wsConnected, setWsConnected] = useState(false);
  const [connectionState, setConnectionState] = useState<TrackingConnectionState>("connecting");
  const [lastUpdatedAt, setLastUpdatedAt] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Freshness & lifecycle refs so older responses never overwrite newer state
  const freshnessRef = useRef<{ statusRank: number; updatedAtMs: number; packetTsMs: number }>({
    statusRank: 0,
    updatedAtMs: 0,
    packetTsMs: 0,
  });
  const lastUpdateMsRef = useRef<number>(0);
  const isTerminalRef = useRef<boolean>(false);
  const authFailedRef = useRef<boolean>(false);
  const wsConnectedRef = useRef<boolean>(false);

  const applyTrackingPacket = useCallback((incoming: TrackingPacket, sourceUpdatedAt?: string) => {
    const incomingRank = STATUS_RANK[incoming.status] ?? 0;
    const incomingUpdatedMs = parseTimeMs(incoming.updated_at ?? sourceUpdatedAt);
    const incomingTsMs = parseTimeMs(incoming.timestamp);
    const cur = freshnessRef.current;

    if (incomingRank < cur.statusRank) return false;
    if (incomingRank === cur.statusRank) {
      if (incomingUpdatedMs && cur.updatedAtMs && incomingUpdatedMs < cur.updatedAtMs) return false;
      if (
        incomingUpdatedMs === cur.updatedAtMs &&
        incomingTsMs &&
        cur.packetTsMs &&
        incomingTsMs < cur.packetTsMs
      ) {
        return false;
      }
    }

    freshnessRef.current = {
      statusRank: Math.max(cur.statusRank, incomingRank),
      updatedAtMs: Math.max(cur.updatedAtMs, incomingUpdatedMs),
      packetTsMs: Math.max(cur.packetTsMs, incomingTsMs),
    };
    const stamp = incoming.timestamp || new Date().toISOString();
    lastUpdateMsRef.current = Date.now();
    setLastUpdatedAt(stamp);
    setPacket(incoming);
    setOrder((prev) =>
      prev
        ? {
            ...prev,
            status: incoming.status,
            dispatch_status: incoming.dispatch_status ?? prev.dispatch_status,
            package_tracking_live: incoming.package_tracking_live ?? prev.package_tracking_live,
            delivery_partner_name: incoming.delivery_partner_name ?? prev.delivery_partner_name,
            delivery_vehicle: incoming.delivery_vehicle ?? prev.delivery_vehicle,
          }
        : prev,
    );
    if (TERMINAL_STATUSES.has(incoming.status)) {
      isTerminalRef.current = true;
      setConnectionState("terminal");
    }
    return true;
  }, []);

  const applyOrderSnapshot = useCallback(
    (incomingOrder: CustomerOrder) => {
      const incomingRank = STATUS_RANK[incomingOrder.status] ?? 0;
      const incomingUpdatedMs = parseTimeMs(incomingOrder.updated_at);
      const cur = freshnessRef.current;

      const isOlder =
        incomingRank < cur.statusRank ||
        (incomingRank === cur.statusRank &&
          incomingUpdatedMs > 0 &&
          cur.updatedAtMs > 0 &&
          incomingUpdatedMs < cur.updatedAtMs);

      if (isOlder) return false;

      freshnessRef.current = {
        statusRank: Math.max(cur.statusRank, incomingRank),
        updatedAtMs: Math.max(cur.updatedAtMs, incomingUpdatedMs),
        packetTsMs: cur.packetTsMs,
      };
      lastUpdateMsRef.current = Date.now();
      setLastUpdatedAt(incomingOrder.updated_at || new Date().toISOString());
      setOrder(incomingOrder);
      if (incomingOrder.tracking) {
        applyTrackingPacket(incomingOrder.tracking, incomingOrder.updated_at);
      }
      if (TERMINAL_STATUSES.has(incomingOrder.status)) {
        isTerminalRef.current = true;
        setConnectionState("terminal");
      }
      return true;
    },
    [applyTrackingPacket],
  );

  // Order-scoped support tickets & quick complaint form
  const [tickets, setTickets] = useState<SupportTicket[]>([]);
  const [showComplaintForm, setShowComplaintForm] = useState(false);
  const [issueCategory, setIssueCategory] = useState<SupportIssueCategory>("FOOD_QUALITY");
  const [requestedResolution, setRequestedResolution] = useState<SupportResolutionType>("REFUND");
  const [complaintText, setComplaintText] = useState("");
  const [submittingComplaint, setSubmittingComplaint] = useState(false);

  const loadOrderTickets = useCallback(async () => {
    if (!token || !orderId) return;
    try {
      const rows = await apiFetch<SupportTicket[]>(
        `/api/customer/support/tickets?order_id=${encodeURIComponent(orderId)}`,
        { token },
      );
      setTickets(rows);
    } catch {
      // Non-fatal on tracking page
    }
  }, [token, orderId]);

  useEffect(() => {
    freshnessRef.current = { statusRank: 0, updatedAtMs: 0, packetTsMs: 0 };
    lastUpdateMsRef.current = 0;
    isTerminalRef.current = false;
    authFailedRef.current = false;
    setOrder(null);
    setPacket(null);
    setLastUpdatedAt(null);
    setError(null);
    setConnectionState("connecting");
    if (!token) return;
    const ctrl = new AbortController();
    apiFetch<CustomerOrder>(`/api/customer/orders/${orderId}`, {
      token,
      bypassCache: true,
      signal: ctrl.signal,
    })
      .then((res) => {
        applyOrderSnapshot(res);
      })
      .catch((err) => {
        if (ctrl.signal.aborted) return;
        if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
          authFailedRef.current = true;
          setConnectionState("unauthorized");
        }
        setError(err instanceof Error ? err.message : "Could not load order.");
      });
    void loadOrderTickets();
    return () => ctrl.abort();
  }, [token, orderId, loadOrderTickets, applyOrderSnapshot]);

  const handleSubmitComplaint = async (e: FormEvent) => {
    e.preventDefault();
    if (!token || !order || complaintText.trim().length < 5) return;
    setSubmittingComplaint(true);
    setError(null);
    try {
      const created = await apiFetch<SupportTicket>("/api/customer/support/tickets", {
        method: "POST",
        token,
        body: JSON.stringify({
          order_id: order.id,
          issue_category: issueCategory,
          requested_resolution: requestedResolution,
          description: complaintText.trim(),
        }),
      });
      setTickets((prev) => [created, ...prev]);
      setComplaintText("");
      setShowComplaintForm(false);
      showToast(`Support ticket ${created.id} created`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not raise complaint.");
    } finally {
      setSubmittingComplaint(false);
    }
  };

  useEffect(() => {
    if (!token || !orderId) {
      setWsConnected(false);
      return;
    }

    let ws: WebSocket | null = null;
    let closed = false;
    let pollTimer: number | null = null;
    let reconnectTimer: number | null = null;
    let staleTimer: number | null = null;
    let pollAttempt = 0;
    let wsAttempt = 0;
    let pollSeq = 0;
    let activeAbort: AbortController | null = null;

    const clearTimers = () => {
      if (pollTimer !== null) {
        window.clearTimeout(pollTimer);
        pollTimer = null;
      }
      if (reconnectTimer !== null) {
        window.clearTimeout(reconnectTimer);
        reconnectTimer = null;
      }
      if (staleTimer !== null) {
        window.clearInterval(staleTimer);
        staleTimer = null;
      }
      if (activeAbort) {
        activeAbort.abort();
        activeAbort = null;
      }
    };

    const stopAll = (reasonState: TrackingConnectionState) => {
      clearTimers();
      wsConnectedRef.current = false;
      setWsConnected(false);
      setConnectionState(reasonState);
      if (ws) {
        const sock = ws;
        ws = null;
        sock.close();
      }
    };

    const schedulePoll = () => {
      if (closed || isTerminalRef.current || authFailedRef.current || pollTimer !== null) return;
      const delay = POLL_BACKOFF_MS[Math.min(pollAttempt, POLL_BACKOFF_MS.length - 1)];
      pollTimer = window.setTimeout(async () => {
        pollTimer = null;
        if (closed || isTerminalRef.current || authFailedRef.current) return;
        const mySeq = ++pollSeq;
        activeAbort?.abort();
        const ctrl = new AbortController();
        activeAbort = ctrl;
        try {
          const fresh = await apiFetch<CustomerOrder>(`/api/customer/orders/${orderId}`, {
            token,
            bypassCache: true,
            signal: ctrl.signal,
          });
          if (closed || mySeq !== pollSeq) return;
          pollAttempt = 0;
          applyOrderSnapshot(fresh);
          if (isTerminalRef.current) {
            stopAll("terminal");
            return;
          }
          if (!wsConnectedRef.current && !closed) {
            const elapsed = Date.now() - lastUpdateMsRef.current;
            setConnectionState(elapsed > STALE_THRESHOLD_MS ? "stale" : "polling");
          }
        } catch (err) {
          if (ctrl.signal.aborted || closed) return;
          if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
            authFailedRef.current = true;
            setError(err.message || "You are no longer authorized to track this order.");
            stopAll("unauthorized");
            return;
          }
          pollAttempt += 1;
          const elapsed = Date.now() - lastUpdateMsRef.current;
          setConnectionState(elapsed > STALE_THRESHOLD_MS ? "stale" : "reconnecting");
        } finally {
          if (activeAbort === ctrl) activeAbort = null;
        }
        if (!closed && !isTerminalRef.current && !authFailedRef.current) {
          schedulePoll();
        }
      }, delay);
    };

    const scheduleReconnect = () => {
      if (closed || isTerminalRef.current || authFailedRef.current || reconnectTimer !== null) return;
      const delay = WS_RECONNECT_BACKOFF_MS[Math.min(wsAttempt, WS_RECONNECT_BACKOFF_MS.length - 1)];
      wsAttempt += 1;
      reconnectTimer = window.setTimeout(() => {
        reconnectTimer = null;
        if (!closed && !isTerminalRef.current && !authFailedRef.current) {
          connect();
        }
      }, delay);
    };

    const startFallback = () => {
      if (closed || isTerminalRef.current || authFailedRef.current) return;
      setConnectionState((prev) => (prev === "stale" ? "stale" : "reconnecting"));
      schedulePoll();
      scheduleReconnect();
    };

    const connect = () => {
      if (closed || isTerminalRef.current || authFailedRef.current) return;
      try {
        ws = new WebSocket(getOrderWebSocketUrl(orderId, token));
      } catch {
        wsConnectedRef.current = false;
        setWsConnected(false);
        startFallback();
        return;
      }
      ws.onopen = () => {
        if (closed) return;
        wsAttempt = 0;
        pollAttempt = 0;
        // Stop polling fallback immediately on reconnection
        if (pollTimer !== null) {
          window.clearTimeout(pollTimer);
          pollTimer = null;
        }
        if (reconnectTimer !== null) {
          window.clearTimeout(reconnectTimer);
          reconnectTimer = null;
        }
        if (activeAbort) {
          activeAbort.abort();
          activeAbort = null;
        }
        wsConnectedRef.current = true;
        setWsConnected(true);
        setConnectionState(isTerminalRef.current ? "terminal" : "live");
      };
      ws.onmessage = (event) => {
        if (closed) return;
        try {
          const data = JSON.parse(event.data) as TrackingPacket;
          if ("rider_lat" in data) {
            applyTrackingPacket(data);
            if (isTerminalRef.current) {
              stopAll("terminal");
            } else {
              setConnectionState("live");
            }
          }
        } catch {
          // Ignore malformed packet
        }
      };
      ws.onerror = () => {
        if (closed) return;
        wsConnectedRef.current = false;
        setWsConnected(false);
      };
      ws.onclose = (event) => {
        if (closed) return;
        wsConnectedRef.current = false;
        setWsConnected(false);
        ws = null;
        if (isTerminalRef.current) {
          stopAll("terminal");
          return;
        }
        if (event.code === 1008) {
          authFailedRef.current = true;
          setError("Tracking stream closed: access denied or session expired.");
          stopAll("unauthorized");
          return;
        }
        startFallback();
      };
    };

    staleTimer = window.setInterval(() => {
      if (closed || isTerminalRef.current || authFailedRef.current) return;
      if (lastUpdateMsRef.current > 0 && Date.now() - lastUpdateMsRef.current > STALE_THRESHOLD_MS) {
        setConnectionState((prev) => (prev === "live" ? prev : "stale"));
      }
    }, 5000);

    connect();
    return () => {
      closed = true;
      clearTimers();
      if (ws) {
        ws.close();
        ws = null;
      }
    };
  }, [token, orderId, applyOrderSnapshot, applyTrackingPacket]);

  const handleCancel = async () => {
    if (!token || !order) return;
    try {
      const updated = await apiFetch<CustomerOrder>(`/api/customer/orders/${order.id}/cancel`, {
        method: "POST",
        token,
      });
      setOrder(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not cancel order.");
    }
  };

  if (error && !order) {
    return (
      <div className="page-container">
        <div className="error-banner">{error}</div>
        <Link href="/orders" className="btn-secondary" style={{ width: "fit-content" }}>
          Back to orders
        </Link>
      </div>
    );
  }

  if (!order) {
    return (
      <div className="page-container">
        <div className="surface-card">Loading live tracking…</div>
      </div>
    );
  }

  const assignedName = packet?.delivery_partner_name ?? order.delivery_partner_name;
  const assignedVehicle = packet?.delivery_vehicle ?? order.delivery_vehicle;
  const canCancel = order.status === "CONFIRMED" || order.status === "PREPARING";

  return (
    <div className="page-container">
      <Link href="/orders" className="btn-ghost" style={{ width: "fit-content", paddingLeft: 6 }}>
        <ArrowLeftIcon size={17} />
        All orders
      </Link>

      <div className="page-head">
        <div>
          <h1>Order {order.id}</h1>
          <p className="muted-copy" style={{ marginTop: 4, fontSize: 14 }}>
            From <strong>{order.restaurant_name}</strong> · Delivering to {order.address.label} ({order.address.area})
          </p>
          <p className="muted-copy" style={{ marginTop: 4, fontSize: 12.5, display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
            <span
              className="status-pill"
              data-testid="tracking-connection-status"
              style={{
                padding: "2px 8px",
                borderRadius: 999,
                fontWeight: 700,
                background:
                  connectionState === "live" || connectionState === "terminal"
                    ? "#e6f6ec"
                    : connectionState === "stale" || connectionState === "unauthorized"
                      ? "#fdecec"
                      : "#fff5e0",
                color:
                  connectionState === "live" || connectionState === "terminal"
                    ? "#156d38"
                    : connectionState === "stale" || connectionState === "unauthorized"
                      ? "#a52116"
                      : "#9a5c00",
              }}
            >
              {connectionState === "live"
                ? "Live"
                : connectionState === "reconnecting"
                  ? "Reconnecting"
                  : connectionState === "polling"
                    ? "Polling fallback"
                    : connectionState === "stale"
                      ? "Stale"
                      : connectionState === "unauthorized"
                        ? "Access denied"
                        : connectionState === "terminal"
                          ? "Completed"
                          : "Connecting"}
            </span>
            {lastUpdatedAt && (
              <span data-testid="tracking-last-updated">
                Last updated: {new Date(lastUpdatedAt).toLocaleTimeString()}
              </span>
            )}
          </p>
        </div>
        <span className="chip active num" data-testid="tracking-status-badge">
          {order.status.replaceAll("_", " ")}
        </span>
      </div>

      {error && <div className="error-banner">{error}</div>}

      <div className="tracking-grid">
        <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          <OrderTrackingMap
            packet={packet}
            wsConnected={wsConnected}
            restaurantName={order.restaurant_name}
            connectionState={connectionState}
            lastUpdatedAt={lastUpdatedAt}
          />

          {/* Privacy invariant: ONLY the single assigned delivery partner name is shown */}
          {assignedName ? (
            <section
              className="surface-card"
              data-testid="assigned-delivery-partner"
              style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 14 }}
            >
              <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
                <div
                  style={{
                    width: 44,
                    height: 44,
                    borderRadius: "50%",
                    background: "var(--brand-soft)",
                    color: "var(--brand)",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center",
                  }}
                >
                  <BikeIcon size={21} />
                </div>
                <div>
                  <div style={{ fontSize: 12, color: "var(--muted)", fontWeight: 600 }}>
                    Your assigned delivery partner
                  </div>
                  <div style={{ fontSize: 17, fontWeight: 800 }} data-testid="delivery-partner-name">
                    {assignedName}
                  </div>
                  {assignedVehicle && (
                    <div className="muted-copy" style={{ fontSize: 12.5 }}>
                      {assignedVehicle}
                    </div>
                  )}
                </div>
              </div>
              <span className="chip num" style={{ borderColor: "transparent", background: "var(--accent-soft)", color: "var(--accent)" }}>
                {packet?.package_tracking_live ? "Live GPS" : wsConnected ? "Synced" : "Assigned"}
              </span>
            </section>
          ) : order.dispatch_status === "WAITING_FOR_PARTNER" ? (
            <section className="surface-card" data-testid="waiting-partner-card">
              <div style={{ fontWeight: 700, fontSize: 14 }}>
                Assigning next available nearby delivery partner…
              </div>
              <div className="muted-copy" style={{ fontSize: 13, marginTop: 4 }}>
                Your order is queued safely and will be picked up as soon as a nearby partner becomes available.
              </div>
            </section>
          ) : null}
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          <section className="surface-card" aria-label="Order progress">
            <h2 style={{ margin: "0 0 14px", fontSize: 17 }}>Delivery Progress</h2>
            <ul className="timeline-list">
              {(packet?.timeline ?? []).map((step) => (
                <li
                  key={step.key}
                  className={`timeline-step${step.completed ? " completed" : ""}${step.active ? " active" : ""}`}
                >
                  <span className="timeline-marker" aria-hidden="true" />
                  <div>
                    <div style={{ fontWeight: 700, fontSize: 14 }}>{step.label}</div>
                    <div className="muted-copy" style={{ fontSize: 12.5 }}>
                      {step.detail}
                    </div>
                  </div>
                </li>
              ))}
            </ul>
          </section>

          <section className="surface-card" aria-label="Order summary">
            <h2 style={{ margin: "0 0 10px", fontSize: 16 }}>Order Summary</h2>
            {order.items.map((it) => (
              <div key={it.menu_item_id} className="order-item-summary-block">
                <div className="bill-row">
                  <span>
                    {it.quantity}× {it.name}
                  </span>
                  <span className="num">₹{it.line_total}</span>
                </div>
                {it.has_allergen_warning && it.matched_allergens && it.matched_allergens.length > 0 && (
                  <div className="order-item-allergen-meta warning">
                    Allergen warning: Contains {it.matched_allergens.join(", ")}
                  </div>
                )}
                {it.allergen_note && (
                  <div className="order-item-allergen-meta" data-testid={`order-item-allergen-note-${it.menu_item_id}`}>
                    Allergen details: {it.allergen_note}
                  </div>
                )}
              </div>
            ))}
            <div className="bill-row total">
              <span>Total Paid ({order.payment_method})</span>
              <span className="num">₹{order.bill.grand_total}</span>
            </div>

            {canCancel && (
              <button
                type="button"
                className="btn-danger"
                style={{ width: "100%", marginTop: 12 }}
                onClick={() => void handleCancel()}
              >
                Cancel Order
              </button>
            )}
          </section>

          <section className="surface-card" aria-label="Order support and service requests">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap", marginBottom: 10 }}>
              <h2 style={{ margin: 0, fontSize: 16, display: "inline-flex", alignItems: "center", gap: 6 }}>
                <SupportIcon size={16} />
                Order Support
              </h2>
              <button
                type="button"
                className="btn-secondary"
                style={{ minHeight: 34, padding: "0 12px", fontSize: 12.5 }}
                onClick={() => setShowComplaintForm((prev) => !prev)}
                data-testid="order-raise-complaint-btn"
              >
                {showComplaintForm ? "Close" : "Raise a Complaint"}
              </button>
            </div>

            {showComplaintForm && (
              <form
                onSubmit={(e) => void handleSubmitComplaint(e)}
                style={{ display: "flex", flexDirection: "column", gap: 10, marginBottom: tickets.length > 0 ? 14 : 0 }}
              >
                <div className="field-group">
                  <label htmlFor="order-complaint-category">Category</label>
                  <select
                    id="order-complaint-category"
                    className="field-input"
                    value={issueCategory}
                    onChange={(e) => setIssueCategory(e.target.value as SupportIssueCategory)}
                  >
                    <option value="FOOD_QUALITY">Food Quality</option>
                    <option value="MISSING_ITEM">Missing Item</option>
                    <option value="DAMAGED_PACKAGING">Damaged Packaging</option>
                    <option value="WRONG_ORDER">Wrong Order</option>
                    <option value="LATE_DELIVERY">Late Delivery</option>
                    <option value="OTHER">Other</option>
                  </select>
                </div>
                <div className="field-group">
                  <label htmlFor="order-complaint-resolution">Resolution</label>
                  <select
                    id="order-complaint-resolution"
                    className="field-input"
                    value={requestedResolution}
                    onChange={(e) => setRequestedResolution(e.target.value as SupportResolutionType)}
                  >
                    <option value="REFUND">Refund</option>
                    <option value="REPLACEMENT">Replacement</option>
                    <option value="QUALITY_AUDIT">Quality Audit</option>
                  </select>
                </div>
                <div className="field-group">
                  <label htmlFor="order-complaint-desc">Issue details</label>
                  <textarea
                    id="order-complaint-desc"
                    className="field-input support-textarea"
                    rows={3}
                    minLength={5}
                    maxLength={800}
                    required
                    placeholder="Describe what went wrong with this order..."
                    value={complaintText}
                    onChange={(e) => setComplaintText(e.target.value)}
                  />
                </div>
                <button
                  type="submit"
                  className="btn-primary"
                  disabled={submittingComplaint || complaintText.trim().length < 5}
                >
                  {submittingComplaint ? "Submitting..." : "Submit Complaint"}
                </button>
              </form>
            )}

            {tickets.length === 0 ? (
              !showComplaintForm && (
                <p className="muted-copy" style={{ margin: 0, fontSize: 13 }}>
                  Need help with this order? Raise a complaint above and track updates here.
                </p>
              )
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
                {tickets.map((tkt) => (
                  <div key={tkt.id} className="support-order-ticket-row">
                    <div>
                      <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                        <strong className="num" style={{ fontSize: 13 }}>{tkt.id}</strong>
                        <span className={`support-status-badge status-${tkt.status.toLowerCase()}`}>
                          {tkt.status.replace("_", " ")}
                        </span>
                      </div>
                      <div className="muted-copy" style={{ fontSize: 12.5, marginTop: 2 }}>
                        {tkt.subject}
                      </div>
                    </div>
                    <Link href={`/support?ticket=${tkt.id}`} className="btn-link-subtle">
                      Track Ticket →
                    </Link>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
