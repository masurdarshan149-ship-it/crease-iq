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
  const S = { src: "backtest", comp: "All", mWhich: "brk", calStage: "innings_break", tStage: "IPL", tWhich: "brk", tKind: "teams", tMin: MIN, tQ: "", tSort: "n" };
  let A, H, D, P, RW;

  function wilson(r, n) { if (!n) return [0, 100]; const p = r / n, z = 1.96, d = 1 + z * z / n, m = (p + z * z / (2 * n)) / d, h = z * Math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d; return [100 * (m - h), 100 * (m + h)]; }
  const pctTxt = (c) => (c && c.n >= MIN && c.pct != null ? `${c.pct.toFixed(1)}%` : "–");
  const nTxt = (n) => `${Number(n || 0).toLocaleString()} match${n === 1 ? "" : "es"}`;
  const rangeTxt = (c) => (c && c.n >= MIN ? `likely ${c.lo.toFixed(0)}–${c.hi.toFixed(0)}%` : `too few to judge (under ${MIN})`);
  const cellOf = (right, n) => { const [lo, hi] = wilson(right, n); return { right, n, pct: n ? 100 * right / n : null, lo, hi }; };

  // ---------- tooltip (mouse, touch and keyboard)
  const tip = document.createElement("div"); tip.className = "ax-tip"; tip.hidden = true; document.body.append(tip);
  // the server's % has one decimal; rounding that again could be one too high (26 of 34 = 76.47 → 76.5 → 77), so a % that comes with its count is worked out from the count
  const exact = (o) => { if (o && typeof o === "object") {
    if (o.n > 0 && typeof o.right === "number" && typeof o.pct === "number" && Math.abs(o.pct - 100 * o.right / o.n) < 0.06) o.pct = 100 * o.right / o.n;
    if (o.band && o.matches > 0 && typeof o.won === "number") o.won = 100 * Math.round(o.won * o.matches / 100) / o.matches;
    Object.values(o).forEach(exact); } return o; };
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

  // the competitions in plain words
  const PLAIN = { "T20I – full members": "T20I, top teams", "T20I – with associates": "T20I, smaller teams", "ODI – full members": "ODI, top teams", "ODI – with associates": "ODI, smaller teams" };
  const plain = (n) => PLAIN[n.replace("·", "–")] || PLAIN[n] || n;
  // competition bars (28 Dec 2026): thick bars before the match and at the innings break, a mark where a coin toss would
  // be, what the first innings adds, and the likely range in its own column
  function compChart(W) {
    const rows = Object.entries(A.ranges?.groups || {}).map(([name, v]) => ({ name: plain(name.replace(/\u2013|\ufffd/g, "–")), pre: v.pre_match, brk: v.innings_break, n: v.matches }));
    const wide = W >= 720, R = W < 330 ? 58 : 76, x0 = wide ? 190 : 0, w = W - x0 - R, bh = 24, rowH = wide ? 72 : 92, top = 4, H = top + rows.length * rowH - 12;
    const x = (v) => x0 + w * v / 100;
    let s = "";
    rows.forEach((r, i) => {
      const y0 = top + i * rowH, yb = y0 + (wide ? 0 : 22);
      s += wide ? `<text x="0" y="${y0 + 21}" class="ax-name big">${esc(r.name)}</text><text x="0" y="${y0 + 40}" class="ax-lab">${nTxt(r.n)}</text>`
        : `<text x="0" y="${y0 + 13}" class="ax-name big">${esc(r.name)}</text><text x="${W}" y="${y0 + 13}" class="ax-lab" text-anchor="end">${nTxt(r.n)}</text>`;
      [[r.pre, C2, "Before the match"], [r.brk, C1, "Innings break"]].forEach(([c, col, lab], k) => {
        if (!c || c.pct == null) return; const y = yb + k * (bh + 4), few = c.n < MIN; const gain = k && r.pre?.pct != null ? Math.round(c.pct) - Math.round(r.pre.pct) : 0;
        const tipTxt = `<b>${esc(r.name)} · ${lab}</b><br>${few ? `${c.right} of ${c.n} right: too few to judge` : `${c.pct.toFixed(1)}% right (${c.right} of ${c.n})<br>likely between ${c.lo.toFixed(0)}% and ${c.hi.toFixed(0)}%`}`;
        s += `<g tabindex="0" data-tip="${esc(tipTxt)}" aria-label="${esc(`${r.name}, ${lab}: ${c.pct.toFixed(1)}% of ${c.n}`)}" class="${few ? "ax-few" : ""}">
          <rect x="${x0}" y="${y}" width="${w}" height="${bh}" rx="6" class="ax-track"/><rect x="${x0}" y="${y}" width="${(x(c.pct) - x0).toFixed(1)}" height="${bh}" rx="6" fill="${col}"/>
          <text x="${x0 + 10}" y="${y + 17}" class="ax-in">${c.pct.toFixed(0)}%</text>${gain > 0 && w * (100 - c.pct) / 100 > 38 ? `<text x="${(c.pct < 50 && x(c.pct) + 38 > x(50) ? x(50) + 6 : x(c.pct) + 7).toFixed(1)}" y="${y + 16.5}" class="ax-val">+${gain}</text>` : ""}
          <text x="${W}" y="${y + 16.5}" class="ax-lab" text-anchor="end">${few ? "too few" : `${c.lo.toFixed(0)}–${c.hi.toFixed(0)}%`}</text></g>`;
      });
      s += `<line x1="${x(50)}" x2="${x(50)}" y1="${yb - 3}" y2="${yb + bh * 2 + 7}" class="ax-toss"/>`;
    });
    return `<svg viewBox="0 0 ${W} ${H}" class="ax-svg" role="img" aria-label="Accuracy by competition, before the match and at the innings break">${s}</svg>`;
  }

  // month by month as a calendar (28 Dec 2026): each month's own number in its box, stronger colour = better; a button switches
  // between the innings break and before the match. Months under MIN matches are pale with a dashed edge
  function monthChart(W) {
    const rows = D.monthly.filter((m) => m.group === S.comp).map((r) => ({ month: r.month, c: r[S.mWhich], pre: r.pre, brk: r.brk })); if (!rows.length) return "";
    const years = [...new Set(rows.map((r) => r.month.slice(0, 4)))]; const wide = W >= 560; const L = wide ? 92 : 0; const cw = (W - L) / 12; const ch = wide ? 56 : 46;
    const rowH = ch + (wide ? 8 : 30), top = wide ? 22 : 0; const sum = (rs) => cellOf(rs.reduce((s, r) => s + r.c.right, 0), rs.reduce((s, r) => s + r.c.n, 0));
    let s = wide ? MON.map((m, i) => `<text x="${(L + (i + 0.5) * cw).toFixed(1)}" y="13" class="ax-lab" text-anchor="middle">${m}</text>`).join("") : "";
    years.forEach((yr, j) => {
      const y = top + j * rowH + (wide ? 0 : 18); const all = sum(rows.filter((r) => r.month.startsWith(yr)));
      s += wide ? `<text x="0" y="${y + 24}" class="ax-name big">${yr}</text><text x="0" y="${y + 43}" class="ax-lab">${all.pct.toFixed(0)}% right</text>`
        : `<text x="0" y="${y - 6}" class="ax-name big">${yr}</text><text x="${W}" y="${y - 6}" class="ax-lab" text-anchor="end">${all.pct.toFixed(0)}% right · ${nTxt(all.n)}</text>`;
      MON.forEach((m, i) => {
        const r = rows.find((q) => q.month === `${yr}-${String(i + 1).padStart(2, "0")}`); const x = L + i * cw;
        const box = (cls, st = "") => `<rect x="${(x + 1.5).toFixed(1)}" y="${y + 0.5}" width="${(cw - 3).toFixed(1)}" height="${ch - 1}" rx="${wide ? 9 : 6}" class="${cls}" style="${st}"/>`;
        const mid = (x + cw / 2).toFixed(1); const letter = wide ? "" : `<text x="${mid}" y="${y + 12}" class="ax-mon" text-anchor="middle">${m[0]}</text>`;
        if (!r || !r.c.n) { s += box("ax-cell none") + letter.replace("ax-mon", "ax-mon off"); return; }
        const c = r.c, few = c.n < MIN; const k = Math.max(0, Math.min(1, (c.pct - 50) / 42)); const mix = Math.round(14 + 80 * k);
        const line2 = (q, lab) => `${lab}: ${q.right} of ${q.n} right (${q.pct.toFixed(1)}%)${q.n < MIN ? "" : `, likely ${q.lo.toFixed(0)}–${q.hi.toFixed(0)}%`}`;
        const tipTxt = `<b>${fd(r.month)}</b><br>${line2(r.pre, "Before the match")}<br>${line2(r.brk, "Innings break")}${few ? `<br>only ${c.n} matches: too few to judge` : ""}`;
        s += `<g tabindex="0" data-tip="${esc(tipTxt)}" aria-label="${esc(`${fd(r.month)}: ${c.pct.toFixed(0)}% of ${c.n}`)}">${box(`ax-cell${few ? " few" : ""}`, `--m:${few ? Math.round(mix / 3) : mix}%`)}${letter}
          <text x="${mid}" y="${y + (wide ? 28 : 28)}" class="ax-pc" text-anchor="middle" style="font-size:${wide ? 19 : Math.min(15, cw * (c.pct >= 99.5 ? 0.46 : 0.56)).toFixed(1)}px">${c.pct.toFixed(0)}</text>
          <text x="${mid}" y="${y + (wide ? 45 : 41)}" class="ax-ct" text-anchor="middle">${c.n}</text></g>`;
      });
    });
    const H = top + years.length * rowH - (wide ? 6 : 8);
    const big = rows.filter((r) => r.c.n >= MIN); const all = sum(rows); const by = (f) => big.reduce((a, r) => (f(r.c.pct, a.c.pct) ? r : a));
    const say = big.length > 2 ? `<p class="ax-say">Average <b>${all.pct.toFixed(0)}%</b> · best <b>${fd(by((p, q) => p > q).month)}, ${by((p, q) => p > q).c.pct.toFixed(0)}%</b> · worst <b>${fd(by((p, q) => p < q).month)}, ${by((p, q) => p < q).c.pct.toFixed(0)}%</b></p>` : `<p class="ax-say">Average <b>${all.pct.toFixed(0)}%</b> of ${nTxt(all.n)}</p>`;
    return `${say}<svg viewBox="0 0 ${W} ${H}" class="ax-svg" role="img" aria-label="Accuracy by month, ${S.mWhich === "pre" ? "before the match" : "at the innings break"}">${s}</svg>`;
  }

  // can you trust the %: what the model said against how often that side really won (28 Dec 2026: one chart in place of
  // two that answered the same question)
  function confChart(W) {
    const st = H.stages[S.calStage]; const kind = st.kinds.find((k) => k.name === (S.comp === "All" ? "All" : { IPL: "IPL", T20I: "T20 internationals", ODI: "ODIs" }[S.comp])) || st.kinds[0];
    const wide = W >= 560, x0 = wide ? 96 : 66, R = wide ? 100 : 0, w = W - x0 - R, bh = 32, rowH = 50, top = 24; const x = (v) => x0 + w * v / 100;
    let s = `<text x="${x0 - 12}" y="12" class="ax-lab" text-anchor="end">Said</text><text x="${x0}" y="12" class="ax-lab">How often that side really won</text>${wide ? `<text x="${W}" y="12" class="ax-lab" text-anchor="end">Matches</text>` : ""}`;
    kind.rows.forEach((r, i) => {
      const y = top + i * rowH, few = r.matches < MIN; const said = Math.round(r.said), won = Math.round(r.won), d = won - said; const [lo, hi] = wilson(Math.round(r.won * r.matches / 100), r.matches);
      s += `<g tabindex="0" class="${few ? "ax-few" : ""}" data-tip="${esc(`<b>Model ${r.band} sure</b><br>it said ${r.said.toFixed(1)}% on average<br>that side won ${r.won.toFixed(1)}% of ${r.matches}${few ? "<br>too few to judge" : `<br>likely ${lo.toFixed(0)}–${hi.toFixed(0)}%`}`)}"
        aria-label="${esc(`Said ${said}%, won ${won}% of ${r.matches}`)}"><text x="${x0 - 12}" y="${y + 24}" class="ax-big" text-anchor="end">${said}%</text>
        <rect x="${x0}" y="${y}" width="${w}" height="${bh}" rx="7" class="ax-track"/><rect x="${x0}" y="${y}" width="${Math.max(6, x(won) - x0).toFixed(1)}" height="${bh}" rx="7" class="ax-won"/>
        <text x="${x0 + 11}" y="${y + 21.5}" class="ax-in on">${won}%</text>${won >= 45 ? `<text x="${(x(won) - (d >= 0 && d * w / 100 < 60 ? d * w / 100 + 8 : 10)).toFixed(1)}" y="${y + 21}" class="ax-in on sm" text-anchor="end">${few ? "too few" : d === 0 ? "same" : `${Math.abs(d)} ${d > 0 ? "more" : "less"}`}</text>` : ""}
        <line x1="${x(said).toFixed(1)}" x2="${x(said).toFixed(1)}" y1="${y - 5}" y2="${y + bh + 5}" class="ax-said"/>${wide ? `<text x="${W}" y="${y + 21}" class="ax-lab" text-anchor="end">${r.matches}</text>` : ""}</g>`;
    });
    return `<svg viewBox="0 0 ${W} ${top + kind.rows.length * rowH - 8}" class="ax-svg" role="img" aria-label="What the model said against how often that side won">${s}</svg>`;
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
      <section class="ax-card"><header><h3>How often it is right</h3><span class="ax-legend"><span class="ax-leg-i"><i class="ax-sq-k" style="background:${C2}"></i> Before the match</span> <span class="ax-leg-i"><i class="ax-sq-k" style="background:${C1}"></i> Innings break</span> <span class="ax-leg-i"><i class="ax-toss-k"></i> coin toss</span></span></header>
        <div class="ax-chart" data-chart="comp"></div><p class="ax-note">Longer bar = right more often. "+20" is what knowing the first innings adds. On the right: where the true figure probably lies; where two of those overlap, the difference may be luck.</p></section>
        <section class="ax-card"><header><h3>Month by month</h3><div class="ax-chips" role="group" aria-label="Stage">${[["brk", "Innings break"], ["pre", "Before the match"]].map(([k, l]) => `<button type="button" class="ax-chip${S.mWhich === k ? " on" : ""}" data-xmonth="${k}">${l}</button>`).join("")}</div>
          <div class="ax-chips" role="group" aria-label="Competition">${comps.map((c) => `<button type="button" class="ax-chip${S.comp === c ? " on" : ""}" data-xcomp="${c}">${c}</button>`).join("")}</div></header>
          <div class="ax-chart" data-chart="month"></div><p class="ax-note">Big number: % right that month. Small number: matches. Stronger colour = better; pale with a dashed edge = under ${MIN} matches. Tap a month for both stages.</p></section>
        <section class="ax-card"><header><h3>Can you trust the %?</h3><div class="ax-chips" role="group" aria-label="Stage">${[["pre_match", "Before the match"], ["innings_break", "Innings break"]].map(([k, l]) => `<button type="button" class="ax-chip${S.calStage === k ? " on" : ""}" data-xcal="${k}">${l}</button>`).join("")}</div></header>
          <div class="ax-chart" data-chart="conf"></div><p class="ax-note"><span class="ax-k ax-k-said"></span> what the model said. The bar reaching the line means its % can be taken at face value.${S.comp === "All" ? "" : ` ${esc(S.comp)} only.`}</p></section>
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
      <div class="ax-kpis">${tile("All checked", s.all)}${tile("First innings", s.first_innings)}${s.live_chase?.checked ? tile("Live chase only", s.live_chase) : ""}</div>
      <section class="ax-card"><header><h3>By stage</h3></header><div class="ax-tablewrap"><table class="ax-table"><thead><tr><th>Stage</th><th class="ax-num">Checked</th><th class="ax-num">Right</th><th></th></tr></thead><tbody>${st}</tbody></table></div>
        <p class="ax-note">Counts each match once, by its innings-break save, as on History. Under ${MIN} checked matches a percentage would mostly be luck, so it shows the count instead. Not comparable with the backtest: you choose which matches to predict.</p></section>`;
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

  const CHARTS = { comp: compChart, month: monthChart, conf: confChart, ver: versionChart };
  // every chart is drawn for the room it has, and again whenever that changes: another window size, a folded card
  // opened, or the page coming into view (Accuracy clicked while the app was still starting: the charts had no width
  // yet, were drawn tiny and then stretched over the whole screen)
  function drawChart(el) {
    const w = Math.round(el.clientWidth); if (!w || +el.dataset.w === w) return;
    el.dataset.w = w; el.innerHTML = CHARTS[el.dataset.chart](Math.max(260, w));
  }
  const room = new ResizeObserver((seen) => seen.forEach((r) => drawChart(r.target)));
  function fillCharts() {
    room.disconnect();
    document.querySelectorAll("#ax [data-chart]").forEach((el) => { drawChart(el); room.observe(el); });
  }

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
      if (g.status === "fulfilled") { data[k] = "AHD".includes(k) ? exact(g.value) : g.value; fresh = true; } else if (!data[k] || !Object.keys(data[k]).length) data[k] = {}; });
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
    const t = e.target.closest("#ax [data-xsrc],#ax [data-xcomp],#ax [data-xmonth],#ax [data-xcal],#ax [data-xkind],#ax [data-xtst],#ax [data-xsort],#ax [data-xwhich],#ax [data-xold]"); if (!t) return;
    const d = t.dataset;
    if (d.xold !== undefined) { const body = $("#acc-body"); body.hidden = !body.hidden; t.textContent = body.hidden ? "Show the full report" : "Hide the full report"; t.setAttribute("aria-expanded", String(!body.hidden)); return; }
    if (d.xsrc) S.src = d.xsrc; else if (d.xcomp) S.comp = d.xcomp; else if (d.xmonth) S.mWhich = d.xmonth; else if (d.xcal) S.calStage = d.xcal;
    else if (d.xkind) S.tKind = d.xkind; else if (d.xtst) S.tStage = d.xtst; else if (d.xwhich) S.tWhich = d.xwhich; else if (d.xsort) S.tSort = d.xsort;
    const y = scrollY; draw(); scrollTo(0, y);
  });
  document.addEventListener("input", (e) => { if (e.target.id === "ax-q") { S.tQ = e.target.value; $("#ax-bd").innerHTML = breakdown(); } });
  document.addEventListener("change", (e) => { if (e.target.id === "ax-min") { S.tMin = +e.target.value; $("#ax-bd").innerHTML = breakdown(); } });
  addEventListener("hashchange", onAccuracy); onAccuracy();

})();
