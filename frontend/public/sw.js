const SHELL_CACHE_NAME = "twiggy-shell-v3";
const MEDIA_CACHE_NAME = "twiggy-media-v1";
const ALLOWED_CACHES = new Set([SHELL_CACHE_NAME, MEDIA_CACHE_NAME]);
const SHELL_ASSETS = [
  "/offline",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
  "/icons/icon.svg",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(SHELL_CACHE_NAME)
      .then((cache) => cache.addAll(SHELL_ASSETS))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((key) => !ALLOWED_CACHES.has(key))
            .map((key) => caches.delete(key)),
        ),
      )
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("message", (event) => {
  const payload = event.data || {};
  const replyPort = event.ports && event.ports[0];

  if (payload.type === "GET_CACHE_STATS") {
    event.waitUntil(
      caches.keys().then(async (keys) => {
        const stats = [];
        let totalEntries = 0;
        for (const name of keys) {
          const cache = await caches.open(name);
          const entries = await cache.keys();
          stats.push({ name, count: entries.length });
          totalEntries += entries.length;
        }
        if (replyPort) {
          replyPort.postMessage({ caches: stats, totalEntries });
        }
      }),
    );
    return;
  }

  if (payload.type === "CLEAR_RUNTIME_CACHE") {
    event.waitUntil(
      caches.delete(MEDIA_CACHE_NAME).then((deleted) => {
        if (replyPort) {
          replyPort.postMessage({
            cleared: true,
            deletedCaches: deleted ? [MEDIA_CACHE_NAME] : [],
          });
        }
      }),
    );
    return;
  }

  if (payload.type === "CLEAR_ALL_CACHES") {
    event.waitUntil(
      caches
        .keys()
        .then(async (keys) => {
          await Promise.all(keys.map((key) => caches.delete(key)));
          // Re-seed minimal offline fallback shell so PWA offline page stays resilient
          const shell = await caches.open(SHELL_CACHE_NAME);
          await shell.addAll(SHELL_ASSETS).catch(() => {});
          if (replyPort) {
            replyPort.postMessage({ cleared: true, deletedCaches: keys });
          }
        }),
    );
  }
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  const url = new URL(request.url);

  // Never cache API calls, auth pages, WebSockets, or non-GET requests
  if (
    request.method !== "GET" ||
    url.pathname.startsWith("/api/") ||
    url.pathname === "/login" ||
    url.pathname === "/register"
  ) {
    return;
  }

  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request).catch(async () => {
        const cached = await caches.match("/offline");
        return cached || Response.error();
      }),
    );
    return;
  }

  if (url.pathname.startsWith("/icons/") || url.pathname.startsWith("/_next/static/")) {
    event.respondWith(
      caches.match(request).then((cached) => {
        if (cached) return cached;
        return fetch(request).then((response) => {
          if (response.ok) {
            const clone = response.clone();
            caches.open(SHELL_CACHE_NAME).then((cache) => cache.put(request, clone));
          }
          return response;
        });
      }),
    );
    return;
  }

  if (url.pathname.startsWith("/images/")) {
    event.respondWith(
      caches.open(MEDIA_CACHE_NAME).then((cache) =>
        cache.match(request).then((cached) => {
          const networkFetch = fetch(request)
            .then((response) => {
              if (response.ok) {
                cache.put(request, response.clone());
              }
              return response;
            })
            .catch(() => cached || Response.error());
          return cached || networkFetch;
        }),
      ),
    );
  }
});
