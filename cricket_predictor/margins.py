"""Winning margins for the margin-aware team ratings of the trial model (Batch 9, 20 Dec 2026).

Batch 9 (experiments/batch9/, report in data/experiments/batch9/REPORT.md) found that team ratings learn more when
they also see *how convincingly* a side won, measured against the margin its rating gap led us to expect ("E"):
before the match log loss 0.5906 -> 0.5791 (4 of 5 seasons), on top of the trial model 0.5830 -> 0.5747.

A margin is put on one scale for both kinds of win: the share of the first-innings total to spare.
  - won by runs:     runs / first-innings total
  - won by wickets:  the runs the chasing side could still have expected from its balls left and wickets in hand (a
                     resources table: average runs still to come in first innings, by overs left x wickets down,
                     learned from earlier seasons) / target
Signed for the side batting first, clipped at the 99th percentile of earlier matches. Ties (Super Over or not)
count as 0. D/L, shortened, no-result and bowl-out matches have no rating update at all (as for the app's ratings).

data/ml/margins.csv.gz        one row per match: tie, by_runs, by_wkts, total1, target, balls_used2
data/ml/margins_resources.json  first-innings "runs still to come" sums, by year / format / overs left / wickets down
Built by scripts/build_margins.py (from the Cricsheet files on this computer: no downloads, no API calls).
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
TABLE_PATH = ROOT / "data" / "ml" / "margins.csv.gz"
RESOURCES_PATH = ROOT / "data" / "ml" / "margins_resources.json"
MAX_BALLS = {"t20": 120, "odi": 300}
W_GRID = (2.0, 4.0, 8.0, 16.0)  # margin weight: Batch 9 found the best between 4 and 8, every value 1-32 beat no margin


def from_match(data: dict[str, Any]) -> tuple[dict[str, Any], list[tuple[int, int, int]]]:
    """One Cricsheet match -> its margin record and the first innings' (overs left, wickets down, runs to come) points."""
    info = data["info"]
    fam = "odi" if str(info.get("match_type", "")).upper() == "ODI" else "t20"
    o = info.get("outcome") or {}
    inns = [x for x in data.get("innings", []) if not x.get("super_over")]
    rec: dict[str, Any] = {"fam": fam, "tie": int(o.get("result") == "tie"), "by_runs": None, "by_wkts": None,
                           "total1": None, "target": None, "balls_used2": None}
    if len(inns) < 2:
        return rec, []
    tot1 = sum((d.get("runs") or {}).get("total", 0) for ov in inns[0].get("overs", []) for d in ov.get("deliveries", []))
    legal2 = 0
    for ov in inns[1].get("overs", []):
        for d in ov.get("deliveries", []):
            ex = d.get("extras") or {}
            legal2 += "wides" not in ex and "noballs" not in ex
    by = o.get("by") or {}
    rec.update(by_runs=by.get("runs"), by_wkts=by.get("wickets"), total1=tot1,
               target=((inns[1].get("target") or {}).get("runs")) or tot1 + 1, balls_used2=legal2)
    n_overs = MAX_BALLS[fam] // 6
    runs = wk = 0
    points = [(n_overs, 0, tot1)]
    for ov in inns[0].get("overs", []):
        for d in ov.get("deliveries", []):
            runs += (d.get("runs") or {}).get("total", 0)
            wk += len(d.get("wickets", []) or [])
        left = n_overs - (int(ov.get("over", 0)) + 1)
        if left > 0 and wk < 10:
            points.append((left, wk, tot1 - runs))
    return rec, points


