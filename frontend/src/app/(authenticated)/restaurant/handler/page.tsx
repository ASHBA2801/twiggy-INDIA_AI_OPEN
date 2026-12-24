"use client";

import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import type {
  HandlerOrder,
  HandlerOverview,
  OperationalActionResult,
  QrLabelData,
} from "@/types/restaurant-portal";
import { PackingQrLabelModal } from "@/components/restaurant/packing-qr-label-modal";

const TABS = [
  { key: "ACTIVE", label: "Active Queue" },
  { key: "CONFIRMED", label: "Incoming" },
  { key: "PREPARING", label: "Cooking" },
  { key: "PACKED", label: "Packed" },
  { key: "ORDER_READY", label: "Order Ready" },
  { key: "DELIVERED", label: "Delivered" },
];

export default function HandlerOrderQueuePage() {
  const { user, token } = useAuth();
  const membership = (user?.restaurantMemberships ?? [])[0];
  const restaurantId = membership?.restaurantId ?? "";

  const [tab, setTab] = useState("ACTIVE");
  const [overview, setOverview] = useState<HandlerOverview | null>(null);
  const [orders, setOrders] = useState<HandlerOrder[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyOrderId, setBusyOrderId] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [labelModal, setLabelModal] = useState<{
    order: HandlerOrder;
    label: QrLabelData;
  } | null>(null);

  const loadData = useCallback(async () => {
    if (!token || !restaurantId) return;
    try {
      const [ov, list] = await Promise.all([
        apiFetch<HandlerOverview>(`/api/restaurant/${restaurantId}/handler/overview`, { token }),
        apiFetch<HandlerOrder[]>(
          `/api/restaurant/${restaurantId}/handler/orders?status_filter=${tab}`,
          { token },
        ),
      ]);
      setOverview(ov);
      setOrders(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load kitchen queue.");
    } finally {
      setLoading(false);
    }
  }, [token, restaurantId, tab]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const updateStatus = async (orderId: string, status: "PREPARING" | "PACKED" | "ORDER_READY") => {
    if (!token || !restaurantId) return;
    setBusyOrderId(orderId);
    setError(null);
    setMessage(null);
    try {
      const res = await apiFetch<OperationalActionResult>(
        `/api/restaurant/${restaurantId}/orders/${orderId}/status`,
        {
          method: "POST",
          token,
          body: JSON.stringify({ status }),
        },
      );
      setMessage(res.message);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update order status.");
    } finally {
      setBusyOrderId(null);
    }
  };

  const openQrLabel = async (order: HandlerOrder) => {
    if (!token || !restaurantId) return;
    setBusyOrderId(order.id);
    setError(null);
    try {
      const label = await apiFetch<QrLabelData>(
        `/api/restaurant/${restaurantId}/orders/${order.id}/qr-label`,
        {
          method: "POST",
          token,
          body: JSON.stringify({ mark_pasted: order.qr_label_pasted }),
        },
      );
      setLabelModal({ order, label });
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not generate QR label.");
    } finally {
      setBusyOrderId(null);
    }
  };

  const completeDelivery = async (orderId: string) => {
    if (!token || !restaurantId) return;
    setBusyOrderId(orderId);
    setError(null);
    try {
      const res = await apiFetch<OperationalActionResult>(
        `/api/restaurant/${restaurantId}/orders/${orderId}/complete-delivery-handoff`,
        { method: "POST", token },
      );
      setMessage(res.message);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not complete delivery handoff.");
    } finally {
      setBusyOrderId(null);
    }
  };

  return (
    <div className="portal-page" data-testid="handler-queue-page">
      <div className="page-head">
        <div>
          <h1>{overview?.restaurant_name ?? "Kitchen Queue"}</h1>
          <p className="muted-copy" style={{ marginTop: 4, fontSize: 14 }}>
            Prepare food, pack orders, generate &amp; paste the backend pickup QR label, and hand over to the delivery partner.
          </p>
        </div>
        <div className="restaurant-page-actions">
          <button type="button" className="btn-secondary restaurant-refresh-btn" onClick={() => void loadData()}>
            Refresh Queue
          </button>
        </div>
      </div>

      {overview && (
        <div className="portal-kpi-strip">
          <div className="portal-kpi-card">
            <span className="kpi-label">Incoming</span>
            <strong className="kpi-value num">{overview.counts.CONFIRMED ?? 0}</strong>
          </div>
          <div className="portal-kpi-card">
            <span className="kpi-label">Cooking</span>
            <strong className="kpi-value num">{overview.counts.PREPARING ?? 0}</strong>
          </div>
          <div className="portal-kpi-card">
            <span className="kpi-label">Packed</span>
            <strong className="kpi-value num">{overview.counts.PACKED ?? 0}</strong>
          </div>
          <div className="portal-kpi-card">
            <span className="kpi-label">Order Ready</span>
            <strong className="kpi-value num">{overview.counts.ORDER_READY ?? 0}</strong>
          </div>
          <div className="portal-kpi-card">
            <span className="kpi-label">Delivered</span>
            <strong className="kpi-value num">{overview.counts.DELIVERED ?? 0}</strong>
          </div>
        </div>
      )}

      {message && (
        <div className="portal-success-banner" role="status">
          {message}
        </div>
      )}
      {error && (
        <div className="error-banner" role="alert">
          {error}
        </div>
      )}

      <div className="filter-row restaurant-status-rail" role="tablist" aria-label="Order queue status">
        {TABS.map((t) => (
          <button
            key={t.key}
            type="button"
            role="tab"
            aria-selected={tab === t.key}
            className={`chip${tab === t.key ? " active" : ""}`}
            onClick={() => setTab(t.key)}
          >
            {t.label}
          </button>
        ))}
      </div>

      {loading ? (
        <div className="surface-card">Loading incoming orders…</div>
      ) : orders.length === 0 ? (
        <div className="surface-card muted-copy">
          No orders in this queue view right now.
        </div>
      ) : (
        <div className="ticket-grid">
          {orders.map((order) => (
            <article
              key={order.id}
              className="surface-card ticket-card"
              data-testid={`handler-ticket-${order.id}`}
            >
              <div className="ticket-header">
                <div>
                  <div className="num" style={{ fontWeight: 800, fontSize: 16 }}>
                    {order.id}
                  </div>
                  <div className="muted-copy" style={{ fontSize: 12.5 }}>
                    {order.customer_first_name} · {order.drop_area} ·{" "}
                    {order.opt_out_cutlery ? "No cutlery" : "Include cutlery"}
                  </div>
                </div>
                <span className={`portal-pill status-${order.status.toLowerCase()}`}>
                  {order.status.replace("_", " ")}
                </span>
              </div>

              {order.has_any_allergen_alert && (
                <div className="portal-allergen-callout" role="alert">
                  <strong>ALLERGEN WARNING:</strong> Check item notes below before cooking &amp; sealing.
                </div>
              )}

              <ul className="ticket-items">
                {order.items.map((item) => (
                  <li key={item.menu_item_id}>
                    <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                      <span className={item.is_veg ? "fssai-mark veg" : "fssai-mark non-veg"} />
                      <span className="num" style={{ fontWeight: 800 }}>
                        {item.quantity}×
                      </span>
                      <span style={{ fontWeight: 600 }}>{item.name}</span>
                    </div>
                    {(item.has_allergen_warning || item.allergen_note) && (
                      <div className="ticket-item-allergen">
                        {item.has_allergen_warning && item.matched_allergens.length > 0 && (
                          <span>Flagged: {item.matched_allergens.join(", ")}. </span>
                        )}
                        {item.allergen_note && <span>Note: {item.allergen_note}</span>}
                      </div>
                    )}
                  </li>
                ))}
              </ul>

              {order.cooking_instructions && (
                <div className="ticket-note">
                  <strong>Kitchen note:</strong> {order.cooking_instructions}
                </div>
              )}

              <div className="ticket-meta-row">
                <span>
                  Handler: <strong>{order.handled_by_name ?? "Unassigned"}</strong>
                </span>
                {order.qr_key ? (
                  <span className="portal-pill emerald num">QR: {order.qr_key}</span>
                ) : order.qr_deleted ? (
                  <span className="portal-pill neutral">QR Key Deleted</span>
                ) : null}
              </div>

              {order.partner_notified && order.assigned_partner_name && (
                <div className="muted-copy" style={{ fontSize: 12.5 }}>
                  Delivery partner notified: <strong>{order.assigned_partner_name}</strong>
                </div>
              )}

              <div className="ticket-actions">
                {order.status === "CONFIRMED" && (
                  <button
                    type="button"
                    className="btn-primary"
                    disabled={busyOrderId === order.id}
                    onClick={() => void updateStatus(order.id, "PREPARING")}
                  >
                    Start Cooking
                  </button>
                )}

                {(order.status === "PREPARING" || order.status === "PACKED" || order.status === "ORDER_READY") && (
                  <button
                    type="button"
                    className={order.status === "PREPARING" ? "btn-primary" : "btn-secondary"}
                    data-testid={`open-qr-btn-${order.id}`}
                    disabled={busyOrderId === order.id}
                    onClick={() => void openQrLabel(order)}
                  >
                    {order.qr_key ? `View QR Label (${order.qr_key})` : "Pack & Generate QR Label"}
                  </button>
                )}

                {order.status === "PACKED" && (
                  <button
                    type="button"
                    className="btn-primary"
                    disabled={busyOrderId === order.id}
                    onClick={() => void updateStatus(order.id, "ORDER_READY")}
                  >
                    Mark Order Ready
                  </button>
                )}

                {order.status === "PICKED_UP" && (
                  <button
                    type="button"
                    className="btn-primary"
                    data-testid={`deliver-handoff-btn-${order.id}`}
                    disabled={busyOrderId === order.id}
                    onClick={() => void completeDelivery(order.id)}
                  >
                    Complete Delivery (Delete QR)
                  </button>
                )}
              </div>
            </article>
          ))}
        </div>
      )}

      {labelModal && token && restaurantId && (
        <PackingQrLabelModal
          restaurantId={restaurantId}
          token={token}
          order={labelModal.order}
          label={labelModal.label}
          stationName={overview?.restaurant_name ?? "Twiggy Kitchen"}
          onClose={() => setLabelModal(null)}
          onLabelChange={(next) =>
            setLabelModal((prev) => (prev ? { ...prev, label: next } : null))
          }
          onUpdated={(msg) => {
            setMessage(msg);
            void loadData();
          }}
        />
      )}
    </div>
  );
}
