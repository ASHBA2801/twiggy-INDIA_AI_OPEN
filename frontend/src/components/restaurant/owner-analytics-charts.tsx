"use client";

import { useState } from "react";
import Link from "next/link";
import type {
  OwnerHandlerStat,
  OwnerReview,
  OwnerTopDish,
  OwnerTrendPoint,
} from "@/types/restaurant-portal";

type MetricKey = "turnover" | "profit" | "margin_pct" | "orders";

const METRIC_META: Record<
  MetricKey,
  { label: string; color: string; format: (v: number) => string }
> = {
  turnover: {
    label: "Turnover",
    color: "#D13B1F",
    format: (v) => `₹${v.toLocaleString("en-IN")}`,
  },
  profit: {
    label: "Net Profit",
    color: "#C46A0E",
    format: (v) => `₹${v.toLocaleString("en-IN")}`,
  },
  margin_pct: {
    label: "Profit Margin %",
    color: "#8F2D56",
    format: (v) => `${v}%`,
  },
  orders: {
    label: "Orders",
    color: "#4A3531",
    format: (v) => `${v} orders`,
  },
};

export function OwnerAnalyticsCharts({
  trendSeries,
  handlerBreakdown,
  topDishes,
  reviewsSummary,
  rangeKey,
  onRangeChange,
}: {
  trendSeries: OwnerTrendPoint[];
  handlerBreakdown: OwnerHandlerStat[];
  topDishes: OwnerTopDish[];
  reviewsSummary: {
    average_rating: number;
    total_reviews: number;
    distribution: Array<{ stars: number; count: number }>;
    recent: OwnerReview[];
  };
  rangeKey: "today" | "7d" | "30d";
  onRangeChange: (next: "today" | "7d" | "30d") => void;
}) {
  const [metric, setMetric] = useState<MetricKey>("turnover");
  const [activeIdx, setActiveIdx] = useState<number>(Math.max(0, trendSeries.length - 1));

  const meta = METRIC_META[metric];
  const values = trendSeries.map((pt) => pt[metric]);
  const maxVal = Math.max(1, ...values);
  const safeIdx = Math.min(activeIdx, Math.max(0, trendSeries.length - 1));
  const selectedPoint = trendSeries[safeIdx];

  // SVG chart dimensions
  const W = 680;
  const H = 220;
  const padL = 52;
  const padR = 20;
  const padT = 18;
  const padB = 34;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const points = trendSeries.map((pt, i) => {
    const x =
      trendSeries.length === 1
        ? padL + plotW / 2
        : padL + (i / (trendSeries.length - 1)) * plotW;
    const y = padT + plotH - (pt[metric] / maxVal) * plotH;
    return { x, y, pt, i };
  });

  const polyline = points.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");
  const areaPath =
    points.length > 0
      ? `M ${points[0].x.toFixed(1)} ${padT + plotH} ` +
        points.map((p) => `L ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(" ") +
        ` L ${points[points.length - 1].x.toFixed(1)} ${padT + plotH} Z`
      : "";

  const maxHandlerOrders = Math.max(1, ...handlerBreakdown.map((h) => h.orders_processed));
  const maxReviewCount = Math.max(1, ...reviewsSummary.distribution.map((d) => d.count));

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
      {/* Main Interactive Trend Chart */}
      <section className="surface-card chart-card" data-testid="sales-trend-chart">
        <div className="chart-header">
          <div>
            <h2 style={{ margin: 0, fontSize: 18 }}>Sales, Turnover &amp; Margin Trend</h2>
            <p className="muted-copy" style={{ margin: "2px 0 0", fontSize: 13 }}>
              Hover or tap any day to inspect turnover, profit, margin, and orders.
            </p>
          </div>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
            {(["today", "7d", "30d"] as const).map((r) => (
              <button
                key={r}
                type="button"
                className={`chip${rangeKey === r ? " active" : ""}`}
                onClick={() => onRangeChange(r)}
              >
                {r === "today" ? "Today" : r === "7d" ? "7 Days" : "30 Days"}
              </button>
            ))}
          </div>
        </div>

        <div className="chart-metric-tabs">
          {(Object.keys(METRIC_META) as MetricKey[]).map((key) => (
            <button
              key={key}
              type="button"
              className={`metric-pill${metric === key ? " active" : ""}`}
              onClick={() => setMetric(key)}
            >
              {METRIC_META[key].label}
            </button>
          ))}
        </div>

        {selectedPoint && (
          <div className="chart-inspector num" data-testid="chart-inspector">
            <strong>{selectedPoint.label}</strong>
            <span>Turnover ₹{selectedPoint.turnover.toLocaleString("en-IN")}</span>
            <span>Profit ₹{selectedPoint.profit.toLocaleString("en-IN")}</span>
            <span>Margin {selectedPoint.margin_pct}%</span>
            <span>{selectedPoint.orders} orders</span>
          </div>
        )}

        <div className="svg-chart-wrap">
          <svg
            viewBox={`0 0 ${W} ${H}`}
            className="interactive-trend-svg"
            role="img"
            aria-label={`${meta.label} trend chart`}
          >
            {[0, 0.5, 1].map((frac) => {
              const y = padT + plotH - frac * plotH;
              const val = Math.round(maxVal * frac);
              return (
                <g key={frac}>
                  <line
                    x1={padL}
                    x2={W - padR}
                    y1={y}
                    y2={y}
                    stroke="#EADCD5"
                    strokeDasharray={frac === 0 ? undefined : "4 4"}
                  />
                  <text
                    x={padL - 8}
                    y={y + 4}
                    textAnchor="end"
                    fontSize="11"
                    fill="#6B5853"
                    className="num"
                  >
                    {metric === "margin_pct"
                      ? `${val}%`
                      : metric === "orders"
                        ? val
                        : `₹${val}`}
                  </text>
                </g>
              );
            })}

            {areaPath && (
              <path d={areaPath} fill={meta.color} fillOpacity="0.11" />
            )}
            {points.length > 1 && (
              <polyline
                fill="none"
                stroke={meta.color}
                strokeWidth="2.5"
                strokeLinejoin="round"
                strokeLinecap="round"
                points={polyline}
              />
            )}

            {points.map((p) => {
              const isSelected = p.i === safeIdx;
              const showLabel =
                trendSeries.length <= 10 || p.i % 4 === 0 || p.i === trendSeries.length - 1;
              return (
                <g
                  key={p.pt.date}
                  style={{ cursor: "pointer" }}
                  onMouseEnter={() => setActiveIdx(p.i)}
                  onClick={() => setActiveIdx(p.i)}
                >
                  <rect
                    x={p.x - 16}
                    y={padT}
                    width={32}
                    height={plotH + padB}
                    fill="transparent"
                  />
                  <circle
                    cx={p.x}
                    cy={p.y}
                    r={isSelected ? 6 : 4}
                    fill={isSelected ? meta.color : "#FFFFFF"}
                    stroke={meta.color}
                    strokeWidth="2.5"
                  />
                  {showLabel && (
                    <text
                      x={p.x}
                      y={H - 10}
                      textAnchor="middle"
                      fontSize="11"
                      fill={isSelected ? "#1F1614" : "#6B5853"}
                      fontWeight={isSelected ? "700" : "400"}
                    >
                      {p.pt.label}
                    </text>
                  )}
                </g>
              );
            })}
          </svg>
        </div>
        <p className="restaurant-mobile-scroll-hint">
          Swipe chart horizontally to inspect all days
        </p>
      </section>

      {/* Handler Throughput & Reviews Split Grid */}
      <div className="portal-two-col">
        <section className="surface-card">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", marginBottom: 14 }}>
            <h2 style={{ margin: 0, fontSize: 17 }}>Orders Processed by Handler</h2>
            <Link href="/restaurant/owner/handlers" style={{ fontSize: 12.5, fontWeight: 700, color: "var(--brand)" }}>
              Manage Staff →
            </Link>
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            {handlerBreakdown.map((h) => {
              const widthPct = Math.max(6, Math.round((h.orders_processed / maxHandlerOrders) * 100));
              return (
                <Link
                  key={h.user_id}
                  href={`/restaurant/owner/orders?handler_id=${encodeURIComponent(h.user_id)}`}
                  className="handler-bar-row"
                >
                  <div style={{ display: "flex", justifyContent: "space-between", gap: 8, fontSize: 13.5 }}>
                    <span>
                      <strong>{h.full_name}</strong>{" "}
                      <span className={`portal-pill small ${h.role === "OWNER" ? "emerald" : "neutral"}`}>
                        {h.role}
                      </span>
                    </span>
                    <span className="num" style={{ fontWeight: 700 }}>
                      {h.orders_processed} orders · ₹{h.turnover.toLocaleString("en-IN")}
                    </span>
                  </div>
                  <div className="bar-track">
                    <div
                      className="bar-fill"
                      style={{
                        width: `${widthPct}%`,
                        background: h.role === "OWNER" ? "#C46A0E" : "#D13B1F",
                      }}
                    />
                  </div>
                  <div className="muted-copy" style={{ fontSize: 12 }}>
                    {h.station_label} · {h.active_orders} active now
                    {!h.is_active ? " · Inactive" : ""}
                  </div>
                </Link>
              );
            })}
          </div>
        </section>

        <section className="surface-card" data-testid="reviews-analytics-card">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 14 }}>
            <h2 style={{ margin: 0, fontSize: 17 }}>Ratings &amp; Reviews</h2>
            <div className="rating-summary-pill num">
              {reviewsSummary.average_rating.toFixed(2)} / 5 ({reviewsSummary.total_reviews} reviews)
            </div>
          </div>

          <div style={{ display: "flex", flexDirection: "column", gap: 6, marginBottom: 16 }}>
            {reviewsSummary.distribution.map((row) => (
              <div key={row.stars} className="rating-dist-row num">
                <span style={{ width: 28 }}>{row.stars}★</span>
                <div className="bar-track" style={{ flex: 1, height: 8 }}>
                  <div
                    className="bar-fill"
                    style={{
                      width: `${Math.round((row.count / maxReviewCount) * 100)}%`,
                      background: row.stars >= 4 ? "#D13B1F" : "#C46A0E",
                    }}
                  />
                </div>
                <span style={{ width: 22, textAlign: "right", color: "var(--muted)" }}>
                  {row.count}
                </span>
              </div>
            ))}
          </div>

          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            {reviewsSummary.recent.slice(0, 3).map((rev) => (
              <article key={rev.id} className="review-snippet">
                <div style={{ display: "flex", justifyContent: "space-between", gap: 8, fontSize: 13 }}>
                  <strong>{rev.customer_name}</strong>
                  <span className="num" style={{ color: "var(--accent-strong)", fontWeight: 700 }}>
                    {rev.rating}.0 ★
                  </span>
                </div>
                <p className="muted-copy" style={{ margin: "4px 0 2px", fontSize: 13 }}>
                  {rev.comment}
                </p>
                {rev.dish_highlight && (
                  <span style={{ fontSize: 11.5, color: "var(--brand)", fontWeight: 600 }}>
                    {rev.dish_highlight}
                  </span>
                )}
              </article>
            ))}
          </div>
        </section>
      </div>

      {/* Top Dishes by Turnover & Profit Margin */}
      <section className="surface-card">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", marginBottom: 12 }}>
          <h2 style={{ margin: 0, fontSize: 17 }}>Top Dishes by Turnover &amp; Margin</h2>
          <Link href="/restaurant/owner/menu" style={{ fontSize: 12.5, fontWeight: 700, color: "var(--brand)" }}>
            Edit Pricing &amp; Costs →
          </Link>
        </div>
        <div className="portal-table-wrap">
          <table className="portal-table restaurant-responsive-table">
            <thead>
              <tr>
                <th>Dish</th>
                <th style={{ textAlign: "right" }}>Qty Sold</th>
                <th style={{ textAlign: "right" }}>Turnover</th>
                <th style={{ textAlign: "right" }}>Est. Profit</th>
                <th style={{ textAlign: "right" }}>Margin %</th>
              </tr>
            </thead>
            <tbody>
              {topDishes.map((dish) => (
                <tr key={dish.menu_item_id}>
                  <td data-label="Dish">
                    <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
                      <span className={dish.is_veg ? "fssai-mark veg" : "fssai-mark non-veg"} />
                      <strong>{dish.name}</strong>
                    </span>
                  </td>
                  <td data-label="Qty Sold" className="num" style={{ textAlign: "right" }}>{dish.quantity_sold}</td>
                  <td data-label="Turnover" className="num" style={{ textAlign: "right" }}>₹{dish.turnover.toLocaleString("en-IN")}</td>
                  <td data-label="Est. Profit" className="num" style={{ textAlign: "right", color: "var(--brand-strong)", fontWeight: 700 }}>
                    ₹{dish.estimated_profit.toLocaleString("en-IN")}
                  </td>
                  <td data-label="Margin %" className="num" style={{ textAlign: "right" }}>
                    <span className="portal-pill small emerald">{dish.margin_pct}%</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
