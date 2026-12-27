import {
  buildClientCacheKey,
  clientCache,
  getInvalidationTagsForMutation,
} from "@/lib/cache";
import type { AuthUser, SessionInfo } from "@/types/auth";

export const TOKEN_STORAGE_KEY = "twiggy:access_token";
export const SESSION_META_STORAGE_KEY = "twiggy:session_meta";
export const USER_SNAPSHOT_STORAGE_KEY = "twiggy:user_snapshot";
export const SESSION_EXPIRED_EVENT = "twiggy:session-expired";

export interface SessionExpiredEventDetail {
  reason: string;
  message: string;
}

export class ApiError extends Error {
  status: number;
  sessionStatus?: string;

  constructor(status: number, message: string, sessionStatus?: string) {
    super(message);
    this.status = status;
    this.sessionStatus = sessionStatus;
  }
}

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_STORAGE_KEY);
}

export function setStoredToken(token: string | null): void {
  if (typeof window === "undefined") return;
  if (token) window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
  else window.localStorage.removeItem(TOKEN_STORAGE_KEY);
}

export function getStoredSessionMeta(): SessionInfo | null {
  if (typeof window === "undefined") return null;
  const raw = window.localStorage.getItem(SESSION_META_STORAGE_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as SessionInfo;
  } catch {
    return null;
  }
}

export function setStoredSessionMeta(session: SessionInfo | null): void {
  if (typeof window === "undefined") return;
  if (session) {
    window.localStorage.setItem(SESSION_META_STORAGE_KEY, JSON.stringify(session));
  } else {
    window.localStorage.removeItem(SESSION_META_STORAGE_KEY);
  }
}

export function getStoredUserSnapshot(): AuthUser | null {
  if (typeof window === "undefined") return null;
  const raw = window.localStorage.getItem(USER_SNAPSHOT_STORAGE_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as AuthUser;
  } catch {
    return null;
  }
}

export function setStoredUserSnapshot(user: AuthUser | null): void {
  if (typeof window === "undefined") return;
  if (user) {
    window.localStorage.setItem(USER_SNAPSHOT_STORAGE_KEY, JSON.stringify(user));
  } else {
    window.localStorage.removeItem(USER_SNAPSHOT_STORAGE_KEY);
  }
}

export function emitSessionExpired(reason: string, message: string): void {
  if (typeof window === "undefined") return;
  window.dispatchEvent(
    new CustomEvent<SessionExpiredEventDetail>(SESSION_EXPIRED_EVENT, {
      detail: { reason, message },
    }),
  );
}

const PUBLIC_AUTH_PATHS = new Set([
  "/api/auth/login",
  "/api/auth/register",
  "/api/auth/google",
  "/api/auth/google/exchange",
  "/api/auth/providers",
]);

export interface ApiFetchOptions extends RequestInit {
  onDelta?: (delta: string) => void;
  token?: string | null;
  /** Opt-in client TTL cache duration in ms (GET requests only). */
  cacheTtlMs?: number;
  /** Semantic invalidation tags for client cache entries. */
  cacheTags?: string[];
  /** Skip cached response and force a fresh network fetch. */
  bypassCache?: boolean;
}

