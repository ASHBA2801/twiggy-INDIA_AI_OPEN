"use client";

import { useState } from "react";
import { RotateCcwIcon, StarIcon } from "@/components/customer/icons";
import type { AdminBusinessStatistics, AuditBucketRow, AuditPeriod } from "@/types/admin";
import { RequestError, formatCount, useAdminResource } from "./admin-ui";
import styles from "./admin.module.css";

const inrFormat = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 0,
});

function currentIstDate(): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Kolkata",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(new Date());
  const y = parts.find((p) => p.type === "year")?.value ?? "2026";
  const m = parts.find((p) => p.type === "month")?.value ?? "01";
  const d = parts.find((p) => p.type === "day")?.value ?? "01";
  return `${y}-${m}-${d}`;
}

function RevenueTimelineChart({ rows }: { rows: AuditBucketRow[] }) {
  const maxVal = Math.max(
    1,
    ...rows.map((r) => Math.max(r.gmv_total, r.hotel_owners_payable, r.delivery_partners_payable)),
  );
  const viewW = Math.max(640, rows.length * 46);
  const viewH = 220;
  const padL = 48;
  const padR = 16;
  const padT = 18;
  const padB = 34;
  const plotW = viewW - padL - padR;
  const plotH = viewH - padT - padB;
  const step = rows.length ? plotW / rows.length : plotW;
  const barW = Math.max(4, Math.min(12, step * 0.24));

  return (
    <div className={styles.chartWrap}>
      <div className={styles.chartLegend}>
        <span><i className={styles.legendDotBrand} /> GMV</span>
        <span><i className={styles.legendDotAccent} /> Hotel owners payable</span>
        <span><i className={styles.legendDotNeutral} /> Delivery partners payable</span>
      </div>
      <div className={styles.chartScroll}>
        <svg
          className={styles.chartSvg}
          viewBox={`0 0 ${viewW} ${viewH}`}
          role="img"
          aria-label="Revenue, hotel owner payables, and delivery partner payables timeline"
        >
          {[0, 0.5, 1].map((tick) => {
            const y = padT + plotH * (1 - tick);
            return (
              <g key={tick}>
                <line x1={padL} y1={y} x2={viewW - padR} y2={y} className={styles.chartGridLine} />
                <text x={padL - 8} y={y + 4} textAnchor="end" className={styles.chartAxisLabel}>
                  ₹{Math.round(maxVal * tick)}
                </text>
              </g>
            );
          })}
          {rows.map((row, idx) => {
            const cx = padL + idx * step + step / 2;
            const gmvH = (row.gmv_total / maxVal) * plotH;
            const ownerH = (row.hotel_owners_payable / maxVal) * plotH;
            const dpH = (row.delivery_partners_payable / maxVal) * plotH;
            const label = row.date.slice(5);
            const showLabel = rows.length <= 12 || idx % Math.ceil(rows.length / 10) === 0 || idx === rows.length - 1;
            return (
              <g key={row.date}>
                <title>
                  {`${row.date}: GMV ${inrFormat.format(row.gmv_total)}, Owners ${inrFormat.format(row.hotel_owners_payable)}, Delivery ${inrFormat.format(row.delivery_partners_payable)}`}
                </title>
                <rect x={cx - barW * 1.5 - 1} y={padT + plotH - gmvH} width={barW} height={gmvH} rx={2} className={styles.chartBarBrand} />
                <rect x={cx - barW / 2} y={padT + plotH - ownerH} width={barW} height={ownerH} rx={2} className={styles.chartBarAccent} />
                <rect x={cx + barW * 0.5 + 1} y={padT + plotH - dpH} width={barW} height={dpH} rx={2} className={styles.chartBarNeutral} />
                {showLabel && (
                  <text x={cx} y={viewH - 10} textAnchor="middle" className={styles.chartAxisLabel}>
                    {label}
                  </text>
                )}
              </g>
            );
          })}
        </svg>
      </div>
      <p className={styles.mobileScrollHint}>Swipe chart horizontally to inspect all dates.</p>
    </div>
  );
}

