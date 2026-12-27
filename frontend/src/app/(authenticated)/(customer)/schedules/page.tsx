"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import type {
  CustomerAddress,
  MealSchedule,
  MealSchedulePreview,
  MealScheduleRun,
  RestaurantDetail,
  RestaurantSummary,
  ScheduleExecutionMode,
  ScheduleKind,
  ScheduleRunReview,
  ScheduleTimeSemantics,
} from "@/types/customer";

const RUN_STATUS_META: Record<string, { label: string; bg: string; color: string }> = {
  ORDERED: { label: "Successful", bg: "#e6f6ec", color: "#156d38" },
  AWAITING_APPROVAL: { label: "Pending Approval", bg: "#fff5e0", color: "#9a5c00" },
  CHECKOUT_REQUIRED: { label: "Checkout Required", bg: "#fff5e0", color: "#9a5c00" },
  PAUSED_CONDITION: { label: "Paused (Needs Review)", bg: "#fdecec", color: "#a52116" },
  SKIPPED: { label: "Skipped", bg: "#f1f0ee", color: "#57534e" },
  RETRYING: { label: "Retrying", bg: "#e8f2ff", color: "#1d4f91" },
  FAILED: { label: "Failed", bg: "#fdecec", color: "#a52116" },
  RUNNING: { label: "Running", bg: "#e8f2ff", color: "#1d4f91" },
};

function getRunStatusMeta(status: string) {
  return RUN_STATUS_META[status] ?? { label: status, bg: "#f1f0ee", color: "#3f3a36" };
}

