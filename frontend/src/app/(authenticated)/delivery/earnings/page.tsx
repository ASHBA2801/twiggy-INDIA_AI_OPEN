"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import type { DeliveryEarningsResponse } from "@/types/delivery";

export default function DeliveryEarningsPage() {
  const { token } = useAuth();
  const [data, setData] = useState<DeliveryEarningsResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!token) return;
    apiFetch<DeliveryEarningsResponse>("/api/delivery/earnings", { token })
      .then(setData)
      .catch((err) => setError(err instanceof Error ? err.message : "Could not load earnings."));
  }, [token]);

  if (!data) {
    return (
      <div className="page-container">
        <div className="surface-card">{error ?? "Loading earnings & customer tips…"}</div>
      </div>
    );
  }

  return (
    <div className="page-container" data-testid="delivery-earnings-page">
      <div className="page-head">
        <div>
          <h1>Earnings &amp; Customer Tips</h1>
          <p className="muted-copy" style={{ marginTop: 4, fontSize: 14 }}>
            Track completed deliveries, base payouts received, and customer tips separately.
          </p>
        </div>
      </div>

      <section className="kpi-grid delivery-kpi-grid">
        <article className="surface-card kpi-card">
          <div className="kpi-label">Deliveries Done</div>
          <div className="kpi-value num">{data.deliveries_done_count}</div>
          <div className="kpi-sub num">Today: {data.today_deliveries_count}</div>
        </article>
        <article className="surface-card kpi-card">
          <div className="kpi-label">Total Amount Received</div>
          <div className="kpi-value num">₹{data.total_amount_received}</div>
          <div className="kpi-sub num">Base payout: ₹{data.delivery_payout_total}</div>
        </article>
        <article className="surface-card kpi-card">
          <div className="kpi-label">Customer Tips Count</div>
          <div className="kpi-value num">{data.tips_received_count}</div>
          <div className="kpi-sub num">Today: {data.today_tips_count} tips sent</div>
        </article>
        <article className="surface-card kpi-card">
          <div className="kpi-label">Tips Amount Received</div>
          <div className="kpi-value num">₹{data.tips_received_amount}</div>
          <div className="kpi-sub num">Today: ₹{data.today_tips_amount}</div>
        </article>
      </section>

      <section className="surface-card">
        <h2 style={{ margin: "0 0 12px", fontSize: 17 }}>Completed Delivery Payout Ledger</h2>
        {data.ledger.length === 0 ? (
          <p className="muted-copy">No completed deliveries yet.</p>
        ) : (
          <div style={{ overflowX: "auto" }}>
            <table className="portal-table delivery-responsive-table">
              <thead>
                <tr>
                  <th>Order</th>
                  <th>Restaurant → Drop</th>
                  <th style={{ textAlign: "right" }}>Payout</th>
                  <th style={{ textAlign: "right" }}>Customer Tip</th>
                  <th style={{ textAlign: "right" }}>Total Received</th>
                </tr>
              </thead>
              <tbody>
                {data.ledger.map((row) => (
                  <tr key={row.order_id}>
                    <td className="num" data-label="Order"><strong>{row.order_id}</strong></td>
                    <td data-label="Route">{row.restaurant_name} → {row.drop_area}</td>
                    <td className="num" data-label="Payout" style={{ textAlign: "right" }}>₹{row.payout_amount}</td>
                    <td className="num" data-label="Customer Tip" style={{ textAlign: "right", color: row.has_tip ? "var(--accent)" : "var(--muted)" }}>
                      {row.has_tip ? `₹${row.tip_amount}` : "—"}
                    </td>
                    <td className="num" data-label="Total Received" style={{ textAlign: "right", fontWeight: 700 }}>
                      ₹{row.total_received}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
