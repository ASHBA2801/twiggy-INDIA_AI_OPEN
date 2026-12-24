"use client";

import { useEffect, useRef, useState } from "react";
import { apiFetch } from "@/lib/api";
import type { AuthProvidersConfig } from "@/types/auth";

interface GoogleCredentialResponse {
  credential?: string;
}

interface GoogleAccountsId {
  initialize: (config: {
    client_id: string;
    callback: (response: GoogleCredentialResponse) => void;
    auto_select?: boolean;
    cancel_on_tap_outside?: boolean;
  }) => void;
  renderButton: (
    parent: HTMLElement,
    options: {
      theme?: "outline" | "filled_blue" | "filled_black";
      size?: "large" | "medium" | "small";
      shape?: "rectangular" | "pill" | "circle" | "square";
      text?: "signin_with" | "signup_with" | "continue_with" | "signin";
      width?: number;
      logo_alignment?: "left" | "center";
    },
  ) => void;
}

function getGoogleAccountsId(): GoogleAccountsId | undefined {
  if (typeof window === "undefined") return undefined;
  const g = (
    window as unknown as { google?: { accounts?: { id?: GoogleAccountsId } } }
  ).google;
  return g?.accounts?.id;
}

interface ProvidersDto {
  password_enabled: boolean;
  google_enabled: boolean;
  google_client_id: string | null;
  google_oauth_redirect_enabled: boolean;
  session_ttl_seconds: number;
  idle_timeout_seconds: number;
}

const GIS_SCRIPT_SRC = "https://accounts.google.com/gsi/client";

function GoogleLogoSvg() {
  return (
    <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true">
      <path
        fill="#4285F4"
        d="M17.64 9.205c0-.639-.057-1.252-.164-1.841H9v3.481h4.844a4.14 4.14 0 0 1-1.796 2.716v2.259h2.908c1.702-1.567 2.684-3.875 2.684-6.615Z"
      />
      <path
        fill="#34A853"
        d="M9 18c2.43 0 4.467-.806 5.956-2.18l-2.908-2.259c-.806.54-1.837.86-3.048.86-2.344 0-4.328-1.584-5.036-3.711H.957v2.332A8.997 8.997 0 0 0 9 18Z"
      />
      <path
        fill="#FBBC05"
        d="M3.964 10.71A5.41 5.41 0 0 1 3.682 9c0-.593.102-1.17.282-1.71V4.958H.957A8.996 8.996 0 0 0 0 9c0 1.452.348 2.827.957 4.042l3.007-2.332Z"
      />
      <path
        fill="#EA4335"
        d="M9 3.58c1.321 0 2.508.454 3.44 1.345l2.582-2.58C13.463.891 11.426 0 9 0A8.997 8.997 0 0 0 .957 4.958L3.964 7.29C4.672 5.163 6.656 3.58 9 3.58Z"
      />
    </svg>
  );
}

