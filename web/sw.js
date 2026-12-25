/* InningsMind service worker: makes the app installable.
   Network first: when the app is running you always get the newest page, styles and scripts;
   the saved copy is only used if the server can't be reached (offline). Predictions (/api/...) are never cached. */
const CACHE = "crease-iq-v48";
const SHELL = ["/", "/static/app.css", "/static/icons.css", "/static/polish.css", "/static/polish.js", "/static/mobile-v2.css", "/static/mobile-v2.js", "/static/icons/ui.svg", "/static/app.js", "/static/opening.js", "/static/opening-film.js", "/static/icons/creator/credit.css", "/static/icons/creator/masur-mark.svg", "/static/icons/creator/masur-glow.svg", "/static/accuracy-dashboard.js", "/static/player-card.js", "/static/explain.js", "/static/squad-import.js", "/static/match-mode.js", "/static/keyboard.js", "/static/appearance.js", "/manifest.webmanifest", "/static/icons/inningsmind-192.png", "/static/icons/inningsmind-logo.png"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin || url.pathname.startsWith("/api/")) return;
  e.respondWith(
    fetch(e.request, { cache: "no-store" })
      .then((res) => { if (res.ok) { const copy = res.clone(); caches.open(CACHE).then((c) => c.put(e.request, copy)); } return res; })
      .catch(() => caches.match(e.request, { ignoreSearch: true }))
  );
});
