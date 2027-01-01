// The win pie (1 Jan 2027), the same file in all four apps: a small pie of both sides' win chance that floats over the
// page. A switch beside the verdict turns it on and off (off to begin with), it can be dragged anywhere, and this browser
// remembers both. match-view.js hands it the numbers and colours of the result card, so the two always agree.
(() => {
  const KEY = "cwp.winPie", EDGE = 8, T = 2 * Math.PI, MID = Math.PI / 2;  // MID: the chasing side's slice sits on the right, as on the card
  const html = typeof document === "undefined" ? null : document.documentElement;
  const at = (r, t) => `${(50 + r * Math.sin(t)).toFixed(2)} ${(50 - r * Math.cos(t)).toFixed(2)}`;
  const wedge = (from, to) => (to - from >= T - 1e-4 ? "M50 2.5A47.5 47.5 0 1 1 49.99 2.5Z" : `M50 50L${at(47.5, from)}A47.5 47.5 0 ${to - from > Math.PI ? 1 : 0} 1 ${at(47.5, to)}Z`);
  // where a side's number goes, how big, and whether its name fits over it (v: the whole % written; side: -1 left, 1 right)
  const label = (v, side) => {
    const [r, f] = v >= 86 ? [(100 - v) * 1.5, 24] : v >= 56 ? [21, 24] : v >= 44 ? [24, 21] : v >= 28 ? [27, 18] : v >= 16 ? [34, 14] : [34, 10.5];
    return { show: v >= 9, name: v >= 28, x: 50 + side * r, size: f };
  };
  const slices = (p) => {  // p: the chasing side's chance, 0 to 100
    const half = Math.PI * p / 100, from = MID - half, to = MID + half, b = Math.round(p), a = 100 - b;
    return { a, b, cut: p > 0 && p < 100 ? [at(48, from), at(48, to)] : null, pathA: p < 100 ? wedge(to, from + T) : "", pathB: p > 0 ? wedge(from, to) : "", la: label(a, -1), lb: label(b, 1) };
  };

  const read = () => { try { return JSON.parse(localStorage.getItem(KEY)) || {}; } catch { return {}; } };
  const kept = { on: false, x: null, y: null, ...(html ? read() : {}) };  // x, y: 0 to 1 across the free room; null until it is moved
  const keep = () => { try { localStorage.setItem(KEY, JSON.stringify(kept)); } catch { /* storage unavailable */ } };
  const last = { first: null, chase: null };  // what each result card shows
  // where each answer can be seen: the result card, and the newer phone screen's own chase card (mobile-v2.js), which hides it
  const CARDS = { first: ["#first-hero"], chase: ["#chase-hero", ".m2-live:not(.none)"] }, RESULT = { first: "#result", chase: "#chase-result" };
  const onPage = (k) => !document.querySelector(RESULT[k])?.hidden && CARDS[k].some((s) => document.querySelector(s)?.offsetWidth);
  let pie = null, eye = null, move = () => true, kind = null, teams = "", now = 50, run = 0, x = 0, y = 0, drag = null, over = false;
  const $ = (s, el = pie) => el.querySelector(s);

  // a match that is over: the winner's crest (its short name when the app has no crest), "Won" and by how much
  function crest(team, side, by) {
    const g = $(".wp-won"); g.style.display = team ? "" : "none"; if (!team) return;
    const pic = team.logo || "", img = $("image"); $(".wp-disc").style.display = img.style.display = pic ? "" : "none"; if (pic && img.getAttribute("href") !== pic) img.setAttribute("href", pic);
    g.style.fill = `var(--wp-i${side})`; $(".wp-w0").textContent = pic ? "" : team.code; $(".wp-w2").textContent = by || "";
    $(".wp-w1").setAttribute("y", by ? 71 : 75);
  }
  function draw(p) {
    now = p; const s = slices(p), info = last[kind], who = info.end !== "won" ? "" : s.b === 100 ? "b" : s.a === 100 ? "a" : "";
    crest(who && info[who], who, info.by);
    $(".wp-a").setAttribute("d", s.pathA); $(".wp-b").setAttribute("d", s.pathB);
    $(".wp-cut").setAttribute("d", s.cut ? `M50 50L${s.cut[0]}M50 50L${s.cut[1]}` : "");
    for (const [k, v, l] of [["a", s.a, s.la], ["b", s.b, s.lb]]) {
      const num = $(`.wp-n${k}`), name = $(`.wp-t${k}`), word = info.end && v === 100 ? "Won" : info.end === "tie" ? "Tied" : `${v}%`, size = word === "Tied" ? 17 : l.size;
      num.textContent = l.show && k !== who ? word : ""; num.setAttribute("x", l.x); num.setAttribute("y", l.name ? 54 : 50.5); num.setAttribute("font-size", size);
      name.textContent = l.show && l.name && k !== who ? info[k].code : ""; name.setAttribute("x", l.x); name.setAttribute("y", 50 - l.size * 0.78);
    }
  }
  function glide(to) {
    cancelAnimationFrame(run); const from = now; if (from === to || !move()) { draw(to); return; }
    const t0 = performance.now();
    const step = (t) => { const k = Math.min(1, Math.max(0, (t - t0) / 520)); draw(from + (to - from) * (1 - (1 - k) ** 3)); if (k < 1) run = requestAnimationFrame(step); };
    run = requestAnimationFrame(step);
  }

  // ---- where it may be: the whole window, above a phone's own bars at the bottom
  function room() {
    let bottom = innerHeight;
    for (const bar of document.querySelectorAll(".topbar .tabs, .m2-bar")) {
      const r = bar.getBoundingClientRect(); if (r.height && r.top > innerHeight / 2 && getComputedStyle(bar).position === "fixed") bottom = Math.min(bottom, r.top);
    }
    return { w: Math.max(1, html.clientWidth - pie.offsetWidth - 2 * EDGE), h: Math.max(1, bottom - pie.offsetHeight - 2 * EDGE) };
  }
  const go = () => { pie.style.transform = `translate3d(${x.toFixed(1)}px, ${y.toFixed(1)}px, 0)`; };
  function spot(r) {  // not moved yet: the first of these places that leaves the card and its switch clear
    const clear = [...document.querySelectorAll(`#${kind}-hero .ff-face, .wp-switch, .m2-live`)].map((el) => el.getBoundingClientRect()).filter((c) => c.width), size = pie.offsetWidth;
    const free = ([u, v]) => { const l = EDGE + u * r.w, t = EDGE + v * r.h; return clear.every((c) => l + size <= c.left || l >= c.right || t + size <= c.top || t >= c.bottom); };
    const all = innerWidth > 560 ? [[0.97, 0.78], [0.97, 0.5], [0.52, 0.78], [0.97, 0.97], [0.97, 1], [0.97, 0.145], [0.45, 0.5]] : [[0.97, 0.97], [0.97, 0.6], [0.97, 0.1], [0.03, 0.97]];
    return all.find(free) || all[0];
  }
  const place = () => { if (!pie || pie.hidden || drag) return; const r = room(), [u, v] = kept.x == null ? spot(r) : [kept.x, kept.y]; x = EDGE + u * r.w; y = EDGE + v * r.h; go(); };
  function settle() {  // let go: back inside the window if it was pulled over the edge, and remembered there
    const r = room(); x = Math.min(EDGE + r.w, Math.max(EDGE, x)); y = Math.min(EDGE + r.h, Math.max(EDGE, y));
    kept.x = (x - EDGE) / r.w; kept.y = (y - EDGE) / r.h; keep(); pie.classList.add("wp-glide"); go();
  }

  function make() {
    pie = document.createElement("div"); pie.className = "wp-pie"; pie.hidden = true; pie.tabIndex = 0; pie.setAttribute("role", "group");
    pie.innerHTML = `<div class="wp-in"><svg viewBox="0 0 100 100" aria-hidden="true"><path class="wp-a"/><path class="wp-b"/><path class="wp-cut"/>
      <text class="wp-na"/><text class="wp-nb"/><text class="wp-ta"/><text class="wp-tb"/>
      <g class="wp-won" style="display:none"><clipPath id="wp-clip"><circle cx="50" cy="36" r="17.5"/></clipPath><circle class="wp-disc" cx="50" cy="36" r="22.5"/><image x="32" y="18" width="36" height="36" clip-path="url(#wp-clip)"/>
      <text class="wp-w0" x="50" y="37"></text><text class="wp-w1" x="50" y="71">Won</text><text class="wp-w2" x="50" y="84"></text></g></svg></div><button type="button" class="wp-x" aria-label="Turn the win pie off">×</button>`;
    document.body.append(pie);
    $(".wp-x").addEventListener("click", () => { turn(false); const s = [...document.querySelectorAll(".wp-switch")].find((b) => b.offsetWidth); s?.focus({ preventScroll: true }); });
    pie.addEventListener("pointerdown", (e) => {
      if (e.button || e.target.closest(".wp-x") || drag) return;
      drag = { id: e.pointerId, px: e.clientX, py: e.clientY, x, y, frame: 0 }; pie.setPointerCapture(e.pointerId); pie.classList.remove("wp-glide"); pie.classList.add("wp-drag");
    });
    pie.addEventListener("pointermove", (e) => {
      if (!drag || e.pointerId !== drag.id) return;
      x = drag.x + e.clientX - drag.px; y = drag.y + e.clientY - drag.py; cancelAnimationFrame(drag.frame); drag.frame = requestAnimationFrame(go);
    });
    const end = (e) => { if (!drag || e.pointerId !== drag.id) return; cancelAnimationFrame(drag.frame); drag = null; pie.classList.remove("wp-drag"); settle(); };
    for (const n of ["pointerup", "pointercancel", "lostpointercapture"]) pie.addEventListener(n, end);
    pie.addEventListener("keydown", (e) => {
      const d = { ArrowLeft: [-16, 0], ArrowRight: [16, 0], ArrowUp: [0, -16], ArrowDown: [0, 16] }[e.key]; if (!d || e.target !== pie) return;
      e.preventDefault(); e.stopPropagation(); x += d[0]; y += d[1]; settle();
    });
    addEventListener("resize", place);
    // the match preview lower on the page gives the chance before the match: the pie steps aside while that is being read
    const pre = document.getElementById("match-preview");
    if (pre && window.IntersectionObserver) new IntersectionObserver((seen) => { over = seen[seen.length - 1].isIntersecting; show(); }, { rootMargin: "-40% 0px -40% 0px" }).observe(pre);
  }

  // ---- shown while its switch is on and a result card is on the page
  function show() {
    if (!pie) return;
    const here = ["chase", "first"].find((k) => last[k] && onPage(k)), info = last[here], up = !!info && kept.on && !over;
    if (up) {
      const who = `${here}|${info.a.code}|${info.b.code}`, fresh = pie.hidden || who !== teams; kind = here; teams = who;
      const from = here === "chase" && info.phone && document.querySelector(".m2-live")?.offsetWidth ? info.phone : info;  // the colours of the card that is showing
      for (const s of ["a", "b"]) { pie.style.setProperty(`--wp-${s}`, from[s].colour); pie.style.setProperty(`--wp-i${s}`, from[s].ink); }
      pie.setAttribute("aria-label", `Win pie. ${info.words}. Move it with the arrow keys.`);
      if (fresh) { cancelAnimationFrame(run); pie.classList.remove("wp-glide"); draw(info.chance); } else glide(info.chance);
    }
    if (pie.hidden === up) { pie.hidden = !up; if (up) place(); }
  }
  function turn(on) {
    kept.on = on; keep(); document.querySelectorAll(".wp-switch").forEach((b) => b.setAttribute("aria-checked", String(on))); show();
  }
  function button(box) {
    if (!box || $(".wp-switch", box)) return;
    const b = document.createElement("button"); b.type = "button"; b.className = "wp-switch"; b.setAttribute("role", "switch"); b.setAttribute("aria-checked", String(kept.on)); b.setAttribute("aria-label", "Win pie");
    b.title = "A small win chance pie you can move anywhere"; b.innerHTML = "<span>Win pie</span><i></i>"; b.addEventListener("click", () => turn(!kept.on)); box.classList.add("wp-has"); box.append(b);
  }

  const api = {
    // which: "first" or "chase"; info: { a: {code, colour, ink, logo}, b: the same, chance: the chasing side's %, end: "" | "won" | "tie", words, by: "by 6 wkts", phone: { a, b } in the newer phone screen's colours }
    set(which, info, canMove) {
      const hero = document.getElementById(`${which}-hero`); if (!hero) return;
      if (canMove) move = canMove; if (!pie) make();
      if (!last[which]) {
        const phone = which === "chase" ? document.querySelector(".m2-live") : null; button($(".rh-glass", hero)); if (phone) button($(".m2-l-chance", phone));
        if (window.ResizeObserver) { eye ||= new ResizeObserver(show); for (const el of [hero, phone, document.querySelector(RESULT[which])]) if (el) eye.observe(el); }  // told when a card comes or goes
      }
      last[which] = info; show();
    },
  };
  if (typeof window !== "undefined") window.winPie = api;
  if (typeof module !== "undefined") module.exports = { slices, label };
})();
