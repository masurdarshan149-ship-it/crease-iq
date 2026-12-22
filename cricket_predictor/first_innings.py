"""How the first innings was made, from two numbers you can type at the innings break (Batch 8, 20 Dec 2026).

  powerplay score   runs at the end of over 6 (T20) / over 10 (ODI)
  late wickets      wickets that fell in overs 16-20 (T20) / 41-50 (ODI)

Batch 8 (experiments/batch8, data/experiments/batch8/REPORT.md) found that how the first innings was scored tells the
innings-break prediction something the total doesn't: e.g. late wickets while hitting out don't weaken the batting
side the way the score suggests. Used only by the trial (challenger) win model. Either number may be left empty:
the model was trained with each one sometimes unknown, so it falls back to what it would say without it.

Inputs (all four always present):
  fi_pp          powerplay runs per ball minus the format's average over the previous 2 years
  fi_late_wk     late wickets (the format's average when unknown)
  fi_pp_known, fi_late_known   1 when typed (training: when the match data has it), else 0
"""

from __future__ import annotations

import json
import zipfile
from collections import deque
from datetime import date
from pathlib import Path
from typing import Any

from . import player_ratings as PR

PP_OVERS = {"t20": 6, "odi": 10}
LATE_FROM = {"t20": 15, "odi": 40}  # first over (counting from 0) of the late overs: 16-20 / 41-50
NORM_DAYS = 730
COLUMNS = ["fi_pp", "fi_late_wk", "fi_pp_known", "fi_late_known"]
DEFAULT_NORMS = {"t20": {"pp": 1.25, "late_wk": 2.0}, "odi": {"pp": 0.85, "late_wk": 2.5}}


def from_innings(inn: dict[str, Any], fam: str) -> tuple[int, int]:
    """(powerplay score, late wickets) of one Cricsheet innings."""
    pp = late = 0
    for over in inn.get("overs", []):
        o = int(over.get("over", 0))
        for dl in over.get("deliveries", []):
            if o < PP_OVERS[fam]:
                pp += (dl.get("runs") or {}).get("total", 0)
            if o >= LATE_FROM[fam]:
                late += len(dl.get("wickets", []) or [])
    return pp, late


def table(archives: list[Path] | None = None) -> tuple[Any, dict[str, dict[str, float]]]:
    """Every men's T20 / ODI match: its first innings' powerplay score and late wickets, as model inputs against the
    norms of the 2 years before it. Returns (frame by match_id, the latest norms for the app)."""
    import pandas as pd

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
    order = sorted(found.items(), key=lambda kv: (kv[1][0], kv[0]))
    window: dict[str, deque] = {"t20": deque(), "odi": deque()}  # (day, pp rate, late wickets)
    sums = {"t20": [0.0, 0.0], "odi": [0.0, 0.0]}
    rows = []
    zips: dict = {}

    def norms(fam: str, day: int) -> dict[str, float]:
        q, s = window[fam], sums[fam]
        while q and q[0][0] < day - NORM_DAYS:
            _, a, b = q.popleft()
            s[0] -= a
            s[1] -= b
        return {"pp": s[0] / len(q), "late_wk": s[1] / len(q)} if len(q) >= 20 else dict(DEFAULT_NORMS[fam])

    try:
        for mid, (d, fam, arc, name) in order:
            zf = zips.get(arc) or zips.setdefault(arc, zipfile.ZipFile(arc))
            data = json.loads(zf.read(name))
            inns = [x for x in data.get("innings", []) if not x.get("super_over")]
            if not inns:
                continue
            day = date.fromisoformat(d).toordinal()
            pp, late = from_innings(inns[0], fam)
            n = norms(fam, day)
            rate = pp / (PP_OVERS[fam] * 6)
            rows.append({"match_id": mid, "fi_pp": round(rate - n["pp"], 4), "fi_late_wk": late})
            window[fam].append((day, rate, late))
            sums[fam][0] += rate
            sums[fam][1] += late
    finally:
        for z in zips.values():
            z.close()
    today = date.today().toordinal()
    latest = {fam: {k: round(v, 4) for k, v in norms(fam, today).items()} for fam in ("t20", "odi")}
    return pd.DataFrame(rows), latest


def features(fam: str, powerplay: int | None, late_wickets: int | None, norms: dict[str, Any] | None) -> dict[str, float]:
    """The 4 inputs from what you typed (None = left empty)."""
    n = (norms or {}).get(fam) or DEFAULT_NORMS[fam]
    return {"fi_pp": round(powerplay / (PP_OVERS[fam] * 6) - n["pp"], 4) if powerplay is not None else 0.0,
            "fi_late_wk": float(late_wickets) if late_wickets is not None else float(n["late_wk"]),
            "fi_pp_known": int(powerplay is not None), "fi_late_known": int(late_wickets is not None)}


def unknown(fam: str, norms: dict[str, Any] | None) -> dict[str, float]:
    return features(fam, None, None, norms)
