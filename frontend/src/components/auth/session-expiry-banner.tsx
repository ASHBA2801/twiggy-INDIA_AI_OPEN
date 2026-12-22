"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/hooks/use-auth";
import { ClockIcon } from "@/components/customer/icons";

function formatCountdown(totalSeconds: number): string {
  const safe = Math.max(0, totalSeconds);
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

export function SessionExpiryBanner() {
  const { isAuthenticated, sessionWarningSeconds, refreshSession, logout } = useAuth();
  const router = useRouter();
  const [extending, setExtending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!isAuthenticated || sessionWarningSeconds === null || sessionWarningSeconds <= 0) {
    return null;
  }

  const handleExtend = async () => {
    setExtending(true);
    setError(null);
    try {
      await refreshSession();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not extend session.");
    } finally {
      setExtending(false);
    }
  };

  return (
    <div
      className="session-expiry-banner"
      role="alert"
      aria-live="polite"
      data-testid="session-expiry-banner"
    >
      <div className="session-expiry-banner-copy">
        <ClockIcon size={16} />
        <span>
          Your session expires in{" "}
          <strong className="num">{formatCountdown(sessionWarningSeconds)}</strong>.
          {error ? ` ${error}` : " Extend to stay signed in without losing your work."}
        </span>
      </div>
      <div className="session-expiry-banner-actions">
        <button
          type="button"
          className="btn-primary"
          disabled={extending}
          onClick={() => void handleExtend()}
          style={{ minHeight: 34, padding: "0 14px", fontSize: 12.5 }}
        >
          {extending ? "Extending…" : "Extend Session"}
        </button>
        <button
          type="button"
          className="btn-secondary"
          onClick={() => {
            void logout().finally(() => router.push("/login?reason=signed_out"));
          }}
          style={{ minHeight: 34, padding: "0 12px", fontSize: 12.5 }}
        >
          Sign out
        </button>
      </div>
    </div>
  );
}