export async function apiFetch<T>(
  path: string,
  options: ApiFetchOptions = {},
): Promise<T> {
  const {
    token,
    headers,
    cacheTtlMs,
    cacheTags,
    bypassCache = false,
    onDelta,
    ...rest
  } = options;
  const method = (rest.method ?? "GET").toUpperCase();
  const resolvedToken = token !== undefined ? token : getStoredToken();
  const isCacheableGet =
    method === "GET" && typeof cacheTtlMs === "number" && cacheTtlMs > 0;
  const cacheKey = isCacheableGet ? buildClientCacheKey(path, resolvedToken) : null;

  if (isCacheableGet && cacheKey && !bypassCache) {
    const fresh = clientCache.getFresh<T>(cacheKey);
    if (fresh !== undefined) {
      return fresh;
    }
    const existingFlight = clientCache.getInFlight<T>(cacheKey);
    if (existingFlight) {
      return existingFlight;
    }
  }

  const staleEntry =
    isCacheableGet && cacheKey && !bypassCache
      ? clientCache.getStale<T>(cacheKey)
      : undefined;

  const requestPromise = (async (): Promise<T> => {
    const reqHeaders: Record<string, string> = {
      "Content-Type": "application/json",
      ...(resolvedToken ? { Authorization: `Bearer ${resolvedToken}` } : {}),
      ...(staleEntry?.etag ? { "If-None-Match": staleEntry.etag } : {}),
      ...((headers as Record<string, string> | undefined) ?? {}),
    };

    const res = await fetch(path, {
      ...rest,
      method,
      headers: reqHeaders,
    });

    if (res.status === 304 && staleEntry && cacheKey && cacheTtlMs) {
      clientCache.touch(cacheKey, cacheTtlMs, res.headers.get("etag") ?? staleEntry.etag);
      return staleEntry.value;
    }

    if (res.status === 204) {
      if (method !== "GET") {
        const inv = getInvalidationTagsForMutation(path);
        if (inv.clearAll) clientCache.clear();
        else if (inv.tags.length > 0) clientCache.invalidateTags(inv.tags);
      }
      return undefined as T;
    }

    const isJson = (res.headers.get("content-type") ?? "").includes("application/json");
    if (res.ok && onDelta && res.headers.get("content-type")?.includes("application/x-ndjson")) {
      const reader = res.body?.pipeThrough(new TextDecoderStream()).getReader();
      if (!reader) throw new Error("Missing chat stream");
      let buffer = "";
      try {
        while (true) {
          const { done, value } = await reader.read();
          if (done) throw new Error("Chat stream ended early");
          const lines = (buffer + value).split("\n");
          buffer = lines.pop() ?? "";
          for (const line of lines) {
            const event = JSON.parse(line);
            if (event.result) return event.result as T;
            onDelta(event.delta);
          }
        }
      } finally {
        reader.releaseLock();
      }
    }
    const body = isJson ? await res.json() : null;

    if (!res.ok) {
      const detail =
        body && typeof body === "object" && "detail" in body
          ? String((body as { detail: unknown }).detail)
          : `Request failed (${res.status})`;
      const sessionStatus = res.headers.get("x-session-status") ?? undefined;
      if (
        res.status === 401 &&
        resolvedToken &&
        resolvedToken === getStoredToken() &&
        !PUBLIC_AUTH_PATHS.has(path) &&
        !path.startsWith("/api/auth/logout")
      ) {
        emitSessionExpired(sessionStatus ?? "expired", detail);
      }
      throw new ApiError(res.status, detail, sessionStatus);
    }

    if (method !== "GET") {
      const inv = getInvalidationTagsForMutation(path);
      if (inv.clearAll) clientCache.clear();
      else if (inv.tags.length > 0) clientCache.invalidateTags(inv.tags);
    } else if (isCacheableGet && cacheKey && cacheTtlMs) {
      clientCache.set(cacheKey, body as T, {
        ttlMs: cacheTtlMs,
        tags: cacheTags,
        etag: res.headers.get("etag"),
      });
    }

    return body as T;
  })();

  if (isCacheableGet && cacheKey && !bypassCache) {
    clientCache.setInFlight(cacheKey, requestPromise);
    requestPromise.finally(() => clientCache.clearInFlight(cacheKey));
  }

  return requestPromise;
}

export function getOrderWebSocketUrl(orderId: string, token: string): string {
  const configured = process.env.NEXT_PUBLIC_BACKEND_WS_URL;
  if (configured) {
    return `${configured.replace(/\/$/, "")}/api/customer/orders/${orderId}/ws?token=${encodeURIComponent(token)}`;
  }
  if (typeof window === "undefined") {
    return `ws://127.0.0.1:8000/api/customer/orders/${orderId}/ws?token=${encodeURIComponent(token)}`;
  }
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  const host = window.location.hostname || "127.0.0.1";
  return `${proto}//${host}:8000/api/customer/orders/${orderId}/ws?token=${encodeURIComponent(token)}`;
}

export function getDeliveryLocationWebSocketUrl(token: string): string {
  const configured = process.env.NEXT_PUBLIC_BACKEND_WS_URL;
  if (configured) {
    return `${configured.replace(/\/$/, "")}/api/delivery/location/ws?token=${encodeURIComponent(token)}`;
  }
  if (typeof window === "undefined") {
    return `ws://127.0.0.1:8000/api/delivery/location/ws?token=${encodeURIComponent(token)}`;
  }
  const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
  const host = window.location.hostname || "127.0.0.1";
  return `${proto}//${host}:8000/api/delivery/location/ws?token=${encodeURIComponent(token)}`;
}
