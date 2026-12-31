// Match mode (a big broadcast-style scoreboard for a live chase) + Players to watch.
// It shows the app's own chase result (the crease:chase-result event from app.js: no second prediction) and scores by
// pressing the app's own ball buttons. Players to watch come from the read-only /api/players-to-watch. Saves nothing.
(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const M = { body: null, res: null, balls: [], watch: null, watchKey: "", watchFor: null, watchUsed: false, watchSeq: 0, watchFail: false, open: false, more: false };

  // ---------- the app's own results (the same numbers the page shows)
  document.addEventListener("crease:chase-result", (e) => { M.body = e.detail.request; M.res = e.detail.result; if (M.open) draw(); loadWatch(M.body); });
  document.addEventListener("crease:first-result", (e) => { if (e.detail?.request) loadWatch(e.detail.request); });
  // the teams, XIs, ground or format changed (app.js): never leave the previous match's players or chase on the page
  const teamsOf = (b) => [b.mode, b.format, b.batting, b.chasing].join("|");
  const noXi = (d) => !d.batting_xi?.length || !d.chasing_xi?.length;
  let watchTimer = null;
  document.addEventListener("crease:match-changed", (e) => {
    const d = e.detail;
    if (M.body && teamsOf(M.body) !== teamsOf(d)) { M.body = M.res = null; M.balls = []; if (M.open) draw(); }
    if (!M.watchUsed) return;  // nothing asked for yet: the first prediction brings the panel
    if (M.watchFor && teamsOf(M.watchFor) !== teamsOf(d)) { M.watch = null; M.watchKey = ""; M.watchFor = d; M.watchFail = false; M.watchSeq++; paintWatchPanel(); }
    clearTimeout(watchTimer);
    if (d.batting !== d.chasing) watchTimer = setTimeout(() => loadWatch(d), 500);  // wait for a pause in ticking
  });

  // ---------- recent deliveries: every ball the app accepted (from its pad or ours)
  let before = "";
  const scoreNow = () => ["#c-runs-input", "#c-wickets-input", "#c-overs-input"].map((s) => $(s)?.value).join("|");
  document.addEventListener("click", (e) => { if (e.target.closest?.("#chase-step [data-ball]")) before = scoreNow(); }, true);
  document.addEventListener("click", (e) => {
    const b = e.target.closest?.("#chase-step [data-ball]"); if (!b) { if (e.target.closest?.("#chase-reset")) M.balls = []; return; }
    if (scoreNow() === before) return;  // the app refused it (chase over)
    if (b.dataset.ball === "undo") M.balls.pop(); else M.balls.push(b.dataset.ball);
    M.balls = M.balls.slice(-36);
  });

  // ---------- players to watch (read-only check, refreshed only when the teams, XIs, ground or format change)
  async function loadWatch(body) {
    const p = { mode: body.mode, format: body.format, batting: body.batting, chasing: body.chasing, batting_xi: body.batting_xi, chasing_xi: body.chasing_xi, venue: body.venue };
    const key = JSON.stringify(p); if (key === M.watchKey) return;
    clearTimeout(watchTimer); M.watchKey = key; M.watchFor = p; M.watchUsed = true; M.watchFail = false;
    const seq = ++M.watchSeq; let w = null;
    if (noXi(p)) { M.watch = null; paintWatchPanel(); if (M.open) draw(); return; }  // an empty XI has nobody to watch
    try {
      const r = await fetch("/api/players-to-watch", { method: "POST", headers: { "Content-Type": "application/json" }, body: key });
      if (r.ok) w = await r.json();
    } catch { /* server not reachable: "Try again" below */ }
    if (seq !== M.watchSeq) return;  // the match changed meanwhile: a newer answer is on its way
    M.watch = w; if (!w) { M.watchFail = true; M.watchKey = ""; }  // a failed check can be asked again
    paintWatchPanel(); if (M.open) draw();
  }

  const badge = (code) => {
    const src = code && [...document.querySelectorAll(".team-badge")].find((b) => b.textContent.trim() === code);
    if (src) { const c = src.cloneNode(true); c.className = c.className.replace(/\b(sm|md|lg)\b/g, "") + " mm-logo"; c.removeAttribute("id"); return c.outerHTML; }
    return `<span class="team-badge mm-logo">${esc(code)}</span>`;
  };
  const ui = (n) => `<svg class="ui-ic" aria-hidden="true"><use href="/static/icons/ui.svg#${n}"/></svg>`;
  const KIND = { form: "In form", h2h: "Head-to-head", venue: "This ground", phase: "Phase", team: "Vs this team" };
  const watchCards = (rows, compact) => rows.length ? rows.map((p) => `<li class="mw-card ${p.level}">
      <div class="mw-top"><b>${esc(p.name)}</b><span class="mw-role">${{ all: "all-rounder", bowl: "bowler", keep: "keeper" }[p.role] || "batter"}</span>${p.level === "high" ? `<span class="mw-flag">High threat</span>` : ""}</div>
      <ul class="mw-tags">${p.tags.slice(0, compact ? 2 : 5).map((t) => `<li class="k-${t.kind}"><i>${KIND[t.kind] || ""}</i>${esc(t.text)}</li>`).join("")}</ul></li>`).join("")
    : `<li class="mw-none">No one stands out from the data.</li>`;

  // ---------- Players to watch on the Predict page (below the steps, above the button)
  function paintWatchPanel() {
    const host = $("#predict-btn"); if (!host) return;
    let box = $("#mw-panel");
    if (!box) { box = document.createElement("section"); box.id = "mw-panel"; box.className = "mw-panel"; (host.closest(".go-bar") || host).before(box); }
    const w = M.watch;
    if (!w && M.watchFor) {  // being fetched for the new match, or the check failed
      box.hidden = false;
      box.innerHTML = `<div class="mw-head"><h3>Players to watch</h3><small>${noXi(M.watchFor) ? "Tick players in both XIs to see them." : M.watchFail ? `Couldn't load them. <button type="button" class="link-btn" data-mw-retry>Try again</button>` : "Updating for this match…"}</small></div>`;
      return;
    }
    if (!w?.available) { box.hidden = true; return; }
    box.hidden = false;
    box.innerHTML = `<div class="mw-head"><h3>Players to watch</h3><small>${esc(w.venue ? `at ${w.venue} · ` : "")}${w.format === "odi" ? "ODI" : "T20"} · ${esc(w.note)}</small>
        <button type="button" class="chip-btn mw-toggle" data-mw-toggle aria-expanded="${box.classList.contains("mw-open")}">${box.classList.contains("mw-open") ? "Hide players" : "Show players"}</button></div>
      <div class="mw-cols">${["bat", "chase"].map((s) => `<div><h4>${badge(M.watchFor?.[s === "bat" ? "batting" : "chasing"] || "")} ${esc(w.teams[s])} <small>${s === "bat" ? "defending" : "chasing"}</small></h4>
        <ul class="mw-list">${watchCards(w.sides[s], false)}</ul></div>`).join("")}</div>`;
  }

  // the older phone layout: the long list stays shut so Predict winner is close by (hidden everywhere else, see app.css)
  document.addEventListener("click", (e) => {
    const b = e.target.closest?.("[data-mw-toggle]"); if (!b) return;
    const open = b.closest(".mw-panel").classList.toggle("mw-open");
    b.setAttribute("aria-expanded", String(open)); b.textContent = open ? "Hide players" : "Show players";
  });
  document.addEventListener("click", (e) => { if (e.target.closest?.("[data-mw-retry]") && M.watchFor) loadWatch(M.watchFor); });

  // ---------- Match Mode
  const ov = document.createElement("div"); ov.className = "mm"; ov.hidden = true; ov.setAttribute("role", "dialog"); ov.setAttribute("aria-label", "Match mode"); document.body.append(ov);
  const oversText = (balls, per) => `${Math.floor(balls / per)}.${balls % per}`;
  function draw() {
    const b = M.body, r = M.res;
    if (!b || !r) {
      ov.innerHTML = `<div class="mm-bar"><span class="mm-brand">InningsMind · Match mode</span><span></span><button type="button" class="mm-exit" data-mm-exit>${ui("close")}Exit <kbd>Esc</kbd></button></div>
        <div class="mm-empty"><p>Start the chase on the Predict page (pick the teams and press a ball), then open Match mode again.</p></div>`;
      return;
    }
    const per = 6, max = b.format === "odi" ? 300 : 120;
    const [o, bl] = String(b.overs).split("."); const balls = Number(o) * per + Number(bl || 0);
    const runs = Number(b.runs), wk = Number(b.wickets), tgt = Number(b.target), need = Math.max(0, tgt - runs), left = Math.max(0, max - balls);
    const crr = balls ? (runs * 6 / balls).toFixed(2) : "–", rrr = left && need ? (need * 6 / left).toFixed(2) : need ? "–" : "0.00";
    const { bat: bp, chase: cp } = wholePct(Number(r.chase_pct), r.status === "live");  // the same whole numbers as the Predict page
    const t = r.trust || {};
    const dot = (k) => { const i = window.ballInfo(k); return `<span class="mm-ball b-${i.wickets ? "w" : k === "4" ? "four" : k === "6" ? "six" : i.balls ? k === "0" ? "dot" : "run" : "x"}${i.label.length > 2 ? " long" : ""}" title="${i.words}">${i.label}</span>`; };
    const recent = M.balls.slice(-12);
    const side = (code, name, pct, role) => `<div class="mm-team">${badge(code)}<div><span class="mm-tname">${esc(name)}</span><span class="mm-role">${role}</span></div><b class="mm-pct">${pct}%</b></div>`;
    const w = M.watch?.available ? M.watch : null;
    ov.innerHTML = `<div class="mm-bar"><span class="mm-brand">InningsMind · ${b.format === "odi" ? "ODI" : b.mode === "ipl" ? "IPL" : "T20I"} chase</span>
        <span class="mm-trust t-${esc(t.level || "")}" title="${esc(t.right_pct ? `Right ${t.right_pct}% of ${t.matches} test matches ${t.stage_text || ""}` : "")}">${esc(t.label || "")}</span>
        <span class="mm-acts"><button type="button" class="mm-ghost" data-mm-fs>${document.fullscreenElement ? `${ui("minimize")}Exit fullscreen` : `${ui("maximize")}Fullscreen`}</button><button type="button" class="mm-exit" data-mm-exit>${ui("close")}Exit <kbd>Esc</kbd></button></span></div>
      <div class="mm-main">
        <div class="mm-teams">${side(r.batting_code, r.batting_team, bp, "defending")}${side(r.chasing_code, r.chasing_team, cp, "chasing")}</div>
        <div class="mm-prob" aria-label="Win chance: ${esc(r.batting_team)} ${bp}%, ${esc(r.chasing_team)} ${cp}%"><span style="width:${bp}%"></span><span style="width:${cp}%"></span></div>
        <div class="mm-score"><span class="mm-code">${esc(r.chasing_code)}</span><span class="mm-runs">${runs}<i>/</i>${wk}</span><span class="mm-overs">${oversText(balls, per)}<small> / ${max / 6} ov</small></span></div>
        <p class="mm-eq">${esc(need <= 0 ? `${r.chasing_team} reached the target` : wk >= 10 || !left ? `${r.batting_team} defended the total` : `${r.chasing_team} need ${need} off ${left} ball${left === 1 ? "" : "s"} · ${10 - wk} wicket${wk === 9 ? "" : "s"} left${need > 6 * left ? " · even sixes can't win it" : ""}`)}</p>
        <div class="mm-stats"><div><span>Target</span><b>${tgt}</b></div><div><span>Need</span><b>${need}</b></div><div><span>Balls left</span><b>${left}</b></div><div><span>Run rate</span><b>${crr}</b></div><div><span>Required rate</span><b>${rrr}</b></div></div>
        <div class="mm-recent"><span class="mm-lab">Recent</span>${recent.length ? recent.map(dot).join("") : `<span class="mm-muted">balls you add appear here</span>`}</div>
        <div class="mm-pad" role="group" aria-label="Add the next ball">${["0", "1", "2", "3", "4", "6", "wd", "nb", "W", "more", "undo"].map((k) => k === "more" ? `<button type="button" data-more class="p-more" aria-expanded="${M.more}" title="Runs with a wide, no-ball or wicket, byes and more">More</button>` :
          `<button type="button" data-mm-ball="${k}" class="p-${k}">${{ 0: "•", wd: "Wd", nb: "Nb", undo: "↶" }[k] ?? k}</button>`).join("")}</div>
        ${window.moreBalls("mm-ball", M.more)}
      </div>
      ${w ? `<div class="mm-watch">${["bat", "chase"].map((s) => `<div><h4>Watch: ${esc(w.teams[s])}</h4><ul class="mw-list">${watchCards(w.sides[s].slice(0, 3), true)}</ul></div>`).join("")}</div>` : ""}`;
  }
  function open() { M.open = true; draw(); ov.hidden = false; document.body.classList.add("mm-on"); $(".mm-exit", ov)?.focus(); }
  function close() { M.open = false; ov.hidden = true; document.body.classList.remove("mm-on"); if (document.fullscreenElement) document.exitFullscreen().catch(() => {}); }
  ov.addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    if (b.dataset.mmExit !== undefined) close();
    else if (b.dataset.mmFs !== undefined) {
      if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
      else ov.requestFullscreen?.().catch(() => {});
    } else if (b.dataset.more !== undefined) { M.more = !M.more; draw(); $(M.more ? ".mm .ball-more" : ".mm [data-more]")?.scrollIntoView({ block: "nearest" }); if (M.more) $(".mm .bm-ball").focus({ preventScroll: true }); }
    else if (b.dataset.mmBall) {
      M.more = false;
      $(`#chase-step [data-ball="${b.dataset.mmBall}"]`)?.click();  // the app adds the ball and asks for the new chance
      setTimeout(() => M.open && draw(), 0);  // score now; the win chance follows when the app's answer comes back
    }
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && M.open && !document.fullscreenElement) { e.preventDefault(); if (M.more) { M.more = false; draw(); $(".mm [data-more]")?.focus(); } else close(); } });
  let wasFs = false;
  document.addEventListener("fullscreenchange", () => { if (wasFs && !document.fullscreenElement && M.open) draw(); wasFs = !!document.fullscreenElement; if (M.open) draw(); });

  // the entry button, next to "New chase"
  const addEntry = () => {
    const row = $("#chase-step .quick-row"); if (!row || $("[data-mm-open]", row)) return;
    row.insertAdjacentHTML("beforeend", `<button type="button" class="chip-btn" data-mm-open title="A big scoreboard for following the match">${ui("maximize")}Match mode</button>`);
  };
  addEntry(); document.addEventListener("click", (e) => { if (e.target.closest?.("[data-mm-open]")) open(); });

  const css = document.createElement("style"); css.textContent = `
  .mw-panel { margin: 18px 0 0; padding: 16px 18px; border: 1px solid var(--line); border-radius: 16px; background: var(--card); }
  .mw-head { display: flex; flex-wrap: wrap; align-items: baseline; gap: 6px 12px; margin-bottom: 10px; } .mw-head h3 { margin: 0; font-size: 1.05rem; }
  .mw-head small { color: var(--muted); font-size: .76rem; }
  .mw-cols { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 14px; }
  .mw-cols h4 { display: flex; align-items: center; gap: 8px; margin: 0 0 8px; font-size: .92rem; } .mw-cols h4 small { color: var(--muted); font-weight: 400; }
  .mw-list { list-style: none; margin: 0; padding: 0; display: grid; gap: 8px; }
  .mw-card { padding: 9px 11px; border: 1px solid var(--line); border-left: 3px solid var(--line-strong); border-radius: 10px; }
  .mw-card.high { border-left-color: var(--bad); }
  .mw-top { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 8px; } .mw-role { color: var(--muted); font-size: .74rem; }
  .mw-flag { margin-left: auto; font-size: .7rem; padding: 1px 8px; border-radius: 999px; color: var(--bad); border: 1px solid color-mix(in srgb, var(--bad) 55%, transparent); }
  .mw-tags { list-style: none; margin: 6px 0 0; padding: 0; display: grid; gap: 3px; font-size: .8rem; }
  .mw-tags i { font-style: normal; font-size: .68rem; text-transform: uppercase; letter-spacing: .04em; color: var(--accent); margin-right: 6px; } html[data-theme="dark"] .mw-tags i { color: #d9b765; }
  .mw-none { color: var(--muted); font-size: .82rem; }
  body.mm-on { overflow: hidden; }
  .mm { position: fixed; inset: 0; z-index: 9000; display: flex; flex-direction: column; overflow: auto; background: #0e100b; color: #f1eee2;
    font-variant-numeric: tabular-nums; --gold: #d6b25e; --olive: #6f7a3a; }
  .mm[hidden] { display: none; }
  .mm-bar > .mm-exit { margin-left: auto; } .mm-exit svg { margin-right: 6px; vertical-align: -4px; }
  .mm-bar { display: flex; align-items: center; gap: 12px; padding: 12px 20px; background: #16190f; border-bottom: 2px solid var(--gold); }
  .mm-brand { font-weight: 700; letter-spacing: .05em; text-transform: uppercase; font-size: .82rem; color: var(--gold); }
  .mm-trust { font-size: .78rem; padding: 3px 10px; border-radius: 999px; border: 1px solid #5a5f45; color: #d7d3c2; }
  .mm-trust.t-strong { border-color: #4f8a52; color: #8fd18f; } .mm-trust:empty { display: none; }
  .mm-acts { margin-left: auto; display: flex; gap: 8px; }
  .mm-exit, .mm-ghost { font: inherit; font-size: .88rem; font-weight: 600; padding: 8px 14px; border-radius: 10px; cursor: pointer; }
  .mm-exit { background: var(--gold); color: #17180f; border: 0; } .mm-exit kbd { font: inherit; font-size: .7rem; opacity: .7; margin-left: 4px; border: 1px solid currentColor; border-radius: 4px; padding: 0 4px; }
  .mm-ghost { background: none; color: #f1eee2; border: 1px solid #4b5038; }
  .mm-main { flex: 1; display: flex; flex-direction: column; align-items: center; gap: 16px; padding: 22px 20px; max-width: 1100px; width: 100%; margin: 0 auto; box-sizing: border-box; }
  .mm-teams { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; width: 100%; }
  .mm-team { display: flex; align-items: center; gap: 12px; padding: 12px 16px; background: #171a11; border: 1px solid #2c3020; border-radius: 14px; }
  .mm-team:last-child { flex-direction: row-reverse; text-align: right; }
  .mm-logo { width: 52px !important; height: 52px !important; font-size: .9rem !important; flex: none; }
  .mm-tname { display: block; font-weight: 700; font-size: 1.1rem; } .mm-role { color: #a7a48f; font-size: .78rem; text-transform: uppercase; letter-spacing: .05em; }
  .mm-pct { margin-left: auto; font-size: 2rem; font-weight: 800; } .mm-team:last-child .mm-pct { margin-left: 0; margin-right: auto; color: var(--gold); }
  .mm-prob { display: flex; width: 100%; height: 10px; border-radius: 999px; overflow: hidden; background: #262a1c; }
  .mm-prob span:first-child { background: #8c8f78; } .mm-prob span:last-child { background: var(--gold); }
  @media (prefers-reduced-motion: no-preference) { .mm-prob span { transition: width .4s ease; } }
  .mm-score { display: flex; align-items: baseline; gap: 18px; flex-wrap: wrap; justify-content: center; }
  .mm-code { font-size: 1.4rem; font-weight: 700; color: #a7a48f; }
  .mm-runs { font-size: clamp(4rem, 13vw, 8.5rem); font-weight: 800; line-height: .95; letter-spacing: -.02em; } .mm-runs i { font-style: normal; color: #6c6f58; margin: 0 .04em; }
  .mm-overs { font-size: clamp(1.4rem, 4vw, 2.4rem); font-weight: 700; } .mm-overs small { font-size: .5em; color: #a7a48f; font-weight: 500; }
  .mm-eq { margin: 0; font-size: 1.1rem; color: #e6dfc4; text-align: center; }
  .mm-stats { display: grid; grid-template-columns: repeat(5, 1fr); width: 100%; border: 1px solid #2c3020; border-radius: 14px; overflow: hidden; }
  .mm-stats div { padding: 10px 8px; text-align: center; background: #14170e; } .mm-stats div + div { border-left: 1px solid #2c3020; }
  .mm-stats span { display: block; font-size: .7rem; text-transform: uppercase; letter-spacing: .06em; color: #a7a48f; } .mm-stats b { font-size: 1.5rem; }
  .mm-recent { display: flex; flex-wrap: wrap; align-items: center; justify-content: center; gap: 6px; }
  .mm-lab { font-size: .72rem; text-transform: uppercase; letter-spacing: .06em; color: #a7a48f; margin-right: 6px; } .mm-muted { color: #7d7a68; font-size: .85rem; }
  .mm-ball { display: inline-grid; place-items: center; min-width: 32px; height: 32px; padding: 0 4px; box-sizing: border-box; border-radius: 999px; font-weight: 700; font-size: .85rem; background: #2a2e20; color: #e6e1cd; }
  .mm-ball.b-four { background: #3d6b8a; color: #fff; } .mm-ball.b-six { background: var(--gold); color: #17180f; } .mm-ball.b-w { background: #a8443a; color: #fff; }
  .mm-ball.b-x { background: none; border: 1px dashed #6c6f58; } .mm-ball.b-dot { color: #8d8a76; }
  .mm-ball.long { padding: 0 10px; font-size: .78rem; } .mm-pad { display: grid; grid-template-columns: repeat(11, minmax(0, 1fr)); gap: 8px; width: 100%; max-width: 760px; }
  .mm-pad button { font: inherit; font-weight: 700; font-size: 1.1rem; min-height: 50px; border-radius: 12px; cursor: pointer; background: #1d2015; color: #f1eee2; border: 1px solid #3a3e2c; }
  .mm-pad button:hover { border-color: var(--gold); } .mm-pad .p-4 { color: #8ec5e8; } .mm-pad .p-6 { color: var(--gold); } .mm-pad .p-W { color: #ef8d83; }
  .mm-pad .p-wd, .mm-pad .p-nb, .mm-pad .p-undo, .mm-pad .p-more { color: #a7a48f; font-size: .95rem; padding: 0 2px; } .mm-pad .p-more[aria-expanded="true"] { border-color: var(--gold); color: var(--gold); }
  .mm-watch { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; padding: 14px 20px 20px; max-width: 1100px; width: 100%; margin: 0 auto; box-sizing: border-box; }
  .mm-watch h4 { margin: 0 0 8px; font-size: .78rem; text-transform: uppercase; letter-spacing: .06em; color: var(--gold); }
  .mm .mw-card { background: #15180f; border-color: #2c3020; } .mm .mw-card.high { border-left-color: #c9574b; } .mm .mw-role { color: #a7a48f; }
  .mm .mw-flag { color: #ef8d83; border-color: #7a3a33; } .mm .mw-tags i { color: var(--gold); }
  .mm-empty { flex: 1; display: grid; place-items: center; padding: 24px; text-align: center; color: #d7d3c2; }
  .mm :focus-visible { outline: 2px solid var(--gold); outline-offset: 2px; }
  @media (max-width: 700px) {
    .mm-bar kbd { display: none; }
    .mm-bar { flex-wrap: wrap; padding: 10px 12px; } .mm-acts { width: 100%; } .mm-acts button { flex: 1; }
    .mm-main { padding: 14px 12px; gap: 12px; }
    .mm-teams { gap: 8px; } .mm-team { padding: 8px 10px; gap: 8px; flex-wrap: wrap; } .mm-team:last-child { flex-direction: row; text-align: left; }
    .mm-team:last-child .mm-pct { margin-left: auto; margin-right: 0; } .mm-logo { width: 36px !important; height: 36px !important; }
    .mm-tname { font-size: .9rem; } .mm-pct { font-size: 1.4rem; }
    .mm-stats { grid-template-columns: repeat(3, 1fr); } .mm-stats div:nth-child(4) { border-left: 0; } .mm-stats div:nth-child(n+4) { border-top: 1px solid #2c3020; }
    .mm-pad { grid-template-columns: repeat(6, 1fr); } .mm-watch { grid-template-columns: 1fr; padding: 10px 12px 16px; }
  }`;
  document.head.append(css);
})();
