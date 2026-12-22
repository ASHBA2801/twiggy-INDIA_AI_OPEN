/**
 * Client-side TTL + ETag cache and browser/Service-Worker cache clearing manager.
 *
 * Security & freshness invariants:
 * - Every cached API response is keyed by a token fingerprint + request URL so
 *   accounts never share cached data in the same browser session.
 * - Mutating requests automatically invalidate related tags (`catalog`, `profile`,
 *   `addresses`, `sessions`, or full purge on `/api/auth/*`).
 * - Logout and session expiry wipe all in-memory API caches, `twiggy:cache:*`
 *   sessionStorage entries, and Service Worker runtime caches.
 */

export interface CacheEntry<T = unknown> {
  key: string;
  value: T;
  etag: string | null;
  tags: string[];
  createdAt: number;
  expiresAt: number;
}

export interface ClientCacheStats {
  entries: number;
  hits: number;
  misses: number;
  revalidated304: number;
  invalidations: number;
  hitRatePct: number;
  tags: Record<string, number>;
}

export interface ServiceWorkerCacheStats {
  supported: boolean;
  caches: Array<{ name: string; count: number }>;
  totalEntries: number;
}

const MAX_CACHE_ENTRIES = 128;
const CACHE_STORAGE_PREFIX = "twiggy:cache:";

export class ClientCacheStore {
  private readonly entries = new Map<string, CacheEntry>();
  private readonly inFlight = new Map<string, Promise<unknown>>();
  private hits = 0;
  private misses = 0;
  private revalidated304 = 0;
  private invalidations = 0;
  private readonly maxEntries: number;

  constructor(maxEntries = MAX_CACHE_ENTRIES) {
    this.maxEntries = Math.max(16, maxEntries);
  }

  getFresh<T>(key: string, now = Date.now()): T | undefined {
    const entry = this.entries.get(key);
    if (!entry) {
      this.misses += 1;
      return undefined;
    }
    if (entry.expiresAt <= now) {
      this.misses += 1;
      return undefined;
    }
    // LRU touch
    this.entries.delete(key);
    this.entries.set(key, entry);
    this.hits += 1;
    return entry.value as T;
  }

  getStale<T>(key: string): CacheEntry<T> | undefined {
    return this.entries.get(key) as CacheEntry<T> | undefined;
  }

  set<T>(
    key: string,
    value: T,
    options: { ttlMs: number; tags?: string[]; etag?: string | null },
    now = Date.now(),
  ): void {
    const ttlMs = Math.max(0, options.ttlMs);
    if (ttlMs === 0) {
      this.delete(key);
      return;
    }
    const entry: CacheEntry<T> = {
      key,
      value,
      etag: options.etag ?? null,
      tags: Array.from(new Set(options.tags ?? [])),
      createdAt: now,
      expiresAt: now + ttlMs,
    };
    this.entries.delete(key);
    this.entries.set(key, entry);

    while (this.entries.size > this.maxEntries) {
      const oldestKey = this.entries.keys().next().value;
      if (oldestKey !== undefined) {
        this.entries.delete(oldestKey);
      } else {
        break;
      }
    }
  }

  touch(key: string, ttlMs: number, etag?: string | null, now = Date.now()): void {
    const entry = this.entries.get(key);
    if (!entry) return;
    entry.expiresAt = now + Math.max(0, ttlMs);
    if (etag !== undefined) {
      entry.etag = etag;
    }
    this.entries.delete(key);
    this.entries.set(key, entry);
    this.revalidated304 += 1;
    this.hits += 1;
  }

  delete(key: string): boolean {
    const deleted = this.entries.delete(key);
    if (deleted) this.invalidations += 1;
    return deleted;
  }

  invalidateTags(tags: string[]): number {
    if (tags.length === 0) return 0;
    const tagSet = new Set(tags);
    let removed = 0;
    for (const [key, entry] of Array.from(this.entries.entries())) {
      if (entry.tags.some((t) => tagSet.has(t))) {
        this.entries.delete(key);
        removed += 1;
      }
    }
    this.invalidations += removed;
    return removed;
  }

  invalidatePrefix(prefix: string): number {
    let removed = 0;
    for (const key of Array.from(this.entries.keys())) {
      if (key.includes(prefix)) {
        this.entries.delete(key);
        removed += 1;
      }
    }
    this.invalidations += removed;
    return removed;
  }

  getInFlight<T>(key: string): Promise<T> | undefined {
    return this.inFlight.get(key) as Promise<T> | undefined;
  }

  setInFlight<T>(key: string, promise: Promise<T>): void {
    this.inFlight.set(key, promise);
  }

  clearInFlight(key: string): void {
    this.inFlight.delete(key);
  }

  clear(): number {
    const count = this.entries.size;
    this.entries.clear();
    this.inFlight.clear();
    this.invalidations += count;
    return count;
  }

  getStats(now = Date.now()): ClientCacheStats {
    const tags: Record<string, number> = {};
    let activeEntries = 0;
    for (const entry of this.entries.values()) {
      if (entry.expiresAt > now) {
        activeEntries += 1;
        for (const tag of entry.tags) {
          tags[tag] = (tags[tag] ?? 0) + 1;
        }
      }
    }
    const total = this.hits + this.misses;
    const hitRatePct = total > 0 ? Math.round((this.hits / total) * 1000) / 10 : 0;
    return {
      entries: activeEntries,
      hits: this.hits,
      misses: this.misses,
      revalidated304: this.revalidated304,
      invalidations: this.invalidations,
      hitRatePct,
      tags,
    };
  }
}

