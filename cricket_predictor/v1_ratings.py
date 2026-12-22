"""Opposition-adjusted player ratings ("V1", Batch 7, 20 Dec 2026): inputs for the trial (challenger) win model.

Like player_ratings.py (same 1-year fade, same best-7-batters / 5-bowlers XI summary), but each ball is judged against
what was expected against that opponent: a batter's runs and dismissals against the bowler's own rating, a bowler's
runs and wickets against the batter's. How much opponent quality matters (beta), each experience band's starting
point and how strongly each player is pulled toward it (k) are learned each new year from the 4 years before it
(empirical Bayes), so nothing is a hand-set multiplier. Carried over from experiments/batch7 (variant V1) unchanged:
build() reproduces that experiment's numbers.

build() reads every men's T20 / ODI match in date order and writes:
  data/ml/v1_ratings.csv.gz       each match's V1 inputs just before it started (training the challenger)
  data/ml/v1_ratings_state.json   every player's latest totals and the latest learned settings (the app)
Inputs: v1_b_sr, v1_b_bpd, v1_b_ec, v1_b_wk (batting first), v1_c_* (chasing), as player_ratings' prb_* / prc_*.
"""

from __future__ import annotations

import json
import math
import re
import zipfile
from datetime import date
from pathlib import Path
from typing import Any

from . import player_ratings as PR
from .once import locked_cache

ROOT = Path(__file__).resolve().parents[1]
ML_DIR = ROOT / "data" / "ml"
MATCHES_PATH = ML_DIR / "v1_ratings.csv.gz"
STATE_PATH = ML_DIR / "v1_ratings_state.json"
HALF_LIFE, PULL = PR.HALF_LIFE, PR.PULL
WINDOW = 4                       # years of earlier matches each year's settings are learned from
BANDS = (0, 30, 150, 600, 2000)  # career balls (faced for batting, bowled for bowling): experience bands
K_RANGE = (5.0, 5000.0)
NB, BIN_W = 41, 0.05             # log opponent-quality bins from -1 to +1, for learning beta
INTL = {"T20I", "ODI"}
QS = ("sr", "bpd", "ec", "wk")
# a player's 10 totals per competition: runs, balls faced, outs, conceded, balls bowled, wickets, then what was expected
# against the opponents faced: runs, outs (batting), conceded, wickets (bowling)
SPEC = {"sr": (0, 1, 0), "out": (2, 1, 1), "ec": (3, 4, 2), "wk": (5, 4, 3)}  # actual, exposure, offset of expected
EXP = 6
COLUMNS = [f"v1_{s}_{q}" for s in "bc" for q in QS]
START_COLUMNS = [c + "_start" for c in COLUMNS]
MONOTONE = {f"v1_{s}_{q}": {"sr": 1, "bpd": 1, "ec": -1, "wk": 1}[q] * (1 if s == "b" else -1) for s in "bc" for q in QS}


def comp_of(info: dict, fam: str) -> str:
    if fam == "odi":
        return "ODI"
    if info.get("team_type") == "international":
        return "T20I"
    name = str((info.get("event") or {}).get("name") or "Other T20")
    name = re.sub(r"\s+", " ", re.sub(r"\b(19|20)\d\d(/\d\d)?\b", "", name)).strip(" -")
    return name or "Other T20"


def _decay(vals: list[float], last: int, day: int) -> list[float]:
    f = 0.5 ** ((day - last) / HALF_LIFE)
    return [v * f for v in vals]


def band_of(balls: float) -> int:
    return sum(balls >= b for b in BANDS[1:])


def prior_of(fam: str) -> dict[str, float]:
    pr = PR.PRIOR[fam]
    return {"sr": pr["sr"], "out": 1 / pr["bpd"], "ec": pr["ec"], "wk": pr["wk"]}


def _lbin(x: float) -> int:
    return min(NB - 1, max(0, int(round((math.log(max(x, 1e-6)) + 1.0) / BIN_W))))


