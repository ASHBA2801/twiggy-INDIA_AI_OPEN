"use client";

import { useState, type FormEvent } from "react";
import { ArrowLeftIcon, PlusIcon, SearchIcon, StarIcon } from "@/components/customer/icons";
import { ApiError } from "@/lib/api";
import type {
  AdminDeliveryPartner,
  AdminDeliveryPartnerDetail,
  AdminDeliveryPartnersPayoutSummary,
  AdminPageResult,
  CreateAdminDeliveryPartnerPayload,
  CreateAdminDeliveryPartnerResult,
  UpdateAdminDeliveryPartnerPayload,
} from "@/types/admin";
import {
  ActionDialog,
  AdminDialog,
  Badge,
  Pager,
  RequestError,
  adminMutation,
  formatDate,
  formatLabel,
  useAdminResource,
} from "./admin-ui";
import {
  TemporaryPasswordNotice,
  type TemporaryCredentialBanner,
} from "./admin-user-dialogs";
import styles from "./admin.module.css";

const AVAILABILITY_FILTERS = [
  ["", "All statuses"],
  ["AVAILABLE", "Available"],
  ["BUSY", "Busy"],
  ["NOT_AVAILABLE", "Not available"],
] as const;

const ACCOUNT_FILTERS = [
  ["", "All accounts"],
  ["true", "Active"],
  ["false", "Disabled"],
] as const;

const currencyFormat = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 0,
});

function getErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError && err.message) return err.message;
  return fallback;
}

function availabilityTone(status: AdminDeliveryPartner["availability_status"]) {
  if (status === "AVAILABLE") return "brand" as const;
  if (status === "BUSY") return "accent" as const;
  return "neutral" as const;
}

