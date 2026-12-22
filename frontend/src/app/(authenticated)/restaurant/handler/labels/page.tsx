"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import type {
  HandlerOrder,
  MatchedQrOrder,
  OperationalActionResult,
  QrLabelData,
} from "@/types/restaurant-portal";
import { PackingQrLabelModal } from "@/components/restaurant/packing-qr-label-modal";

export default function HandlerLabelsPage() {
  const { user, token } = useAuth();
  const membership = (user?.restaurantMemberships ?? [])[0];
  const restaurantId = membership?.restaurantId ?? "";

  const [orders, setOrders] = useState<HandlerOrder[]>([]);
  const [lookupCode, setLookupCode] = useState("");
  const [matchedOrder, setMatchedOrder] = useState<MatchedQrOrder | null>(null);
  const [lookupBusy, setLookupBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [labelModal, setLabelModal] = useState<{
    order: HandlerOrder;
    label: QrLabelData;
  } | null>(null);

  const loadOrders = useCallback(async () => {
    if (!token || !restaurantId) return;
    try {
      const list = await apiFetch<HandlerOrder[]>(
        `/api/restaurant/${restaurantId}/handler/orders?status_filter=ALL`,
        { token },
      );
      setOrders(list.filter((o) => ["PACKED", "ORDER_READY", "PICKED_UP"].includes(o.status)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load QR labels.");
    }
  }, [token, restaurantId]);

  useEffect(() => {
    void loadOrders();
  }, [loadOrders]);

  const openModal = async (order: HandlerOrder) => {
    if (!token) return;
    const label = await apiFetch<QrLabelData>(
      `/api/restaurant/${restaurantId}/orders/${order.id}/qr-label`,
      { method: "POST", token, body: JSON.stringify({}) },
    );
    setLabelModal({ order, label });
  };

  const handleLookup = async (e: FormEvent) => {
    e.preventDefault();
    if (!token) return;
    setLookupBusy(true);
    setError(null);
    setMessage(null);
    setMatchedOrder(null);
    try {
      const found = await apiFetch<MatchedQrOrder>(
        `/api/restaurant/${restaurantId}/qr/lookup`,
        {
          method: "POST",
          token,
          body: JSON.stringify({ qr_key: lookupCode.trim().toUpperCase() }),
        },
      );
      setMatchedOrder(found);
    } catch (err) {
      setError(err instanceof Error ? err.message : "No active order matches that code.");
    } finally {
      setLookupBusy(false);
    }
  };

  const handleConfirmPickupByCode = async (code: string) => {
    if (!token) return;
    setLookupBusy(true);
    setError(null);
    setMessage(null);
    try {
      const res = await apiFetch<OperationalActionResult>(
        `/api/restaurant/${restaurantId}/qr/pickup`,
        {
          method: "POST",
          token,
          body: JSON.stringify({ qr_key: code }),
        },
      );
      setMessage(res.message);
      setMatchedOrder(null);
      setLookupCode("");
      await loadOrders();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Pickup confirmation failed.");
    } finally {
      setLookupBusy(false);
    }
  };

  return (
    <div className="portal-page">
      <div className="page-head">
        <div>
          <h1>QR Labels &amp; Pickup Scan</h1>
          <p className="muted-copy" style={{ marginTop: 4, fontSize: 14 }}>
            Scan or enter a 6-character code to look up the matching order in the database and confirm pickup handover.
          </p>
        </div>
      </div>

      <section className="surface-card" style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        <h2 style={{ margin: 0, fontSize: 16 }}>Look Up Order by 6-Character Code</h2>
        <form onSubmit={(e) => void handleLookup(e)} style={{ display: "flex", flexWrap: "wrap", gap: 10 }}>
          <input
            type="text"
            className="field-input num"
            data-testid="qr-lookup-input"
            maxLength={6}
            placeholder="Enter 6-char code"
            value={lookupCode}
            onChange={(e) => setLookupCode(e.target.value.toUpperCase())}
            style={{ maxWidth: 240, letterSpacing: "0.14em", fontWeight: 700 }}
          />
          <button
            type="submit"
            className="btn-primary"
            data-testid="qr-lookup-btn"
            disabled={lookupBusy || lookupCode.trim().length !== 6}
          >
            {lookupBusy ? "Matching…" : "Fetch Order Details"}
          </button>
        </form>

        {matchedOrder && (
          <div className="portal-subpanel" data-testid="qr-lookup-result" style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
              <div>
                <strong className="num" style={{ fontSize: 16 }}>{matchedOrder.order_id}</strong>{" "}
                <span className="portal-pill emerald num">{matchedOrder.qr_key}</span>
                <div className="muted-copy" style={{ fontSize: 12.5, marginTop: 2 }}>
                  Pickup: {matchedOrder.pickup_locality} · Drop: {matchedOrder.drop_area}
                </div>
              </div>
              <span className={`portal-pill status-${matchedOrder.status.toLowerCase()}`}>
                {matchedOrder.status.replace("_", " ")}
              </span>
            </div>

            <ul className="ticket-items">
              {matchedOrder.items.map((item) => (
                <li key={item.menu_item_id}>
                  <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    <span className={item.is_veg ? "fssai-mark veg" : "fssai-mark non-veg"} />
                    <span className="num" style={{ fontWeight: 800 }}>{item.quantity}×</span>
                    <span>{item.name}</span>
                  </div>
                </li>
              ))}
            </ul>

            {(matchedOrder.status === "PACKED" || matchedOrder.status === "ORDER_READY") && (
              <button
                type="button"
                className="btn-primary"
                disabled={lookupBusy}
                onClick={() => void handleConfirmPickupByCode(matchedOrder.qr_key)}
                style={{ width: "fit-content" }}
              >
                Confirm Pickup Handover
              </button>
            )}
          </div>
        )}
      </section>

      {message && <div className="portal-success-banner">{message}</div>}
      {error && <div className="error-banner">{error}</div>}

      {orders.length === 0 ? (
        <div className="surface-card muted-copy">
          No active QR codes waiting for pickup right now.
        </div>
      ) : (
        <div className="ticket-grid">
          {orders.map((order) => (
            <article key={order.id} className="surface-card ticket-card">
              <div className="ticket-header">
                <div>
                  <div className="muted-copy" style={{ fontSize: 11.5 }}>Active 6-char Code</div>
                  <strong className="num" style={{ fontSize: 22, letterSpacing: "0.16em" }}>
                    {order.qr_key ?? "—"}
                  </strong>
                </div>
                <span className={`portal-pill status-${order.status.toLowerCase()}`}>
                  {order.status.replace("_", " ")}
                </span>
              </div>

              <button
                type="button"
                className="btn-secondary"
                onClick={() => void openModal(order)}
              >
                Open QR Sticker
              </button>
            </article>
          ))}
        </div>
      )}

      {labelModal && token && (
        <PackingQrLabelModal
          restaurantId={restaurantId}
          token={token}
          order={labelModal.order}
          label={labelModal.label}
          stationName={membership?.restaurantName ?? "Twiggy Kitchen"}
          onClose={() => setLabelModal(null)}
          onLabelChange={(next) =>
            setLabelModal((prev) => (prev ? { ...prev, label: next } : null))
          }
          onUpdated={(msg) => {
            setMessage(msg);
            void loadOrders();
          }}
        />
      )}
    </div>
  );
}
