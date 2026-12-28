// Update squad window: the "Update Squad" buttons open it (app.js calls window.creaseSquadWindow). Imports use the
// app's routes (/api/official-squad, /api/xi-read-image, /api/latest-players) and the read-only /api/squad-review;
// nothing is saved until you tick players and press Add, which goes through app.js (window.creaseSquad.add).
(() => {
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const post = async (url, body) => { const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const j = await r.json().catch(() => ({})); if (!r.ok || j.error) throw new Error(j.error || `The app couldn't do that (error ${r.status}).`); return j; };
  const METHODS = [
    ["crex", "CREX link", "link"], ["cricinfo", "ESPNcricinfo link", "link"], ["links", "Copied player links", "paste"],
    ["names", "Player names", "text"], ["sheet", "Team sheet picture", "image"], ["manual", "Add one player", "manual"], ["latest", "Latest match", "latest"]];
  const STATUS = { new: ["No record yet", "sx-new"], data: ["Has a record", "sx-data"], duplicate: ["Possible duplicate", "sx-dup"], squad: ["Already in squad", "sx-squad"] };
  const S = { side: "bat", method: "crex", step: 0, error: "", review: null, ticked: new Set(), filter: "all", busy: false, done: "" };

  const APP = () => window.creaseSquad || {};
  const mode = () => APP().mode?.() || (document.documentElement.dataset.mode === "international" ? "international" : "ipl");
  const methods = () => METHODS.filter(([k]) => !(APP().public && (k === "sheet" || k === "latest")));  // need the laptop app
  const FMT = '.segmented[aria-label="Format"]';  // the prediction's own format switch (step 2), not the home page's quick buttons
  const appFormat = () => $(`${FMT} [data-format].active`)?.dataset.format || "t20";
  const teamSel = () => $(S.side === "bat" ? "#batting-select" : "#chasing-select");
  const team = () => ({ code: teamSel()?.value || "", name: teamSel()?.selectedOptions?.[0]?.textContent?.trim() || "" });
  const fmtLabel = (f) => (mode() === "ipl" ? "T20" : f === "odi" ? "ODI" : "T20I");

  // ---------- the window
  const dlg = document.createElement("dialog"); dlg.className = "sx"; dlg.setAttribute("aria-labelledby", "sx-title"); document.body.append(dlg);
  function draw() {
    const t = team(), f = appFormat(), m = methods().find((x) => x[0] === S.method) || methods()[0];
    dlg.innerHTML = `<form method="dialog" class="sx-in">
      <header class="sx-head"><div><h2 id="sx-title">Update squad</h2><p class="sx-sub">${esc(t.name || "Pick the team first")} · ${S.side === "bat" ? "batting first" : "chasing"}</p></div>
        <button class="sx-x" value="close" aria-label="Close">&times;</button></header>
      <div class="sx-bar">
        <div class="sx-seg" role="group" aria-label="Format (the same as the prediction)">${(mode() === "ipl" ? ["t20"] : ["t20", "odi"]).map((k) => `<button type="button" data-sxfmt="${k}" class="${f === k ? "on" : ""}" ${mode() === "ipl" && k === "odi" ? "disabled title=\"IPL is T20 only\"" : ""}>${fmtLabel(k)}</button>`).join("")}</div>
        <span class="sx-hint">Format follows the prediction; match counts below are for ${fmtLabel(f)}.</span>
        <button type="button" class="sx-textbtn" data-sxpanel>Squad list &amp; remove players</button>
      </div>
      <div class="sx-body">
        <nav class="sx-methods" aria-label="How to add players">${methods().map(([k, l]) => `<button type="button" data-sxm="${k}" class="${S.method === k ? "on" : ""}" aria-pressed="${S.method === k}">${esc(l)}</button>`).join("")}</nav>
        <section class="sx-pane">${savedLine()}${pane(m)}${progress()}${S.error ? `<div class="sx-err" role="alert"><b>Couldn't finish.</b> ${esc(S.error)}</div>` : ""}${reviewHTML()}</section>
      </div></form>`;
    refill();
  }

  // the squad you saved for this team and format (28 Dec 2026): it stays until you save a new one
  const sourceName = () => ({ crex: "CREX", cricinfo: "ESPNcricinfo", links: "ESPNcricinfo", names: "your list", sheet: "a team sheet" })[S.method];
  const savedLine = () => { const k = APP().saved?.(S.side); if (!k?.names) return "";
    return `<p class="sx-saved"><b>Saved ${APP().fmt?.() || fmtLabel(appFormat())} squad:</b> ${k.names.length} players, ${esc(new Date(String(k.saved_at).replace(" ", "T")).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }))}${k.source ? `, from ${esc(k.source)}` : ""}. It stays until you save a new one.</p>`; };
  // everyone the page or list named: the ones the app knows, the ticked new ones, and an unticked look-alike as the player he looks like
  function wholeSquad() {
    if (!S.review || !sourceName()) return [];
    const rows = S.review.players, typed = new Set(rows.map((p) => p.name));
    return [...new Set(rows.map((p) => (p.status === "squad" ? p.in_squad || p.name : S.ticked.has(p.name) ? p.name : p.status === "duplicate" && !typed.has(p.duplicate_of) ? p.duplicate_of : "")).filter(Boolean))];
  }

  function refill() {
    const k = S.keep || {}; if ($("#sx-url") && k.url) $("#sx-url").value = k.url; if ($("#sx-text") && k.text) $("#sx-text").value = k.text;
    if ($("#sx-one") && k.one) $("#sx-one").value = k.one; if ($("#sx-fname") && S.file) $("#sx-fname").textContent = S.file.name;
  }
  function pane([k, label]) {
    const big = (id, ph, type = "url") => `<input class="sx-big" id="${id}" type="${type}" placeholder="${esc(ph)}" autocomplete="off">`;
    const go = (txt) => `<button type="button" class="sx-go" data-sxgo ${S.busy ? "disabled" : ""}>${txt}</button>`;
    if (k === "crex") return `<h3>${label}</h3><p class="sx-p">Open the series squads page on CREX, copy its address and paste it here.</p>
      <div class="sx-row">${big("sx-url", "https://crex.com/series/…/squads")}<button type="button" class="sx-ghost" data-sxpaste>Paste</button>${go("Load squad")}</div>
      <a class="sx-link" href="https://crex.com/" target="_blank" rel="noopener noreferrer">Open CREX ↗</a>`;
    if (k === "cricinfo") return `<h3>${label}</h3><p class="sx-p">Paste the squad page address from ESPNcricinfo (it has /squads/ in it).</p>
      <div class="sx-row">${big("sx-url", "https://www.espncricinfo.com/series/…/squads/…")}<button type="button" class="sx-ghost" data-sxpaste>Paste</button>${go("Load squad")}</div>`;
    if (k === "links") return `<h3>${label}</h3><p class="sx-p">Copy player links from a Cricinfo page (or select the players on a squad page and copy) and paste them here. Each link is matched by Cricinfo's own player id.</p>
      <textarea class="sx-big sx-area" id="sx-text" rows="6" placeholder="https://www.espncricinfo.com/cricketers/virat-kohli-253802"></textarea><div class="sx-row sx-end">${go("Check players")}</div>`;
    if (k === "names") return `<h3>${label}</h3><p class="sx-p">One name per line, or separated by commas. Numbers, (c), (wk) and bullet points are ignored.</p>
      <textarea class="sx-big sx-area" id="sx-text" rows="8" placeholder="Rohit Sharma (c)\nShubman Gill\nVirat Kohli"></textarea><div class="sx-row sx-end">${go("Check players")}</div>`;
    if (k === "sheet") return `<h3>${label}</h3><p class="sx-p">A photo or screenshot of the team sheet. Windows reads the text on this laptop; nothing is sent anywhere else. Both teams must be picked.</p>
      <label class="sx-drop" id="sx-drop"><input type="file" id="sx-file" accept="image/*"><span id="sx-fname">Choose a picture, or drop it here</span></label><div class="sx-row sx-end">${go("Read the picture")}</div>`;
    if (k === "manual") return `<h3>${label}</h3><p class="sx-p">Type the player's full name. It is checked against the match data before anything is added.</p>
      <div class="sx-row">${big("sx-one", "e.g. James Cole", "text")}${go("Check")}</div>`;
    return `<h3>${label}</h3><p class="sx-p">The players from ${esc(team().name || "this team")}'s most recent saved match (free: no CricketData calls).</p><div class="sx-row">${go("Get the players")}</div>`;
  }

  function progress() {
    if (!S.step) return "";
    const steps = ["Reading", "Matching to player records", "Ready to review"];
    return `<ol class="sx-steps" aria-label="Progress">${steps.map((t, i) => `<li class="${S.step > i + 1 || (S.step === 3 && i === 2) ? "done" : S.step === i + 1 ? "now" : ""}">${t}</li>`).join("")}</ol>`;
  }

  function reviewHTML() {
    const r = S.review, ok = S.done ? `<div class="sx-ok" role="status">${esc(S.done)}</div>` : ""; if (!r) return ok;
    const rows = r.players, c = r.counts, f = fmtLabel(r.format);
    const shown = rows.filter((p) => S.filter === "all" || p.status === S.filter);
    const chips = [["all", "All", rows.length], ["new", "No record yet", c.new], ["data", "Has a record", c.data], ["duplicate", "Possible duplicates", c.duplicate], ["squad", "Already in squad", c.squad]]
      .filter(([k, , n]) => k === "all" || n).map(([k, l, n]) => `<button type="button" class="sx-chip${S.filter === k ? " on" : ""}" data-sxf="${k}">${l} <b>${n}</b></button>`).join("");
    const addable = rows.filter((p) => p.status !== "squad");
    const n = [...S.ticked].length, whole = wholeSquad(), can = whole.length >= 11;
    return `${ok}<div class="sx-review"><h3>Review ${esc(r.team)} <small>· ${rows.length} player${rows.length === 1 ? "" : "s"} found · squad has ${r.squad_size}</small></h3>
      <div class="sx-chips">${chips}</div>
      <div class="sx-tablewrap"><table class="sx-table"><thead><tr><th><input type="checkbox" data-sxall aria-label="Tick every player that can be added" ${addable.length && addable.every((p) => S.ticked.has(p.name)) ? "checked" : ""}></th>
        <th>Player</th><th>Status</th><th>Record in the data</th><th class="sx-num">${f} matches</th></tr></thead><tbody>
        ${shown.map((p) => { const [lab, cls] = STATUS[p.status]; const can = p.status !== "squad";
          return `<tr class="${cls}"><td>${can ? `<input type="checkbox" data-sxt="${esc(p.name)}" ${S.ticked.has(p.name) ? "checked" : ""} aria-label="Add ${esc(p.name)}">` : `<span class="sx-tick" aria-label="already in squad">✓</span>`}</td>
            <td><b>${esc(p.name)}</b><span class="sx-tag sx-m">${lab}</span>${p.in_squad && p.in_squad !== p.name ? `<small>as ${esc(p.in_squad)}</small>` : ""}${p.note ? `<small>${esc(p.note)}</small>` : ""}</td>
            <td><span class="sx-tag">${lab}</span></td><td>${esc(p.record || "–")}</td><td class="sx-num">${p.format_matches || (p.id ? 0 : "–")}</td></tr>`; }).join("")}
        </tbody></table></div>
      ${r.withdrawn?.length ? `<p class="sx-wd"><b>Withdrawn</b> (not added): ${r.withdrawn.map(esc).join(", ")}</p>` : ""}
      <div class="sx-foot"><span>${can ? `Save squad keeps these ${whole.length} as the ${APP().fmt?.() || f} squad until you save a new one. The app's other players stay under “Other players”.` : `${n ? `${n} ticked` : "Tick the players to add"} · nothing changes until you press Add`}</span>
        <span class="sx-btns">${n || !can ? `<button type="button" class="${can ? "sx-ghost" : "sx-go"}" data-sxadd ${n && !S.busy ? "" : "disabled"}>${can ? `Only add ${n} new` : `Add ${n || ""} to the squad`}</button>` : ""}
        ${can ? `<button type="button" class="sx-go" data-sxsave ${S.busy ? "disabled" : ""}>Save squad (${whole.length})</button>` : ""}</span></div></div>`;
  }

  // ---------- turning input into names
  const PROFILE = /(?:espn)?cricinfo\.com\/cricketers\/([a-z0-9-]+)-(\d+)/ig;
  const slugName = (slug) => slug.split("-").map((w) => w[0].toUpperCase() + w.slice(1)).join(" ");
  function linksToPlayers(text, html = "") {
    const out = new Map();
    for (const src of [text, html]) for (const m of String(src).matchAll(PROFILE)) out.set(m[2], { name: slugName(m[1]), cricinfo_id: m[2] });
    if (html) {  // keep the shown link text as the name when copied from a page
      const t = document.createElement("template"); t.innerHTML = html.slice(0, 300000);
      for (const a of t.content.querySelectorAll("a[href*='/cricketers/']")) { const m = /-(\d+)\/?(?:[?#].*)?$/.exec(a.getAttribute("href")); const nm = a.textContent.trim();
        if (m && nm && nm.length < 60 && out.has(m[1])) out.get(m[1]).name = nm; }
    }
    return [...out.values()];
  }
  const textToNames = (text) => String(text).split(/[\n,;|]+/).map((s) => s.replace(/^\s*(?:\d+[.)]?|[-•*·])\s*/, "").replace(/\((?:c|vc|wk|c\s*&\s*wk|captain|vice-captain)\)|\b(?:c|wk)\b\s*$|†|\*/gi, "").replace(/\s+/g, " ").trim())
    .filter((s) => s.length >= 3 && /[a-z]/i.test(s) && !/^(squad|playing xi|team|bench|substitutes?)$/i.test(s));

  async function run() {
    const t = team(); S.error = ""; S.done = ""; S.review = null;
    if (!t.code) { S.error = "Pick this team in step 1 first, then open Update squad again."; draw(); return; }
    let players = [], withdrawn = [];
    const IN = { url: ($("#sx-url")?.value || "").trim(), text: $("#sx-text")?.value || "", one: ($("#sx-one")?.value || "").trim(), file: $("#sx-file")?.files?.[0] || S.file };
    S.keep = IN;  // what you typed stays in the box after redraws
    const fail = (msg) => { S.error = msg; S.step = 0; S.busy = false; draw(); };
    try {
      S.busy = true; S.step = 1; draw();
      if (S.method === "crex" || S.method === "cricinfo") {
        const url = IN.url;
        if (!url) return fail("Paste the squad page address first.");
        const want = S.method === "crex" ? /crex\.com/i : /cricinfo\.com/i;
        if (!want.test(url)) return fail(S.method === "crex" ? "That isn't a CREX address. It should start with https://crex.com/ (or use the ESPNcricinfo tab)." : "That isn't an ESPNcricinfo address. Copy it from espncricinfo.com (or use the CREX tab).");
        const r = await post("/api/official-squad", { mode: mode(), team: t.code, series_url: url, format: appFormat() });
        if (!r.found) return fail(r.note || r.message || `${t.name} wasn't found on that page. Check it is the squads page of a series ${t.name} plays in.`);
        players = r.players.map((p) => ({ name: p.name, cricinfo_id: p.cricinfo_id })); withdrawn = r.withdrawn || [];
      } else if (S.method === "links") {
        players = linksToPlayers(IN.text, S.pastedHtml || "");
        if (!players.length) return fail("No Cricinfo player links found. Each link looks like espncricinfo.com/cricketers/name-12345. For a list of names, use the Player names tab.");
      } else if (S.method === "names") {
        players = textToNames(IN.text);
        if (!players.length) return fail("No names found. Put one player per line, or separate them with commas.");
      } else if (S.method === "manual") {
        const n = IN.one;
        if (n.split(/\s+/).length < 2) return fail("Type the full name (first and last name), so the right record can be found.");
        players = [n];
      } else if (S.method === "sheet") {
        const file = IN.file;
        if (!file) return fail("Choose a picture of the team sheet first.");
        if (!$("#batting-select")?.value || !$("#chasing-select")?.value) return fail("Pick both teams in step 1 first: the reader uses them to tell the two lists apart.");
        const image = await new Promise((ok, no) => { const fr = new FileReader(); fr.onload = () => ok(fr.result); fr.onerror = () => no(new Error("That picture couldn't be opened.")); fr.readAsDataURL(file); });
        const r = await post("/api/xi-read-image", { image, side: S.side, mode: mode(), format: appFormat(), batting: $("#batting-select").value, chasing: $("#chasing-select").value });
        const got = r.sides?.[S.side]; players = got ? [...got.players, ...(got.subs || [])].map((p) => p.name) : [];
        if (!players.length) return fail(`No ${t.name} players found in that picture. Try a sharper, straight-on picture, or type the names in the Player names tab.`);
      } else {
        const r = await post("/api/latest-players", { mode: mode(), team: t.code, older: true });
        if (!r.found) return fail(r.needs_fetch ? `The latest match isn't saved yet and getting it costs CricketData calls. Use the old panel's "Players from the latest match" for that, or another tab.` : r.note || "No recent match found for this team.");
        players = r.players.map((p) => p.name);
      }
      S.step = 2; draw();
      S.review = await post("/api/squad-review", { mode: mode(), team: t.code, format: appFormat(), players, withdrawn });
      S.ticked = new Set(S.review.players.filter((p) => p.status === "new" || p.status === "data").map((p) => p.name));  // duplicates stay unticked
      S.filter = "all"; S.step = 3; S.busy = false; draw();
      $(".sx-review", dlg)?.scrollIntoView({ block: "start", behavior: "smooth" });
    } catch (err) { fail(`${err.message} ${/fetch|network/i.test(err.message) ? "Is the app still running?" : ""}`.trim()); }
  }

  // ---------- events
  window.creaseSquadWindow = (side) => {
    S.side = side === "chase" ? "chase" : "bat"; if (!methods().some(([k]) => k === S.method)) S.method = "crex";
    Object.assign(S, { step: 0, error: "", review: null, done: "", keep: null }); draw(); dlg.showModal();
  };
  dlg.addEventListener("click", async (e) => {
    const b = e.target.closest("button, input[type=checkbox]"); if (!b) { if (e.target === dlg) dlg.close(); return; }
    const d = b.dataset;
    if (d.sxm) { S.method = d.sxm; Object.assign(S, { step: 0, error: "", review: null, done: "", keep: null }); draw(); setTimeout(() => $(".sx-big, .sx-go", dlg)?.focus(), 0); }
    else if (d.sxfmt) { $(`${FMT} [data-format="${d.sxfmt}"]`)?.click(); setTimeout(() => { draw(); if (S.review) run(); }, 50); }
    else if (d.sxgo !== undefined) run();
    else if (d.sxpaste !== undefined) { try { $("#sx-url").value = (await navigator.clipboard.readText()).trim(); } catch { S.error = "The browser didn't allow reading the clipboard. Click in the box and press Ctrl+V."; draw(); } }
    else if (d.sxf) { S.filter = d.sxf; draw(); }
    else if (d.sxt) { S.ticked.has(d.sxt) ? S.ticked.delete(d.sxt) : S.ticked.add(d.sxt); draw(); }
    else if (d.sxall !== undefined) { const add = S.review.players.filter((p) => p.status !== "squad"); const all = add.every((p) => S.ticked.has(p.name)); S.ticked = all ? new Set() : new Set(add.map((p) => p.name)); draw(); }
    else if (d.sxpanel !== undefined) { dlg.close(); APP().panel?.(S.side); }
    else if (d.sxsave !== undefined) {
      const names = wholeSquad(); if (names.length < 11 || !APP().saveSquad) return;
      S.busy = true; S.error = ""; draw();
      try { const note = await APP().saveSquad(S.side, names, sourceName()); Object.assign(S, { busy: false, step: 0, review: null, ticked: new Set(), done: note }); draw(); }
      catch (err) { S.busy = false; S.error = `The squad wasn't saved: ${err.message}`; draw(); }
    }
    else if (d.sxadd !== undefined) {
      const names = [...S.ticked]; if (!names.length || !APP().add) return;
      S.busy = true; S.error = ""; draw();
      try {
        const note = await APP().add(S.side, names);
        for (const p of S.review.players) if (S.ticked.has(p.name)) { p.status = "squad"; p.in_squad = p.name; p.note = "just added"; }
        S.review.counts = Object.fromEntries(Object.keys(STATUS).map((k) => [k, S.review.players.filter((p) => p.status === k).length]));
        S.ticked = new Set(); S.busy = false; S.done = note; draw();
      } catch (err) { S.busy = false; S.error = `Nothing was added: ${err.message}`; draw(); }
    }
  });
  dlg.addEventListener("paste", (e) => { if (e.target.id === "sx-text" && S.method === "links") S.pastedHtml = e.clipboardData?.getData("text/html") || ""; });
  dlg.addEventListener("keydown", (e) => { if (e.key === "Enter" && e.target.matches?.("input.sx-big")) { e.preventDefault(); run(); } });
  dlg.addEventListener("change", (e) => { if (e.target.id === "sx-file") { S.file = e.target.files[0]; $("#sx-fname").textContent = S.file ? S.file.name : "Choose a picture"; } });
  dlg.addEventListener("dragover", (e) => { if (e.target.closest?.("#sx-drop")) e.preventDefault(); });
  dlg.addEventListener("drop", (e) => { if (!e.target.closest?.("#sx-drop")) return; e.preventDefault(); S.file = e.dataTransfer.files[0]; $("#sx-fname").textContent = S.file?.name || ""; });

  const css = document.createElement("style"); css.textContent = `
  .sx { width: min(920px, 96vw); max-height: 92vh; overflow: hidden; padding: 0; border: 1px solid var(--line-strong); border-radius: 18px; background: var(--surface-solid, var(--card)); color: var(--text); box-shadow: var(--shadow-lg, 0 20px 60px rgba(0,0,0,.4)); }
  .sx::backdrop { background: rgba(0,0,0,.45); }
  .sx-in { display: flex; flex-direction: column; max-height: 92vh; }
  .sx-head { display: flex; justify-content: space-between; align-items: start; gap: 12px; padding: 18px 22px 10px; }
  .sx-head h2 { margin: 0; font-size: 1.3rem; font-family: var(--font); } .sx-sub { margin: 2px 0 0; color: var(--muted); font-size: .88rem; }
  .sx-x { border: 0; background: none; color: var(--muted); font-size: 1.6rem; line-height: 1; cursor: pointer; padding: 2px 6px; border-radius: 8px; } .sx-x:hover { color: var(--text); }
  .sx-bar { display: flex; flex-wrap: wrap; align-items: center; gap: 10px 14px; padding: 0 22px 12px; border-bottom: 1px solid var(--line); }
  .sx-seg { display: inline-flex; border: 1px solid var(--line-strong); border-radius: 999px; padding: 3px; gap: 2px; }
  .sx-seg button { border: 0; background: none; color: var(--muted); font: inherit; font-weight: 600; padding: 6px 16px; border-radius: 999px; cursor: pointer; }
  .sx-seg button.on { background: var(--accent); color: var(--accent-ink, #111); } .sx-seg button:disabled { opacity: .4; cursor: not-allowed; }
  .sx-hint { color: var(--muted); font-size: .8rem; }
  .sx-textbtn { margin-left: auto; border: 0; background: none; color: var(--muted); font: inherit; font-size: .8rem; text-decoration: underline; cursor: pointer; padding: 4px 0; }
  .sx-textbtn:hover { color: var(--text); }
  .sx-body { display: grid; grid-template-columns: 200px minmax(0, 1fr); min-height: 0; overflow: auto; }
  .sx-methods { display: flex; flex-direction: column; gap: 2px; padding: 14px 10px; border-right: 1px solid var(--line); }
  .sx-methods button { text-align: left; border: 0; background: none; color: var(--muted); font: inherit; font-size: .9rem; padding: 9px 12px; border-radius: 10px; cursor: pointer; }
  .sx-methods button:hover { color: var(--text); background: color-mix(in srgb, var(--accent) 8%, transparent); }
  .sx-methods button.on { color: var(--text); font-weight: 600; background: color-mix(in srgb, var(--accent) 16%, transparent); }
  .sx-pane { padding: 16px 22px 20px; min-width: 0; }
  .sx-pane h3 { margin: 0 0 4px; font-size: 1.05rem; } .sx-p { margin: 0 0 12px; color: var(--muted); font-size: .86rem; }
  .sx-row { display: flex; flex-wrap: wrap; gap: 8px; align-items: stretch; } .sx-end { justify-content: flex-end; margin-top: 8px; }
  .sx-big { flex: 1 1 320px; min-width: 0; font: inherit; font-size: 1rem; padding: 13px 14px; border-radius: 12px; border: 1px solid var(--line-strong); background: var(--card); color: inherit; box-sizing: border-box; }
  .sx-big:focus { outline: 2px solid color-mix(in srgb, var(--accent) 55%, transparent); outline-offset: 1px; }
  .sx-area { width: 100%; resize: vertical; line-height: 1.5; }
  .sx-go, .sx-ghost { font: inherit; font-weight: 600; padding: 0 20px; min-height: 46px; border-radius: 12px; cursor: pointer; border: 1px solid var(--line-strong); }
  .sx-go { background: var(--accent); color: var(--accent-ink, #111); border-color: transparent; } .sx-go:disabled { opacity: .45; cursor: not-allowed; }
  .sx-ghost { background: transparent; color: var(--text); }
  .sx-link { display: inline-block; margin-top: 8px; font-size: .82rem; color: var(--muted); }
  .sx-drop { display: grid; place-items: center; min-height: 120px; border: 1.5px dashed var(--line-strong); border-radius: 14px; color: var(--muted); cursor: pointer; text-align: center; padding: 12px; }
  .sx-drop input { position: absolute; opacity: 0; width: 1px; height: 1px; } .sx-drop:hover, .sx-drop:focus-within { border-color: var(--accent); color: var(--text); }
  .sx-steps { list-style: none; display: flex; flex-wrap: wrap; gap: 6px 18px; padding: 0; margin: 14px 0 0; font-size: .82rem; color: var(--muted); }
  .sx-steps li::before { content: "○"; margin-right: 6px; } .sx-steps li.now { color: var(--text); } .sx-steps li.now::before { content: "◔"; color: var(--accent); }
  .sx-steps li.done::before { content: "✓"; color: var(--good); }
  .sx-err { margin-top: 12px; padding: 10px 12px; border-radius: 10px; border: 1px solid color-mix(in srgb, var(--bad) 55%, transparent); background: color-mix(in srgb, var(--bad) 10%, transparent); font-size: .88rem; }
  .sx-ok { margin-top: 12px; padding: 10px 12px; border-radius: 10px; border: 1px solid color-mix(in srgb, var(--good) 55%, transparent); background: color-mix(in srgb, var(--good) 10%, transparent); font-size: .88rem; }
  .sx-review { margin-top: 16px; border-top: 1px solid var(--line); padding-top: 14px; }
  .sx-review h3 small { color: var(--muted); font-weight: 400; font-size: .82rem; }
  .sx-chips { display: flex; flex-wrap: wrap; gap: 6px; margin: 8px 0 10px; }
  .sx-chip { font: inherit; font-size: .8rem; padding: 5px 12px; border-radius: 999px; border: 1px solid var(--line); background: none; color: var(--muted); cursor: pointer; }
  .sx-chip b { color: var(--text); margin-left: 3px; } .sx-chip.on { border-color: var(--accent); color: var(--text); background: color-mix(in srgb, var(--accent) 14%, transparent); }
  .sx-tablewrap { overflow-x: auto; max-height: 46vh; overflow-y: auto; border: 1px solid var(--line); border-radius: 12px; }
  .sx-table { width: 100%; border-collapse: collapse; font-size: .88rem; }
  .sx-table th, .sx-table td { padding: 8px 10px; border-bottom: 1px solid var(--line); text-align: left; vertical-align: top; }
  .sx-table thead th { position: sticky; top: 0; background: var(--surface-solid, var(--card)); color: var(--muted); font-weight: 500; font-size: .78rem; z-index: 1; }
  .sx-table td small { display: block; color: var(--muted); font-size: .76rem; margin-top: 2px; }
  .sx-table input[type=checkbox] { width: 18px; height: 18px; accent-color: var(--accent); }
  .sx-num { text-align: right !important; font-variant-numeric: tabular-nums; }
  .sx-tag { display: inline-block; padding: 2px 9px; border-radius: 999px; font-size: .74rem; border: 1px solid var(--line); white-space: nowrap; }
  .sx-new .sx-tag { border-color: color-mix(in srgb, #f2b631 60%, transparent); color: #f2b631; }
  .sx-data .sx-tag { border-color: color-mix(in srgb, var(--good) 60%, transparent); color: var(--good); }
  .sx-dup .sx-tag { border-color: color-mix(in srgb, var(--bad) 60%, transparent); color: var(--bad); }
  .sx-m { display: none; } .sx-squad { opacity: .7; } .sx-tick { color: var(--good); }
  .sx-saved { margin: 0 0 14px; padding: 9px 12px; border-radius: 10px; border: 1px solid var(--line); background: color-mix(in srgb, var(--accent) 8%, transparent); font-size: .86rem; }
  .sx-btns { display: flex; flex-wrap: wrap; gap: 8px; } .sx-foot > span:first-child { flex: 1 1 260px; }
  .sx-wd { font-size: .84rem; color: var(--muted); margin: 10px 0 0; }
  .sx-foot { position: sticky; bottom: 0; display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 10px; margin-top: 12px; padding-top: 10px; background: var(--surface-solid, var(--card)); font-size: .84rem; color: var(--muted); }
  @media (max-width: 680px) {
    .sx-body { grid-template-columns: minmax(0, 1fr); }
    .sx-methods { flex-direction: row; overflow-x: auto; border-right: 0; border-bottom: 1px solid var(--line); padding: 8px 12px; }
    .sx-methods button { white-space: nowrap; flex: none; }
    .sx-head, .sx-bar, .sx-pane { padding-left: 14px; padding-right: 14px; }
    .sx-go, .sx-ghost { flex: 1 1 auto; } .sx-btns { flex: 1 1 100%; }
    .sx-table th:nth-child(3), .sx-table td:nth-child(3), .sx-table th:nth-child(4), .sx-table td:nth-child(4) { display: none; }
    .sx-table .sx-m { display: inline-block; margin: 3px 0 0; }
  }`;
  document.head.append(css);
})();