export const clientCache = new ClientCacheStore();

export function buildClientCacheKey(path: string, token: string | null): string {
  const scope = token ? `u:${token.slice(-16)}` : "anon";
  return `${scope}::${path}`;
}

export function getInvalidationTagsForMutation(path: string): {
  clearAll: boolean;
  tags: string[];
} {
  if (path.startsWith("/api/auth/")) {
    return { clearAll: true, tags: [] };
  }
  if (path.startsWith("/api/cache/clear")) {
    return { clearAll: true, tags: [] };
  }
  if (path.startsWith("/api/customer/profile")) {
    return { clearAll: false, tags: ["profile", "catalog"] };
  }
  if (path.startsWith("/api/customer/addresses")) {
    return { clearAll: false, tags: ["addresses", "catalog"] };
  }
  if (path.startsWith("/api/customer/orders") || path.startsWith("/api/restaurant/")) {
    return { clearAll: false, tags: ["catalog"] };
  }
  if (path.startsWith("/api/customer/genie/actions/")) {
    return { clearAll: false, tags: ["catalog", "profile"] };
  }
  return { clearAll: false, tags: [] };
}

async function sendSwMessage<T>(
  message: Record<string, unknown>,
  timeoutMs = 1500,
): Promise<T | null> {
  if (typeof window === "undefined" || !("serviceWorker" in navigator)) {
    return null;
  }
  const controller =
    navigator.serviceWorker.controller ??
    (await navigator.serviceWorker.getRegistration().then((reg) => reg?.active ?? null).catch(() => null));
  if (!controller) return null;

  return new Promise<T | null>((resolve) => {
    const channel = new MessageChannel();
    const timer = window.setTimeout(() => resolve(null), timeoutMs);
    channel.port1.onmessage = (event) => {
      window.clearTimeout(timer);
      resolve((event.data ?? null) as T | null);
    };
    try {
      controller.postMessage(message, [channel.port2]);
    } catch {
      window.clearTimeout(timer);
      resolve(null);
    }
  });
}

export async function getServiceWorkerCacheStats(): Promise<ServiceWorkerCacheStats> {
  if (typeof window === "undefined" || !("caches" in window)) {
    return { supported: false, caches: [], totalEntries: 0 };
  }
  const swReply = await sendSwMessage<{
    caches: Array<{ name: string; count: number }>;
    totalEntries: number;
  }>({ type: "GET_CACHE_STATS" });
  if (swReply) {
    return {
      supported: true,
      caches: swReply.caches,
      totalEntries: swReply.totalEntries,
    };
  }
  try {
    const names = await window.caches.keys();
    const list: Array<{ name: string; count: number }> = [];
    let totalEntries = 0;
    for (const name of names) {
      const cache = await window.caches.open(name);
      const keys = await cache.keys();
      list.push({ name, count: keys.length });
      totalEntries += keys.length;
    }
    return { supported: true, caches: list, totalEntries };
  } catch {
    return { supported: false, caches: [], totalEntries: 0 };
  }
}

export async function clearBrowserCaches(options?: {
  includeServiceWorkerShell?: boolean;
  clearUserStorage?: boolean;
}): Promise<{
  clientEntriesCleared: number;
  swCachesCleared: string[];
}> {
  const clientEntriesCleared = clientCache.clear();
  const swCachesCleared: string[] = [];

  if (typeof window !== "undefined") {
    // Clear cache-scoped sessionStorage keys
    try {
      for (const key of Object.keys(window.sessionStorage)) {
        if (key.startsWith(CACHE_STORAGE_PREFIX) || options?.clearUserStorage) {
          window.sessionStorage.removeItem(key);
        }
      }
    } catch {
      // Ignore storage access restrictions
    }

    if (options?.clearUserStorage) {
      try {
        for (const key of Object.keys(window.localStorage)) {
          if (
            key.startsWith("twiggy:last_workspace:") ||
            key.startsWith(CACHE_STORAGE_PREFIX)
          ) {
            window.localStorage.removeItem(key);
          }
        }
      } catch {
        // Ignore storage restrictions
      }
    }

    const msgType = options?.includeServiceWorkerShell
      ? "CLEAR_ALL_CACHES"
      : "CLEAR_RUNTIME_CACHE";
    const swRes = await sendSwMessage<{
      cleared: boolean;
      deletedCaches?: string[];
    }>({ type: msgType });

    if (swRes?.deletedCaches) {
      swCachesCleared.push(...swRes.deletedCaches);
    } else if ("caches" in window) {
      try {
        const names = await window.caches.keys();
        const targets = options?.includeServiceWorkerShell
          ? names
          : names.filter((n) => n.includes("media"));
        for (const name of targets) {
          const ok = await window.caches.delete(name);
          if (ok) swCachesCleared.push(name);
        }
      } catch {
        // Ignore CacheStorage errors
      }
    }
  }

  return { clientEntriesCleared, swCachesCleared };
}