# --------------------------------------------------------------------------- learning (each new year, earlier years only)
def learn(year: int, glob: dict, buckets: dict, yearly: dict, bins: dict, career: dict) -> dict:
    yrs = range(year - WINDOW, year)
    mu: dict = {}
    var: dict = {}
    for fam in ("t20", "odi"):
        g = [0.0] * 8
        for y in yrs:
            for i, v in enumerate(glob[fam].get(y, [0.0] * 8)):
                g[i] += v
        if g[2] > 1000 and g[5] > 1000:
            m = {"sr": g[0] / g[2], "out": g[6] / g[2], "ec": g[3] / g[5], "wk": g[7] / g[5]}
            v = {"sr": max(1e-3, g[1] / g[2] - m["sr"] ** 2), "ec": max(1e-3, g[4] / g[5] - m["ec"] ** 2)}
        else:
            m = prior_of(fam)
            v = {"sr": 2.0 * m["sr"], "ec": 2.0 * m["ec"]}
        v["out"], v["wk"] = m["out"] * (1 - m["out"]), m["wk"] * (1 - m["wk"])
        mu[fam], var[fam] = m, v
    beta: dict = {}  # how much opponent quality moves the outcome (weighted log-log slope); 0 until there is evidence
    for q in SPEC:
        cells = [[0.0, 0.0, 0.0] for _ in range(NB)]
        for y in yrs:
            for i, c in enumerate(bins.get(y, {}).get(q, [])):
                for j in range(3):
                    cells[i][j] += c[j]
        pts = [((i * BIN_W - 1.0), math.log(c[0] / c[1]), c[2]) for i, c in enumerate(cells) if c[0] > 0 and c[1] > 0 and c[2] >= 50]
        W = sum(p[2] for p in pts)
        beta[q] = 0.0
        if len(pts) >= 5 and W > 5000:
            mx = sum(p[0] * p[2] for p in pts) / W
            my = sum(p[1] * p[2] for p in pts) / W
            sxx = sum(p[2] * (p[0] - mx) ** 2 for p in pts)
            sxy = sum(p[2] * (p[0] - mx) * (p[1] - my) for p in pts)
            beta[q] = min(2.0, max(0.0, sxy / sxx)) if sxx > 0 else 0.0
    ratio: dict = {}  # experience-band starting points, against the plain average ("raw") and the opposition expectation
    for ver, col in (("raw", 1), ("v1", 2)):
        cell: dict = {}
        for fam in ("t20", "odi"):
            for y in yrs:
                for q, by in buckets[fam].get(y, {}).items():
                    for band, c in by.items():
                        t = cell.setdefault((q, band), [0.0, 0.0, 0.0])
                        t[0] += c[0]
                        t[1] += c[col]
                        t[2] += c[3]
        ratio[ver] = {f"{q}|{b}": (cell[(q, b)][0] / cell[(q, b)][1] if (q, b) in cell and cell[(q, b)][2] >= 300 and cell[(q, b)][1] > 0 else 1.0)
                      for q in SPEC for b in range(len(BANDS))}
    k: dict = {}  # pooling strength per version, format and quantity (method of moments)
    for ver in ("raw", "v1"):
        for fam in ("t20", "odi"):
            agg: dict[str, list[float]] = {}
            for y in yrs:
                for pid, comps in yearly[fam].get(y, {}).items():
                    t = agg.setdefault(pid, [0.0] * 8)
                    for r in comps.values():
                        for qi, (q, (ai, xi, off)) in enumerate(SPEC.items()):
                            t[qi * 2] += r[xi]
                            e = r[EXP + off]
                            t[qi * 2 + 1] += r[ai] * (r[xi] * mu[fam][q] / e) if ver == "v1" and e > 0 else r[ai]
            for qi, q in enumerate(SPEC):
                n_s = n2 = qsum = 0.0
                players = 0
                for pid, t in agg.items():
                    n = t[qi * 2]
                    if n < 6:
                        continue
                    c = career[fam].get(pid, [0.0, 0.0])
                    pri = mu[fam][q] * ratio[ver][f"{q}|{band_of(c[0 if q in ('sr', 'out') else 1])}"]
                    qsum += n * (t[qi * 2 + 1] / n - pri) ** 2
                    n_s += n
                    n2 += n * n
                    players += 1
                if players < 30 or n_s <= 0:
                    kk = float(PULL)
                else:
                    tau2 = (qsum - (players - len(BANDS)) * var[fam][q]) / (n_s - n2 / n_s)
                    kk = var[fam][q] / tau2 if tau2 > 0 else K_RANGE[1]
                k.setdefault(ver, {}).setdefault(fam, {})[q] = min(K_RANGE[1], max(K_RANGE[0], kk))
    return {"year": year, "mu": mu, "beta": beta, "ratio": ratio, "k": k}


