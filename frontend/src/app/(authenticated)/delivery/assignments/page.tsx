"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import type { DeliveryAssignmentsResponse } from "@/types/delivery";
import { PickupQrScanner } from "@/components/delivery/pickup-qr-scanner";
import { NavigationIcon, QrCodeIcon } from "@/components/customer/icons";

function formatWaitlistReason(reason: string): string {
  switch (reason) {
    case "PARTNER_CANCELLED":
      return "Partner cancelled — needs pickup";
    case "PARTNER_NOT_AVAILABLE":
      return "Partner unavailable — needs pickup";
    case "LOWEST_PRICE_WAITLISTED":
      return "Waiting (priority queue)";
    case "LAST_CREATED_WAITLISTED":
      return "Waiting (latest order)";
    default:
      return "Needs delivery partner";
  }
}

export default function DeliveryAssignmentsPage() {
  const { token } = useAuth();
  const [data, setData] = useState<DeliveryAssignmentsResponse | null>(null);
  const [qrInputs, setQrInputs] = useState<Record<string, string>>({});
  const [scannerOrderId, setScannerOrderId] = useState<string | null>(null);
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
    // Refresh periodically so all partners see newly cancelled/released orders without manual reload
    const intervalId = window.setInterval(() => {
      if (document.visibilityState === "visible") {
        void load();
      }
    }, 15000);
    return () => window.clearInterval(intervalId);
  }, [load]);

  const handlePickup = async (orderId: string, overrideCode?: string) => {
    if (!token) return;
    const code = (overrideCode ?? qrInputs[orderId] ?? "").trim().toUpperCase();
    setBusyOrderId(orderId);
    setError(null);
    setNotice(null);
    try {
      await apiFetch(`/api/delivery/orders/${orderId}/pickup`, {
        method: "POST",
        token,
        body: JSON.stringify({ qr_key: code }),
      });
      setNotice(`Order ${orderId} picked up! Status switched to Busy and customer live tracking is now active.`);
      setQrInputs((prev) => {
        const next = { ...prev };
        delete next[orderId];
        return next;
      });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not confirm pickup.");
    } finally {
      setBusyOrderId(null);
    }
  };

  const handleReleaseOrder = async (orderId: string) => {
    if (!token) return;
    const confirmed = window.confirm(
      `Cancel your assignment for order ${orderId}? It will immediately return to the open queue so any available delivery partner can approve it.`,
    );
    if (!confirmed) return;

    setBusyOrderId(orderId);
    setError(null);
    setNotice(null);
    try {
      await apiFetch(`/api/delivery/orders/${orderId}/release`, {
        method: "POST",
        token,
      });
      setNotice(`Order ${orderId} released back to the open queue for all delivery partners.`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not release order.");
    } finally {
      setBusyOrderId(null);
    }
  };

  const handleClaimBatch = async (orderId: string, label = "Added order") => {
    if (!token) return;
    setBusyOrderId(orderId);
    setError(null);
    setNotice(null);
    try {
      await apiFetch(`/api/delivery/orders/${orderId}/claim-batch`, {
        method: "POST",
        token,
      });
      setNotice(`${label} ${orderId} is now assigned to you.`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not approve order.");
      await load();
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

  const isUnavailable = data.profile.availability_status === "NOT_AVAILABLE";
  const requeuedCount = data.waiting_orders_summary.filter((w) => w.released_by_partner).length;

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

      {data.waiting_orders_summary.length > 0 && (
        <section
          className={`surface-card delivery-open-queue${requeuedCount > 0 ? " urgent" : ""}`}
          data-testid="waiting-queue-panel"
        >
          <div className="section-head" style={{ marginBottom: 6 }}>
            <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
              <h2 style={{ margin: 0, fontSize: 18 }}>
                Open Queue — Available for Approval ({data.waiting_orders_summary.length})
              </h2>
              {requeuedCount > 0 && (
                <span className="delivery-requeue-badge">
                  {requeuedCount} released / reassigned
                </span>
              )}
            </div>
            <button
              type="button"
              className="btn-ghost"
              style={{ fontSize: 13 }}
              onClick={() => void load()}
            >
              Refresh Queue
            </button>
          </div>
          <p className="muted-copy" style={{ fontSize: 13, marginTop: 0, marginBottom: 12 }}>
            Orders cancelled or released when a partner becomes unavailable appear here for all delivery partners. The first available partner to approve takes the order safely.
          </p>
          {isUnavailable && (
            <div className="toast-inline info" style={{ marginBottom: 12 }}>
              Switch your status to <strong>Available</strong> on the Dashboard before approving an order from the queue.
            </div>
          )}
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            {data.waiting_orders_summary.map((w) => (
              <article
                key={w.order_id}
                className="delivery-queue-item"
                data-testid={`waiting-order-${w.order_id}`}
              >
                <div>
                  <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                    <strong>{w.order_id}</strong>
                    <span className="chip active">{w.status.replace("_", " ")}</span>
                    <span
                      className={`chip${w.released_by_partner ? " requeued" : ""}`}
                    >
                      {formatWaitlistReason(w.waitlist_reason)}
                    </span>
                  </div>
                  <p style={{ margin: "6px 0 2px", fontWeight: 700 }}>{w.restaurant_name}</p>
                  <p className="muted-copy" style={{ fontSize: 13, margin: 0 }}>
                    {w.restaurant_locality ? `Pickup: ${w.restaurant_locality} → ` : ""}
                    Drop: {w.drop_area}
                    {typeof w.item_count === "number" && w.item_count > 0 ? ` · ${w.item_count} item(s)` : ""}
                  </p>
                </div>
                <div className="delivery-queue-actions">
                  <div style={{ textAlign: "right" }}>
                    <div className="num" style={{ fontWeight: 800, fontSize: 16 }}>
                      ₹{w.payout_amount ?? Math.max(35, Math.round(w.grand_total * 0.12))}
                    </div>
                    {(w.tip_amount ?? 0) > 0 && (
                      <div className="num" style={{ fontSize: 12, color: "var(--accent)", fontWeight: 700 }}>
                        +₹{w.tip_amount} tip
                      </div>
                    )}
                    <div className="muted-copy num" style={{ fontSize: 11.5 }}>
                      Order ₹{w.grand_total}
                    </div>
                  </div>
                  <button
                    type="button"
                    className="btn-primary"
                    data-testid={`approve-queue-btn-${w.order_id}`}
                    disabled={busyOrderId === w.order_id || isUnavailable}
                    onClick={() => void handleClaimBatch(w.order_id, "Approved order")}
                  >
                    {busyOrderId === w.order_id ? "Approving…" : "Approve Order"}
                  </button>
                </div>
              </article>
            ))}
          </div>
        </section>
      )}

      <section style={{ display: "flex", flexDirection: "column", gap: 14 }}>
        <h2 style={{ margin: 0, fontSize: 18 }}>Your Assigned Orders ({data.active_orders.length})</h2>
        {data.active_orders.length === 0 ? (
          <div className="surface-card muted-copy">No orders are currently assigned to you.</div>
        ) : (
          data.active_orders.map((ord) => {
            const canPickup = ord.status === "PACKED" || ord.status === "ORDER_READY";
            const canRelease =
              ord.status === "CONFIRMED" ||
              ord.status === "PREPARING" ||
              ord.status === "PACKED" ||
              ord.status === "ORDER_READY";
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

                {(canPickup || canRelease) && (
                  <div className="delivery-pickup-bar">
                    <Link
                      href={`/delivery/active-delivery?orderId=${encodeURIComponent(ord.order_id)}&autostart=1`}
                      className="btn-secondary delivery-nav-launch-btn"
                      data-testid={`assignments-start-pickup-${ord.order_id}`}
                    >
                      <NavigationIcon size={16} />
                      <span>Start Pickup Journey</span>
                    </Link>
                    {canPickup && ord.has_qr_label && (
                      <>
                        <button
                          type="button"
                          className="btn-secondary"
                          data-testid={`scan-qr-btn-${ord.order_id}`}
                          disabled={busyOrderId === ord.order_id}
                          onClick={() => {
                            setError(null);
                            setScannerOrderId(ord.order_id);
                          }}
                          style={{ minHeight: 44, gap: 6 }}
                        >
                          <QrCodeIcon width={16} height={16} />
                          <span>Scan QR</span>
                        </button>
                        <input
                          type="text"
                          className="field-input num delivery-qr-code-input"
                          maxLength={6}
                          placeholder="Or type 6-char code"
                          data-testid={`pickup-qr-input-${ord.order_id}`}
                          value={qrInputs[ord.order_id] ?? ""}
                          onChange={(e) =>
                            setQrInputs((prev) => ({
                              ...prev,
                              [ord.order_id]: e.target.value.toUpperCase(),
                            }))
                          }
                        />
                      </>
                    )}
                    {canPickup && (
                      <button
                        type="button"
                        className="btn-primary"
                        data-testid={`confirm-pickup-btn-${ord.order_id}`}
                        disabled={busyOrderId === ord.order_id}
                        onClick={() => void handlePickup(ord.order_id)}
                      >
                        {busyOrderId === ord.order_id ? "Verifying…" : "Confirm Pickup"}
                      </button>
                    )}
                    {canRelease && (
                      <button
                        type="button"
                        className="btn-ghost delivery-release-btn"
                        data-testid={`release-order-btn-${ord.order_id}`}
                        disabled={busyOrderId === ord.order_id}
                        onClick={() => void handleReleaseOrder(ord.order_id)}
                      >
                        Cancel / Release to Queue
                      </button>
                    )}
                  </div>
                )}

                {isPicked && (
                  <div className="delivery-pickup-bar">
                    <span className="muted-copy" style={{ fontSize: 13 }}>
                      Picked up — live package GPS streaming unlocked for customer.
                    </span>
                    <Link
                      href={`/delivery/active-delivery?orderId=${encodeURIComponent(ord.order_id)}&autostart=1`}
                      className="btn-primary delivery-nav-launch-btn"
                      data-testid={`assignments-start-delivery-${ord.order_id}`}
                    >
                      <NavigationIcon size={16} />
                      <span>Start Delivery Journey</span>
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
                <div className="delivery-queue-actions">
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
                    onClick={() => void handleClaimBatch(ord.order_id, "Added order")}
                  >
                    Claim Add-On Order
                  </button>
                </div>
              </div>
            </article>
          ))
        )}
      </section>

      {scannerOrderId && (
        <PickupQrScanner
          orderId={scannerOrderId}
          onClose={() => setScannerOrderId(null)}
          onDetected={(code) => {
            const targetOrderId = scannerOrderId;
            setScannerOrderId(null);
            setQrInputs((prev) => ({ ...prev, [targetOrderId]: code }));
            void handlePickup(targetOrderId, code);
          }}
        />
      )}
    </div>
  );
}