function CreateDeliveryPartnerDialog({
  token,
  onClose,
  onCreated,
}: {
  token: string;
  onClose: () => void;
  onCreated: (result: CreateAdminDeliveryPartnerResult) => void;
}) {
  const [fullName, setFullName] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [vehicleLabel, setVehicleLabel] = useState("Two-Wheeler");
  const [availabilityStatus, setAvailabilityStatus] = useState<"AVAILABLE" | "NOT_AVAILABLE">("NOT_AVAILABLE");
  const [isActive, setIsActive] = useState(true);
  const [temporaryPassword, setTemporaryPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setError("");

    const trimmedName = fullName.trim();
    const trimmedEmail = email.trim();
    const trimmedVehicle = vehicleLabel.trim();
    if (!trimmedName || !trimmedEmail || !trimmedVehicle) {
      setError("Full name, email, and vehicle label are required.");
      return;
    }
    if (temporaryPassword && temporaryPassword.length < 8) {
      setError("Temporary password must be at least 8 characters, or leave blank to auto-generate.");
      return;
    }

    const payload: CreateAdminDeliveryPartnerPayload = {
      full_name: trimmedName,
      ...(displayName.trim() ? { display_name: displayName.trim() } : {}),
      email: trimmedEmail,
      phone: phone.trim(),
      vehicle_label: trimmedVehicle,
      availability_status: isActive ? availabilityStatus : "NOT_AVAILABLE",
      is_active: isActive,
      ...(temporaryPassword ? { temporary_password: temporaryPassword } : {}),
    };

    setBusy(true);
    try {
      const result = await adminMutation<CreateAdminDeliveryPartnerResult>(
        token,
        "/delivery-partners",
        "POST",
        payload,
      );
      onCreated(result);
    } catch (err) {
      setError(getErrorMessage(err, "The delivery partner could not be created. Check the details and try again."));
      setBusy(false);
    }
  }

  return (
    <AdminDialog title="Create delivery partner" onClose={onClose} busy={busy}>
      <form className={styles.form} onSubmit={(event) => void submit(event)}>
        <div className={styles.formGrid}>
          <label>
            Full name
            <input
              type="text"
              required
              maxLength={120}
              value={fullName}
              onChange={(event) => setFullName(event.target.value)}
              disabled={busy}
            />
          </label>
          <label>
            Display name (optional)
            <input
              type="text"
              maxLength={120}
              placeholder="Shown to customers"
              value={displayName}
              onChange={(event) => setDisplayName(event.target.value)}
              disabled={busy}
            />
          </label>
        </div>

        <div className={styles.formGrid}>
          <label>
            Email
            <input
              type="email"
              required
              maxLength={255}
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              disabled={busy}
            />
          </label>
          <label>
            Phone (optional)
            <input
              type="tel"
              maxLength={32}
              value={phone}
              onChange={(event) => setPhone(event.target.value)}
              disabled={busy}
            />
          </label>
        </div>

        <div className={styles.formGrid}>
          <label>
            Vehicle label
            <input
              type="text"
              required
              maxLength={80}
              placeholder="EV Scooter · KA-01"
              value={vehicleLabel}
              onChange={(event) => setVehicleLabel(event.target.value)}
              disabled={busy}
            />
          </label>
          <label>
            Initial availability
            <select
              value={isActive ? availabilityStatus : "NOT_AVAILABLE"}
              disabled={busy || !isActive}
              onChange={(event) => setAvailabilityStatus(event.target.value as "AVAILABLE" | "NOT_AVAILABLE")}
            >
              <option value="NOT_AVAILABLE">Not available</option>
              <option value="AVAILABLE">Available</option>
            </select>
          </label>
        </div>

        <label>
          Temporary password (optional)
          <input
            type="text"
            minLength={8}
            maxLength={128}
            autoComplete="new-password"
            placeholder="Leave blank to auto-generate a strong password"
            value={temporaryPassword}
            onChange={(event) => setTemporaryPassword(event.target.value)}
            disabled={busy}
          />
          <span className={styles.fieldHint}>Minimum 8 characters if entered manually.</span>
        </label>

        <label className={styles.checkboxField}>
          <input
            type="checkbox"
            checked={isActive}
            onChange={(event) => setIsActive(event.target.checked)}
            disabled={busy}
          />
          Account is active and can sign in
        </label>

        {error && <p className={styles.error} role="alert">{error}</p>}
        <div className={styles.dialogActions}>
          <button type="button" className={styles.secondary} onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button type="submit" className={styles.primary} disabled={busy}>
            {busy ? "Creating…" : "Create partner"}
          </button>
        </div>
      </form>
    </AdminDialog>
  );
}

