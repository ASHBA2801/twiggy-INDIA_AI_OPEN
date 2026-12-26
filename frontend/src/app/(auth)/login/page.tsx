"use client";

import { Suspense, useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useAuth } from "@/hooks/use-auth";
import { apiFetch, getStoredToken } from "@/lib/api";
import { GoogleSignInButton } from "@/components/auth/google-sign-in-button";
import type { AuthUser } from "@/types/auth";

const DEMO_PASSWORD_DEFAULT = "TwiggyPass123!";

interface DemoAccountItem {
  role: string;
  name: string;
  email: string;
  note?: string;
}

interface DemoAccountGroup {
  id: string;
  title: string;
  subtitle: string;
  accounts: DemoAccountItem[];
}

const DEMO_ACCOUNT_GROUPS: DemoAccountGroup[] = [
  {
    id: "admin",
    title: "Platform Admin (1)",
    subtitle: "Full platform oversight, users & AI controls",
    accounts: [
      { role: "Platform Admin", name: "Priya Nair", email: "admin@twiggy.local" },
    ],
  },
  {
    id: "customer",
    title: "Customer (1)",
    subtitle: "Browse, order, live tracking & Genie AI",
    accounts: [
      { role: "Customer", name: "Arjun Mehta", email: "arjun@twiggy.local" },
    ],
  },
  {
    id: "restaurant",
    title: "Restaurant — Dakshin Heritage Tiffin (3)",
    subtitle: "1 owner and 2 kitchen handlers",
    accounts: [
      { role: "Owner", name: "Raghavendra Rao", email: "owner.dakshin@twiggy.local", note: "Full kitchen & payouts" },
      { role: "Handler 1", name: "Kiran Shetty", email: "handler.kiran@twiggy.local", note: "Dosa & Hot Tawa Line" },
      { role: "Handler 2", name: "Divya Menon", email: "handler.divya@twiggy.local", note: "Packing & Dispatch" },
    ],
  },
  {
    id: "delivery",
    title: "Delivery Partners (2)",
    subtitle: "Dispatch queue, QR pickup & live navigation",
    accounts: [
      { role: "Delivery Partner 1", name: "Karthik Nair", email: "partner.karthik@twiggy.local" },
      { role: "Delivery Partner 2", name: "Rohan Deshmukh", email: "partner.rohan@twiggy.local" },
    ],
  },
  {
    id: "crm",
    title: "CRM Support Team (3)",
    subtitle: "1 manager and 2 relationship agents",
    accounts: [
      { role: "CRM Manager", name: "Ananya Rao", email: "crm.manager@twiggy.local", note: "Workload & legal referrals" },
      { role: "CRM Agent 1", name: "Vikram Nair", email: "crm.agent1@twiggy.local", note: "Escalated support queue" },
      { role: "CRM Agent 2", name: "Meenakshi Iyer", email: "crm.agent2@twiggy.local", note: "Escalated support queue" },
    ],
  },
];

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
  const [demoHint, setDemoHint] = useState<string | null>(null);
  const [demoCredentialsEnabled, setDemoCredentialsEnabled] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const exchangedCodeRef = useRef<string | null>(null);
  const passwordInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    let active = true;
    apiFetch<{ demo_credentials_enabled?: boolean }>("/api/auth/providers", {
      token: null,
      cacheTtlMs: 60_000,
      cacheTags: ["auth-providers"],
    })
      .then((dto) => {
        if (!active) return;
        if (typeof dto.demo_credentials_enabled === "boolean") {
          setDemoCredentialsEnabled(dto.demo_credentials_enabled);
        }
      })
      .catch(() => {
        // Keep default enabled hint when providers endpoint is temporarily unavailable
      });
    return () => {
      active = false;
    };
  }, []);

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
      } else if (user.accountType === "CUSTOMER_RELATIONSHIP_AGENT") {
        window.localStorage.setItem(`twiggy:last_workspace:${user.id}`, "SUPPORT_AGENT");
        router.push("/support-agent");
      } else if (user.accountType === "CUSTOMER_RELATIONSHIP_MANAGER") {
        window.localStorage.setItem(`twiggy:last_workspace:${user.id}`, "SUPPORT_MANAGER");
        router.push("/support-manager");
      } else {
        window.localStorage.setItem(`twiggy:last_workspace:${user.id}`, "CUSTOMER");
        let isAdmin = false;
        const freshToken = getStoredToken();
        if (freshToken) {
          try {
            const access = await apiFetch<{ is_admin?: boolean }>("/api/admin/access", {
              token: freshToken,
              cache: "no-store",
            });
            isAdmin = access?.is_admin === true;
          } catch {
            // Non-fatal; default to standard customer landing
          }
        }
        router.push(isAdmin ? "/admin" : "/restaurants");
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

  const fillDemoAccount = (demoEmail: string, roleLabel: string) => {
    setError(null);
    clearSessionNotice();
    setEmail(demoEmail);
    if (demoCredentialsEnabled) {
      setPassword(DEMO_PASSWORD_DEFAULT);
      setDemoHint(`Filled ${roleLabel} (${demoEmail}). Click Sign in to continue.`);
    } else {
      setPassword("");
      setDemoHint(`${roleLabel} email filled. Enter the deployment demo password to sign in.`);
      passwordInputRef.current?.focus();
    }
  };

  const statusNotice = demoHint || sessionNotice || reasonToBanner(searchParams.get("reason"));

  return (
    <main className="auth-stage">
      <div className="auth-login-layout">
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
                ref={passwordInputRef}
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
            onClick={() => fillDemoAccount("arjun@twiggy.local", "Demo Customer")}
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

        <aside
          className="surface-card demo-credentials-panel"
          data-testid="demo-roles-drawer"
          aria-label="Demo login credentials"
        >
          <div className="demo-panel-header">
            <div>
              <h2>Demo Credentials</h2>
              <p className="muted-copy" style={{ fontSize: 13, marginTop: 2 }}>
                Click any account to fill its login details.
              </p>
            </div>
            <div className="demo-password-badge">
              <span>Shared password</span>
              {demoCredentialsEnabled ? (
                <code className="num">{DEMO_PASSWORD_DEFAULT}</code>
              ) : (
                <span className="demo-password-custom">Configured via deployment env</span>
              )}
            </div>
          </div>

          <div className="demo-groups-list">
            {DEMO_ACCOUNT_GROUPS.map((group) => (
              <div key={group.id} className="demo-group">
                <div className="demo-group-head">
                  <strong>{group.title}</strong>
                  <span>{group.subtitle}</span>
                </div>
                <div className="demo-account-list">
                  {group.accounts.map((acct) => {
                    const testId = `fill-demo-${acct.email.split("@")[0].replace(/\./g, "-")}`;
                    const isSelected = email === acct.email;
                    return (
                      <button
                        key={acct.email}
                        type="button"
                        className={`demo-account-row${isSelected ? " is-selected" : ""}`}
                        data-testid={testId}
                        onClick={() => fillDemoAccount(acct.email, `${acct.role} · ${acct.name}`)}
                      >
                        <div className="demo-account-meta">
                          <div className="demo-account-title">
                            <span className="demo-account-role">{acct.role}</span>
                            <span className="demo-account-name">{acct.name}</span>
                          </div>
                          <code className="demo-account-email">{acct.email}</code>
                          {acct.note && <span className="demo-account-note">{acct.note}</span>}
                        </div>
                        <span className="demo-account-cta">{isSelected ? "Filled" : "Use"}</span>
                      </button>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>
        </aside>
      </div>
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
