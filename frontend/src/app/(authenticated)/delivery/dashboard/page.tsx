"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import type { DeliveryAvailabilityStatus, DeliveryDashboardResponse } from "@/types/delivery";
import { NavigationIcon } from "@/components/customer/icons";
import { DeliveryWellnessCard } from "@/components/delivery/delivery-wellness-card";

export default function DeliveryDashboardPage() {
  const { token } = useAuth();
  const [data, setData] = useState<DeliveryDashboardResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [updatingStatus, setUpdatingStatus] = useState(false);

  const loadDashboard = useCallback(async () => {
    if (!token) return;
    try {
      const res = await apiFetch<DeliveryDashboardResponse>("/api/delivery/dashboard", { token });
      setData(res);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load delivery dashboard.");
    }
  }, [token]);

  useEffect(() => {
    void loadDashboard();
    const intervalId = window.setInterval(() => {
      if (document.visibilityState === "visible") {
        void loadDashboard();
      }
    }, 15000);
    return () => window.clearInterval(intervalId);
  }, [loadDashboard]);

  const handleToggleStatus = async (target: "AVAILABLE" | "NOT_AVAILABLE") => {
    if (!token || !data) return;
    setUpdatingStatus(true);
    setError(null);
    setNotice(null);
    try {
      const res = await apiFetch<{ availability_status: DeliveryAvailabilityStatus; released_order_ids: string[] }>(
        "/api/delivery/status",
        {
          method: "PATCH",
          token,
          body: JSON.stringify({ availability_status: target }),
        },
      );
      setNotice(
        target === "AVAILABLE"
          ? "You are now Available for nearby assignments."
          : res.released_order_ids.length > 0
            ? `Switched to Not available. ${res.released_order_ids.length} unpicked order(s) returned to queue.`
            : "You are now Not available.",
      );
      await loadDashboard();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update status.");
    } finally {
      setUpdatingStatus(false);
    }
  };

  if (!data && !error) {
    return (
      <div className="page-container">
        <div className="surface-card">Loading delivery partner dashboard…</div>
      </div>
    );
  }

  if (!data) {
    return (
      <div className="page-container">
        <div className="error-banner">{error ?? "Dashboard unavailable."}</div>
      </div>
    );
  }

  const { profile } = data;
  const isBusy = profile.availability_status === "BUSY";

  return (
    <div className="page-container" data-testid="delivery-dashboard-page">
      <div className="page-head">
        <div>
          <h1>{profile.display_name}</h1>
          <p className="muted-copy" style={{ marginTop: 4, fontSize: 14 }}>
            {profile.vehicle_label} · Equal-opportunity dispatch prioritizes lowest daily order count first
          </p>
        </div>

        <div className="delivery-status-control" data-testid="partner-status-selector">
          <button
            type="button"
            data-testid="status-btn-AVAILABLE"
            disabled={updatingStatus || isBusy || profile.availability_status === "AVAILABLE"}
            className={`delivery-status-btn available${profile.availability_status === "AVAILABLE" ? " active" : ""}`}
            onClick={() => void handleToggleStatus("AVAILABLE")}
          >
            Available
          </button>
          <span
            data-testid="status-pill-BUSY"
            className={`delivery-status-pill busy${isBusy ? " active" : ""}`}
            title="Automatically switched when an order is picked up"
          >
            Busy{isBusy ? " (Auto)" : ""}
          </span>
          <button
            type="button"
            data-testid="status-btn-NOT_AVAILABLE"
            disabled={updatingStatus || isBusy || profile.availability_status === "NOT_AVAILABLE"}
            className={`delivery-status-btn offline${profile.availability_status === "NOT_AVAILABLE" ? " active" : ""}`}
            onClick={() => void handleToggleStatus("NOT_AVAILABLE")}
          >
            Not available
          </button>
        </div>
      </div>

      {isBusy && (
        <div className="toast-inline info">
          Your status is automatically set to <strong>Busy</strong> while carrying picked-up order(s). It returns to <strong>Available</strong> after delivery completion.
        </div>
      )}
      {data.waiting_queue_count > 0 && (
        <div className="toast-inline warning delivery-queue-banner" data-testid="dashboard-queue-alert">
          <span>
            {(data.requeued_orders_count ?? 0) > 0 ? (
              <>
                <strong>{data.requeued_orders_count} cancelled / released order(s)</strong> need a delivery partner right now ({data.waiting_queue_count} total in open queue).
              </>
            ) : (
              <>
                <strong>{data.waiting_queue_count} order(s)</strong> waiting in the open queue for approval.
              </>
            )}
          </span>
          <Link href="/delivery/assignments" className="btn-primary" style={{ minHeight: 34, padding: "0 12px", fontSize: 13 }}>
            View &amp; Approve
          </Link>
        </div>
      )}
      {notice && <div className="toast-inline success">{notice}</div>}
      {error && <div className="error-banner" role="alert">{error}</div>}

      <section className="kpi-grid delivery-kpi-grid" aria-label="Delivery performance metrics">
        <article className="surface-card kpi-card" data-testid="kpi-deliveries-done">
          <div className="kpi-label">Deliveries Done</div>
          <div className="kpi-value num">{data.total_deliveries_count}</div>
          <div className="kpi-sub num">Today: {data.today_deliveries_count} completed</div>
        </article>

        <article className="surface-card kpi-card" data-testid="kpi-amount-received">
          <div className="kpi-label">Amount Received</div>
          <div className="kpi-value num">₹{data.total_amount_received}</div>
          <div className="kpi-sub num">
            Today: ₹{data.today_amount_received} · Payout ₹{data.total_delivery_payout}
          </div>
        </article>

        <article className="surface-card kpi-card" data-testid="kpi-tips-count">
          <div className="kpi-label">Customer Tips Count</div>
          <div className="kpi-value num">{data.total_tips_count}</div>
          <div className="kpi-sub num">
            Today: {data.today_tips_count} tips · ₹{data.total_tips_amount} total tips
          </div>
        </article>

        <article className="surface-card kpi-card" data-testid="kpi-partner-rating">
          <div className="kpi-label">Rating &amp; Today&apos;s Queue</div>
          <div className="kpi-value num">{profile.rating.toFixed(1)} ★</div>
          <div className="kpi-sub num">
            {profile.today_order_count} orders today · {profile.rating_count} ratings
          </div>
        </article>
      </section>

      <div className="delivery-summary-grid">
        <section className="surface-card">
          <div className="section-head">
            <h2>Active Assignments ({data.active_orders_count})</h2>
            <Link href="/delivery/assignments" className="btn-secondary" style={{ minHeight: 36, padding: "0 12px", fontSize: 13 }}>
              Open Assignments
            </Link>
          </div>
          {data.active_orders.length === 0 ? (
            <p className="muted-copy" style={{ marginTop: 10 }}>
              No active deliveries right now. Keep your status on <strong>Available</strong> to receive nearby orders.
            </p>
          ) : (
            <div style={{ display: "flex", flexDirection: "column", gap: 10, marginTop: 12 }}>
              {data.active_orders.map((ord) => (
                <div key={ord.order_id} className="delivery-order-row">
                  <div>
                    <div style={{ fontWeight: 700 }}>
                      {ord.order_id} · {ord.restaurant_name}
                    </div>
                    <div className="muted-copy" style={{ fontSize: 13 }}>
                      Drop: {ord.drop_area} · {ord.distance_km.toFixed(1)} km · ETA {ord.eta_mins} min
                    </div>
                  </div>
                  <div className="delivery-order-row-actions">
                    <span className="chip num">₹{ord.payout_amount}{ord.tip_amount > 0 ? ` + ₹${ord.tip_amount} tip` : ""}</span>
                    <span className="chip active">{ord.status.replace("_", " ")}</span>
                    <Link
                      href={`/delivery/active-delivery?orderId=${encodeURIComponent(ord.order_id)}&autostart=1`}
                      className="btn-primary delivery-inline-nav-btn"
                      data-testid={`dashboard-start-journey-${ord.order_id}`}
                    >
                      <NavigationIcon size={14} />
                      <span>
                        {ord.status === "PICKED_UP" || ord.status === "ON_THE_WAY"
                          ? "Start Delivery"
                          : "Start Pickup"}
                      </span>
                    </Link>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="surface-card">
          <div className="section-head">
            <h2>Batch &amp; Waiting Queue</h2>
            <Link href="/delivery/active-delivery" className="btn-primary" style={{ minHeight: 36, padding: "0 12px", fontSize: 13 }}>
              Live Tracking
            </Link>
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: 10, marginTop: 12 }}>
            <div className="bill-row">
              <span>Nearby Batchable Orders (2–3 km, SLA safe)</span>
              <strong className="num">{data.nearby_batchable_count}</strong>
            </div>
            <div className="bill-row">
              <span>Orders Waiting for Partner</span>
              <strong className="num">{data.waiting_queue_count}</strong>
            </div>
            {(data.requeued_orders_count ?? 0) > 0 && (
              <div className="bill-row">
                <span>Released / Cancelled in Queue</span>
                <strong className="num" style={{ color: "var(--brand)" }}>{data.requeued_orders_count}</strong>
              </div>
            )}
            <div className="bill-row">
              <span>Google Maps SDK Backend</span>
              <strong style={{ color: "var(--brand)" }}>
                {profile.maps_sdk_enabled ? "Connected" : "Road Estimator Fallback"}
              </strong>
            </div>
          </div>
        </section>
      </div>

      <DeliveryWellnessCard />
    </div>
  );
}