function EditDeliveryPartnerDialog({
  token,
  partner,
  isSelf,
  onClose,
  onUpdated,
}: {
  token: string;
  partner: AdminDeliveryPartner;
  isSelf: boolean;
  onClose: () => void;
  onUpdated: (updated: AdminDeliveryPartner, newTemporaryPassword?: string) => void;
}) {
  const [fullName, setFullName] = useState(partner.full_name);
  const [displayName, setDisplayName] = useState(partner.display_name);
  const [email, setEmail] = useState(partner.email);
  const [phone, setPhone] = useState(partner.phone || "");
  const [vehicleLabel, setVehicleLabel] = useState(partner.vehicle_label);
  const [availabilityStatus, setAvailabilityStatus] = useState<"AVAILABLE" | "NOT_AVAILABLE">(
    partner.availability_status === "AVAILABLE" ? "AVAILABLE" : "NOT_AVAILABLE",
  );
  const [isActive, setIsActive] = useState(partner.is_active);
  const [temporaryPassword, setTemporaryPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const isBusyDelivering = partner.availability_status === "BUSY";
  const protectActive = isSelf || (partner.is_admin && partner.is_active);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setError("");

    const payload: UpdateAdminDeliveryPartnerPayload = {};
    if (fullName.trim() !== partner.full_name) payload.full_name = fullName.trim();
    if (displayName.trim() !== partner.display_name) payload.display_name = displayName.trim();
    if (email.trim().toLowerCase() !== partner.email.toLowerCase()) payload.email = email.trim();
    if (phone.trim() !== (partner.phone || "")) payload.phone = phone.trim();
    if (vehicleLabel.trim() !== partner.vehicle_label) payload.vehicle_label = vehicleLabel.trim();
    if (!protectActive && isActive !== partner.is_active) payload.is_active = isActive;
    if (!isBusyDelivering && isActive && availabilityStatus !== partner.availability_status) {
      payload.availability_status = availabilityStatus;
    }
    if (temporaryPassword) {
      if (temporaryPassword.length < 8) {
        setError("Temporary password must be at least 8 characters.");
        return;
      }
      payload.temporary_password = temporaryPassword;
    }

    if (Object.keys(payload).length === 0) {
      onClose();
      return;
    }

    setBusy(true);
    try {
      const updated = await adminMutation<AdminDeliveryPartner>(
        token,
        `/delivery-partners/${encodeURIComponent(partner.partner_id)}`,
        "PATCH",
        payload,
      );
      onUpdated(updated, temporaryPassword || undefined);
    } catch (err) {
      setError(getErrorMessage(err, "The delivery partner could not be updated. Try again."));
      setBusy(false);
    }
  }

  return (
    <AdminDialog title={`Edit ${partner.display_name || partner.email}`} onClose={onClose} busy={busy}>
      <form className={styles.form} onSubmit={(event) => void submit(event)}>
        <div className={styles.formGrid}>
          <label>
            Full name
            <input
              type="text"
              required
              maxLength={120}
              value={fullName}
              onChange={(event) => setFullName(event.target.value)}
              disabled={busy}
            />
          </label>
          <label>
            Display name
            <input
              type="text"
              required
              maxLength={120}
              value={displayName}
              onChange={(event) => setDisplayName(event.target.value)}
              disabled={busy}
            />
          </label>
        </div>

        <div className={styles.formGrid}>
          <label>
            Email
            <input
              type="email"
              required
              maxLength={255}
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              disabled={busy}
            />
          </label>
          <label>
            Phone
            <input
              type="tel"
              maxLength={32}
              value={phone}
              onChange={(event) => setPhone(event.target.value)}
              disabled={busy}
            />
          </label>
        </div>

        <div className={styles.formGrid}>
          <label>
            Vehicle label
            <input
              type="text"
              required
              maxLength={80}
              value={vehicleLabel}
              onChange={(event) => setVehicleLabel(event.target.value)}
              disabled={busy}
            />
          </label>
          <label>
            Availability
            <select
              value={isBusyDelivering ? "BUSY" : isActive ? availabilityStatus : "NOT_AVAILABLE"}
              disabled={busy || isBusyDelivering || !isActive}
              onChange={(event) => setAvailabilityStatus(event.target.value as "AVAILABLE" | "NOT_AVAILABLE")}
            >
              {isBusyDelivering && <option value="BUSY">Busy</option>}
              <option value="AVAILABLE">Available</option>
              <option value="NOT_AVAILABLE">Not available</option>
            </select>
            {isBusyDelivering && (
              <span className={styles.fieldHint}>
                Availability is managed automatically while delivering an order.
              </span>
            )}
            {!isBusyDelivering && !isActive && (
              <span className={styles.fieldHint}>
                Reactivate the account to mark this partner available.
              </span>
            )}
          </label>
        </div>

        <label>
          Reset temporary password (optional)
          <input
            type="text"
            minLength={8}
            maxLength={128}
            autoComplete="new-password"
            placeholder="Leave blank to keep current password"
            value={temporaryPassword}
            onChange={(event) => setTemporaryPassword(event.target.value)}
            disabled={busy}
          />
          <span className={styles.fieldHint}>Setting a new password signs out active sessions for this partner.</span>
        </label>

        <label className={styles.checkboxField}>
          <input
            type="checkbox"
            checked={isActive}
            onChange={(event) => setIsActive(event.target.checked)}
            disabled={busy || protectActive}
          />
          Account is active{protectActive ? " (protected administrator account)" : ""}
        </label>

        {error && <p className={styles.error} role="alert">{error}</p>}
        <div className={styles.dialogActions}>
          <button type="button" className={styles.secondary} onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button type="submit" className={styles.primary} disabled={busy}>
            {busy ? "Saving…" : "Save changes"}
          </button>
        </div>
      </form>
    </AdminDialog>
  );
}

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

