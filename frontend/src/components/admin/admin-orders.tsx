"use client";

import { useState, type FormEvent } from "react";
import {
  ArrowLeftIcon,
  DownloadIcon,
  PrinterIcon,
  RotateCcwIcon,
  SearchIcon,
  StarIcon,
} from "@/components/customer/icons";
import { ApiError } from "@/lib/api";
import type {
  AdminOrderDetail,
  AdminOrderInvoiceStatus,
  AdminOrderPaymentStatus,
  AdminOrderStatus,
  AdminOrderSummary,
  AdminOrdersListResponse,
} from "@/types/admin";
import {
  AdminDialog,
  Badge,
  Pager,
  RequestError,
  adminMutation,
  adminRequest,
  formatCount,
  formatDate,
  formatLabel,
  useAdminResource,
} from "./admin-ui";
import styles from "./admin.module.css";

const STATUS_OPTIONS = [
  ["", "All statuses"],
  ["ACTIVE", "Active only"],
  ["CONFIRMED", "Confirmed"],
  ["PREPARING", "Preparing"],
  ["PACKED", "Packed"],
  ["ORDER_READY", "Order ready"],
  ["PICKED_UP", "Picked up"],
  ["ON_THE_WAY", "On the way"],
  ["DELIVERED", "Delivered"],
  ["CANCELLED", "Cancelled"],
] as const;

const PAYMENT_OPTIONS = [
  ["", "All methods"],
  ["UPI", "UPI"],
  ["CARD", "Card"],
  ["COD", "Cash on Delivery"],
] as const;

const ACTIVE_STATUS_SET = new Set<AdminOrderStatus>([
  "CONFIRMED",
  "PREPARING",
  "PACKED",
  "ORDER_READY",
  "PICKED_UP",
  "ON_THE_WAY",
]);

const inr = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 0,
});

const inrDecimal = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

function formatDuration(mins: number | null | undefined): string {
  if (mins === null || mins === undefined) return "—";
  if (mins < 60) return `${mins} min`;
  const h = Math.floor(mins / 60);
  const m = mins % 60;
  return m ? `${h}h ${m}m` : `${h}h`;
}

function statusTone(status: AdminOrderStatus) {
  if (status === "DELIVERED") return "brand" as const;
  if (status === "CANCELLED") return "danger" as const;
  if (status === "PICKED_UP" || status === "ON_THE_WAY" || status === "ORDER_READY") return "accent" as const;
  return "neutral" as const;
}

function invoiceTone(status: AdminOrderInvoiceStatus) {
  if (status === "TAX_INVOICE_ISSUED") return "brand" as const;
  if (status === "VOID") return "danger" as const;
  return "neutral" as const;
}

function paymentTone(status: AdminOrderPaymentStatus) {
  if (status === "PAID" || status === "COLLECTED_ON_DELIVERY") return "brand" as const;
  if (status === "VOID") return "danger" as const;
  return "accent" as const;
}

function csvCell(value: unknown): string {
  const raw = value === null || value === undefined ? "" : String(value);
  const safe = /^[=+\-@\t\r]/.test(raw) ? `'${raw}` : raw;
  return `"${safe.replaceAll('"', '""')}"`;
}