def build(match_ids: Iterable[str], archives: list[Path], table_path: Path = TABLE_PATH,
          resources_path: Path = RESOURCES_PATH) -> int:
    """Margin records for these matches (the model's training matches) and the resources sums; returns matches found."""
    import pandas as pd

    want = {str(m) for m in match_ids}
    recs, res = [], {}
    for arc in archives:
        if not arc.exists():
            continue
        with zipfile.ZipFile(arc) as zf:
            for name in zf.namelist():
                mid = name.split("/")[-1].removesuffix(".json")
                if not name.endswith(".json") or mid not in want:
                    continue
                want.discard(mid)
                data = json.loads(zf.read(name))
                rec, points = from_match(data)
                recs.append({"match_id": mid, **rec})
                year = str((data["info"].get("dates") or ["0000"])[0])[:4]
                for left, w, to_come in points:
                    t = res.setdefault(f"{year}|{rec['fam']}|{left}|{w}", [0.0, 0])
                    t[0] += to_come
                    t[1] += 1
    table_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = table_path.with_name(table_path.name + ".tmp")
    pd.DataFrame(recs).to_csv(tmp, index=False, compression="gzip")
    tmp.replace(table_path)
    tmp = resources_path.with_name(resources_path.name + ".tmp")
    tmp.write_text(json.dumps(res), encoding="utf-8")
    tmp.replace(resources_path)
    return len(recs)


