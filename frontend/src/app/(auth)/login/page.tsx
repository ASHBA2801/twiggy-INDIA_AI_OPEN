"use client";

import { Suspense, useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useAuth } from "@/hooks/use-auth";
import { GoogleSignInButton } from "@/components/auth/google-sign-in-button";
import type { AuthUser } from "@/types/auth";

function reasonToBanner(reason: string | null): string | null {
  if (!reason) return null;
  if (reason === "idle_expired") {
    return "Your session expired due to inactivity. Please sign in again.";
  }
  if (reason === "revoked") {
    return "Your session was signed out or revoked. Please sign in again.";
  }
  if (reason === "session_expired" || reason === "expired") {
    return "Your session has expired. Please sign in again.";
  }
  if (reason === "signed_out") {
    return "You have been signed out and your local cache was cleared.";
  }
  return null;
}

function LoginPageInner() {
  const {
    login,
    loginWithGoogle,
    exchangeGoogleCode,
    logout,
    sessionNotice,
    clearSessionNotice,
  } = useAuth();
  const router = useRouter();
  const searchParams = useSearchParams();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const exchangedCodeRef = useRef<string | null>(null);

  const routeAuthenticatedUser = useCallback(
    async (user: AuthUser) => {
      if (user.accountType === "RESTAURANT") {
        const memberships = user.restaurantMemberships ?? [];
        if (memberships.length === 0) {
          await logout();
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
    },
    [logout, router],
  );

  // Handle Google OAuth 2.0 redirect callback one-time code or error
  useEffect(() => {
    const googleError = searchParams.get("google_error");
    if (googleError) {
      setError(googleError);
      return;
    }
    const googleCode = searchParams.get("google_code");
    if (!googleCode || exchangedCodeRef.current === googleCode) return;
    exchangedCodeRef.current = googleCode;

    setSubmitting(true);
    setError(null);
    void exchangeGoogleCode(googleCode)
      .then((user) => routeAuthenticatedUser(user))
      .catch((err) => {
        setError(err instanceof Error ? err.message : "Google sign-in failed.");
      })
      .finally(() => {
        setSubmitting(false);
      });
  }, [searchParams, exchangeGoogleCode, routeAuthenticatedUser]);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    clearSessionNotice();
    setSubmitting(true);
    try {
      const user = await login(email, password);
      await routeAuthenticatedUser(user);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign in failed.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleGoogleCredential = async (credential: string) => {
    setError(null);
    clearSessionNotice();
    setSubmitting(true);
    try {
      const user = await loginWithGoogle(credential);
      await routeAuthenticatedUser(user);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Google sign-in failed.");
    } finally {
      setSubmitting(false);
    }
  };

  const fillDemo = () => {
    setEmail("arjun@twiggy.local");
    setPassword("TwiggyPass123!");
    setError(null);
  };

  const statusNotice = sessionNotice || reasonToBanner(searchParams.get("reason"));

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
            Sign in with your email and password or continue with Google.
          </p>
        </div>

        {statusNotice && !error && (
          <div className="info-banner" role="status" data-testid="session-status-banner">
            {statusNotice}
          </div>
        )}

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

        <div className="auth-divider" aria-hidden="true">
          <span>or continue with</span>
        </div>

        <GoogleSignInButton
          mode="signin"
          disabled={submitting}
          onCredential={handleGoogleCredential}
          onError={(msg) => setError(msg)}
        />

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

export default function LoginPage() {
  return (
    <Suspense
      fallback={
        <main className="auth-stage">
          <section className="surface-card auth-card">
            <p className="muted-copy">Loading sign in…</p>
          </section>
        </main>
      }
    >
      <LoginPageInner />
    </Suspense>
  );
}