export function GoogleSignInButton({
  mode = "signin",
  disabled = false,
  onCredential,
  onError,
}: {
  mode?: "signin" | "signup";
  disabled?: boolean;
  onCredential: (credential: string) => Promise<void>;
  onError?: (message: string) => void;
}) {
  const gisContainerRef = useRef<HTMLDivElement | null>(null);
  const callbackRef = useRef(onCredential);
  const errorRef = useRef(onError);
  callbackRef.current = onCredential;
  errorRef.current = onError;

  const [config, setConfig] = useState<AuthProvidersConfig>(() => {
    const envClientId = process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID?.trim() || null;
    return {
      passwordEnabled: true,
      googleEnabled: Boolean(envClientId),
      googleClientId: envClientId,
      googleOauthRedirectEnabled: false,
      sessionTtlSeconds: 31536000,
      idleTimeoutSeconds: 2592000,
    };
  });
  const [gisReady, setGisReady] = useState(false);
  const [gisFailed, setGisFailed] = useState(false);
  const [setupHintOpen, setSetupHintOpen] = useState(false);

  useEffect(() => {
    let active = true;
    apiFetch<ProvidersDto>("/api/auth/providers", {
      token: null,
      cacheTtlMs: 60_000,
      cacheTags: ["auth-providers"],
    })
      .then((dto) => {
        if (!active) return;
        const envClientId = process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID?.trim() || null;
        const clientId = dto.google_client_id || envClientId;
        setConfig({
          passwordEnabled: dto.password_enabled,
          googleEnabled: Boolean(clientId),
          googleClientId: clientId,
          googleOauthRedirectEnabled: dto.google_oauth_redirect_enabled,
          sessionTtlSeconds: dto.session_ttl_seconds,
          idleTimeoutSeconds: dto.idle_timeout_seconds,
        });
      })
      .catch(() => {
        // Keep env fallback quietly
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    const clientId = config.googleClientId;
    if (!clientId) return;

    let cancelled = false;
    const renderGisButton = () => {
      if (cancelled || !gisContainerRef.current) return;
      const gsi = getGoogleAccountsId();
      if (!gsi) return;

      gisContainerRef.current.innerHTML = "";
      const width = Math.min(
        360,
        Math.max(240, Math.floor(gisContainerRef.current.clientWidth || 340)),
      );
      gsi.initialize({
        client_id: clientId,
        callback: (response) => {
          if (!response.credential) {
            errorRef.current?.("Google did not return a sign-in credential. Please try again.");
            return;
          }
          void callbackRef.current(response.credential);
        },
        auto_select: false,
        cancel_on_tap_outside: true,
      });
      gsi.renderButton(gisContainerRef.current, {
        theme: "outline",
        size: "large",
        shape: "rectangular",
        text: mode === "signup" ? "signup_with" : "continue_with",
        width,
        logo_alignment: "center",
      });
      setGisReady(true);
    };

    if (getGoogleAccountsId()) {
      renderGisButton();
      return () => {
        cancelled = true;
      };
    }

    const existing = document.querySelector<HTMLScriptElement>(
      `script[src="${GIS_SCRIPT_SRC}"]`,
    );
    if (existing) {
      existing.addEventListener("load", renderGisButton);
      existing.addEventListener("error", () => {
        if (!cancelled) setGisFailed(true);
      });
      return () => {
        cancelled = true;
        existing.removeEventListener("load", renderGisButton);
      };
    }

    const script = document.createElement("script");
    script.src = GIS_SCRIPT_SRC;
    script.async = true;
    script.defer = true;
    script.onload = renderGisButton;
    script.onerror = () => {
      if (!cancelled) setGisFailed(true);
    };
    document.head.appendChild(script);

    return () => {
      cancelled = true;
    };
  }, [config.googleClientId, mode]);

  const label = mode === "signup" ? "Sign up with Google" : "Continue with Google";

  const handleFallbackClick = () => {
    if (config.googleClientId && config.googleOauthRedirectEnabled) {
      window.location.href = `/api/auth/google/start?redirect_to=${encodeURIComponent(
        mode === "signup" ? "/register" : "/login",
      )}`;
      return;
    }
    setSetupHintOpen((prev) => !prev);
  };

  return (
    <div className="google-auth-wrap" data-testid="google-auth-section">
      {config.googleClientId && !gisFailed && (
        <div
          ref={gisContainerRef}
          className={`google-gis-slot${gisReady ? " ready" : ""}${disabled ? " is-disabled" : ""}`}
          aria-label={label}
        />
      )}

      {(!config.googleClientId || gisFailed || !gisReady) && (
        <button
          type="button"
          className="btn-google"
          data-testid="google-login-btn"
          disabled={disabled}
          onClick={handleFallbackClick}
        >
          <GoogleLogoSvg />
          <span>{label}</span>
        </button>
      )}

      {config.googleClientId && config.googleOauthRedirectEnabled && gisReady && (
        <a
          href={`/api/auth/google/start?redirect_to=${encodeURIComponent(
            mode === "signup" ? "/register" : "/login",
          )}`}
          className="google-redirect-fallback-link"
        >
          Pop-up blocked? Sign in via Google redirect
        </a>
      )}

      {setupHintOpen && !config.googleClientId && (
        <div className="info-banner" role="status" data-testid="google-config-hint">
          Google sign-in is ready on the portal — configure <code>GOOGLE_CLIENT_ID</code> in{" "}
          <code>backend/.env</code> (or <code>NEXT_PUBLIC_GOOGLE_CLIENT_ID</code>) to activate live
          Google OAuth. Email and password sign-in works right above.
        </div>
      )}
    </div>
  );
}
