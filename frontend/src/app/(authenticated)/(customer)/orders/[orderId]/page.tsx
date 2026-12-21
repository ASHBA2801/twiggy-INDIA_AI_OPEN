"use client";

import { use, useEffect, useState } from "react";
import Link from "next/link";
import { apiFetch, getOrderWebSocketUrl } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import type { CustomerOrder, TrackingPacket } from "@/types/customer";
import { OrderTrackingMap } from "@/components/customer/order-tracking-map";
import { ArrowLeftIcon, BikeIcon } from "@/components/customer/icons";

export default function OrderTrackingPage({
  params,
}: {
  params: Promise<{ orderId: string }>;
}) {
  const { orderId } = use(params);
  const { token } = useAuth();
  const [order, setOrder] = useState<CustomerOrder | null>(null);
  const [packet, setPacket] = useState<TrackingPacket | null>(null);
  const [wsConnected, setWsConnected] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!token) return;
    apiFetch<CustomerOrder>(`/api/customer/orders/${orderId}`, { token })
      .then(setOrder)
      .catch((err) => setError(err instanceof Error ? err.message : "Could not load order."));
  }, [token, orderId]);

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
        </div>
      </div>
    </div>
  );
}
