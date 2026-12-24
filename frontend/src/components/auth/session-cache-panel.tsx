"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { apiFetch } from "@/lib/api";
import {
  clearBrowserCaches,
  clientCache,
  getServiceWorkerCacheStats,
  type ClientCacheStats,
  type ServiceWorkerCacheStats,
} from "@/lib/cache";
import { useAuth } from "@/hooks/use-auth";
import { useCart } from "@/providers/cart-provider";
import { mapSessionDto, type ServerSessionDto } from "@/providers/auth-provider";
import type { SessionInfo } from "@/types/auth";
import { ClockIcon, RotateCcwIcon, ShieldCheckIcon } from "@/components/customer/icons";

interface ServerCacheStatusDto {
  user_cached_entries: number;
  user_namespaces: Record<string, number>;
  catalog_cached_entries: number;
  owned_restaurant_cached_entries: Record<string, number>;
  default_ttl_seconds: number;
  max_entries: number;
  hit_rate_pct: number;
  hits: number;
  misses: number;
  invalidations: number;
}

interface ClearServerCacheDto {
  scope: string;
  cleared_entries: number;
  cleared_namespaces: string[];
  cleared_at: string;
}

function formatDateTime(iso: string | undefined): string {
  if (!iso) return "—";
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return iso;
  return dt.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatDuration(seconds: number): string {
  const safe = Math.max(0, Math.floor(seconds));
  const days = Math.floor(safe / 86400);
  const hrs = Math.floor((safe % 86400) / 3600);
  const mins = Math.floor((safe % 3600) / 60);
  const secs = safe % 60;
  if (days > 0) return `${days}d ${hrs}h`;
  if (hrs > 0) return `${hrs}h ${mins}m`;
  if (mins > 0) return `${mins}m ${String(secs).padStart(2, "0")}s`;
  return `${secs}s`;
}

function authProviderLabel(provider: string | undefined): string {
  if (provider === "HYBRID") return "Email & Password + Google";
  if (provider === "GOOGLE") return "Google Sign-In";
  return "Email & Password";
}

export function SessionCachePanel() {
  const router = useRouter();
  const { user, token, session, refreshSession, logoutAll, refreshUser } = useAuth();
  const { refreshCart, refreshAddresses, showToast } = useCart();

  const [sessions, setSessions] = useState<SessionInfo[]>([]);
  const [loadingSessions, setLoadingSessions] = useState(true);
  const [extending, setExtending] = useState(false);
  const [revokingId, setRevokingId] = useState<string | null>(null);
  const [loggingOutAll, setLoggingOutAll] = useState(false);

  const [clientStats, setClientStats] = useState<ClientCacheStats>(() =>
    clientCache.getStats(),
  );
  const [swStats, setSwStats] = useState<ServiceWorkerCacheStats>({
    supported: false,
    caches: [],
    totalEntries: 0,
  });
  const [serverStats, setServerStats] = useState<ServerCacheStatusDto | null>(null);
  const [clearingScope, setClearingScope] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [nowMs, setNowMs] = useState<number>(() => Date.now());

  const loadSessions = useCallback(async () => {
    if (!token) return;
    setLoadingSessions(true);
    try {
      const list = await apiFetch<ServerSessionDto[]>("/api/auth/sessions", { token });
      setSessions(list.map(mapSessionDto));
    } catch {
      // Non-fatal
    } finally {
      setLoadingSessions(false);
    }
  }, [token]);

  const loadCacheStats = useCallback(async () => {
    setClientStats(clientCache.getStats());
    const sw = await getServiceWorkerCacheStats();
    setSwStats(sw);
    if (!token) return;
    try {
      const srv = await apiFetch<ServerCacheStatusDto>("/api/cache/status", { token });
      setServerStats(srv);
    } catch {
      // Non-fatal
    }
  }, [token]);

  useEffect(() => {
    void loadSessions();
    void loadCacheStats();
  }, [loadSessions, loadCacheStats]);

  // Tick remaining session countdown every second
  useEffect(() => {
    const id = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, []);

  const currentRemainingSeconds = (() => {
    if (!session) return null;
    const absMs = Date.parse(session.expiresAt);
    const idleMs = Date.parse(session.idleExpiresAt);
    const effectiveMs = Math.min(
      Number.isFinite(absMs) ? absMs : Number.POSITIVE_INFINITY,
      Number.isFinite(idleMs) ? idleMs : Number.POSITIVE_INFINITY,
    );
    if (!Number.isFinite(effectiveMs)) return null;
    return Math.max(0, Math.floor((effectiveMs - nowMs) / 1000));
  })();

  const handleExtendSession = async () => {
    setExtending(true);
    setFeedback(null);
    try {
      await refreshSession();
      await loadSessions();
      showToast("Session extended and token rotated");
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : "Could not extend session.");
    } finally {
      setExtending(false);
    }
  };

  const handleRevokeSession = async (sessionId: string, isCurrent: boolean) => {
    if (!token) return;
    setRevokingId(sessionId);
    setFeedback(null);
    try {
      await apiFetch(`/api/auth/sessions/${encodeURIComponent(sessionId)}`, {
        method: "DELETE",
        token,
      });
      if (isCurrent) {
        router.push("/login?reason=revoked");
        return;
      }
      await loadSessions();
      showToast("Session revoked");
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : "Could not revoke session.");
    } finally {
      setRevokingId(null);
    }
  };

  const handleLogoutAll = async () => {
    setLoggingOutAll(true);
    try {
      await logoutAll(false);
      router.push("/login?reason=signed_out");
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : "Could not sign out all devices.");
      setLoggingOutAll(false);
    }
  };

  const handleClearCache = async (scope: "user" | "catalog" | "all") => {
    if (!token) return;
    setClearingScope(scope);
    setFeedback(null);
    try {
      const serverRes = await apiFetch<ClearServerCacheDto>("/api/cache/clear", {
        method: "POST",
        token,
        body: JSON.stringify({ scope }),
      });
      let clientCleared = 0;
      let swClearedCount = 0;
      if (scope === "catalog") {
        clientCleared = clientCache.invalidateTags(["catalog", "auth-providers"]);
      } else {
        const browserRes = await clearBrowserCaches({
          includeServiceWorkerShell: scope === "all",
          clearUserStorage: false,
        });
        clientCleared = browserRes.clientEntriesCleared;
        swClearedCount = browserRes.swCachesCleared.length;
      }

      if (scope !== "catalog") {
        await Promise.all([refreshUser(), refreshCart(), refreshAddresses()]);
      }
      await loadCacheStats();

      const msg =
        scope === "catalog"
          ? `Refreshed menu & restaurant caches (${serverRes.cleared_entries} server, ${clientCleared} client).`
          : `Cleared ${serverRes.cleared_entries} server, ${clientCleared} client, and ${swClearedCount} browser cache bucket(s).`;
      setFeedback(msg);
      showToast("Caches cleared");
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : "Could not clear caches.");
    } finally {
      setClearingScope(null);
    }
  };

  return (
    <div className="session-cache-stack">
      <section className="surface-card session-panel" data-testid="session-management-section">
        <div className="session-panel-head">
          <div>
            <h2 style={{ margin: 0, fontSize: 18, display: "flex", alignItems: "center", gap: 8 }}>
              <ShieldCheckIcon size={18} />
              <span>Sessions &amp; Sign-In Security</span>
            </h2>
            <p className="muted-copy" style={{ marginTop: 4, fontSize: 13.5 }}>
              Signed in via <strong>{authProviderLabel(user?.authProvider)}</strong>. Sessions expire
              automatically after inactivity or at their absolute expiry time.
            </p>
          </div>
          <div className="session-panel-actions">
            <button
              type="button"
              className="btn-primary"
              data-testid="extend-session-btn"
              disabled={extending || !session}
              onClick={() => void handleExtendSession()}
              style={{ minHeight: 38, fontSize: 13 }}
            >
              <ClockIcon size={15} />
              {extending ? "Extending…" : "Extend Session"}
            </button>
            <button
              type="button"
              className="btn-danger"
              data-testid="logout-all-btn"
              disabled={loggingOutAll}
              onClick={() => void handleLogoutAll()}
              style={{ minHeight: 38, fontSize: 13 }}
            >
              {loggingOutAll ? "Signing out…" : "Sign out all devices"}
            </button>
          </div>
        </div>

        {session && (
          <div className="session-meta-grid">
            <div className="session-meta-cell">
              <span className="session-meta-label">Current Method</span>
              <strong>{session.authMethod === "GOOGLE" ? "Google OAuth" : "Email & Password"}</strong>
            </div>
            <div className="session-meta-cell">
              <span className="session-meta-label">Time Remaining</span>
              <strong className="num" data-testid="session-remaining-countdown">
                {currentRemainingSeconds !== null ? formatDuration(currentRemainingSeconds) : "Active"}
              </strong>
            </div>
            <div className="session-meta-cell">
              <span className="session-meta-label">Idle Timeout</span>
              <strong className="num">{formatDuration(session.idleTimeoutSeconds)}</strong>
            </div>
            <div className="session-meta-cell">
              <span className="session-meta-label">Hard Expiry</span>
              <strong className="num">{formatDateTime(session.expiresAt)}</strong>
            </div>
          </div>
        )}

        <div className="session-list-wrap">
          <div className="session-list-head">
            <h3 style={{ margin: 0, fontSize: 14.5 }}>Active Sessions ({sessions.length})</h3>
            <button
              type="button"
              className="btn-ghost"
              onClick={() => void loadSessions()}
              style={{ minHeight: 32, padding: "0 10px", fontSize: 12.5 }}
            >
              <RotateCcwIcon size={14} />
              Refresh
            </button>
          </div>

          {loadingSessions ? (
            <p className="muted-copy" style={{ fontSize: 13 }}>
              Loading active sessions…
            </p>
          ) : sessions.length === 0 ? (
            <p className="muted-copy" style={{ fontSize: 13 }}>
              No active server sessions found.
            </p>
          ) : (
            <ul className="session-list" data-testid="active-sessions-list">
              {sessions.map((item) => (
                <li key={item.sessionId} className="session-row">
                  <div className="session-row-info">
                    <div className="session-row-title">
                      <strong>{item.deviceLabel}</strong>
                      <span className="session-method-pill">
                        {item.authMethod === "GOOGLE" ? "Google" : "Password"}
                      </span>
                      {item.isCurrent && (
                        <span className="session-current-pill">Current device</span>
                      )}
                    </div>
                    <div className="session-row-meta num">
                      <span>Last active: {formatDateTime(item.lastActivityAt)}</span>
                      <span>·</span>
                      <span>Expires: {formatDateTime(item.expiresAt)}</span>
                    </div>
                  </div>
                  {!item.isCurrent && (
                    <button
                      type="button"
                      className="btn-secondary"
                      disabled={revokingId === item.sessionId}
                      onClick={() => void handleRevokeSession(item.sessionId, item.isCurrent)}
                      style={{ minHeight: 34, padding: "0 12px", fontSize: 12.5 }}
                    >
                      {revokingId === item.sessionId ? "Revoking…" : "Revoke"}
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      </section>

      <section className="surface-card cache-panel" data-testid="cache-management-section">
        <div className="session-panel-head">
          <div>
            <h2 style={{ margin: 0, fontSize: 18 }}>Cache &amp; Storage Management</h2>
            <p className="muted-copy" style={{ marginTop: 4, fontSize: 13.5 }}>
              Inspect and clear client API cache, browser PWA storage, and server-side catalog/profile
              caches. Clearing caches keeps you signed in and forces fresh data on the next load.
            </p>
          </div>
          <button
            type="button"
            className="btn-ghost"
            onClick={() => void loadCacheStats()}
            style={{ minHeight: 34, padding: "0 10px", fontSize: 12.5 }}
          >
            <RotateCcwIcon size={14} />
            Refresh stats
          </button>
        </div>

        <div className="cache-stats-grid">
          <div className="session-meta-cell">
            <span className="session-meta-label">Client API Cache</span>
            <strong className="num" data-testid="client-cache-count">
              {clientStats.entries} cached · {clientStats.hitRatePct}% hit
            </strong>
            <span className="cache-sub-meta num">
              {clientStats.revalidated304} ETag 304 · {clientStats.invalidations} cleared
            </span>
          </div>

          <div className="session-meta-cell">
            <span className="session-meta-label">Browser / PWA Cache</span>
            <strong className="num" data-testid="sw-cache-count">
              {swStats.supported ? `${swStats.totalEntries} assets` : "Unavailable"}
            </strong>
            <span className="cache-sub-meta">
              {swStats.caches.length > 0
                ? swStats.caches.map((c) => `${c.name} (${c.count})`).join(" · ")
                : "Offline shell & media"}
            </span>
          </div>

          <div className="session-meta-cell">
            <span className="session-meta-label">Server Cache</span>
            <strong className="num" data-testid="server-cache-count">
              {serverStats
                ? `${serverStats.user_cached_entries} user · ${serverStats.catalog_cached_entries} catalog`
                : "—"}
            </strong>
            <span className="cache-sub-meta num">
              {serverStats
                ? `${serverStats.hit_rate_pct}% hit · TTL ${serverStats.default_ttl_seconds}s`
                : "TTL-bounded & auto-invalidated"}
            </span>
          </div>
        </div>

        {feedback && (
          <div className="info-banner" role="status" data-testid="cache-clear-feedback">
            {feedback}
          </div>
        )}

        <div className="cache-action-row">
          <button
            type="button"
            className="btn-secondary"
            data-testid="clear-user-cache-btn"
            disabled={clearingScope !== null}
            onClick={() => void handleClearCache("user")}
          >
            {clearingScope === "user" ? "Clearing…" : "Clear My Cache"}
          </button>
          <button
            type="button"
            className="btn-secondary"
            data-testid="clear-catalog-cache-btn"
            disabled={clearingScope !== null}
            onClick={() => void handleClearCache("catalog")}
          >
            {clearingScope === "catalog" ? "Refreshing…" : "Refresh Menus Cache"}
          </button>
          <button
            type="button"
            className="btn-primary"
            data-testid="clear-all-cache-btn"
            disabled={clearingScope !== null}
            onClick={() => void handleClearCache("all")}
          >
            {clearingScope === "all" ? "Clearing all…" : "Clear All Caches"}
          </button>
        </div>
      </section>
    </div>
  );
}