export default function SchedulesPage() {
  const { token } = useAuth();
  const [schedules, setSchedules] = useState<MealSchedule[]>([]);
  const [restaurants, setRestaurants] = useState<RestaurantSummary[]>([]);
  const [addresses, setAddresses] = useState<CustomerAddress[]>([]);
  const [selectedRestDetail, setSelectedRestDetail] = useState<RestaurantDetail | null>(null);
  const [selectedRuns, setSelectedRuns] = useState<Record<string, MealScheduleRun[]>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [preview, setPreview] = useState<MealSchedulePreview | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  // Create form state
  const [title, setTitle] = useState("Weekday High-Protein Breakfast");
  const [restaurantId, setRestaurantId] = useState("");
  const [dishId, setDishId] = useState("");
  const [quantity, setQuantity] = useState(1);
  const [addressId, setAddressId] = useState("");
  const [scheduleKind, setScheduleKind] = useState<ScheduleKind>("WEEKDAYS");
  const [timeOfDay, setTimeOfDay] = useState("08:00");
  const [timeSemantics, setTimeSemantics] = useState<ScheduleTimeSemantics>("DELIVERY");
  const [executionMode, setExecutionMode] = useState<ScheduleExecutionMode>("CART_APPROVAL");
  const [spendingLimit, setSpendingLimit] = useState(250);
  const [paymentMethod, setPaymentMethod] = useState("UPI_AUTOPAY_SIMULATED");
  const [vegOnly, setVegOnly] = useState(true);
  const [expiresAt, setExpiresAt] = useState("");

  // Edit modal state
  const [editing, setEditing] = useState<MealSchedule | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [editTime, setEditTime] = useState("08:00");
  const [editLimit, setEditLimit] = useState(250);

  // Review changes modal state
  const [reviewing, setReviewing] = useState<ScheduleRunReview | null>(null);
  const [reviewBusy, setReviewBusy] = useState(false);
  const [reviewError, setReviewError] = useState("");

  const loadAll = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError("");
    try {
      const [schedRes, restRes, addrRes] = await Promise.all([
        apiFetch<MealSchedule[]>("/api/customer/schedules", { token }),
        apiFetch<RestaurantSummary[]>("/api/customer/restaurants", { token }),
        apiFetch<CustomerAddress[]>("/api/customer/addresses", { token }),
      ]);
      setSchedules(schedRes);
      setRestaurants(restRes);
      setAddresses(addrRes);
      if (!restaurantId && restRes[0]) setRestaurantId(restRes[0].id);
      if (!addressId && addrRes[0]) setAddressId(addrRes[0].id);
      // Auto-load persisted run history so refreshes and restarts show outcomes immediately
      if (schedRes.length > 0) {
        const entries = await Promise.all(
          schedRes.slice(0, 12).map(async (s) => {
            try {
              const runs = await apiFetch<MealScheduleRun[]>(
                `/api/customer/schedules/${s.id}/runs`,
                { token, bypassCache: true },
              );
              return [s.id, runs] as const;
            } catch {
              return [s.id, [] as MealScheduleRun[]] as const;
            }
          }),
        );
        setSelectedRuns((prev) => {
          const next = { ...prev };
          for (const [id, runs] of entries) next[id] = runs;
          return next;
        });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load meal schedules.");
    } finally {
      setLoading(false);
    }
  }, [token, restaurantId, addressId]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  useEffect(() => {
    if (!token || !restaurantId) return;
    void apiFetch<RestaurantDetail>(`/api/customer/restaurants/${restaurantId}`, { token })
      .then((detail) => {
        setSelectedRestDetail(detail);
        if (detail.menu_items?.[0]) {
          const proteinDish = detail.menu_items.find((m) => m.protein_g >= 18) ?? detail.menu_items[0];
          setDishId(proteinDish.id);
        }
      })
      .catch(() => {});
  }, [token, restaurantId]);

  const buildRequestBody = () => ({
    title: title.trim() || "Scheduled Meal",
    restaurant_id: restaurantId,
    items: [{ menu_item_id: dishId, quantity }],
    address_id: addressId,
    schedule_kind: scheduleKind,
    days_of_week: scheduleKind === "WEEKLY" ? [0, 2, 4] : [],
    time_of_day: timeOfDay,
    time_semantics: timeSemantics,
    timezone: "Asia/Kolkata",
    execution_mode: executionMode,
    spending_limit_rupees: spendingLimit,
    permitted_substitutions: [],
    expires_at: expiresAt ? new Date(expiresAt).toISOString() : null,
    payment_method: paymentMethod,
    dietary_constraints: { veg_only: vegOnly, exclude_allergens: [] },
  });

  const handlePreview = async () => {
    if (!token || !restaurantId || !dishId || !addressId) {
      setError("Please select a restaurant, dish, and delivery address.");
      return;
    }
    setError("");
    setNotice("");
    setBusyId("preview");
    try {
      const res = await apiFetch<MealSchedulePreview>("/api/customer/schedules/preview", {
        method: "POST",
        token,
        body: JSON.stringify(buildRequestBody()),
      });
      setPreview(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not preview schedule.");
    } finally {
      setBusyId(null);
    }
  };

  const handleConfirmCreate = async () => {
    if (!token || !preview) return;
    setError("");
    setNotice("");
    setBusyId("create");
    try {
      const created = await apiFetch<MealSchedule>("/api/customer/schedules", {
        method: "POST",
        token,
        body: JSON.stringify({ ...buildRequestBody(), confirmed: true }),
      });
      setPreview(null);
      setNotice(`Schedule ${created.id} ('${created.title}') activated.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not activate schedule.");
    } finally {
      setBusyId(null);
    }
  };

  const runAction = async (
    id: string,
    action: "pause" | "resume" | "skip" | "cancel" | "trigger-now",
    body?: Record<string, unknown>,
  ) => {
    if (!token) return;
    setBusyId(`${id}:${action}`);
    setError("");
    setNotice("");
    try {
      if (action === "trigger-now") {
        const res = await apiFetch<{
          run: MealScheduleRun;
          duplicate_prevented: boolean;
        }>(`/api/customer/schedules/${id}/trigger-now`, {
          method: "POST",
          token,
          body: JSON.stringify(body ?? {}),
        });
        setNotice(
          res.duplicate_prevented
            ? `Duplicate prevented: occurrence '${res.run.occurrence_key}' already ran (${res.run.status}).`
            : `Triggered occurrence '${res.run.occurrence_key}' → ${res.run.status}. ${res.run.reason}`,
        );
      } else {
        await apiFetch<MealSchedule>(`/api/customer/schedules/${id}/${action}`, {
          method: "POST",
          token,
        });
        setNotice(`Schedule ${id} updated (${action}).`);
      }
      await loadAll();
      const runs = await apiFetch<MealScheduleRun[]>(`/api/customer/schedules/${id}/runs`, { token });
      setSelectedRuns((prev) => ({ ...prev, [id]: runs }));
    } catch (err) {
      setError(err instanceof Error ? err.message : `Could not ${action} schedule.`);
    } finally {
      setBusyId(null);
    }
  };

  const loadRuns = async (id: string) => {
    if (!token) return;
    try {
      const runs = await apiFetch<MealScheduleRun[]>(`/api/customer/schedules/${id}/runs`, { token });
      setSelectedRuns((prev) => ({ ...prev, [id]: runs }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load run history.");
    }
  };

  const openReviewModal = async (scheduleId: string, runId: string) => {
    if (!token) return;
    setReviewError("");
    setReviewBusy(true);
    try {
      const review = await apiFetch<ScheduleRunReview>(
        `/api/customer/schedules/${scheduleId}/runs/${runId}/review`,
        { token, bypassCache: true },
      );
      setReviewing(review);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load change review.");
    } finally {
      setReviewBusy(false);
    }
  };

  const approveReviewedRun = async () => {
    if (!token || !reviewing) return;
    setReviewBusy(true);
    setReviewError("");
    try {
      const res = await apiFetch<{
        run: MealScheduleRun;
        order_id: string;
        duplicate_prevented: boolean;
      }>(`/api/customer/schedules/${reviewing.schedule_id}/runs/${reviewing.run_id}/approve`, {
        method: "POST",
        token,
        body: JSON.stringify({
          revision_token: reviewing.revision_token,
          acknowledge_one_time: true,
        }),
      });
      setNotice(
        res.duplicate_prevented
          ? `Order ${res.order_id} was already created for this occurrence (duplicate prevented).`
          : `One-time order ${res.order_id} placed. Future schedule permissions remain unchanged.`,
      );
      setReviewing(null);
      await loadAll();
    } catch (err) {
      setReviewError(err instanceof Error ? err.message : "Could not approve occurrence.");
    } finally {
      setReviewBusy(false);
    }
  };

  const skipReviewedRun = async (scheduleId: string, runId: string) => {
    if (!token) return;
    setReviewBusy(true);
    setReviewError("");
    try {
      await apiFetch<MealScheduleRun>(
        `/api/customer/schedules/${scheduleId}/runs/${runId}/skip`,
        { method: "POST", token },
      );
      setNotice(`Occurrence skipped. Future schedule remains unchanged.`);
      setReviewing(null);
      await loadAll();
    } catch (err) {
      setReviewError(err instanceof Error ? err.message : "Could not skip occurrence.");
    } finally {
      setReviewBusy(false);
    }
  };

  const saveEdit = async () => {
    if (!token || !editing) return;
    setBusyId(`edit:${editing.id}`);
    setError("");
    try {
      await apiFetch<MealSchedule>(`/api/customer/schedules/${editing.id}`, {
        method: "PATCH",
        token,
        body: JSON.stringify({
          title: editTitle.trim(),
          time_of_day: editTime,
          spending_limit_rupees: editLimit,
        }),
      });
      setNotice(`Schedule ${editing.id} updated.`);
      setEditing(null);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update schedule.");
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="page-container" style={{ maxWidth: 1020, margin: "0 auto", padding: "24px 16px 96px" }}>
      <header style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 12, flexWrap: "wrap", marginBottom: 20 }}>
        <div>
          <h1 style={{ fontSize: 26, fontWeight: 800, margin: 0 }}>Recurring Meal Schedules</h1>
          <p className="muted-copy" style={{ marginTop: 4 }}>
            Plan recurring meals with allergen checks, spending caps, explicit confirmation, and duplicate-order protection.
          </p>
        </div>
        <Link href="/restaurants" className="btn-ghost">
          Browse Menu
        </Link>
      </header>

      {error && (
        <div className="error-banner" role="alert" style={{ marginBottom: 14 }}>
          {error}
        </div>
      )}
      {notice && (
        <div className="surface-card" role="status" data-testid="schedule-notice" style={{ marginBottom: 14, padding: 12, borderLeft: "4px solid var(--brand)" }}>
          {notice}
        </div>
      )}

      {/* Builder Card */}
      <section className="surface-card" style={{ padding: 20, marginBottom: 24 }}>
        <h2 style={{ fontSize: 18, fontWeight: 700, margin: "0 0 12px" }}>Create a Meal Schedule</h2>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))", gap: 12 }}>
          <label className="field-group">
            <span>Schedule title</span>
            <input
              className="field-input"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              data-testid="schedule-title-input"
            />
          </label>
          <label className="field-group">
            <span>Restaurant</span>
            <select
              className="field-input"
              value={restaurantId}
              onChange={(e) => setRestaurantId(e.target.value)}
            >
              {restaurants.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.name}
                </option>
              ))}
            </select>
          </label>
          <label className="field-group">
            <span>Dish</span>
            <select
              className="field-input"
              value={dishId}
              onChange={(e) => setDishId(e.target.value)}
              data-testid="schedule-dish-select"
            >
              {(selectedRestDetail?.menu_items ?? []).map((m) => (
                <option key={m.id} value={m.id}>
                  {m.name} (₹{m.price} · {m.protein_g}g protein)
                </option>
              ))}
            </select>
          </label>
          <label className="field-group">
            <span>Quantity</span>
            <input
              className="field-input"
              type="number"
              min={1}
              max={10}
              value={quantity}
              onChange={(e) => setQuantity(Math.max(1, Number(e.target.value) || 1))}
            />
          </label>
          <label className="field-group">
            <span>Delivery address</span>
            <select
              className="field-input"
              value={addressId}
              onChange={(e) => setAddressId(e.target.value)}
            >
              {addresses.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.label} — {a.area}
                </option>
              ))}
            </select>
          </label>
          <label className="field-group">
            <span>Frequency</span>
            <select
              className="field-input"
              value={scheduleKind}
              onChange={(e) => setScheduleKind(e.target.value as ScheduleKind)}
            >
              <option value="ONE_TIME">One-time</option>
              <option value="DAILY">Daily</option>
              <option value="WEEKDAYS">Weekdays (Mon–Fri)</option>
              <option value="WEEKENDS">Weekends (Sat–Sun)</option>
              <option value="WEEKLY">Weekly (Mon/Wed/Fri)</option>
            </select>
          </label>
          <label className="field-group">
            <span>Time (IST)</span>
            <input
              className="field-input"
              type="time"
              value={timeOfDay}
              onChange={(e) => setTimeOfDay(e.target.value)}
            />
          </label>
          <label className="field-group">
            <span>Time meaning</span>
            <select
              className="field-input"
              value={timeSemantics}
              onChange={(e) => setTimeSemantics(e.target.value as ScheduleTimeSemantics)}
            >
              <option value="DELIVERY">Target delivery time</option>
              <option value="PLACEMENT">Order placement time</option>
            </select>
          </label>
          <label className="field-group">
            <span>Execution mode</span>
            <select
              className="field-input"
              value={executionMode}
              onChange={(e) => setExecutionMode(e.target.value as ScheduleExecutionMode)}
              data-testid="schedule-mode-select"
            >
              <option value="CART_APPROVAL">Prepare & ask approval (Default)</option>
              <option value="UNATTENDED_AUTO">Bounded unattended auto-order</option>
            </select>
          </label>
          <label className="field-group">
            <span>Spending limit (₹)</span>
            <input
              className="field-input"
              type="number"
              min={50}
              max={10000}
              value={spendingLimit}
              onChange={(e) => setSpendingLimit(Math.max(50, Number(e.target.value) || 50))}
              data-testid="schedule-limit-input"
            />
          </label>
          <label className="field-group">
            <span>Payment method</span>
            <select
              className="field-input"
              value={paymentMethod}
              onChange={(e) => setPaymentMethod(e.target.value)}
            >
              <option value="UPI_AUTOPAY_SIMULATED">UPI Autopay (Simulated)</option>
              <option value="SIMULATED_AUTOPAY">Simulated Autopay</option>
              <option value="COD">Cash on Delivery</option>
              <option value="RAZORPAY">Razorpay (Interactive checkout required)</option>
            </select>
          </label>
          <label className="field-group">
            <span>Expiry (required for auto-order)</span>
            <input
              className="field-input"
              type="date"
              value={expiresAt}
              onChange={(e) => setExpiresAt(e.target.value)}
              data-testid="schedule-expiry-input"
            />
          </label>
        </div>
        <label style={{ display: "flex", alignItems: "center", gap: 8, marginTop: 12, fontSize: 13.5 }}>
          <input type="checkbox" checked={vegOnly} onChange={(e) => setVegOnly(e.target.checked)} />
          Vegetarian-only safety constraint
        </label>
        <div style={{ display: "flex", gap: 10, marginTop: 14, flexWrap: "wrap" }}>
          <button
            type="button"
            className="btn-primary"
            onClick={() => void handlePreview()}
            disabled={busyId === "preview"}
            data-testid="preview-schedule-btn"
          >
            {busyId === "preview" ? "Checking…" : "Preview Schedule"}
          </button>
          <span className="muted-copy" style={{ fontSize: 12, alignSelf: "center" }}>
            {!dishId ? "Loading menu…" : ""}
          </span>
        </div>

        {preview && (
          <div
            className="surface-card"
            data-testid="schedule-preview-card"
            style={{ marginTop: 16, padding: 16, background: "var(--bg)", border: "1px solid var(--brand-border)" }}
          >
            <h3 style={{ margin: "0 0 8px", fontSize: 16 }}>
              Preview: {preview.title} — {preview.restaurant_name}
            </h3>
            <p className="muted-copy" style={{ margin: "0 0 8px", fontSize: 13 }}>
              {preview.schedule_kind} · {preview.time_of_day} ({preview.time_semantics} time, {preview.timezone}) · Next run:{" "}
              <strong>{new Date(preview.next_run_at).toLocaleString()}</strong>
            </p>
            <ul style={{ margin: "6px 0", paddingLeft: 18, fontSize: 13.5 }}>
              {preview.items.map((it) => (
                <li key={it.menu_item_id}>
                  {it.quantity}× {it.name} — ₹{it.line_total} ({it.protein_g}g protein, {it.calories} kcal)
                  {!it.ingredient_data_complete && (
                    <span style={{ color: "var(--brand)", fontWeight: 600 }}> · Incomplete ingredient data (not allergy-safe)</span>
                  )}
                </li>
              ))}
            </ul>
            <p style={{ fontSize: 13.5, margin: "8px 0" }}>
              Subtotal ₹{preview.bill.item_total} · Delivery ₹{preview.bill.delivery_fee} · Tax ₹{preview.bill.tax_amount} ·{" "}
              <strong>Total ₹{preview.bill.grand_total}</strong> (Limit ₹{preview.spending_limit_rupees}) ·{" "}
              {preview.payment_method} {preview.is_simulated_payment ? "(Simulated)" : ""}
            </p>
            {preview.safety_warnings.length > 0 && (
              <div className="error-banner" style={{ marginBottom: 8 }}>
                {preview.safety_warnings.join(" ")}
              </div>
            )}
            {preview.blocking_issues.length > 0 && (
              <div className="error-banner" style={{ marginBottom: 8 }}>
                Cannot activate: {preview.blocking_issues.join(" · ")}
              </div>
            )}
            <div style={{ display: "flex", gap: 10, marginTop: 10 }}>
              <button
                type="button"
                className="btn-primary"
                disabled={!preview.can_activate || busyId === "create"}
                onClick={() => void handleConfirmCreate()}
                data-testid="confirm-activate-schedule-btn"
              >
                {busyId === "create" ? "Activating…" : "Confirm & Activate"}
              </button>
              <button type="button" className="btn-ghost" onClick={() => setPreview(null)}>
                Cancel preview
              </button>
            </div>
          </div>
        )}
      </section>

      {/* Active & Historical Schedules */}
      <section>
        <h2 style={{ fontSize: 18, fontWeight: 700, marginBottom: 12 }}>Your Schedules ({schedules.length})</h2>
        {loading ? (
          <p className="muted-copy">Loading schedules…</p>
        ) : schedules.length === 0 ? (
          <div className="surface-card" style={{ padding: 20 }}>
            <p className="muted-copy" style={{ margin: 0 }}>
              No recurring meal schedules yet. Create one above or ask Genie!
            </p>
          </div>
        ) : (
          <div style={{ display: "grid", gap: 14 }}>
            {schedules.map((s) => (
              <article
                key={s.id}
                className="surface-card"
                style={{ padding: 16 }}
                data-testid={`schedule-card-${s.id}`}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 10, flexWrap: "wrap" }}>
                  <div>
                    <h3 style={{ margin: 0, fontSize: 16, fontWeight: 700 }}>
                      {s.title} <span className="status-pill" style={{ marginLeft: 6 }}>{s.status}</span>
                    </h3>
                    <p className="muted-copy" style={{ margin: "4px 0", fontSize: 13 }}>
                      {s.restaurant_name} · {s.schedule_kind} at {s.time_of_day} ({s.time_semantics}) · Cap ₹{s.spending_limit_rupees} · {s.execution_mode}
                    </p>
                    <p className="muted-copy" style={{ margin: "2px 0", fontSize: 12.5 }}>
                      Next run: {s.next_run_at ? new Date(s.next_run_at).toLocaleString() : "—"}
                      {s.skip_next_occurrence && <strong style={{ color: "var(--brand)", marginLeft: 8 }}>Next occurrence will be skipped</strong>}
                    </p>
                    {s.last_run && (() => {
                      const meta = getRunStatusMeta(s.last_run.status);
                      return (
                        <div style={{ margin: "6px 0 0", fontSize: 12.5, display: "flex", flexWrap: "wrap", alignItems: "center", gap: 6 }}>
                          <span>Last attempt:</span>
                          <span
                            className="status-pill"
                            style={{ background: meta.bg, color: meta.color, fontWeight: 700, padding: "2px 8px", borderRadius: 999 }}
                            data-testid={`schedule-last-status-${s.id}`}
                          >
                            {meta.label}
                          </span>
                          <span>
                            ({new Date(s.last_run.updated_at).toLocaleString()} · scheduled{" "}
                            {new Date(s.last_run.scheduled_for).toLocaleString()} {s.last_run.timezone ?? s.timezone})
                          </span>
                          {s.last_run.order_id && (
                            <Link href={`/orders/${s.last_run.order_id}`} style={{ fontWeight: 700, color: "var(--brand)" }}>
                              View order {s.last_run.order_id}
                            </Link>
                          )}
                          {s.last_run.reason && <span className="muted-copy">— {s.last_run.reason}</span>}
                          {["PAUSED_CONDITION", "AWAITING_APPROVAL", "CHECKOUT_REQUIRED"].includes(s.last_run.status) && (
                            <button
                              type="button"
                              className="btn-secondary"
                              style={{ minHeight: 28, padding: "2px 10px", fontSize: 12 }}
                              onClick={() => void openReviewModal(s.id, s.last_run!.id)}
                              data-testid={`review-run-${s.last_run.id}`}
                            >
                              Review changes
                            </button>
                          )}
                        </div>
                      );
                    })()}
                  </div>
                  <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                    {s.status === "ACTIVE" && (
                      <>
                        <button
                          type="button"
                          className="btn-primary"
                          disabled={busyId !== null}
                          onClick={() => void runAction(s.id, "trigger-now", { occurrence_key: "demo-occ-1" })}
                          data-testid={`trigger-schedule-${s.id}`}
                        >
                          Trigger Demo Run
                        </button>
                        <button
                          type="button"
                          className="btn-ghost"
                          disabled={busyId !== null}
                          onClick={() => void runAction(s.id, "skip")}
                        >
                          Skip Next
                        </button>
                        <button
                          type="button"
                          className="btn-ghost"
                          disabled={busyId !== null}
                          onClick={() => void runAction(s.id, "pause")}
                        >
                          Pause
                        </button>
                      </>
                    )}
                    {s.status === "PAUSED" && (
                      <button
                        type="button"
                        className="btn-primary"
                        disabled={busyId !== null}
                        onClick={() => void runAction(s.id, "resume")}
                      >
                        Resume
                      </button>
                    )}
                    {s.status !== "CANCELLED" && (
                      <>
                        <button
                          type="button"
                          className="btn-ghost"
                          onClick={() => {
                            setEditing(s);
                            setEditTitle(s.title);
                            setEditTime(s.time_of_day);
                            setEditLimit(s.spending_limit_rupees);
                          }}
                        >
                          Edit
                        </button>
                        <button
                          type="button"
                          className="btn-ghost"
                          disabled={busyId !== null}
                          onClick={() => void runAction(s.id, "cancel")}
                        >
                          Cancel
                        </button>
                      </>
                    )}
                    <button type="button" className="btn-ghost" onClick={() => void loadRuns(s.id)}>
                      History
                    </button>
                  </div>
                </div>
                {selectedRuns[s.id] && selectedRuns[s.id].length > 0 && (
                  <div style={{ marginTop: 12, paddingTop: 10, borderTop: "1px solid var(--border)", fontSize: 12.5 }}>
                    <strong>Execution history</strong>
                    <ul style={{ margin: "6px 0 0", paddingLeft: 18, display: "grid", gap: 6 }}>
                      {selectedRuns[s.id].map((r) => {
                        const meta = getRunStatusMeta(r.status);
                        const canReview = ["PAUSED_CONDITION", "AWAITING_APPROVAL", "CHECKOUT_REQUIRED"].includes(r.status);
                        return (
                          <li key={r.id} style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 6 }}>
                            <code>{r.occurrence_key}</code>
                            <span
                              style={{ background: meta.bg, color: meta.color, fontWeight: 700, padding: "1px 8px", borderRadius: 999, fontSize: 11.5 }}
                            >
                              {meta.label}
                            </span>
                            <span>
                              (attempt {r.attempt_count}/{r.max_attempts} · {r.timezone ?? s.timezone})
                            </span>
                            {r.order_id && (
                              <Link href={`/orders/${r.order_id}`} style={{ fontWeight: 700, color: "var(--brand)" }}>
                                Order {r.order_id}
                              </Link>
                            )}
                            {r.reason && <span className="muted-copy">· {r.reason}</span>}
                            {canReview && (
                              <button
                                type="button"
                                className="btn-ghost"
                                style={{ minHeight: 26, padding: "2px 8px", fontSize: 11.5 }}
                                onClick={() => void openReviewModal(s.id, r.id)}
                                data-testid={`history-review-${r.id}`}
                              >
                                Review changes
                              </button>
                            )}
                          </li>
                        );
                      })}
                    </ul>
                  </div>
                )}
              </article>
            ))}
          </div>
        )}
      </section>

      {reviewing && (
        <div
          className="restaurant-modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label="Review scheduled meal changes"
          data-testid="review-changes-modal"
        >
          <div className="surface-card restaurant-modal-panel" style={{ padding: 20, maxWidth: 520, width: "100%", maxHeight: "88dvh", overflowY: "auto" }}>
            <h3 style={{ margin: "0 0 6px", fontSize: 18 }}>Review Changes</h3>
            <p className="muted-copy" style={{ margin: "0 0 10px", fontSize: 12.5 }}>
              Occurrence <code>{reviewing.occurrence_key}</code> · Scheduled{" "}
              {new Date(reviewing.scheduled_for).toLocaleString()} ({reviewing.timezone}) · {reviewing.restaurant_name}
            </p>
            {reviewError && <div className="error-banner" style={{ marginBottom: 10 }}>{reviewError}</div>}

            {reviewing.changes.length > 0 && (
              <div style={{ marginBottom: 12, padding: 10, borderRadius: 10, background: "#fff5e0", fontSize: 13 }}>
                <strong>What changed:</strong>
                <ul style={{ margin: "6px 0 0", paddingLeft: 18 }}>
                  {reviewing.changes.map((c, idx) => (
                    <li key={`${c.code}-${idx}`} style={{ color: c.severity === "BLOCKING" ? "#a52116" : "#5c3b00" }}>
                      {c.message}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <div style={{ marginBottom: 12 }}>
              <strong style={{ fontSize: 13.5 }}>Revised items & pricing</strong>
              <ul style={{ margin: "6px 0", paddingLeft: 18, fontSize: 13 }}>
                {reviewing.revised_items.map((it) => (
                  <li key={it.menu_item_id}>
                    {it.quantity}× {it.name} — ₹{it.unit_price} each (₹{it.line_total})
                    {!it.is_available && <strong style={{ color: "#a52116" }}> · Unavailable</strong>}
                    {it.matched_allergens.length > 0 && (
                      <strong style={{ color: "#a52116" }}> · Allergen: {it.matched_allergens.join(", ")}</strong>
                    )}
                  </li>
                ))}
              </ul>
              <p style={{ fontSize: 13, margin: "6px 0" }}>
                Subtotal ₹{reviewing.bill.item_total} · Delivery ₹{reviewing.bill.delivery_fee} · Platform ₹{reviewing.bill.platform_fee} · Tax ₹{reviewing.bill.tax_amount} ·{" "}
                <strong>Total ₹{reviewing.bill.grand_total}</strong>{" "}
                <span className="muted-copy">(Limit ₹{reviewing.spending_limit_rupees})</span>
              </p>
              {reviewing.exceeds_spending_limit && (
                <div className="error-banner" style={{ marginTop: 6 }}>
                  Revised total exceeds your authorized spending limit and cannot be silently approved.
                </div>
              )}
            </div>

            <p className="muted-copy" style={{ fontSize: 12, margin: "8px 0 14px", padding: "8px 10px", background: "var(--bg)", borderRadius: 8 }}>
              {reviewing.one_time_notice}
            </p>

            <div style={{ display: "flex", gap: 8, justifyContent: "flex-end", flexWrap: "wrap" }}>
              <button
                type="button"
                className="btn-ghost"
                onClick={() => setReviewing(null)}
                disabled={reviewBusy}
              >
                Close
              </button>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => void skipReviewedRun(reviewing.schedule_id, reviewing.run_id)}
                disabled={reviewBusy}
                data-testid="skip-run-btn"
              >
                Skip occurrence
              </button>
              <button
                type="button"
                className="btn-primary"
                onClick={() => void approveReviewedRun()}
                disabled={!reviewing.can_approve_one_time || reviewBusy}
                data-testid="approve-run-revision-btn"
              >
                {reviewBusy ? "Processing…" : "Approve one-time order"}
              </button>
            </div>
          </div>
        </div>
      )}

      {editing && (
        <div className="restaurant-modal-backdrop" role="dialog" aria-modal="true" aria-label="Edit schedule">
          <div className="surface-card restaurant-modal-panel" style={{ padding: 20, maxWidth: 420, width: "100%" }}>
            <h3 style={{ margin: "0 0 12px" }}>Edit Schedule</h3>
            <label className="field-group" style={{ marginBottom: 10 }}>
              <span>Title</span>
              <input className="field-input" value={editTitle} onChange={(e) => setEditTitle(e.target.value)} />
            </label>
            <label className="field-group" style={{ marginBottom: 10 }}>
              <span>Time (IST)</span>
              <input className="field-input" type="time" value={editTime} onChange={(e) => setEditTime(e.target.value)} />
            </label>
            <label className="field-group" style={{ marginBottom: 14 }}>
              <span>Spending limit (₹)</span>
              <input
                className="field-input"
                type="number"
                min={50}
                value={editLimit}
                onChange={(e) => setEditLimit(Number(e.target.value) || 50)}
              />
            </label>
            <div style={{ display: "flex", gap: 10, justifyContent: "flex-end" }}>
              <button type="button" className="btn-ghost" onClick={() => setEditing(null)}>
                Close
              </button>
              <button
                type="button"
                className="btn-primary"
                onClick={() => void saveEdit()}
                disabled={busyId === `edit:${editing.id}`}
              >
                Save Changes
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