export function AdminStatistics({ token }: { token: string }) {
  const [period, setPeriod] = useState<AuditPeriod>("monthly");
  const [selectedDate, setSelectedDate] = useState(() => currentIstDate());
  const [selectedMonth, setSelectedMonth] = useState(() => currentIstDate().slice(0, 7));

  const query = new URLSearchParams({ period });
  if (period === "monthly") query.set("month", selectedMonth);
  else query.set("date", selectedDate);

  const { data, failed, pending, reload } = useAdminResource<AdminBusinessStatistics>(
    token,
    `/statistics?${query}`,
  );

  return (
    <section className={styles.section} aria-labelledby="stats-heading">
      <div className={styles.sectionHeading}>
        <div>
          <h2 id="stats-heading">Business statistics &amp; insights</h2>
          <p>Revenue generated, hotel-owner payables, delivery-partner payouts, and daily/weekly/monthly audit totals.</p>
        </div>
        <button type="button" className={styles.secondary} disabled={pending} onClick={reload}>
          <RotateCcwIcon size={15} /> Refresh
        </button>
      </div>

      <div className={styles.filters}>
        <div className={styles.segmented} role="tablist" aria-label="Audit period">
          {(["daily", "weekly", "monthly"] as const).map((item) => (
            <button
              key={item}
              type="button"
              role="tab"
              aria-selected={period === item}
              className={period === item ? styles.segmentActive : styles.segmentBtn}
              onClick={() => setPeriod(item)}
            >
              {item.charAt(0).toUpperCase() + item.slice(1)}
            </button>
          ))}
        </div>

        {period === "monthly" ? (
          <label className={styles.filterField}>
            <span>Month</span>
            <input
              type="month"
              value={selectedMonth}
              onChange={(event) => {
                if (event.target.value) setSelectedMonth(event.target.value);
              }}
            />
          </label>
        ) : (
          <label className={styles.filterField}>
            <span>{period === "daily" ? "Date" : "Week containing"}</span>
            <input
              type="date"
              value={selectedDate}
              onChange={(event) => {
                if (event.target.value) setSelectedDate(event.target.value);
              }}
            />
          </label>
        )}
      </div>

      {failed && <RequestError message="Business statistics could not be loaded." retry={reload} />}
      {pending && !data && <p className={styles.empty} role="status">Loading business statistics…</p>}

      {data && (
        <>
          <p className={styles.muted}>
            Showing <strong>{data.period_label}</strong> ({data.start_date} to {data.end_date}, IST). Cancelled orders are excluded from revenue and payout totals.
          </p>

          <div className={styles.kpiGrid} aria-busy={pending}>
            <article className={`${styles.kpiCard} ${styles.kpiHighlight}`}>
              <span>Revenue generated (GMV)</span>
              <strong>{inrFormat.format(data.summary.gmv_total)}</strong>
              <small>
                Platform gross {inrFormat.format(data.summary.platform_gross_revenue)} · Net{" "}
                {inrFormat.format(data.summary.platform_net_revenue)}
              </small>
            </article>
            <article className={styles.kpiCard}>
              <span>Payable to hotel owners</span>
              <strong>{inrFormat.format(data.summary.hotel_owners_total_payable)}</strong>
              <small>
                Credited {inrFormat.format(data.summary.hotel_owners_credited)} · Pending{" "}
                {inrFormat.format(data.summary.hotel_owners_pending)}
              </small>
            </article>
            <article className={styles.kpiCard}>
              <span>Payable to delivery partners</span>
              <strong>{inrFormat.format(data.summary.delivery_partners_total_payable)}</strong>
              <small>
                Payouts {inrFormat.format(data.summary.delivery_partner_payouts)} + Tips{" "}
                {inrFormat.format(data.summary.delivery_partner_tips)} · Today EOD{" "}
                {inrFormat.format(data.summary.delivery_partners_eod_due)}
              </small>
            </article>
            <article className={styles.kpiCard}>
              <span>Orders &amp; GST collected</span>
              <strong>{formatCount(data.summary.delivered_orders)} delivered</strong>
              <small>
                {data.summary.completion_rate_pct.toFixed(1)}% completion · {data.summary.cancelled_orders} cancelled · GST{" "}
                {inrFormat.format(data.summary.gst_collected)} · AOV {inrFormat.format(data.summary.average_order_value)}
              </small>
            </article>
          </div>

          <div className={styles.card}>
            <h3>Revenue &amp; payables trend</h3>
            <RevenueTimelineChart rows={data.timeline} />
          </div>

          <div className={styles.subsection}>
            <h3>{period.charAt(0).toUpperCase() + period.slice(1)} audit breakdown</h3>
            <div className={styles.surface}>
              <div className={styles.tableWrap} tabIndex={0} role="region" aria-label="Audit breakdown">
                <table className={styles.table}>
                  <thead>
                    <tr>
                      <th scope="col">Date (IST)</th>
                      <th scope="col">Delivered</th>
                      <th scope="col">Cancelled</th>
                      <th scope="col">GMV</th>
                      <th scope="col">Platform rev.</th>
                      <th scope="col">GST</th>
                      <th scope="col">Hotel owners</th>
                      <th scope="col">Delivery partners</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.timeline.map((row) => (
                      <tr key={row.date}>
                        <th scope="row" className={styles.mono}>{row.date}</th>
                        <td className={styles.mono}>{row.delivered_orders}</td>
                        <td className={styles.mono}>{row.cancelled_orders}</td>
                        <td className={styles.mono}>{inrFormat.format(row.gmv_total)}</td>
                        <td className={styles.mono}>{inrFormat.format(row.platform_gross_revenue)}</td>
                        <td className={styles.mono}>{inrFormat.format(row.gst_collected)}</td>
                        <td className={styles.mono}>{inrFormat.format(row.hotel_owners_payable)}</td>
                        <td className={styles.mono}>{inrFormat.format(row.delivery_partners_payable)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>

          <div className={styles.subsection}>
            <h3>Hotel owner payables</h3>
            <div className={styles.surface}>
              {data.restaurant_payouts.length === 0 ? (
                <p className={styles.empty}>No delivered orders for restaurants in this period.</p>
              ) : (
                <div className={styles.tableWrap} tabIndex={0} role="region" aria-label="Hotel owner payables">
                  <table className={`${styles.table} ${styles.responsiveTable}`}>
                    <thead>
                      <tr>
                        <th scope="col">Restaurant</th>
                        <th scope="col">Orders</th>
                        <th scope="col">Gross food</th>
                        <th scope="col">Commission</th>
                        <th scope="col">Net payable</th>
                        <th scope="col">Credited</th>
                        <th scope="col">Pending</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.restaurant_payouts.map((row) => (
                        <tr key={row.restaurant_id}>
                          <th scope="row">
                            <strong>{row.restaurant_name}</strong>
                            <span className={styles.secondaryLine}>{row.locality} · {row.commission_rate_pct}% rate</span>
                          </th>
                          <td data-label="Orders" className={styles.mono}>{row.delivered_orders}</td>
                          <td data-label="Gross food" className={styles.mono}>{inrFormat.format(row.gross_food_sales)}</td>
                          <td data-label="Commission" className={styles.mono}>{inrFormat.format(row.commission_amount)}</td>
                          <td data-label="Net payable" className={styles.mono}><strong>{inrFormat.format(row.net_payable)}</strong></td>
                          <td data-label="Credited" className={styles.mono}>{inrFormat.format(row.credited_amount)}</td>
                          <td data-label="Pending" className={styles.mono}>{inrFormat.format(row.pending_amount)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>

          <div className={styles.subsection}>
            <h3>Delivery partner payables</h3>
            <div className={styles.surface}>
              {data.delivery_partner_payouts.length === 0 ? (
                <p className={styles.empty}>No delivered orders for delivery partners in this period.</p>
              ) : (
                <div className={styles.tableWrap} tabIndex={0} role="region" aria-label="Delivery partner payables">
                  <table className={`${styles.table} ${styles.responsiveTable}`}>
                    <thead>
                      <tr>
                        <th scope="col">Partner</th>
                        <th scope="col">Rating</th>
                        <th scope="col">Delivered</th>
                        <th scope="col">Payouts</th>
                        <th scope="col">Tips</th>
                        <th scope="col">Total payable</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.delivery_partner_payouts.map((row) => (
                        <tr key={row.partner_id}>
                          <th scope="row">
                            <strong>{row.display_name}</strong>
                            <span className={styles.secondaryLine}>{row.email} · {row.vehicle_label}</span>
                          </th>
                          <td data-label="Rating">
                            <StarIcon size={12} /> {row.rating.toFixed(1)} ({row.rating_count})
                          </td>
                          <td data-label="Delivered" className={styles.mono}>{row.delivered_orders}</td>
                          <td data-label="Payouts" className={styles.mono}>{inrFormat.format(row.delivery_payouts)}</td>
                          <td data-label="Tips" className={styles.mono}>{inrFormat.format(row.tips)}</td>
                          <td data-label="Total payable" className={styles.mono}><strong>{inrFormat.format(row.total_payable)}</strong></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>

          {data.payment_methods.length > 0 && (
            <div className={styles.card}>
              <h3>Payment method mix</h3>
              <dl className={styles.metrics}>
                {data.payment_methods.map((pm) => (
                  <div key={pm.method}>
                    <dt>{pm.method} ({pm.orders_count} orders)</dt>
                    <dd className={styles.mono}>{inrFormat.format(pm.amount_total)}</dd>
                  </div>
                ))}
              </dl>
            </div>
          )}
        </>
      )}
    </section>
  );
}
