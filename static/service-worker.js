const CACHE_NAME = "ttusa-shell-v1";
const APP_SHELL = [
  "/static/offline.html",
  "/static/styles.css",
  "/static/recruitment.css",
  "/static/resume-intelligence.css",
  "/static/app.js",
  "/static/recruitment.js",
  "/static/resume-intelligence.js",
  "/static/pwa.js",
  "/static/pwa.css",
  "/static/icons/tech-talent-usa.svg"
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then((cache) => cache.addAll(APP_SHELL))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(
        keys.filter((key) => key.startsWith("ttusa-") && key !== CACHE_NAME)
          .map((key) => caches.delete(key))
      ))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  const url = new URL(request.url);

  if (request.method !== "GET" || url.origin !== self.location.origin) return;

  // Never cache API responses, recruiter pages, reports, or other private data.
  if (url.pathname.startsWith("/api/") ||
      url.pathname.startsWith("/recruiter") ||
      url.pathname.startsWith("/candidate-report")) return;

  // Cache static shell assets only. Page navigations remain network-first so
  // authenticated and candidate data are never stored by this service worker.
  if (url.pathname.startsWith("/static/")) {
    event.respondWith(
      caches.match(request).then((cached) => cached || fetch(request).then((response) => {
        if (response.ok) {
          const copy = response.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(request, copy));
        }
        return response;
      }))
    );
    return;
  }

  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request).catch(() => caches.match("/static/offline.html"))
    );
  }
});