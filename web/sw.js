/* InningsMind service worker: makes the app installable.
   Network first: when the app is running you always get the newest page, styles and scripts;
   the saved copy is only used if the server can't be reached (offline). Predictions (/api/...) are never cached.
   Phones: the opening film (the top of index.html, up to OPENING_END) is drawn at once from the saved copy, so the
   phone's own start screen leaves quickly; everything below it still comes from the server. */
const CACHE = "crease-iq-v110";
const SHELL = ["/", "/static/app.css", "/static/icons.css", "/static/polish.css", "/static/polish.js", "/static/mobile-v2.css", "/static/mobile-v2.js", "/static/icons/ui.svg", "/static/app.js", "/static/match-view.js", "/static/winner-banner.js", "/static/win-pie.js", "/static/chase-page.js", "/static/chase-page.css", "/static/win-pie.css", "/static/match-view.css", "/static/share.js", "/static/share.css", "/static/opening.js", "/static/opening-film.js", "/static/icons/creator/credit.css", "/static/icons/creator/masur-mark.svg", "/static/icons/creator/masur-glow.svg", "/static/accuracy-dashboard.js", "/static/player-card.js", "/static/explain.js", "/static/squad-import.js", "/static/match-mode.js", "/static/keyboard.js", "/static/appearance.js", "/manifest.webmanifest", "/static/icons/inningsmind-192.png", "/static/icons/inningsmind-logo.png"];

const PHONE = /Android.+Mobile|iPhone|iPod/.test(navigator.userAgent), OPENING_END = "<!-- opening ends here", OPENING_CODE = "/static/opening-film.js";
const FILM = ["/static/icons/inningsmind-film.mp4", "/static/icons/inningsmind-film-end.jpg"];  // a changed film needs a new file name

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then(async (c) => {
    await c.addAll(SHELL);
    if (PHONE) for (const f of FILM) { const old = await caches.match(f); if (old) await c.put(f, old); }  // a new version keeps the film already here
  }).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin || url.pathname.startsWith("/api/")) return;
  if (PHONE && e.request.mode === "navigate" && url.pathname === "/") { e.respondWith(openOnPhone(e.request)); return; }
  if (PHONE && url.pathname === OPENING_CODE) {  // saved copy first, refreshed for next time
    const fresh = fetch(e.request, { cache: "no-store" }).then((res) => { if (res.ok) { const copy = res.clone(); caches.open(CACHE).then((c) => c.put(e.request, copy)); } return res; });
    e.waitUntil(fresh.catch(() => {}));
    e.respondWith(caches.match(e.request).then((hit) => hit || fresh)); return;
  }
  e.respondWith(
    fetch(e.request, { cache: "no-store" })
      .then((res) => { if (res.ok) { const copy = res.clone(); caches.open(CACHE).then((c) => c.put(e.request, copy)); } return res; })
      .catch(() => caches.match(e.request, { ignoreSearch: true }))
  );
});
// The opening from the saved page straight away, then the rest of the page as the server has it now (or saved, offline).
async function openOnPhone(request) {
  const saved = await caches.match("/", { ignoreSearch: true }).then((r) => r?.text()).catch(() => ""), cut = saved ? saved.indexOf(OPENING_END) : -1;
  const latest = async () => {
    const res = await fetch(request, { cache: "no-store" }), page = await res.clone().text();
    if (res.ok && page.includes(OPENING_END)) caches.open(CACHE).then((c) => c.put("/", new Response(page, { headers: res.headers }))).catch(() => {});
    return { res, page };
  };
  if (cut < 0) return latest().then((x) => x.res).catch(() => caches.match("/", { ignoreSearch: true }));
  const bytes = new TextEncoder();
  return new Response(new ReadableStream({
    async start(out) {
      out.enqueue(bytes.encode(saved.slice(0, cut)));
      const rest = await latest().then(({ page }) => { const at = page.indexOf(OPENING_END); return at < 0 ? saved.slice(cut) : page.slice(at); }).catch(() => saved.slice(cut));
      out.enqueue(bytes.encode(rest)); out.close();
    },
  }), { headers: { "Content-Type": "text/html; charset=utf-8" } });
}
