// Appearance settings (Data page, under Animations; a small "Aa" button where there is no Data page). Nothing here
// touches predictions. Styles: Classic (today's look), Comfortable, Performance, High contrast, Light mode; text size;
// density; decorative animation pauses while the app is hidden or inactive; a speed check. Overrides the app's own CSS
// variables (--blur-k, --glow-k, --tint-k, --shadow, --muted, ...) with classes on <html>; saved in this browser only.
(() => {
  const html = document.documentElement, $ = (s, r = document) => r.querySelector(s);
  const KEY = "cwp.appearance";
  const S = Object.assign({ style: "classic", size: 100, density: "normal" }, JSON.parse(localStorage.getItem(KEY) || "{}"));
  const STYLES = [["classic", "Classic", "Today's look"], ["comfortable", "Comfortable", "Less glare, blur and movement"], ["performance", "Performance", "No blur, flat shadows, no decoration"], ["contrast", "High contrast", "Strong text and borders"], ["light", "Light mode", "Light theme, less glare"]];
  const userMotion = () => { try { return (JSON.parse(localStorage.getItem("cwp.look") || "{}").motion) || "full"; } catch { return "full"; } };
  const systemStill = matchMedia("(prefers-reduced-motion: reduce)");

  function apply(picked = false) {
    for (const [k] of STYLES) html.classList.toggle(`lx-${k}`, S.style === k);
    html.classList.toggle("lx-calm", ["comfortable", "light"].includes(S.style));   // presets only ever reduce motion
    html.classList.toggle("lx-still", S.style === "performance");
    html.classList.toggle("lx-compact", S.density === "compact");
    html.classList.toggle("lx-roomy", S.density === "roomy");
    html.style.fontSize = S.size === 100 ? "" : `${S.size}%`;
    if (picked && S.style === "light" && html.dataset.theme === "dark") $("#theme-btn")?.click();  // the app's own theme switch, only when chosen
    if (picked && S.style === "light") localStorage.setItem("cwp.theme", '"light"');  // stays light when the phone or computer goes dark
    localStorage.setItem(KEY, JSON.stringify(S));
    paint();
  }
  // going dark (the moon button, or the device at night) ends the Light mode style: its white cards would sit under white text
  const leaveLight = () => { if (S.style === "light" && html.dataset.theme === "dark") { S.style = "classic"; apply(); } };
  new MutationObserver(leaveLight).observe(html, { attributes: true, attributeFilter: ["data-theme"] });

  // pause decorative animation while the app is hidden or the window isn't active
  const rest = () => html.classList.toggle("lx-paused", document.hidden || !document.hasFocus());
  document.addEventListener("visibilitychange", rest); addEventListener("blur", rest); addEventListener("focus", rest);

  // ---------- where the settings live
  const anchor = !window.creaseSquad?.public && $('section[aria-labelledby="motion-title"]');  // the online copy has no Data page
  const panel = document.createElement("section"); panel.id = "lx-panel"; panel.setAttribute("aria-labelledby", "lx-title");
  let fab = null;
  if (anchor) { panel.className = "panel lx-section"; anchor.after(panel); }
  else {
    fab = document.createElement("button"); fab.type = "button"; fab.className = "lx-fab"; fab.setAttribute("aria-expanded", "false"); fab.setAttribute("aria-controls", "lx-panel");
    fab.innerHTML = `<span aria-hidden="true">Aa</span> Appearance`;
    panel.className = "lx-panel"; panel.hidden = true; document.body.append(fab, panel);
    // on a phone the bottom left corner belongs to the tab bar, so the button sits at the end of the page instead
    const phone = matchMedia("(max-width: 760px)"), foot = $(".footer"), put = () => { if (phone.matches && foot) foot.prepend(fab); else panel.before(fab); };
    phone.addEventListener("change", put); put();
  }
  window.creaseAppearance = () => { if (fab) { if (panel.hidden) fab.click(); } else { location.hash = "#data"; setTimeout(() => { panel.scrollIntoView({ block: "start" }); $("[data-lx-style][aria-checked=true]", panel)?.focus({ preventScroll: true }); }, 120); } };
  let results = [];
  function paint() {
    const seg = (name, opts, cur) => `<div class="lx-seg" role="radiogroup" aria-label="${name}">${opts.map(([v, l]) => `<button type="button" role="radio" aria-checked="${cur === v}" data-lx-${name.toLowerCase().replace(/\s/g, "")}="${v}">${l}</button>`).join("")}</div>`;
    panel.innerHTML = `<div class="lx-head"><h2 id="lx-title" class="sub">Appearance <small>eye comfort and speed · this browser only</small></h2>${fab ? `<button type="button" class="lx-x" data-lx-close aria-label="Close">&times;</button>` : ""}</div>
      <h3>Style</h3><div class="lx-styles" role="radiogroup" aria-label="Style">${STYLES.map(([k, l, d]) => `<button type="button" role="radio" aria-checked="${S.style === k}" data-lx-style="${k}"><b>${l}</b><small>${d}</small></button>`).join("")}</div>
      <h3>Text size</h3>${seg("Text size", [[90, "90%"], [100, "100%"], [112, "112%"], [125, "125%"]], S.size)}
      <h3>Density</h3>${seg("Density", [["compact", "Compact"], ["normal", "Normal"], ["roomy", "Roomy"]], S.density)}
      <p class="lx-note">Motion: ${userMotion() === "full" && !systemStill.matches ? "your setting is Full; styles can only calm it" : "your Calm / Off / device setting is kept"}. Animation pauses while the app is hidden or in the background.</p>
      <h3>Speed check</h3><p class="lx-note">Scrolls this page for 3 seconds and times every frame.</p>
      <button type="button" class="lx-go" data-lx-measure>Measure this style</button>
      ${results.length ? `<table class="lx-res"><thead><tr><th>Style</th><th>Frames/s</th><th>Slowest</th><th>Freezes</th><th>Blurs</th><th>Moving</th><th>Restyle</th></tr></thead><tbody>
        ${results.map((r) => `<tr><td>${r.style}</td><td>${r.fps}</td><td>${r.worst}</td><td>${r.long}</td><td>${r.blurs}</td><td>${r.anims}</td><td>${r.restyle} ms</td></tr>`).join("")}</tbody></table>
        ${results.some((r) => r.offscreen) ? `<p class="lx-note">n/a: the app wasn't on screen, so frames couldn't be timed. Keep the window in front and measure again.</p>` : ""}` : ""}
      <button type="button" class="lx-reset" data-lx-reset>Back to Classic, 100%, Normal</button>`;
  }
  const open = (on) => { if (!fab) return; panel.hidden = !on; fab.setAttribute("aria-expanded", String(on)); if (on) { paint(); $("[data-lx-style][aria-checked=true]", panel)?.focus(); } else fab.focus(); };
  fab?.addEventListener("click", () => open(panel.hidden));
  panel.addEventListener("keydown", (e) => { if (e.key === "Escape" && fab) { e.stopPropagation(); open(false); } });
  panel.addEventListener("click", async (e) => {
    const b = e.target.closest("button"); if (!b) return; const d = b.dataset;
    if (d.lxClose !== undefined) open(false);
    else if (d.lxStyle) { S.style = d.lxStyle; apply(true); $(`[data-lx-style="${S.style}"]`, panel)?.focus(); }
    else if (d.lxTextsize) { S.size = Number(d.lxTextsize); apply(); }
    else if (d.lxDensity) { S.density = d.lxDensity; apply(); }
    else if (d.lxReset !== undefined) { Object.assign(S, { style: "classic", size: 100, density: "normal" }); apply(); }
    else if (d.lxMeasure !== undefined) { b.disabled = true; b.textContent = "Measuring…"; const r = await measure(); results = [...results.filter((x) => x.style !== r.style), r]; paint(); }
  });

  // ---------- measuring: scroll for 3 s, time every frame, count freezes (tasks over 50 ms), blurs and moving things
  async function measure() {
    const name = STYLES.find(([k]) => k === S.style)[1] + (S.size !== 100 ? ` ${S.size}%` : "");
    let long = 0; const po = "PerformanceObserver" in window && PerformanceObserver.supportedEntryTypes?.includes("longtask") ? new PerformanceObserver((l) => { long += l.getEntries().length; }) : null;
    po?.observe({ type: "longtask" });
    html.classList.remove("lx-paused");  // measure the style as it runs, not paused
    const start = scrollY, max = Math.max(0, document.documentElement.scrollHeight - innerHeight), frames = [];
    await new Promise((done) => {
      const t0 = performance.now(); let last = t0;
      const step = (t) => { frames.push(t - last); last = t; const p = (t - t0) / 3000;
        scrollTo(0, max * (p < .5 ? p * 2 : 2 - p * 2));
        if (p < 1) requestAnimationFrame(step); else done(); };
      requestAnimationFrame(step);
    });
    po?.disconnect(); scrollTo(0, start); rest();
    frames.shift(); const avg = frames.reduce((a, b) => a + b, 0) / Math.max(1, frames.length);
    let blurs = 0; for (const el of document.body.getElementsByTagName("*")) { const f = getComputedStyle(el).backdropFilter; if (f && f !== "none") blurs++; }
    const anims = document.getAnimations().filter((a) => a.playState !== "finished").length;
    const t1 = performance.now();  // restyle + layout cost of the whole page (no screen needed)
    for (let i = 0; i < 20; i++) { html.classList.toggle("lx-probe"); void document.body.offsetHeight; }
    const restyle = ((performance.now() - t1) / 20).toFixed(1);
    const offscreen = avg > 100;  // the browser draws ~1 frame a second when the app isn't on screen
    return { style: name, fps: offscreen ? "n/a" : Math.round(1000 / avg), worst: offscreen ? "n/a" : `${Math.round(Math.max(...frames))} ms`, long, blurs, anims, restyle, offscreen };
  }

  // ---------- look (overrides on the app's own variables; Classic adds nothing)
  const css = document.createElement("style"); css.textContent = `
  /* Comfortable: softer whites, stronger grey text, less blur / glow / shadow, calm motion */
  html.lx-comfortable, html.lx-light { --blur-k: .35 !important; --glow-k: .35 !important; --tint-k: .7 !important; }
  html.lx-comfortable:not([data-theme=dark]), html.lx-light:not([data-theme=dark]) { --page: #e9e8e1; --surface: #fbfaf6; --surface-solid: #fbfaf6; --card: #fbfaf6; --muted: #5e5e55;
    --shadow: 0 1px 2px rgba(40,40,30,.05), 0 6px 16px -12px rgba(40,40,30,.18); --shadow-lg: 0 16px 36px -26px rgba(40,40,30,.28); }
  html.lx-comfortable[data-theme=dark] { --page: #15150f; --surface: #1d1d16; --text: #e4e2d6; --muted: #b8b6a5; --shadow: 0 6px 16px -12px rgba(0,0,0,.5); --shadow-lg: 0 16px 36px -26px rgba(0,0,0,.6); }
  html.lx-calm .hero2 *, html.lx-calm .rhero *, html.lx-calm [class*="glow"], html.lx-calm [class*="orb"], html.lx-calm [class*="shine"] { animation-duration: 0s !important; animation-iteration-count: 1 !important; }
  /* Performance: no backdrop blur, flat shadows, no decorative animation or transitions (numbers still update) */
  html.lx-performance { --blur-k: 0 !important; --glow-k: 0 !important; --shadow: 0 1px 0 var(--line) !important; --shadow-lg: 0 1px 0 var(--line) !important; }
  html.lx-performance *, html.lx-performance *::before, html.lx-performance *::after, html.lx-contrast *, html.lx-contrast *::before, html.lx-contrast *::after { backdrop-filter: none !important; -webkit-backdrop-filter: none !important; text-shadow: none !important; }
  html.lx-still *:not(.prob-fill):not(.ff-face):not(.loading):not([class*="spin"]), html.lx-still *::before, html.lx-still *::after { animation: none !important; transition: none !important; }
  html.lx-performance .hero2, html.lx-performance .rhero { filter: none !important; }
  /* High contrast */
  html.lx-contrast:not([data-theme=dark]) { --page: #ffffff; --surface: #ffffff; --surface-solid: #fff; --card: #fff; --card-glass: #fff; --text: #000; --muted: #2e2e28; --line: #8d8c80; --line-strong: #4a4a40; --accent: #2f2f20; }
  html.lx-contrast[data-theme=dark] { --page: #000; --surface: #0c0c08; --surface-solid: #0c0c08; --card: #0c0c08; --card-glass: #0c0c08; --text: #fff; --muted: #e2e0d2; --line: #6c6b5c; --line-strong: #b0ae9c; }
  html.lx-contrast { --blur-k: 0 !important; --glow-k: 0 !important; --tint-k: 0 !important; }
  html.lx-contrast :focus-visible { outline: 3px solid var(--text) !important; outline-offset: 2px !important; }
  html.lx-contrast *, html.lx-contrast *::before { text-shadow: none !important; }
  /* paused while hidden or in the background (every style) */
  html.lx-paused *, html.lx-paused *::before, html.lx-paused *::after { animation-play-state: paused !important; }
  /* density */
  html.lx-compact .step { padding: 12px 0; } html.lx-compact .step-head { margin-bottom: 8px; } html.lx-compact .input-panel { padding: 4px 16px 16px; }
  html.lx-compact .result-panel { padding: 18px; } html.lx-compact .chip-btn { padding-top: 4px; padding-bottom: 4px; } html.lx-compact .ball-pad { gap: 6px; }
  html.lx-roomy .step { padding: 28px 0; } html.lx-roomy .step-head { margin-bottom: 18px; } html.lx-roomy .input-panel { padding: 12px 30px 30px; }
  html.lx-roomy .result-panel { padding: 32px; } html.lx-roomy .ball-pad { gap: 12px; }
  /* the settings panel */
  .lx-fab { position: fixed; left: 16px; bottom: 16px; z-index: 8800; display: inline-flex; align-items: center; gap: 8px; padding: 9px 14px; border-radius: 999px; border: 1px solid var(--line-strong); background: var(--surface-solid, var(--card)); color: var(--text); font: 600 .88rem var(--font); cursor: pointer; box-shadow: var(--shadow); }
  .lx-fab span { font-weight: 800; }
  @media (max-width: 760px) { .footer > .lx-fab { position: static; min-height: 44px; margin: 0 0 14px; box-shadow: none; } .lx-panel { bottom: calc(76px + env(safe-area-inset-bottom)); max-height: calc(100vh - 160px); } }
  .lx-panel { position: fixed; left: 16px; bottom: 64px; z-index: 8800; width: min(380px, calc(100vw - 32px)); max-height: calc(100vh - 96px); overflow: auto; padding: 14px 16px 16px; border-radius: 16px; border: 1px solid var(--line-strong); background: var(--surface-solid, var(--card)); color: var(--text); box-shadow: var(--shadow-lg); }
  .lx-head { display: flex; justify-content: space-between; align-items: center; } .lx-head h2 { margin: 0; } .lx-panel .lx-head h2 { font-size: 1.05rem; } .lx-head h2 small { margin-left: 6px; } @media (max-width: 640px) { .lx-head h2 small { display: block; margin: 3px 0 0; } }
  .lx-section { margin-top: 16px; padding: 18px 20px 20px; } .lx-section .lx-styles { grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); }
  .lx-section .lx-go, .lx-section .lx-reset { width: auto; padding: 9px 18px; margin-right: 8px; } .lx-section .lx-res { max-width: 640px; } .lx-head h2 small { font-family: var(--font); letter-spacing: 0; color: var(--muted); font-weight: 400; font-size: .8rem; }
  .lx-x { border: 0; background: none; color: var(--muted); font-size: 1.5rem; line-height: 1; cursor: pointer; padding: 2px 8px; border-radius: 8px; }
  #lx-panel h3 { margin: 14px 0 6px; font-size: .72rem; text-transform: uppercase; letter-spacing: .05em; color: var(--muted); }
  .lx-styles { display: grid; gap: 6px; }
  .lx-styles button { display: flex; justify-content: space-between; align-items: baseline; gap: 10px; text-align: left; padding: 9px 12px; border-radius: 10px; border: 1px solid var(--line); background: none; color: var(--text); font: inherit; cursor: pointer; }
  .lx-styles button small { color: var(--muted); font-size: .76rem; text-align: right; }
  .lx-section .lx-styles button { flex-direction: column; justify-content: flex-start; align-items: flex-start; gap: 3px; } .lx-section .lx-styles button small { text-align: left; }
  .lx-styles button[aria-checked=true], .lx-seg button[aria-checked=true] { border-color: var(--accent); background: color-mix(in srgb, var(--accent) 14%, transparent); }
  .lx-seg { display: flex; gap: 4px; } .lx-seg button { flex: 1; padding: 7px 0; border-radius: 9px; border: 1px solid var(--line); background: none; color: var(--text); font: inherit; font-size: .86rem; cursor: pointer; }
  .lx-note { margin: 8px 0 0; color: var(--muted); font-size: .78rem; }
  .lx-go, .lx-reset { margin-top: 10px; width: 100%; padding: 9px; border-radius: 10px; font: 600 .88rem var(--font); cursor: pointer; }
  .lx-go { background: var(--accent); color: var(--accent-ink, #fff); border: 0; } .lx-reset { background: none; color: var(--text); border: 1px solid var(--line); }
  .lx-res { width: 100%; margin-top: 10px; border-collapse: collapse; font-size: .78rem; font-variant-numeric: tabular-nums; }
  .lx-res th, .lx-res td { padding: 5px 4px; border-bottom: 1px solid var(--line); text-align: right; } .lx-res th:first-child, .lx-res td:first-child { text-align: left; }
  .lx-res th { color: var(--muted); font-weight: 500; }`;
  document.head.append(css);
  apply(); leaveLight(); rest();
})();