function downloadOrdersCsv(items: AdminOrderSummary[]) {
  const headers = [
    "Order ID",
    "Invoice #",
    "Invoice Status",
    "Invoice Generated At",
    "Order Status",
    "Customer Name",
    "Customer Email",
    "Customer Phone",
    "Restaurant",
    "Handler",
    "Handler Role",
    "Delivery Partner",
    "Vehicle",
    "Items",
    "Prep (min)",
    "Delivery (min)",
    "Total Time (min)",
    "Estimated (min)",
    "Item Total",
    "Discount",
    "Tax (GST)",
    "Delivery Fee",
    "Platform Fee",
    "Tip",
    "Grand Total",
    "Payment Method",
    "Payment Status",
    "Transaction ID",
    "Settlement Status",
    "Placed At",
    "Delivered At",
  ];
  const rows = items.map((o) =>
    [
      o.order_id,
      o.invoice_number,
      o.invoice_status,
      o.invoice_generated_at ?? "",
      o.status,
      o.customer_name,
      o.customer_email,
      o.customer_phone,
      o.restaurant_name,
      o.handler_name ?? "",
      o.handler_role ?? "",
      o.delivery_partner_name ?? "",
      o.delivery_partner_vehicle ?? "",
      o.item_count,
      o.prep_duration_mins ?? "",
      o.delivery_duration_mins ?? "",
      o.total_duration_mins ?? o.elapsed_mins ?? "",
      o.estimated_delivery_mins,
      o.item_total,
      o.discount_amount,
      o.tax_amount,
      o.delivery_fee,
      o.platform_fee,
      o.tip_amount,
      o.grand_total,
      o.payment_method,
      o.payment_status,
      o.transaction_id,
      o.settlement_status,
      o.placed_at,
      o.delivered_at ?? "",
    ]
      .map(csvCell)
      .join(","),
  );
  const csv = `\uFEFF${headers.map(csvCell).join(",")}\r\n${rows.join("\r\n")}`;
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `twiggy-orders-${new Date().toISOString().slice(0, 10)}.csv`;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}

function CancelOrderDialog({
  token,
  orderId,
  onClose,
  onCancelled,
}: {
  token: string;
  orderId: string;
  onClose: () => void;
  onCancelled: () => void;
}) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await adminMutation<AdminOrderDetail>(
        token,
        `/orders/${encodeURIComponent(orderId)}/cancel`,
        "POST",
        { reason: reason.trim() },
      );
      onCancelled();
    } catch (err) {
      setError(
        err instanceof ApiError && err.message
          ? err.message
          : "Order could not be cancelled. Please try again.",
      );
      setBusy(false);
    }
  }

  return (
    <AdminDialog title={`Cancel order ${orderId}`} onClose={onClose} busy={busy}>
      <form className={styles.form} onSubmit={(event) => void submit(event)}>
        <p className={styles.muted}>
          This voids the invoice and payment reference, restores reserved kitchen stock,
          deactivates the pickup QR key, and frees the delivery partner if idle.
        </p>
        <label>
          Cancellation reason (optional)
          <textarea
            rows={3}
            maxLength={300}
            value={reason}
            placeholder="e.g., Customer unreachable or duplicate order"
            onChange={(event) => setReason(event.target.value)}
            disabled={busy}
          />
        </label>
        {error && <p className={styles.error} role="alert">{error}</p>}
        <div className={styles.dialogActions}>
          <button type="button" className={styles.secondary} disabled={busy} onClick={onClose}>
            Keep order
          </button>
          <button type="submit" className={styles.destructive} disabled={busy}>
            {busy ? "Cancelling…" : "Cancel order"}
          </button>
        </div>
      </form>
    </AdminDialog>
  );
}

function formatAddress(addr: Record<string, unknown>): string {
  const parts = [addr.line1, addr.landmark, addr.area, addr.city, addr.pincode]
    .map((v) => (typeof v === "string" || typeof v === "number" ? String(v).trim() : ""))
    .filter(Boolean);
  return parts.length ? parts.join(", ") : "—";
}

