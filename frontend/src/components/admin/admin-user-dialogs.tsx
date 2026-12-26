"use client";

import { useState, type FormEvent } from "react";
import { CheckIcon, CloseIcon, CopyIcon } from "@/components/customer/icons";
import { ApiError } from "@/lib/api";
import type {
  AdminPageResult,
  AdminRestaurant,
  AdminUser,
  CreateAdminRestaurantPayload,
  CreateAdminRestaurantResult,
  CreateAdminUserPayload,
  CreateAdminUserResult,
  UpdateAdminUserPayload,
} from "@/types/admin";
import type { AccountType } from "@/types/auth";
import { AdminDialog, adminMutation, useAdminResource } from "./admin-ui";
import styles from "./admin.module.css";

function getErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError && err.message) return err.message;
  return fallback;
}

export interface TemporaryCredentialBanner {
  title: string;
  email: string;
  temporaryPassword: string;
}

export function TemporaryPasswordNotice({
  credential,
  onDismiss,
}: {
  credential: TemporaryCredentialBanner;
  onDismiss: () => void;
}) {
  const [copied, setCopied] = useState(false);

  async function copyPassword() {
    try {
      await navigator.clipboard.writeText(credential.temporaryPassword);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  }

  return (
    <div className={styles.credentialBox} role="status">
      <div className={styles.credentialHeader}>
        <div>
          <strong>{credential.title}</strong>
          <p className={styles.muted}>
            Share this temporary password securely with <strong>{credential.email}</strong>. It is shown only once.
          </p>
        </div>
        <button
          type="button"
          className={styles.iconButton}
          onClick={onDismiss}
          aria-label="Dismiss temporary password notice"
        >
          <CloseIcon size={16} />
        </button>
      </div>
      <div className={styles.credentialRow}>
        <span>Temporary password:</span>
        <code>{credential.temporaryPassword}</code>
        <button type="button" className={styles.secondary} onClick={() => void copyPassword()}>
          {copied ? <CheckIcon size={14} /> : <CopyIcon size={14} />}
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
    </div>
  );
}

export function CreateUserDialog({
  token,
  defaultAccountType = "CUSTOMER",
  defaultRestaurantId,
  defaultRestaurantName,
  onClose,
  onCreated,
}: {
  token: string;
  defaultAccountType?: AccountType;
  defaultRestaurantId?: string;
  defaultRestaurantName?: string;
  onClose: () => void;
  onCreated: (result: CreateAdminUserResult) => void;
}) {
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [accountType, setAccountType] = useState<AccountType>(defaultAccountType);
  const [temporaryPassword, setTemporaryPassword] = useState("");
  const [isActive, setIsActive] = useState(true);
  const [restaurantId, setRestaurantId] = useState(defaultRestaurantId ?? "");
  const [membershipRole, setMembershipRole] = useState<"OWNER" | "HANDLER">(
    defaultRestaurantId ? "HANDLER" : "OWNER",
  );
  const [stationLabel, setStationLabel] = useState("");
  const [vehicleLabel, setVehicleLabel] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const restaurantsQuery = useAdminResource<AdminPageResult<AdminRestaurant>>(
    token,
    "/restaurants?page=1&page_size=100",
  );
  const lockRestaurant = Boolean(defaultRestaurantId);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setError("");

    const trimmedName = fullName.trim();
    const trimmedEmail = email.trim();
    if (!trimmedName || !trimmedEmail) {
      setError("Full name and email are required.");
      return;
    }
    if (temporaryPassword && temporaryPassword.length < 8) {
      setError("Temporary password must be at least 8 characters, or leave blank to auto-generate.");
      return;
    }

    const payload: CreateAdminUserPayload = {
      full_name: trimmedName,
      email: trimmedEmail,
      phone: phone.trim(),
      account_type: accountType,
      is_active: isActive,
      ...(temporaryPassword ? { temporary_password: temporaryPassword } : {}),
    };

    if (accountType === "RESTAURANT" && (defaultRestaurantId || restaurantId)) {
      payload.restaurant_id = defaultRestaurantId ?? restaurantId;
      payload.membership_role = membershipRole;
      if (stationLabel.trim()) payload.station_label = stationLabel.trim();
    } else if (accountType === "DELIVERY_PARTNER" && vehicleLabel.trim()) {
      payload.vehicle_label = vehicleLabel.trim();
    }

    setBusy(true);
    try {
      const result = await adminMutation<CreateAdminUserResult>(token, "/users", "POST", payload);
      onCreated(result);
    } catch (err) {
      setError(getErrorMessage(err, "The user could not be created. Check the details and try again."));
      setBusy(false);
    }
  }

  return (
    <AdminDialog
      title={lockRestaurant ? `Add user to ${defaultRestaurantName ?? "restaurant"}` : "Create user"}
      onClose={onClose}
      busy={busy}
    >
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
        </div>

        <div className={styles.formGrid}>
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
          <label>
            Account type
            <select
              value={accountType}
              disabled={busy || lockRestaurant}
              onChange={(event) => setAccountType(event.target.value as AccountType)}
            >
              <option value="CUSTOMER">Customer</option>
              <option value="RESTAURANT">Restaurant</option>
              <option value="DELIVERY_PARTNER">Delivery partner</option>
              <option value="CUSTOMER_RELATIONSHIP_MANAGER">Customer Relationship Manager</option>
              <option value="CUSTOMER_RELATIONSHIP_AGENT">Customer Relationship Agent</option>
            </select>
          </label>
        </div>

        {accountType === "RESTAURANT" && (
          <div className={styles.formGrid}>
            <label>
              Restaurant
              {lockRestaurant ? (
                <input type="text" value={defaultRestaurantName ?? defaultRestaurantId} disabled />
              ) : (
                <select
                  value={restaurantId}
                  disabled={busy}
                  onChange={(event) => setRestaurantId(event.target.value)}
                >
                  <option value="">Unassigned (link later)</option>
                  {restaurantsQuery.data?.items.map((rest) => (
                    <option key={rest.id} value={rest.id}>
                      {rest.name} ({rest.locality})
                    </option>
                  ))}
                </select>
              )}
            </label>
            <label>
              Restaurant role
              <select
                value={membershipRole}
                disabled={busy || (!lockRestaurant && !restaurantId)}
                onChange={(event) => setMembershipRole(event.target.value as "OWNER" | "HANDLER")}
              >
                <option value="OWNER">Owner</option>
                <option value="HANDLER">Handler</option>
              </select>
            </label>
          </div>
        )}

        {accountType === "RESTAURANT" && (lockRestaurant || restaurantId) && (
          <label>
            Station label (optional)
            <input
              type="text"
              maxLength={80}
              placeholder={membershipRole === "OWNER" ? "Owner Desk" : "General Kitchen"}
              value={stationLabel}
              onChange={(event) => setStationLabel(event.target.value)}
              disabled={busy}
            />
          </label>
        )}

        {accountType === "DELIVERY_PARTNER" && (
          <label>
            Vehicle label (optional)
            <input
              type="text"
              maxLength={80}
              placeholder="Two-Wheeler"
              value={vehicleLabel}
              onChange={(event) => setVehicleLabel(event.target.value)}
              disabled={busy}
            />
          </label>
        )}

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
            {busy ? "Creating…" : "Create user"}
          </button>
        </div>
      </form>
    </AdminDialog>
  );
}

