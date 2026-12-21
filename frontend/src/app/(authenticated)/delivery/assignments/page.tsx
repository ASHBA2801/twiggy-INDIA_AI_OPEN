"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import type { DeliveryAssignmentsResponse } from "@/types/delivery";

export default function DeliveryAssignmentsPage() {
  const { token } = useAuth();
  const [data, setData] = useState<DeliveryAssignmentsResponse | null>(null);
  const [qrInputs, setQrInputs] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busyOrderId, setBusyOrderId] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!token) return;
    try {
      const res = await apiFetch<DeliveryAssignmentsResponse>("/api/delivery/assignments", { token });
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load assignments.");
    }
  }, [token]);

  useEffect(() => {
    void load();
  }, [load]);

  const handlePickup = async (orderId: string) => {
    if (!token) return;
    setBusyOrderId(orderId);
    setError(null);
    setNotice(null);
    try {
      await apiFetch(`/api/delivery/orders/${orderId}/pickup`, {
        method: "POST",
        token,
        body: JSON.stringify({ qr_key: (qrInputs[orderId] ?? "").trim().toUpperCase() }),
      });
      setNotice(`Order ${orderId} picked up! Status switched to Busy and customer live tracking is now active.`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not confirm pickup.");
    } finally {
      setBusyOrderId(null);
    }
  };

  const handleClaimBatch = async (orderId: string) => {
    if (!token) return;
    setBusyOrderId(orderId);
    setError(null);
    setNotice(null);
    try {
      await apiFetch(`/api/delivery/orders/${orderId}/claim-batch`, {
        method: "POST",
        token,
      });
      setNotice(`Added order ${orderId} to your multi-order batch.`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not claim batch order.");
    } finally {
      setBusyOrderId(null);
    }
  };

  if (!data) {
    return (
      <div className="page-container">
        <div className="surface-card">{error ?? "Loading assignments…"}</div>
      </div>
    );
  }

  return (
    <div className="page-container" data-testid="delivery-assignments-page">
      <div className="page-head">
        <div>
          <h1>Assignments &amp; Multi-Order Batching</h1>
          <p className="muted-copy" style={{ marginTop: 4, fontSize: 14 }}>
            Status: <strong>{data.profile.availability_status.replace("_", " ")}</strong> · Add-on orders allowed only within 2–3 km with zero ETA breach
          </p>
        </div>
        <Link href="/delivery/active-delivery" className="btn-secondary">
          Open Live GPS Tracker
        </Link>
      </div>

      {notice && <div className="toast-inline success">{notice}</div>}
      {error && <div className="error-banner" role="alert">{error}</div>}

      <section style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        <h2 style={{ margin: 0, fontSize: 18 }}>Your Assigned Orders ({data.active_orders.length})</h2>
        {data.active_orders.length === 0 ? (
          <div className="surface-card muted-copy">No orders are currently assigned to you.</div>
        ) : (
          data.active_orders.map((ord) => {
            const canPickup = ord.status === "PACKED" || ord.status === "ORDER_READY";
            const isPicked = ord.status === "PICKED_UP" || ord.status === "ON_THE_WAY";
            return (
              <article key={ord.order_id} className="surface-card delivery-stop-card" data-testid={`assigned-order-${ord.order_id}`}>
                <div className="delivery-stop-header">
                  <div>
                    <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                      <strong>{ord.order_id}</strong>
                      <span className="chip active">{ord.status.replace("_", " ")}</span>
                      {ord.tip_amount > 0 && (
                        <span className="chip num" style={{ background: "var(--accent-soft)", color: "var(--accent)", borderColor: "transparent" }}>
                          Customer Tip ₹{ord.tip_amount}
                        </span>
                      )}
                    </div>
                    <p style={{ margin: "6px 0 2px", fontWeight: 700 }}>{ord.restaurant_name}</p>
                    <p className="muted-copy" style={{ fontSize: 13 }}>
                      Pickup: {ord.restaurant_locality} → Drop: {ord.drop_line1}, {ord.drop_area}
                    </p>
                  </div>
                  <div style={{ textAlign: "right" }}>
                    <div className="num" style={{ fontWeight: 800, fontSize: 18 }}>₹{ord.payout_amount}</div>
                    <div className="muted-copy num" style={{ fontSize: 12.5 }}>
                      {ord.distance_km.toFixed(1)} km · {ord.eta_mins} min
                    </div>
                  </div>
                </div>

                {canPickup && (
                  <div className="delivery-pickup-bar">
                    {ord.has_qr_label && (
                      <input
                        type="text"
                        className="field-input num"
                        maxLength={6}
                        placeholder="6-char QR code"
                        data-testid={`pickup-qr-input-${ord.order_id}`}
                        value={qrInputs[ord.order_id] ?? ""}
                        onChange={(e) =>
                          setQrInputs((prev) => ({
                            ...prev,
                            [ord.order_id]: e.target.value.toUpperCase(),
                          }))
                        }
                        style={{ maxWidth: 180, minHeight: 40 }}
                      />
                    )}
                    <button
                      type="button"
                      className="btn-primary"
                      data-testid={`confirm-pickup-btn-${ord.order_id}`}
                      disabled={busyOrderId === ord.order_id}
                      onClick={() => void handlePickup(ord.order_id)}
                    >
                      {busyOrderId === ord.order_id ? "Verifying…" : "Confirm Pickup"}
                    </button>
                  </div>
                )}

                {isPicked && (
                  <div className="delivery-pickup-bar">
                    <span className="muted-copy" style={{ fontSize: 13 }}>
                      Picked up — live package GPS streaming unlocked for customer.
                    </span>
                    <Link href="/delivery/active-delivery" className="btn-secondary" style={{ minHeight: 38 }}>
                      Manage Active Dropoff
                    </Link>
                  </div>
                )}
              </article>
            );
          })
        )}
      </section>

      <section style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        <div>
          <h2 style={{ margin: 0, fontSize: 18 }}>
            Nearby Multi-Order Add-Ons (Within 2–3 km · No ETA Impact) ({data.nearby_batchable_orders.length})
          </h2>
          <p className="muted-copy" style={{ marginTop: 4, fontSize: 13 }}>
            Only unassigned packed/ready orders inside the 3 km radius that keep existing delivery times safe appear here.
          </p>
        </div>

        {data.nearby_batchable_orders.length === 0 ? (
          <div className="surface-card muted-copy">No nearby batch-eligible add-on orders right now.</div>
        ) : (
          data.nearby_batchable_orders.map((ord) => (
            <article key={ord.order_id} className="surface-card delivery-stop-card" data-testid={`batchable-order-${ord.order_id}`}>
              <div className="delivery-stop-header">
                <div>
                  <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                    <strong>{ord.order_id}</strong>
                    <span className="chip num">Pickup {ord.pickup_distance_km.toFixed(1)} km</span>
                    <span className="chip num">Drop Δ {ord.drop_distance_km.toFixed(1)} km</span>
                    <span className="chip num">+{ord.added_delay_mins.toFixed(0)} min delay</span>
                  </div>
                  <p style={{ margin: "6px 0 2px", fontWeight: 700 }}>{ord.restaurant_name}</p>
                  <p className="muted-copy" style={{ fontSize: 13 }}>{ord.eligibility_reason}</p>
                </div>
                <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
                  <div style={{ textAlign: "right" }}>
                    <div className="num" style={{ fontWeight: 800 }}>₹{ord.payout_amount}</div>
                    {ord.tip_amount > 0 && (
                      <div className="num" style={{ fontSize: 12, color: "var(--accent)", fontWeight: 700 }}>
                        +₹{ord.tip_amount} tip
                      </div>
                    )}
                  </div>
                  <button
                    type="button"
                    className="btn-primary"
                    data-testid={`claim-batch-btn-${ord.order_id}`}
                    disabled={busyOrderId === ord.order_id}
                    onClick={() => void handleClaimBatch(ord.order_id)}
                  >
                    Claim Add-On Order
                  </button>
                </div>
              </div>
            </article>
          ))
        )}
      </section>

      {data.waiting_orders_summary.length > 0 && (
        <section className="surface-card" data-testid="waiting-queue-panel">
          <h2 style={{ margin: "0 0 10px", fontSize: 16 }}>
            Waiting Queue ({data.waiting_orders_summary.length})
          </h2>
          <p className="muted-copy" style={{ fontSize: 12.5, marginBottom: 10 }}>
            When no partners are available, the lowest-price ready order (or last order created on price tie) stays waiting.
          </p>
          <div style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            {data.waiting_orders_summary.map((w) => (
              <div key={w.order_id} className="bill-row">
                <span>
                  <strong>{w.order_id}</strong> · {w.restaurant_name} → {w.drop_area}
                </span>
                <span className="num">
                  ₹{w.grand_total} · {w.waitlist_reason.replaceAll("_", " ")}
                </span>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