def posterior(recs: dict, fam: str, career: list[float], params: dict, ver: str = "v1") -> dict[str, float]:
    """A player's rating: (opposition-adjusted record + k * starting point) / (balls + k), per quantity."""
    mu = (params.get("mu") or {}).get(fam) or prior_of(fam)
    ratio = (params.get("ratio") or {}).get(ver, {})
    kk = (params.get("k") or {}).get(ver, {}).get(fam, {})
    outp = {}
    for q, (ai, xi, off) in SPEC.items():
        n = x = 0.0
        for r in recs.values():
            n += r[xi]
            if ver == "raw":
                x += r[ai]
                continue
            e = r[EXP + off]
            x += r[ai] * (r[xi] * mu[q] / e) if e > 0 else r[ai]
        pri = mu[q] * ratio.get(f"{q}|{band_of(career[0 if q in ('sr', 'out') else 1])}", 1.0)
        k = kk.get(q, PULL)
        outp[q] = (x + k * pri) / (n + k)
    return outp


def side(ids: list[str | None], fam: str, snap: dict, career: dict, params: dict) -> tuple[float, float, float, float]:
    """(sr, log bpd, ec, wk) for one XI: best 7 batters by scoring rate x staying in, the 5 who bowl most."""
    ids = list(ids)[:12]
    mu = (params.get("mu") or {}).get(fam) or prior_of(fam)
    ratio = (params.get("ratio") or {}).get("v1", {})
    players = []
    for p in ids:
        recs = snap.get(p) or {} if p else {}
        post = posterior(recs, fam, career.get(p, [0.0, 0.0]) if p else [0.0, 0.0], params)
        players.append({"sr": post["sr"], "bpd": 1 / max(post["out"], 1e-4), "ec": post["ec"], "wk": post["wk"],
                        "bowled": sum(r[4] for r in recs.values())})
    pq = {q: mu[q] * ratio.get(f"{q}|0", 1.0) for q in SPEC}
    pad = {"sr": pq["sr"], "bpd": 1 / max(pq["out"], 1e-4), "ec": pq["ec"], "wk": pq["wk"], "bowled": 0.0}
    players = players + [pad] * max(0, 11 - len(players))
    bats = sorted(players, key=lambda p: p["sr"] * p["bpd"], reverse=True)[:7]
    bowls = sorted(players, key=lambda p: p["bowled"], reverse=True)[:5]
    return (round(sum(p["sr"] for p in bats) / 7, 5), round(math.log(sum(p["bpd"] for p in bats) / 7), 5),
            round(sum(p["ec"] for p in bowls) / 5, 5), round(sum(p["wk"] for p in bowls) / 5, 5))