export function EditUserDialog({
  token,
  user,
  isSelf,
  onClose,
  onUpdated,
}: {
  token: string;
  user: AdminUser;
  isSelf: boolean;
  onClose: () => void;
  onUpdated: (updated: AdminUser, newTemporaryPassword?: string) => void;
}) {
  const [fullName, setFullName] = useState(user.full_name);
  const [email, setEmail] = useState(user.email);
  const [phone, setPhone] = useState(user.phone || "");
  const [isActive, setIsActive] = useState(user.is_active);
  const [temporaryPassword, setTemporaryPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const protectActive = isSelf || (user.is_admin && user.is_active);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setError("");

    const payload: UpdateAdminUserPayload = {};
    if (fullName.trim() !== user.full_name) payload.full_name = fullName.trim();
    if (email.trim().toLowerCase() !== user.email.toLowerCase()) payload.email = email.trim();
    if (phone.trim() !== (user.phone || "")) payload.phone = phone.trim();
    if (!protectActive && isActive !== user.is_active) payload.is_active = isActive;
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
      const updated = await adminMutation<AdminUser>(
        token,
        `/users/${encodeURIComponent(user.id)}`,
        "PATCH",
        payload,
      );
      onUpdated(updated, temporaryPassword || undefined);
    } catch (err) {
      setError(getErrorMessage(err, "The user could not be updated. Try again."));
      setBusy(false);
    }
  }

  return (
    <AdminDialog title={`Edit ${user.full_name || user.email}`} onClose={onClose} busy={busy}>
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
        </div>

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
          <span className={styles.fieldHint}>Setting a new password signs out active sessions for this user.</span>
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

export function CreateRestaurantOwnerDialog({
  token,
  onClose,
  onCreated,
}: {
  token: string;
  onClose: () => void;
  onCreated: (result: CreateAdminRestaurantResult) => void;
}) {
  const [name, setName] = useState("");
  const [locality, setLocality] = useState("");
  const [cuisines, setCuisines] = useState("South Indian, Tiffin");
  const [costForTwo, setCostForTwo] = useState("450");
  const [deliveryTime, setDeliveryTime] = useState("30");
  const [prepSla, setPrepSla] = useState("20");
  const [commissionPct, setCommissionPct] = useState("12");
  const [fssaiLicense, setFssaiLicense] = useState("");
  const [offerText, setOfferText] = useState("");
  const [isPureVeg, setIsPureVeg] = useState(false);
  const [isOpen, setIsOpen] = useState(true);

  const [ownerFullName, setOwnerFullName] = useState("");
  const [ownerEmail, setOwnerEmail] = useState("");
  const [ownerPhone, setOwnerPhone] = useState("");
  const [temporaryPassword, setTemporaryPassword] = useState("");

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setError("");

    const trimmedName = name.trim();
    const trimmedLocality = locality.trim();
    const trimmedOwnerName = ownerFullName.trim();
    const trimmedOwnerEmail = ownerEmail.trim();
    if (trimmedName.length < 2 || trimmedLocality.length < 2) {
      setError("Restaurant name and locality must be at least 2 characters.");
      return;
    }
    if (!trimmedOwnerName || !trimmedOwnerEmail) {
      setError("Owner full name and email are required.");
      return;
    }
    if (temporaryPassword && temporaryPassword.length < 8) {
      setError("Temporary password must be at least 8 characters, or leave blank to auto-generate.");
      return;
    }

    const cuisineTags = cuisines
      .split(",")
      .map((item) => item.trim())
      .filter(Boolean);

    const payload: CreateAdminRestaurantPayload = {
      name: trimmedName,
      locality: trimmedLocality,
      cuisine_tags: cuisineTags.length ? cuisineTags : ["Indian"],
      cost_for_two: Number(costForTwo) || 450,
      delivery_time_mins: Number(deliveryTime) || 30,
      prep_sla_mins: Number(prepSla) || 20,
      commission_rate_pct: Number(commissionPct) || 12,
      is_pure_veg: isPureVeg,
      is_open: isOpen,
      ...(fssaiLicense.trim() ? { fssai_license: fssaiLicense.trim() } : {}),
      ...(offerText.trim() ? { offer_text: offerText.trim() } : {}),
      owner_full_name: trimmedOwnerName,
      owner_email: trimmedOwnerEmail,
      owner_phone: ownerPhone.trim(),
      ...(temporaryPassword ? { temporary_password: temporaryPassword } : {}),
    };

    setBusy(true);
    try {
      const result = await adminMutation<CreateAdminRestaurantResult>(
        token,
        "/restaurants",
        "POST",
        payload,
      );
      onCreated(result);
    } catch (err) {
      setError(getErrorMessage(err, "Could not create the restaurant and owner account."));
      setBusy(false);
    }
  }

  return (
    <AdminDialog title="Create restaurant & owner" onClose={onClose} busy={busy}>
      <form className={styles.form} onSubmit={(event) => void submit(event)}>
        <h3 className={styles.formSectionTitle}>Restaurant details</h3>
        <div className={styles.formGrid}>
          <label>
            Restaurant name
            <input
              type="text"
              required
              minLength={2}
              maxLength={120}
              value={name}
              onChange={(event) => setName(event.target.value)}
              disabled={busy}
            />
          </label>
          <label>
            Locality
            <input
              type="text"
              required
              minLength={2}
              maxLength={120}
              placeholder="Indiranagar"
              value={locality}
              onChange={(event) => setLocality(event.target.value)}
              disabled={busy}
            />
          </label>
        </div>

        <label>
          Cuisines (comma-separated)
          <input
            type="text"
            value={cuisines}
            onChange={(event) => setCuisines(event.target.value)}
            disabled={busy}
          />
        </label>

        <div className={styles.formGrid}>
          <label>
            Cost for two (₹)
            <input
              type="number"
              min={100}
              max={10000}
              value={costForTwo}
              onChange={(event) => setCostForTwo(event.target.value)}
              disabled={busy}
            />
          </label>
          <label>
            Delivery time (mins)
            <input
              type="number"
              min={10}
              max={120}
              value={deliveryTime}
              onChange={(event) => setDeliveryTime(event.target.value)}
              disabled={busy}
            />
          </label>
        </div>

        <div className={styles.formGrid}>
          <label>
            Prep SLA (mins)
            <input
              type="number"
              min={5}
              max={90}
              value={prepSla}
              onChange={(event) => setPrepSla(event.target.value)}
              disabled={busy}
            />
          </label>
          <label>
            Commission (%)
            <input
              type="number"
              min={0}
              max={50}
              value={commissionPct}
              onChange={(event) => setCommissionPct(event.target.value)}
              disabled={busy}
            />
          </label>
        </div>

        <div className={styles.formGrid}>
          <label>
            FSSAI license (optional)
            <input
              type="text"
              maxLength={32}
              placeholder="Auto-generated if blank"
              value={fssaiLicense}
              onChange={(event) => setFssaiLicense(event.target.value)}
              disabled={busy}
            />
          </label>
          <label>
            Offer text (optional)
            <input
              type="text"
              maxLength={120}
              placeholder="20% off up to ₹100"
              value={offerText}
              onChange={(event) => setOfferText(event.target.value)}
              disabled={busy}
            />
          </label>
        </div>

        <div className={styles.actions}>
          <label className={styles.checkboxField}>
            <input
              type="checkbox"
              checked={isPureVeg}
              onChange={(event) => setIsPureVeg(event.target.checked)}
              disabled={busy}
            />
            Pure vegetarian
          </label>
          <label className={styles.checkboxField}>
            <input
              type="checkbox"
              checked={isOpen}
              onChange={(event) => setIsOpen(event.target.checked)}
              disabled={busy}
            />
            Open for orders
          </label>
        </div>

        <h3 className={styles.formSectionTitle}>Restaurant owner account</h3>
        <div className={styles.formGrid}>
          <label>
            Owner full name
            <input
              type="text"
              required
              maxLength={120}
              value={ownerFullName}
              onChange={(event) => setOwnerFullName(event.target.value)}
              disabled={busy}
            />
          </label>
          <label>
            Owner email
            <input
              type="email"
              required
              maxLength={255}
              value={ownerEmail}
              onChange={(event) => setOwnerEmail(event.target.value)}
              disabled={busy}
            />
          </label>
        </div>

        <div className={styles.formGrid}>
          <label>
            Owner phone (optional)
            <input
              type="tel"
              maxLength={32}
              value={ownerPhone}
              onChange={(event) => setOwnerPhone(event.target.value)}
              disabled={busy}
            />
          </label>
          <label>
            Temporary password (optional)
            <input
              type="text"
              minLength={8}
              maxLength={128}
              autoComplete="new-password"
              placeholder="Auto-generate if blank"
              value={temporaryPassword}
              onChange={(event) => setTemporaryPassword(event.target.value)}
              disabled={busy}
            />
          </label>
        </div>
        <span className={styles.fieldHint}>
          Leave temporary password blank to generate a secure password automatically.
        </span>

        {error && <p className={styles.error} role="alert">{error}</p>}
        <div className={styles.dialogActions}>
          <button type="button" className={styles.secondary} onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button type="submit" className={styles.primary} disabled={busy}>
            {busy ? "Creating…" : "Create restaurant & owner"}
          </button>
        </div>
      </form>
    </AdminDialog>
  );
}
