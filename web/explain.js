/* "Why this prediction" dashboard for first-innings results (styles: .xp in app.css). Uses the /api/predict and
   /api/what-changed answers app.js already gets (events below), plus one cached /api/insights call for the XIs' form.
   MEASURED = the model re-run with that factor set to neutral (or the app's own step-by-step re-run);
   APPLIED = a fixed adjustment from settings; BACKGROUND = descriptive numbers that are not themselves a contribution. */
(() => {
  if (window.__explain) return; window.__explain = true;

  const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const r1 = (n) => Math.round(n * 10) / 10;
  const T = { m: '<span class="xp-tag m">Measured</span>', a: '<span class="xp-tag a">Applied adjustment</span>', b: '<span class="xp-tag b">Background</span>' };
  let last = null, changed = null, req = null, seq = 0;
  const formCache = new Map();

  // app.js announces each first-innings result, the What changed answer and a cleared result (no extra prediction calls)
  const hide = () => { const box = document.getElementById("xp"); if (box) box.hidden = true; last = null; };
  document.addEventListener("crease:first-result", (e) => {
    const { result, request } = e.detail || {};
    if (!result?.details?.factors || result.batting_pct == null) { hide(); return; }
    last = result; req = request || {}; changed = null; render();
  });
  document.addEventListener("crease:what-changed", (e) => { changed = e.detail; render(); });
  document.addEventListener("crease:result-cleared", hide);

  async function xiForm(rq) {
    const key = JSON.stringify([rq.mode, rq.format, rq.batting, rq.chasing, rq.batting_xi, rq.chasing_xi]);
    if (!formCache.has(key)) formCache.set(key, fetch("/api/insights", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode: rq.mode, format: rq.format, batting: rq.batting, chasing: rq.chasing, batting_xi: rq.batting_xi || [], chasing_xi: rq.chasing_xi || [] }) })
      .then((r) => r.json()).catch(() => null));
    return formCache.get(key);
  }
  const sumForm = (list) => {
    let runs = 0, balls = 0, outs = 0, bb = 0, rc = 0, wk = 0, nb = 0, nw = 0;
    for (const p of list || []) {
      const fmt = p?.t20 || p?.odi ? (req.format === "odi" ? p.odi : p.t20) : null;
      for (const i of fmt?.batting || []) { runs += i.runs || 0; balls += i.balls || 0; outs += i.out ? 1 : 0; nb++; }
      for (const s of fmt?.bowling || []) { bb += s.balls || 0; rc += s.runs || 0; wk += s.wickets || 0; nw++; }
    }
    return { sr: balls ? r1(runs * 100 / balls) : null, avg: outs ? r1(runs / outs) : null, econ: bb ? Math.round(rc * 600 / bb) / 100 : null,
      wpm: bb ? r1(wk * 120 / bb) : null, nb, nw };
  };

  const bar = (pts, max) => {  // + toward the batting-first side (left, olive), − toward the chasers (right, gold)
    const w = Math.min(50, Math.abs(pts) / max * 50);
    return `<div class="xp-div" aria-hidden="true"><i class="${pts >= 0 ? "l" : "r"}" style="width:${w}%"></i></div>`;
  };
  const cmpRow = (label, a, b, higherBetter = true, show = null) => {
    const dp = Math.max(0, ...[a, b].map((x) => (typeof x === "number" ? (String(x).split(".")[1] || "").length : 0)));  // 9.62 v 9.00, not 9.62 v 9
    const fmt = show || ((x) => (typeof x === "number" ? x.toFixed(dp) : x));
    if (a == null && b == null) return `<div class="xp-cmp"><div></div><span>${label}<br>not available</span><div></div></div>`;
    const m = Math.max(a || 0, b || 0) || 1;
    const better = a == null || b == null || a === b ? 0 : (a > b) === higherBetter ? 1 : -1;
    return `<div class="xp-cmp"><div class="xp-half l">${a == null ? "–" : fmt(a)}<em style="width:${(a || 0) / m * 100}%;opacity:${better >= 0 ? 1 : .45}"></em></div>
      <span>${label}</span><div class="xp-half r"><em style="width:${(b || 0) / m * 100}%;opacity:${better <= 0 ? 1 : .45}"></em>${b == null ? "–" : fmt(b)}</div></div>`;
  };

  async function render() {
    if (!last) return;
    const my = ++seq, r = last, d = r.details || {}, f = d.factors || {}, inp = r.input || {};
    const result = document.getElementById("result"); if (!result || result.hidden) return;
    let box = document.getElementById("xp");
    if (box) box.hidden = false;
    if (!box) { box = document.createElement("section"); box.id = "xp"; box.className = "xp panel section"; box.setAttribute("aria-label", "Why this prediction");
      (document.getElementById("match-preview") || document.getElementById("insights")).insertAdjacentElement("beforebegin", box); }
    const bat = esc(r.batting_team), chs = esc(r.chasing_team);
    // order in the app: win model -> dew (a fixed setting) -> at the innings break, averaged with the chase model
    const dewPts = r.conditions?.dew?.chase_pts || 0, blend = r.blend;
    const afterDew = blend ? 100 - blend.first_innings : r.batting_pct;  // batting-first % after dew, before any averaging
    const modelPct = afterDew + dewPts;                                   // the win model's own number
    // the plain average of the two models first, then the correction for recent league results (league_tilt.py)
    const averageBat = blend ? 100 - (blend.first_innings + blend.chase_model) / 2 : r.batting_pct;
    const blendPts = r1(averageBat - afterDew), tiltPts = blend?.tilt ? r1(r.batting_pct - averageBat) : 0;
    const breakPts = blend?.break_model != null ? r1(r.batting_pct - averageBat) : 0;  // the IPL's innings-break model, averaged in last
    const pitchBtn = document.querySelector("[data-pitch].active"), pitchOn = pitchBtn && pitchBtn.dataset.pitch !== "balanced";
    const pitchTxt = pitchBtn?.textContent.trim() || "Balanced";
    const parts = [["Score v par", f.score_vs_par, `${inp.runs}/${inp.wickets} after ${esc(d.overs_text)} ov v a par of about ${d.par}`],
      ["Team ratings", f.team_ratings, `Rating ${d.bat_elo ?? "–"} v ${d.chase_elo ?? "–"}, built from past results`],
      ["Playing XIs", f.playing_xi, "Career and recent records of the players picked"],
      ["Innings details you typed", f.innings_details, "Powerplay score / late wickets (new T20I model)"]].filter((p) => p[1] != null);
    const rest = r1(modelPct - 50 - parts.reduce((s, p) => s + p[1], 0));
    const rows = [...parts.map((p) => [...p, "m"]), ...(Math.abs(rest) >= 0.5 ? [["How they combine", rest, "The model weighs factors together; this is what's left after the three above", "m"]] : []),
      ...(dewPts ? [["Dew", -dewPts, `${esc(r.conditions.dew.label)}: a fixed setting for chasing in dew, not learned from match data`, "a"]] : []),
      ...(blend && Math.abs(blendPts) >= 0.1 ? [["Averaged with the chase model", blendPts, `Innings break: the win model and the chase model, averaged`, "m"]] : []),
      ...(Math.abs(breakPts) >= 0.1 ? [["Averaged with the IPL innings-break model", breakPts, "It learned only from innings breaks and reads the powerplay score and late wickets you typed", "m"]] : []),
      ...(tiltPts ? [["Recent league results", tiltPts, `Batting first won ${blend.tilt.won}% of the last ${blend.tilt.matches} matches in ten T20 leagues; the models expected ${blend.tilt.expected}%`, "a"]] : [])];
    const max = Math.max(10, ...rows.map((x) => Math.abs(x[1])));
    const factorRows = rows.filter((x) => !["How they combine", "Averaged with the chase model", "Averaged with the IPL innings-break model"].includes(x[0]));
    const favB = factorRows.filter((x) => x[1] >= 0.5), favC = factorRows.filter((x) => x[1] <= -0.5);
    const found = d.players_found || {}, miss = d.players_missing || {};
    const cov = (side) => found[side] ? `${found[side][0]} of ${found[side][1]}` : "–";

    const html = (form) => {
      const A = form ? sumForm(form.form?.bat) : null, B = form ? sumForm(form.form?.chase) : null;
      const steps = changed?.found && changed.steps?.length ? changed.steps : null;
      return `
      <div class="xp-head"><div><p class="eyebrow">Why this prediction</p><h3><span>${bat} ${wholePct(r.chasing_pct).bat}%</span><i> · </i><span>${chs} ${wholePct(r.chasing_pct).chase}%</span></h3></div>
        <div class="xp-legend">${T.m}${T.a}${T.b}</div></div>
      <p class="xp-muted" style="margin:-6px 0 0">${T.m.replace("xp-tag", "xp-tag").replace(">Measured<", ">Measured<")} = the model run again with that factor set to neutral, in percentage points.
        Background numbers describe the teams; they are not separate contributions (they're already inside the measured factors).</p>
      <div class="xp-sec wide"><h4>What moved the prediction ${T.m}</h4>
        <div class="xp-teams"><span>← toward ${bat}</span><span>toward ${chs}&nbsp;→</span></div>
        ${rows.map(([n, p, t, k]) => `<div class="xp-row"><div>${n}${k === "a" ? " " + T.a : ""}<small>${t}</small></div>${bar(p, max)}<div class="xp-pts">${p >= 0 ? "+" : "−"}${Math.abs(r1(p))} ${p >= 0 ? esc(r.batting_code) : esc(r.chasing_code)}</div></div>`).join("")}
        <p class="xp-muted">Starts from 50–50. The first lines add up to the win model's ${r1(modelPct)}% for ${bat}${dewPts || blend ? `; the later lines take it to the ${r1(r.batting_pct)}% shown` : ""}.</p></div>
      <div class="xp-sec wide"><h4>Factors favouring each team ${T.m}</h4><div class="xp-fav">
        <div><h5>${bat}</h5>${favB.length ? `<ul>${favB.map((x) => `<li>${x[0]} (+${r1(x[1])} pts)</li>`).join("")}</ul>` : '<p class="xp-muted">Nothing measured in their favour.</p>'}</div>
        <div><h5>${chs}</h5>${favC.length ? `<ul>${favC.map((x) => `<li>${x[0]} (+${r1(-x[1])} pts)</li>`).join("")}</ul>` : '<p class="xp-muted">Nothing measured in their favour.</p>'}</div></div></div>
      <div class="xp-grid">
        <div class="xp-sec"><h4>Score v par ${T.b}</h4>
          ${cmpRow("Runs v par", inp.runs, d.par, true)}
          <p>${inp.runs >= d.par ? `${inp.runs - d.par} runs above` : `${d.par - inp.runs} runs below`} the par for this point (${esc(d.overs_text)} overs), with ${10 - inp.wickets} wickets in hand.
          Measured effect: <b>${f.score_vs_par >= 0 ? "+" : "−"}${Math.abs(f.score_vs_par)} pts</b> toward ${f.score_vs_par >= 0 ? bat : chs}.</p></div>
        <div class="xp-sec"><h4>Team strength ${T.b}</h4>
          <div class="xp-teams"><span>${bat}</span><span>${chs}</span></div>
          ${cmpRow("Team rating", d.bat_elo, d.chase_elo, true)}
          <p>Ratings come from past results. Measured effect: <b>${f.team_ratings >= 0 ? "+" : "−"}${Math.abs(f.team_ratings)} pts</b> toward ${f.team_ratings >= 0 ? bat : chs}.</p></div>
        <div class="xp-sec wide"><h4>Batting and bowling: picked XIs, recent form ${T.b}</h4>
          <div class="xp-teams"><span>${bat}</span><span>${chs}</span></div>
          ${form ? `${cmpRow("Batting strike rate", A.sr, B.sr, true)}${cmpRow("Batting average", A.avg, B.avg, true)}${cmpRow("Bowling economy", A.econ, B.econ, false)}${cmpRow("Wickets per 20 overs", A.wpm, B.wpm, true)}
            <p class="xp-muted">Last 10 innings and spells of each picked player in this format (${A.nb} v ${B.nb} innings, ${A.nw} v ${B.nw} spells). Fainter bar = weaker side on that line. The model's own measure of the XIs is the <b>Playing XIs</b> line above (${f.playing_xi >= 0 ? "+" : "−"}${Math.abs(f.playing_xi ?? 0)} pts).</p>` : '<p class="xp-muted">Recent form isn\'t available for these XIs.</p>'}</div>
        <div class="xp-sec"><h4>Venue ${T.b}</h4>
          <p>Full-innings par used: <b>${d.venue_avg ?? "not available"}</b> (this ground's recent first-innings average${pitchOn || req?.par ? ", changed by your pitch choice or your own par" : ""}). Par at ${esc(d.overs_text)} overs: about <b>${d.par}</b>.</p>
          <p class="xp-muted">The ground affects the prediction through this par, so its effect is inside <b>Score v par</b>; it isn't measured separately.</p></div>
        <div class="xp-sec"><h4>Pitch and dew ${dewPts ? T.a : T.b}</h4>
          <p>Pitch: <b>${esc(pitchTxt)}</b>. ${pitchOn ? `The model has no pitch input of its own; your choice changes the par it uses (now ${d.venue_avg}), so its effect is inside <b>Score v par</b>.` : "No change to the par."}</p>
          <p>Dew: ${r.conditions?.dew ? `${esc(r.conditions.dew.label)}, +${dewPts} pts to ${chs}: a fixed setting, not learned from data.` : "none set."}</p></div>
        <div class="xp-sec"><h4>Player record coverage ${T.b}</h4>
          ${cmpRow("Players with a record", found.batting?.[0], found.chasing?.[0], true)}
          <p>${bat}: ${cov("batting")} found · ${chs}: ${cov("chasing")} found.</p>
          ${(miss.batting || []).length || (miss.chasing || []).length ? `<p class="xp-muted">No record: ${esc([...(miss.batting || []), ...(miss.chasing || [])].join(", "))}. They count as average newcomers.</p>` : '<p class="xp-muted">Every picked player has a record, so the Playing XIs factor uses real careers.</p>'}</div>
        <div class="xp-sec"><h4>Since your last save ${steps ? T.m : T.b}</h4>
          ${steps ? `<p>${esc(changed.batting)} ${wholePct(100 - changed.then_pct).bat}% then → ${wholePct(100 - changed.now_pct).bat}% now.</p><ul class="xp-list">${steps.map((s) => `<li><b class="${s.pts >= 0 ? "up" : "down"}">${s.pts >= 0 ? "+" : "−"}${Math.abs(r1(s.pts))}</b><span>${esc(s.text)}</span></li>`).join("")}</ul>
            <p class="xp-muted">Each step is the model re-run with one change at a time, in points for ${esc(changed.batting)}.</p>` : '<p class="xp-muted">No earlier save of this match to compare with. Save one and change something to see what moved.</p>'}</div>
        <div class="xp-sec wide"><h4>Do the models agree? ${blend ? T.m : T.b}</h4>
          ${blend ? `<div class="xp-teams"><span>Win model</span><span>Chase model</span></div>${cmpRow("Chasing side's chance", blend.first_innings, blend.chase_model, true, (x) => `${Math.round(x)}%`)}<p>Win model ${Math.round(blend.first_innings)}% v chase model ${Math.round(blend.chase_model)}% for ${chs}; ${tiltPts ? `their average is ${Math.round(100 - averageBat)}%, and the correction for recent league results makes it` : blend.break_model != null ? `their average is ${Math.round(100 - averageBat)}%, and averaging that with the IPL innings-break model (${Math.round(blend.break_model)}%) makes it` : "the app shows their average,"} ${wholePct(r.chasing_pct).chase}%.</p>`
            : r.agree ? `<p>The pre-match preview and this prediction ${r.agree.kind === "careful" ? "pick <b>different</b> teams" : "pick the <b>same</b> team"}; in past matches like this that team won ${r.agree.right} of ${r.agree.matches}.</p>`
            : '<p class="xp-muted">Only one model applies at this point, so there\'s nothing to compare. A second opinion appears at the innings break (the chase model) and in T20 internationals (the pre-match preview).</p>'}</div>
      </div>`;
    };
    box.innerHTML = html(null);
    const form = req?.batting_xi?.length ? await xiForm(req) : null;
    if (my === seq) box.innerHTML = html(form);
  }
})();
