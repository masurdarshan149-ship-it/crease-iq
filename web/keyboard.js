// Keyboard navigation: command palette ( / or Ctrl+Shift+K ), scoring keys in the first innings, a live chase or Match mode,
// G-then-letter page jumps, ? for the shortcut list, a skip link. Every command presses or fills one of the app's own
// controls (nothing new is calculated or saved). Scoring keys are off while typing, and a held or double-tapped key
// scores once.
(() => {
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fold = (s) => String(s).toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
  const mode = () => (document.documentElement.dataset.mode === "international" ? "international" : "ipl");

  // ---------- small spoken / shown note
  const note = document.createElement("div"); note.className = "kx-note"; note.setAttribute("role", "status"); note.setAttribute("aria-live", "polite"); document.body.append(note);
  let noteT; const say = (t) => { note.textContent = t; note.classList.add("on"); clearTimeout(noteT); noteT = setTimeout(() => note.classList.remove("on"), 1800); };

  // ---------- actions on the app's own controls
  const click = (sel) => { const b = $(sel); if (!b) return false; b.click(); return true; };
  const go = (hash) => { if (location.hash !== hash) location.hash = hash; };
  const stage = (s) => { go("#predict"); setTimeout(() => click(`[data-stage="${s}"]`), 60); };
  const setTeam = (side, code) => {
    go("#predict");
    const sel = $(side === "bat" ? "#batting-select" : "#chasing-select"); if (!sel) return;
    sel.value = code; sel.dispatchEvent(new Event("change", { bubbles: true })); sel.focus({ preventScroll: false });
    say(`${sel.selectedOptions[0]?.textContent.trim()} set as ${side === "bat" ? "batting first" : "chasing"}`);
  };
  const setVenue = (v) => {
    go("#predict");
    setTimeout(() => {
      const input = $("#venue-input"); if (!input) return;
      input.focus(); input.value = v.name; input.dispatchEvent(new Event("input", { bubbles: true }));
      const li = $$("#venue-list [role=option]").find((x) => fold(x.textContent).startsWith(fold(v.name)));
      if (li) { li.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true })); input.value = v.name; input.blur(); say(`Ground: ${v.name}`); }
      else say(`${v.name} isn't in the current country filter: set the country to All grounds`);
    }, 80);
  };

  // ---------- the command list
  let venues = { mode: "", list: [] };
  async function loadVenues() {
    if (venues.mode === mode()) return;
    try { const r = await fetch(`/api/config?mode=${mode()}`); const j = await r.json(); venues = { mode: mode(), list: j.venues || [] }; } catch { /* keep the old list */ }
  }
  function commands() {
    const c = [];
    const page = (label, hash, key) => c.push({ group: "Page", label, keys: key, run: () => go(hash) });
    page("Home", "#home", "G H"); page("Predict", "#predict", "G P"); page("Accuracy", "#accuracy", "G A");
    if ($('a[href="#replay"]')) page("Replay", "#replay", "G R");
    page("History", "#history", "G Y"); if ($('a[href="#data"]')) page("Data", "#data", "G D");
    c.push({ group: "Page", label: "Live chase", keys: "G C", run: () => stage("chase") });
    c.push({ group: "Page", label: "First innings", keys: "G F", run: () => stage("first") });
    const feat = (label, run, keys = "", words = "") => c.push({ group: "Feature", label, keys, words, run });
    feat("Preview the match", () => { stage("pre"); setTimeout(() => click("#preview-btn"), 120); }, "", "before the match new toss");
    feat("Predict winner", () => { stage("first"); setTimeout(() => click("#predict-btn"), 120); }, "", "result forecast");
    if ($("[data-mm-open]")) feat("Match mode (big scoreboard)", () => { stage("chase"); setTimeout(() => click("[data-mm-open]"), 120); }, "", "fullscreen scoreboard");
    feat("New chase (0/0)", () => { stage("chase"); setTimeout(() => click("#chase-reset"), 120); }, "", "reset");
    feat("Update squad: batting first", () => { go("#predict"); setTimeout(() => click('[data-sq-open="bat"]'), 60); }, "", "players import");
    feat("Update squad: chasing", () => { go("#predict"); setTimeout(() => click('[data-sq-open="chase"]'), 60); }, "", "players import");
    feat("Switch to IPL", () => click('header [data-mode="ipl"], [data-mode="ipl"]:not(html)'), "", "competition");
    feat("Switch to International", () => click('header [data-mode="international"], [data-mode="international"]:not(html)'), "", "competition");
    if (mode() !== "ipl") { feat("Format: T20", () => click('.segmented[aria-label="Format"] [data-format="t20"]')); feat("Format: ODI", () => click('.segmented[aria-label="Format"] [data-format="odi"]')); }
    feat("Dark / light mode", () => click("#theme-btn"), "", "theme");
    if (window.creaseAppearance) feat("Appearance: style, text size, density", () => window.creaseAppearance(), "", "comfort contrast performance font zoom spacing eye");
    feat("Keyboard shortcuts", () => openHelp(), "?", "help keys");
    for (const o of $$("#batting-select option")) {
      if (!o.value) continue; const name = o.textContent.trim();
      c.push({ group: "Team", label: `${name}: batting first`, words: o.value, run: () => setTeam("bat", o.value) });
      c.push({ group: "Team", label: `${name}: chasing`, words: o.value, run: () => setTeam("chase", o.value) });
    }
    for (const v of venues.list) c.push({ group: "Ground", label: v.name, sub: [v.city, v.country].filter(Boolean).join(", "), words: `${v.city} ${v.country}`, run: () => setVenue(v) });
    return c;
  }
  function search(q) {
    const all = commands(), words = fold(q).split(/\s+/).filter(Boolean);
    if (!words.length) return all.filter((x) => x.group !== "Ground" && x.group !== "Team").concat(all.filter((x) => x.group === "Team").slice(0, 6));
    return all.map((x) => { const hay = fold(`${x.label} ${x.sub || ""} ${x.words || ""} ${x.group}`), lab = fold(x.label);
      if (!words.every((w) => hay.includes(w))) return null;
      return { x, s: (lab.startsWith(words[0]) ? 0 : lab.includes(` ${words[0]}`) ? 1 : 2) * 10 + ["Page", "Feature", "Team", "Ground"].indexOf(x.group) }; })
      .filter(Boolean).sort((a, b) => a.s - b.s).slice(0, 40).map((r) => r.x);
  }

  // ---------- palette
  const pal = document.createElement("dialog"); pal.className = "kx-pal"; pal.setAttribute("aria-label", "Command palette");
  pal.innerHTML = `<div class="kx-search"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/></svg>
    <input id="kx-q" type="text" role="combobox" aria-expanded="true" aria-controls="kx-list" aria-autocomplete="list" placeholder="Go to a page, team, ground or feature…" autocomplete="off" spellcheck="false"><kbd>Esc</kbd></div>
    <ul id="kx-list" role="listbox" aria-label="Commands"></ul>
    <p class="kx-foot"><span><kbd>↑</kbd><kbd>↓</kbd> move</span><span><kbd>Enter</kbd> choose</span><span><kbd>?</kbd> all shortcuts</span></p>`;
  document.body.append(pal);
  let items = [], active = 0, back = null;
  const q = $("#kx-q", pal), list = $("#kx-list", pal);
  function paint() {
    list.innerHTML = items.length ? items.map((x, i) => `<li role="option" id="kx-o${i}" data-i="${i}" aria-selected="${i === active}">
      <span class="kx-g">${x.group}</span><span class="kx-l">${esc(x.label)}${x.sub ? `<small>${esc(x.sub)}</small>` : ""}</span>${x.keys ? `<kbd>${esc(x.keys)}</kbd>` : ""}</li>`).join("")
      : `<li class="kx-empty">Nothing matches “${esc(q.value)}”.</li>`;
    q.setAttribute("aria-activedescendant", items.length ? `kx-o${active}` : "");
    $(`#kx-o${active}`, list)?.scrollIntoView({ block: "nearest" });
  }
  async function openPal() {
    if (pal.open) return; back = document.activeElement; closeHelp();
    q.value = ""; items = search(""); active = 0; paint(); pal.showModal(); q.focus();
    await loadVenues(); if (pal.open && !q.value) { items = search(""); paint(); }
  }
  const closePal = () => { if (pal.open) pal.close(); };
  pal.addEventListener("close", () => { if (back?.isConnected) back.focus({ preventScroll: true }); });
  const choose = (i) => { const x = items[i]; if (!x) return; back = null; closePal(); x.run(); };
  q.addEventListener("input", () => { items = search(q.value); active = 0; paint(); });
  q.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown") { e.preventDefault(); active = Math.min(items.length - 1, active + 1); paint(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); active = Math.max(0, active - 1); paint(); }
    else if (e.key === "Home" && e.ctrlKey) { e.preventDefault(); active = 0; paint(); }
    else if (e.key === "Enter") { e.preventDefault(); if (!e.repeat) choose(active); }
  });
  list.addEventListener("click", (e) => { const li = e.target.closest("[data-i]"); if (li) choose(Number(li.dataset.i)); });
  pal.addEventListener("click", (e) => { if (e.target === pal) closePal(); });

  // ---------- help
  const help = document.createElement("dialog"); help.className = "kx-help"; help.setAttribute("aria-labelledby", "kx-help-t");
  const row = (k, t) => `<tr><td>${k.split(" ").map((x) => `<kbd>${x}</kbd>`).join(" ")}</td><td>${t}</td></tr>`;
  help.innerHTML = `<div class="kx-hhead"><h2 id="kx-help-t">Keyboard shortcuts</h2><button type="button" class="kx-x" data-kx-close aria-label="Close">&times;</button></div>
    <div class="kx-cols">
      <section><h3>Anywhere</h3><table>${row("/", "Open the command palette")}${row("Ctrl Shift K", "Command palette (also)")}${row("?", "This list")}${row("Esc", "Close a panel or window")}${row("Tab", "Move between buttons and boxes")}</table>
        <h3>Go to (press G, then)</h3><table>${row("G H", "Home")}${row("G P", "Predict")}${row("G F", "First innings")}${row("G C", "Live chase")}${row("G A", "Accuracy")}${row("G R", "Replay")}${row("G Y", "History")}${row("G D", "Data")}</table></section>
      <section><h3>Scoring (first innings, live chase or Match mode)</h3><table>${row("0", "Dot ball (also .)")}${row("1", "1 run")}${row("2", "2 runs")}${row("3", "3 runs")}${row("4", "Four")}${row("6", "Six")}${row("W", "Wicket")}${row("E", "Wide (+1)")}${row("N", "No-ball (+1)")}${row("M", "More: runs with a wide, no-ball or wicket, byes")}${row("U", "Undo last ball (also Ctrl Z)")}</table>
        <p class="kx-small">Scoring keys do nothing while you're typing in a box, and holding a key down scores it only once.</p></section>
    </div>`;
  document.body.append(help);
  let helpBack = null;
  function openHelp() { if (help.open) return; helpBack = document.activeElement; closePal(); help.showModal(); $("[data-kx-close]", help).focus(); }
  function closeHelp() { if (help.open) help.close(); }
  help.addEventListener("close", () => { if (helpBack?.isConnected) helpBack.focus({ preventScroll: true }); });
  help.addEventListener("click", (e) => { if (e.target === help || e.target.closest("[data-kx-close]")) closeHelp(); });

  // ---------- skip link (first Tab on the page)
  const main = $("main"); if (main && !main.id) main.id = "main";
  if (main) {
    main.tabIndex = -1;
    const skip = document.createElement("a"); skip.className = "kx-skip"; skip.href = `#${main.id}`; skip.textContent = "Skip to content";
    skip.addEventListener("click", (e) => { e.preventDefault(); main.focus(); });
    document.body.prepend(skip);
  }

  // ---------- keys
  const BALL = { 0: "0", ".": "0", 1: "1", 2: "2", 3: "3", 4: "4", 6: "6", w: "W", e: "wd", n: "nb", u: "undo" };
  const NAME = { 0: "Dot ball", 1: "1 run", 2: "2 runs", 3: "3 runs", 4: "Four", 6: "Six", W: "Wicket", wd: "Wide", nb: "No-ball", undo: "Undone" };
  const GO = { h: () => go("#home"), p: () => go("#predict"), f: () => stage("first"), c: () => stage("chase"), a: () => go("#accuracy"), r: () => go("#replay"), y: () => go("#history"), d: () => go("#data") };
  let gWait = 0, lastBall = 0, lastKey = "";
  const typing = (t) => !!t && (t.isContentEditable || !!t.closest?.("input, textarea, select, [contenteditable]:not([contenteditable=false])"));
  const blocked = () => pal.open || help.open || !!$("dialog[open]:not(.kx-pal):not(.kx-help)") || !!$("#opening[open]");
  const matchMode = () => { const m = $(".mm"); return m && !m.hidden; };
  const chaseOn = () => { const s = $("#chase-step"); return !!s && !s.hidden && s.offsetParent !== null && location.hash.startsWith("#predict"); };
  const firstOn = () => { const s = $("#first-ball-pad"); return !!s && s.offsetParent !== null && location.hash.startsWith("#predict"); };
  // the buttons the keys press: Match mode, the live chase, or the first innings (null: nothing to score on this page)
  const pad = () => (matchMode() ? { box: ".mm", ball: "mm-ball" } : chaseOn() ? { box: "#chase-step", ball: "ball" } : firstOn() ? { box: "#first-ball-pad", ball: "fball" } : null);
  const score = () => ["", "c-"].map((p) => ["runs", "wickets", "overs"].map((x) => $(`#${p}${x}-input`)?.value).join("/")).join(" ");

  document.addEventListener("keydown", (e) => {
    if (e.defaultPrevented || e.isComposing) return;
    const k = e.key, low = k.length === 1 ? k.toLowerCase() : k;
    // palette: "/" (no modifiers) or Ctrl+Shift+K
    if ((k === "/" && !e.ctrlKey && !e.metaKey && !e.altKey && !typing(e.target)) || (e.ctrlKey && e.shiftKey && !e.altKey && low === "k")) {
      if (blocked() && !pal.open) return; e.preventDefault(); openPal(); return;
    }
    if (typing(e.target)) return;
    if (k === "?" && !e.ctrlKey && !e.metaKey && !e.altKey) { if (pal.open || ($("dialog[open]") && !help.open)) return; e.preventDefault(); help.open ? closeHelp() : openHelp(); return; }
    if (blocked() && !matchMode()) return;
    // undo with Ctrl+Z only (other Ctrl / Alt / Cmd combinations stay with the browser)
    const ctrlZ = (e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && low === "z";
    if ((e.ctrlKey || e.metaKey || e.altKey) && !ctrlZ) return;
    if (!ctrlZ && e.shiftKey && k !== "?") return;
    // G then a letter
    if (gWait && Date.now() - gWait < 1200 && GO[low]) { e.preventDefault(); gWait = 0; GO[low](); return; }
    gWait = 0;
    if (low === "g" && !matchMode()) { gWait = Date.now(); return; }
    // scoring
    if (low === "m" && !ctrlZ && !e.repeat && pad()) {  // opens "More"; Tab and Enter pick the ball
      e.preventDefault(); const { box } = pad(); $(`${box} [data-more]`)?.click();
      if ($(`${box} [data-more]`)?.getAttribute("aria-expanded") === "true") $(`${box} .bm-ball`)?.focus({ preventScroll: true }); return;
    }
    const ball = ctrlZ ? "undo" : BALL[low];
    const on = ball && pad();
    if (!on) return;
    e.preventDefault();
    if (e.repeat) return;                                  // holding a key down scores once
    if (ball === lastKey && Date.now() - lastBall < 350) return;  // the same key twice by accident scores once; 1 then 2 are two balls
    lastBall = Date.now(); lastKey = ball;
    const btn = $(`${on.box} [data-${on.ball}="${ball}"]`);
    if (!btn) return;
    const was = score(); btn.click();
    if (score() !== was) say(ball === "undo" ? "Last ball undone" : `${NAME[ball]} added · U to undo`);
  });

  // ---------- look
  const css = document.createElement("style"); css.textContent = `
  .kx-skip { position: fixed; left: 12px; top: -60px; z-index: 10000; padding: 10px 16px; border-radius: 10px; background: var(--accent); color: var(--accent-ink, #111); font-weight: 700; text-decoration: none; }
  .kx-skip:focus { top: 12px; }
  main:focus { outline: none; }
  :where(button, a, input, select, textarea, summary, [tabindex]):focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
  .kx-pal, .kx-help { padding: 0; border: 1px solid var(--line-strong); border-radius: 16px; background: var(--surface-solid, var(--card)); color: var(--text); box-shadow: var(--shadow-lg, 0 24px 70px rgba(0,0,0,.45)); }
  .kx-pal { width: min(640px, 94vw); margin-top: 12vh; } .kx-pal::backdrop, .kx-help::backdrop { background: rgba(0,0,0,.42); }
  .kx-search { display: flex; align-items: center; gap: 10px; padding: 12px 16px; border-bottom: 1px solid var(--line); }
  .kx-search svg { width: 20px; height: 20px; fill: none; stroke: var(--muted); stroke-width: 2; flex: none; }
  .kx-search input { flex: 1; min-width: 0; border: 0; background: none; color: inherit; font: inherit; font-size: 1.05rem; padding: 6px 0; }
  .kx-search input:focus-visible { outline: none; }
  .kx-pal kbd, .kx-help kbd { display: inline-block; min-width: 1.4em; padding: 1px 6px; border: 1px solid var(--line-strong); border-bottom-width: 2px; border-radius: 6px; font: 600 .72rem/1.5 var(--font, inherit); color: var(--muted); text-align: center; }
  #kx-list { list-style: none; margin: 0; padding: 6px; max-height: min(52vh, 420px); overflow: auto; }
  #kx-list li[role=option] { display: flex; align-items: center; gap: 10px; padding: 9px 10px; border-radius: 10px; cursor: pointer; }
  #kx-list li[aria-selected=true] { background: color-mix(in srgb, var(--accent) 16%, transparent); }
  #kx-list li[role=option]:hover { background: color-mix(in srgb, var(--accent) 9%, transparent); }
  .kx-g { flex: none; width: 64px; font-size: .68rem; text-transform: uppercase; letter-spacing: .05em; color: var(--muted); }
  .kx-l { flex: 1; min-width: 0; } .kx-l small { display: block; color: var(--muted); font-size: .76rem; }
  .kx-empty { padding: 16px 12px; color: var(--muted); }
  .kx-foot { display: flex; flex-wrap: wrap; gap: 6px 16px; margin: 0; padding: 9px 16px; border-top: 1px solid var(--line); font-size: .76rem; color: var(--muted); }
  .kx-help { width: min(760px, 94vw); max-height: 88vh; }
  .kx-hhead { display: flex; justify-content: space-between; align-items: center; padding: 16px 20px 6px; } .kx-hhead h2 { margin: 0; font-size: 1.2rem; }
  .kx-x { border: 0; background: none; color: var(--muted); font-size: 1.6rem; line-height: 1; padding: 2px 8px; border-radius: 8px; cursor: pointer; }
  .kx-cols { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 4px 28px; padding: 4px 20px 18px; }
  .kx-help h3 { margin: 14px 0 6px; font-size: .78rem; text-transform: uppercase; letter-spacing: .05em; color: var(--accent); }
  .kx-help table { width: 100%; border-collapse: collapse; font-size: .9rem; } .kx-help td { padding: 5px 0; border-bottom: 1px solid var(--line); }
  .kx-help td:first-child { width: 42%; white-space: nowrap; } .kx-small { color: var(--muted); font-size: .8rem; margin: 10px 0 0; }
  .kx-note { position: fixed; left: 50%; bottom: 84px; z-index: 9500; transform: translateX(-50%); padding: 8px 16px; border-radius: 999px; background: var(--surface-solid, var(--card)); border: 1px solid var(--line-strong); color: var(--text); font-size: .88rem; opacity: 0; pointer-events: none; }
  .kx-note.on { opacity: 1; }
  @media (prefers-reduced-motion: no-preference) { .kx-note { transition: opacity .15s; } }`;
  document.head.append(css);
})();
