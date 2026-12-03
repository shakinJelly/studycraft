/*
 * nanobot WebUI service worker.
 *
 * Purpose: make the WebUI installable as a mobile/desktop PWA and provide a
 * lightweight offline app shell. It is deliberately conservative — it never
 * touches the live gateway surface (WebSocket, /api, /webui, /auth) so auth,
 * token issuance, and streaming behave exactly as without a service worker.
 *
 * Caching strategy:
 *   - navigations (HTML): network-first, fall back to the cached app shell.
 *   - hashed build assets + brand icons: cache-first (immutable).
 *   - everything else (API, bootstrap, non-GET, cross-origin): passthrough.
 */
const CACHE = "nanobot-pwa-v3";
const APP_SHELL = [
  "/",
  "/manifest.webmanifest",
  "/brand/blue-tiger/favicon-32.png",
  "/brand/blue-tiger/apple-touch-180.png",
  "/brand/blue-tiger/icon-192.png",
  "/brand/blue-tiger/icon-512.png",
  "/brand/blue-tiger/maskable-512.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(CACHE)
      .then((cache) => cache.addAll(APP_SHELL))
      .catch(() => undefined)
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => {
        const staleCaches = keys.filter((k) => k.startsWith("nanobot-pwa-") && k !== CACHE);
        return Promise.all(staleCaches.map((k) => caches.delete(k))).then(() => staleCaches.length > 0);
      })
      .then((hadStaleCache) =>
        self.clients.claim().then(() => {
          if (!hadStaleCache) return undefined;
          return self.clients.matchAll({ type: "window" }).then((clients) =>
            Promise.all(
              clients.map((client) => client.navigate(client.url).catch(() => undefined)),
            ),
          );
        }),
      ),
  );
});

// Allow the page to activate an updated worker immediately.
self.addEventListener("message", (event) => {
  if (event.data === "SKIP_WAITING") self.skipWaiting();
});

function isBypassedPath(pathname) {
  return (
    pathname.startsWith("/api/") ||
    pathname.startsWith("/webui/") ||
    pathname.startsWith("/auth/") ||
    pathname === "/sw.js"
  );
}

function isCacheableAsset(pathname) {
  return pathname.startsWith("/assets/") || pathname.startsWith("/brand/");
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (isBypassedPath(url.pathname)) return;

  // App-shell navigations: prefer fresh HTML, fall back to the cached shell.
  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request).catch(() =>
        caches.match("/").then((cached) => cached ?? caches.match(request)),
      ),
    );
    return;
  }

  // Immutable build assets and icons: serve from cache, populate on first hit.
  if (isCacheableAsset(url.pathname)) {
    event.respondWith(
      caches.match(request).then((cached) => {
        if (cached) return cached;
        return fetch(request).then((response) => {
          if (response.ok && response.type === "basic") {
            const copy = response.clone();
            caches.open(CACHE).then((cache) => cache.put(request, copy));
          }
          return response;
        });
      }),
    );
  }
});
