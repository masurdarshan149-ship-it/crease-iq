// Accuracy dashboard (21 Dec 2026), above the full report on the Accuracy page. Reuses the figures the app already
// serves (/api/accuracy, /api/honesty, /api/history, /api/real-world) plus /api/accuracy-breakdown (by month, team and
// ground, from the same unseen-match calls as the honesty table). Nothing is saved or recalculated. Three kinds of
// record are kept apart: backtest (past matches the model never saw), your saved predictions, and the real-world record
// (predictions locked before the result). Groups under MIN matches show a count, not a percentage.
(() => {
  if (window.__accDash) return; window.__accDash = true;
  const $ = (s, r = document) => r.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const fd = (d) => { if (!d) return "–"; const [y, m, dd] = String(d).slice(0, 10).split("-"); return dd ? `${+dd} ${MON[+m - 1]} ${y}` : `${MON[+m - 1]} ${y}`; };
  const MIN = 20;  // fewer matches than this: no percentage, no comparison
  const C1 = "#d9a441", C2 = "#5b9bd5";  // gold (innings break) + blue (before the match): apart for colour-blind eyes too; shapes differ as well
  const S = { src: "backtest", comp: "All", calStage: "innings_break", tStage: "IPL", tWhich: "brk", tKind: "teams", tMin: MIN, tQ: "", tSort: "n" };
  let A, H, D, P, RW;

  function wilson(r, n) { if (!n) return [0, 100]; const p = r / n, z = 1.96, d = 1 + z * z / n, m = (p + z * z / (2 * n)) / d, h = z * Math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d; return [100 * (m - h), 100 * (m + h)]; }
  const pctTxt = (c) => (c && c.n >= MIN && c.pct != null ? `${c.pct.toFixed(1)}%` : "–");
  const nTxt = (n) => `${Number(n || 0).toLocaleString()} match${n === 1 ? "" : "es"}`;
  const rangeTxt = (c) => (c && c.n >= MIN ? `likely ${c.lo.toFixed(0)}–${c.hi.toFixed(0)}%` : `too few to judge (under ${MIN})`);
  const cellOf = (right, n) => { const [lo, hi] = wilson(right, n); return { right, n, pct: n ? 100 * right / n : null, lo, hi }; };

  // ---------- tooltip (mouse, touch and keyboard)
  const tip = document.createElement("div"); tip.className = "ax-tip"; tip.hidden = true; document.body.append(tip);
  const showTip = (el, x, y) => { tip.innerHTML = el.dataset.tip; tip.hidden = false; const r = tip.getBoundingClientRect();
    tip.style.left = `${Math.min(innerWidth - r.width - 8, Math.max(8, x - r.width / 2))}px`; tip.style.top = `${Math.max(8, y - r.height - 12)}px`; };
  document.addEventListener("pointermove", (e) => { const el = e.target.closest?.("#ax [data-tip]"); if (el) showTip(el, e.clientX, e.clientY); else tip.hidden = true; });
  document.addEventListener("focusin", (e) => { const el = e.target.closest?.("#ax [data-tip]"); if (el) { const r = el.getBoundingClientRect(); showTip(el, r.left + r.width / 2, r.top); } });
  document.addEventListener("focusout", () => { tip.hidden = true; });

  // ---------- small SVG helpers (all charts scale with their box: viewBox + width 100%)
  function axisY(W, H, pad, lo = 0, hi = 100, step = 25) {
    let s = ""; for (let v = lo; v <= hi; v += step) { const y = pad.t + (hi - v) * (H - pad.t - pad.b) / (hi - lo);
      s += `<line x1="${pad.l}" x2="${W - pad.r}" y1="${y}" y2="${y}" class="ax-grid"/><text x="${pad.l - 6}" y="${y + 3}" class="ax-lab" text-anchor="end">${v}%</text>`; }
    return s;
  }

  // competition bars: before the match v innings break, with 95% ranges
  function compChart(W) {
    const g = A.ranges?.groups || {};
    const rows = Object.entries(g).map(([name, v]) => ({ name: name.replace(/\u2013|\ufffd/g, "–"), pre: v.pre_match, brk: v.innings_break, n: v.matches }));
    const narrow = W < 480, rowH = narrow ? 58 : 46, pad = { l: narrow ? 16 : 170, r: 44, t: 24, b: 26 }, H = pad.t + pad.b + rows.length * rowH;
    const x = (v) => pad.l + (v - 30) * (W - pad.l - pad.r) / 70;  // 30% .. 100%
    let s = ""; for (let v = 30; v <= 100; v += narrow ? 20 : 10) s += `<line x1="${x(v)}" x2="${x(v)}" y1="${pad.t - 6}" y2="${H - pad.b}" class="ax-grid"/><text x="${x(v)}" y="${H - 8}" class="ax-lab" text-anchor="middle">${v}%</text>`;
    s += `<line x1="${x(50)}" x2="${x(50)}" y1="${pad.t - 6}" y2="${H - pad.b}" class="ax-coin"/>`;
    rows.forEach((r, i) => {
      const y0 = pad.t + i * rowH;
      s += narrow ? `<text x="${pad.l}" y="${y0 + 8}" class="ax-name">${esc(r.name)} <tspan class="ax-lab">· ${nTxt(r.n)}</tspan></text>`
        : `<text x="${pad.l - 10}" y="${y0 + 18}" class="ax-name" text-anchor="end">${esc(r.name)}</text><text x="${pad.l - 10}" y="${y0 + 32}" class="ax-lab" text-anchor="end">${nTxt(r.n)}</text>`;
      [["pre", C2, "Before the match", narrow ? 22 : 10, "rect"], ["brk", C1, "Innings break", narrow ? 38 : 26, "circle"]].forEach(([k, col, lab, dy, shape]) => {
        const c = r[k]; if (!c || c.pct == null) return; const y = y0 + dy, few = c.n < MIN;
        const tipTxt = `<b>${esc(r.name)} · ${lab}</b><br>${few ? `${c.right} of ${c.n} right: too few to judge` : `${c.pct.toFixed(1)}% right (${c.right} of ${c.n})<br>likely between ${c.lo.toFixed(0)}% and ${c.hi.toFixed(0)}%`}`;
        s += `<g tabindex="0" data-tip="${esc(tipTxt)}" aria-label="${esc(`${r.name}, ${lab}: ${c.pct.toFixed(1)}% of ${c.n}`)}" class="${few ? "ax-few" : ""}">
          <line x1="${x(Math.max(30, c.lo))}" x2="${x(Math.min(100, c.hi))}" y1="${y}" y2="${y}" stroke="${col}" class="ax-ci"/>
          ${shape === "rect" ? `<rect x="${x(c.pct) - 3.5}" y="${y - 3.5}" width="7" height="7" fill="${col}"/>` : `<circle cx="${x(c.pct)}" cy="${y}" r="3.8" fill="${col}"/>`}
          <text x="${x(Math.min(100, c.hi)) + 6}" y="${y + 3.5}" class="ax-val">${c.pct.toFixed(0)}%</text></g>`;
      });
    });
    return `<svg viewBox="0 0 ${W} ${H}" class="ax-svg" role="img" aria-label="Accuracy by competition, before the match and at the innings break">${s}</svg>`;
  }

  // monthly trend: before the match (blue) and innings break (gold), range band for the innings break; thin months hollow
  function monthChart(W) {
    const rows = D.monthly.filter((m) => m.group === S.comp);
    const H = 240, pad = { l: 40, r: 12, t: 14, b: 44 }, n = rows.length;
    const x = (i) => pad.l + (n === 1 ? (W - pad.l - pad.r) / 2 : i * (W - pad.l - pad.r) / (n - 1));
    const y = (v) => pad.t + (100 - v) * (H - pad.t - pad.b) / 60;  // 40% .. 100%
    const yy = (v) => y(Math.max(40, Math.min(100, v)));
    const ok = (k) => rows.map((r, i) => ({ ...r[k], i })).filter((c) => c.n >= 8);
    const ob = ok("brk"), op = ok("pre");
    const band = ob.length > 1 ? `<path class="ax-band" d="M${ob.map((c) => `${x(c.i)},${yy(c.hi)}`).join("L")}L${[...ob].reverse().map((c) => `${x(c.i)},${yy(c.lo)}`).join("L")}Z"/>` : "";
    const line = (cs, col) => (cs.length > 1 ? `<path class="ax-line" stroke="${col}" d="M${cs.map((c) => `${x(c.i)},${yy(c.pct)}`).join("L")}"/>` : "");
    const maxN = Math.max(...rows.map((r) => r.brk.n), 1);
    let s = axisY(W, H, pad, 40, 100, 20) + band + line(op, C2) + line(ob, C1);
    rows.forEach((r, i) => {
      const bh = 22 * r.brk.n / maxN;
      s += `<rect x="${x(i) - 5}" y="${H - pad.b + 26 - bh}" width="10" height="${bh}" class="ax-nbar"/>`;
      if (i % Math.ceil(n / Math.max(4, Math.floor(W / 62))) === 0) s += `<text x="${x(i)}" y="${H - pad.b + 14}" class="ax-lab" text-anchor="${x(i) > W - 24 ? "end" : "middle"}">${MON[+r.month.slice(5) - 1]}${r.month.slice(5) === "01" || i === 0 ? ` ${r.month.slice(2, 4)}` : ""}</text>`;
      const line2 = (c, lab) => `${lab}: ${c.right} of ${c.n} right (${c.pct.toFixed(1)}%)${c.n < MIN ? "" : `, likely ${c.lo.toFixed(0)}–${c.hi.toFixed(0)}%`}`;
      const tipTxt = `<b>${fd(r.month)}</b><br>${line2(r.pre, "Before the match")}<br>${line2(r.brk, "Innings break")}${r.brk.n < MIN ? `<br>only ${r.brk.n} matches: too few to judge` : ""}`;
      [["pre", C2], ["brk", C1]].forEach(([k, col]) => { const c = r[k], few = c.n < MIN;
        s += k === "pre" ? `<rect tabindex="0" x="${x(i) - 2.6}" y="${yy(c.pct) - 2.6}" width="5.2" height="5.2" fill="${few ? "none" : col}" stroke="${col}" data-tip="${esc(tipTxt)}" aria-label="${esc(`${fd(r.month)}, before the match: ${c.pct.toFixed(1)}% of ${c.n}`)}"/>`
          : `<circle tabindex="0" cx="${x(i)}" cy="${yy(c.pct)}" r="${few ? 2.8 : 3}" class="${few ? "ax-hollow" : ""}" fill="${few ? "none" : col}" stroke="${col}" data-tip="${esc(tipTxt)}" aria-label="${esc(`${fd(r.month)}, innings break: ${c.pct.toFixed(1)}% of ${c.n}`)}"/>`; });
    });
    return `<svg viewBox="0 0 ${W} ${H}" class="ax-svg" role="img" aria-label="Accuracy by month, before the match and at the innings break">${s}</svg>`;
  }

  // calibration: what the model said v what happened (report.calibration is for the batting side, all stages)
  function calChart(W) {
    W = Math.min(W, 380); const H = W - 10, pad = { l: 40, r: 14, t: 12, b: 36 }, sz = Math.min(W - pad.l - pad.r, H - pad.t - pad.b);
    const x = (v) => pad.l + v * sz / 100, y = (v) => pad.t + (100 - v) * sz / 100;
    const rows = A.report.calibration || []; const maxN = Math.max(...rows.map((r) => r.matches), 1);
    let s = axisY(W, sz + pad.t + pad.b, pad, 0, 100, 25);
    for (let v = 0; v <= 100; v += 25) s += `<text x="${x(v)}" y="${y(0) + 16}" class="ax-lab" text-anchor="middle">${v}%</text>`;
    s += `<line x1="${x(0)}" y1="${y(0)}" x2="${x(100)}" y2="${y(100)}" class="ax-diag"/><text x="${x(97)}" y="${y(99) - 4}" class="ax-lab" text-anchor="end">perfectly honest</text>`;
    rows.forEach((r) => { const [lo, hi] = wilson(Math.round(r.actual * r.matches / 100), r.matches);
      s += `<g tabindex="0" data-tip="${esc(`<b>Said ${r.predicted.toFixed(0)}%</b> (${r.bucket.replace(/\ufffd/g, "–")})<br>happened ${r.actual.toFixed(1)}% of ${r.matches} matches<br>likely ${lo.toFixed(0)}–${hi.toFixed(0)}%`)}"
        aria-label="${esc(`said ${r.predicted}%, happened ${r.actual}% of ${r.matches}`)}">
        <line x1="${x(r.predicted)}" x2="${x(r.predicted)}" y1="${y(lo)}" y2="${y(hi)}" stroke="${C1}" class="ax-ci"/>
        <circle cx="${x(r.predicted)}" cy="${y(r.actual)}" r="${2.5 + 3 * Math.sqrt(r.matches / maxN)}" fill="${C1}" class="ax-dot"/></g>`; });
    s += `<text x="${x(50)}" y="${H - 2}" class="ax-lab" text-anchor="middle">model said (batting side)</text>`;
    return `<svg viewBox="0 0 ${W} ${H}" class="ax-svg ax-sq" role="img" aria-label="Calibration: predicted against actual win rates">${s}</svg>`;
  }

  // confidence bands: how often the favourite won, by how sure the model was (honesty table)
  function confChart(W) {
    const st = H.stages[S.calStage]; const kind = st.kinds.find((k) => k.name === (S.comp === "All" ? "All" : { IPL: "IPL", T20I: "T20 internationals", ODI: "ODIs" }[S.comp])) || st.kinds[0];
    const Hh = 250, pad = { l: 40, r: 10, t: 12, b: 40 }, n = kind.rows.length, bw = (W - pad.l - pad.r) / n;
    const y = (v) => pad.t + (100 - v) * (Hh - pad.t - pad.b) / 60;  // 40..100
    let s = axisY(W, Hh, pad, 40, 100, 20);
    kind.rows.forEach((r, i) => {
      const x0 = pad.l + i * bw + bw * 0.18, w = bw * 0.64, few = r.matches < MIN, said = r.said, won = r.won;
      const [lo, hi] = wilson(Math.round(won * r.matches / 100), r.matches);
      s += `<g tabindex="0" class="${few ? "ax-few" : ""}" data-tip="${esc(`<b>Model ${r.band} sure</b><br>favourite won ${won.toFixed(1)}% of ${r.matches}<br>it said ${said.toFixed(1)}% on average${few ? "<br>too few to judge" : `<br>likely ${lo.toFixed(0)}–${hi.toFixed(0)}%`}`)}"
        aria-label="${esc(`${r.band}: won ${won}% of ${r.matches}`)}">
        <rect x="${x0}" y="${y(Math.max(40, won))}" width="${w}" height="${y(40) - y(Math.max(40, won))}" class="ax-col"/>
        <line x1="${x0 - 3}" x2="${x0 + w + 3}" y1="${y(said)}" y2="${y(said)}" class="ax-said"/>
        <text x="${x0 + w / 2}" y="${Hh - pad.b + 14}" class="ax-lab" text-anchor="middle">${esc(r.band)}</text>
        <text x="${x0 + w / 2}" y="${Hh - pad.b + 27}" class="ax-lab" text-anchor="middle">${r.matches}</text></g>`;
    });
    return `<svg viewBox="0 0 ${W} ${Hh}" class="ax-svg" role="img" aria-label="Accuracy by confidence band">${s}</svg>
      <p class="ax-note"><span class="ax-k ax-k-col"></span> how often the favourite won · <span class="ax-k ax-k-said"></span> what the model said · numbers under the bars are matches</p>`;
  }

  // versions: each retrain's own test (not like for like) + the T20I model check (same matches)
  function versionChart(W) {
    const v = (A.versions || []).filter((r) => r.accuracy_innings_break);
    const Hh = 200, pad = { l: 40, r: 14, t: 12, b: 30 }, n = v.length;
    const x = (i) => pad.l + (n === 1 ? (W - pad.l - pad.r) / 2 : i * (W - pad.l - pad.r) / (n - 1)), y = (val) => pad.t + (90 - val) * (Hh - pad.t - pad.b) / 30;  // 60..90
    let s = axisY(W, Hh, pad, 60, 90, 10).replace(/(\d+)%<\/text>/g, "$1%</text>");
    s += `<path class="ax-line" stroke="${C1}" d="M${v.map((r, i) => `${x(i)},${y(100 * r.accuracy_innings_break)}`).join("L")}"/>`;
    let lastLab = "";
    v.forEach((r, i) => { const acc = 100 * r.accuracy_innings_break, [lo, hi] = wilson(Math.round(r.accuracy_innings_break * r.test_matches), r.test_matches);
      s += `<g tabindex="0" data-tip="${esc(`<b>${esc(r.label)}</b><br>trained ${fd(r.trained_at)} · data to ${fd(r.data_through)}<br>${acc.toFixed(1)}% at the innings break, ${r.test_matches} test matches<br>likely ${lo.toFixed(0)}–${hi.toFixed(0)}%`)}"
        aria-label="${esc(`${r.label}: ${acc.toFixed(1)}%`)}"><circle cx="${x(i)}" cy="${y(acc)}" r="3" fill="${C1}"/></g>`;
      const lab = fd(r.trained_at).replace(/ 20(\d\d)$/, " ’$1");
      if ((i === 0 || i % Math.ceil(n / Math.max(3, Math.floor(W / 110))) === 0) && lab !== lastLab) lastLab = lab, s += `<text x="${x(i)}" y="${Hh - 10}" class="ax-lab" text-anchor="${x(i) > W - 34 ? "end" : "middle"}">${fd(r.trained_at).replace(/ 20(\d\d)$/, " ’$1")}</text>`; });
    return `<svg viewBox="0 0 ${W} ${Hh}" class="ax-svg" role="img" aria-label="Innings-break accuracy of each model version">${s}</svg>`;
  }
  function t20iCompare() {
    const bc = D.model_compare?.by_competition?.T20I; if (!bc) return "";
    const row = (lab, k) => { const r = bc[k]; if (!r) return ""; const p = r.production, c = r.combined, ch = r.change;
      return `<tr><th scope="row">${lab}</th><td>${p.acc.toFixed(1)}%</td><td><b>${c.acc.toFixed(1)}%</b></td><td>${p.n.toLocaleString()}</td>
        <td>${p.logloss.toFixed(3)} → <b>${c.logloss.toFixed(3)}</b></td><td>${ch.lo < 0 && ch.hi < 0 ? "better in every resample" : ch.lo > 0 ? "worse" : "not clearly different"} · ${esc(ch.seasons_better)} seasons</td></tr>`; };
    return `<div class="ax-tablewrap"><table class="ax-table ax-cmp"><thead><tr><th>T20 internationals</th><th>Previous model</th><th>New model</th><th>Matches</th><th>Log loss (lower is better)</th><th>Verdict</th></tr></thead>
      <tbody>${row("Before the match", "pre_match")}${row("Innings break", "innings_break_shown_nothing_typed")}</tbody></table></div>
      <p class="ax-note">Same matches for both models (walk-forward, ${esc(D.model_compare.seasons)}). The new model has been shown for T20Is since 21 Dec 2026.</p>`;
  }

  // teams / grounds table
  function breakdown() {
    const src = (S.tKind === "teams" ? D.teams : D.venues).filter((r) => r.group === S.tStage).map((r) => ({ name: r.name, ...r[S.tWhich] }));
    const q = S.tQ.toLowerCase(); const all = src.filter((r) => !q || r.name.toLowerCase().includes(q));
    const shown = all.filter((r) => r.n >= S.tMin), hiddenN = all.length - shown.length;
    shown.sort((a, b) => (S.tSort === "n" ? b.n - a.n : S.tSort === "pct" ? b.pct - a.pct : a.name.localeCompare(b.name)));
    const overall = cellOf(src.reduce((s, r) => s + r.right, 0) / (S.tKind === "teams" ? 2 : 1), src.reduce((s, r) => s + r.n, 0) / (S.tKind === "teams" ? 2 : 1));
    const x = (v) => `${Math.max(0, Math.min(100, (v - 30) / 70 * 100))}%`;
    const rows = shown.slice(0, 40).map((r) => `<tr><th scope="row">${esc(r.name)}</th><td class="ax-num">${r.n}</td><td class="ax-num">${r.pct.toFixed(0)}%</td>
      <td><div class="ax-meter" data-tip="${esc(`<b>${esc(r.name)}</b><br>${r.right} of ${r.n} right<br>likely ${r.lo.toFixed(0)}–${r.hi.toFixed(0)}%`)}" tabindex="0" aria-label="${esc(`${r.name}: ${r.pct.toFixed(0)}%, likely ${r.lo.toFixed(0)} to ${r.hi.toFixed(0)}`)}">
        <i class="ax-m-ci" style="left:${x(r.lo)};right:calc(100% - ${x(r.hi)})"></i><i class="ax-m-avg" style="left:${x(overall.pct)}"></i><i class="ax-m-dot" style="left:${x(r.pct)}"></i></div></td>
      <td class="ax-small">${r.lo > overall.pct ? "above usual" : r.hi < overall.pct ? "below usual" : "about usual"}</td></tr>`).join("");
    return `<div class="ax-tablewrap"><table class="ax-table ax-bd"><thead><tr><th>${S.tKind === "teams" ? "Team" : "Ground"}</th><th class="ax-num"><button type="button" data-xsort="n">Matches</button></th>
      <th class="ax-num"><button type="button" data-xsort="pct">Right</button></th><th>30% ─ likely range ─ 100%</th><th></th></tr></thead><tbody>${rows || `<tr><td colspan="5" class="ax-small">No ${S.tKind === "teams" ? "teams" : "grounds"} with ${S.tMin}+ matches.</td></tr>`}</tbody></table></div>
      <p class="ax-note">${S.tStage}, ${S.tWhich === "pre" ? "before the match" : "innings break"}: average ${overall.pct.toFixed(1)}% (the thin line). "Above" or "below usual" only when the whole likely range is off the average.
        ${hiddenN ? `${hiddenN} ${S.tKind === "teams" ? "team" : "ground"}${hiddenN === 1 ? " has" : "s have"} fewer than ${S.tMin} matches, so ${hiddenN === 1 ? "it is" : "they are"} left out.` : ""}${shown.length > 40 ? ` Showing the first 40 of ${shown.length}.` : ""}</p>`;
  }

  // ---------- the three sections
  function backtest() {
    const r = A.report, ch = A.chase, all = r.by_competition["All matches"] || Object.values(r.by_competition)[0];
    const kpi = (lab, acc, n, extra) => { const c = cellOf(Math.round(acc * n), n);
      return `<div class="ax-kpi" tabindex="0" data-tip="${esc(`<b>${lab}</b><br>${(acc * 100).toFixed(1)}% of ${n.toLocaleString()} unseen matches<br>${rangeTxt(c)}`)}"><span class="ax-kpi-v">${(acc * 100).toFixed(1)}%</span><span class="ax-kpi-l">${lab}</span><span class="ax-kpi-s">${nTxt(n)} · ${rangeTxt(c)}${extra ? ` · ${extra}` : ""}</span></div>`; };
    const pre = all.pre_match[r.chosen], brk = all.innings_break[r.chosen], mid = all.mid_innings[r.chosen], chs = ch.overall[ch.chosen];
    const comps = ["All", "IPL", "T20I", "ODI"];
    return `<p class="ax-dataset"><b>Backtest</b> · past matches the model never trained on · tested ${esc(fd(r.test_period.split(" to ")[0]))} to ${esc(fd(r.data_through))}
        · trained on matches before ${esc(fd(r.split.train.label.replace("before ", "")))}, tuned on ${esc(r.split.validation.label)} · model of ${esc(fd(r.trained_at))}</p>
      <div class="ax-kpis">${kpi("Before the match", pre.accuracy, pre.matches)}${kpi("During the 1st innings", mid.accuracy, mid.matches, "every over")}${kpi("Innings break", brk.accuracy, brk.matches)}${kpi("Live chase", chs.accuracy, chs.matches, "every ball")}</div>
      <section class="ax-card"><header><h3>By competition</h3><span class="ax-legend"><span class="ax-leg-i"><i class="ax-sq-k" style="background:${C2}"></i> Before the match</span> <span class="ax-leg-i"><i class="ax-ci-k" style="background:${C1}"></i> Innings break</span> <span>Lines show the likely range</span></span></header>
        <div class="ax-chart" data-chart="comp"></div><p class="ax-note">Where the two ranges overlap, the difference may be luck. IPL before the match is close to a coin toss (the dashed line).</p></section>
        <section class="ax-card"><header><h3>Month by month</h3><div class="ax-chips" role="group" aria-label="Competition">${comps.map((c) => `<button type="button" class="ax-chip${S.comp === c ? " on" : ""}" data-xcomp="${c}">${c}</button>`).join("")}</div></header>
          <div class="ax-chart" data-chart="month"></div><p class="ax-note"><span class="ax-sq-k" style="background:${C2}"></span> before the match · <span class="ax-ci-k" style="background:${C1};margin-left:2px"></span> innings break · ${esc(fd(D.from))} to ${esc(fd(D.to))}.
            Shaded: the innings break's likely range. Hollow: under ${MIN} matches. Bars along the bottom: matches that month.</p></section>
      <div class="ax-two">
        <section class="ax-card"><header><h3>By how sure it was</h3><div class="ax-chips" role="group" aria-label="Stage">${[["pre_match", "Before"], ["innings_break", "Break"]].map(([k, l]) => `<button type="button" class="ax-chip${S.calStage === k ? " on" : ""}" data-xcal="${k}">${l}</button>`).join("")}</div></header>
          <div class="ax-chart" data-chart="conf"></div></section>
        <section class="ax-card"><header><h3>Is the percentage honest?</h3></header><div class="ax-chart" data-chart="cal"></div>
          <p class="ax-note">Dots on the diagonal: when it says 70%, that side wins about 70% of the time. Bigger dot, more matches. All stages, ${r.calibration.reduce((s, c) => s + c.matches, 0).toLocaleString()} match states.</p></section>
      </div>
        <section class="ax-card"><header><h3>Model versions</h3></header><div class="ax-chart" data-chart="ver"></div>
          <p class="ax-note">Innings break, each retrain on its own test period, so these aren't like-for-like.</p>${t20iCompare()}</section>
      <section class="ax-card"><header><h3>Teams and grounds</h3>
          <div class="ax-chips">${["teams", "venues"].map((k) => `<button type="button" class="ax-chip${S.tKind === k ? " on" : ""}" data-xkind="${k}">${k === "teams" ? "Teams" : "Grounds"}</button>`).join("")}
          ${["IPL", "T20I", "ODI"].map((k) => `<button type="button" class="ax-chip${S.tStage === k ? " on" : ""}" data-xtst="${k}">${k}</button>`).join("")}
          ${[["pre", "Before"], ["brk", "Break"]].map(([k, l]) => `<button type="button" class="ax-chip${S.tWhich === k ? " on" : ""}" data-xwhich="${k}">${l}</button>`).join("")}</div></header>
        <div class="ax-tools"><input type="search" id="ax-q" placeholder="Find a ${S.tKind === "teams" ? "team" : "ground"}…" value="${esc(S.tQ)}" aria-label="Search">
          <label class="ax-small">At least <select id="ax-min">${[10, 20, 30, 50].map((v) => `<option ${S.tMin === v ? "selected" : ""}>${v}</option>`).join("")}</select> matches</label></div>
        <div id="ax-bd">${breakdown()}</div></section>`;
  }

  function personal() {
    const s = P.summary; const c = (o) => cellOf(o.right || 0, o.checked || 0);
    const tile = (lab, o) => { const k = c(o); return `<div class="ax-kpi"><span class="ax-kpi-v">${k.n >= MIN ? `${k.pct.toFixed(1)}%` : k.n ? `${o.right}/${o.checked}` : "–"}</span><span class="ax-kpi-l">${lab}</span><span class="ax-kpi-s">${k.n ? `${o.right} of ${o.checked} checked · ${rangeTxt(k)}` : "nothing checked yet"}</span></div>`; };
    const st = (s.tracker?.by_stage || []).map((b) => { const k = c(b); return `<tr><th scope="row">${esc(b.label)}</th><td class="ax-num">${b.checked}</td><td class="ax-num">${k.n >= MIN ? `${k.pct.toFixed(0)}%` : k.n ? `${b.right}/${b.checked}` : "–"}</td><td class="ax-small">${k.n ? rangeTxt(k) : ""}</td></tr>`; }).join("");
    return `<p class="ax-dataset"><b>Your saved predictions</b> · matches you predicted in the app, scored once the result is known · ${s.matches} matches, ${s.saves} saves, ${s.waiting} waiting · results up to ${esc(fd(s.data_through))}</p>
      <div class="ax-kpis">${tile("All checked", s.all)}${tile("First innings", s.first_innings)}${tile("Live chase", s.live_chase)}</div>
      <section class="ax-card"><header><h3>By stage</h3></header><div class="ax-tablewrap"><table class="ax-table"><thead><tr><th>Stage</th><th class="ax-num">Checked</th><th class="ax-num">Right</th><th></th></tr></thead><tbody>${st}</tbody></table></div>
        <p class="ax-note">Counts the latest save of each match, as on History. Under ${MIN} checked matches a percentage would mostly be luck, so it shows the count instead. Not comparable with the backtest: you choose which matches to predict.</p></section>`;
  }

  function prospective() {
    const g = RW.groups || {}, rec = RW.recorded || {};
    const comps = ["All", ...(RW.competitions || [])];
    const rows = comps.flatMap((cmp) => Object.entries(RW.stages || {}).map(([st, lab]) => { const m = g[cmp]?.[st]?.app || { n: 0 };
      return `<tr><th scope="row">${esc(cmp)} · ${esc(lab)}</th><td class="ax-num">${m.n}</td><td class="ax-num">${m.n >= MIN ? `${m.accuracy.toFixed(1)}%` : m.n ? `${m.right}/${m.n}` : "–"}</td>
        <td class="ax-small">${m.n >= MIN ? `likely ${m.lo.toFixed(0)}–${m.hi.toFixed(0)}% · log loss ${m.log_loss.toFixed(3)}` : m.n ? `too few to judge (under ${MIN})` : "no results yet"}</td></tr>`; })).join("");
    return `<p class="ax-dataset"><b>Real-world record</b> · predictions locked before the match ended, scored against the real result · ${rec.genuine || 0} locked${rec.practice ? `, ${rec.practice} practice (not counted)` : ""} · chain check ${RW.chain_ok ? "passed" : "FAILED"}</p>
      <section class="ax-card"><header><h3>Locked predictions</h3></header><div class="ax-tablewrap"><table class="ax-table"><thead><tr><th>Group</th><th class="ax-num">Scored</th><th class="ax-num">Right</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>
        <p class="ax-note">The strictest test: nothing can be changed after locking. It grows slowly, one real match at a time, so expect "too few to judge" for a while.</p></section>`;
  }

  function draw() {
    const box = $("#ax"); if (!box) return;
    const n = { backtest: A.report.test_match_counts?.["All matches"] || A.report.split.test.matches, personal: P.summary?.all?.checked || 0,
      prospective: Object.values(RW.groups?.All || {}).reduce((s, v) => s + (v.app?.n || 0), 0) };
    box.innerHTML = `<div class="ax-head"><div class="seg-tabs ax-src" role="tablist">${[["backtest", "Backtest", "past matches it never saw"], ["personal", "Your predictions", "what you saved"], ["prospective", "Real-world record", "locked before the result"]]
        .filter(([k]) => k === "backtest" || (k === "personal" ? P.summary : RW.groups)).map(([k, l, sub]) => `<button type="button" role="tab" aria-selected="${S.src === k}" class="${S.src === k ? "active" : ""}" data-xsrc="${k}">${l} <small>${n[k].toLocaleString()}</small></button>`).join("")}</div>
      <button type="button" class="chip-btn" data-xold aria-expanded="false">Show the full report</button></div>
      ${S.src === "backtest" ? backtest() : S.src === "personal" ? personal() : prospective()}`;
    fillCharts();
  }

  const CHARTS = { comp: compChart, month: monthChart, conf: confChart, cal: calChart, ver: versionChart };
  function fillCharts() {
    document.querySelectorAll("#ax [data-chart]").forEach((el) => { const w = Math.max(260, Math.round(el.clientWidth)); el.innerHTML = CHARTS[el.dataset.chart](w); });
  }
  let rt = 0; addEventListener("resize", () => { clearTimeout(rt); rt = setTimeout(() => { if ($("#ax")) fillCharts(); }, 150); });

  // Batch 18D: built once, then kept current. web/app.js sends "crease:data-changed" after a save, a result entered or
  // corrected, a delete, practice marks, restores, model checks and retrains; only the figures that change are read
  // again (now if Accuracy is open, else when you come back), and coming back always re-reads your saved predictions
  // and the real-world record (results arrive on their own). Tabs and filters stay; no polling; an answer that arrives
  // after a newer one is dropped.
  const URLS = { A: "/api/accuracy", H: "/api/honesty", D: "/api/accuracy-breakdown", P: "/api/history", RW: "/api/real-world" };
  const KINDS = { backtest: ["A", "H", "D"], history: ["P"], realworld: ["RW"] };
  const dirty = new Set(); const gen = {};
  const get = (u) => (window.__creaseGet ? window.__creaseGet(u) : fetch(u, { cache: "no-store" }).then((r) => (r.ok ? r.json() : Promise.reject(new Error(r.status)))));
  const data = { A: {}, H: {}, D: {}, P: {}, RW: {} };
  async function load(keys) {
    keys.forEach((k) => dirty.delete(k));
    const mine = Object.fromEntries(keys.map((k) => [k, (gen[k] = (gen[k] || 0) + 1)]));
    const got = await Promise.allSettled(keys.map((k) => get(URLS[k])));
    let fresh = false;
    got.forEach((g, i) => { const k = keys[i]; if (gen[k] !== mine[k]) return;  // a newer read is on its way
      if (g.status === "fulfilled") { data[k] = g.value; fresh = true; } else if (!data[k] || !Object.keys(data[k]).length) data[k] = {}; });
    ({ A, H, D, P, RW } = data);
    return fresh;
  }
  let loading = false;
  async function mount() {
    const body = $("#acc-body"); if (!body || loading) return;
    if ($("#ax")) {  // already built: refresh what may have changed, keep the tabs and filters
      const keys = ["P", "RW", ...dirty].filter((k, i, a) => a.indexOf(k) === i);
      if (await load(keys) && $("#ax")) { const y = scrollY; draw(); scrollTo(0, y); }
      return;
    }
    loading = true;
    await load(Object.keys(URLS));
    loading = false;
    if (!A.report || !H.stages || !D.monthly) return;  // no dashboard: the full report stays as it is
    const ax = document.createElement("div"); ax.id = "ax"; body.before(ax); body.hidden = true; draw();
  }
  document.addEventListener("crease:data-changed", async (e) => {
    const keys = (e.detail?.kinds || []).flatMap((k) => KINDS[k] || []);
    keys.forEach((k) => dirty.add(k));
    if (location.hash !== "#accuracy" || !$("#ax") || loading || !keys.length) return;  // read when you come back
    if (await load([...dirty]) && $("#ax")) { const y = scrollY; draw(); scrollTo(0, y); }
  });
  const onAccuracy = () => { if (location.hash === "#accuracy") mount(); };

  document.addEventListener("click", (e) => {
    const t = e.target.closest("#ax [data-xsrc],#ax [data-xcomp],#ax [data-xcal],#ax [data-xkind],#ax [data-xtst],#ax [data-xsort],#ax [data-xwhich],#ax [data-xold]"); if (!t) return;
    const d = t.dataset;
    if (d.xold !== undefined) { const body = $("#acc-body"); body.hidden = !body.hidden; t.textContent = body.hidden ? "Show the full report" : "Hide the full report"; t.setAttribute("aria-expanded", String(!body.hidden)); return; }
    if (d.xsrc) S.src = d.xsrc; else if (d.xcomp) S.comp = d.xcomp; else if (d.xcal) S.calStage = d.xcal;
    else if (d.xkind) S.tKind = d.xkind; else if (d.xtst) S.tStage = d.xtst; else if (d.xwhich) S.tWhich = d.xwhich; else if (d.xsort) S.tSort = d.xsort;
    const y = scrollY; draw(); scrollTo(0, y);
  });
  document.addEventListener("input", (e) => { if (e.target.id === "ax-q") { S.tQ = e.target.value; $("#ax-bd").innerHTML = breakdown(); } });
  document.addEventListener("change", (e) => { if (e.target.id === "ax-min") { S.tMin = +e.target.value; $("#ax-bd").innerHTML = breakdown(); } });
  addEventListener("hashchange", onAccuracy); onAccuracy();

})();
