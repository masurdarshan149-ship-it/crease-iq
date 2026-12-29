// Share a prediction (28 Dec 2026): the match poster, the record card and the share window (WhatsApp, Telegram, save, copy).
// Only the picture is sent, never any text with it.
// app.js hands over the facts of one History card, of the Predict page's answer or of the record; nothing is worked
// out here. The size of each colour on the poster is that team's chance. The same file is in all four apps.
(() => {
  "use strict";
  const SANS = '"Inter", "Segoe UI", sans-serif', COND = '"Big Shoulders Display", "Segoe UI", sans-serif';
  const INK = "#1d1d1a", MUTE = "#6b6a5e", CREAM = "#f7f5ee", LINE = "#e1ded1", GREEN = "#2f6f3a", RED = "#b23a28", OLIVE = "#7d6d33";
  const W = 1080, PIC = {}, CAP = .79, GAP = .92;  // CAP: height of a capital in the narrow font, GAP: from one line of a name to the next
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const load = (key, src) => PIC[key] || !src ? Promise.resolve() : new Promise((res) => { const im = new Image(); im.onload = () => { PIC[key] = im; res(); }; im.onerror = () => res(); im.src = src; });

  // ---- colours: white or dark writing, whichever reads better; the two sides never look alike
  const rgb = (h) => { const n = parseInt(String(h).replace("#", "").replace(/^(.)(.)(.)$/, "$1$1$2$2$3$3"), 16) || 0; return [n >> 16 & 255, n >> 8 & 255, n & 255]; };
  const hex = (a) => `#${a.map((v) => Math.round(Math.max(0, Math.min(255, v))).toString(16).padStart(2, "0")).join("")}`;
  const mix = (a, b, k) => hex(rgb(a).map((v, i) => v + (rgb(b)[i] - v) * k));
  const lum = (h) => { const [r, g, b] = rgb(h).map((v) => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; }); return .2126 * r + .7152 * g + .0722 * b; };
  const ratio = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + .05) / (Math.min(x, y) + .05); };
  const apart = (a, b) => Math.hypot(...rgb(a).map((v, i) => v - rgb(b)[i]));
  const inkOn = (bg) => (ratio(bg, "#ffffff") >= 3.6 ? "#ffffff" : mix(bg, "#000000", .84));
  const calm = (h) => (lum(h) < .012 ? mix(h, "#ffffff", .16) : h);  // a team in black: soft charcoal, not pure black
  function sides(pick, other) {
    const a = calm(pick.c1), all = [other.c2, other.c1].map(calm);
    let b = all.find((c) => apart(a, c) > 120) || all.sort((x, y) => apart(a, y) - apart(a, x))[0];
    if (apart(a, b) < 90) b = mix(b, lum(a) > .3 ? "#000000" : "#ffffff", .42);
    return [a, b];
  }

  // ---- drawing helpers
  function font(c, w, s, f = SANS, ls = 0) { c.font = `${w} ${s}px ${f}`; try { c.letterSpacing = `${ls}px`; } catch { /* older browsers */ } }
  function txt(c, t, x, y, { w = 600, s = 28, f = SANS, col = INK, al = "left", max = 0, ls = 0, min = 12 } = {}) {
    let z = s; font(c, w, z, f, ls); while (max && c.measureText(t).width > max && z > min) { z -= 1; font(c, w, z, f, ls); }
    c.fillStyle = col; c.textAlign = al; c.textBaseline = "alphabetic"; c.fillText(t, x, y); const m = c.measureText(t).width; font(c, w, z, f); return m;
  }
  function box(c, x, y, w, h, r, fill, stroke, lw = 2) { c.beginPath(); if (c.roundRect) c.roundRect(x, y, w, h, r); else c.rect(x, y, w, h); if (fill) { c.fillStyle = fill; c.fill(); } if (stroke) { c.strokeStyle = stroke; c.lineWidth = lw; c.stroke(); } }
  // a long team name goes on two or three lines, never tiny; returns the height it used (y is the top)
  function lines(c, name, max, size, min, high = 9999) {
    const words = name.toUpperCase().split(" "), widest = (L, z) => { font(c, 900, z, COND); return Math.max(...L.map((q) => c.measureText(q).width)); };
    let best = null;
    for (let n = 1; n <= Math.min(3, words.length); n++) {
      const cuts = []; const go = (i, L) => { if (L.length === n - 1) { cuts.push([...L, words.slice(i).join(" ")]); return; } for (let j = i + 1; j <= words.length - (n - 1 - L.length); j++) go(j, [...L, words.slice(i, j).join(" ")]); };
      go(0, []);
      for (const L of cuts) {
        let z = size * [1, .66, .47][n - 1]; const wd = widest(L, z); if (wd > max) z *= max / wd; z = Math.min(z, high / (CAP + (n - 1) * GAP)); if (n === 1 && z >= size * .8) return { L, z };
        if (!best || z * n > best.z * best.L.length * 1.08 || (best.z < min && z > best.z) || (n === best.L.length && z >= best.z * .99 && widest(L, 100) < widest(best.L, 100))) best = { L, z };  // as big either way: the evener split
      }
    }
    return best;
  }
  function bigName(c, name, x, top, max, size, col, min = 44, high) {
    const { L, z } = lines(c, name, max, size, min, high), cap = z * CAP, gap = z * GAP;
    L.forEach((q, i) => txt(c, q, x, top + cap + i * gap, { w: 900, s: z, f: COND, col })); return cap + (L.length - 1) * gap;
  }
  function crest(c, t, x, y, r, ring) {
    if (ring) { c.fillStyle = ring; c.beginPath(); c.arc(x, y, r + Math.max(4, r * .06), 0, 7); c.fill(); }
    const im = PIC[`t:${t.name}`]; c.save(); c.beginPath(); c.arc(x, y, r, 0, 7); c.clip();
    if (im) c.drawImage(im, x - r, y - r, 2 * r, 2 * r);
    else { const g = c.createLinearGradient(x - r, y - r, x + r, y + r); g.addColorStop(0, calm(t.c1)); g.addColorStop(1, mix(calm(t.c1), "#000000", .3)); c.fillStyle = g; c.fillRect(x - r, y - r, 2 * r, 2 * r); txt(c, t.code, x, y + r * .26, { w: 800, s: r * .72, f: COND, al: "center", col: inkOn(calm(t.c1)), max: r * 1.6 }); }
    c.restore();
  }
  function mark(c, x, y, r, kind, bg, fg) {  // tick, cross, clock or dash in a round
    c.fillStyle = bg; c.beginPath(); c.arc(x, y, r, 0, 7); c.fill(); c.strokeStyle = fg; c.lineWidth = r * .2; c.lineCap = "round"; c.lineJoin = "round"; c.beginPath();
    if (kind === "right") { c.moveTo(x - r * .42, y + r * .03); c.lineTo(x - r * .1, y + r * .35); c.lineTo(x + r * .45, y - r * .32); }
    else if (kind === "wrong") { const q = r * .32; c.moveTo(x - q, y - q); c.lineTo(x + q, y + q); c.moveTo(x + q, y - q); c.lineTo(x - q, y + q); }
    else if (kind === "none") { c.moveTo(x - r * .4, y); c.lineTo(x + r * .4, y); }
    else { c.moveTo(x, y - r * .5); c.lineTo(x, y + r * .06); c.lineTo(x + r * .36, y + r * .28); }
    c.stroke();
  }
  // each app's own name and logo, on the cream header
  function header(c, b, right, sub, y) {
    const x = 56;
    if (PIC.logo) c.drawImage(PIC.logo, x, y, 70, 70);
    else { box(c, x, y, 70, 70, 19, "#2e2e22"); c.fillStyle = "#e8e6d6"; [-15, 0, 15].forEach((q) => { box(c, x + 35 + q - 3, y + 25, 6, 31, 3, "#e8e6d6"); }); box(c, x + 14, y + 16, 42, 5.5, 2.7, "#e8e6d6"); }
    if (b.path) {
      const k = 34 / 122; c.save(); c.translate(x + 88, y + 7); c.scale(k, k); c.transform(1, 0, -.1944, 1, 23.3, 1);
      c.fillStyle = INK; c.fill(new Path2D(b.path.first)); c.fillStyle = "#c8102e"; c.fill(new Path2D(b.path.second), "evenodd"); c.restore();
    } else {
      const w = txt(c, b.first, x + 88, y + 41, { w: 800, s: 47, f: COND });
      if (b.pill) { box(c, x + 88 + w + 9, y + 7, 50, 36, 9, "#2e2e22"); txt(c, b.second, x + 88 + w + 34, y + 34, { w: 800, s: 27, f: COND, al: "center", col: "#f1efe0" }); }
      else txt(c, b.second, x + 88 + w + (b.space ? 10 : 0), y + 41, { w: 800, s: 47, f: COND, col: b.accent || "#c8102e" });
    }
    txt(c, b.sub.toUpperCase(), x + 90, y + 65, { w: 600, s: 16.5, ls: 3.6, col: MUTE, max: 420 });
    txt(c, right, W - x, y + 30, { w: 700, s: 25, al: "right", max: 420 }); txt(c, sub, W - x, y + 64, { w: 500, s: 23, al: "right", col: MUTE, max: 420 });
  }
  // the approved Masur logo (on its charcoal tile) and name, unchanged
  function credit(c, right, cy) {
    const S = 82, gap = 17; font(c, 400, 43, '"Masur Display", Bahnschrift, sans-serif', .5); const nw = c.measureText("DARSHAN MASUR").width, x = right - S - gap - nw, y = cy - S / 2;
    c.save(); box(c, x, y, S, S, 18); c.clip(); const g = c.createRadialGradient(x + S * .37, cy, 0, x + S * .37, cy, S * .7); g.addColorStop(0, "#18191e"); g.addColorStop(1, "#09090c"); c.fillStyle = g; c.fillRect(x, y, S, S); c.restore();
    if (PIC.glow) { c.globalAlpha = .2; c.drawImage(PIC.glow, x, y, S, S); c.globalAlpha = 1; } if (PIC.mark) c.drawImage(PIC.mark, x, y, S, S);
    txt(c, "CREATED BY", x + S + gap, cy - 15, { w: 600, s: 16.5, ls: 3.1, col: MUTE });
    font(c, 400, 43, '"Masur Display", Bahnschrift, sans-serif', .5); c.fillStyle = "#20392f"; c.textAlign = "left"; c.fillText("DARSHAN MASUR", x + S + gap, cy + 28); font(c, 400, 20);
  }
  function footer(c, d, y) {
    txt(c, d.about, 540, y + 40, { w: 500, s: 22, al: "center", col: MUTE, max: 968 });
    const cy = y + 104, r = d.record;
    if (r) {
      c.lineWidth = 11; c.lineCap = "butt"; c.strokeStyle = "#dcd9cb"; c.beginPath(); c.arc(98, cy, 36, 0, 7); c.stroke();
      c.strokeStyle = GREEN; c.beginPath(); c.arc(98, cy, 36, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * r.right / r.n); c.stroke();
      txt(c, `${Math.round(r.right / r.n * 100)}%`, 98, cy + 11, { w: 800, s: 30, f: COND, al: "center" });
      txt(c, `${r.right} of ${r.n} matches`, 158, cy - 4, { w: 700, s: 27 }); txt(c, "called right so far", 158, cy + 28, { w: 500, s: 23, col: MUTE });
    } else { txt(c, "A prediction, not a promise", 56, cy + 2, { w: 700, s: 26 }); txt(c, "worked out from past matches", 56, cy + 33, { w: 500, s: 22, col: MUTE }); }
    credit(c, W - 56, cy);
  }

  // ---- the match poster
  function poster(c, d, tall) {
    const H = tall ? 1920 : 1350, top = tall ? 318 : 146, bot = tall ? 1560 : 1184, tot = bot - top;
    const [big, small] = sides(d.pick, d.other), on = inkOn(big), oc = inkOn(small), soft = on === "#ffffff" ? "rgba(255,255,255,.88)" : on;
    c.fillStyle = CREAM; c.fillRect(0, 0, W, H); header(c, d.brand, d.kind, d.when, top - 108);
    const s = Math.max(tall ? .12 : .14, Math.min(.5, (100 - d.pct) / 100)), cut = top + tot * s, sl = Math.max(12, Math.min(46, tot * s - 124));
    // the smaller side (in a close match it also holds the two facts, so the pick keeps its room)
    c.fillStyle = small; c.fillRect(0, top, W, tot);
    const area = () => { c.beginPath(); c.moveTo(0, cut + sl); c.lineTo(W, cut - sl); c.lineTo(W, bot); c.lineTo(0, bot); c.closePath(); };
    const g = c.createLinearGradient(0, cut, 0, bot); g.addColorStop(0, big); g.addColorStop(1, mix(big, "#000000", .24)); c.fillStyle = g; area(); c.fill();
    const facts = d.facts.slice(0, 2), band = tot * s - sl, up = facts.length > 0 && band >= 335, use = up ? band - 104 : band;
    const k = Math.max(1, Math.min(1.75, use / 190)), mid = top + Math.max(66, up ? use / 2 + 6 : (tot * s) / 2 - sl * .3), cr = 52 * k;
    crest(c, d.other, 62 + cr, mid, cr, "#ffffff");
    const nx = 62 + cr * 2 + 26, pw = txt(c, `${100 - d.pct}%`, 1024, mid + 35 * k, { w: 900, s: 90 * k, f: COND, col: oc, al: "right" }), room = 1024 - pw - 34 - nx, line = d.other.line;
    const nm = lines(c, d.other.name, room, 60 * Math.min(k, 1.5), 30, Math.max(56, use - (line ? 86 : 44))), nh = nm.z * (CAP + (nm.L.length - 1) * GAP), nt = mid - (nh + (line ? 42 : 0)) / 2;
    nm.L.forEach((q, i) => txt(c, q, nx, nt + nm.z * (CAP + i * GAP), { w: 900, s: nm.z, f: COND, col: oc }));
    if (line) txt(c, line, nx + 1, nt + nh + 38, { w: 600, s: 27, col: oc, max: room });
    const factRow = (y, col, faint, tint) => facts.forEach(([l, v, sub], i) => {
      const x = i ? 547 : 48, w = facts.length === 1 ? 984 : 485; box(c, x, y, w, 92, 20, tint);
      txt(c, l, x + 24, y + 34, { w: 600, s: 21, col: faint, max: w - 48 }); const q = txt(c, v, x + 24, y + 78, { w: 800, s: 42, f: COND, col, max: w - 190 }); txt(c, sub, x + 24 + q + 13, y + 76, { w: 500, s: 23, col: faint, max: w - 62 - q });
    });
    const tintOf = (q) => (q === "#ffffff" ? "rgba(255,255,255,.13)" : "rgba(0,0,0,.09)");
    if (up) factRow(top + band - 108, oc, oc, tintOf(oc));
    // the bigger side
    c.save(); area(); c.clip(); c.globalAlpha = .08; crest(c, d.pick, 826, (cut + bot) / 2 + 30, 390); c.restore();
    const ty = bot - 162, fy = ty - (facts.length && !up ? 110 : 0), say = fy - 26;  // ticket, facts and words sit on the bottom edge
    txt(c, d.called, 56, say, { w: 500, s: 27, col: soft, max: 968 });
    txt(c, "The bigger the colour, the better the chance.", 56, say - 38, { w: 700, s: 31, col: on, max: 968 });
    const t0 = cut + sl * .55, end = say - 38 - 58, free = end - t0;
    if (free >= 400) {  // name above, number below
      const r = Math.min(80, 60 + free / 30), cy = t0 + 34 + r, under = cy + r + 34, size = Math.min(tall ? 470 : 360, (end + 6 - under) / CAP);
      crest(c, d.pick, 56 + r, cy, r, "#ffffff"); const x = 56 + 2 * r + 30, hh = 2 * r - 36, h = lines(c, d.pick.name, 1024 - x, 142, 60, hh), ph = h.z * (CAP + (h.L.length - 1) * GAP), y0 = cy - (ph + 36) / 2;
      txt(c, d.said, x + 3, y0 + 19, { w: 700, s: 26, ls: 2.6, col: soft }); bigName(c, d.pick.name, x, y0 + 36, 1024 - x, 142, on, 60, hh);
      const base = under + size * CAP + Math.max(0, (end + 6 - under - size * CAP) / 2);
      const w = txt(c, `${d.pct}%`, 48, base, { w: 900, s: size, f: COND, col: on }), z = Math.min(82, (1024 - 48 - w - 34) / 2.75);
      txt(c, "chance", 48 + w + 34, base - z - 4, { w: 800, s: z, f: COND, col: on }); txt(c, "to win", 48 + w + 34, base - 4, { w: 800, s: z, f: COND, col: on });
    } else {  // a closer match: name and number side by side
      const size = Math.min(290, (free - 30) / CAP), w = (font(c, 900, size, COND), c.measureText(`${d.pct}%`).width), cy = t0 + free / 2 + 14, r = Math.min(76, free / 3.1), x = 56 + 2 * r + 26, max = 1024 - w - 40 - x, hh = Math.max(60, free - 104);
      txt(c, `${d.pct}%`, 1024, cy + size * CAP / 2, { w: 900, s: size, f: COND, col: on, al: "right" }); crest(c, d.pick, 56 + r, cy, r, "#ffffff");
      const n = lines(c, d.pick.name, max, 128, 40, hh), ph = n.z * (CAP + (n.L.length - 1) * GAP), y = cy - (ph + 78) / 2;
      txt(c, d.said, x + 2, y + 17, { w: 700, s: 23, ls: 2, col: soft, max }); bigName(c, d.pick.name, x, y + 34, max, 128, on, 40, hh); txt(c, "to win", x + 2, y + 34 + ph + 40, { w: 700, s: 33, col: on });
    }
    if (!up) factRow(fy, on, soft, tintOf(on));  // two facts, then the result as a ticket
    const [col, word, m] = { right: [GREEN, "RIGHT CALL", "right"], wrong: [RED, "WRONG THIS TIME", "wrong"], live: [OLIVE, "STILL PLAYING", "wait"], none: [MUTE, "NO WINNER", "none"] }[d.state] || [OLIVE, "RESULT TO COME", "wait"];
    box(c, 48, ty, 984, 130, 24, "#ffffff"); c.save(); area(); c.clip(); c.fillStyle = mix(big, "#000000", .24 * (ty + 65 - cut) / (bot - cut)); [48, 1032].forEach((x) => { c.beginPath(); c.arc(x, ty + 65, 19, 0, 7); c.fill(); }); c.restore();
    mark(c, 140, ty + 65, 37, m, col, "#ffffff");
    let rx = 984; const ps = d.pick.score; if (ps) { const a = txt(c, ps, 984, ty + 68, { w: 800, s: 53, f: COND, al: "right" }), b = txt(c, d.pick.overs || "", 984, ty + 102, { w: 500, s: 23, al: "right", col: MUTE }); rx = 984 - Math.max(a, b) - 26; }
    txt(c, word, 204, ty + 64, { w: 900, s: 54, f: COND, col, ls: .8, max: rx - 204 }); txt(c, d.result, 205, ty + 103, { w: 600, s: 29, max: rx - 205 });
    footer(c, d, bot + 6);
  }

  // ---- the record card: every match is a dot
  function recordCard(c, d, tall) {
    const H = tall ? 1920 : 1350, R = d.record, pct = Math.round(R.right / R.n * 100); c.fillStyle = CREAM; c.fillRect(0, 0, W, H); c.save(); c.translate(0, tall ? 270 : 0);
    header(c, d.brand, "Track record", d.when, 40); let y = 142;
    const g = c.createLinearGradient(0, y, W, y + 566); g.addColorStop(0, GREEN); g.addColorStop(1, "#23542c"); box(c, 40, y, 1000, 566, 36, g);
    txt(c, "HOW OFTEN IS THE APP RIGHT?", 88, y + 62, { w: 700, s: 24, ls: 2.4, col: "rgba(255,255,255,.86)" });
    const pw = txt(c, `${pct}%`, 992, y + 262, { w: 900, s: 226, f: COND, col: "#fff", al: "right" });
    txt(c, `${R.right} of ${R.n}`, 84, y + 206, { w: 900, s: 138, f: COND, col: "#fff", max: 904 - pw - 40 }); txt(c, "matches called right", 90, y + 258, { w: 600, s: 38, col: "rgba(255,255,255,.94)", max: 904 - pw - 30 });
    const rows = R.n <= 25 ? 1 : R.n <= 50 ? 2 : R.n <= 160 ? 4 : 6, cols = Math.ceil(R.n / rows), st = Math.min(904 / cols, 904 / (rows === 1 ? 14 : 24)), sy = Math.min(140 / rows, st * 1.12), r = Math.min(st, sy) * .37;
    for (let i = 0; i < R.n; i++) { c.beginPath(); c.arc(88 + Math.floor(i / rows) * st + st / 2, y + 384 + (i % rows - (rows - 1) / 2) * sy, r, 0, 7); c.fillStyle = i < R.right ? "#fff" : "#e08a5a"; c.fill(); }
    txt(c, "Every dot is one real match. White: right. Orange: wrong.", 88, y + 506, { w: 600, s: 28, col: "#fff", max: 904 }); txt(c, d.how, 88, y + 541, { w: 500, s: 22, col: "rgba(255,255,255,.86)", max: 904 });
    y += 590; const L = d.last, good = L.filter((q) => q.ok).length;
    box(c, 40, y, 1000, 222, 30, "#fff", LINE); const w = txt(c, `Last ${L.length} matches`, 72, y + 50, { w: 700, s: 29 }); txt(c, "the team it picked each time", 72 + w + 16, y + 49, { w: 500, s: 23, col: MUTE }); txt(c, `${good} right`, 1008, y + 50, { w: 700, s: 29, al: "right", col: good * 2 >= L.length ? GREEN : RED });
    const step = L.length > 1 ? 844 / 9 : 0; L.forEach((q, i) => { const x = 118 + i * step; crest(c, q.team, x, y + 122, 38); c.fillStyle = "#fff"; c.beginPath(); c.arc(x + 27, y + 154, 20, 0, 7); c.fill(); mark(c, x + 27, y + 154, 16, q.ok ? "right" : "wrong", q.ok ? GREEN : RED, "#fff"); });
    if (L.length === 10) { txt(c, "older", 72, y + 206, { w: 500, s: 19, col: MUTE }); txt(c, "latest", 1008, y + 206, { w: 500, s: 19, al: "right", col: MUTE }); }
    y += 246; d.facts.slice(0, 2).forEach(([l, v, sub], i) => { const x = i ? 551 : 40; box(c, x, y, 489, 118, 26, "#fff", LINE); txt(c, l, x + 28, y + 44, { w: 600, s: 23, col: MUTE, max: 440 }); const q = txt(c, v, x + 28, y + 95, { w: 800, s: 48, f: COND }); txt(c, sub, x + 42 + q, y + 93, { w: 500, s: 24, col: MUTE, max: 420 - q }); });
    y += 118; txt(c, d.about, 540, y + 41, { w: 500, s: 22, al: "center", col: MUTE, max: 968 });
    txt(c, d.made[0], 56, y + 113, { w: 700, s: 26, max: 480 }); txt(c, d.made[1], 56, y + 145, { w: 500, s: 22, col: MUTE, max: 480 }); credit(c, W - 56, y + 116); c.restore();
  }

  async function draw(d, tall, k = 1) {  // k: 2 for print
    const teams = d.type === "record" ? d.last.map((q) => q.team) : [d.pick, d.other];
    await Promise.all([load("logo", d.brand.logo), load("mark", "/static/icons/creator/masur-mark.svg"), load("glow", "/static/icons/creator/masur-glow.svg"), ...teams.map((t) => load(`t:${t.name}`, t.logo))]);
    try { await Promise.all([`600 20px ${SANS}`, `500 20px ${SANS}`, `700 20px ${SANS}`, `800 20px ${COND}`, `900 20px ${COND}`, '400 20px "Masur Display"'].map((f) => document.fonts.load(f, "DARSHAN MASUR 84%"))); } catch { /* the plain fonts */ }
    const cv = document.createElement("canvas"), c = cv.getContext("2d"); cv.width = W * k; cv.height = (tall ? 1920 : 1350) * k; c.scale(k, k); (d.type === "record" ? recordCard : poster)(c, d, tall); return cv;
  }
  const toBlob = (cv, type = "image/png", q) => new Promise((res) => cv.toBlob(res, type, q));
  // A PDF whose one page is the poster and nothing else. Made here, not in the print window, which adds the date, the address and white edges.
  async function pdf(d) {
    const cv = await draw(d, false, 2), jpg = new Uint8Array(await (await toBlob(cv, "image/jpeg", .93)).arrayBuffer()), w = 540, h = w * cv.height / cv.width, put = `q ${w} 0 0 ${h} 0 0 cm /P Do Q`;
    const name = `<FEFF${[...d.title].map((q) => [...Array(q.length)].map((_, i) => q.charCodeAt(i).toString(16).padStart(4, "0")).join("")).join("").toUpperCase()}>`;
    const parts = [], at = []; let n = 0; const enc = new TextEncoder(), add = (x) => { const u = typeof x === "string" ? enc.encode(x) : x; parts.push(u); n += u.length; };
    const obj = (head, body) => { at.push(n); add(`${at.length} 0 obj\n${head}\n`); if (body) { add("stream\n"); add(body); add("\nendstream\n"); } add("endobj\n"); };
    add("%PDF-1.4\n"); obj("<</Type/Catalog/Pages 2 0 R/ViewerPreferences<</DisplayDocTitle true>>>>"); obj("<</Type/Pages/Kids[3 0 R]/Count 1>>"); obj(`<</Type/Page/Parent 2 0 R/MediaBox[0 0 ${w} ${h}]/Resources<</XObject<</P 4 0 R>>>>/Contents 5 0 R>>`);
    obj(`<</Type/XObject/Subtype/Image/Width ${cv.width}/Height ${cv.height}/ColorSpace/DeviceRGB/BitsPerComponent 8/Filter/DCTDecode/Length ${jpg.length}>>`, jpg); obj(`<</Length ${put.length}>>`, put); obj(`<</Title ${name}>>`);
    const xref = n; add(`xref\n0 ${at.length + 1}\n0000000000 65535 f \n${at.map((x) => `${String(x).padStart(10, "0")} 00000 n \n`).join("")}trailer\n<</Size ${at.length + 1}/Root 1 0 R/Info 6 0 R>>\nstartxref\n${xref}\n%%EOF\n`);
    return new Blob(parts, { type: "application/pdf" });
  }

  // ---- the share window
  const I = (p) => `<svg viewBox="0 0 24 24" aria-hidden="true" class="ln">${p}</svg>`;
  const ICON = {
    wa: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2.200a9.800 9.800 0 0 0-8.400 14.800L2.200 21.800l4.900-1.300A9.800 9.800 0 1 0 12 2.200Zm0 17.800a8 8 0 0 1-4.100-1.100l-.3-.2-2.900.8.8-2.800-.2-.3A8 8 0 1 1 12 20Zm4.600-5.900c-.3-.1-1.500-.7-1.700-.8-.2-.1-.4-.1-.6.1l-.8 1c-.1.2-.3.2-.5.1a6.600 6.600 0 0 1-3.300-2.900c-.2-.4.2-.4.6-1.200.1-.2 0-.3 0-.5l-.8-1.800c-.2-.5-.4-.4-.6-.4h-.5c-.2 0-.5.1-.7.3a3 3 0 0 0-.9 2.200c0 1.300.9 2.500 1.100 2.700.1.2 1.900 2.900 4.600 4 1.700.7 2.300.8 3.200.6.500-.1 1.500-.6 1.700-1.200.2-.6.2-1.100.2-1.200-.1-.1-.3-.2-.5-.3Z"/></svg>',
    tg: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M21.600 3.500 2.900 10.800c-1.100.4-1 1.100-.2 1.400l4.700 1.500 1.800 5.600c.2.600.4.7.9.4l2.700-2.100 4.700 3.500c.8.5 1.400.2 1.600-.8l3-14.700c.3-1.300-.4-1.800-1.500-1.500ZM9.700 13.900l8.600-5.500c.4-.3.8-.1.500.2l-7 6.400-.3 3.100-1.800-4.200Z"/></svg>',
    save: I('<path d="M12 4v11M7 10.500l5 5 5-5M5 20h14"/>'), copy: I('<rect x="8.500" y="8.500" width="11" height="11" rx="2.500"/><path d="M15.500 5.500V5A1.500 1.500 0 0 0 14 3.500H6A2.500 2.500 0 0 0 3.500 6v8A1.500 1.500 0 0 0 5 15.500h.5"/>'), more: I('<path d="M6 12h.01M12 12h.01M18 12h.01"/>'),
  };
  const phone = () => /Android|iPhone|iPad|iPod/i.test(navigator.userAgent) || (navigator.maxTouchPoints > 1 && matchMedia("(pointer: coarse)").matches && innerWidth < 900);
  const S = { d: null, tall: false, pics: {}, seq: 0, from: null };
  const pic = () => S.pics[S.tall ? "tall" : "chat"];
  const fileOf = (p) => new File([p.blob], `${S.d.file}${S.tall ? "-status" : ""}.png`, { type: "image/png" });
  const canSend = () => { try { return !!navigator.canShare?.({ files: [new File([new Blob(["x"])], "t.png", { type: "image/png" })] }); } catch { return false; } };
  function el() {
    let m = document.getElementById("shr"); if (m) return m;
    document.body.insertAdjacentHTML("beforeend", `<div class="shr-scrim" id="shr" hidden><div class="shr" role="dialog" aria-modal="true" aria-labelledby="shr-t">
      <div class="shr-pic" id="shr-pic" aria-live="polite"></div>
      <div class="shr-side"><div class="shr-h"><h2 id="shr-t"></h2><p id="shr-sub"></p></div><button type="button" class="shr-x" aria-label="Close">&times;</button>
        <div class="shr-seg" role="group" aria-label="Picture"><button type="button" data-shr-size="chat">Chat</button><button type="button" data-shr-size="tall">Tall, for status</button></div>
        <div class="shr-go"><button type="button" class="wa" data-shr="wa"><i>${ICON.wa}</i>WhatsApp</button><button type="button" class="tg" data-shr="tg"><i>${ICON.tg}</i>Telegram</button>
          <button type="button" data-shr="save"><i>${ICON.save}</i><span>Save image</span></button><button type="button" data-shr="last"></button></div>
        <p class="shr-tip" id="shr-tip" role="status"></p></div></div></div>`);
    m = document.getElementById("shr");
    m.addEventListener("click", (e) => {
      if (e.target === m || e.target.closest(".shr-x")) { close(); return; }
      const z = e.target.closest("[data-shr-size]"); if (z) { S.tall = z.dataset.shrSize === "tall"; show(); return; }
      const b = e.target.closest("[data-shr]"); if (b) send(b.dataset.shr);
    });
    m.addEventListener("keydown", (e) => {
      if (e.key === "Escape") { e.stopPropagation(); close(); return; }
      if (e.key !== "Tab") return;
      const f = [...m.querySelectorAll("button")].filter((q) => !q.disabled && q.offsetParent), i = f.indexOf(document.activeElement);
      if (e.shiftKey && i <= 0) { e.preventDefault(); f.at(-1).focus(); } else if (!e.shiftKey && i === f.length - 1) { e.preventDefault(); f[0].focus(); }
    });
    return m;
  }
  function close() { const m = el(); m.hidden = true; S.wait = null; document.documentElement.classList.remove("shr-on"); S.seq++; Object.values(S.pics).forEach((p) => URL.revokeObjectURL(p.url)); S.pics = {}; S.from?.focus?.({ preventScroll: true }); S.from = null; }
  const tip = (html) => { document.getElementById("shr-tip").innerHTML = html; };
  function tipNow() {
    if (phone()) tip(canSend() ? "Your phone's share list opens with the picture. Pick the app there." : "The picture is saved to your phone. Add it in WhatsApp or Telegram from your photos.");
    else tip("The picture is copied and the app opens. Pick the chat and press <b>Ctrl + V</b>.");
  }
  async function show() {
    const m = el(), seq = ++S.seq, key = S.tall ? "tall" : "chat", d = S.d, hold = document.getElementById("shr-pic");
    m.querySelectorAll("[data-shr-size]").forEach((b) => { const on = b.dataset.shrSize === key; b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); });
    m.querySelectorAll("[data-shr]").forEach((b) => { b.disabled = !S.pics[key]; });
    if (!d) { hold.innerHTML = `<p>Making the picture…</p>`; return; }  // its facts are still on their way
    if (!S.pics[key]) {
      hold.innerHTML = `<p>Making the picture…</p>`;
      try { const blob = await toBlob(await draw(d, S.tall)); if (seq !== S.seq) return; S.pics[key] = { blob, url: URL.createObjectURL(blob) }; }
      catch (err) { if (seq === S.seq) hold.innerHTML = `<p>Couldn't make the picture (${esc(err.message || err)}).</p>`; return; }
    }
    hold.innerHTML = `<img src="${S.pics[key].url}" class="${key}" alt="${esc(d.alt)}">`; m.querySelectorAll("[data-shr]").forEach((b) => { b.disabled = false; });
  }
  // d: the facts, or a promise of them (null: nothing to share, the window closes again); title: what to say meanwhile
  async function open(d, from, tall = false, title = "") {
    const m = el(), later = typeof d?.then === "function"; S.wait = later ? d : null; S.d = later ? null : d; S.tall = tall; S.pics = {}; S.from = from || document.activeElement;
    const name = (q) => { document.getElementById("shr-t").textContent = q.type === "record" ? "Share the record" : "Share this prediction"; document.getElementById("shr-sub").textContent = q.title.replace(/·.*$/, (t) => t.replace(/ /g, "\u00a0")); };
    name(later ? { title } : d); const last = m.querySelector('[data-shr="last"]'), native = phone() && canSend();
    last.innerHTML = native ? `<i>${ICON.more}</i>More` : `<i>${ICON.copy}</i><span>Copy image</span>`; last.dataset.do = native ? "more" : "copy"; tipNow();
    m.hidden = false; document.documentElement.classList.add("shr-on"); m.querySelector(".shr").scrollTop = 0; m.querySelector(".shr-x").focus({ preventScroll: true });
    if (later) {
      show(); let got; try { got = await d; } catch (err) { if (S.wait === d) close(); throw err; }
      if (S.wait !== d) return; if (!got) { close(); return; }  // closed meanwhile, or nothing to share
      S.wait = null; S.d = got; name(got);
    }
    return show();
  }
  function down(url, name) { const a = document.createElement("a"); a.href = url; a.download = name; document.body.append(a); a.click(); a.remove(); }
  const save = (p) => down(p.url, fileOf(p).name);
  // straight to the downloads, without the window (the Predict page's buttons)
  async function saveNow(d, type) { const url = URL.createObjectURL(type === "pdf" ? await pdf(d) : await toBlob(await draw(d, false))); down(url, `${d.file}.${type}`); setTimeout(() => URL.revokeObjectURL(url), 9000); }
  async function copy(p) { await navigator.clipboard.write([new ClipboardItem({ "image/png": p.blob })]); }
  // a web link can't carry a picture into WhatsApp or Telegram: so it goes through the phone's share list, or the clipboard
  const APPS = { wa: ["WhatsApp", "https://web.whatsapp.com/"], tg: ["Telegram", "https://web.telegram.org/"] };
  async function send(what) {
    const p = pic(); if (!p) return;
    if (what === "last") what = el().querySelector('[data-shr="last"]').dataset.do;
    if (what === "save") { save(p); tip(phone() ? "Saved to your phone." : "Saved to your downloads."); return; }
    if (what === "copy") { try { await copy(p); tip("Copied. Press <b>Ctrl + V</b> where you want the picture."); } catch { save(p); tip("This browser can't copy pictures, so it was saved to your downloads instead."); } return; }
    if (phone()) {
      if (canSend()) { try { await navigator.share({ files: [fileOf(p)] }); return; } catch (err) { if (err?.name === "AbortError") return; } }
      save(p); tip(`The picture is saved to your phone. ${APPS[what] ? `Open ${APPS[what][0]} and add it` : "Add it"} from your photos.`); return;
    }
    const [name, url] = APPS[what]; let copied = true;
    try { await copy(p); } catch { copied = false; save(p); }
    window.open(url, "_blank", "noopener");
    tip(copied ? `The picture is copied. In ${name}, pick the chat and press <b>Ctrl + V</b>.` : `The picture was saved. In ${name}, pick the chat and add it from your downloads.`);
  }
  window.sharePoster = { open, draw, save: saveNow };
})();
