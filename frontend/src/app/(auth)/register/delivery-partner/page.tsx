"use client";

import { useState, type FormEvent } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useAuth } from "@/hooks/use-auth";

export default function DeliveryPartnerRegisterPage() {
  const { registerDeliveryPartner } = useAuth();
  const router = useRouter();
  const [fullName, setFullName] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [vehicleLabel, setVehicleLabel] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const user = await registerDeliveryPartner({
        fullName,
        displayName,
        email,
        phone,
        vehicleLabel,
        password,
      });
      window.localStorage.setItem(`twiggy:last_workspace:${user.id}`, "DELIVERY");
      router.push("/delivery/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not register delivery partner account.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <main className="auth-stage">
      <section className="surface-card auth-card">
        <Link href="/" className="brand-wordmark">
          <img src="/icons/icon.svg" alt="" width={28} height={28} style={{ borderRadius: 7 }} />
          <span>Twiggy</span>
        </Link>

        <div>
          <h1>Delivery Partner Registration</h1>
          <p className="muted-copy" style={{ marginTop: 4, fontSize: 14 }}>
            Create your delivery partner account to accept nearby pickups, navigate routes, and track earnings.
          </p>
        </div>

        {error && (
          <div className="error-banner" role="alert">
            {error}
          </div>
        )}

        <form onSubmit={(e) => void handleSubmit(e)} style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          <div className="field-group">
            <label htmlFor="dp-full-name">Full name</label>
            <input
              id="dp-full-name"
              type="text"
              className="field-input"
              required
              minLength={2}
              autoComplete="name"
              placeholder="Karthik Gowda"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
            />
          </div>

          <div className="field-group">
            <label htmlFor="dp-display-name">Rider display name (optional)</label>
            <input
              id="dp-display-name"
              type="text"
              className="field-input"
              placeholder="Shown to customers on active delivery"
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
            />
          </div>

          <div className="field-group">
            <label htmlFor="dp-email">Email</label>
            <input
              id="dp-email"
              type="email"
              className="field-input"
              required
              autoComplete="email"
              placeholder="rider@example.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </div>

          <div className="field-group">
            <label htmlFor="dp-phone">Phone number</label>
            <input
              id="dp-phone"
              type="tel"
              className="field-input"
              required
              minLength={7}
              autoComplete="tel"
              placeholder="+91 98450 11223"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
            />
          </div>

          <div className="field-group">
            <label htmlFor="dp-vehicle">Vehicle details</label>
            <input
              id="dp-vehicle"
              type="text"
              className="field-input"
              required
              minLength={2}
              placeholder="e.g., Ather 450X EV · KA-01-EV-2026"
              value={vehicleLabel}
              onChange={(e) => setVehicleLabel(e.target.value)}
            />
          </div>

          <div className="field-group">
            <label htmlFor="dp-password">Password</label>
            <input
              id="dp-password"
              type="password"
              className="field-input"
              required
              minLength={6}
              autoComplete="new-password"
              placeholder="At least 6 characters"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </div>

          <button
            type="submit"
            className="btn-primary"
            disabled={submitting}
            data-testid="delivery-register-submit"
            style={{ width: "100%" }}
          >
            {submitting ? "Creating partner account…" : "Register as Delivery Partner"}
          </button>
        </form>

        <div className="muted-copy" style={{ fontSize: 13, display: "grid", gap: 6, textAlign: "center" }}>
          <div>
            Already registered?{" "}
            <Link href="/login" style={{ color: "var(--brand)", fontWeight: 700 }}>
              Sign in
            </Link>
          </div>
          <div>
            <Link href="/register" style={{ color: "var(--brand)", fontWeight: 600 }}>
              Customer signup
            </Link>
            {" · "}
            <Link href="/register/restaurant-owner" style={{ color: "var(--brand)", fontWeight: 600 }}>
              Restaurant owner signup
            </Link>
          </div>
        </div>
      </section>
    </main>
  );
}
