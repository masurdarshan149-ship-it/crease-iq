// New phone layout (22 Dec 2026). Step 1: five tabs, a More menu, bigger text and buttons. Step 2: the live chase screen,
// score, win chance and ball buttons together. Step 3: Predict in two views,
// short steps with one button bar, then the answer on one screen. Step 4: one team's XI at a time, and one sheet for
// every way to fill it. Step 5: History and Accuracy a part at a time. Phones only, and only when
// switched on (Data page, "New phone layout"; off by default, remembered on this device). It opens the app's own pages
// and buttons and changes no prediction, setting or saved record. All styles are in mobile-v2.css under html.m2.
// To remove it: delete the two mobile-v2 files and their lines in index.html and sw.js.
// iPhones ignore the page's own "no zoom" line, so the two-finger gesture is refused here (touch screens only)
if (matchMedia("(pointer: coarse)").matches) document.addEventListener("gesturestart", (e) => e.preventDefault(), { passive: false });
(() => {
  const html = document.documentElement, $ = (s, r = document) => r.querySelector(s);
  const KEY = "cwp.mobileV2", nav = $(".topbar .tabs"); if (!nav) return;
  const isOn = () => { try { return localStorage.getItem(KEY) === "1"; } catch { return false; } };
  const publicCopy = html.classList.contains("public"), online = !!window.creaseSquad?.public || publicCopy;
  const icon = (d) => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${d}"/></svg>`;

  // ---------- the switch
  const box = document.createElement("section"); box.className = "panel m2-switch"; box.setAttribute("aria-labelledby", "m2-title");
  box.innerHTML = `<div><h2 id="m2-title" class="sub">New phone layout</h2><p class="muted small">Five tabs, a More menu, bigger text and buttons. Only on phones, only on this device. Switch back any time.</p></div>
    <button type="button" role="switch" class="m2-toggle" aria-labelledby="m2-title"><i aria-hidden="true"></i></button>`;
  const motion = !online && $('section[aria-labelledby="motion-title"]');
  const place = () => {  // on the page at phone width only: even hidden, it would change the spacing of the desktop Data page
    if (!html.classList.contains("m-phone")) box.remove(); else if (!box.isConnected) { if (motion) motion.before(box); else $(".footer")?.prepend(box); }
  };
  const sw = $("button", box);

  // ---------- the More tab and its menu
  const more = document.createElement("button"); more.type = "button"; more.className = "m2-more"; more.setAttribute("aria-haspopup", "dialog");
  more.innerHTML = `${icon("M5 12h.01M12 12h.01M19 12h.01")}<span>More</span>`; nav.append(more);
  const goHash = (h) => () => { location.hash = h; scrollTo(0, 0); };
  const press = (sel) => () => $(sel)?.click();
  // the app's own "Suggested XI" link; its step is folded shut on phones, so open that step too
  const suggested = () => { press('.footer [data-home-go="xi"]')(); setTimeout(() => { const st = $("#xi-bat")?.closest(".step"); if (st?.classList.contains("m-closed")) $(".step-head", st).click(); setTimeout(() => $("#xi-bat-suggest")?.scrollIntoView({ block: "center" }), 700); }, 500); };
  // the app's own "Matchups & form" link, then open the box it's folded into on phones
  const matchups = () => {
    press('.footer [data-home-go="matchups"]')(); let tries = 0;
    const t = setInterval(() => { const ins = $("#insights"), fold = ins?.closest(".m-fold"); if (++tries > 30) clearInterval(t); if (!ins || ins.hidden || page() !== "predict") return; clearInterval(t); if (fold && !fold.classList.contains("open")) $(".m-fold-btn", fold).click(); }, 100);
  };
  const ITEMS = [
    ["Accuracy", "How often it's right", "M4 4v16h16M8 15l3.5-4 3 2.500L20 8", goHash("#accuracy"), "accuracy"],
    !online && ["Replay", "A past match, over by over", "M4 12a8 8 0 1 0 2.400-5.700L4 8.700M4 4v4.700h4.700M10.500 9v6l4.500-3z", goHash("#replay"), "replay"],
    ["Matchups and form", "Batter v bowler, last 10, grounds", "M9 11a3.500 3.500 0 1 0 0-7 3.500 3.500 0 0 0 0 7zM2.500 20c0-3.600 2.900-6 6.500-6s6.500 2.400 6.500 6M16 4.600a3.500 3.500 0 0 1 0 6.300M18 14.600c2.100.8 3.500 2.700 3.500 5.400", matchups],
    ["Suggested XI", "A balanced eleven for the team batting first", "M12 4l2.500 5.200 5.700.8-4.100 4 1 5.700-5.100-2.700-5.100 2.700 1-5.700-4.100-4 5.700-.8z", suggested],
    !online && ["Update squad", "The team batting first: links or names", "M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01", () => window.creaseSquadWindow?.("bat")],
    !online && ["Data and model", "Updates, backups, how it works", "M12 9c4.400 0 8-1.300 8-3s-3.600-3-8-3-8 1.300-8 3 3.600 3 8 3zM4 6v12c0 1.700 3.600 3 8 3s8-1.300 8-3V6M4 12c0 1.700 3.600 3 8 3s8-1.300 8-3", goHash("#data"), "data"],
    ["Appearance", "Style, text size, spacing", "M12 3a9 9 0 1 0 0 18c1.400 0 2-1 1.600-2.200-.5-1.400.4-2.800 2-2.800H18a3 3 0 0 0 3-3c0-5.500-4-10-9-10zM7.500 11h.01M10 7.500h.01M14.500 7.500h.01", () => window.creaseAppearance?.()],
  ].filter(Boolean);
  const dlg = document.createElement("dialog"); dlg.className = "m2-sheet"; dlg.setAttribute("aria-labelledby", "m2-more-title");
  dlg.innerHTML = `<div class="m2-in"><header><h2 id="m2-more-title" tabindex="-1">More</h2><button type="button" data-m2-close aria-label="Close">${icon("M6 6l12 12M18 6L6 18")}</button></header>
    <div class="m2-list">${ITEMS.map(([t, s, d, , v], i) => `<button type="button" data-m2="${i}" ${v ? `data-view="${v}"` : ""}>${icon(d)}<span><b>${t}</b><small>${s}</small></span></button>`).join("")}</div>
    <button type="button" class="m2-off" data-m2-off>Go back to the old phone layout</button></div>`;
  document.body.append(dlg);

  const page = () => location.hash.slice(1);
  const mark = () => { const v = page(), on = ["accuracy", "replay", "data"].includes(v); more.classList.toggle("active", on); dlg.querySelectorAll("[data-view]").forEach((b) => (b.dataset.view === v ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current"))); };
  // the phone's Back button closes the menu first; a chosen page opens only after the menu's own step in the browser history is gone
  let then = null;
  const open = () => { if (dlg.open) return; mark(); dlg.showModal(); $("h2", dlg).focus({ preventScroll: true }); history.pushState({ m2: 1 }, ""); };
  const close = (f = null) => { if (!dlg.open) { f?.(); return; } then = f; if (history.state?.m2) history.back(); else done(); };
  const done = () => { if (dlg.open) dlg.close(); const f = then; then = null; if (f) f(); else more.focus({ preventScroll: true }); };
  addEventListener("popstate", () => { if (dlg.open && !history.state?.m2) done(); });
  if (history.state?.m2) history.replaceState(null, "");  // reloaded with the menu open: it doesn't come back
  more.addEventListener("click", open);
  dlg.addEventListener("cancel", (e) => { e.preventDefault(); close(); });
  dlg.addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (e.target === dlg || b?.dataset.m2Close !== undefined) close();
    else if (b?.dataset.m2) close(ITEMS[b.dataset.m2][3]);
    else if (b?.dataset.m2Off !== undefined) close(() => set(false));
  });
  addEventListener("hashchange", mark);

  // ---------- step 2: the live chase screen. The card repeats the app's own answer (crease:chase-result) and the buttons
  // under it are the app's own ball buttons, so there is no second prediction and no second way of scoring.
  const step = $("#chase-step"), form = $("#predict-form"), result = $("#chase-result"), watch = "m2-watch-open";
  const live = { r: null, max: 120, balls: [], before: "" };
  const make = (tag, cls, inner = "") => { const e = document.createElement(tag); e.className = cls; e.innerHTML = inner; return e; };
  const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const card = make("section", "m2-live", `<div class="m2-l-top"><span class="m2-l-teams"></span><button type="button" data-m2-setup>Change match</button></div>
    <button type="button" class="m2-l-score" data-m2-edit aria-expanded="false"><span><b class="m2-l-runs"></b> <span class="m2-l-overs"></span></span><span class="m2-l-target"><small>Target</small><b></b></span><i>Edit score</i></button>
    <p class="m2-l-need"></p>
    <div class="m2-l-chance"><span class="m2-l-who"></span><b class="m2-l-pct"></b><span class="m2-l-swing"></span>
      <div class="m2-l-names"><span></span><span></span></div><div class="m2-l-bar" aria-hidden="true"><i></i><i></i></div></div>
    <button type="button" class="m2-l-new" hidden>Start a new chase</button><p class="sr-only" role="status"></p>`);
  card.setAttribute("aria-label", "Live chase");
  const recent = make("div", "m2-balls"), note = make("p", "m2-l-note"), setup = make("h2", "m2-setup", "Match setup");
  const watchBtn = make("button", "m2-watch", `<span><b>Players to watch</b><small>Who could swing this match</small></span><i aria-hidden="true"></i>`);
  note.hidden = true; watchBtn.type = "button"; watchBtn.setAttribute("aria-expanded", "false");
  step.prepend(card); $(".ball-pad", step).before(recent); $(".ball-pad", step).after(note); form.prepend(setup); form.append(watchBtn);
  const c = (sel) => $(sel, card), val = (sel) => $(sel)?.value || "";
  const scoreNow = () => ["#c-runs-input", "#c-wickets-input", "#c-overs-input", "#target-input"].map(val).join("|");
  const ballsOf = (o) => { const [a, b] = String(o).split("."); return (+a || 0) * 6 + (+b || 0); };
  const say = (sel, t) => { const e = c(sel); if (e.textContent !== t) e.textContent = t; };
  // the score changes the moment a button is tapped; the chance is dimmed until the app's answer for that ball arrives
  const paintScore = () => {
    const runs = +val("#c-runs-input") || 0, target = +val("#target-input") || 0, overs = val("#c-overs-input"), need = target - runs, left = Math.max(0, live.max - ballsOf(overs));
    say(".m2-l-runs", `${runs}/${val("#c-wickets-input") || 0}`); say(".m2-l-overs", `${overs} ov`); say(".m2-l-target b", target ? String(target) : "–");
    step.classList.toggle("m2-notarget", !target);  // no target yet: its box shows without "Edit score"
    c(".m2-l-need").innerHTML = !target ? "Enter the target below to start" : need > 0 && left > 0 ? `Need <b>${need}</b> off <b>${left}</b> ball${left === 1 ? "" : "s"} <small>${(need / left * 6).toFixed(1)} an over${ballsOf(overs) ? ` · scoring at ${(runs / ballsOf(overs) * 6).toFixed(1)}` : ""}</small>` : "";
    recent.innerHTML = !live.balls.length ? `<small>${target && left && need > 0 ? "Tap a button for every ball" : ""}</small>` : `<span class="sr-only">Last balls:</span>` + live.balls.slice(-9).map((b) => `<span class="${window.ballInfo(b).wickets ? "w" : b === "4" || b === "6" ? "b" : ""}${window.ballInfo(b).label.length > 2 ? " long" : ""}">${window.ballInfo(b).label}</span>`).join("");
  };
  const waiting = (on) => card.classList.toggle("wait", on);
  const teamName = (sel) => { const s = $(sel); return s?.selectedOptions[0]?.textContent.trim() || ""; };
  const blank = (why = "") => {  // never leave another match's (or another ball's) chance on the screen
    live.r = null; waiting(false); say(".m2-l-who", why); say(".m2-l-pct", "–"); say(".m2-l-swing", ""); card.classList.add("none"); card.classList.remove("over"); c(".m2-l-new").hidden = true; note.hidden = true; paintTeams(); paintScore();
  };
  const paintTeams = () => { c(".m2-l-teams").innerHTML = `<b>${esc(teamName("#chasing-select"))}</b> chasing ${esc(teamName("#batting-select"))}`; };
  const paintResult = (r) => {
    live.r = r; const on = r.status === "live", e = r.equation, ch = r.winner === r.chasing_team;
    if (on) live.max = e.balls_left + ballsOf(e.overs_text);
    card.classList.remove("none"); card.classList.toggle("over", !on); waiting(false); paintTeams(); paintScore(); c(".m2-l-new").hidden = on;
    const w = wholePct(r.chase_pct, on), chase = w.chase, p = ch ? chase : w.bat;
    say(".m2-l-who", on ? `${r.winner} ahead` : r.verdict); say(".m2-l-pct", on ? `${p}%` : "");
    const m = on && ($("#c-swing")?.textContent || "").match(/([▲▼]) ([\d.]+)/), sw2 = c(".m2-l-swing");
    say(".m2-l-swing", m ? `${m[1]} ${m[2]} for ${r.chasing_code}` : ""); sw2.classList.toggle("down", !!m && m[1] === "▼");
    const [a, b] = c(".m2-l-names").children; a.textContent = `${r.batting_code} ${100 - chase}%`; b.textContent = `${chase}% ${r.chasing_code}`;
    ["#c-bat-bar", "#c-chase-bar"].forEach((sel, i) => { const el = c(".m2-l-bar").children[i]; el.style.width = `${i ? chase : 100 - chase}%`; el.style.background = $(sel)?.style.getPropertyValue("--c1") || ""; });
    const notes = on ? ["#c-blend-note", "#c-data-note"].map((x) => $(x)).filter((x) => x && !x.hidden).map((x) => x.textContent.trim()).filter(Boolean) : [];
    note.textContent = notes.join(" "); note.hidden = !notes.length;
    c("[role=status]").textContent = `${c(".m2-l-runs").textContent}. ${on ? `${r.winner} ${p}%` : r.verdict}`;
  };
  document.addEventListener("crease:chase-result", (e) => paintResult(e.detail.result));
  document.addEventListener("crease:result-cleared", () => blank());
  document.addEventListener("crease:match-changed", (e) => { const r = live.r, d = e.detail; if (r && (r.batting_code !== d.batting || r.chasing_code !== d.chasing)) { live.balls = []; blank(); } });
  const problem = $("#form-error");
  if (problem) new MutationObserver(() => { if (!problem.hidden && problem.textContent) blank("No win chance yet"); }).observe(problem, { attributes: true, childList: true });
  step.addEventListener("click", (e) => { if (e.target.closest("[data-ball], [data-cstep], #chase-reset, [data-chase-resume]")) live.before = scoreNow(); }, true);
  document.addEventListener("click", (e) => {  // after the app's own handlers
    const b = e.target.closest?.("#chase-step :is([data-ball], [data-cstep], #chase-reset, [data-chase-resume])"); if (!b) return;
    const changed = scoreNow() !== live.before;
    if (b.id === "chase-reset" || b.dataset.chaseResume === "new") live.balls = [];
    else if (b.dataset.ball && changed) { if (b.dataset.ball === "undo") live.balls.pop(); else live.balls.push(b.dataset.ball); }
    if (changed) waiting(true);
    paintScore();
  });
  step.addEventListener("change", (e) => { if (e.target.closest(".scoreboard, .target-row")) { live.balls = []; waiting(true); setTimeout(paintScore, 0); } });
  const inLive = () => html.classList.contains("m2-chase"), shut = () => $(".step-head", step).click();  // choosing the chase step closes the others
  const setEdit = (on) => { step.classList.toggle("m2-editing", on); c("[data-m2-edit]").setAttribute("aria-expanded", String(on)); c("[data-m2-edit] i").textContent = on ? "Done" : "Edit score"; };
  c("[data-m2-edit]").addEventListener("click", () => setEdit(!step.classList.contains("m2-editing")));
  c("[data-m2-setup]").addEventListener("click", () => { const t = $("#batting-select").closest(".step"); if (t.classList.contains("m-closed")) $(".step-head", t).click(); setup.scrollIntoView({ block: "start" }); });
  c(".m2-l-new").addEventListener("click", () => $("#chase-reset").click());
  watchBtn.addEventListener("click", () => watchBtn.setAttribute("aria-expanded", String(html.classList.toggle(watch))));
  form.addEventListener("click", (e) => {  // tapping an open setup step closes it again
    const st = e.target.closest(".step-head")?.parentElement;
    if (inLive() && st && st !== step && !st.classList.contains("m-closed") && !e.target.closest("button, a, input, select")) { e.stopPropagation(); shut(); }
  }, true);
  step.addEventListener("touchstart", (e) => { if (inLive()) e.stopPropagation(); }, { passive: true });  // a swipe here doesn't change step
  const liveMode = () => {
    const now = html.classList.contains("m2") && !step.hidden; if (now === inLive()) return;
    html.classList.toggle("m2-chase", now); setEdit(false);
    if (now) { paintTeams(); paintScore(); setTimeout(shut, 0); }
  };
  // the Live chase tab (or any button to it) always lands on the score; the app's own scroll aims at a box that isn't drawn here
  document.addEventListener("click", (e) => {
    if (e.target.closest?.("[data-flow]")) live.balls = [];
    if (e.target.closest?.('[data-go-stage="chase"], [data-home-go="chase"], [data-flow="start-chase"], [data-flow="chase"], [data-m-mode="chase"]')) for (const ms of [60, 500]) setTimeout(() => { if (inLive() && scrollY > 0) scrollTo({ top: 0, behavior: "instant" }); }, ms);
  });
  new MutationObserver(liveMode).observe(step, { attributes: true, attributeFilter: ["hidden"] });

  // ---------- step 3: Predict. Setup view: the app's own steps, with one bar at the bottom (Back, Next, Predict) and the
  // chance so far. Result view: opens by itself when the answer arrives; the phone's Back button returns to the inputs.
  // The bar presses the app's own buttons, so saving, checks and calculations are the same.
  if (window.ResizeObserver) setTimeout(() => new ResizeObserver(() => html.style.setProperty("--m2-bar", `${bar.offsetHeight}px`)).observe(bar), 0);  // the app's messages sit above the bar, however tall
  const HEAD = { teams: "Teams", venue: "Ground", score: "Score", xi: "XIs" };
  const bar = make("div", "m2-bar", `<p role="alert" hidden></p><button type="button" class="m2-b-chance" hidden><span></span><b></b><i>See result</i></button>
    <div><button type="button" class="m2-b-back" aria-label="Previous step">${icon("M15 5l-7 7 7 7")}</button><button type="button" class="m2-b-next"></button><button type="button" class="m2-b-go">Predict winner</button>
    <button type="button" class="m2-b-edit">Change inputs</button><button type="button" class="m2-b-chase"></button></div>`);
  const sum = make("button", "m2-sum", "<span></span><i>Change</i>"); sum.type = "button"; form.prepend(sum); document.body.append(bar);
  const bq = (sel) => $(sel, bar), inRes = () => html.classList.contains("m2-res"), inPred = () => html.classList.contains("m2-pred");
  const steps = () => [...form.querySelectorAll(".step")].filter((e) => !e.hidden), before = () => form.classList.contains("is-before");  // before = the match preview is the answer, no score yet
  const nameOf = (st) => st === steps()[0] ? HEAD.teams : st.contains($("#venue-input")) ? HEAD.venue : st.id === "first-step" ? HEAD.score : HEAD.xi;
  let first = null, pending = null, pendTimer = 0, dimTimer = 0;
  const goText = () => (before() ? "Preview the match" : "Predict winner");
  const paintBar = () => {
    const v = steps(), i = Math.max(0, v.findIndex((e) => !e.classList.contains("m-closed"))), next = v[i + 1];
    bq(".m2-b-back").hidden = !i; bq(".m2-b-next").hidden = !next; if (next) bq(".m2-b-next").textContent = `Next: ${nameOf(next)}`;
    if (!bar.classList.contains("busy")) bq(".m2-b-go").textContent = goText();
    const go = $('#flow-first [data-flow="start-chase"]'); bq(".m2-b-chase").hidden = !go; if (go) bq(".m2-b-chase").textContent = go.textContent.replace("→", "").trim();
  };
  const paintChance = () => {
    const b = bq(".m2-b-chance"); b.hidden = !first; if (!first) return;
    const bat = first.batting_pct >= 50; b.children[0].textContent = bat ? first.batting_team : first.chasing_team; b.children[1].textContent = $("#first-hero .rh-pct") && !$("#result").hidden ? `${wholePct(first.chasing_pct)[bat ? "bat" : "chase"]}%` : "";
  };
  const paintSum = () => {
    const balls = val("#overs-input"), runs = val("#runs-input"), before = !(+runs) && !(+val("#wickets-input")) && !(+balls);
    sum.firstChild.innerHTML = `<b>${esc(teamName("#batting-select"))} v ${esc(teamName("#chasing-select"))}</b><small>${[$("[data-format].active", form)?.textContent.trim(), val("#venue-input").split(",")[0], before ? "before the match" : `${runs}/${val("#wickets-input")} (${balls} ov)`].filter(Boolean).map(esc).join(" · ")}</small>`;
  };
  const top = () => scrollTo({ top: 0, behavior: "instant" });
  const showRes = () => {
    if (!inPred() || !first) return;
    paintSum(); paintBar(); html.classList.remove(watch); watchBtn.setAttribute("aria-expanded", "false"); html.classList.add("m2-res"); if (!history.state?.m2r) history.pushState({ m2r: 1 }, ""); top(); for (const ms of [40, 400]) setTimeout(() => { if (inRes() && scrollY < 400) top(); }, ms);  // the app also starts a scroll of its own
  };
  const hideRes = () => { if (!inRes()) return; html.classList.remove("m2-res"); paintBar(); top(); };
  const toSetup = () => { if (!inRes()) return; if (history.state?.m2r) history.back(); else hideRes(); };
  const busy = (on) => { bar.classList.toggle("busy", on); bq(".m2-b-go").disabled = on; bq(".m2-b-go").textContent = on ? "Working…" : goText(); };
  const want = (how) => { pending = how; clearTimeout(pendTimer); pendTimer = setTimeout(() => { pending = null; busy(false); }, 20000); };
  const dim = () => { if (!first) return; bar.classList.add("wait"); clearTimeout(dimTimer); dimTimer = setTimeout(() => bar.classList.remove("wait"), 2500); };
  document.addEventListener("crease:first-result", (e) => {
    first = e.detail.result?.batting_pct == null ? null : e.detail.result; bar.classList.remove("wait"); paintChance(); paintSum();
    if (pending) { pending = null; busy(false); showRes(); }
  });
  document.addEventListener("crease:result-cleared", () => { first = null; paintChance(); if (inRes()) { if (history.state?.m2r) history.replaceState(null, ""); hideRes(); } });
  document.addEventListener("crease:match-changed", dim);
  if (problem) new MutationObserver(() => { const m = bq("p"), t = problem.hidden ? "" : problem.textContent; m.hidden = !t; if (m.textContent !== t) m.textContent = t; if (t) { pending = null; busy(false); bar.classList.remove("wait"); first = null; paintChance(); } }).observe(problem, { attributes: true, childList: true });
  form.addEventListener("submit", () => { if (inPred() && !before()) { want("tap"); busy(true); } }, true);
  form.addEventListener("click", (e) => { if (pending === "open") pending = null; if (e.target.closest("[data-fball], [data-step], .quick-row button")) dim(); setTimeout(paintBar, 0); });
  document.addEventListener("click", (e) => {
    if (e.target.closest?.(".hist-open, .hu-open")) want("open");  // a saved prediction opens on its answer
    if (e.target.closest?.('.tabs [data-go-stage="first"], .footer [data-go-stage="first"]') && inRes()) { if (history.state?.m2r) history.replaceState(null, ""); hideRes(); }
  }, true);
  const openAt = (d) => { const v = steps(), i = v.findIndex((e) => !e.classList.contains("m-closed")), t = v[i + d]; if (t) $(".step-head", t).click(); };
  bq(".m2-b-back").addEventListener("click", () => openAt(-1)); bq(".m2-b-next").addEventListener("click", () => openAt(1));
  // innings break with the score still at 0/0 after a full innings: ask for it, instead of predicting (and saving) a chase of 1
  const noScore = () => !before() && !(+val("#runs-input")) && !(+val("#wickets-input")) && +val("#overs-input") >= 20;
  const ask = (t) => { const m = bq("p"); m.textContent = t; m.hidden = !t; };
  bq(".m2-b-go").addEventListener("click", () => {
    if (before()) { ask(""); $("#preview-btn").click(); return; }
    if (!noScore()) { ask(""); $("#predict-btn").click(); return; }
    const st = $("#first-step"); if (st.classList.contains("m-closed")) $(".step-head", st).click();
    first = null; paintChance(); ask("Enter the first-innings score first."); $("#runs-input").focus({ preventScroll: true }); $("#runs-input").select();
  });
  form.addEventListener("change", () => { if (!problem?.textContent || problem.hidden) ask(""); });
  bq(".m2-b-chance").addEventListener("click", showRes);
  bq(".m2-b-edit").addEventListener("click", toSetup); sum.addEventListener("click", toSetup);
  bq(".m2-b-chase").addEventListener("click", () => { if (history.state?.m2r) history.replaceState(null, ""); $('#flow-first [data-flow="start-chase"]')?.click(); setTimeout(top, 60); setTimeout(top, 500); });
  addEventListener("popstate", () => { if (dlg.open) return; if (!history.state?.m2r) hideRes(); else if (page() === "predict") showRes(); });
  if (history.state?.m2r) history.replaceState(null, "");
  for (const st of form.querySelectorAll(".step")) new MutationObserver(paintBar).observe(st, { attributes: true, attributeFilter: ["class", "hidden"] });
  const predMode = () => {
    const now = html.classList.contains("m2") && step.hidden, here = now && page() === "predict";
    html.classList.toggle("m2-pred", now); html.classList.toggle("m2-pred-here", here);
    if (!now) html.classList.remove("m2-res"); else { paintBar(); paintChance(); }
  };
  addEventListener("hashchange", predMode); new MutationObserver(predMode).observe(step, { attributes: true, attributeFilter: ["hidden"] });

  // ---------- step 4: Playing XIs. One team at a time, as its batting order or the list to pick from, and one sheet
  // ("Fill the XI") for the latest XI, a suggestion, a team sheet or match link, and the squad. The sheet presses the
  // app's own buttons and borrows the app's own boxes while it is open, so reading and ticking work as before.
  const xiStep = $("#xi-bat").closest(".step"), grid = $(".xi-grid", xiStep), SIDES = ["bat", "chase"], xi = { side: "bat", view: "order" };
  const xtop = make("div", "m2-xi", `<div class="m2-x-teams" role="group" aria-label="Team">${SIDES.map((k) => `<button type="button" data-m2-side="${k}"><b></b><i></i></button>`).join("")}</div>
    <div class="m2-x-row"><div class="m2-x-view" role="group" aria-label="Show"><button type="button" data-m2-view="order">Batting order</button><button type="button" data-m2-view="pick">Pick players</button></div>
    <button type="button" class="m2-x-fill" aria-haspopup="dialog">Fill the XI</button></div>`);
  grid.before(xtop);
  const countOf = (k) => parseInt($(`#xi-${k}-count`).textContent, 10) || 0, xiTeam = (k) => teamName(k === "bat" ? "#batting-select" : "#chasing-select");
  const paintXI = () => {
    grid.dataset.m2Side = xi.side; grid.dataset.m2View = xi.view;
    for (const b of xtop.querySelectorAll("[data-m2-side]")) {
      const k = b.dataset.m2Side, n = countOf(k); b.setAttribute("aria-pressed", String(k === xi.side));
      b.children[0].textContent = xiTeam(k); b.children[1].textContent = `${n}/11`; b.classList.toggle("warn", n !== 11);
    }
    for (const b of xtop.querySelectorAll("[data-m2-view]")) b.setAttribute("aria-pressed", String(b.dataset.m2View === xi.view));
    const gap = 11 - countOf(xi.side); $('[data-m2-view="pick"]', xtop).textContent = gap > 0 ? `Pick ${gap} more` : gap < 0 ? `Take out ${-gap}` : "Pick players";
    if (countOf("bat") === 11 && countOf("chase") === 11 && /^Tick exactly 11/.test(bq("p").textContent)) ask("");  // put right: the message goes
    if (xs.open) xsDone.textContent = xs.dataset.kind !== "read" ? "Done" : `Done · ${SIDES.map((k) => `${countOf(k)}/11`).join(" and ")}`;
  };
  const showXI = (side, view = xi.view) => {
    if (side !== xi.side) { const f = $(`[data-xi-find="${xi.side}"]`); if (f.value) { f.value = ""; f.dispatchEvent(new Event("input", { bubbles: true })); } }
    xi.side = side; xi.view = view; paintXI();
    const y = xtop.getBoundingClientRect().top - 72; if (y < 0) scrollBy({ top: y, behavior: "instant" });  // back to the top of the new list
  };
  const xs = document.createElement("dialog"); xs.className = "m2-sheet m2-xs"; xs.setAttribute("aria-labelledby", "m2-xs-title");
  const WAYS = [
    ["latest", "Latest XI", "The team's last real eleven", "M4 12a8 8 0 1 0 2.400-5.700L4 8.700M4 4v4.700h4.700M12 8v4.500l3 1.800"],
    ["suggest", "Suggest an XI", "Strongest balanced eleven, with the reasons", "M12 4l2.500 5.200 5.700.8-4.100 4 1 5.700-5.100-2.700-5.100 2.700 1-5.700-4.100-4 5.700-.8z"],
    ["read", publicCopy ? "Team sheet" : "Team sheet or match link", publicCopy ? "Paste the names or use a photo" : "Paste the names, use a photo, or a CREX link after the toss", "M6 3h9l4 4v14H6zM15 3v4h4M9 12h7M9 16h7"],
    ["squad", "Update squad", "When a player isn't in the list", "M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01"],
    ["clear", "Remove all", "Start from an empty list", "M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13"],
  ];
  xs.innerHTML = `<div class="m2-in"><header><div><h2 id="m2-xs-title" tabindex="-1"></h2><small></small></div><button type="button" data-xs-close aria-label="Close">${icon("M6 6l12 12M18 6L6 18")}</button></header>
    <div class="m2-list">${WAYS.map(([k, t, d, i]) => `<button type="button" data-xs="${k}">${icon(i)}<span><b>${t}</b><small>${d}</small></span></button>`).join("")}</div>
    <div class="m2-xs-slot"></div><button type="button" class="m2-xs-done" data-xs-close>Done</button></div>`;
  document.body.append(xs);
  const xsDone = $(".m2-xs-done", xs), slot = $(".m2-xs-slot", xs), toastEl = $("#toast"), sx = $("dialog.sx");
  const PANELS = [["read", "Team sheet", (k) => $(`#xi-read-${k}`)], ["suggest", "Suggested XI", (k) => $(`#xi-${k}-suggest`)], ["squad", "Squad list", (k) => $(`#xi-sq-${k}`)]];
  let lent = null, xsThen = null, leaving = false, queued = null;  // lent = the app's box shown in the sheet, and its own place
  const giveBack = () => { if (!lent) return; const l = lent; lent = null; l.el.hidden = true; l.home.replaceWith(l.el); };
  const openXs = (kind = "", el = null) => {
    if (leaving) { queued = () => openXs(kind, el); return; }  // the window before this one is still leaving the browser history
    giveBack(); if (el) { const home = document.createComment("m2"); el.before(home); slot.append(el); lent = { el, home }; }
    xs.dataset.kind = kind; $("h2", xs).textContent = kind ? PANELS.find((p) => p[0] === kind)[1] : "Fill the XI"; $("header small", xs).textContent = xiTeam(xi.side);
    if (!xs.open) { xs.showModal(); xs.append(toastEl); history.pushState({ m2x: 1 }, ""); }  // the app's messages show above the sheet
    $(".m2-in", xs).scrollTop = 0; $("h2", xs).focus({ preventScroll: true }); paintXI();
  };
  const xsGone = () => { giveBack(); document.body.append(toastEl); if (xs.open) xs.close(); const f = xsThen; xsThen = null; paintXI(); if (f) f(); else $(".m2-x-fill", xtop).focus({ preventScroll: true }); };
  const closeXs = (f = null) => { if (!xs.open) { f?.(); return; } if (xs.dataset.kind === "read" && countOf(xi.side) === 11) xi.view = "order"; xsThen = f; if (history.state?.m2x) history.back(); else xsGone(); };
  xs.addEventListener("cancel", (e) => { e.preventDefault(); closeXs(); });
  xs.addEventListener("click", (e) => {
    const b = e.target.closest("button"), k = b?.dataset.xs, own = (a) => $(`[data-${a}="${xi.side}"]`, grid);
    if (e.target === xs || b?.dataset.xsClose !== undefined) closeXs();
    else if (k === "latest") closeXs(() => { own("reset-xi").click(); showXI(xi.side, "order"); });
    else if (k === "clear") closeXs(() => { own("clear-xi").click(); showXI(xi.side, "pick"); });
    else if (k === "squad") closeXs(() => own("sq-open").click());
    else if (k === "suggest") own("suggest-xi").click();
    else if (k === "read") own("xi-read").click();
  });
  // the Update squad window: the phone's Back button closes it too
  if (sx) new MutationObserver(() => {
    if (sx.open) { if (html.classList.contains("m2") && !history.state?.m2q) history.pushState({ m2q: 1 }, ""); } else if (history.state?.m2q) { leaving = true; history.back(); }
  }).observe(sx, { attributes: true, attributeFilter: ["open"] });
  // whenever the app shows one of its boxes (from any button), it opens in the sheet; when the app hides it, the sheet closes
  for (const k of SIDES) for (const [kind, , get] of PANELS) { const el = get(k); if (el) new MutationObserver(() => {
    if (!html.classList.contains("m2")) return;
    if (!el.hidden && lent?.el !== el) { xi.side = k; openXs(kind, el); } else if (el.hidden && lent?.el === el) { xi.view = "order"; closeXs(); }
  }).observe(el, { attributes: true, attributeFilter: ["hidden"] }); }
  addEventListener("popstate", () => {
    if (leaving) { leaving = false; const q = queued; queued = null; q?.(); return; }
    if (xs.open) { if (!history.state?.m2x) xsGone(); } else if (sx?.open && !history.state?.m2q) sx.close();
  });
  if (history.state?.m2x || history.state?.m2q) history.replaceState(null, "");
  // both teams are one line until one is opened (the app's own lines); leaving the step puts them back
  xiStep.addEventListener("click", (e) => { const b = e.target.closest("[data-xi-bar]"); if (b && html.classList.contains("m2") && b.getAttribute("aria-expanded") === "true") showXI(b.dataset.xiBar); });
  new MutationObserver(() => { if (html.classList.contains("m2") && xiStep.classList.contains("m-closed")) for (const b of xiStep.querySelectorAll('[data-xi-bar][aria-expanded="true"]')) b.click(); }).observe(xiStep, { attributes: true, attributeFilter: ["class"] });
  xtop.addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    if (b.dataset.m2Side) showXI(b.dataset.m2Side, countOf(b.dataset.m2Side) === 11 ? xi.view : "pick"); else if (b.dataset.m2View) showXI(xi.side, b.dataset.m2View); else openXs();
  });
  for (const k of SIDES) for (const id of ["count", "title"]) new MutationObserver(paintXI).observe($(`#xi-${k}-${id}`), { childList: true, characterData: true, subtree: true });
  // Predict pressed with a team short of 11: open that team's list
  let asked = 0; form.addEventListener("submit", () => { asked = Date.now(); }, true);
  if (problem) new MutationObserver(() => {
    if (!html.classList.contains("m2") || problem.hidden || !/^Tick exactly 11/.test(problem.textContent) || Date.now() - asked > 3000) return;
    asked = 0; xi.side = countOf("bat") !== 11 ? "bat" : "chase"; xi.view = "pick"; paintXI(); if (xiStep.classList.contains("m-closed")) $(".step-head", xiStep).click();
  }).observe(problem, { attributes: true, childList: true });
  paintXI();

  // ---------- step 5: History and Accuracy, a part at a time. The app draws both pages as before; these buttons choose
  // which parts are on screen, and "Show explanations" brings back the long notes.
  const hView = $("#view-history"), aView = $("#view-accuracy"), hBody = $("#history-body");
  const split = (view, key, parts, label) => {
    const el = make("div", "m2-parts", `<div role="group" aria-label="${label}">${parts.map(([k, t]) => `<button type="button" data-m2-part="${k}">${t}</button>`).join("")}</div>`);
    const show = (k, jump = true) => {
      view.dataset.m2Part = k; for (const b of el.querySelectorAll("button")) b.setAttribute("aria-pressed", String(b.dataset.m2Part === k));
      if (!jump) return; const y = el.getBoundingClientRect().top - 72; if (y < 0) scrollBy({ top: y, behavior: "instant" });
      if (k === "charts") dispatchEvent(new Event("resize"));  // charts drawn while out of sight are measured again
    };
    el.addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) show(b.dataset.m2Part); });
    $(":scope > .hero", view).after(el); show(parts[0][0], false); return show;
  };
  const why = (view) => {
    const b = make("button", "m2-why", "Show explanations"); b.type = "button"; b.setAttribute("aria-expanded", "false");
    b.addEventListener("click", () => { const on = view.classList.toggle("m2-notes"); b.setAttribute("aria-expanded", String(on)); b.textContent = on ? "Hide explanations" : "Show explanations"; });
    $(":scope > .m2-parts", view).after(b);
  };
  const showH = split(hView, "history", [["matches", "Matches"], ["record", "Your record"]], "History"); why(hView);
  split(aView, "accuracy", [["summary", "Summary"], ["real", "Real matches"], ["charts", "Charts"]], "Accuracy"); why(aView);
  // the record in one line above the matches; a tap opens the full record. The numbers are read from the app's own card
  const strip = make("button", "m2-strip", "<b></b><span></span><i>Your record</i>"); strip.type = "button"; strip.hidden = true;
  $(":scope > .m2-why", hView).after(strip); strip.addEventListener("click", () => { showH("record"); scrollTo({ top: 0, behavior: "instant" }); });
  const paintStrip = () => {
    const n = [...hBody.querySelectorAll(".pie-legend li:not(.pie-total) b")].map((b) => +b.textContent || 0), done = (n[0] || 0) + (n[1] || 0); strip.hidden = n.length < 3; if (strip.hidden) return;
    strip.children[0].textContent = done ? $(".hist-pie .pie-big", hBody)?.textContent || "" : "–";
    strip.children[1].textContent = `${done ? `${n[0]} right of ${done} checked` : "Nothing checked yet"}${n[2] ? ` · ${n[2]} waiting` : ""}`;
  };
  new MutationObserver(paintStrip).observe(hBody, { childList: true }); paintStrip();
  // real matches: the wide table becomes one block a row, each figure with its column's name
  const rwBody = $("#innings-trial-body"), nameCells = () => { for (const tb of rwBody.querySelectorAll("table")) { const h = [...tb.querySelectorAll("thead th")].map((x) => x.textContent.trim()); for (const r of tb.querySelectorAll("tbody tr")) [...r.children].forEach((x, i) => { if (i) x.dataset.m2 = h[i] || ""; }); } };
  new MutationObserver(nameCells).observe(rwBody, { childList: true, subtree: true }); nameCells();
  // charts: one line each, opened by a tap; the first starts open. What you opened stays open when the app redraws
  const seen = new Map(), chartCards = () => {
    const on = html.classList.contains("m2");
    [...aView.querySelectorAll("#ax .ax-card")].forEach((c2, i) => {
      const h = $("header h3", c2); if (!h) return; const key = h.textContent.trim(), open = seen.get(key) ?? i === 0;
      if (on) { c2.classList.toggle("m2-shut", !open); h.setAttribute("role", "button"); h.tabIndex = 0; h.setAttribute("aria-expanded", String(open)); }
      else if (h.hasAttribute("aria-expanded")) { c2.classList.remove("m2-shut"); for (const a of ["role", "tabindex", "aria-expanded"]) h.removeAttribute(a); }
    });
  };
  const flip = (e) => {
    const hd = e.target.closest?.("#ax .ax-card > header"); if (!hd || !html.classList.contains("m2") || e.target.closest("button, a, input, select")) return;
    if (e.type === "keydown") { if (e.key !== "Enter" && e.key !== " ") return; e.preventDefault(); }
    const c2 = hd.parentElement; seen.set($("h3", hd).textContent.trim(), c2.classList.contains("m2-shut")); chartCards(); dispatchEvent(new Event("resize"));
  };
  aView.addEventListener("click", flip); aView.addEventListener("keydown", flip);
  let cardsT = 0; new MutationObserver((l) => { if (l.some((m) => [...m.addedNodes].some((x) => x.nodeType === 1 && (x.id === "ax" || x.matches(".ax-card, .ax-two") )))) { clearTimeout(cardsT); cardsT = setTimeout(chartCards, 0); } }).observe(aView, { childList: true, subtree: true });

  // ---------- on / off: the class exists only at phone width with the switch on, so nothing else can be affected
  const apply = () => {
    place();
    const on = isOn(), was = html.classList.contains("m2"), now = on && html.classList.contains("m-phone");
    sw.setAttribute("aria-checked", String(on));
    if (was !== now) { if (xs.open) { xsGone(); if (history.state?.m2x) history.replaceState(null, ""); } for (const k of SIDES) for (const p of PANELS) { const el = p[2](k); if (el && !el.hidden) el.hidden = true; }
      html.classList.toggle("m2", now); if (!now && dlg.open) close(); dispatchEvent(new Event("resize")); }  // the gold marker measures the tabs again
    liveMode(); predMode(); chartCards();
    mark();
  };
  const set = (on) => { try { localStorage.setItem(KEY, on ? "1" : "0"); } catch { /* private mode: lasts until the page closes */ } apply(); };
  sw.addEventListener("click", () => set(!isOn()));
  new MutationObserver(() => { if (box.isConnected !== html.classList.contains("m-phone") || html.classList.contains("m2") !== (isOn() && html.classList.contains("m-phone"))) apply(); }).observe(html, { attributes: true, attributeFilter: ["class"] });
  apply();
})();
