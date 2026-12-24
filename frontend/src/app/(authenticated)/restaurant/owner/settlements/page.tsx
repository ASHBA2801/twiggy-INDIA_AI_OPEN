"use client";

import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import type { OwnerSettlementsData } from "@/types/restaurant-portal";

export default function OwnerSettlementsPage() {
  const { user, token, refreshUser } = useAuth();
  const ownerMem = (user?.restaurantMemberships ?? []).find((m) => m.role === "OWNER");
  const restaurantId = ownerMem?.restaurantId ?? "";

  const [data, setData] = useState<OwnerSettlementsData | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    if (!token || !restaurantId) return;
    try {
      const res = await apiFetch<OwnerSettlementsData>(
        `/api/restaurant/${restaurantId}/owner/settlements`,
        { token },
      );
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load settlements.");
    }
  }, [token, restaurantId]);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  const handleEarlyClaim = async () => {
    if (!token) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const res = await apiFetch<{
        batch: { net_credited_amount: number; claim_number: number };
        early_claims_remaining: number;
      }>(`/api/restaurant/${restaurantId}/owner/settlements/claim`, {
        method: "POST",
        token,
      });
      setMessage(
        `Early claim #${res.batch.claim_number} succeeded! Credited ₹${res.batch.net_credited_amount}. ${res.early_claims_remaining} early claim(s) remaining today.`,
      );
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Early claim failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleCloseAndSettle = async () => {
    if (!token) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const res = await apiFetch<{
        auto_settled_batch: { net_credited_amount: number } | null;
      }>(`/api/restaurant/${restaurantId}/owner/kitchen-status`, {
        method: "PATCH",
        token,
        body: JSON.stringify({ is_open: false }),
      });
      await refreshUser();
      setMessage(
        res.auto_settled_batch
          ? `Kitchen closed and ₹${res.auto_settled_batch.net_credited_amount} auto-credited.`
          : "Kitchen closed. No cached credits were pending.",
      );
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not close kitchen.");
    } finally {
      setBusy(false);
    }
  };

  const handleRunEod = async () => {
    if (!token) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const res = await apiFetch<{ message: string }>(
        `/api/restaurant/${restaurantId}/owner/settlements/run-eod`,
        { method: "POST", token },
      );
      setMessage(res.message);
      await loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not run EOD settlement.");
    } finally {
      setBusy(false);
    }
  };

  if (!data) {
    return (
      <div className="portal-page">
        <div className="surface-card">Loading cached credits &amp; settlement history…</div>
      </div>
    );
  }

  const canClaimEarly =
    data.is_open && data.cached_total_net > 0 && data.early_claims_remaining > 0;

  return (
    <div className="portal-page" data-testid="owner-settlements-page">
      <div className="page-head">
        <div>
          <h1>Cached Credits &amp; Settlements</h1>
          <p className="muted-copy" style={{ marginTop: 4, fontSize: 14 }}>
            Delivered order payouts wait in the cached list and auto-credit at end of day or when the kitchen closes. Early claims before closing are capped at 2 per day.
          </p>
        </div>
      </div>

      {message && <div className="portal-success-banner" role="status">{message}</div>}
      {error && <div className="error-banner" role="alert">{error}</div>}

      <div className="portal-kpi-strip">
        <div className="portal-kpi-card">
          <span className="kpi-label">Credited Balance</span>
          <strong className="kpi-value num" style={{ color: "var(--brand-strong)" }}>
            ₹{data.credited_balance.toLocaleString("en-IN")}
          </strong>
          <span className="kpi-sub">Already credited</span>
        </div>
        <div className="portal-kpi-card">
          <span className="kpi-label">Cached (Unsettled)</span>
          <strong className="kpi-value num" style={{ color: "var(--accent-strong)" }}>
            ₹{data.cached_total_net.toLocaleString("en-IN")}
          </strong>
          <span className="kpi-sub num">{data.cached_payments.length} delivered order(s)</span>
        </div>
        <div className="portal-kpi-card">
          <span className="kpi-label">Early Claims Today</span>
          <strong className="kpi-value num" data-testid="early-claims-meter">
            {data.early_claims_used} / {data.early_claims_limit}
          </strong>
          <span className="kpi-sub">
            {data.early_claims_remaining} remaining before kitchen close
          </span>
        </div>
      </div>

      <section className="surface-card restaurant-settlement-bar">
        <div>
          <strong style={{ fontSize: 15 }}>Settlement Controls</strong>
          <div className="muted-copy" style={{ fontSize: 12.5 }}>
            Business Date: <span className="num">{data.business_date}</span> · Kitchen is{" "}
            <strong>{data.is_open ? "Open" : "Closed"}</strong>
          </div>
        </div>
        <div className="restaurant-settlement-actions">
          <button
            type="button"
            className="btn-primary"
            data-testid="claim-early-credits-btn"
            disabled={busy || !canClaimEarly}
            onClick={() => void handleEarlyClaim()}
          >
            {data.early_claims_remaining === 0
              ? "Early Claim Limit Reached (2/2)"
              : `Claim Cached Credits Early (₹${data.cached_total_net})`}
          </button>
          {data.is_open && (
            <button
              type="button"
              className="btn-secondary"
              disabled={busy}
              onClick={() => void handleCloseAndSettle()}
            >
              Close Kitchen &amp; Auto-Credit
            </button>
          )}
          <button
            type="button"
            className="btn-ghost"
            style={{ border: "1px solid var(--border)" }}
            disabled={busy}
            onClick={() => void handleRunEod()}
          >
            Run EOD Auto-Settlement
          </button>
        </div>
      </section>

      <section className="surface-card">
        <h2 style={{ margin: "0 0 12px", fontSize: 17 }}>
          Cached Payments List ({data.cached_payments.length})
        </h2>
        {data.cached_payments.length === 0 ? (
          <p className="muted-copy" style={{ margin: 0 }}>
            All delivered orders have been credited! New deliveries will appear here until claimed or auto-settled.
          </p>
        ) : (
          <div className="portal-table-wrap">
            <table className="portal-table restaurant-responsive-table">
              <thead>
                <tr>
                  <th>Order</th>
                  <th>Customer</th>
                  <th style={{ textAlign: "right" }}>Gross</th>
                  <th style={{ textAlign: "right" }}>Commission</th>
                  <th style={{ textAlign: "right" }}>Net Credit</th>
                </tr>
              </thead>
              <tbody>
                {data.cached_payments.map((row) => (
                  <tr key={row.id}>
                    <td data-label="Order" className="num" style={{ fontWeight: 700 }}>{row.order_id}</td>
                    <td data-label="Customer">{row.customer_name}</td>
                    <td data-label="Gross" className="num" style={{ textAlign: "right" }}>₹{row.gross_amount}</td>
                    <td data-label="Commission" className="num" style={{ textAlign: "right", color: "var(--muted)" }}>−₹{row.commission_amount}</td>
                    <td data-label="Net Credit" className="num" style={{ textAlign: "right", color: "var(--brand-strong)", fontWeight: 700 }}>
                      ₹{row.net_amount}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      <section className="surface-card">
        <h2 style={{ margin: "0 0 12px", fontSize: 17 }}>Settlement Batch History</h2>
        <div className="portal-table-wrap">
          <table className="portal-table restaurant-responsive-table">
            <thead>
              <tr>
                <th>Batch ID</th>
                <th>Trigger</th>
                <th>Business Date</th>
                <th style={{ textAlign: "right" }}>Orders</th>
                <th style={{ textAlign: "right" }}>Net Credited</th>
                <th>Initiated By</th>
              </tr>
            </thead>
            <tbody>
              {data.batches.map((b) => (
                <tr key={b.id}>
                  <td data-label="Batch ID" className="num" style={{ fontWeight: 700 }}>{b.id}</td>
                  <td data-label="Trigger">
                    <span className={`portal-pill small ${b.trigger_type === "EARLY_CLAIM" ? "amber" : "emerald"}`}>
                      {b.trigger_type === "EARLY_CLAIM"
                        ? `Early Claim #${b.claim_number}`
                        : b.trigger_type === "KITCHEN_CLOSED"
                          ? "Kitchen Closed"
                          : "End of Day"}
                    </span>
                  </td>
                  <td data-label="Business Date" className="num">{b.business_date}</td>
                  <td data-label="Orders" className="num" style={{ textAlign: "right" }}>{b.order_count}</td>
                  <td data-label="Net Credited" className="num" style={{ textAlign: "right", fontWeight: 700, color: "var(--brand-strong)" }}>
                    ₹{b.net_credited_amount.toLocaleString("en-IN")}
                  </td>
                  <td data-label="Initiated By" className="muted-copy">{b.initiated_by_name}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
