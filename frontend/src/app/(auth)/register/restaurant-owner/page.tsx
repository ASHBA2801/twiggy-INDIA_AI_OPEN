"use client";

import { useState, type FormEvent } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useAuth } from "@/hooks/use-auth";

export default function RestaurantOwnerRegisterPage() {
  const { registerRestaurantOwner } = useAuth();
  const router = useRouter();
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [password, setPassword] = useState("");
  const [restaurantName, setRestaurantName] = useState("");
  const [locality, setLocality] = useState("");
  const [cuisines, setCuisines] = useState("");
  const [costForTwo, setCostForTwo] = useState("500");
  const [fssaiLicense, setFssaiLicense] = useState("");
  const [isPureVeg, setIsPureVeg] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const cuisineTags = cuisines
        .split(",")
        .map((c) => c.trim())
        .filter(Boolean);
      const parsedCost = Number.parseInt(costForTwo, 10);
      const user = await registerRestaurantOwner({
        fullName,
        email,
        phone,
        password,
        restaurantName,
        locality,
        cuisineTags,
        fssaiLicense,
        costForTwo: Number.isFinite(parsedCost) ? parsedCost : 500,
        isPureVeg,
      });
      window.localStorage.setItem(`twiggy:last_workspace:${user.id}`, "RESTAURANT");
      router.push("/restaurant/owner");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not register restaurant owner account.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <main className="auth-stage">
      <section className="surface-card auth-card" style={{ maxWidth: 540 }}>
        <Link href="/" className="brand-wordmark">
          <img src="/icons/icon.svg" alt="" width={28} height={28} style={{ borderRadius: 7 }} />
          <span>Twiggy Business</span>
        </Link>

        <div>
          <h1>Restaurant Owner Registration</h1>
          <p className="muted-copy" style={{ marginTop: 4, fontSize: 14 }}>
            Onboard your kitchen and owner console. Restaurant accounts are dedicated to managing your restaurant, menu, staff, and settlements.
          </p>
        </div>

        {error && (
          <div className="error-banner" role="alert">
            {error}
          </div>
        )}

        <form onSubmit={(e) => void handleSubmit(e)} style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          <div style={{ fontSize: 12.5, fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.04em", color: "var(--muted)" }}>
            Owner Details
          </div>

          <div className="field-group">
            <label htmlFor="owner-name">Owner full name</label>
            <input
              id="owner-name"
              type="text"
              className="field-input"
              required
              minLength={2}
              autoComplete="name"
              placeholder="Ananya Rao"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
            />
          </div>

          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: 12 }}>
            <div className="field-group">
              <label htmlFor="owner-email">Owner email</label>
              <input
                id="owner-email"
                type="email"
                className="field-input"
                required
                autoComplete="email"
                placeholder="owner@mykitchen.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </div>

            <div className="field-group">
              <label htmlFor="owner-phone">Phone number</label>
              <input
                id="owner-phone"
                type="tel"
                className="field-input"
                required
                minLength={7}
                autoComplete="tel"
                placeholder="+91 98450 22334"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
              />
            </div>
          </div>

          <div className="field-group">
            <label htmlFor="owner-password">Password</label>
            <input
              id="owner-password"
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

          <div style={{ fontSize: 12.5, fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.04em", color: "var(--muted)", marginTop: 4 }}>
            Restaurant Details
          </div>

          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: 12 }}>
            <div className="field-group">
              <label htmlFor="rest-name">Restaurant name</label>
              <input
                id="rest-name"
                type="text"
                className="field-input"
                required
                minLength={2}
                placeholder="Spice Route Kitchen"
                value={restaurantName}
                onChange={(e) => setRestaurantName(e.target.value)}
              />
            </div>

            <div className="field-group">
              <label htmlFor="rest-locality">Locality / Area</label>
              <input
                id="rest-locality"
                type="text"
                className="field-input"
                required
                minLength={2}
                placeholder="Indiranagar, Bengaluru"
                value={locality}
                onChange={(e) => setLocality(e.target.value)}
              />
            </div>
          </div>

          <div className="field-group">
            <label htmlFor="rest-cuisines">Cuisines (comma-separated)</label>
            <input
              id="rest-cuisines"
              type="text"
              className="field-input"
              placeholder="South Indian, Biryani, Filter Coffee"
              value={cuisines}
              onChange={(e) => setCuisines(e.target.value)}
            />
          </div>

          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: 12 }}>
            <div className="field-group">
              <label htmlFor="rest-cost">Cost for two (₹)</label>
              <input
                id="rest-cost"
                type="number"
                className="field-input"
                min={100}
                max={10000}
                value={costForTwo}
                onChange={(e) => setCostForTwo(e.target.value)}
              />
            </div>

            <div className="field-group">
              <label htmlFor="rest-fssai">FSSAI license (optional)</label>
              <input
                id="rest-fssai"
                type="text"
                className="field-input"
                placeholder="Auto-generated if blank"
                value={fssaiLicense}
                onChange={(e) => setFssaiLicense(e.target.value)}
              />
            </div>
          </div>

          <label style={{ display: "flex", alignItems: "center", gap: 10, fontSize: 13.5, cursor: "pointer" }}>
            <input
              type="checkbox"
              checked={isPureVeg}
              onChange={(e) => setIsPureVeg(e.target.checked)}
            />
            <span>Pure vegetarian kitchen</span>
          </label>

          <button
            type="submit"
            className="btn-primary"
            disabled={submitting}
            data-testid="restaurant-register-submit"
            style={{ width: "100%" }}
          >
            {submitting ? "Creating restaurant console…" : "Register Restaurant & Owner"}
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
            <Link href="/register/delivery-partner" style={{ color: "var(--brand)", fontWeight: 600 }}>
              Delivery partner signup
            </Link>
          </div>
        </div>
      </section>
    </main>
  );
}
