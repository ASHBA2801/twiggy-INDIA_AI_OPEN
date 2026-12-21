"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import Link from "next/link";
import { apiFetch } from "@/lib/api";
import { useAuth } from "@/hooks/use-auth";
import type { OwnerStaffMember } from "@/types/restaurant-portal";

export default function OwnerHandlersPage() {
  const { user, token } = useAuth();
  const ownerMem = (user?.restaurantMemberships ?? []).find((m) => m.role === "OWNER");
  const restaurantId = ownerMem?.restaurantId ?? "";

  const [staff, setStaff] = useState<OwnerStaffMember[]>([]);
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [password, setPassword] = useState("");
  const [stationLabel, setStationLabel] = useState("Hot Kitchen Line");
  const [submitting, setSubmitting] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadStaff = useCallback(async () => {
    if (!token || !restaurantId) return;
    const list = await apiFetch<OwnerStaffMember[]>(
      `/api/restaurant/${restaurantId}/owner/handlers`,
      { token },
    );
    setStaff(list);
  }, [token, restaurantId]);

  useEffect(() => {
    void loadStaff();
  }, [loadStaff]);

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    if (!token) return;
    setSubmitting(true);
    setError(null);
    setMessage(null);
    try {
      const created = await apiFetch<OwnerStaffMember>(
        `/api/restaurant/${restaurantId}/owner/handlers`,
        {
          method: "POST",
          token,
          body: JSON.stringify({
            full_name: fullName,
            email,
            phone,
            password,
            station_label: stationLabel,
          }),
        },
      );
      setMessage(`Created handler account for ${created.full_name} (${created.email}).`);
      setFullName("");
      setEmail("");
      setPhone("");
      setPassword("");
      await loadStaff();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create handler.");
    } finally {
      setSubmitting(false);
    }
  };

  const toggleActive = async (member: OwnerStaffMember) => {
    if (!token || member.role === "OWNER") return;
    try {
      await apiFetch(`/api/restaurant/${restaurantId}/owner/handlers/${member.user_id}`, {
        method: "PATCH",
        token,
        body: JSON.stringify({ is_active: !member.is_active }),
      });
      await loadStaff();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update handler status.");
    }
  };

  return (
    <div className="portal-page">
      <div className="page-head">
        <div>
          <h1>Handlers &amp; Kitchen Staff</h1>
          <p className="muted-copy" style={{ marginTop: 4, fontSize: 14 }}>
            Create multiple handler accounts to prepare, pack, and label orders. Handlers cannot see sales, turnover, or profit margins.
          </p>
        </div>
      </div>

      {message && <div className="portal-success-banner">{message}</div>}
      {error && <div className="error-banner">{error}</div>}

      <div className="portal-two-col">
        <section className="surface-card">
          <h2 style={{ margin: "0 0 14px", fontSize: 17 }}>Create New Handler</h2>
          <form onSubmit={(e) => void handleCreate(e)} style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            <div className="field-group">
              <label htmlFor="handler-name">Full Name</label>
              <input
                id="handler-name"
                className="field-input"
                required
                placeholder="e.g. Suresh Gowda"
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
              />
            </div>
            <div className="field-group">
              <label htmlFor="handler-email">Email</label>
              <input
                id="handler-email"
                type="email"
                className="field-input"
                required
                placeholder="suresh.handler@twiggy.local"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </div>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
              <div className="field-group">
                <label htmlFor="handler-phone">Phone</label>
                <input
                  id="handler-phone"
                  className="field-input"
                  placeholder="+91 98450 00000"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                />
              </div>
              <div className="field-group">
                <label htmlFor="handler-station">Station</label>
                <input
                  id="handler-station"
                  className="field-input"
                  required
                  value={stationLabel}
                  onChange={(e) => setStationLabel(e.target.value)}
                />
              </div>
            </div>
            <div className="field-group">
              <label htmlFor="handler-password">Temporary Password</label>
              <input
                id="handler-password"
                type="password"
                className="field-input"
                required
                minLength={6}
                placeholder="Minimum 6 characters"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </div>
            <button type="submit" className="btn-primary" disabled={submitting} data-testid="create-handler-btn">
              {submitting ? "Creating Handler…" : "Create Handler Account"}
            </button>
          </form>
        </section>

        <section className="surface-card">
          <h2 style={{ margin: "0 0 14px", fontSize: 17 }}>Active Team ({staff.length})</h2>
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            {staff.map((m) => (
              <div key={m.user_id} className="portal-subpanel" style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                  <div>
                    <strong>{m.full_name}</strong>{" "}
                    <span className={`portal-pill small ${m.role === "OWNER" ? "emerald" : "neutral"}`}>
                      {m.role}
                    </span>
                  </div>
                  <span className={`portal-pill small ${m.is_active ? "emerald" : "danger"}`}>
                    {m.is_active ? "Active" : "Deactivated"}
                  </span>
                </div>
                <div className="muted-copy" style={{ fontSize: 12.5 }}>
                  {m.email} · {m.station_label}
                </div>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", paddingTop: 4 }}>
                  <span className="num" style={{ fontSize: 12.5, fontWeight: 700 }}>
                    {m.orders_handled} orders processed · {m.active_orders} active
                  </span>
                  <div style={{ display: "flex", gap: 8 }}>
                    <Link
                      href={`/restaurant/owner/orders?handler_id=${encodeURIComponent(m.user_id)}`}
                      className="btn-ghost"
                      style={{ minHeight: 30, padding: "0 8px", fontSize: 12 }}
                    >
                      View Orders
                    </Link>
                    {m.role === "HANDLER" && (
                      <button
                        type="button"
                        className="btn-secondary"
                        style={{ minHeight: 30, padding: "0 10px", fontSize: 12 }}
                        onClick={() => void toggleActive(m)}
                      >
                        {m.is_active ? "Deactivate" : "Reactivate"}
                      </button>
                    )}
                  </div>
                </div>
              </div>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}
