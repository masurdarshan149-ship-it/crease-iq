// The pictures of a match (31 Dec 2026), the same file in all four apps:
//  face   - the result card is both teams' colours, and the line between them moves with the win chance
//  ground - the chase drawn as a cricket ground: every ball is hit out to its place on the boundary, what they still need
//           is in the middle; when the chase ends, the winner's banners unroll on the result card
// app.js gives it the answer (renderResult, renderChase); it works nothing out about the match itself.
(() => {
  const $ = (s, el = document) => el.querySelector(s);
  let app = null;  // { teamStyle, badgeHTML, logoOf, rollTo, canMove }

  // ---- colours
  const rgb = (h) => { const n = parseInt(h.slice(1), 16); return [n >> 16, (n >> 8) & 255, n & 255]; };
  const hex = (c) => `#${c.map((v) => Math.round(v).toString(16).padStart(2, "0")).join("")}`;
  const mix = (a, b, k) => a.map((v, i) => v + (b[i] - v) * k);
  const lin = (c) => c.map((v) => { v /= 255; return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; });
  const lum = (c) => { const [r, g, b] = lin(c); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  const contrast = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
  const lab = (c) => {
    const [r, g, b] = lin(c);
    const l = Math.cbrt(0.4122 * r + 0.5363 * g + 0.0515 * b), m = Math.cbrt(0.2119 * r + 0.6807 * g + 0.1074 * b), s = Math.cbrt(0.0883 * r + 0.2817 * g + 0.63 * b);
    return [0.2105 * l + 0.7936 * m - 0.0041 * s, 1.978 * l - 2.4286 * m + 0.4506 * s, 0.026 * l + 0.7828 * m - 0.8087 * s];
  };
  const apart = (a, b) => { const x = lab(a), y = lab(b); return Math.hypot(...x.map((v, i) => v - y[i])); };
  const WARM = [44, 43, 34], PAPER = [255, 255, 255], INK = [27, 27, 22];
  // a team colour, graded: a little of the theme's warm dark in every one, and never black
  const grade = (h) => { let c = mix(rgb(h), WARM, 0.14); for (let i = 0; i < 12 && lum(c) < 0.032; i++) c = mix(c, PAPER, 0.04); return c; };
  function pair(bat, chase) {  // two colours that can't be taken for each other: the second colour of a team when the first ones are alike
    const a = [grade(bat.c1), grade(bat.c2)], b = [grade(chase.c1), grade(chase.c2)];
    for (const [i, j] of [[0, 0], [0, 1], [1, 0], [1, 1]]) if (apart(a[i], b[j]) >= 0.13) return [a[i], b[j]];
    return [a[0], mix(b[0], PAPER, 0.45)];
  }
  const shades = (c) => {  // top, bottom, and the writing that reads best on both
    const top = mix(c, PAPER, 0.05), low = mix(c, WARM, 0.2), worst = (t) => Math.min(contrast(t, top), contrast(t, low));
    return [hex(top), hex(low), hex(worst(PAPER) >= 4.5 || worst(PAPER) >= worst(INK) ? PAPER : INK)];
  };

  // ---- A: face to face
  const shown = { first: null, chase: null };  // the chasing side's number now on each card
  function build(hero) {
    if ($(".ff-face", hero)) return $(".ff-face", hero);
    const face = document.createElement("div"); face.className = "ff-face"; face.setAttribute("role", "img");
    face.innerHTML = ["a", "b"].map((s) => `<i class="ff-bg ff-${s}"></i>`).join("") + `<i class="ff-seam"></i>`
      + ["a", "b"].map((s) => `<div class="ff-side ff-${s}"><span class="ff-crest"></span><b></b><small></small></div><span class="ff-pct ff-${s}"></span>`).join("");
    hero.classList.add("ff"); hero.closest(".result")?.classList.add("has-ff"); hero.prepend(face);
    const fit = () => {  // room for the smaller side's crest and number, whatever the width
      const w = face.clientWidth; if (!w) return;
      const slant = w < 420 ? 4 : 8; face.style.setProperty("--slant", `${slant}%`); face.style.setProperty("--edge", (Math.min(44, 9200 / w + slant)).toFixed(2));
    };
    if (window.ResizeObserver) new ResizeObserver(fit).observe(face); fit();
    return face;
  }
  function count(face, kind, to) {  // both numbers move together, so they always make 100
    const [a, b] = ["a", "b"].map((s) => $(`.ff-pct.ff-${s}`, face)), from = shown[kind]; shown[kind] = to;
    const put = (v) => { face._now = v; a.textContent = `${100 - v}%`; b.textContent = `${v}%`; };
    const run = face._run = {}; if (from == null || from === to || !app.canMove()) { put(to); return; }
    const start = from === 50 && face._first ? 50 : face._now ?? from, t0 = performance.now(), ms = face._first ? 1100 : 600; face._first = false; put(start);
    const tick = (t) => {
      if (face._run !== run) return;  // a newer answer took over
      const k = Math.min(1, Math.max(0, (t - t0) / ms)); put(Math.round(start + (to - start) * (1 - (1 - k) ** 3))); if (k < 1) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }
  function face(kind, r, chance) {
    const hero = $(`#${kind}-hero`); if (!hero || !app) return;
    const el = build(hero), live = kind === "first" || r.status === "live", e = r.equation;
    const [a, b] = pair(app.teamStyle(r.batting_code), app.teamStyle(r.chasing_code));
    [["a", a], ["b", b]].forEach(([s, c]) => { const [top, low, ink] = shades(c); el.style.setProperty(`--${s}1`, top); el.style.setProperty(`--${s}2`, low); el.style.setProperty(`--${s}t`, ink); });
    const roles = kind === "first" ? [r.input.runs || r.input.overs ? `${r.input.runs}/${r.input.wickets}` : "Bats first", "Chasing"] : ["Defending", `${e.runs}/${e.wickets}`];
    [["a", r.batting_code, roles[0]], ["b", r.chasing_code, roles[1]]].forEach(([s, code, role]) => {
      const side = $(`.ff-side.ff-${s}`, el); if (side.dataset.code !== code) { side.dataset.code = code; $(".ff-crest", side).innerHTML = app.badgeHTML(code, "lg"); $("b", side).textContent = app.teamStyle(code).code; }
      $("small", side).textContent = role;
    });
    const won = live ? null : r.status === "won" ? "b" : r.status === "tied" ? "tie" : "a";
    const to = live ? chance.chase : won === "tie" ? 50 : won === "b" ? 100 : 0;
    const lead = live ? (chance.chase === chance.bat ? "" : chance.chase > chance.bat ? "b" : "a") : won === "tie" ? "" : won;
    for (const s of ["a", "b"]) { el.classList.toggle(`ff-lead-${s}`, lead === s); $(`.ff-side.ff-${s}`, el).classList.toggle("ff-ahead", lead === s); }
    if (hero.classList.contains("revealing") && !el._seen) {  // a new prediction starts level, then swings to its answer
      shown[kind] = 50; el._first = true; el._now = 50; el.classList.add("ff-level"); el.style.setProperty("--p", 50); void el.offsetWidth; el.classList.remove("ff-level");
    }
    el._seen = hero.classList.contains("revealing");
    el.style.setProperty("--p", to);
    if (live) count(el, kind, to);
    else { el._run = {}; shown[kind] = null; el._now = null; $(".ff-pct.ff-a", el).textContent = won === "a" ? "Won" : won === "tie" ? "Tied" : ""; $(".ff-pct.ff-b", el).textContent = won === "b" ? "Won" : won === "tie" ? "Tied" : ""; }
    el.setAttribute("aria-label", live ? `${r.batting_team} ${chance.bat}%, ${r.chasing_team} ${chance.chase}%` : r.verdict || "Result");
  }

  // ---- B: the chase as a cricket ground
  const R = 134, tall = (runs) => 7 + Math.min(runs, 7) * 5;
  function pieces(tl, now) {  // one piece for each step of the score: a tapped ball, or the overs between two typed scores
    const out = []; let was = { balls: 0, runs: 0, wickets: 0 };
    const pts = (tl || []).filter((p) => p.balls <= now.balls && p.runs <= now.runs && p.wickets <= now.wickets).sort((x, y) => x.balls - y.balls);
    if (!pts.length || pts.at(-1).balls !== now.balls) pts.push(now); else pts[pts.length - 1] = now;
    for (const p of pts) {
      const runs = Math.max(0, p.runs - was.runs), gone = Math.max(0, p.wickets - was.wickets);
      if (p.balls > was.balls) out.push({ from: was.balls, to: p.balls, runs, out: gone });
      else if (out.length) { out.at(-1).runs += runs; out.at(-1).out += gone; }  // a wide or no-ball: no new ball, its runs go with the last one
      else continue;  // before the first ball: counted with it
      was = p;
    }
    return out;
  }
  const at = (r, ball, max) => { const a = (ball / max) * 2 * Math.PI - Math.PI / 2; return `${(200 + r * Math.cos(a)).toFixed(1)} ${(200 + r * Math.sin(a)).toFixed(1)}`; };
  const arc = (r, from, to, max) => {  // a whole circle has no start and end, so it stops a hair short
    const end = Math.min(to, from + max * 0.9995); return `M${at(r, from, max)}A${r} ${r} 0 ${end - from > max / 2 ? 1 : 0} 1 ${at(r, end, max)}`;
  };
  const kindOf = (p) => (p.out ? "cg-out" : p.runs >= 6 ? "cg-six" : p.runs >= 4 ? "cg-four" : p.runs ? "cg-run" : "cg-dot");
  // ---- the shot: a ball just scored is hit out to its own line, and the fielders react. Nine of them stand clear of the
  // over numbers (0, 90, 180, 270 degrees in a T20, every 72 in a one-day match)
  const MEN = [[22, 116], [50, 101], [108, 118], [127, 102], [162, 114], [200, 118], [234, 101], [252, 118], [310, 104]]
    .map(([deg, r]) => [200 + r * Math.sin(deg * Math.PI / 180), 200 - r * Math.cos(deg * Math.PI / 180)]);
  const xy = (r, ball, max) => at(r, ball, max).split(" ").map(Number);
  const nearest = (p, k) => MEN.map(([x, y], i) => [Math.hypot(x - p[0], y - p[1]), i]).sort((a, b) => a[0] - b[0]).slice(0, k).map((m) => m[1]);
  const put = ([x, y], more = "") => `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)${more}`;
  function calm(play) { $(".cg-fx", play).innerHTML = ""; play.querySelectorAll(".cg-man").forEach((m) => m.getAnimations?.().forEach((a) => a.cancel())); }
  function runTo(play, i, to, there, back) {
    const step = put([to[0] - MEN[i][0], to[1] - MEN[i][1]]), home = put([0, 0]);
    play.querySelectorAll(".cg-man")[i].animate([{ transform: home }, { transform: step, offset: there }, { transform: step, offset: back }, { transform: home }], { duration: 1700, easing: "ease-in-out" });
  }
  function shot(box, p, max) {  // the time in ms until the ball gets there, when its line may grow
    const play = $(".cg-play", box); calm(play);
    const see = box.getBoundingClientRect(); if (!app.canMove() || !play.animate || see.bottom < 0 || see.top > innerHeight) return 0;
    const fx = $(".cg-fx", play), mid = (p.from + p.to) / 2, kind = kindOf(p), ease = "cubic-bezier(.15, .6, .5, 1)";
    const add = (tag, attrs) => { const el = document.createElementNS("http://www.w3.org/2000/svg", tag); for (const k in attrs) el.setAttribute(k, attrs[k]); fx.append(el); return el; };
    const say = (word) => { const c = $(".cg-call", box); c.className = `cg-call ${kind}`; c.textContent = word; c.getAnimations().forEach((a) => a.cancel());
      c.animate([{ opacity: 0, transform: "translate(-50%, 10px) scale(.85)" }, { opacity: 1, transform: "translate(-50%, 0)", offset: .18 }, { opacity: 1, transform: "translate(-50%, 0)", offset: .75 }, { opacity: 0, transform: "translate(-50%, -6px)" }],
        { duration: 1200, delay: kind === "cg-six" ? 420 : 200, easing: "ease-out", fill: "backwards" }); };
    if (kind === "cg-out") {  // however it fell: they all run together, and the rope turns red
      const spot = xy(107, mid, max); MEN.forEach((_, i) => { const a = i / MEN.length * 2 * Math.PI; runTo(play, i, [spot[0] + 11 * Math.cos(a), spot[1] + 11 * Math.sin(a)], .38, .72); });
      add("path", { class: "cg-rope cg-out", pathLength: 1, d: arc(R - 7, mid, mid + max, max) })
        .animate([{ strokeDasharray: "0 2", opacity: 1 }, { strokeDasharray: "1 2", opacity: 1, offset: .55 }, { strokeDasharray: "1 2", opacity: 0 }], { duration: 1100, easing: "ease-out" });
      say("OUT"); return 250;
    }
    const six = kind === "cg-six", four = kind === "cg-four", from = xy(58, mid, max), ms = six ? 900 : four ? 560 : 600;
    const to = xy(six ? R + 12 : four ? R - 8 : kind === "cg-dot" ? 84 : p.runs === 1 ? 100 : 114, mid, max);
    if (kind !== "cg-dot") add("path", { class: `cg-trail ${kind}`, pathLength: 1, d: `M${from}L${to}` })
      .animate([{ strokeDasharray: "0 2", opacity: .8 }, { strokeDasharray: "1 2", opacity: .8, offset: .6 }, { strokeDasharray: "1 2", opacity: 0 }], { duration: ms * 1.65, easing: "ease-out" });
    if (six) add("ellipse", { class: "cg-shade", rx: 5, ry: 3.4 }).animate([{ transform: put(from), opacity: 1 }, { transform: put(to), opacity: 1 }], { duration: ms });
    const ball = add("circle", { class: "cg-shot", r: 4.6 }), way = (k) => [from[0] + (to[0] - from[0]) * k, from[1] + (to[1] - from[1]) * k];
    if (kind === "cg-dot") { ball.animate([{ transform: put(from), opacity: 1 }, { transform: put(to), opacity: 1, offset: .7 }, { transform: put(to), opacity: 0 }], { duration: 520, easing: "ease-out" }); return 120; }
    if (six) ball.animate(Array.from({ length: 17 }, (_, i) => { const k = i / 16, high = Math.sin(k * Math.PI), [x, y] = way(k); return { transform: put([x, y - high * 38], ` scale(${(1 + high * 1.4).toFixed(2)})`), opacity: 1 }; }), { duration: ms });
    else ball.animate([{ transform: put(from), opacity: 1 }, { transform: put(to), opacity: 1 }], { duration: ms, easing: ease });
    if (four) nearest(to, 2).forEach((i, k) => runTo(play, i, xy(R - 17 - k * 6, mid + max * (k ? .022 : -.017), max), .42, .62));  // too late, both of them
    else if (!six) {
      runTo(play, nearest(to, 1)[0], to, .36, .58);
      ball.animate([{ transform: put(to), opacity: 1 }, { transform: put(from), opacity: 1, offset: .9 }, { transform: put(from), opacity: 0 }], { duration: 420, delay: ms + 40 });
    }
    if (six || four) {
      const wide = max * (six ? .052 : .036);
      add("path", { class: `cg-rope ${kind}`, d: arc(R - 7, mid - wide, mid + wide, max) }).animate([{ opacity: 1 }, { opacity: 0 }], { duration: 800, delay: ms - 60 });
      if (p.runs === 4 || p.runs === 6) say(six ? "SIX" : "FOUR");
    }
    return ms - 40;
  }

  function hit(runs, out, balls) {  // a ball button was tapped: the ball goes at once, its line grows when the new answer is in
    const box = $("#c-ground"); if (!box || !app || !box._max || box.classList.contains("cg-done")) return;
    box._hit = { balls, lands: performance.now() + shot(box, { from: balls - 1, to: balls, runs, out }, box._max) };
  }
  function ground(r, timeline) {
    const root = $("#chase-result"); if (!root || !app || !r?.equation) return;
    let box = $("#c-ground");
    if (!box) {
      box = document.createElement("section"); box.id = "c-ground"; box.className = "cg";
      box.innerHTML = `<div class="cg-ring"><svg viewBox="2 2 396 396" role="img"></svg><svg class="cg-play" viewBox="2 2 396 396" aria-hidden="true"><g class="cg-men">${MEN.map(([x, y]) => `<circle class="cg-man" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="5"/>`).join("")}</g><g class="cg-fx"></g></svg><div class="cg-call" aria-hidden="true"></div><div class="cg-mid" aria-hidden="true"><small class="cg-top"></small><b class="cg-need"></b><small class="cg-off"></small><span class="cg-score"></span></div></div><p class="cg-key" aria-hidden="true"></p>`;
      $(".prob", root).after(box);
    }
    const e = r.equation, now = { balls: e.balls, runs: e.runs, wickets: e.wickets }, max = e.balls + e.balls_left || 120, live = r.status === "live";
    const list = pieces(timeline, now), byBall = max % 6 !== 0 || max === 100, over = (b) => (byBall ? `ball ${b}` : `${Math.floor(b / 6)}.${b % 6}`);
    const width = Math.min(5, (2 * Math.PI * R / max) * 0.72).toFixed(2);
    const key = `${r.batting_code}|${r.chasing_code}|${max}|${now.runs + e.runs_needed}`, last = list.at(-1);
    const grew = box._key === key && last && last.to - last.from === 1 && now.balls > box._balls;
    if (box._key !== key || now.balls < box._balls) calm($(".cg-play", box));  // undone, or another chase
    box._key = key; box._balls = now.balls; box._max = max;
    box.style.setProperty("--cg-side", hex(pair(app.teamStyle(r.batting_code), app.teamStyle(r.chasing_code))[0]));  // the side in the field
    if (grew) box.style.setProperty("--cg-wait", `${box._hit?.balls === now.balls ? Math.max(0, Math.round(box._hit.lands - performance.now())) : shot(box, last, max)}ms`);
    let svg = `<circle class="cg-field" cx="200" cy="200" r="${R - 7}"/><circle class="cg-inner" cx="200" cy="200" r="88"/>`, tags = "", band = false, before = -99, step = 0;
    const peak = (p) => (p.to - p.from === 1 ? (p.out ? Math.max(20, tall(p.runs)) : tall(p.runs)) : tall(p.runs / (p.to - p.from)));
    for (const p of list) {
      const mid = (p.from + p.to) / 2, one = p.to - p.from === 1, kind = kindOf(p), what = `${p.runs} run${p.runs === 1 ? "" : "s"}${p.out ? `, ${p.out} wicket${p.out === 1 ? "" : "s"}` : ""}`;
      const top = peak(p);
      if (one) svg += `<path class="cg-ball ${kind}${grew && p === last ? " cg-new" : ""}" pathLength="1" stroke-width="${width}" d="M${at(R, mid, max)}L${at(R + top, mid, max)}"><title>${over(p.to)}: ${what}</title></path>`;
      else {
        band = true; const a = p.from + max * 0.0012, b = p.to - max * 0.0012, big = b - a > max / 2 ? 1 : 0, O = R + top, I = R - 2.5;
        svg += `<path class="cg-band" d="M${at(O, a, max)}A${O} ${O} 0 ${big} 1 ${at(O, b, max)}L${at(I, b, max)}A${I} ${I} 0 ${big} 0 ${at(I, a, max)}Z"><title>${over(p.from)} to ${over(p.to)}: ${what}</title></path>`;
      }
      if (p.out) {  // the letter stands clear of the bars beside it; wickets close together step outward
        const near = one ? Math.max(...list.filter((q) => q.to > mid - max * 0.022 && q.from < mid + max * 0.022).map(peak)) : top;
        step = (mid - before) / max < 0.03 ? (step + 1) % 2 : 0; before = mid; const [x, y] = at(R + near + 9 + step * 12 + (p.out > 1 ? 7 * Math.abs(Math.sin((2 * Math.PI * mid) / max)) : 0), mid, max).split(" ");
        tags += `<text class="cg-w" x="${x}" y="${(+y + 4.5).toFixed(1)}">${p.out > 1 ? p.out : ""}W</text>`;
      }
    }
    if (live && e.balls_left > 0) svg += `<path class="cg-rest" d="${arc(R, now.balls + max * 0.002, max, max)}"/><path class="cg-rate" d="${arc(R + tall(e.runs_needed / e.balls_left), now.balls + max * 0.004, max, max)}"/>`;
    const every = byBall ? 25 : max > 150 ? 60 : 30;
    for (let b = 0; b < max - every * 0.4; b += every) { const [x, y] = at(R - 23, b, max).split(" "); svg += `<text class="cg-tick" x="${x}" y="${(+y + 4).toFixed(1)}">${byBall ? b : b / 6}</text>`; }
    const pic = $("svg", box); pic.innerHTML = svg + tags;
    const n = (k, one, many = `${one}s`) => `${k} ${k === 1 ? one : many}`, short = e.runs_needed - 1, need = $(".cg-need", box);
    pic.setAttribute("aria-label", `${r.chasing_team} ${e.runs}/${e.wickets}, ${n(e.balls, "ball")} bowled. ${live ? `Need ${e.runs_needed} off ${n(e.balls_left, "ball")}.` : r.verdict || ""}`);
    box.classList.toggle("cg-done", !live);
    $(".cg-top", box).textContent = live ? "Need" : ""; $(".cg-score", box).textContent = `${e.runs}/${e.wickets}`;
    if (live) app.rollTo(need, "cg-need", e.runs_needed);
    else app.rollTo(need, "cg-need", ""), need.textContent =  // "" first: stops a count still running, which would write over "Won"
      r.status === "won" ? "Won" : r.status === "tied" ? "Tied" : `${short}`;
    $(".cg-off", box).textContent = live ? `off ${n(e.balls_left, "ball")}` : r.status === "won" ? `by ${n(e.wickets_in_hand, "wicket")}` : r.status === "tied" ? "super over" : `${short === 1 ? "run" : "runs"} short`;
    const has = new Set(list.filter((p) => p.to - p.from === 1).map(kindOf)), put = (c, t) => `<span><i class="${c}"></i>${t}</span>`;
    $(".cg-key", box).innerHTML = [has.has("cg-dot") && put("cg-dot", "Dot"), has.has("cg-run") && put("cg-run", "1–3"), has.has("cg-four") && put("cg-four", "4 or 5"), has.has("cg-six") && put("cg-six", "6 or more"), list.some((p) => p.out) && put("cg-out", "Wicket"),
      band && put("cg-typed", "Overs typed in one go"), live && put("cg-asked", "Needed from every ball")].filter(Boolean).join("");
    finish(r, timeline);
  }

  // ---- C: the winner's banners. When a chase ends they unroll where the two faces were (web/winner-banner.js)
  const TRIM = { "#f2b705#d97904": "#1c4f94", "#004ba0#2f8ff0": "#c9a24a", "#3a225d#7b55c7": "#c9a24a" };  // Chennai, Mumbai, Kolkata: the other colour on their real kit
  const dye = (h) => (lum(rgb(h)) < 0.032 ? hex(grade(h)) : h);  // never black
  function lower(face) { const wall = $(".ff-wall", face); if (wall) { wall._eye?.disconnect(); wall._size?.disconnect(); window.winnerBanner?.drop(wall); wall.remove(); } face.classList.remove("ff-hung"); }
  function finish(r, timeline) {
    const hero = $("#chase-hero"), face = hero && $(".ff-face", hero); if (!face) return;
    const over = r.status !== "live", won = !over || r.status === "tied" ? null : r.status === "won" ? r.chasing_code : r.batting_code;
    let call = $(".ff-call", hero); const words = $(".rh-glass", hero);
    // the call at the innings break, when this chase was followed from its first ball
    const brk = over ? (timeline || []).find((p) => p.balls === 0) : null, side = brk ? Math.round(brk.pct) : 50;
    const pick = !won || !brk || side === 50 ? null : side > 50 ? r.chasing_code : r.batting_code;
    if (pick && words) {
      if (!call) { call = document.createElement("p"); words.append(call); }
      call.className = `ff-call ${pick === won ? "ff-right" : "ff-wrong"}`;
      call.textContent = `At the innings break: ${pick === r.chasing_code ? r.chasing_team : r.batting_team} ${side > 50 ? side : 100 - side}%, ${pick === won ? "right" : "wrong"}`;
    } else call?.remove();
    if (!won || !window.winnerBanner) { lower(face); return; }
    const e = r.equation, key = `${won}|${r.batting_code}|${r.chasing_code}|${e.runs + e.runs_needed}|${e.runs}/${e.wickets}/${e.balls}`;
    if ($(".ff-wall", face)?.dataset.key === key) return;  // already up
    lower(face);
    const wall = document.createElement("div"); wall.className = "ff-wall"; wall.dataset.key = key; wall.setAttribute("aria-hidden", "true"); face.append(wall); face.classList.add("ff-hung");
    const s = app.teamStyle(won), team = { code: s.code, logo: app.logoOf?.(s.code), c1: dye(s.c1), c2: dye(TRIM[s.c1 + s.c2] || s.c2) };
    const hang = (move) => window.winnerBanner.show(wall, team, move).then(() => {
      let wide = wall.clientWidth;
      if (window.ResizeObserver && wall.isConnected) { wall._size = new ResizeObserver(() => { if (wall.clientWidth && wall.clientWidth !== wide) { wide = wall.clientWidth; window.winnerBanner.still(wall); } }); wall._size.observe(wall); }
    });
    if (!window.IntersectionObserver || !app.canMove()) { hang(false); return; }
    wall._eye = new IntersectionObserver((seen) => { if (seen.some((v) => v.isIntersecting)) { wall._eye.disconnect(); hang(true); } }, { threshold: .4 }); wall._eye.observe(wall);  // it waits until you look
  }
  window.matchView = { init: (tools) => { app = tools; }, face, ground, hit, colours: (a, b) => pair(a, b).map(shades) };
})();
