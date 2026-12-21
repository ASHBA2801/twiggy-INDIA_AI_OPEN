"use client";

import { useState, type FormEvent } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useAuth } from "@/hooks/use-auth";

export default function LoginPage() {
  const { login, logout } = useAuth();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const user = await login(email, password);
      if (user.accountType === "RESTAURANT") {
        const memberships = user.restaurantMemberships ?? [];
        if (memberships.length === 0) {
          logout();
          setError("No active restaurant membership is linked to this account.");
          return;
        }
        const hasOwner = memberships.some((m) => m.role === "OWNER");
        window.localStorage.setItem(`twiggy:last_workspace:${user.id}`, "RESTAURANT");
        router.push(hasOwner ? "/restaurant/owner" : "/restaurant/handler");
      } else if (user.accountType === "DELIVERY_PARTNER") {
        window.localStorage.setItem(`twiggy:last_workspace:${user.id}`, "DELIVERY");
        router.push("/delivery/dashboard");
      } else {
        window.localStorage.setItem(`twiggy:last_workspace:${user.id}`, "CUSTOMER");
        router.push("/restaurants");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign in failed.");
    } finally {
      setSubmitting(false);
    }
  };

  const fillDemo = () => {
    setEmail("arjun@twiggy.local");
    setPassword("TwiggyPass123!");
    setError(null);
  };

  return (
    <main className="auth-stage">
      <section className="surface-card auth-card">
        <Link href="/" className="brand-wordmark">
          <img src="/icons/icon.svg" alt="" width={28} height={28} style={{ borderRadius: 7 }} />
          <span>Twiggy</span>
        </Link>

        <div>
          <h1>Welcome back</h1>
          <p className="muted-copy" style={{ marginTop: 4, fontSize: 14 }}>
            Sign in to explore nearby restaurants, inspect ingredients, and track live orders.
          </p>
        </div>

        {error && (
          <div className="error-banner" role="alert">
            {error}
          </div>
        )}

        <form onSubmit={(e) => void handleSubmit(e)} style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          <div className="field-group">
            <label htmlFor="login-email">Email</label>
            <input
              id="login-email"
              type="email"
              className="field-input"
              required
              autoComplete="email"
              placeholder="you@example.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </div>

          <div className="field-group">
            <label htmlFor="login-password">Password</label>
            <input
              id="login-password"
              type="password"
              className="field-input"
              required
              autoComplete="current-password"
              placeholder="Enter your password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </div>

          <button type="submit" className="btn-primary" disabled={submitting} style={{ width: "100%" }}>
            {submitting ? "Signing in…" : "Sign in"}
          </button>
        </form>

        <button
          type="button"
          className="btn-secondary"
          data-testid="fill-demo-credentials"
          onClick={fillDemo}
          style={{ width: "100%", fontSize: 13 }}
        >
          Fill Demo Customer Credentials
        </button>

        <p className="muted-copy" style={{ fontSize: 13.5, textAlign: "center" }}>
          New to Twiggy?{" "}
          <Link href="/register" style={{ color: "var(--brand)", fontWeight: 700 }}>
            Create an account
          </Link>
        </p>
      </section>
    </main>
  );
}
