"use client";

import {
  createContext,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { usePathname, useRouter } from "next/navigation";
import {
  apiFetch,
  getStoredSessionMeta,
  getStoredToken,
  SESSION_EXPIRED_EVENT,
  setStoredSessionMeta,
  setStoredToken,
  TOKEN_STORAGE_KEY,
  type SessionExpiredEventDetail,
} from "@/lib/api";
import { clearBrowserCaches, clientCache } from "@/lib/cache";
import type {
  AccountType,
  AuthProviderKind,
  AuthState,
  AuthUser,
  RestaurantMembershipRole,
  SessionInfo,
} from "@/types/auth";

interface ServerMembershipDto {
  restaurant_id: string;
  restaurant_name: string;
  role: RestaurantMembershipRole;
  station_label?: string;
  is_open?: boolean;
}

export interface ServerSessionDto {
  session_id: string;
  auth_method: "PASSWORD" | "GOOGLE";
  device_label: string;
  ip_address?: string;
  created_at: string;
  last_activity_at: string;
  expires_at: string;
  idle_expires_at: string;
  expires_in_seconds: number;
  idle_expires_in_seconds: number;
  idle_timeout_seconds: number;
  is_active?: boolean;
  is_current?: boolean;
}

interface ServerUserDto {
  id: string;
  email: string;
  full_name?: string;
  phone?: string;
  account_type: AccountType;
  auth_provider?: AuthProviderKind;
  avatar_url?: string;
  email_verified?: boolean;
  restaurant_memberships?: ServerMembershipDto[];
  session?: ServerSessionDto | null;
}

interface AuthResponseDto {
  access_token: string;
  token_type: string;
  session?: ServerSessionDto | null;
  user: ServerUserDto;
}

const SESSION_WARNING_THRESHOLD_SECONDS = 300; // Warn when <= 5 minutes left
const SESSION_CHANNEL_NAME = "twiggy:session";
const PUBLIC_PATHS = new Set(["/", "/login", "/register", "/offline"]);

export const mapSessionDto = (dto: ServerSessionDto): SessionInfo => ({
  sessionId: dto.session_id,
  authMethod: dto.auth_method,
  deviceLabel: dto.device_label,
  ipAddress: dto.ip_address ?? "",
  createdAt: dto.created_at,
  lastActivityAt: dto.last_activity_at,
  expiresAt: dto.expires_at,
  idleExpiresAt: dto.idle_expires_at,
  expiresInSeconds: dto.expires_in_seconds,
  idleExpiresInSeconds: dto.idle_expires_in_seconds,
  idleTimeoutSeconds: dto.idle_timeout_seconds,
  isActive: dto.is_active ?? true,
  isCurrent: dto.is_current ?? false,
});

const mapUser = (dto: ServerUserDto): AuthUser => ({
  id: dto.id,
  email: dto.email,
  fullName: dto.full_name ?? "",
  phone: dto.phone ?? "",
  accountType: dto.account_type,
  authProvider: dto.auth_provider ?? "PASSWORD",
  avatarUrl: dto.avatar_url ?? "",
  emailVerified: Boolean(dto.email_verified),
  restaurantMemberships: (dto.restaurant_memberships ?? []).map((m) => ({
    restaurantId: m.restaurant_id,
    restaurantName: m.restaurant_name,
    role: m.role,
    stationLabel: m.station_label ?? "General Kitchen",
    isOpen: m.is_open ?? true,
  })),
});

function computeRemainingSeconds(session: SessionInfo | null, nowMs = Date.now()): number | null {
  if (!session) return null;
  const absMs = Date.parse(session.expiresAt);
  const idleMs = Date.parse(session.idleExpiresAt);
  if (!Number.isFinite(absMs) && !Number.isFinite(idleMs)) return null;
  const effectiveMs = Math.min(
    Number.isFinite(absMs) ? absMs : Number.POSITIVE_INFINITY,
    Number.isFinite(idleMs) ? idleMs : Number.POSITIVE_INFINITY,
  );
  return Math.max(0, Math.floor((effectiveMs - nowMs) / 1000));
}

export const AuthContext = createContext<AuthState>({
  user: null,
  token: null,
  session: null,
  isAuthenticated: false,
  isLoading: true,
  sessionWarningSeconds: null,
  sessionNotice: null,
  clearSessionNotice: () => {},
  login: async () => {
    throw new Error("AuthProvider not mounted");
  },
  loginWithGoogle: async () => {
    throw new Error("AuthProvider not mounted");
  },
  exchangeGoogleCode: async () => {
    throw new Error("AuthProvider not mounted");
  },
  register: async () => {
    throw new Error("AuthProvider not mounted");
  },
  refreshSession: async () => null,
  logout: async () => {},
  logoutAll: async () => 0,
  refreshUser: async () => {},
});

/**
 * Real server-verified authentication & session lifecycle provider.
 * - Fails closed to unauthenticated when no valid server session exists.
 * - Tracks absolute + sliding idle session expiry, warns before expiry, and
 *   automatically purges client & Service Worker runtime caches on logout/expiry.
 * - Synchronizes session changes across browser tabs via BroadcastChannel + storage events.
 * - Never exposes any client-side method to change accountType.
 */
export function AuthProvider({
  children,
  initialUser = null,
}: {
  children: ReactNode;
  initialUser?: AuthUser | null;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const [user, setUser] = useState<AuthUser | null>(initialUser);
  const [token, setToken] = useState<string | null>(null);
  const [session, setSession] = useState<SessionInfo | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(initialUser === null);
  const [sessionWarningSeconds, setSessionWarningSeconds] = useState<number | null>(null);
  const [sessionNotice, setSessionNotice] = useState<string | null>(null);

  const tokenRef = useRef<string | null>(null);
  const sessionRef = useRef<SessionInfo | null>(null);
  const channelRef = useRef<BroadcastChannel | null>(null);
  const handlingExpiryRef = useRef(false);

  useEffect(() => {
    tokenRef.current = token;
  }, [token]);

  useEffect(() => {
    sessionRef.current = session;
  }, [session]);

  const broadcastSessionEvent = useCallback((type: "LOGIN" | "REFRESH" | "LOGOUT") => {
    try {
      channelRef.current?.postMessage({ type, ts: Date.now() });
    } catch {
      // BroadcastChannel may be unsupported or closed
    }
  }, []);

  const clearLocalSessionState = useCallback(
    async (options?: { notice?: string; redirectToLoginReason?: string }) => {
      setStoredToken(null);
      setStoredSessionMeta(null);
      setToken(null);
      setUser(null);
      setSession(null);
      setSessionWarningSeconds(null);
      if (options?.notice) {
        setSessionNotice(options.notice);
      }
      await clearBrowserCaches({ clearUserStorage: true });
      if (options?.redirectToLoginReason && !PUBLIC_PATHS.has(pathname)) {
        router.replace(`/login?reason=${encodeURIComponent(options.redirectToLoginReason)}`);
      }
    },
    [pathname, router],
  );

  const applyAuthResponse = useCallback(
    (res: AuthResponseDto, broadcastType: "LOGIN" | "REFRESH" = "LOGIN"): AuthUser => {
      clientCache.clear();
      const mappedUser = mapUser(res.user);
      const mappedSession = res.session
        ? mapSessionDto(res.session)
        : res.user.session
          ? mapSessionDto(res.user.session)
          : null;

      setStoredToken(res.access_token);
      setStoredSessionMeta(mappedSession);
      setToken(res.access_token);
      setUser(mappedUser);
      setSession(mappedSession);
      setSessionWarningSeconds(null);
      setSessionNotice(null);
      handlingExpiryRef.current = false;
      broadcastSessionEvent(broadcastType);
      return mappedUser;
    },
    [broadcastSessionEvent],
  );

  const refreshUser = useCallback(async () => {
    const stored = getStoredToken();
    if (!stored) {
      setUser(null);
      setToken(null);
      setSession(null);
      setSessionWarningSeconds(null);
      setIsLoading(false);
      return;
    }
    try {
      const dto = await apiFetch<ServerUserDto>("/api/auth/me", { token: stored });
      const mappedSession = dto.session
        ? mapSessionDto(dto.session)
        : getStoredSessionMeta();
      setToken(stored);
      setUser(mapUser(dto));
      setSession(mappedSession);
      setStoredSessionMeta(mappedSession);
      setSessionWarningSeconds(null);
    } catch {
      await clearLocalSessionState();
    } finally {
      setIsLoading(false);
    }
  }, [clearLocalSessionState]);

  useEffect(() => {
    if (initialUser !== null) {
      setIsLoading(false);
      return;
    }
    void refreshUser();
  }, [initialUser, refreshUser]);

  const login = useCallback(
    async (email: string, password: string): Promise<AuthUser> => {
      const res = await apiFetch<AuthResponseDto>("/api/auth/login", {
        method: "POST",
        token: null,
        body: JSON.stringify({ email, password }),
      });
      return applyAuthResponse(res, "LOGIN");
    },
    [applyAuthResponse],
  );

  const loginWithGoogle = useCallback(
    async (credential: string): Promise<AuthUser> => {
      const res = await apiFetch<AuthResponseDto>("/api/auth/google", {
        method: "POST",
        token: null,
        body: JSON.stringify({ credential }),
      });
      return applyAuthResponse(res, "LOGIN");
    },
    [applyAuthResponse],
  );

  const exchangeGoogleCode = useCallback(
    async (code: string): Promise<AuthUser> => {
      const res = await apiFetch<AuthResponseDto>("/api/auth/google/exchange", {
        method: "POST",
        token: null,
        body: JSON.stringify({ code }),
      });
      return applyAuthResponse(res, "LOGIN");
    },
    [applyAuthResponse],
  );

  const register = useCallback(
    async (fullName: string, email: string, password: string, phone = ""): Promise<AuthUser> => {
      const res = await apiFetch<AuthResponseDto>("/api/auth/register", {
        method: "POST",
        token: null,
        body: JSON.stringify({ full_name: fullName, email, password, phone }),
      });
      return applyAuthResponse(res, "LOGIN");
    },
    [applyAuthResponse],
  );

  const refreshSession = useCallback(async (): Promise<SessionInfo | null> => {
    const activeToken = tokenRef.current ?? getStoredToken();
    if (!activeToken) return null;
    const res = await apiFetch<AuthResponseDto>("/api/auth/session/refresh", {
      method: "POST",
      token: activeToken,
    });
    applyAuthResponse(res, "REFRESH");
    return res.session ? mapSessionDto(res.session) : null;
  }, [applyAuthResponse]);

  const logout = useCallback(
    async (options?: { reason?: string; skipServerCall?: boolean }): Promise<void> => {
      const activeToken = tokenRef.current ?? getStoredToken();
      if (activeToken && !options?.skipServerCall) {
        try {
          await apiFetch("/api/auth/logout", {
            method: "POST",
            token: activeToken,
          });
        } catch {
          // Best-effort server revocation; always clear local state & caches
        }
      }
      await clearLocalSessionState({
        notice: options?.reason,
      });
      broadcastSessionEvent("LOGOUT");
    },
    [broadcastSessionEvent, clearLocalSessionState],
  );

  const logoutAll = useCallback(
    async (keepCurrent = false): Promise<number> => {
      const activeToken = tokenRef.current ?? getStoredToken();
      if (!activeToken) return 0;
      const res = await apiFetch<{ revoked_count: number }>("/api/auth/logout-all", {
        method: "POST",
        token: activeToken,
        body: JSON.stringify({ keep_current: keepCurrent }),
      });
      if (!keepCurrent) {
        await clearLocalSessionState({
          notice: "Signed out of all active sessions.",
          redirectToLoginReason: "signed_out",
        });
        broadcastSessionEvent("LOGOUT");
      }
      return res.revoked_count;
    },
    [broadcastSessionEvent, clearLocalSessionState],
  );

  // Listen for 401 session-expired events emitted by apiFetch
  useEffect(() => {
    const onExpired = (event: Event) => {
      if (handlingExpiryRef.current) return;
      handlingExpiryRef.current = true;
      const detail = (event as CustomEvent<SessionExpiredEventDetail>).detail;
      const message =
        detail?.reason === "idle_expired"
          ? "Your session expired due to inactivity. Please sign in again."
          : detail?.reason === "revoked"
            ? "Your session was signed out or revoked. Please sign in again."
            : detail?.message || "Your session expired. Please sign in again.";
      void clearLocalSessionState({
        notice: message,
        redirectToLoginReason: detail?.reason ?? "session_expired",
      });
      broadcastSessionEvent("LOGOUT");
    };
    window.addEventListener(SESSION_EXPIRED_EVENT, onExpired);
    return () => window.removeEventListener(SESSION_EXPIRED_EVENT, onExpired);
  }, [broadcastSessionEvent, clearLocalSessionState]);

  // Cross-tab synchronization (BroadcastChannel + localStorage storage event)
  useEffect(() => {
    if (typeof window === "undefined") return;
    if ("BroadcastChannel" in window) {
      const channel = new BroadcastChannel(SESSION_CHANNEL_NAME);
      channelRef.current = channel;
      channel.onmessage = (event) => {
        const msg = event.data as { type?: string } | null;
        if (!msg?.type) return;
        if (msg.type === "LOGOUT") {
          void clearLocalSessionState({
            notice: "You were signed out in another tab.",
            redirectToLoginReason: "signed_out",
          });
        } else if (msg.type === "LOGIN" || msg.type === "REFRESH") {
          void refreshUser();
        }
      };
    }

    const onStorage = (event: StorageEvent) => {
      if (event.key !== TOKEN_STORAGE_KEY) return;
      if (!event.newValue && tokenRef.current) {
        void clearLocalSessionState({
          notice: "You were signed out in another tab.",
          redirectToLoginReason: "signed_out",
        });
      } else if (event.newValue && event.newValue !== tokenRef.current) {
        void refreshUser();
      }
    };
    window.addEventListener("storage", onStorage);

    return () => {
      window.removeEventListener("storage", onStorage);
      channelRef.current?.close();
      channelRef.current = null;
    };
  }, [clearLocalSessionState, refreshUser]);

  // Live session expiry watchdog + sliding idle-window tracking
  useEffect(() => {
    if (!token || !session) {
      setSessionWarningSeconds(null);
      return;
    }

    let lastActivityTouchMs = Date.now();
    const recordActivity = () => {
      const now = Date.now();
      if (now - lastActivityTouchMs < 15_000) return;
      lastActivityTouchMs = now;
      const cur = sessionRef.current;
      if (!cur) return;
      const absMs = Date.parse(cur.expiresAt);
      const nextIdleMs = Math.min(
        now + cur.idleTimeoutSeconds * 1000,
        Number.isFinite(absMs) ? absMs : now + cur.idleTimeoutSeconds * 1000,
      );
      const nextSession: SessionInfo = {
        ...cur,
        lastActivityAt: new Date(now).toISOString(),
        idleExpiresAt: new Date(nextIdleMs).toISOString(),
      };
      sessionRef.current = nextSession;
      setSession(nextSession);
      setStoredSessionMeta(nextSession);
    };

    const activityEvents = ["pointerdown", "keydown", "touchstart"] as const;
    for (const evt of activityEvents) {
      window.addEventListener(evt, recordActivity, { passive: true });
    }

    const timer = window.setInterval(() => {
      const remaining = computeRemainingSeconds(sessionRef.current);
      if (remaining === null) return;

      if (remaining <= 0) {
        if (!handlingExpiryRef.current) {
          handlingExpiryRef.current = true;
          void clearLocalSessionState({
            notice: "Your session expired. Please sign in again.",
            redirectToLoginReason: "session_expired",
          });
          broadcastSessionEvent("LOGOUT");
        }
        return;
      }

      if (remaining <= SESSION_WARNING_THRESHOLD_SECONDS) {
        setSessionWarningSeconds(remaining);
      } else {
        setSessionWarningSeconds(null);
      }
    }, 1000);

    return () => {
      window.clearInterval(timer);
      for (const evt of activityEvents) {
        window.removeEventListener(evt, recordActivity);
      }
    };
  }, [token, session?.sessionId, broadcastSessionEvent, clearLocalSessionState]);

  const clearSessionNotice = useCallback(() => setSessionNotice(null), []);

  const value = useMemo<AuthState>(
    () => ({
      user,
      token,
      session,
      isAuthenticated: user !== null,
      isLoading,
      sessionWarningSeconds,
      sessionNotice,
      clearSessionNotice,
      login,
      loginWithGoogle,
      exchangeGoogleCode,
      register,
      refreshSession,
      logout,
      logoutAll,
      refreshUser,
    }),
    [
      user,
      token,
      session,
      isLoading,
      sessionWarningSeconds,
      sessionNotice,
      clearSessionNotice,
      login,
      loginWithGoogle,
      exchangeGoogleCode,
      register,
      refreshSession,
      logout,
      logoutAll,
      refreshUser,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
