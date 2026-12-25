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
  ApiError,
  apiFetch,
  getStoredSessionMeta,
  getStoredToken,
  getStoredUserSnapshot,
  SESSION_EXPIRED_EVENT,
  setStoredSessionMeta,
  setStoredToken,
  setStoredUserSnapshot,
  TOKEN_STORAGE_KEY,
  type SessionExpiredEventDetail,
} from "@/lib/api";
import { clearBrowserCaches, clientCache } from "@/lib/cache";
import type {
  AccountType,
  AuthProviderKind,
  AuthState,
  AuthUser,
  DeliveryPartnerRegisterInput,
  RestaurantMembershipRole,
  RestaurantOwnerRegisterInput,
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
const SERVER_ACTIVITY_TOUCH_INTERVAL_MS = 5 * 60_000; // Slide server idle window every 5 min while active
const VISIBILITY_REFRESH_INTERVAL_MS = 60_000;
const REFRESH_RETRY_DELAYS_MS = [300, 800];
const SESSION_CHANNEL_NAME = "twiggy:session";
const PUBLIC_PATHS = new Set([
  "/",
  "/login",
  "/register",
  "/register/delivery-partner",
  "/register/restaurant-owner",
  "/offline",
]);

function waitMs(ms: number): Promise<void> {
  return new Promise((resolve) => {
    setTimeout(resolve, ms);
  });
}

function isTransientAuthError(err: unknown): boolean {
  if (err instanceof ApiError) {
    return err.status >= 500 || err.status === 429 || err.status === 408;
  }
  return true;
}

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
  registerDeliveryPartner: async () => {
    throw new Error("AuthProvider not mounted");
  },
  registerRestaurantOwner: async () => {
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
  const verifyingExpiryRef = useRef(false);
  const lastServerTouchMsRef = useRef<number>(0);
  const serverTouchInFlightRef = useRef<boolean>(false);
  const pathnameRef = useRef(pathname);
  const routerRef = useRef(router);

  useEffect(() => {
    tokenRef.current = token;
  }, [token]);

  useEffect(() => {
    sessionRef.current = session;
  }, [session]);

  useEffect(() => {
    pathnameRef.current = pathname;
  }, [pathname]);

  useEffect(() => {
    routerRef.current = router;
  }, [router]);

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
      setStoredUserSnapshot(null);
      setToken(null);
      setUser(null);
      setSession(null);
      setSessionWarningSeconds(null);
      lastServerTouchMsRef.current = 0;
      verifyingExpiryRef.current = false;
      if (options?.notice) {
        setSessionNotice(options.notice);
      }
      await clearBrowserCaches({ clearUserStorage: true });
      if (options?.redirectToLoginReason && !PUBLIC_PATHS.has(pathnameRef.current)) {
        routerRef.current.replace(`/login?reason=${encodeURIComponent(options.redirectToLoginReason)}`);
      }
    },
    [],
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
      setStoredUserSnapshot(mappedUser);
      setToken(res.access_token);
      setUser(mappedUser);
      setSession(mappedSession);
      setSessionWarningSeconds(null);
      setSessionNotice(null);
      lastServerTouchMsRef.current = Date.now();
      handlingExpiryRef.current = false;
      verifyingExpiryRef.current = false;
      broadcastSessionEvent(broadcastType);
      return mappedUser;
    },
    [broadcastSessionEvent],
  );

  const refreshUser = useCallback(async (): Promise<void> => {
    const stored = getStoredToken();
    if (!stored) {
      setUser(null);
      setToken(null);
      setSession(null);
      setSessionWarningSeconds(null);
      setStoredUserSnapshot(null);
      setIsLoading(false);
      return;
    }

    let lastErr: unknown = null;
    for (let attempt = 0; attempt <= REFRESH_RETRY_DELAYS_MS.length; attempt += 1) {
      try {
        const dto = await apiFetch<ServerUserDto>("/api/auth/me", { token: stored });
        if (getStoredToken() !== stored) {
          return;
        }
        const mappedUser = mapUser(dto);
        const mappedSession = dto.session
          ? mapSessionDto(dto.session)
          : getStoredSessionMeta();
        setToken(stored);
        setUser(mappedUser);
        setSession(mappedSession);
        setStoredSessionMeta(mappedSession);
        setStoredUserSnapshot(mappedUser);
        setSessionWarningSeconds(null);
        lastServerTouchMsRef.current = Date.now();
        handlingExpiryRef.current = false;
        setIsLoading(false);
        return;
      } catch (err) {
        lastErr = err;
        if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
          if (getStoredToken() === stored) {
            await clearLocalSessionState();
          }
          setIsLoading(false);
          return;
        }
        if (attempt < REFRESH_RETRY_DELAYS_MS.length && isTransientAuthError(err)) {
          await waitMs(REFRESH_RETRY_DELAYS_MS[attempt]);
          continue;
        }
        break;
      }
    }

    // Transient network/5xx error after retries: keep stored session & restore snapshot so refresh never logs user out
    if (lastErr !== null && getStoredToken() === stored) {
      const snapshot = getStoredUserSnapshot();
      const cachedSession = getStoredSessionMeta();
      setToken(stored);
      if (snapshot) {
        setUser(snapshot);
      }
      if (cachedSession) {
        setSession(cachedSession);
      }
    }
    setIsLoading(false);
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

  const registerDeliveryPartner = useCallback(
    async (input: DeliveryPartnerRegisterInput): Promise<AuthUser> => {
      const res = await apiFetch<AuthResponseDto>("/api/auth/register/delivery-partner", {
        method: "POST",
        token: null,
        body: JSON.stringify({
          full_name: input.fullName,
          email: input.email,
          phone: input.phone,
          password: input.password,
          display_name: input.displayName ?? "",
          vehicle_label: input.vehicleLabel,
        }),
      });
      return applyAuthResponse(res, "LOGIN");
    },
    [applyAuthResponse],
  );

  const registerRestaurantOwner = useCallback(
    async (input: RestaurantOwnerRegisterInput): Promise<AuthUser> => {
      const res = await apiFetch<AuthResponseDto>("/api/auth/register/restaurant-owner", {
        method: "POST",
        token: null,
        body: JSON.stringify({
          full_name: input.fullName,
          email: input.email,
          phone: input.phone,
          password: input.password,
          restaurant_name: input.restaurantName,
          locality: input.locality,
          cuisine_tags: input.cuisineTags ?? [],
          fssai_license: input.fssaiLicense ?? "",
          cost_for_two: input.costForTwo ?? 500,
          is_pure_veg: input.isPureVeg ?? false,
        }),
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

  // Live session expiry watchdog + sliding idle-window tracking (local + server sync)
  useEffect(() => {
    if (!token || !session) {
      setSessionWarningSeconds(null);
      return;
    }

    let lastActivityTouchMs = Date.now();
    if (lastServerTouchMsRef.current === 0) {
      lastServerTouchMsRef.current = Date.now();
    }

    const syncServerActivity = (activeToken: string) => {
      if (serverTouchInFlightRef.current) return;
      serverTouchInFlightRef.current = true;
      void apiFetch<ServerUserDto>("/api/auth/me", { token: activeToken })
        .then((dto) => {
          if (getStoredToken() !== activeToken) return;
          lastServerTouchMsRef.current = Date.now();
          const mappedSession = dto.session ? mapSessionDto(dto.session) : null;
          if (mappedSession) {
            sessionRef.current = mappedSession;
            setSession(mappedSession);
            setStoredSessionMeta(mappedSession);
          }
          setStoredUserSnapshot(mapUser(dto));
        })
        .catch(() => {
          // 401 is handled by apiFetch SESSION_EXPIRED_EVENT; transient errors ignored silently
        })
        .finally(() => {
          serverTouchInFlightRef.current = false;
        });
    };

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

      const activeToken = tokenRef.current ?? getStoredToken();
      if (activeToken && now - lastServerTouchMsRef.current >= SERVER_ACTIVITY_TOUCH_INTERVAL_MS) {
        syncServerActivity(activeToken);
      }
    };

    const onVisibilityChange = () => {
      if (document.visibilityState !== "visible") return;
      const now = Date.now();
      if (now - lastServerTouchMsRef.current >= VISIBILITY_REFRESH_INTERVAL_MS) {
        void refreshUser();
      }
    };

    const activityEvents = ["pointerdown", "keydown", "touchstart", "scroll"] as const;
    for (const evt of activityEvents) {
      window.addEventListener(evt, recordActivity, { passive: true });
    }
    document.addEventListener("visibilitychange", onVisibilityChange);

    const timer = window.setInterval(() => {
      const remaining = computeRemainingSeconds(sessionRef.current);
      if (remaining === null) return;

      if (remaining <= 0) {
        if (!verifyingExpiryRef.current && !handlingExpiryRef.current) {
          verifyingExpiryRef.current = true;
          void refreshUser().finally(() => {
            verifyingExpiryRef.current = false;
          });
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
      document.removeEventListener("visibilitychange", onVisibilityChange);
      for (const evt of activityEvents) {
        window.removeEventListener(evt, recordActivity);
      }
    };
  }, [token, session?.sessionId, refreshUser]);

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
      registerDeliveryPartner,
      registerRestaurantOwner,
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
      registerDeliveryPartner,
      registerRestaurantOwner,
      refreshSession,
      logout,
      logoutAll,
      refreshUser,
    ],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
