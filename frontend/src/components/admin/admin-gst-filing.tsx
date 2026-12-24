"use client";

import { useState } from "react";
import { DownloadIcon, PrinterIcon, RotateCcwIcon } from "@/components/customer/icons";
import type { AdminGstFilingReport } from "@/types/admin";
import { RequestError, formatDate, useAdminResource } from "./admin-ui";
import styles from "./admin.module.css";

const inrDecFormat = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

const inrWholeFormat = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 0,
});

function currentIstMonth(): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Kolkata",
    year: "numeric",
    month: "2-digit",
  }).formatToParts(new Date());
  const y = parts.find((p) => p.type === "year")?.value ?? "2026";
  const m = parts.find((p) => p.type === "month")?.value ?? "01";
  return `${y}-${m}`;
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

export function AdminGstFiling({ token }: { token: string }) {
  const [month, setMonth] = useState(() => currentIstMonth());
  const [legalName, setLegalName] = useState("Twiggy Food Technologies Pvt. Ltd.");
  const [gstin, setGstin] = useState("");
  const [stateName, setStateName] = useState("Karnataka (29)");

  const { data, failed, pending, reload } = useAdminResource<AdminGstFilingReport>(
    token,
    `/gst-filing?month=${encodeURIComponent(month)}`,
  );

  function handlePrint() {
    if (typeof window !== "undefined") window.print();
  }

  function handleDownloadCsv() {
    if (!data) return;
    downloadCsv(
      `twiggy-gst-filing-${data.month}.csv`,
      [
        "Section / Schedule",
        "SAC / Identifier",
        "Description",
        "Rate %",
        "Orders",
        "Taxable Value (INR)",
        "CGST (INR)",
        "SGST (INR)",
        "IGST (INR)",
        "Total GST (INR)",
      ],
      [
        ...data.hsn_sac_summary.map((line) => [
          "HSN/SAC Summary",
          line.sac_code,
          line.description,
          line.rate_pct,
          line.orders_count,
          line.taxable_value.toFixed(2),
          line.cgst_amount.toFixed(2),
          line.sgst_amount.toFixed(2),
          line.igst_amount.toFixed(2),
          line.total_tax.toFixed(2),
        ]),
        [
          "Exempt Pass-through",
          "TIPS",
          "Delivery partner tips (0% GST)",
          0,
          data.document_summary.delivered_invoices_count,
          data.exempt_tips_total.toFixed(2),
          "0.00",
          "0.00",
          "0.00",
          "0.00",
        ],
        [
          "COMBINED TOTAL",
          "",
          `GST Liability for ${data.period_label}`,
          "",
          data.document_summary.delivered_invoices_count,
          "",
          data.combined_cgst.toFixed(2),
          data.combined_sgst.toFixed(2),
          data.combined_igst.toFixed(2),
          data.combined_total_gst.toFixed(2),
        ],
        ...data.restaurant_schedule.map((r) => [
          "Restaurant 9(5) Schedule",
          r.fssai_license,
          `${r.restaurant_name} (${r.locality})`,
          5,
          r.orders_count,
          r.taxable_value.toFixed(2),
          r.cgst_amount.toFixed(2),
          r.sgst_amount.toFixed(2),
          "0.00",
          r.total_food_gst.toFixed(2),
        ]),
      ],
    );
  }

  return (
    <section className={styles.section} aria-labelledby="gst-heading">
      <div className={`${styles.sectionHeading} ${styles.noPrint}`}>
        <div>
          <h2 id="gst-heading">GST filing worksheet</h2>
          <p>Print-ready GSTR-1 &amp; GSTR-3B (Section 9(5) ECO) filing sheet for your auditor or Chartered Accountant.</p>
        </div>
        <div className={styles.actions}>
          <button type="button" className={styles.secondary} disabled={pending} onClick={reload}>
            <RotateCcwIcon size={15} /> Refresh
          </button>
          <button type="button" className={styles.secondary} disabled={!data} onClick={handleDownloadCsv}>
            <DownloadIcon size={15} /> Download GST CSV
          </button>
          <button type="button" className={styles.primary} disabled={!data} onClick={handlePrint}>
            <PrinterIcon size={15} /> Print GST filing sheet
          </button>
        </div>
      </div>

      <div className={`${styles.filters} ${styles.noPrint}`}>
        <label className={styles.filterField}>
          <span>Return month</span>
          <input
            type="month"
            value={month}
            onChange={(event) => {
              if (event.target.value) setMonth(event.target.value);
            }}
          />
        </label>
        <label className={styles.filterField}>
          <span>Legal name</span>
          <input
            type="text"
            value={legalName}
            maxLength={120}
            onChange={(event) => setLegalName(event.target.value)}
            placeholder="Registered entity name"
          />
        </label>
        <label className={styles.filterField}>
          <span>GSTIN</span>
          <input
            type="text"
            value={gstin}
            maxLength={15}
            onChange={(event) => setGstin(event.target.value.toUpperCase())}
            placeholder="29AAAAA0000A1Z5"
          />
        </label>
        <label className={styles.filterField}>
          <span>State</span>
          <input
            type="text"
            value={stateName}
            maxLength={60}
            onChange={(event) => setStateName(event.target.value)}
            placeholder="Karnataka (29)"
          />
        </label>
      </div>

      {failed && <RequestError message="GST filing report could not be loaded." retry={reload} />}
      {pending && !data && <p className={styles.empty} role="status">Preparing GST filing worksheet…</p>}

      {data && (
        <div className={styles.printSheet}>
          <header className={styles.printHeader}>
            <div>
              <p className={styles.printEyebrow}>GST Return Working Paper · GSTR-1 / GSTR-3B</p>
              <h3>{data.period_label} ({data.month})</h3>
              <p className={styles.printMeta}>
                <strong>{legalName || data.entity.legal_name}</strong> · State: {stateName || `${data.entity.state_name} (${data.entity.state_code})`}
              </p>
              <p className={styles.printMeta}>
                GSTIN: <span className={styles.mono}>{gstin || "________________________ (Enter before filing)"}</span>
              </p>
            </div>
            <div className={styles.printMetaRight}>
              <div><strong>Period:</strong> {data.start_date} to {data.end_date}</div>
              <div><strong>Generated:</strong> {formatDate(data.generated_at)}</div>
              <div><strong>Prepared by:</strong> {data.prepared_by_name}</div>
            </div>
          </header>

          <p className={styles.printNote}>{data.entity.gst_regime_note}</p>

          <div className={styles.printBlock}>
            <h4>1. GSTR-3B Tax Liability Summary</h4>
            <div className={styles.tableWrap}>
              <table className={styles.printTable}>
                <thead>
                  <tr>
                    <th scope="col">Nature of supply</th>
                    <th scope="col">SAC</th>
                    <th scope="col">Rate</th>
                    <th scope="col">Taxable value</th>
                    <th scope="col">CGST</th>
                    <th scope="col">SGST</th>
                    <th scope="col">IGST</th>
                    <th scope="col">Total tax</th>
                  </tr>
                </thead>
                <tbody>
                  {data.hsn_sac_summary.map((line) => (
                    <tr key={line.sac_code}>
                      <td>{line.description}</td>
                      <td className={styles.mono}>{line.sac_code}</td>
                      <td className={styles.mono}>{line.rate_pct}%</td>
                      <td className={styles.mono}>{inrDecFormat.format(line.taxable_value)}</td>
                      <td className={styles.mono}>{inrDecFormat.format(line.cgst_amount)}</td>
                      <td className={styles.mono}>{inrDecFormat.format(line.sgst_amount)}</td>
                      <td className={styles.mono}>{inrDecFormat.format(line.igst_amount)}</td>
                      <td className={styles.mono}>{inrDecFormat.format(line.total_tax)}</td>
                    </tr>
                  ))}
                  <tr>
                    <td>Delivery partner tips (non-taxable pass-through)</td>
                    <td className={styles.mono}>—</td>
                    <td className={styles.mono}>0%</td>
                    <td className={styles.mono}>{inrDecFormat.format(data.exempt_tips_total)}</td>
                    <td className={styles.mono}>₹0.00</td>
                    <td className={styles.mono}>₹0.00</td>
                    <td className={styles.mono}>₹0.00</td>
                    <td className={styles.mono}>₹0.00</td>
                  </tr>
                </tbody>
                <tfoot>
                  <tr>
                    <th colSpan={4} scope="row">Combined GST liability (CGST + SGST + IGST)</th>
                    <th className={styles.mono}>{inrDecFormat.format(data.combined_cgst)}</th>
                    <th className={styles.mono}>{inrDecFormat.format(data.combined_sgst)}</th>
                    <th className={styles.mono}>{inrDecFormat.format(data.combined_igst)}</th>
                    <th className={styles.mono}>{inrDecFormat.format(data.combined_total_gst)}</th>
                  </tr>
                </tfoot>
              </table>
            </div>
          </div>

          <div className={styles.printBlock}>
            <h4>2. HSN / SAC Summary (GSTR-1 Table 12)</h4>
            <div className={styles.tableWrap}>
              <table className={styles.printTable}>
                <thead>
                  <tr>
                    <th scope="col">SAC Code</th>
                    <th scope="col">Description</th>
                    <th scope="col">Orders</th>
                    <th scope="col">Rate</th>
                    <th scope="col">Taxable Value</th>
                    <th scope="col">Total GST</th>
                  </tr>
                </thead>
                <tbody>
                  {data.hsn_sac_summary.map((line) => (
                    <tr key={`hsn-${line.sac_code}`}>
                      <td className={styles.mono}><strong>{line.sac_code}</strong></td>
                      <td>{line.description}</td>
                      <td className={styles.mono}>{line.orders_count}</td>
                      <td className={styles.mono}>{line.rate_pct}%</td>
                      <td className={styles.mono}>{inrDecFormat.format(line.taxable_value)}</td>
                      <td className={styles.mono}>{inrDecFormat.format(line.total_tax)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className={styles.printBlock}>
            <h4>3. Restaurant-wise Supply Schedule (ECO Section 9(5))</h4>
            <div className={styles.tableWrap}>
              <table className={styles.printTable}>
                <thead>
                  <tr>
                    <th scope="col">Restaurant</th>
                    <th scope="col">FSSAI</th>
                    <th scope="col">Orders</th>
                    <th scope="col">Taxable value</th>
                    <th scope="col">CGST (2.5%)</th>
                    <th scope="col">SGST (2.5%)</th>
                    <th scope="col">Food GST</th>
                    <th scope="col">Commission</th>
                    <th scope="col">Net to owner</th>
                  </tr>
                </thead>
                <tbody>
                  {data.restaurant_schedule.length === 0 ? (
                    <tr><td colSpan={9}>No taxable supplies recorded for {data.period_label}.</td></tr>
                  ) : (
                    data.restaurant_schedule.map((r) => (
                      <tr key={r.restaurant_id}>
                        <td>
                          <strong>{r.restaurant_name}</strong>
                          <span className={styles.secondaryLine}>{r.locality}</span>
                        </td>
                        <td className={styles.mono}>{r.fssai_license}</td>
                        <td className={styles.mono}>{r.orders_count}</td>
                        <td className={styles.mono}>{inrWholeFormat.format(r.taxable_value)}</td>
                        <td className={styles.mono}>{inrDecFormat.format(r.cgst_amount)}</td>
                        <td className={styles.mono}>{inrDecFormat.format(r.sgst_amount)}</td>
                        <td className={styles.mono}>{inrDecFormat.format(r.total_food_gst)}</td>
                        <td className={styles.mono}>{inrWholeFormat.format(r.commission_amount)}</td>
                        <td className={styles.mono}>{inrWholeFormat.format(r.net_payable_to_owner)}</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>

          <div className={styles.printBlock}>
            <h4>4. Daily GST Register</h4>
            <div className={styles.tableWrap}>
              <table className={styles.printTable}>
                <thead>
                  <tr>
                    <th scope="col">Date (IST)</th>
                    <th scope="col">Orders</th>
                    <th scope="col">Taxable value</th>
                    <th scope="col">CGST</th>
                    <th scope="col">SGST</th>
                    <th scope="col">Food GST</th>
                    <th scope="col">Grand total</th>
                  </tr>
                </thead>
                <tbody>
                  {data.daily_register.length === 0 ? (
                    <tr><td colSpan={7}>No delivered invoices in this month.</td></tr>
                  ) : (
                    data.daily_register.map((row) => (
                      <tr key={row.date}>
                        <td className={styles.mono}>{row.date}</td>
                        <td className={styles.mono}>{row.orders_count}</td>
                        <td className={styles.mono}>{inrWholeFormat.format(row.taxable_value)}</td>
                        <td className={styles.mono}>{inrDecFormat.format(row.cgst_amount)}</td>
                        <td className={styles.mono}>{inrDecFormat.format(row.sgst_amount)}</td>
                        <td className={styles.mono}>{inrDecFormat.format(row.total_food_gst)}</td>
                        <td className={styles.mono}>{inrWholeFormat.format(row.grand_total)}</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>

          <div className={styles.printBlock}>
            <h4>5. Document Summary &amp; Section 52 TCS Note</h4>
            <div className={styles.tableWrap}>
              <table className={styles.printTable}>
                <tbody>
                  <tr>
                    <td><strong>Invoice Prefix</strong></td>
                    <td className={styles.mono}>{data.document_summary.invoice_prefix}</td>
                    <td><strong>First Invoice ID</strong></td>
                    <td className={styles.mono}>{data.document_summary.first_invoice_id ?? "—"}</td>
                  </tr>
                  <tr>
                    <td><strong>Delivered Tax Invoices</strong></td>
                    <td className={styles.mono}>{data.document_summary.delivered_invoices_count}</td>
                    <td><strong>Last Invoice ID</strong></td>
                    <td className={styles.mono}>{data.document_summary.last_invoice_id ?? "—"}</td>
                  </tr>
                  <tr>
                    <td><strong>Cancelled Orders (Excluded)</strong></td>
                    <td className={styles.mono}>{data.document_summary.cancelled_orders_count}</td>
                    <td><strong>Filing Period</strong></td>
                    <td className={styles.mono}>{data.month}</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <p className={styles.printNote}>{data.tcs_note}</p>
          </div>

          <footer className={styles.signOffBox}>
            <div>
              <strong>Prepared by</strong>
              <span className={styles.signLine} />
              <small>{data.prepared_by_name} ({data.prepared_by_email})</small>
            </div>
            <div>
              <strong>Verified by (CA / Auditor)</strong>
              <span className={styles.signLine} />
              <small>Membership No. ______________________</small>
            </div>
            <div>
              <strong>Date, Signature &amp; Seal</strong>
              <span className={styles.signLine} />
              <small>For {legalName || data.entity.legal_name}</small>
            </div>
          </footer>
        </div>
      )}
    </section>
  );
}