# --------------------------------------------------------------------------- build (data update)
def build(log=print, archives: list[Path] | None = None, matches_path: Path | None = None, state_path: Path | None = None) -> int:
    """Rate every player before every match; write the per-match file and the latest state. Returns matches rated."""
    matches_path, state_path = matches_path or MATCHES_PATH, state_path or STATE_PATH
    found: dict[str, tuple[str, str, Path, str]] = {}
    for arc in archives if archives is not None else PR.ARCHIVES:
        if not arc.exists():
            continue
        with zipfile.ZipFile(arc) as zf:
            for name in zf.namelist():
                if not name.endswith(".json"):
                    continue
                info = json.loads(zf.read(name)).get("info", {})
                mt = str(info.get("match_type", "")).upper()
                if info.get("gender") != "male" or mt not in {"T20", "IT20", "ODI"} or info.get("balls_per_over", 6) != 6:
                    continue
                found[name.split("/")[-1].removesuffix(".json")] = ((info.get("dates") or ["0000-00-00"])[0], "odi" if mt == "ODI" else "t20", arc, name)
        log(f"LOG V1 ratings: {arc.name} read ({len(found):,} matches so far)")
    order = sorted(found.items(), key=lambda kv: (kv[1][0], kv[0]))
    state: dict = {"t20": {}, "odi": {}}     # pid -> comp -> [10 totals, day]
    career: dict = {"t20": {}, "odi": {}}    # pid -> [balls faced, balls bowled] (all career, no fade)
    yearly: dict = {"t20": {}, "odi": {}}    # year -> pid -> comp -> 10 totals
    glob: dict = {"t20": {}, "odi": {}}      # year -> 8 sums
    buckets: dict = {"t20": {}, "odi": {}}   # year -> q -> band -> [actual, mu * exposure, expected, exposure]
    bins: dict = {}                          # year -> q -> NB x [actual, mu, count]
    params: dict = {}
    cur_year = None
    rows = []
    zips: dict = {}
    try:
        for j, (mid, (d, fam, arc, name)) in enumerate(order):
            if j and j % 4000 == 0:
                log(f"LOG V1 ratings: rated {j:,} of {len(order):,} matches (now at {d})")
            year = int(d[:4])
            if year != cur_year:
                cur_year = year
                params = learn(year, glob, buckets, yearly, bins, career)
            zf = zips.get(arc) or zips.setdefault(arc, zipfile.ZipFile(arc))
            data = json.loads(zf.read(name))
            info = data["info"]
            comp = comp_of(info, fam)
            day = date.fromisoformat(d).toordinal()
            reg = (info.get("registry") or {}).get("people", {})
            xi = {t: [reg.get(n, n) for n in ps] for t, ps in (info.get("players") or {}).items()}
            inns = [x for x in data.get("innings", []) if not x.get("super_over")]
            subs = {reg.get(r["in"], r["in"]) for inn in inns for over in inn.get("overs", []) for dl in over.get("deliveries", [])
                    for r in (dl.get("replacements") or {}).get("match", []) or [] if r.get("in")}
            tab, ctab = state[fam], career[fam]
            mu = params["mu"][fam]
            everyone = {p for ps in xi.values() for p in ps}
            snap = {p: {c: _decay(r[:10], r[10], day) for c, r in tab.get(p, {}).items()} for p in everyone}
            opp = {p: posterior(snap[p], fam, ctab.get(p, [0.0, 0.0]), params, "raw") for p in everyone}
            if inns and len(xi) == 2:
                bat = inns[0]["team"]
                chase = next((t for t in xi if t != bat), None)
                if chase and bat in xi:
                    row = {"match_id": mid}
                    for s, team in (("b", bat), ("c", chase)):
                        row.update(zip([f"v1_{s}_{q}" for q in QS], side(xi[team], fam, snap, ctab, params)))
                        start = [p for p in xi[team] if p not in subs]
                        if len(start) != len(xi[team]):
                            row.update(zip([f"v1_{s}_{q}_start" for q in QS], side(start, fam, snap, ctab, params)))
                    rows.append(row)
            # ---- add this match, ball by ball
            beta = params["beta"]
            ybins = bins.setdefault(year, {})
            g = glob[fam].setdefault(year, [0.0] * 8)
            delta: dict[str, list[float]] = {}

            def add_bin(q: str, idx: float, actual: float, m: float) -> None:
                c = ybins.setdefault(q, [[0.0, 0.0, 0.0] for _ in range(NB)])[_lbin(idx)]
                c[0] += actual
                c[1] += m
                c[2] += 1

            for inn in inns:
                for over in inn.get("overs", []):
                    for dl in over.get("deliveries", []):
                        ex = dl.get("extras", {}) or {}
                        b_id, w_id = reg.get(dl["batter"], dl["batter"]), reg.get(dl["bowler"], dl["bowler"])
                        rb = delta.setdefault(b_id, [0.0] * 10)
                        rw = delta.setdefault(w_id, [0.0] * 10)
                        runs_bat = (dl.get("runs") or {}).get("batter", 0)
                        conc = runs_bat + ex.get("wides", 0) + ex.get("noballs", 0)
                        wk_list = dl.get("wickets", []) or []
                        striker_out = any(w.get("player_out") == dl["batter"] for w in wk_list)
                        bowler_wk = sum(w.get("kind") not in PR.NOT_BOWLERS_WICKET for w in wk_list)
                        bP, wP = opp.get(b_id, mu), opp.get(w_id, mu)
                        if "wides" not in ex:
                            i_r, i_o = wP["ec"] / mu["ec"], wP["wk"] / mu["wk"]
                            rb[0] += runs_bat
                            rb[1] += 1
                            rb[6] += mu["sr"] * i_r ** beta["sr"]
                            rb[7] += mu["out"] * i_o ** beta["out"]
                            add_bin("sr", i_r, runs_bat, mu["sr"])
                            add_bin("out", i_o, float(striker_out), mu["out"])
                            g[0] += runs_bat
                            g[1] += runs_bat * runs_bat
                            g[2] += 1
                        rw[3] += conc
                        g[3] += conc
                        g[4] += conc * conc
                        if "wides" not in ex and "noballs" not in ex:
                            i_c, i_w = bP["sr"] / mu["sr"], bP["out"] / mu["out"]
                            rw[4] += 1
                            rw[8] += mu["ec"] * i_c ** beta["ec"]
                            rw[9] += mu["wk"] * i_w ** beta["wk"]
                            add_bin("ec", i_c, conc, mu["ec"])
                            add_bin("wk", i_w, float(bowler_wk), mu["wk"])
                            g[5] += 1
                        for w in wk_list:
                            o = w.get("player_out", "")
                            delta.setdefault(reg.get(o, o), [0.0] * 10)[2] += 1
                            g[6] += 1
                            if w.get("kind") not in PR.NOT_BOWLERS_WICKET:
                                rw[5] += 1
                                g[7] += 1
            yr = yearly[fam].setdefault(year, {})
            bk = buckets[fam].setdefault(year, {})
            for pid, dv in delta.items():
                c = ctab.setdefault(pid, [0.0, 0.0])
                for q, (ai, xi_, off) in SPEC.items():
                    if dv[xi_] > 0:
                        cell = bk.setdefault(q, {}).setdefault(band_of(c[0 if q in ("sr", "out") else 1]), [0.0] * 4)
                        cell[0] += dv[ai]
                        cell[1] += dv[xi_] * mu[q]
                        cell[2] += dv[EXP + off]
                        cell[3] += dv[xi_]
                cur = tab.setdefault(pid, {})
                base = _decay(cur[comp][:10], cur[comp][10], day) if comp in cur else [0.0] * 10
                cur[comp] = [a + b for a, b in zip(base, dv)] + [day]
                yt = yr.setdefault(pid, {}).setdefault(comp, [0.0] * 10)
                for i in range(10):
                    yt[i] += dv[i]
                c[0] += dv[1]
                c[1] += dv[4]
    finally:
        for z in zips.values():
            z.close()
    import pandas as pd

    today = date.today().year
    latest = learn(today, glob, buckets, yearly, bins, career) if cur_year and today > cur_year else params
    matches_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = matches_path.with_name(matches_path.name + ".tmp")
    pd.DataFrame(rows).to_csv(tmp, index=False, compression="gzip")
    tmp.replace(matches_path)
    players = {fam: {p: {c: [round(v, 5) for v in r[:10]] + [r[10]] for c, r in comps.items()} for p, comps in tab.items()}
               for fam, tab in state.items()}
    tmp = state_path.with_name(state_path.name + ".tmp")
    tmp.write_text(json.dumps({"half_life": HALF_LIFE, "params": latest, "players": players,
                               "career": {fam: {p: [round(v, 1) for v in c] for p, c in t.items()} for fam, t in career.items()},
                               "built": date.today().isoformat()}), encoding="utf-8")
    tmp.replace(state_path)
    load_state.cache_clear()
    log(f"LOG V1 ratings: wrote {len(rows):,} matches and {sum(len(v) for v in state.values()):,} player records")
    return len(rows)


