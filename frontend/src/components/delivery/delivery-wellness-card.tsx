"use client";

import { useCallback, useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import type { DeliveryWellnessRecommendations } from "@/types/delivery";

export function DeliveryWellnessCard() {
  const { token } = useAuth();
  const [data, setData] = useState<DeliveryWellnessRecommendations | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  // Optional manual self-report inputs (only stored when opted in)
  const [breakInterval, setBreakInterval] = useState(120);
  const [hydrationMl, setHydrationMl] = useState(800);
  const [fatigue, setFatigue] = useState<"LOW" | "MODERATE" | "HIGH">("MODERATE");

  const load = useCallback(async () => {
    if (!token) return;
    setLoading(true);
    setError("");
    try {
      const res = await apiFetch<DeliveryWellnessRecommendations>(
        "/api/delivery/wellness/recommendations",
        { token },
      );
      setData(res);
      setBreakInterval(res.preferences.preferred_break_interval_mins);
      if (res.preferences.manual_hydration_ml != null) {
        setHydrationMl(res.preferences.manual_hydration_ml);
      }
      if (res.preferences.manual_fatigue_level) {
        setFatigue(res.preferences.manual_fatigue_level);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load wellness suggestions.");
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void load();
  }, [load]);

  const toggleConsent = async (optIn: boolean) => {
    if (!token) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await apiFetch("/api/delivery/wellness/preferences", {
        method: "PATCH",
        token,
        body: JSON.stringify(
          optIn
            ? {
                health_data_opt_in: true,
                preferred_break_interval_mins: breakInterval,
                manual_hydration_ml: hydrationMl,
                manual_fatigue_level: fatigue,
              }
            : { health_data_opt_in: false },
        ),
      });
      setNotice(
        optIn
          ? "Consent enabled. Optional self-reported preferences saved privately for your account only."
          : "Consent revoked. Optional health inputs cleared.",
      );
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update consent.");
    } finally {
      setBusy(false);
    }
  };

  const deleteHealthData = async () => {
    if (!token) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await apiFetch("/api/delivery/wellness/health-data", {
        method: "DELETE",
        token,
      });
      setNotice("Consent revoked and all optional self-reported health data permanently deleted.");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not delete health data.");
    } finally {
      setBusy(false);
    }
  };

  const saveManualCheckin = async () => {
    if (!token || !data?.consent_enabled) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await apiFetch("/api/delivery/wellness/preferences", {
        method: "PATCH",
        token,
        body: JSON.stringify({
          preferred_break_interval_mins: breakInterval,
          manual_hydration_ml: hydrationMl,
          manual_fatigue_level: fatigue,
        }),
      });
      setNotice("Manual wellness check-in updated.");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save check-in.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section
      className="surface-card"
      data-testid="delivery-wellness-card"
      style={{ padding: 18, marginTop: 18 }}
    >
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 10, flexWrap: "wrap" }}>
        <div>
          <h2 style={{ margin: 0, fontSize: 17, fontWeight: 700 }}>
            Optional Break & Refreshment Suggestions
          </h2>
          <p className="muted-copy" style={{ margin: "4px 0 0", fontSize: 12.5 }}>
            No wearable required · Advisory only · Never changes your availability automatically.
          </p>
        </div>
        <span className="status-pill" data-testid="wellness-consent-status">
          {data?.consent_enabled ? "Consent Enabled" : "Consent Disabled"}
        </span>
      </div>

      {error && (
        <div className="error-banner" role="alert" style={{ marginTop: 10 }}>
          {error}
        </div>
      )}
      {notice && (
        <div role="status" style={{ marginTop: 10, fontSize: 13, fontWeight: 600, color: "var(--brand)" }}>
          {notice}
        </div>
      )}

      {loading || !data ? (
        <p className="muted-copy" style={{ marginTop: 10 }}>Loading suggestions…</p>
      ) : (
        <>
          <p className="muted-copy" style={{ fontSize: 12, marginTop: 10 }}>
            {data.disclaimer}
          </p>

          {data.active_navigation_quiet_mode && (
            <div style={{ marginTop: 10, padding: 10, borderRadius: 8, background: "var(--brand-soft)", fontSize: 13 }}>
              Active navigation quiet mode is ON while you are carrying an order. Prompts are minimized.
            </div>
          )}

          <div style={{ display: "grid", gap: 8, marginTop: 12 }}>
            {data.suggestions.map((s, idx) => (
              <div key={idx} style={{ padding: 10, borderRadius: 8, border: "1px solid var(--border)" }}>
                <div style={{ fontWeight: 700, fontSize: 13.5 }}>{s.title}</div>
                <div className="muted-copy" style={{ fontSize: 12.5 }}>{s.detail}</div>
              </div>
            ))}
          </div>

          {data.nearby_refreshment_stops.length > 0 && (
            <div style={{ marginTop: 12 }}>
              <div style={{ fontWeight: 700, fontSize: 13, marginBottom: 6 }}>Nearby refreshment stops</div>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                {data.nearby_refreshment_stops.map((stop) => (
                  <span key={stop.id} className="status-pill">
                    {stop.name} ({stop.distance_km} km)
                  </span>
                ))}
              </div>
            </div>
          )}

          <div style={{ marginTop: 14, paddingTop: 12, borderTop: "1px solid var(--border)" }}>
            <p className="muted-copy" style={{ fontSize: 12, margin: "0 0 10px" }}>
              {data.preferences.data_collection_notice}
            </p>
            <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
              {!data.consent_enabled ? (
                <button
                  type="button"
                  className="btn-primary"
                  disabled={busy}
                  onClick={() => void toggleConsent(true)}
                  data-testid="wellness-opt-in-btn"
                >
                  Enable Optional Health Inputs (Consent)
                </button>
              ) : (
                <>
                  <button
                    type="button"
                    className="btn-ghost"
                    disabled={busy}
                    onClick={() => void toggleConsent(false)}
                    data-testid="wellness-opt-out-btn"
                  >
                    Revoke Consent
                  </button>
                  <button
                    type="button"
                    className="btn-ghost"
                    disabled={busy}
                    onClick={() => void deleteHealthData()}
                    data-testid="wellness-delete-data-btn"
                  >
                    Delete Stored Data
                  </button>
                </>
              )}
            </div>

            {data.consent_enabled && (
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))", gap: 10, marginTop: 12 }}>
                <label className="field-group">
                  <span>Break interval (mins)</span>
                  <input
                    className="field-input"
                    type="number"
                    min={30}
                    max={300}
                    value={breakInterval}
                    onChange={(e) => setBreakInterval(Number(e.target.value) || 120)}
                  />
                </label>
                <label className="field-group">
                  <span>Water today (ml)</span>
                  <input
                    className="field-input"
                    type="number"
                    min={0}
                    max={10000}
                    value={hydrationMl}
                    onChange={(e) => setHydrationMl(Number(e.target.value) || 0)}
                  />
                </label>
                <label className="field-group">
                  <span>Self-reported fatigue</span>
                  <select
                    className="field-input"
                    value={fatigue}
                    onChange={(e) => setFatigue(e.target.value as "LOW" | "MODERATE" | "HIGH")}
                  >
                    <option value="LOW">Low</option>
                    <option value="MODERATE">Moderate</option>
                    <option value="HIGH">High</option>
                  </select>
                </label>
                <div style={{ display: "flex", alignItems: "flex-end" }}>
                  <button
                    type="button"
                    className="btn-primary"
                    disabled={busy}
                    onClick={() => void saveManualCheckin()}
                    data-testid="wellness-save-btn"
                  >
                    Save Manual Check-in
                  </button>
                </div>
              </div>
            )}
          </div>
        </>
      )}
    </section>
  );
}