def resources_table(raw: dict[str, list[float]], before_year: int) -> dict[str, list[list[float]]]:
    """{fam: [overs left][wickets down] -> average runs still to come}, from first innings before `before_year`."""
    agg: dict = {}
    for k, (s, n) in raw.items():
        y, fam, left, w = k.split("|")
        if int(y) < before_year:
            t = agg.setdefault((fam, int(left), int(w)), [0.0, 0])
            t[0] += s
            t[1] += n
    out: dict[str, list[list[float]]] = {}
    for fam, mb in MAX_BALLS.items():
        rows = []
        for left in range(0, mb // 6 + 1):
            row, prev = [], None
            for w in range(10):
                s, n = agg.get((fam, left, w), (0.0, 0))
                v = s / n if n >= 20 else (prev * 0.85 if prev is not None else None)
                if v is None:
                    v = 0.0 if left == 0 else 1.3 * 6 * left
                row.append(v)
                prev = v
            for w in range(1, 10):  # never more runs to come with more wickets down
                row[w] = min(row[w], row[w - 1])
            rows.append(row)
        out[fam] = rows
    return out


def share(fam: str, by_runs: Any, by_wkts: Any, total1: Any, target: Any, balls_used2: Any,
          table: dict[str, list[list[float]]]) -> float | None:
    """The winning margin as a share of the total to spare (unsigned), or None when it can't be worked out."""
    def num(v):
        try:
            f = float(v)
        except (TypeError, ValueError):
            return None
        return None if f != f else f
    runs, wkts, tot, tgt, used = num(by_runs), num(by_wkts), num(total1), num(target), num(balls_used2)
    if runs is not None and tot:
        return runs / max(1.0, tot)
    if wkts is not None and tgt and used is not None:
        mb = MAX_BALLS[fam]
        left_b = max(0, mb - int(used))
        lost = int(min(9, max(0, 10 - wkts)))
        lo, frac = divmod(left_b, 6)
        rows = table[fam]
        a, b = rows[min(lo, mb // 6)][lost], rows[min(lo + 1, mb // 6)][lost]
        return (a + (b - a) * frac / 6) / max(1.0, tgt)
    return None


def signed(fam: str, tie: Any, bat_won: int, q: float | None, clip: dict[str, float]) -> float | None:
    """Margin for the side batting first (+ won by more, - lost by more, 0 tie), clipped; None = no margin update."""
    if tie == 1:
        return 0.0
    if q is None:
        return None
    return (1.0 if bat_won else -1.0) * min(q, clip[fam])


def sequence(rows_path: Path, table_path: Path = TABLE_PATH, before: str | None = None):
    """Every rated match in the ratings' order (as kalman.from_training_rows) with its margin record."""
    import pandas as pd

    cols = ["match_id", "date", "fam", "batting_team", "chasing_team", "label_batting_first_won"]
    df = pd.read_csv(rows_path, usecols=cols, dtype={"match_id": str})
    first = df.sort_values(["date", "match_id"]).groupby("match_id", sort=False).first().reset_index()
    if before:
        first = first[first["date"] < before].reset_index(drop=True)
    M = pd.read_csv(table_path, dtype={"match_id": str})
    first = first.merge(M.drop(columns=["fam"]), on="match_id", how="left")
    return first


def learn(seq, plain_gap, cut: str, raw: dict) -> dict[str, Any]:
    """The margin settings learned from matches before `cut` (date): resources table, clip, lambda (margin expected per
    unit of rating gap) and s2 (margin noise), per format. plain_gap: the app's rating gap per row of seq."""
    import numpy as np

    table = resources_table(raw, int(cut[:4]))
    early = (seq["date"] < cut).to_numpy()
    fams = seq["fam"].to_numpy()
    q = np.array([np.nan if s is None else s for s in (
        None if r.tie == 1 else share(r.fam, r.by_runs, r.by_wkts, r.total1, r.target, r.balls_used2, table)
        for r in seq.itertuples(index=False))], dtype=float)
    tie = seq["tie"].fillna(0).to_numpy() == 1
    have = ~np.isnan(q) | tie
    clip, lam, s2 = {}, {}, {}
    y = seq["label_batting_first_won"].to_numpy()
    for fam in MAX_BALLS:
        sel = early & have & (fams == fam)
        qs = np.where(tie, 0.0, q)
        clip[fam] = float(np.percentile(qs[sel], 99)) if sel.sum() > 50 else 1.0
        m = np.where(tie[sel], 0.0, np.where(y[sel] == 1, 1, -1) * np.minimum(qs[sel], clip[fam]))
        d = np.asarray(plain_gap)[sel]
        lam[fam] = float((d * m).sum() / max(1e-9, (d * d).sum())) if sel.any() else 0.1
        s2[fam] = float(np.mean((m - lam[fam] * d) ** 2)) if sel.any() else 0.1
    return {"cut": cut, "table": table, "clip": clip, "lam": lam, "s2": s2}


def margins_for(seq, params: dict[str, Any]) -> list[float | None]:
    """Signed, clipped margin per row of seq with these settings (None = win/loss update only)."""
    out = []
    for r in seq.itertuples(index=False):
        q = None if r.tie == 1 else share(r.fam, r.by_runs, r.by_wkts, r.total1, r.target, r.balls_used2, params["table"])
        out.append(signed(r.fam, r.tie, int(r.label_batting_first_won), q, params["clip"]))
    return out


def from_scorecard(card: dict[str, Any] | None, fam: str, team1_won: int, margin_text: str,
                   params: dict[str, Any]) -> float | None:
    """A CricketData result's signed margin for team1 (+ when team1 won), from a saved scorecard (first-innings total,
    second innings' overs) and the result text ('25 runs' / '7 wkts'); None when the scorecard or margin is missing."""
    import re

    if not card:
        return None
    inns = [i for i in card.get("innings") or [] if i.get("runs") is not None]
    if len(inns) != 2:
        return None
    text = str(margin_text or "").lower()
    m_runs, m_wkts = re.match(r"\s*(\d+)\s*run", text), re.match(r"\s*(\d+)\s*wkt|\s*(\d+)\s*wicket", text)
    total1 = float(inns[0]["runs"])
    by_runs = int(m_runs.group(1)) if m_runs else None
    by_wkts = int(next(g for g in m_wkts.groups() if g)) if m_wkts else None
    used = None
    ov = inns[1].get("overs")
    if ov is not None:
        whole, part = divmod(round(float(ov) * 10), 10)
        used = whole * 6 + part
    q = share(fam, by_runs, by_wkts, total1, total1 + 1, used, params["table"])
    if q is None:
        return None
    # the margin's size doesn't depend on who batted first; its sign follows team1 (the side the update is written for)
    return min(q, params["clip"][fam]) * (1.0 if team1_won else -1.0)