# --------------------------------------------------------------------------- training the challenger
def add_columns(df):
    """The 8 V1 inputs for a frame of match states (by match_id); substitutes count once they have come in (as
    player_ratings.add_columns); matches without ratings get average players."""
    import numpy as np
    import pandas as pd

    if MATCHES_PATH.exists():
        pr = pd.read_csv(MATCHES_PATH, dtype={"match_id": str})
        df = df.drop(columns=[c for c in COLUMNS + START_COLUMNS if c in df.columns])
        df = df.assign(_mid=df["match_id"].astype(str)).merge(pr.rename(columns={"match_id": "_mid"}), on="_mid", how="left").drop(columns="_mid")
        for flag, pre in (("bat_sub_in", "v1_b_"), ("chase_sub_in", "v1_c_")):
            before = (df[flag] != 1).to_numpy() if flag in df.columns else np.ones(len(df), bool)
            for c in COLUMNS:
                if c.startswith(pre) and c + "_start" in df.columns:
                    use = before & df[c + "_start"].notna().to_numpy()
                    df.loc[use, c] = df.loc[use, c + "_start"]
        df = df.drop(columns=[c for c in START_COLUMNS if c in df.columns])
    for c in COLUMNS:
        if c not in df.columns:
            df[c] = float("nan")
    for fam in ("t20", "odi"):
        m = df["fam"] == fam if "fam" in df.columns else (df["is_odi"] == (1 if fam == "odi" else 0))
        for c, v in neutral(fam).items():
            df.loc[m & df[c].isna(), c] = v
    return df


