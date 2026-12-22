"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import type { OwnerDashboardData } from "@/types/restaurant-portal";
import { OwnerAnalyticsCharts } from "@/components/restaurant/owner-analytics-charts";

export default function OwnerDashboardPage() {
  const { user, token } = useAuth();
  const ownerMem = (user?.restaurantMemberships ?? []).find((m) => m.role === "OWNER");
  const restaurantId = ownerMem?.restaurantId ?? "";

  const [rangeKey, setRangeKey] = useState<"today" | "7d" | "30d">("7d");
  const [data, setData] = useState<OwnerDashboardData | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadDashboard = useCallback(async () => {
    if (!token || !restaurantId) return;
    try {
      const res = await apiFetch<OwnerDashboardData>(
        `/api/restaurant/${restaurantId}/owner/dashboard?range_key=${rangeKey}`,
        { token },
      );
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load dashboard.");
    }
  }, [token, restaurantId, rangeKey]);

  useEffect(() => {
    void loadDashboard();
  }, [loadDashboard]);

  if (error) {
    return (
      <div className="portal-page">
        <div className="error-banner">{error}</div>
      </div>
    );
  }

  if (!data) {
    return (
      <div className="portal-page">
        <div className="surface-card">Loading business analytics…</div>
      </div>
    );
  }

  const { kpis } = data;

  return (
    <div className="portal-page" data-testid="owner-dashboard-page">
      <div className="page-head">
        <div>
          <h1>{data.restaurant.name}</h1>
          <p className="muted-copy" style={{ marginTop: 4, fontSize: 14 }}>
            {data.restaurant.locality} · Commission {data.restaurant.commission_rate_pct}% ·{" "}
            {data.restaurant.is_open ? "Accepting orders" : "Kitchen closed (auto-settled)"}
          </p>
        </div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <Link href="/restaurant/owner/orders" className="btn-secondary">
            Handle Orders
          </Link>
          <Link href="/restaurant/owner/settlements" className="btn-primary">
            Claim Credits ({kpis.early_claims_remaining}/2 left)
          </Link>
        </div>
      </div>

      {/* KPI Strip */}
      <div className="portal-kpi-strip owner-kpis">
        <div className="portal-kpi-card">
          <span className="kpi-label">Gross Turnover</span>
          <strong className="kpi-value num">₹{kpis.gross_turnover.toLocaleString("en-IN")}</strong>
          <span className="kpi-sub num">{kpis.orders_count} orders · AOV ₹{kpis.avg_order_value}</span>
        </div>
        <div className="portal-kpi-card">
          <span className="kpi-label">Net Profit</span>
          <strong className="kpi-value num" style={{ color: "var(--brand-strong)" }}>
            ₹{kpis.net_profit.toLocaleString("en-IN")}
          </strong>
          <span className="kpi-sub num">After commission &amp; food cost</span>
        </div>
        <div className="portal-kpi-card">
          <span className="kpi-label">Profit Margin</span>
          <strong className="kpi-value num" style={{ color: "var(--accent-strong)" }}>
            {kpis.profit_margin_pct}%
          </strong>
          <span className="kpi-sub num">Comm. ₹{kpis.total_commission.toLocaleString("en-IN")}</span>
        </div>
        <div className="portal-kpi-card">
          <span className="kpi-label">Cached Credits</span>
          <strong className="kpi-value num">₹{kpis.cached_credits.toLocaleString("en-IN")}</strong>
          <span className="kpi-sub num">
            {kpis.cached_orders_count} orders · {kpis.early_claims_remaining}/2 early claims left
          </span>
        </div>
        <div className="portal-kpi-card">
          <span className="kpi-label">Credited Balance</span>
          <strong className="kpi-value num">₹{kpis.credited_balance.toLocaleString("en-IN")}</strong>
          <span className="kpi-sub">Settled to restaurant wallet</span>
        </div>
      </div>

      <OwnerAnalyticsCharts
        trendSeries={data.trend_series}
        handlerBreakdown={data.handler_breakdown}
        topDishes={data.top_dishes}
        reviewsSummary={data.reviews_summary}
        rangeKey={rangeKey}
        onRangeChange={setRangeKey}
      />
    </div>
  );
}
