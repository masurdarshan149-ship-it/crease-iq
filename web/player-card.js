/* Player profile card for the Predict page's XI lists (styles: .pcd in app.css).
   Click a player's NAME in an XI list -> card (side panel on wide screens, bottom sheet on phones).
   The tick box and the rest of the row keep working exactly as before. Reads existing APIs only. */
(() => {
  if (window.__playerCard) return; window.__playerCard = true;
  document.body.insertAdjacentHTML("beforeend", `<div class="pcd-scrim" id="pcd-scrim"></div>
    <aside class="pcd" id="pcd" role="dialog" aria-modal="true" aria-labelledby="pcd-name" aria-hidden="true">
      <div class="pcd-top"><p class="eyebrow" id="pcd-role"></p><h2 id="pcd-name"></h2><p id="pcd-sub"></p>
        <button type="button" class="chip-btn pcd-x" id="pcd-x" aria-label="Close player card">Close</button></div>
      <div class="pcd-body" id="pcd-body"></div></aside>`);

  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const post = (u, b) => fetch(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) }).then((r) => r.json());
  const val = (x) => (x === null || x === undefined ? '<b class="pcd-na">Not available</b>' : `<b>${esc(x)}</b>`);
  const cfgs = {}, cache = new Map();
  let lastFocus = null;
  const getCfg = (mode) => (cfgs[mode] ||= fetch(`/api/config?mode=${mode}`).then((r) => r.json()));

  function close() { $("pcd").classList.remove("open"); $("pcd-scrim").classList.remove("open"); $("pcd").setAttribute("aria-hidden", "true"); lastFocus?.focus?.(); }
  $("pcd-x").onclick = close; $("pcd-scrim").onclick = close;
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && $("pcd").classList.contains("open")) close(); });

  // only the name text opens the card; the tick box (and the rest of the row) still tick as before
  document.addEventListener("click", (e) => {
    const nameEl = e.target.closest?.(".xi-list li label > span:nth-of-type(2)");
    if (!nameEl) return;
    e.preventDefault(); e.stopPropagation();
    const box = nameEl.closest("label").querySelector("input[type=checkbox]");
    open(nameEl.textContent.trim(), box?.dataset.side || "bat", nameEl);
  }, true);

  async function open(name, side, from) {
    lastFocus = from;
    const mode = document.documentElement.dataset.mode || "ipl";
    const fmt = document.querySelector("[data-format].active")?.dataset.format || "t20";
    const cfg = await getCfg(mode);
    const teamCode = $(side === "bat" ? "batting-select" : "chasing-select")?.value;
    const oppCode = $(side === "bat" ? "chasing-select" : "batting-select")?.value;
    const team = cfg.teams.find((t) => t.code === teamCode) || {}, opp = cfg.teams.find((t) => t.code === oppCode) || {};
    const vName = ($("venue-input")?.value || "").trim().toLowerCase();
    const venue = cfg.venues.find((v) => v.name.toLowerCase() === vName || vName.startsWith(v.name.toLowerCase()))?.code || "";
    const sq = (team.squad || []).find((p) => p.name === name) || {};
    $("pcd-role").textContent = sq.role_label || "Player";
    $("pcd-name").textContent = name;
    $("pcd-sub").textContent = `${team.name || ""} · ${fmt.toUpperCase()}`;
    $("pcd-body").innerHTML = '<div class="pcd-sec"><p class="pcd-na">Loading the record…</p></div>';
    $("pcd").classList.add("open"); $("pcd-scrim").classList.add("open"); $("pcd").setAttribute("aria-hidden", "false"); $("pcd-x").focus();

    const key = [mode, fmt, name, teamCode, oppCode, venue].join("|");
    if (!cache.has(key)) cache.set(key, Promise.all([
      post("/api/player-check", { mode, format: fmt, batting_team: teamCode, chasing_team: oppCode, batting_xi: [name], chasing_xi: [] }),
      post("/api/compare", { mode, format: fmt, venue, a: { name, team: teamCode }, b: { name: "", team: oppCode } }),
      post("/api/insights", { mode, format: fmt, batting: teamCode, chasing: oppCode, batting_xi: [name], chasing_xi: opp.default_xi || [] }),
    ]));
    const [chk, cmp, ins] = await cache.get(key);
    if ($("pcd-name").textContent !== name) return;
    const rec = chk.sides?.[0]?.players?.[0] || {}, a = cmp.a || {}, c = a.career, f = a.form || {}, vn = a.venue, ph = a.phases || {};
    const F = fmt.toUpperCase();
    const status = { ok: "Record found", new: `No ${F} record yet: counted as an average newcomer`, check: "Matched by a guess: worth a look", missing: "No record in the data" }[rec.status] || "No record in the data";
    const phaseRow = (lbl, p, bat) => p && !p.small ? `<tr><td>${lbl}</td><td>${p.balls}</td><td>${bat ? p.sr : p.econ}</td><td>${bat ? (p.avg ?? "–") : p.wickets}</td></tr>`
      : `<tr><td>${lbl}</td><td colspan="3" class="pcd-na">Too few balls</td></tr>`;
    const meet = (list, who, mine) => list.length ? `<table class="pcd-t"><tr><th>${who}</th><th>Balls</th><th>Runs</th><th>Outs</th><th>SR</th><th></th></tr>` +
      list.slice(0, 6).map((m) => { const good = m.edge === mine, bad = m.edge !== "even" && !good;
        return `<tr><td>${esc(who === "Bowler" ? m.bowler : m.batter)}</td><td>${m.balls}</td><td>${m.runs}</td><td>${m.outs}</td><td>${m.strike_rate ?? "–"}</td>
        <td><span class="pcd-edge ${good ? "good" : bad ? "bad" : ""}">${good ? "Player's edge" : bad ? "Their edge" : "Even"}</span></td></tr>`; }).join("") + "</table>"
      : '<p class="pcd-na">No meetings in the data.</p>';
    const fb = f.bat_summary, fw = f.bowl_summary;

    $("pcd-body").innerHTML = `
      <section class="pcd-sec"><h3>Record and coverage</h3>
        <div class="pcd-cov"><span class="pcd-dot ${esc(rec.status)}"></span><span>${esc(status)}${rec.how_text ? ` · ${esc(rec.how_text)}` : ""}</span></div>
        <p class="pcd-note">T20 matches ${rec.matches?.t20 ?? 0} · ODI matches ${rec.matches?.odi ?? 0}${rec.last ? ` · last game ${esc(rec.last)}` : ""}</p></section>
      <section class="pcd-sec"><h3>Teams in the data <small>country isn't stored separately</small></h3>
        ${rec.teams?.length ? `<div class="pcd-chips">${rec.teams.map((t) => `<span class="chip-label">${esc(t)}</span>`).join("")}</div>` : '<p class="pcd-na">Not available</p>'}
        <p class="pcd-note">Domestic and international games are counted together; the data has no split.</p></section>
      <section class="pcd-sec"><h3>Batting · ${F} career <small>${c ? `${c.matches} matches` : ""}</small></h3>
        ${c ? `<div class="pcd-stats"><div>${val(c.runs)}<span>Runs</span></div><div>${val(c.average)}<span>Average</span></div><div>${val(c.strike_rate)}<span>Strike rate</span></div><div>${val(c.usual_position)}<span>Usual position</span></div></div>` : `<p class="pcd-na">No ${F} record</p>`}</section>
      <section class="pcd-sec"><h3>Bowling · ${F} career</h3>
        ${c && c.overs ? `<div class="pcd-stats"><div>${val(c.wickets)}<span>Wickets</span></div><div>${val(c.economy)}<span>Economy</span></div><div>${val(c.bowl_avg)}<span>Average</span></div><div>${val(c.overs)}<span>Overs</span></div></div>` : `<p class="pcd-na">Doesn't bowl in ${F} (no overs in the data)</p>`}</section>
      <section class="pcd-sec"><h3>Recent form <small>last 10 innings / spells</small></h3>
        ${fb || fw ? `<div class="pcd-stats">${fb ? `<div>${val(fb.runs)}<span>Runs (${fb.innings} inn)</span></div><div>${val(fb.average)}<span>Average</span></div><div>${val(fb.strike_rate)}<span>Strike rate</span></div>` : ""}${fw ? `<div>${val(fw.wickets)}<span>Wickets</span></div><div>${val(fw.economy)}<span>Economy</span></div>` : ""}</div>` : `<p class="pcd-na">No recent ${F} games</p>`}</section>
      <section class="pcd-sec"><h3>By phase</h3>
        ${ph.bats || ph.bowls ? `<table class="pcd-t">${ph.bats ? `<tr><th>Batting</th><th>Balls</th><th>SR</th><th>Avg</th></tr>${phaseRow("Powerplay", ph.bat?.pp, 1)}${phaseRow("Middle", ph.bat?.mid, 1)}${phaseRow("Death", ph.bat?.death, 1)}` : ""}
        ${ph.bowls ? `<tr><th>Bowling</th><th>Balls</th><th>Econ</th><th>Wkts</th></tr>${phaseRow("Powerplay", ph.bowl?.pp)}${phaseRow("Middle", ph.bowl?.mid)}${phaseRow("Death", ph.bowl?.death)}` : ""}</table>` : '<p class="pcd-na">Not available</p>'}</section>
      <section class="pcd-sec"><h3>At ${esc(cmp.venue || "this ground")}</h3>
        ${!venue ? '<p class="pcd-na">Pick a ground to see this</p>' : vn ? `<div class="pcd-stats"><div>${val(vn.innings)}<span>Innings</span></div><div>${val(vn.runs)}<span>Runs</span></div><div>${val(vn.balls ? Math.round(vn.runs * 1000 / vn.balls) / 10 : null)}<span>Strike rate</span></div><div>${val(vn.best)}<span>Best</span></div>${vn.balls_bowled ? `<div>${val(vn.wickets)}<span>Wickets</span></div><div>${val(Math.round(vn.runs_conceded * 60 / vn.balls_bowled) / 10)}<span>Economy</span></div>` : ""}</div>` : '<p class="pcd-na">No games at this ground in the data</p>'}</section>
      <section class="pcd-sec"><h3>Matchups v ${esc(opp.name || "opponents")} <small>their usual XI</small></h3>
        <p class="pcd-sub">Batting against their bowlers</p>${meet(ins.battles?.bat_v_chase || [], "Bowler", "batter")}
        ${ph.bowls ? `<p class="pcd-sub">Bowling to their batters</p>${meet(ins.battles?.chase_v_bat || [], "Batter", "bowler")}` : ""}
        <p class="pcd-note">Small samples: fewer than about 30 balls says little.</p></section>`;
  }
})();