function DeliveryPartnerDetailsView({
  token,
  partnerId,
  initialPartner,
  onBack,
  onEdit,
}: {
  token: string;
  partnerId: string;
  initialPartner: AdminDeliveryPartner;
  onBack: () => void;
  onEdit: (partner: AdminDeliveryPartner) => void;
}) {
  const [selectedMonth, setSelectedMonth] = useState(() => currentIstMonth());
  const [page, setPage] = useState(1);
  const path = `/delivery-partners/${encodeURIComponent(partnerId)}/details?month=${encodeURIComponent(selectedMonth)}&page=${page}&page_size=20`;
  const { data, failed, pending, reload } = useAdminResource<AdminDeliveryPartnerDetail>(token, path);

  const partner = data?.partner ?? initialPartner;

  return (
    <section className={styles.section} aria-labelledby="partner-detail-heading">
      <div className={styles.breadcrumbBar}>
        <button type="button" className={styles.secondary} onClick={onBack}>
          <ArrowLeftIcon size={15} /> Back to delivery partners
        </button>
        <div className={styles.actions}>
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
          <button type="button" className={styles.primary} onClick={() => onEdit(partner)}>
            Edit partner
          </button>
        </div>
      </div>

      <div className={styles.sectionHeading}>
        <div>
          <h2 id="partner-detail-heading">{partner.display_name || partner.full_name}</h2>
          <p>
            {partner.email}
            {partner.phone ? ` · ${partner.phone}` : ""} · {partner.vehicle_label}
          </p>
          <div className={styles.badgeGroup}>
            <Badge tone={availabilityTone(partner.availability_status)}>
              {formatLabel(partner.availability_status)}
            </Badge>
            {!partner.is_active && <Badge tone="danger">Disabled</Badge>}
            <span className={styles.muted}>Joined {formatDate(partner.created_at)}</span>
          </div>
        </div>
      </div>

      {failed && <RequestError message="Delivery partner details could not be loaded." retry={reload} />}
      {pending && !data && <p className={styles.empty} role="status">Loading partner details…</p>}

      {data && (
        <>
          <div className={styles.kpiGrid} aria-busy={pending}>
            <article className={styles.kpiCard}>
              <span>EOD transfer due ({data.business_date})</span>
              <strong>{currencyFormat.format(data.eod_summary.total_transfer_due)}</strong>
              <small>
                {currencyFormat.format(data.eod_summary.delivery_payout)} payout +{" "}
                {currencyFormat.format(data.eod_summary.tips)} tips · {data.eod_summary.deliveries_count} deliveries
              </small>
            </article>
            <article className={styles.kpiCard}>
              <span>Month-end transfer due ({data.selected_month})</span>
              <strong>{currencyFormat.format(data.monthly_summary.total_transfer_due)}</strong>
              <small>
                {currencyFormat.format(data.monthly_summary.delivery_payout)} payout +{" "}
                {currencyFormat.format(data.monthly_summary.tips)} tips · {data.monthly_summary.deliveries_count} deliveries
              </small>
            </article>
            <article className={styles.kpiCard}>
              <span>User rating</span>
              <strong>
                <StarIcon size={18} /> {partner.rating.toFixed(1)}
              </strong>
              <small>{partner.rating_count} ratings recorded</small>
            </article>
            <article className={styles.kpiCard}>
              <span>All-time earnings</span>
              <strong>{currencyFormat.format(data.all_time_summary.total_transfer_due)}</strong>
              <small>
                {currencyFormat.format(data.all_time_summary.delivery_payout)} payout +{" "}
                {currencyFormat.format(data.all_time_summary.tips)} tips · {data.all_time_summary.deliveries_count} delivered
              </small>
            </article>
          </div>

          <div className={styles.subsection}>
            <h3>Previous orders delivered</h3>
            <div className={styles.surface}>
              {data.delivered_orders.items.length === 0 ? (
                <p className={styles.empty}>No delivered orders recorded for this partner yet.</p>
              ) : (
                <div className={styles.tableWrap} tabIndex={0} role="region" aria-label="Previous orders delivered">
                  <table className={`${styles.table} ${styles.responsiveTable}`}>
                    <thead>
                      <tr>
                        <th scope="col">Order</th>
                        <th scope="col">Restaurant &amp; drop</th>
                        <th scope="col">Order total</th>
                        <th scope="col">Payout &amp; tip</th>
                        <th scope="col">Total payable</th>
                        <th scope="col">Payment</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.delivered_orders.items.map((order) => (
                        <tr key={order.order_id}>
                          <th scope="row">
                            <strong className={styles.mono}>{order.order_id}</strong>
                            <span className={styles.secondaryLine}>
                              {formatDate(order.delivered_at || order.placed_at)}
                            </span>
                          </th>
                          <td data-label="Restaurant & drop">
                            <div>
                              <strong>{order.restaurant_name}</strong>
                              <span className={styles.secondaryLine}>
                                {order.customer_name} · {order.drop_area} ({order.item_count} items)
                              </span>
                            </div>
                          </td>
                          <td data-label="Order total" className={styles.mono}>{currencyFormat.format(order.grand_total)}</td>
                          <td data-label="Payout & tip">
                            <div>
                              <span className={styles.mono}>
                                {currencyFormat.format(order.partner_payout_amount)} payout
                              </span>
                              <span className={styles.secondaryLine}>
                                {currencyFormat.format(order.tip_amount)} tip
                              </span>
                            </div>
                          </td>
                          <td data-label="Total payable" className={styles.mono}>
                            <strong>{currencyFormat.format(order.total_payable)}</strong>
                          </td>
                          <td data-label="Payment"><Badge>{order.payment_method}</Badge></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              <Pager result={data.delivered_orders} pending={pending} onPage={setPage} />
            </div>
          </div>

          <div className={styles.subsection}>
            <h3>Customer ratings &amp; feedback</h3>
            <div className={styles.surface}>
              {data.recent_ratings.length === 0 ? (
                <p className={styles.empty}>
                  No order-linked customer reviews are available for this partner yet.
                </p>
              ) : (
                <ul className={styles.recordList}>
                  {data.recent_ratings.map((review) => (
                    <li className={styles.record} key={review.review_id}>
                      <div className={styles.recordHeading}>
                        <div>
                          <h4>{review.customer_name}</h4>
                          <span className={styles.secondaryLine}>
                            {review.restaurant_name}
                            {review.order_id ? ` · ${review.order_id}` : ""}
                          </span>
                        </div>
                        <Badge tone="accent">
                          <StarIcon size={12} /> {review.rating}/5
                        </Badge>
                      </div>
                      {review.comment && <p className={styles.recordText}>{review.comment}</p>}
                      <span className={styles.muted}>{formatDate(review.created_at)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </>
      )}
    </section>
  );
}

export function AdminDeliveryPartners({
  token,
  currentUserId,
}: {
  token: string;
  currentUserId?: string;
}) {
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [availabilityFilter, setAvailabilityFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [page, setPage] = useState(1);

  const params = new URLSearchParams({ page: String(page), page_size: "20" });
  if (query) params.set("q", query);
  if (availabilityFilter) params.set("availability_status", availabilityFilter);
  if (statusFilter) params.set("is_active", statusFilter);
  const path = `/delivery-partners?${params}`;

  const { data, failed, pending, reload } = useAdminResource<AdminPageResult<AdminDeliveryPartner>>(
    token,
    path,
  );
  const payoutSummary = useAdminResource<AdminDeliveryPartnersPayoutSummary>(
    token,
    "/delivery-partners/payout-summary",
  );
  const [creating, setCreating] = useState(false);
  const [selectedPartner, setSelectedPartner] = useState<AdminDeliveryPartner | null>(null);
  const [editing, setEditing] = useState<AdminDeliveryPartner | null>(null);
  const [statusTarget, setStatusTarget] = useState<AdminDeliveryPartner | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<AdminDeliveryPartner | null>(null);
  const [notice, setNotice] = useState("");
  const [credential, setCredential] = useState<TemporaryCredentialBanner | null>(null);

  function refreshAll() {
    reload();
    payoutSummary.reload();
  }

  function submitSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setQuery(search.trim());
    setPage(1);
  }

  async function changeStatus(partner: AdminDeliveryPartner) {
    const updated = await adminMutation<AdminDeliveryPartner>(
      token,
      `/delivery-partners/${encodeURIComponent(partner.partner_id)}`,
      "PATCH",
      { is_active: !partner.is_active },
    );
    setStatusTarget(null);
    setNotice(`${partner.email} was ${updated.is_active ? "reactivated" : "disabled"}.`);
    refreshAll();
  }

  async function deletePartner(partner: AdminDeliveryPartner) {
    await adminMutation(
      token,
      `/delivery-partners/${encodeURIComponent(partner.partner_id)}`,
      "DELETE",
    );
    setDeleteTarget(null);
    setNotice(`${partner.email} was deleted.`);
    refreshAll();
  }

  if (selectedPartner) {
    return (
      <>
        {credential && (
          <TemporaryPasswordNotice
            credential={credential}
            onDismiss={() => setCredential(null)}
          />
        )}
        <DeliveryPartnerDetailsView
          token={token}
          partnerId={selectedPartner.partner_id}
          initialPartner={selectedPartner}
          onBack={() => {
            setSelectedPartner(null);
            refreshAll();
          }}
          onEdit={(partner) => setEditing(partner)}
        />
        {editing && (
          <EditDeliveryPartnerDialog
            token={token}
            partner={editing}
            isSelf={editing.user_id === currentUserId}
            onClose={() => setEditing(null)}
            onUpdated={(updated, newPassword) => {
              setEditing(null);
              setSelectedPartner(updated);
              setNotice(`${updated.email} was updated.`);
              if (newPassword) {
                setCredential({
                  title: "Temporary password reset",
                  email: updated.email,
                  temporaryPassword: newPassword,
                });
              }
              refreshAll();
            }}
          />
        )}
      </>
    );
  }

  return (
    <section className={styles.section} aria-labelledby="delivery-partners-heading">
      <div className={styles.sectionHeading}>
        <div>
          <h2 id="delivery-partners-heading">Delivery partners</h2>
          <p>Onboard partners, track EOD and month-end transfers, view delivered orders and ratings, or manage access.</p>
        </div>
        <button type="button" className={styles.primary} onClick={() => setCreating(true)}>
          <PlusIcon size={15} /> New delivery partner
        </button>
      </div>

      {payoutSummary.data && (
        <div className={styles.kpiGrid} aria-label="Delivery partner payout summary">
          <article className={`${styles.kpiCard} ${styles.kpiHighlight}`}>
            <span>Transfer required by EOD ({payoutSummary.data.business_date})</span>
            <strong>{currencyFormat.format(payoutSummary.data.eod_total_transfer_due)}</strong>
            <small>
              {currencyFormat.format(payoutSummary.data.eod_delivery_payouts)} payout +{" "}
              {currencyFormat.format(payoutSummary.data.eod_tips)} tips ·{" "}
              {payoutSummary.data.partners_with_eod_due} partners ·{" "}
              {payoutSummary.data.eod_deliveries_count} deliveries
            </small>
          </article>
          <article className={styles.kpiCard}>
            <span>Month-end transfer total ({payoutSummary.data.month})</span>
            <strong>{currencyFormat.format(payoutSummary.data.month_total_transfer_due)}</strong>
            <small>
              {currencyFormat.format(payoutSummary.data.month_delivery_payouts)} payout +{" "}
              {currencyFormat.format(payoutSummary.data.month_tips)} tips ·{" "}
              {payoutSummary.data.month_deliveries_count} deliveries
            </small>
          </article>
        </div>
      )}

      <form className={styles.filters} onSubmit={submitSearch}>
        <label className={styles.searchField}>
          <span className="sr-only">Search delivery partners</span>
          <SearchIcon size={17} />
          <input
            type="search"
            value={search}
            maxLength={120}
            placeholder="Search by name, email, phone, or vehicle"
            onChange={(event) => setSearch(event.target.value)}
          />
        </label>
        <button type="submit" className={styles.secondary}>Search</button>
        <label className={styles.filterField}>
          <span>Availability</span>
          <select
            value={availabilityFilter}
            onChange={(event) => {
              setAvailabilityFilter(event.target.value);
              setPage(1);
            }}
          >
            {AVAILABILITY_FILTERS.map(([value, label]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </select>
        </label>
        <label className={styles.filterField}>
          <span>Status</span>
          <select
            value={statusFilter}
            onChange={(event) => {
              setStatusFilter(event.target.value);
              setPage(1);
            }}
          >
            {ACCOUNT_FILTERS.map(([value, label]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </select>
        </label>
      </form>

      {credential && (
        <TemporaryPasswordNotice
          credential={credential}
          onDismiss={() => setCredential(null)}
        />
      )}
      {notice && <p className={styles.notice} role="status">{notice}</p>}

      <div className={styles.surface} aria-busy={pending}>
        {failed && <RequestError message="Delivery partners could not be loaded." retry={reload} />}
        {pending && !data && <p className={styles.empty} role="status">Loading delivery partners…</p>}
        {data && (
          <>
            {data.items.length === 0 ? (
              <p className={styles.empty}>No delivery partners match your filters.</p>
            ) : (
              <div className={styles.tableWrap} tabIndex={0} role="region" aria-label="Delivery partners">
                <table className={`${styles.table} ${styles.responsiveTable}`}>
                  <thead>
                    <tr>
                      <th scope="col">Partner</th>
                      <th scope="col">Vehicle &amp; rating</th>
                      <th scope="col">Availability</th>
                      <th scope="col">Deliveries</th>
                      <th scope="col">EOD / Month due</th>
                      <th scope="col">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.items.map((partner) => {
                      const isSelf = partner.user_id === currentUserId;
                      const isProtectedAdmin = partner.is_admin && partner.is_active;
                      return (
                        <tr key={partner.partner_id}>
                          <th scope="row">
                            <strong>{partner.display_name || partner.full_name}</strong>
                            <span className={styles.secondaryLine}>{partner.email}</span>
                            {partner.phone && <span className={styles.secondaryLine}>{partner.phone}</span>}
                            {partner.is_admin && (
                              <div className={styles.badgeGroup}>
                                <Badge tone="accent">Administrator</Badge>
                              </div>
                            )}
                          </th>
                          <td data-label="Vehicle & rating">
                            <div>
                              <strong>{partner.vehicle_label}</strong>
                              <span className={styles.secondaryLine}>
                                <StarIcon size={12} /> {partner.rating.toFixed(1)} ({partner.rating_count})
                              </span>
                            </div>
                          </td>
                          <td data-label="Availability">
                            <div className={styles.badgeGroup}>
                              <Badge tone={availabilityTone(partner.availability_status)}>
                                {formatLabel(partner.availability_status)}
                              </Badge>
                              {!partner.is_active && <Badge tone="danger">Disabled</Badge>}
                            </div>
                          </td>
                          <td data-label="Deliveries">
                            <div>
                              <strong>{partner.completed_deliveries_count} completed</strong>
                              <span className={styles.secondaryLine}>
                                {partner.active_orders_count} active
                              </span>
                              <span className={styles.secondaryLine}>
                                {currencyFormat.format(partner.total_payout_earned)} payout ·{" "}
                                {currencyFormat.format(partner.total_tips_earned)} tips
                              </span>
                            </div>
                          </td>
                          <td data-label="EOD / Month due">
                            <div>
                              <strong className={styles.mono}>
                                {currencyFormat.format(partner.today_transfer_due)} EOD
                              </strong>
                              <span className={styles.secondaryLine}>
                                {currencyFormat.format(partner.month_transfer_due)} this month
                              </span>
                            </div>
                          </td>
                          <td data-label="Actions" data-actions="true">
                            <div className={styles.rowActions}>
                              <button
                                type="button"
                                className={styles.primary}
                                disabled={pending}
                                aria-label={`More details for ${partner.display_name || partner.email}`}
                                onClick={() => setSelectedPartner(partner)}
                              >
                                More details
                              </button>
                              <button
                                type="button"
                                className={styles.secondary}
                                disabled={pending}
                                aria-label={`Edit ${partner.email}`}
                                onClick={() => setEditing(partner)}
                              >
                                Edit
                              </button>
                              {isSelf ? (
                                <span className={styles.muted}>Your account</span>
                              ) : isProtectedAdmin ? (
                                <span className={styles.muted}>Protected</span>
                              ) : (
                                <>
                                  <button
                                    type="button"
                                    className={styles.secondary}
                                    disabled={pending}
                                    aria-label={`${partner.is_active ? "Disable" : "Reactivate"} ${partner.email}`}
                                    onClick={() => setStatusTarget(partner)}
                                  >
                                    {partner.is_active ? "Disable" : "Reactivate"}
                                  </button>
                                  <button
                                    type="button"
                                    className={styles.dangerLink}
                                    disabled={pending}
                                    aria-label={`Delete ${partner.email}`}
                                    onClick={() => setDeleteTarget(partner)}
                                  >
                                    Delete
                                  </button>
                                </>
                              )}
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
            <Pager result={data} pending={pending} onPage={setPage} />
          </>
        )}
      </div>

      {creating && (
        <CreateDeliveryPartnerDialog
          token={token}
          onClose={() => setCreating(false)}
          onCreated={(result) => {
            setCreating(false);
            setNotice(`${result.partner.display_name} (${result.partner.email}) was created.`);
            setCredential({
              title: "Delivery partner created",
              email: result.partner.email,
              temporaryPassword: result.temporary_password,
            });
            refreshAll();
          }}
        />
      )}

      {editing && (
        <EditDeliveryPartnerDialog
          token={token}
          partner={editing}
          isSelf={editing.user_id === currentUserId}
          onClose={() => setEditing(null)}
          onUpdated={(updated, newPassword) => {
            setEditing(null);
            setNotice(`${updated.email} was updated.`);
            if (newPassword) {
              setCredential({
                title: "Temporary password reset",
                email: updated.email,
                temporaryPassword: newPassword,
              });
            }
            refreshAll();
          }}
        />
      )}

      {statusTarget && (
        <ActionDialog
          title={statusTarget.is_active ? "Disable delivery partner?" : "Reactivate delivery partner?"}
          description={
            statusTarget.is_active
              ? `Disable sign-in and end all active sessions for ${statusTarget.email}?`
              : `Restore sign-in access for ${statusTarget.email}?`
          }
          action={statusTarget.is_active ? "Disable partner" : "Reactivate partner"}
          danger={statusTarget.is_active}
          onClose={() => setStatusTarget(null)}
          onConfirm={() => changeStatus(statusTarget)}
          failure="The delivery partner could not be updated. Refresh the list or try again."
        />
      )}

      {deleteTarget && (
        <ActionDialog
          title="Delete delivery partner?"
          description={`Permanently delete ${deleteTarget.email}? This ends their active sessions and removes them from the delivery partner directory.`}
          action="Delete partner"
          danger
          onClose={() => setDeleteTarget(null)}
          onConfirm={() => deletePartner(deleteTarget)}
          failure="The delivery partner could not be deleted. Refresh the list or try again."
        />
      )}
    </section>
  );
}
