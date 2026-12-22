"use client";

import { use, useCallback, useEffect, useState, type FormEvent } from "react";
import Link from "next/link";
import { apiFetch, getOrderWebSocketUrl } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import { useCart } from "@/providers/cart-provider";
import type {
  CustomerOrder,
  SupportIssueCategory,
  SupportResolutionType,
  SupportTicket,
  TrackingPacket,
} from "@/types/customer";
import { OrderTrackingMap } from "@/components/customer/order-tracking-map";
import { ArrowLeftIcon, BikeIcon, SupportIcon } from "@/components/customer/icons";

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
  const [error, setError] = useState<string | null>(null);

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
    if (!token) return;
    apiFetch<CustomerOrder>(`/api/customer/orders/${orderId}`, { token })
      .then(setOrder)
      .catch((err) => setError(err instanceof Error ? err.message : "Could not load order."));
    void loadOrderTickets();
  }, [token, orderId, loadOrderTickets]);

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
    if (!token || !orderId) return;
    let ws: WebSocket | null = null;
    let closed = false;

    const connect = () => {
      if (closed) return;
      ws = new WebSocket(getOrderWebSocketUrl(orderId, token));
      ws.onopen = () => setWsConnected(true);
      ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data) as TrackingPacket;
          if ("rider_lat" in data) {
            setPacket(data);
            setOrder((prev) => (prev ? { ...prev, status: data.status } : prev));
          }
        } catch {
          // Ignore malformed packet
        }
      };
      ws.onclose = () => {
        setWsConnected(false);
      };
    };

    connect();
    return () => {
      closed = true;
      ws?.close();
    };
  }, [token, orderId]);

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
        </div>
        <span className="chip active num" data-testid="tracking-status-badge">
          {order.status.replace("_", " ")}
        </span>
      </div>

      {error && <div className="error-banner">{error}</div>}

      <div className="tracking-grid">
        <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          <OrderTrackingMap
            packet={packet}
            wsConnected={wsConnected}
            restaurantName={order.restaurant_name}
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