function AdminOrderDetailView({
  token,
  orderId,
  onBack,
  onOrderChanged,
}: {
  token: string;
  orderId: string;
  onBack: () => void;
  onOrderChanged: () => void;
}) {
  const { data, failed, pending, reload } = useAdminResource<AdminOrderDetail>(
    token,
    `/orders/${encodeURIComponent(orderId)}`,
  );
  const [cancelOpen, setCancelOpen] = useState(false);

  const canCancel = Boolean(data && ACTIVE_STATUS_SET.has(data.status));

  return (
    <section className={styles.section} aria-labelledby="order-detail-heading">
      <div className={`${styles.breadcrumbBar} ${styles.noPrint}`}>
        <button type="button" className={styles.secondary} onClick={onBack}>
          <ArrowLeftIcon size={15} /> Back to orders
        </button>
        <div className={styles.actions}>
          <button type="button" className={styles.secondary} disabled={pending} onClick={reload}>
            <RotateCcwIcon size={15} /> Refresh
          </button>
          <button
            type="button"
            className={styles.secondary}
            disabled={!data}
            onClick={() => window.print()}
          >
            <PrinterIcon size={15} /> Print invoice
          </button>
          {canCancel && (
            <button
              type="button"
              className={styles.destructive}
              onClick={() => setCancelOpen(true)}
            >
              Cancel order
            </button>
          )}
        </div>
      </div>

      {failed && (
        <RequestError message="Order details could not be loaded." retry={reload} />
      )}
      {pending && !data && (
        <p className={styles.empty} role="status">Loading order details…</p>
      )}

      {data && (
        <div className={styles.printSheet}>
          <header className={styles.printHeader}>
            <div>
              <p className={styles.printEyebrow}>Twiggy · Order & Tax Invoice</p>
              <h2 id="order-detail-heading">{data.order_id}</h2>
              <p className={styles.muted}>
                Invoice: <span className={styles.monoCode}>{data.invoice_number}</span>
                {data.invoice_generated_at ? ` · Issued ${formatDate(data.invoice_generated_at)}` : ""}
              </p>
            </div>
            <div className={styles.badgeGroup}>
              <Badge tone={statusTone(data.status)}>{formatLabel(data.status)}</Badge>
              <Badge tone={invoiceTone(data.invoice_status)}>
                {formatLabel(data.invoice_status)}
              </Badge>
              <Badge tone={paymentTone(data.payment.payment_status)}>
                {data.payment.payment_method} · {formatLabel(data.payment.payment_status)}
              </Badge>
            </div>
          </header>

          <div className={styles.kpiGrid}>
            <article className={styles.kpiCard}>
              <span>Grand total</span>
              <strong>{inr.format(data.bill.grand_total)}</strong>
              <small>
                {data.items.reduce((sum, item) => sum + item.quantity, 0)} item(s) · {data.payment.payment_method}
              </small>
            </article>
            <article className={styles.kpiCard}>
              <span>Transaction ID</span>
              <strong className={styles.monoCode}>{data.payment.transaction_id}</strong>
              <small>{formatLabel(data.payment.payment_status)}</small>
            </article>
            <article className={styles.kpiCard}>
              <span>{data.status === "DELIVERED" ? "Time taken" : "Elapsed time"}</span>
              <strong>
                {formatDuration(
                  data.status === "DELIVERED"
                    ? data.timing.total_duration_mins
                    : data.timing.elapsed_mins,
                )}
              </strong>
              <small>
                Est. {data.timing.estimated_delivery_mins} min
                {data.timing.sla_met === true
                  ? " · On time"
                  : data.timing.sla_met === false
                    ? " · Delayed"
                    : ""}
              </small>
            </article>
            <article className={styles.kpiCard}>
              <span>Settlement</span>
              <strong>{inr.format(data.payment.owner_net_payable)}</strong>
              <small>
                Owner: {formatLabel(data.payment.owner_settlement_status)}
                {data.delivery_partner
                  ? ` · Partner: ${inr.format(data.payment.partner_total_payable)}`
                  : ""}
              </small>
            </article>
          </div>

          <div className={styles.orderMetaGrid}>
            <article className={styles.card}>
              <h3>Customer</h3>
              <dl className={styles.detailList}>
                <div><dt>Name</dt><dd>{data.customer.full_name}</dd></div>
                <div><dt>Email</dt><dd>{data.customer.email || "—"}</dd></div>
                <div><dt>Phone</dt><dd>{data.customer.phone || "—"}</dd></div>
                <div><dt>Delivery address</dt><dd>{formatAddress(data.customer.address)}</dd></div>
                {data.cooking_instructions && (
                  <div><dt>Instructions</dt><dd>{data.cooking_instructions}</dd></div>
                )}
                <div><dt>Cutlery</dt><dd>{data.opt_out_cutlery ? "Opted out" : "Include cutlery"}</dd></div>
              </dl>
            </article>

            <article className={styles.card}>
              <h3>Restaurant</h3>
              <dl className={styles.detailList}>
                <div><dt>Name</dt><dd>{data.restaurant.name}</dd></div>
                <div><dt>Locality</dt><dd>{data.restaurant.locality || "—"}</dd></div>
                <div><dt>FSSAI License</dt><dd className={styles.monoCode}>{data.restaurant.fssai_license || "—"}</dd></div>
                <div><dt>Commission rate</dt><dd>{data.restaurant.commission_rate_pct}%</dd></div>
                <div><dt>Kitchen prep SLA</dt><dd>{data.restaurant.prep_sla_mins} min</dd></div>
                <div><dt>Stock state</dt><dd>{formatLabel(data.stock_state)}</dd></div>
              </dl>
            </article>

            <article className={styles.card}>
              <h3>Package handler</h3>
              {data.handler ? (
                <dl className={styles.detailList}>
                  <div><dt>Name</dt><dd>{data.handler.full_name}</dd></div>
                  <div><dt>Role</dt><dd><Badge tone={data.handler.membership_role === "OWNER" ? "brand" : "neutral"}>{formatLabel(data.handler.membership_role)}</Badge></dd></div>
                  <div><dt>Station</dt><dd>{data.handler.station_label || "General Kitchen"}</dd></div>
                  <div><dt>Email</dt><dd>{data.handler.email || "—"}</dd></div>
                  <div><dt>Phone</dt><dd>{data.handler.phone || "—"}</dd></div>
                  <div><dt>Packing label</dt><dd>{data.label_pasted ? "Pasted" : data.pickup_qr_active ? "QR generated" : "—"}</dd></div>
                </dl>
              ) : (
                <p className={styles.muted}>Not yet processed by a kitchen handler.</p>
              )}
            </article>

            <article className={styles.card}>
              <h3>Delivery partner</h3>
              {data.delivery_partner ? (
                <dl className={styles.detailList}>
                  <div><dt>Name</dt><dd>{data.delivery_partner.display_name}</dd></div>
                  <div><dt>Vehicle</dt><dd>{data.delivery_partner.vehicle_label || "—"}</dd></div>
                  <div>
                    <dt>Rating</dt>
                    <dd>
                      {data.delivery_partner.rating.toFixed(1)} ({data.delivery_partner.rating_count} ratings)
                    </dd>
                  </div>
                  <div><dt>Email</dt><dd>{data.delivery_partner.email || "—"}</dd></div>
                  <div><dt>Phone</dt><dd>{data.delivery_partner.phone || "—"}</dd></div>
                  <div><dt>Dispatch</dt><dd>{formatLabel(data.dispatch_status)}</dd></div>
                  <div>
                    <dt>Payout + tip</dt>
                    <dd>
                      {inr.format(data.payment.partner_payout_amount)} + {inr.format(data.payment.partner_tip_amount)} tip = <strong>{inr.format(data.payment.partner_total_payable)}</strong>
                    </dd>
                  </div>
                </dl>
              ) : (
                <p className={styles.muted}>
                  Awaiting delivery partner assignment
                  {data.waitlist_reason ? ` (${formatLabel(data.waitlist_reason)})` : ""}.
                </p>
              )}
            </article>
          </div>

          <article className={`${styles.card} ${styles.printBlock}`}>
            <h3>Time taken & lifecycle timeline</h3>
            <div className={styles.timingGrid}>
              <div><span>Prep time</span><strong>{formatDuration(data.timing.prep_duration_mins)}</strong></div>
              <div><span>Pickup wait</span><strong>{formatDuration(data.timing.pickup_wait_mins)}</strong></div>
              <div><span>Transit time</span><strong>{formatDuration(data.timing.delivery_duration_mins)}</strong></div>
              <div>
                <span>Total duration</span>
                <strong>{formatDuration(data.timing.total_duration_mins ?? data.timing.elapsed_mins)}</strong>
              </div>
            </div>
            <div className={styles.timelineRow}>
              <div><span>Placed</span><strong>{formatDate(data.timing.placed_at)}</strong></div>
              <div><span>Assigned</span><strong>{data.timing.assigned_at ? formatDate(data.timing.assigned_at) : "—"}</strong></div>
              <div><span>Packed</span><strong>{data.timing.packed_at ? formatDate(data.timing.packed_at) : "—"}</strong></div>
              <div><span>Order ready</span><strong>{data.timing.ready_at ? formatDate(data.timing.ready_at) : "—"}</strong></div>
              <div><span>Picked up</span><strong>{data.timing.picked_up_at ? formatDate(data.timing.picked_up_at) : "—"}</strong></div>
              <div><span>Delivered</span><strong>{data.timing.delivered_at ? formatDate(data.timing.delivered_at) : "—"}</strong></div>
            </div>
            {data.status === "CANCELLED" && data.waitlist_reason && (
              <p className={styles.notice}>Cancellation note: {data.waitlist_reason}</p>
            )}
          </article>

          <article className={`${styles.card} ${styles.printBlock}`}>
            <h3>Invoice & bill breakdown</h3>
            <div className={styles.tableWrap}>
              <table className={styles.printTable}>
                <thead>
                  <tr>
                    <th scope="col">Dish</th>
                    <th scope="col">Type</th>
                    <th scope="col">Qty</th>
                    <th scope="col">Unit price</th>
                    <th scope="col">Amount</th>
                  </tr>
                </thead>
                <tbody>
                  {data.items.map((item, idx) => (
                    <tr key={`${item.menu_item_id || item.name}-${idx}`}>
                      <td>
                        <strong>{item.name}</strong>
                        {item.allergen_note && (
                          <div className={styles.muted}>Allergen note: {item.allergen_note}</div>
                        )}
                      </td>
                      <td>{item.is_veg ? "Veg" : "Non-veg"}</td>
                      <td>{item.quantity}</td>
                      <td>{inr.format(item.unit_price)}</td>
                      <td>{inr.format(item.line_total)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <dl className={styles.billSummary}>
              <div><dt>Item total</dt><dd>{inr.format(data.bill.item_total)}</dd></div>
              {data.bill.discount_amount > 0 && (
                <div>
                  <dt>Discount{data.bill.coupon_code ? ` (${data.bill.coupon_code})` : ""}</dt>
                  <dd>−{inr.format(data.bill.discount_amount)}</dd>
                </div>
              )}
              <div><dt>Taxable food value</dt><dd>{inr.format(data.bill.taxable_food_value)}</dd></div>
              <div><dt>CGST (2.5%)</dt><dd>{inrDecimal.format(data.bill.cgst_amount)}</dd></div>
              <div><dt>SGST (2.5%)</dt><dd>{inrDecimal.format(data.bill.sgst_amount)}</dd></div>
              <div><dt>Total GST</dt><dd>{inr.format(data.bill.tax_amount)}</dd></div>
              <div><dt>Delivery fee</dt><dd>{inr.format(data.bill.delivery_fee)}</dd></div>
              <div><dt>Platform fee</dt><dd>{inr.format(data.bill.platform_fee)}</dd></div>
              <div><dt>Delivery tip (exempt)</dt><dd>{inr.format(data.bill.tip_amount)}</dd></div>
              <div className={styles.billGrandTotal}>
                <dt>Grand total</dt>
                <dd>{inr.format(data.bill.grand_total)}</dd>
              </div>
            </dl>

            <div className={styles.reconciliationStrip}>
              <div>
                <span>Payment</span>
                <strong>
                  {data.payment.payment_method} · <span className={styles.monoCode}>{data.payment.transaction_id}</span>
                </strong>
                <small>{data.payment.payment_reference_note}</small>
              </div>
              <div>
                <span>Restaurant commission ({data.payment.commission_rate_pct}%)</span>
                <strong>{inr.format(data.payment.commission_amount)}</strong>
                <small>
                  Owner net: {inr.format(data.payment.owner_net_payable)} ({formatLabel(data.payment.owner_settlement_status)})
                  {data.payment.settlement_batch_id ? ` · Batch ${data.payment.settlement_batch_id}` : ""}
                </small>
              </div>
            </div>
          </article>

          {(data.review || data.complaints.length > 0) && (
            <div className={`${styles.orderMetaGrid} ${styles.noPrint}`}>
              {data.review && (
                <article className={styles.card}>
                  <h3>Customer review</h3>
                  <div className={styles.badgeGroup}>
                    <Badge tone="brand">
                      <StarIcon size={12} /> {data.review.rating}/5
                    </Badge>
                    {data.review.dish_highlight && <Badge>{data.review.dish_highlight}</Badge>}
                  </div>
                  <p>{data.review.comment || "No written comment."}</p>
                  <p className={styles.muted}>{formatDate(data.review.created_at)}</p>
                </article>
              )}
              {data.complaints.length > 0 && (
                <article className={styles.card}>
                  <h3>Linked support tickets</h3>
                  <ul className={styles.detailTicketList}>
                    {data.complaints.map((ticket) => (
                      <li key={ticket.ticket_id}>
                        <div>
                          <strong className={styles.monoCode}>{ticket.ticket_id}</strong>{" "}
                          <span>{ticket.subject || formatLabel(ticket.issue_category)}</span>
                        </div>
                        <Badge tone={ticket.status === "RESOLVED" ? "brand" : "accent"}>
                          {formatLabel(ticket.status)}
                        </Badge>
                      </li>
                    ))}
                  </ul>
                </article>
              )}
            </div>
          )}
        </div>
      )}

      {cancelOpen && data && (
        <CancelOrderDialog
          token={token}
          orderId={data.order_id}
          onClose={() => setCancelOpen(false)}
          onCancelled={() => {
            setCancelOpen(false);
            reload();
            onOrderChanged();
          }}
        />
      )}
    </section>
  );
}

export function AdminOrders({ token }: { token: string }) {
  const [selectedOrderId, setSelectedOrderId] = useState<string | null>(null);
  const [searchInput, setSearchInput] = useState("");
  const [query, setQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [paymentMethod, setPaymentMethod] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [page, setPage] = useState(1);
  const [exporting, setExporting] = useState(false);

  const params = new URLSearchParams({ page: String(page), page_size: "20" });
  if (query) params.set("q", query);
  if (statusFilter) params.set("status", statusFilter);
  if (paymentMethod) params.set("payment_method", paymentMethod);
  if (dateFrom) params.set("date_from", dateFrom);
  if (dateTo) params.set("date_to", dateTo);

  const { data, failed, pending, reload } = useAdminResource<AdminOrdersListResponse>(
    token,
    `/orders?${params}`,
  );

  function submitSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setQuery(searchInput.trim());
    setPage(1);
  }

  async function exportAllFiltered() {
    setExporting(true);
    try {
      const exportParams = new URLSearchParams({ page: "1", page_size: "100" });
      if (query) exportParams.set("q", query);
      if (statusFilter) exportParams.set("status", statusFilter);
      if (paymentMethod) exportParams.set("payment_method", paymentMethod);
      if (dateFrom) exportParams.set("date_from", dateFrom);
      if (dateTo) exportParams.set("date_to", dateTo);
      const firstPage = await adminRequest<AdminOrdersListResponse>(token, `/orders?${exportParams}`);
      const collected = [...firstPage.orders.items];
      const totalPages = Math.ceil(firstPage.orders.total / firstPage.orders.page_size);
      for (let p = 2; p <= totalPages; p += 1) {
        exportParams.set("page", String(p));
        const nextPage = await adminRequest<AdminOrdersListResponse>(token, `/orders?${exportParams}`);
        collected.push(...nextPage.orders.items);
      }
      downloadOrdersCsv(collected);
    } finally {
      setExporting(false);
    }
  }

  if (selectedOrderId) {
    return (
      <AdminOrderDetailView
        token={token}
        orderId={selectedOrderId}
        onBack={() => setSelectedOrderId(null)}
        onOrderChanged={reload}
      />
    );
  }

  return (
    <section className={styles.section} aria-labelledby="orders-heading">
      <div className={styles.sectionHeading}>
        <div>
          <h2 id="orders-heading">Orders</h2>
          <p>Oversee every order, kitchen handler, delivery partner, invoice, timing, and payment transaction.</p>
        </div>
        <div className={styles.actions}>
          <button
            type="button"
            className={styles.secondary}
            disabled={exporting || !data || data.orders.total === 0}
            onClick={() => void exportAllFiltered()}
          >
            <DownloadIcon size={15} /> {exporting ? "Exporting…" : "Export CSV"}
          </button>
          <button type="button" className={styles.secondary} disabled={pending} onClick={reload}>
            <RotateCcwIcon size={15} /> Refresh
          </button>
        </div>
      </div>

      {data && (
        <div className={styles.kpiGrid}>
          <article className={styles.kpiCard}>
            <span>Total orders</span>
            <strong>{formatCount(data.summary.total_orders)}</strong>
            <small>{formatCount(data.summary.delivered_orders)} delivered · {formatCount(data.summary.cancelled_orders)} cancelled</small>
          </article>
          <article className={styles.kpiCard}>
            <span>Active orders</span>
            <strong>{formatCount(data.summary.active_orders)}</strong>
            <small>In kitchen or transit</small>
          </article>
          <article className={styles.kpiCard}>
            <span>Delivered GMV</span>
            <strong>{inr.format(data.summary.delivered_gmv)}</strong>
            <small>Excluding cancelled orders</small>
          </article>
          <article className={styles.kpiCard}>
            <span>Avg delivery time</span>
            <strong>
              {data.summary.avg_delivery_mins !== null
                ? `${data.summary.avg_delivery_mins} min`
                : "—"}
            </strong>
            <small>Placed to delivered</small>
          </article>
        </div>
      )}

      <form className={styles.filters} onSubmit={submitSearch}>
        <label className={styles.searchField}>
          <span className="sr-only">Search orders</span>
          <SearchIcon size={17} />
          <input
            type="search"
            value={searchInput}
            maxLength={120}
            placeholder="Order ID, invoice, txn ID, customer, restaurant, handler, partner…"
            onChange={(event) => setSearchInput(event.target.value)}
          />
        </label>
        <button type="submit" className={styles.secondary}>Search</button>
        <label className={styles.filterField}>
          <span>Status</span>
          <select
            value={statusFilter}
            onChange={(event) => {
              setStatusFilter(event.target.value);
              setPage(1);
            }}
          >
            {STATUS_OPTIONS.map(([val, label]) => (
              <option key={val} value={val}>{label}</option>
            ))}
          </select>
        </label>
        <label className={styles.filterField}>
          <span>Payment</span>
          <select
            value={paymentMethod}
            onChange={(event) => {
              setPaymentMethod(event.target.value);
              setPage(1);
            }}
          >
            {PAYMENT_OPTIONS.map(([val, label]) => (
              <option key={val} value={val}>{label}</option>
            ))}
          </select>
        </label>
        <label className={styles.filterField}>
          <span>From</span>
          <input
            type="date"
            value={dateFrom}
            onChange={(event) => {
              setDateFrom(event.target.value);
              setPage(1);
            }}
          />
        </label>
        <label className={styles.filterField}>
          <span>To</span>
          <input
            type="date"
            value={dateTo}
            onChange={(event) => {
              setDateTo(event.target.value);
              setPage(1);
            }}
          />
        </label>
      </form>

      {failed && <RequestError message="Orders could not be loaded." retry={reload} />}
      {pending && !data && <p className={styles.empty} role="status">Loading orders…</p>}

      {data && (
        <div className={styles.tableWrap} aria-busy={pending}>
          {data.orders.items.length === 0 ? (
            <p className={styles.empty}>No orders match your filters.</p>
          ) : (
            <table className={`${styles.table} ${styles.responsiveTable}`}>
              <thead>
                <tr>
                  <th scope="col">Order & Invoice</th>
                  <th scope="col">Customer</th>
                  <th scope="col">Restaurant & Handler</th>
                  <th scope="col">Delivery Partner</th>
                  <th scope="col">Time Taken</th>
                  <th scope="col">Bill & Payment</th>
                  <th scope="col">Status</th>
                  <th scope="col">Actions</th>
                </tr>
              </thead>
              <tbody>
                {data.orders.items.map((order) => (
                  <tr key={order.order_id}>
                    <th scope="row">
                      <div className={styles.monoCode}>{order.order_id}</div>
                      <div className={styles.muted}>{order.invoice_number}</div>
                      <div className={styles.badgeGroup}>
                        <Badge tone={invoiceTone(order.invoice_status)}>
                          {order.invoice_status === "TAX_INVOICE_ISSUED"
                            ? "Invoice issued"
                            : formatLabel(order.invoice_status)}
                        </Badge>
                      </div>
                    </th>
                    <td data-label="Customer">
                      <div><strong>{order.customer_name}</strong></div>
                      <div className={styles.muted}>{order.customer_email || order.customer_phone || "—"}</div>
                    </td>
                    <td data-label="Restaurant & Handler">
                      <div><strong>{order.restaurant_name}</strong></div>
                      <div className={styles.muted}>
                        {order.handler_name
                          ? `${order.handler_name}${order.handler_role ? ` (${formatLabel(order.handler_role)})` : ""}`
                          : "Unassigned handler"}
                      </div>
                    </td>
                    <td data-label="Delivery Partner">
                      {order.delivery_partner_name ? (
                        <div>
                          <div><strong>{order.delivery_partner_name}</strong></div>
                          <div className={styles.muted}>{order.delivery_partner_vehicle || "—"}</div>
                        </div>
                      ) : (
                        <span className={styles.muted}>Unassigned</span>
                      )}
                    </td>
                    <td data-label="Time Taken">
                      <div>
                        <strong>
                          {formatDuration(
                            order.status === "DELIVERED"
                              ? order.total_duration_mins
                              : order.elapsed_mins,
                          )}
                        </strong>
                      </div>
                      <div className={styles.muted}>Est. {order.estimated_delivery_mins} min</div>
                    </td>
                    <td data-label="Bill & Payment">
                      <div><strong>{inr.format(order.grand_total)}</strong> · {order.payment_method}</div>
                      <div className={`${styles.muted} ${styles.monoCode}`}>{order.transaction_id}</div>
                    </td>
                    <td data-label="Status">
                      <Badge tone={statusTone(order.status)}>{formatLabel(order.status)}</Badge>
                    </td>
                    <td data-actions="true">
                      <button
                        type="button"
                        className={styles.secondary}
                        onClick={() => setSelectedOrderId(order.order_id)}
                      >
                        View details
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <Pager result={data.orders} onPage={setPage} pending={pending} />
        </div>
      )}
    </section>
  );
}
