import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const FRONTEND_ROOT = path.resolve(__dirname, "..");

/**
 * Lightweight standalone verification of frontend cache & session contract invariants:
 * - Service Worker version, API exclusion, and cache clearing message handlers.
 * - Client cache store TTL, ETag touch, user-scoped keying, and mutation tag rules.
 */
test("Service worker never caches /api/ and supports cache stats + clearing messages", () => {
  const swPath = path.join(FRONTEND_ROOT, "public", "sw.js");
  const swSource = readFileSync(swPath, "utf8");

  assert.match(swSource, /twiggy-shell-v3/);
  assert.match(swSource, /url\.pathname\.startsWith\("\/api\/"\)/);
  assert.match(swSource, /url\.pathname === "\/login"/);
  assert.match(swSource, /GET_CACHE_STATS/);
  assert.match(swSource, /CLEAR_RUNTIME_CACHE/);
  assert.match(swSource, /CLEAR_ALL_CACHES/);
});

test("Client cache module enforces token-scoped keys, ETag 304 touch, and mutation invalidation", () => {
  const cacheSrc = readFileSync(path.join(FRONTEND_ROOT, "src", "lib", "cache.ts"), "utf8");
  const apiSrc = readFileSync(path.join(FRONTEND_ROOT, "src", "lib", "api.ts"), "utf8");

  // Token-scoped cache keying prevents cross-account leakage
  assert.match(cacheSrc, /export function buildClientCacheKey/);
  assert.match(cacheSrc, /token \? `u:\$\{token\.slice\(-16\)\}` : "anon"/);

  // Supports conditional 304 ETag revalidation and session-expired event emission
  assert.match(apiSrc, /"If-None-Match": staleEntry\.etag/);
  assert.match(apiSrc, /res\.status === 304/);
  assert.match(apiSrc, /SESSION_EXPIRED_EVENT/);
  assert.match(apiSrc, /x-session-status/);

  // Auto-invalidates catalog/profile on mutations and clears on auth mutations
  assert.match(cacheSrc, /path\.startsWith\("\/api\/auth\/"\)/);
  assert.match(cacheSrc, /path\.startsWith\("\/api\/customer\/profile"\)/);
  assert.match(cacheSrc, /clearBrowserCaches/);
});

test("AuthProvider and Login page preserve email/password alongside Google login and session expiry", () => {
  const loginSrc = readFileSync(
    path.join(FRONTEND_ROOT, "src", "app", "(auth)", "login", "page.tsx"),
    "utf8",
  );
  const authProviderSrc = readFileSync(
    path.join(FRONTEND_ROOT, "src", "providers", "auth-provider.tsx"),
    "utf8",
  );

  // Both Email/Password AND Google Sign-In are present on /login
  assert.match(loginSrc, /id="login-email"/);
  assert.match(loginSrc, /id="login-password"/);
  assert.match(loginSrc, /GoogleSignInButton/);
  assert.match(loginSrc, /loginWithGoogle/);

  // AuthProvider calls real server logout, refreshSession, and clears browser caches on expiry
  assert.match(authProviderSrc, /\/api\/auth\/logout/);
  assert.match(authProviderSrc, /\/api\/auth\/session\/refresh/);
  assert.match(authProviderSrc, /clearBrowserCaches/);
  assert.match(authProviderSrc, /BroadcastChannel/);

  // AuthProvider only clears session on explicit 401/403 (survives transient refresh/network failures)
  assert.match(authProviderSrc, /err\.status === 401 \|\| err\.status === 403/);
  assert.match(authProviderSrc, /SERVER_ACTIVITY_TOUCH_INTERVAL_MS/);
  assert.match(authProviderSrc, /visibilitychange/);

  // apiFetch only emits session-expired when the failed token is still the active stored token
  const apiSrc = readFileSync(path.join(FRONTEND_ROOT, "src", "lib", "api.ts"), "utf8");
  assert.match(apiSrc, /resolvedToken === getStoredToken\(\)/);

  // Login page includes demo roles drawer and platform admin demo account
  assert.match(loginSrc, /demo-roles-drawer/);
  assert.match(loginSrc, /admin@twiggy\.local/);
  assert.match(loginSrc, /demo_credentials_enabled/);
});
