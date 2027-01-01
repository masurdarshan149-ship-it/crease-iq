// The pictures of a match (31 Dec 2026), the same file in all four apps:
//  face   - the result card is both teams' colours, and the line between them moves with the win chance
//  ground - the chase over by over: a bar for each over, pale bars for what each one left has to bring, and the balls of
//           one over underneath; when the chase ends, the winner's banners unroll on the result card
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
    const words = live ? `${r.batting_team} ${chance.bat}%, ${r.chasing_team} ${chance.chase}%` : r.verdict || "Result"; el.setAttribute("aria-label", words);
    const side = (code, c) => { const [top, , ink] = shades(c); return { code: app.teamStyle(code).code, colour: top, ink, logo: (app.badgeHTML(code).match(/--logo:url\('([^']+)'\)/) || [])[1] || "" }; };  // the win pie (win-pie.js) shows this card's own numbers and colours
    const own = (code) => side(code, rgb(app.teamStyle(code).c1));  // as on the newer phone screen's bar
    const margin = (x) => {  // how a finished chase was won
      const q = x.equation || {}, left = 10 - Number(q.wickets), runs = Number(q.target) - 1 - Number(q.runs);
      return x.status === "won" && left > 0 ? `by ${left} wkt${left === 1 ? "" : "s"}` : x.status === "lost" && runs > 0 ? `by ${runs} run${runs === 1 ? "" : "s"}` : "";
    };
    window.winPie?.set(kind, { a: side(r.batting_code, a), b: side(r.chasing_code, b), phone: { a: own(r.batting_code), b: own(r.chasing_code) }, chance: to, end: live ? "" : won === "tie" ? "tie" : "won", by: margin(r), words }, app.canMove);
  }

  // ---- B: the chase over by over. One bar an over (5 balls in The Hundred): what was scored in it, a red ball for each wicket,
  // and pale bars up to the runs still needed from each one left. Tap a bar to see its balls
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
  const kindOf = (p) => (p.runs >= 6 ? "cg-six" : p.runs >= 4 ? "cg-four" : p.runs ? "cg-run" : "cg-dot");
  function overs(list, max, per) {  // the same pieces, put in their overs: every run and wicket is in exactly one bar or one block
    const cols = Array.from({ length: Math.ceil(max / per) }, (_, i) => ({ balls: Array(Math.min(per, max - i * per)).fill(null), run: 0, four: 0, six: 0, typed: 0, out: 0 })), blocks = [];
    for (const p of list) {
      if (p.to - p.from === 1) {
        const c = cols[Math.floor(p.from / per)]; c.balls[p.from % per] = p; c.out += p.out;
        c[p.runs >= 6 ? "six" : p.runs >= 4 ? "four" : "run"] += p.runs; continue;
      }
      for (let b = p.from; b < p.to; b++) cols[Math.floor(b / per)].balls[b % per] = "typed";
      const a = Math.ceil(p.from / per), z = p.to === max ? cols.length : Math.floor(p.to / per);
      if (z > a) blocks.push({ ...p, a, z, rate: (p.runs / (p.to - p.from)) * per });  // whole overs typed in one go: one block at their average
      else { const c = cols[Math.floor((p.to - 1) / per)]; c.typed += p.runs; c.out += p.out; }
    }
    for (const c of cols) c.runs = c.run + c.four + c.six + c.typed;
    return { cols, blocks };
  }
  const H = 214, HIGH = 30;  // the chart's height, and the most runs an over the needed line climbs to
  function reach(cols, blocks, need, many) {  // the runs at the top of the chart: the tallest bar, its number and its wickets all fit under it
    const fit = (runs, room) => (runs * H) / (H - room);
    return Math.max(12, ...cols.map((c) => fit(c.runs, many ? 8 + c.out * 9 : 22 + c.out * 14)), ...blocks.map((b) => fit(b.rate, 26)), need ? fit(Math.min(need, HIGH), 30) : 0);
  }
  const words = (k, one, many = `${one}s`) => `${k} ${k === 1 ? one : many}`;

  function hit(runs, out, balls) {  // a ball button was tapped: the ball drops at once, its bar grows when the new answer is in
    const box = $("#c-ground"); if (!box || !app || !box._max || box.classList.contains("cg-done")) return;
    box._hit = { balls, lands: performance.now() + drop(box, { runs, out }, balls) };
  }
  function drop(box, p, balls) {  // the time in ms until the ball lands
    const chart = $(".cg-chart", box), col = box.querySelectorAll(".cg-o")[Math.floor((balls - 1) / box._per)], see = chart.getBoundingClientRect();
    if (!col || !app.canMove() || !chart.animate || see.bottom < 0 || see.top > innerHeight) return 0;
    const x = col.offsetLeft + col.offsetWidth / 2, low = $(".cg-bar", col).offsetHeight, kind = p.out ? "cg-out" : kindOf(p);
    const ball = document.createElement("i"); ball.className = "cg-drop"; ball.style.left = `${x}px`; ball.style.bottom = `${low}px`; chart.append(ball);
    ball.animate([{ transform: `translate(-50%, ${low + 14 - H}px)`, opacity: 0 }, { opacity: 1, offset: .2 }, { transform: "translate(-50%, 0)", opacity: 1 }], { duration: 260, easing: "cubic-bezier(.5, 0, .9, .6)" }).onfinish = () => ball.remove();
    const word = p.out ? "OUT" : p.runs === 6 ? "SIX" : p.runs === 4 ? "FOUR" : "";
    if (word) {
      $(".cg-call", chart)?.remove(); const say = document.createElement("div"); say.className = `cg-call ${kind}`; say.textContent = word; chart.append(say);
      const half = say.offsetWidth / 2; say.style.left = `${Math.min(Math.max(x, half), chart.clientWidth - half)}px`; say.style.bottom = `${Math.min(low + (p.runs * H) / box._top + 30, H - 28)}px`;
      say.animate([{ opacity: 0, transform: "translate(-50%, 10px) scale(.85)" }, { opacity: 1, transform: "translate(-50%, 0)", offset: .18 }, { opacity: 1, transform: "translate(-50%, 0)", offset: .75 }, { opacity: 0, transform: "translate(-50%, -6px)" }],
        { duration: 1100, delay: 200, easing: "ease-out", fill: "backwards" }).onfinish = () => say.remove();
    }
    return 230;
  }

  function look(box) {  // the balls of one over: the last one bowled, or the bar that was tapped
    const { cols, balls, live } = box._now, per = box._per, i = box._sel ?? (balls ? Math.floor((balls - 1) / per) : 0), c = cols[i], from = i * per;
    box.querySelectorAll(".cg-o").forEach((o, k) => o.classList.toggle("cg-sel", k === i));
    const bowled = Math.max(0, Math.min(c.balls.length, balls - from)), typed = c.balls.filter((b) => b === "typed").length, runs = c.balls.reduce((n, b) => n + (b?.runs || 0), 0);
    $(".cg-name", box).textContent = per === 6 ? `Over ${i + 1}` : `Balls ${from + 1}–${from + c.balls.length}`;
    $(".cg-balls", box).innerHTML = c.balls.map((b) => {
      if (!b) return live ? `<i class="cg-wait"></i>` : "";
      if (b === "typed") return `<i class="cg-dot">–</i>`;
      return `<i class="${b.out ? "cg-out" : kindOf(b)}" title="${words(b.runs, "run")}${b.out ? `, ${words(b.out, "wicket")}` : ""}">${b.out ? (b.runs ? `W<small>+${b.runs}</small>` : "W") : b.runs || "•"}</i>`;
    }).join("");
    $(".cg-sum", box).textContent = !bowled ? (live ? "Still to come" : "Not bowled") : typed === bowled ? "Typed in" : `${words(runs, "run")}${typed ? " tapped" : bowled < c.balls.length && live ? " so far" : ""}`;
  }
  function pick(box, i, spoken) {
    const last = box._now.cols.length - 1; i = Math.min(last, Math.max(0, i));
    box._sel = box._sel === i && !spoken ? null : i; $(".cg-over", box).setAttribute("aria-live", spoken ? "polite" : "off"); look(box);
  }
  function make(root) {
    const box = document.createElement("section"); box.id = "c-ground"; box.className = "cg";
    box.innerHTML = `<div class="cg-head"><b class="cg-need"></b><span class="cg-off"></span><span class="cg-score"></span></div><p class="cg-rates"></p>`
      + `<div class="cg-chart" tabindex="0" role="group"><div class="cg-lines"></div><div class="cg-cols"></div><div class="cg-blocks"></div><div class="cg-line"><span></span></div></div><div class="cg-axis" aria-hidden="true"></div>`
      + `<div class="cg-over"><b class="cg-name"></b><div class="cg-balls"></div><span class="cg-sum"></span></div><p class="cg-key" aria-hidden="true"></p>`;
    const chart = $(".cg-chart", box);
    chart.addEventListener("click", (e) => { const o = e.target.closest(".cg-o"); if (o) pick(box, [...o.parentNode.children].indexOf(o)); });
    chart.addEventListener("keydown", (e) => {
      const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key]; if (!step || e.ctrlKey || e.metaKey || e.altKey) return;
      e.preventDefault(); e.stopPropagation(); pick(box, (box._sel ?? Math.floor(Math.max(0, box._now.balls - 1) / box._per)) + step, true);
    });
    if (window.ResizeObserver) new ResizeObserver(() => box._now && place(box)).observe(chart);
    $(".prob", root).after(box); return box;
  }
  function place(box) {  // words that only fit when their part of the chart is wide enough
    const wide = $(".cg-chart", box).clientWidth, one = wide / box._now.cols.length; if (!wide) return;
    const line = $(".cg-line", box); const clear = wide - Math.ceil(box._now.balls / box._per) * one;  // the overs with no bar in them yet
    line.classList.toggle("cg-tight", wide - box._now.start * one < 104 || clear < 104); line.classList.toggle("cg-tiny", clear < 84);
    box.querySelectorAll(".cg-block").forEach((b, k) => { const p = box._now.blocks[k], w = (p.z - p.a) * one, high = (p.rate * H) / box._top;
      b.classList.toggle("cg-short", w < 150 || high < 52); b.classList.toggle("cg-slim", w < 62 || high < 30); b.classList.toggle("cg-nowk", w < p.out * 16); b.classList.toggle("cg-bare", w < 12); });
  }
  function ground(r, timeline) {
    const root = $("#chase-result"); if (!root || !app || !r?.equation) return;
    const box = $("#c-ground") || make(root), e = r.equation, now = { balls: e.balls, runs: e.runs, wickets: e.wickets }, max = e.balls + e.balls_left || 120, live = r.status === "live";
    const hundred = max % 6 !== 0 || max === 100, per = hundred ? 5 : 6, each = hundred ? "every 5 balls" : "an over", at = (b) => (hundred ? `${b} balls` : `${Math.floor(b / 6)}.${b % 6} overs`);
    const list = pieces(timeline, now), { cols, blocks } = overs(list, max, per), many = cols.length > 25;
    const need = live && e.balls_left ? (e.runs_needed / e.balls_left) * per : 0, pace = now.balls ? (now.runs / now.balls) * per : 0;
    const top = reach(cols, blocks, need, many), high = (n) => `${((Math.min(n, top) * H) / top).toFixed(1)}px`, start = Math.floor(now.balls / per);
    const key = `${r.batting_code}|${r.chasing_code}|${max}|${now.runs + e.runs_needed}`;
    if (box._key !== key || now.balls !== box._now.balls) box._sel = null;  // back to the over being bowled
    if (box._key !== key) {
      $(".cg-cols", box).innerHTML = cols.map(() => `<div class="cg-o"><i class="cg-ghost"></i><div class="cg-up"><div class="cg-bar"><i class="cg-typed"></i><i class="cg-run"></i><i class="cg-four"></i><i class="cg-six"></i></div></div></div>`).join("");
      const every = many ? 10 : cols.length > 10 ? (hundred ? 4 : 5) : 1;
      $(".cg-axis", box).innerHTML = cols.map((c, i) => `<span>${(i === 0 && !hundred) || (i + 1) % every === 0 ? (hundred ? Math.min(max, (i + 1) * 5) : i + 1) : ""}</span>`).join("");
      $(".cg-lines", box).innerHTML = [5, 10, 15, 20, 25, 30, 40, 50].map((t) => `<div data-t="${t}"><span>${t}</span></div>`).join("");
    }
    box.classList.toggle("cg-many", many); box.classList.toggle("cg-done", !live);
    box.style.setProperty("--cg-wait", `${box._hit?.balls === now.balls ? Math.max(0, Math.round(box._hit.lands - performance.now())) : 0}ms`); box._hit = null;
    Object.assign(box, { _key: key, _max: max, _per: per, _top: top, _now: { cols, blocks, balls: now.balls, live, start } });
    const step = top > 24 ? 10 : 5;
    box.querySelectorAll(".cg-lines > div").forEach((l) => { const t = +l.dataset.t; l.style.bottom = `${(t * H) / top}px`; l.style.opacity = t % step === 0 && t < top * .97 ? 1 : 0; });
    box.querySelectorAll(".cg-o").forEach((o, i) => {
      const c = cols[i], bowled = Math.min(c.balls.length, now.balls - i * per), up = $(".cg-up", o);
      $(".cg-ghost", o).style.height = live && bowled < c.balls.length ? high(Math.min(need, HIGH)) : "0px";
      for (const k of ["typed", "run", "four", "six"]) $(`.cg-${k}`, o).style.height = high(c[k]);
      const inBlock = blocks.some((b) => i >= b.a && i < b.z), show = !inBlock && (c.runs > 0 || c.out > 0 || bowled === c.balls.length);
      let n = $(".cg-n", up); if (show && !many) { if (!n) { n = document.createElement("b"); n.className = "cg-n"; $(".cg-bar", up).after(n); } n.textContent = c.runs; } else n?.remove();
      const balls = up.querySelectorAll(".cg-wk"); balls.forEach((b, k) => { if (k >= c.out) b.remove(); });
      for (let k = balls.length; k < c.out; k++) { const b = document.createElement("i"); b.className = "cg-wk"; up.append(b); }
    });
    $(".cg-blocks", box).innerHTML = blocks.map((b) => `<div class="cg-block" style="left:${(b.a / cols.length) * 100}%;width:${((b.z - b.a) / cols.length) * 100}%;height:${high(b.rate)}"><span class="cg-row">${`<i class="cg-wk"></i>`.repeat(b.out)}</span><b>${b.runs}<i>${b.from ? " runs" : `/${b.out}`}</i></b><small>typed in at ${at(b.to)}</small></div>`).join("");
    const line = $(".cg-line", box); line.style.cssText = `left:${(start / cols.length) * 100}%;bottom:${high(Math.min(need, HIGH))};opacity:${live ? 1 : 0}`; $("span", line).innerHTML = need ? `${need.toFixed(1)}<i> ${hundred ? "per 5" : each}</i>` : "";
    const short = e.runs_needed - 1, big = $(".cg-need", box);
    if (live) app.rollTo(big, "cg-need", e.runs_needed);
    else app.rollTo(big, "cg-need", ""), big.textContent =  // "" first: stops a count still running, which would write over "Won"
      r.status === "won" ? "Won" : r.status === "tied" ? "Tied" : "Lost";
    box.dataset.end = live || r.status === "tied" ? "" : r.status === "won" ? "won" : "lost";
    $(".cg-off", box).textContent = live ? `needed off ${words(e.balls_left, "ball")}` : r.status === "won" ? `by ${words(e.wickets_in_hand, "wicket")}` : r.status === "tied" ? "super over" : `by ${words(short, "run")}`;
    $(".cg-score", box).innerHTML = `${e.runs}/${e.wickets}<small>${at(e.balls).replace("overs", "ov")}</small>`;
    $(".cg-rates", box).innerHTML = [now.balls && `<span>Scoring <b>${pace.toFixed(1)}</b> ${each}</span>`, live && `<span class="cg-asked">Need <b>${need.toFixed(1)}</b> ${each}</span>`].filter(Boolean).join("");
    $(".cg-chart", box).setAttribute("aria-label", `${r.chasing_team} ${e.runs}/${e.wickets}, ${words(e.balls, "ball")} bowled. ${live ? `Need ${e.runs_needed} off ${words(e.balls_left, "ball")}.` : r.verdict || ""} Left and right arrow keys go through the overs.`);
    const any = (k) => cols.some((c) => c[k]), put = (c, t) => `<span><i class="${c}"></i>${t}</span>`;
    $(".cg-key", box).innerHTML = [any("run") && put("cg-run", "1–3"), any("four") && put("cg-four", "4 or 5"), any("six") && put("cg-six", "6 or more"), now.wickets > 0 && put("cg-wk", "Wicket"),
      (blocks.length || any("typed")) && put("cg-typed", "Typed in one go"), live && put("cg-ghost", "Still needed")].filter(Boolean).join("");
    place(box); look(box);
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