def neutral(fam: str) -> dict[str, float]:
    """Two sides of average, unknown players (with the latest learned settings, if built)."""
    params = load_state().get("params") or {}
    a = side([], fam, {}, {}, params)
    return dict(zip(COLUMNS, a + a))


# --------------------------------------------------------------------------- the app (today's ratings)
@locked_cache
def load_state() -> dict[str, Any]:
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def is_available() -> bool:
    return bool(load_state().get("players"))


def for_xis(bat_ids: list[str | None], chase_ids: list[str | None], fam: str, day: int | None = None) -> dict[str, float]:
    """The 8 V1 inputs for two XIs today (records faded to `day`). Unknown players count as newcomers."""
    st = load_state()
    tab = (st.get("players") or {}).get(fam) or {}
    car = (st.get("career") or {}).get(fam) or {}
    params = st.get("params") or {}
    day = day or date.today().toordinal()
    ids = [p for p in list(bat_ids) + list(chase_ids) if p]
    snap = {p: {c: _decay(r[:10], r[10], day) for c, r in tab[p].items()} for p in ids if p in tab}
    return dict(zip(COLUMNS, side(bat_ids, fam, snap, car, params) + side(chase_ids, fam, snap, car, params)))


def reload() -> None:
    load_state.cache_clear()
