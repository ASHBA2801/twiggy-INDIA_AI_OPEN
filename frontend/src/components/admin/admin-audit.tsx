"use client";

import { useState } from "react";
import { DownloadIcon, PrinterIcon, RotateCcwIcon } from "@/components/customer/icons";
import type { AdminAuditReport, AuditPeriod } from "@/types/admin";
import { Pager, RequestError, adminRequest, formatDate, useAdminResource } from "./admin-ui";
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

function csvCell(value: string | number | null | undefined): string {
  const text = String(value ?? "");
  const safe = /^[=+\-@\t\r]/.test(text) ? `'${text}` : text;
  if (/[",\n\r]/.test(safe)) return `"${safe.replaceAll('"', '""')}"`;
  return safe;
}

function downloadCsv(filename: string, headers: string[], rows: (string | number | null | undefined)[][]) {
  const lines = [headers.map(csvCell).join(","), ...rows.map((r) => r.map(csvCell).join(","))];
  const blob = new Blob([`\uFEFF${lines.join("\r\n")}`], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

export function AdminAudit({ token }: { token: string }) {
  const [period, setPeriod] = useState<AuditPeriod>("monthly");
  const [selectedDate, setSelectedDate] = useState(() => currentIstDate());
  const [selectedMonth, setSelectedMonth] = useState(() => currentIstDate().slice(0, 7));
  const [page, setPage] = useState(1);
  const [exporting, setExporting] = useState(false);

  const query = new URLSearchParams({ period, page: String(page), page_size: "50" });
  if (period === "monthly") query.set("month", selectedMonth);
  else query.set("date", selectedDate);

  const { data, failed, pending, reload } = useAdminResource<AdminAuditReport>(
    token,
    `/audit?${query}`,
  );

  async function fetchAllOrdersForExport(): Promise<AdminAuditReport | null> {
    const allQuery = new URLSearchParams({ period, include_all_orders: "true" });
    if (period === "monthly") allQuery.set("month", selectedMonth);
    else allQuery.set("date", selectedDate);
    return adminRequest<AdminAuditReport>(token, `/audit?${allQuery}`);
  }

  async function handleExportCsv() {
    setExporting(true);
    try {
      const full = await fetchAllOrdersForExport();
      if (!full) return;
      const slug = period === "monthly" ? selectedMonth : `${period}-${selectedDate}`;
      downloadCsv(
        `twiggy-audit-${slug}.csv`,
        [
          "Order ID",
          "Business Date (IST)",
          "Status",
          "Restaurant",
          "Customer",
          "Delivery Partner",
          "Payment Method",
          "Item Total",
          "Discount",
          "Taxable Food Value",
          "GST Tax",
          "Delivery Fee",
          "Platform Fee",
          "Tip",
          "Grand Total",
          "Commission",
          "Owner Net Payable",
          "Owner Settlement Status",
          "Partner Payout",
        ],
        full.orders.items.map((o) => [
          o.order_id,
          o.business_date,
          o.status,
          o.restaurant_name,
          o.customer_name,
          o.partner_name ?? "",
          o.payment_method,
          o.item_total,
          o.discount_amount,
          o.taxable_food_value,
          o.tax_amount,
          o.delivery_fee,
          o.platform_fee,
          o.tip_amount,
          o.grand_total,
          o.commission_amount,
          o.owner_net_payable,
          o.owner_settlement_status,
          o.partner_payout_amount,
        ]),
      );
    } finally {
      setExporting(false);
    }
  }

  function handlePrint() {
    if (typeof window !== "undefined") window.print();
  }

  return (
    <section className={styles.section} aria-labelledby="audit-heading">
      <div className={`${styles.sectionHeading} ${styles.noPrint}`}>
        <div>
          <h2 id="audit-heading">Audit reports</h2>
          <p>Daily, weekly, and monthly financial reconciliation prepared for auditors with print and CSV export.</p>
        </div>
        <div className={styles.actions}>
          <button type="button" className={styles.secondary} disabled={pending} onClick={reload}>
            <RotateCcwIcon size={15} /> Refresh
          </button>
          <button type="button" className={styles.secondary} disabled={exporting || !data} onClick={() => void handleExportCsv()}>
            <DownloadIcon size={15} /> {exporting ? "Preparing CSV…" : "Export CSV"}
          </button>
          <button type="button" className={styles.primary} disabled={!data} onClick={handlePrint}>
            <PrinterIcon size={15} /> Print audit report
          </button>
        </div>
      </div>

      <div className={`${styles.filters} ${styles.noPrint}`}>
        <div className={styles.segmented} role="tablist" aria-label="Audit period">
          {(["daily", "weekly", "monthly"] as const).map((item) => (
            <button
              key={item}
              type="button"
              role="tab"
              aria-selected={period === item}
              className={period === item ? styles.segmentActive : styles.segmentBtn}
              onClick={() => {
                setPeriod(item);
                setPage(1);
              }}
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
                if (event.target.value) {
                  setSelectedMonth(event.target.value);
                  setPage(1);
                }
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
                if (event.target.value) {
                  setSelectedDate(event.target.value);
                  setPage(1);
                }
              }}
            />
          </label>
        )}
      </div>

      {failed && <RequestError message="Audit report could not be loaded." retry={reload} />}
      {pending && !data && <p className={styles.empty} role="status">Preparing audit report…</p>}

      {data && (
        <div className={styles.printSheet}>
          <header className={styles.printHeader}>
            <div>
              <p className={styles.printEyebrow}>Twiggy · Financial Audit Statement</p>
              <h3>{data.period_label}</h3>
              <p className={styles.printMeta}>
                Period: {data.start_date} to {data.end_date} (IST)
              </p>
            </div>
            <div className={styles.printMetaRight}>
              <div><strong>Generated:</strong> {formatDate(data.generated_at)}</div>
              <div><strong>Prepared by:</strong> {data.prepared_by_name} ({data.prepared_by_email})</div>
              <div><strong>Basis:</strong> Delivered orders (cancelled excluded)</div>
            </div>
          </header>

          <div className={styles.printBlock}>
            <h4>Financial reconciliation summary</h4>
            <div className={styles.tableWrap}>
              <table className={styles.printTable}>
                <thead>
                  <tr>
                    <th scope="col">Line item</th>
                    <th scope="col">Amount (INR)</th>
                    <th scope="col">Notes</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td>Gross Merchandise Value (GMV)</td>
                    <td className={styles.mono}>{inrFormat.format(data.summary.gmv_total)}</td>
                    <td>{data.summary.delivered_orders} delivered orders ({data.summary.cancelled_orders} cancelled excluded)</td>
                  </tr>
                  <tr>
                    <td>Gross food sales</td>
                    <td className={styles.mono}>{inrFormat.format(data.summary.gross_food_sales)}</td>
                    <td>Discounts applied: {inrFormat.format(data.summary.total_discounts)}</td>
                  </tr>
                  <tr>
                    <td>Taxable food value</td>
                    <td className={styles.mono}>{inrFormat.format(data.summary.taxable_food_value)}</td>
                    <td>Subject to Section 9(5) GST (5%)</td>
                  </tr>
                  <tr>
                    <td>GST collected on food orders</td>
                    <td className={styles.mono}>{inrFormat.format(data.summary.gst_collected)}</td>
                    <td>CGST 2.5% + SGST 2.5%</td>
                  </tr>
                  <tr>
                    <td>Payable to hotel / restaurant owners</td>
                    <td className={styles.mono}><strong>{inrFormat.format(data.summary.hotel_owners_total_payable)}</strong></td>
                    <td>Credited: {inrFormat.format(data.summary.hotel_owners_credited)} · Pending: {inrFormat.format(data.summary.hotel_owners_pending)}</td>
                  </tr>
                  <tr>
                    <td>Payable to delivery partners</td>
                    <td className={styles.mono}><strong>{inrFormat.format(data.summary.delivery_partners_total_payable)}</strong></td>
                    <td>Payouts: {inrFormat.format(data.summary.delivery_partner_payouts)} · Tips (0% GST): {inrFormat.format(data.summary.delivery_partner_tips)}</td>
                  </tr>
                  <tr>
                    <td>Platform gross revenue</td>
                    <td className={styles.mono}>{inrFormat.format(data.summary.platform_gross_revenue)}</td>
                    <td>Commission {inrFormat.format(data.summary.restaurant_commission_revenue)} + Platform fee {inrFormat.format(data.summary.platform_fees_collected)} + Delivery fee {inrFormat.format(data.summary.delivery_fees_collected)}</td>
                  </tr>
                  <tr>
                    <td><strong>Platform net revenue (after partner payouts)</strong></td>
                    <td className={styles.mono}><strong>{inrFormat.format(data.summary.platform_net_revenue)}</strong></td>
                    <td>Excludes pass-through tips and GST</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>

          <div className={styles.printBlock}>
            <h4>Daily breakdown ({data.start_date} – {data.end_date})</h4>
            <div className={styles.tableWrap}>
              <table className={styles.printTable}>
                <thead>
                  <tr>
                    <th scope="col">Date (IST)</th>
                    <th scope="col">Delivered</th>
                    <th scope="col">Cancelled</th>
                    <th scope="col">GMV</th>
                    <th scope="col">GST</th>
                    <th scope="col">Owner payable</th>
                    <th scope="col">Partner payable</th>
                    <th scope="col">Platform gross</th>
                  </tr>
                </thead>
                <tbody>
                  {data.timeline.map((row) => (
                    <tr key={row.date}>
                      <td className={styles.mono}>{row.date}</td>
                      <td className={styles.mono}>{row.delivered_orders}</td>
                      <td className={styles.mono}>{row.cancelled_orders}</td>
                      <td className={styles.mono}>{inrFormat.format(row.gmv_total)}</td>
                      <td className={styles.mono}>{inrFormat.format(row.gst_collected)}</td>
                      <td className={styles.mono}>{inrFormat.format(row.hotel_owners_payable)}</td>
                      <td className={styles.mono}>{inrFormat.format(row.delivery_partners_payable)}</td>
                      <td className={styles.mono}>{inrFormat.format(row.platform_gross_revenue)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className={styles.printBlock}>
            <h4>Hotel owner settlement schedule</h4>
            <div className={styles.tableWrap}>
              <table className={styles.printTable}>
                <thead>
                  <tr>
                    <th scope="col">Restaurant</th>
                    <th scope="col">FSSAI</th>
                    <th scope="col">Orders</th>
                    <th scope="col">Gross</th>
                    <th scope="col">Commission</th>
                    <th scope="col">Net payable</th>
                    <th scope="col">Credited</th>
                    <th scope="col">Pending</th>
                  </tr>
                </thead>
                <tbody>
                  {data.restaurant_payouts.length === 0 ? (
                    <tr><td colSpan={8}>No delivered restaurant orders in this period.</td></tr>
                  ) : (
                    data.restaurant_payouts.map((row) => (
                      <tr key={row.restaurant_id}>
                        <td>{row.restaurant_name}</td>
                        <td className={styles.mono}>{row.fssai_license}</td>
                        <td className={styles.mono}>{row.delivered_orders}</td>
                        <td className={styles.mono}>{inrFormat.format(row.gross_food_sales)}</td>
                        <td className={styles.mono}>{inrFormat.format(row.commission_amount)}</td>
                        <td className={styles.mono}>{inrFormat.format(row.net_payable)}</td>
                        <td className={styles.mono}>{inrFormat.format(row.credited_amount)}</td>
                        <td className={styles.mono}>{inrFormat.format(row.pending_amount)}</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>

          <div className={styles.printBlock}>
            <h4>Delivery partner payout schedule</h4>
            <div className={styles.tableWrap}>
              <table className={styles.printTable}>
                <thead>
                  <tr>
                    <th scope="col">Partner</th>
                    <th scope="col">Vehicle</th>
                    <th scope="col">Delivered</th>
                    <th scope="col">Delivery payouts</th>
                    <th scope="col">Tips</th>
                    <th scope="col">Total payable</th>
                  </tr>
                </thead>
                <tbody>
                  {data.delivery_partner_payouts.length === 0 ? (
                    <tr><td colSpan={6}>No delivered partner orders in this period.</td></tr>
                  ) : (
                    data.delivery_partner_payouts.map((row) => (
                      <tr key={row.partner_id}>
                        <td>{row.display_name}</td>
                        <td>{row.vehicle_label}</td>
                        <td className={styles.mono}>{row.delivered_orders}</td>
                        <td className={styles.mono}>{inrFormat.format(row.delivery_payouts)}</td>
                        <td className={styles.mono}>{inrFormat.format(row.tips)}</td>
                        <td className={styles.mono}><strong>{inrFormat.format(row.total_payable)}</strong></td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>

          <div className={styles.printBlock}>
            <h4>Order-by-order audit register</h4>
            <div className={styles.tableWrap}>
              <table className={styles.printTable}>
                <thead>
                  <tr>
                    <th scope="col">Order ID</th>
                    <th scope="col">Date</th>
                    <th scope="col">Status</th>
                    <th scope="col">Restaurant</th>
                    <th scope="col">Partner</th>
                    <th scope="col">Taxable</th>
                    <th scope="col">GST</th>
                    <th scope="col">Grand total</th>
                    <th scope="col">Owner net</th>
                    <th scope="col">Partner pay</th>
                  </tr>
                </thead>
                <tbody>
                  {data.orders.items.length === 0 ? (
                    <tr><td colSpan={10}>No orders in this period.</td></tr>
                  ) : (
                    data.orders.items.map((o) => (
                      <tr key={o.order_id}>
                        <td className={styles.mono}>{o.order_id}</td>
                        <td className={styles.mono}>{o.business_date}</td>
                        <td>{o.status}</td>
                        <td>{o.restaurant_name}</td>
                        <td>{o.partner_name ?? "—"}</td>
                        <td className={styles.mono}>{inrFormat.format(o.taxable_food_value)}</td>
                        <td className={styles.mono}>{inrFormat.format(o.tax_amount)}</td>
                        <td className={styles.mono}>{inrFormat.format(o.grand_total)}</td>
                        <td className={styles.mono}>{inrFormat.format(o.owner_net_payable)}</td>
                        <td className={styles.mono}>{inrFormat.format(o.partner_payout_amount)}</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
            <div className={styles.noPrint}>
              <Pager result={data.orders} pending={pending} onPage={setPage} />
            </div>
          </div>

          <footer className={styles.signOffBox}>
            <div>
              <strong>Prepared by</strong>
              <span className={styles.signLine} />
              <small>{data.prepared_by_name} ({data.prepared_by_email})</small>
            </div>
            <div>
              <strong>Audited / Verified by</strong>
              <span className={styles.signLine} />
              <small>Chartered Accountant / Auditor · Membership No.</small>
            </div>
            <div>
              <strong>Date &amp; Seal</strong>
              <span className={styles.signLine} />
              <small>Place: Bengaluru, Karnataka</small>
            </div>
          </footer>
        </div>
      )}
    </section>
  );
}
