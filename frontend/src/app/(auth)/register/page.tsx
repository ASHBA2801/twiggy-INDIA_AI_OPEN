"use client";

import { Suspense, useEffect, useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useAuth } from "@/hooks/use-auth";
import { GoogleSignInButton } from "@/components/auth/google-sign-in-button";

function RegisterPageInner() {
  const { register, loginWithGoogle, exchangeGoogleCode } = useAuth();
  const router = useRouter();
  const searchParams = useSearchParams();
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const exchangedCodeRef = useRef<string | null>(null);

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
      .then(() => router.push("/restaurants"))
      .catch((err) => {
        setError(err instanceof Error ? err.message : "Google sign-up failed.");
      })
      .finally(() => {
        setSubmitting(false);
      });
  }, [searchParams, exchangeGoogleCode, router]);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await register(fullName, email, password, phone);
      router.push("/restaurants");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create account.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleGoogleCredential = async (credential: string) => {
    setError(null);
    setSubmitting(true);
    try {
      await loginWithGoogle(credential);
      router.push("/restaurants");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Google sign-up failed.");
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
          <h1>Create your account</h1>
          <p className="muted-copy" style={{ marginTop: 4, fontSize: 14 }}>
            Save addresses, dietary preferences, and order with Genie in seconds.
          </p>
        </div>

        {error && (
          <div className="error-banner" role="alert">
            {error}
          </div>
        )}

        <form onSubmit={(e) => void handleSubmit(e)} style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          <div className="field-group">
            <label htmlFor="reg-name">Full name</label>
            <input
              id="reg-name"
              type="text"
              className="field-input"
              required
              autoComplete="name"
              placeholder="Priya Nair"
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
            />
          </div>

          <div className="field-group">
            <label htmlFor="reg-email">Email</label>
            <input
              id="reg-email"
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
            <label htmlFor="reg-phone">Phone (optional)</label>
            <input
              id="reg-phone"
              type="tel"
              className="field-input"
              autoComplete="tel"
              placeholder="+91 98450 00000"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
            />
          </div>

          <div className="field-group">
            <label htmlFor="reg-password">Password</label>
            <input
              id="reg-password"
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

          <button type="submit" className="btn-primary" disabled={submitting} style={{ width: "100%" }}>
            {submitting ? "Creating account…" : "Create account"}
          </button>
        </form>

        <div className="auth-divider" aria-hidden="true">
          <span>or continue with</span>
        </div>

        <GoogleSignInButton
          mode="signup"
          disabled={submitting}
          onCredential={handleGoogleCredential}
          onError={(msg) => setError(msg)}
        />

        <p className="muted-copy" style={{ fontSize: 13.5, textAlign: "center" }}>
          Already have an account?{" "}
          <Link href="/login" style={{ color: "var(--brand)", fontWeight: 700 }}>
            Sign in
          </Link>
        </p>

        <div
          className="muted-copy"
          style={{
            fontSize: 12.5,
            textAlign: "center",
            paddingTop: 10,
            borderTop: "1px solid var(--border)",
          }}
        >
          Partner registration:{" "}
          <Link href="/register/restaurant-owner" style={{ color: "var(--brand)", fontWeight: 600 }}>
            Restaurant Owner
          </Link>
          {" · "}
          <Link href="/register/delivery-partner" style={{ color: "var(--brand)", fontWeight: 600 }}>
            Delivery Partner
          </Link>
        </div>
      </section>
    </main>
  );
}

export default function RegisterPage() {
  return (
    <Suspense
      fallback={
        <main className="auth-stage">
          <section className="surface-card auth-card">
            <p className="muted-copy">Loading registration…</p>
          </section>
        </main>
      }
    >
      <RegisterPageInner />
    </Suspense>
  );
}
