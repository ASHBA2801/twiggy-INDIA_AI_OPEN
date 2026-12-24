"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import type { DeliveryOrderCard } from "@/types/delivery";

export default function DeliveryHistoryPage() {
  const { token } = useAuth();
  const [orders, setOrders] = useState<DeliveryOrderCard[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!token) return;
    apiFetch<DeliveryOrderCard[]>("/api/delivery/history", { token })
      .then(setOrders)
      .catch((err) => setError(err instanceof Error ? err.message : "Could not load history."));
  }, [token]);

  if (!orders) {
    return (
      <div className="page-container">
        <div className="surface-card">{error ?? "Loading delivery history…"}</div>
      </div>
    );
  }

  return (
    <div className="page-container" data-testid="delivery-history-page">
      <div className="page-head">
        <div>
          <h1>Delivery History</h1>
          <p className="muted-copy" style={{ marginTop: 4, fontSize: 14 }}>
            All orders completed by you with payout and customer tip breakdown.
          </p>
        </div>
      </div>

      {orders.length === 0 ? (
        <div className="surface-card muted-copy">No completed deliveries recorded yet.</div>
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
          {orders.map((ord) => (
            <article key={ord.order_id} className="surface-card delivery-stop-card">
              <div className="delivery-stop-header">
                <div className="delivery-history-meta">
                  <strong>{ord.order_id}</strong>
                  <p style={{ margin: "4px 0 2px", fontWeight: 700 }}>{ord.restaurant_name}</p>
                  <p className="muted-copy" style={{ fontSize: 13 }}>
                    {ord.restaurant_locality} → {ord.drop_area}
                  </p>
                </div>
                <div className="delivery-history-payout">
                  <div className="num" style={{ fontWeight: 800, fontSize: 17 }}>
                    ₹{ord.payout_amount + ord.tip_amount}
                  </div>
                  <div className="muted-copy num" style={{ fontSize: 12 }}>
                    Payout ₹{ord.payout_amount}{ord.tip_amount > 0 ? ` + Tip ₹${ord.tip_amount}` : ""}
                  </div>
                </div>
              </div>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
