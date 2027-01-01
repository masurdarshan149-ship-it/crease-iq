"""The IPL's own ground averages, and its own copy of the three models that learned with them (27 Dec 2026).

IPL first innings went from 171 (2022) to 196 (2026) once the Impact Player came in, and the plain average of a ground's
last 15 innings followed late: 11 to 12 runs low in 2023 and 2024, 5 low in 2026. Here every old innings at a ground is
first moved by how much IPL scoring has changed since (the last 50 IPL matches now, against the 50 before that innings).

Tested on 2023 to 2026, each season unseen (experiments/score_rise/REPORT.md): the score forecast is closer before the
match in 3 of 4 seasons and over the whole innings in 4 of 4; the win % is no different. The new averages only work
with models that learned with them, so they are used together or not at all: ready() needs every file.

T20 internationals and ODIs never come here: they keep the shared models and their own plain averages.
Made by scripts/train_ipl_models.py, in data/ml/ipl.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Callable

from .ml_features import GROUP_DEFAULT, VENUE_SHRINK, VENUE_WINDOW
from .once import locked_cache

FOLDER = Path(__file__).resolve().parents[1] / "data" / "ml" / "ipl"
PAR_PATH = FOLDER / "par.json"
MODELS = {name: FOLDER / f"{name}_model.joblib" for name in ("win", "chase", "score")}
BREAK_PATH = FOLDER / "break_model.joblib"  # learned only from innings breaks (scripts/train_ipl_break_model.py); optional
LEVEL_WINDOW = 50  # "IPL scoring now" is the average of this many full first innings


# ------------------------------------------------------------------ the averages
def work_out(matches: list[tuple[str, str, str, float]]) -> dict[str, Any]:
    """matches: (date, match id, ground, first-innings total). Each match gets the average as it stood that morning
    (only earlier days count), and each ground the one for its next match."""
    rows = sorted((str(d)[:10], str(m), str(v), float(t)) for d, m, v, t in matches)
    totals = [r[3] for r in rows]

    def level(upto: int) -> float:
        last = totals[max(0, upto - LEVEL_WINDOW):upto]
        return sum(last) / len(last) if last else GROUP_DEFAULT.get("t20|club", 165.0)

    first_of_day: dict[str, int] = {}
    for i, r in enumerate(rows):
        first_of_day.setdefault(r[0], i)
    then = [level(first_of_day[r[0]]) for r in rows]  # IPL scoring as it stood before each of those innings

    def average(own: list[int], now: float) -> float:
        own = own[-VENUE_WINDOW:]
        return (sum(totals[k] + now - then[k] for k in own) + VENUE_SHRINK * now) / (len(own) + VENUE_SHRINK)

    grounds: dict[str, list[int]] = {}
    out: dict[str, float] = {}
    waiting: list[int] = []  # the matches of the day being worked out: they join the averages the day after
    for i, (day, match, ground, _total) in enumerate(rows):
        if waiting and rows[waiting[0]][0] != day:
            for k in waiting:
                grounds.setdefault(rows[k][2], []).append(k)
            waiting = []
        out[match] = round(average(grounds.get(ground, []), then[i]), 2)
        waiting.append(i)
    for k in waiting:
        grounds.setdefault(rows[k][2], []).append(k)
    now = level(len(rows))
    return {"league": round(now, 1), "through": rows[-1][0] if rows else None, "matches": out,
            "grounds": {g: {"avg": round(average(own, now), 1), "n": len(own[-VENUE_WINDOW:]), "last": rows[own[-1]][0]} for g, own in grounds.items()}}


def read_par() -> dict[str, Any] | None:
    try:
        return json.loads(PAR_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


@locked_cache
def _par() -> dict[str, Any] | None:
    """The averages, only when the models that learned with them are there too."""
    return read_par() if all(p.exists() for p in MODELS.values()) else None


def ready() -> bool:
    return _par() is not None


def ground(key: str | None) -> float | None:
    """A ground's average for the next IPL match (a ground with no IPL innings: how the IPL scores now)."""
    par = _par()
    if not par:
        return None
    return float((par["grounds"].get(str(key)) or {}).get("avg") or par["league"])


def raise_rows(df, par: dict[str, Any] | None = None):
    """The match rows with the IPL average in place of the plain one (IPL rows only)."""
    par = par or _par()
    if not par or "venue_avg" not in df or "is_ipl" not in df:
        return df
    new = df["match_id"].astype(str).map(par["matches"])
    use = (df["is_ipl"] == 1) & new.notna()
    df["venue_avg"] = df["venue_avg"].astype(float).where(~use, new)
    return df


# ------------------------------------------------------------------ the models
def _reader(path: Path):
    @locked_cache
    def read() -> dict[str, Any] | None:
        try:
            import joblib

            return joblib.load(path)
        except Exception:  # noqa: BLE001 - missing libraries or a damaged file
            return None
    return read


_BUNDLES = {name: _reader(path) for name, path in MODELS.items()}
_break_bundle = _reader(BREAK_PATH)


def break_model() -> dict[str, Any] | None:
    """The model for the IPL's innings break (31 Dec 2026), or None: then the page shows what it showed without it.
    On ten seasons, each unseen, averaging it in made the % more honest in nine (log loss 0.6035 to 0.5967, 649 matches;
    right picks 67.0% to 67.6%, not proven): experiments/batch25_break_and_ipl/REPORT.md."""
    return _break_bundle() if ready() else None


def bundle(name: str) -> dict[str, Any] | None:
    """The IPL's own "win", "chase" or "score" model, or None (then the shared one answers)."""
    return _BUNDLES[name]() if ready() else None


def is_ipl(row: dict[str, Any]) -> bool:
    return row.get("is_ipl") == 1


def with_par(row: dict[str, Any], derive: Callable[[dict[str, Any]], dict[str, Any]] | None = None) -> dict[str, Any]:
    """A row of a past IPL match with the IPL average for that day (a live row has no match id and has it already)."""
    par = _par()
    new = par["matches"].get(str(row["match_id"])) if par and is_ipl(row) and row.get("match_id") is not None else None
    if new is None or float(row["venue_avg"]) == new:
        return row
    row = {**row, "venue_avg": new}
    return derive(row) if derive else row


# ------------------------------------------------------------------ batting first or chasing, before the match
# The win model made too much of chasing before an IPL match: worth 20 points on average, 8 in reality (590 matches of
# 2018 to 2026, each season unseen; experiments/toss_size/REPORT.md). So half of that lean is taken off before the first
# ball, and less and less of it until the powerplay is over; how much better one team is stays as the model says.
LEAN_OFF = 0.5
LEAN_BALLS = 36
LEAN_KEY = f"lean{LEAN_OFF}x{LEAN_BALLS}"  # part of the key of anything kept that was worked out with it
_SIDES = (("bat_xi_", "chase_xi_"), ("prb_", "prc_"))
_FIRST_BATTERS = {"bat_crease": (1.16, -2.1), "bat_next3": (1.05, -1.2)}  # what an XI's batting average says about its top order


def _balls(row: dict[str, Any]) -> float:
    return (300 if row.get("is_odi") else 120) * (1 - float(row["balls_left_frac"]))


def _before_the_match(row: dict[str, Any], derive: Callable[[dict[str, Any]], dict[str, Any]], swap: bool) -> dict[str, Any]:
    """The same match before its first ball; swap: with the other side batting first."""
    out = {**row, "runs": 0, "wickets": 0, "run_rate": 0.0, "balls_left_frac": 1.0}
    if swap:
        for ours, theirs in _SIDES:
            for key in [k for k in row if k.startswith(ours)]:
                other = theirs + key[len(ours):]
                if other in row:
                    out[key], out[other] = row[other], row[key]
        for key in ("kal_diff", "elo_diff", "home_diff"):
            if key in row:
                out[key] = -row[key]
    for key, (slope, start) in _FIRST_BATTERS.items():
        out[key] = start + slope * float(out["bat_xi_bat"])
    return derive(out)


def _odds(p: float) -> float:
    p = min(0.99, max(0.01, float(p)))
    return math.log(p / (1 - p))


def ease_lean(rows: list[dict[str, Any]], probs: list[float], derive: Callable[[dict[str, Any]], dict[str, Any]],
              score: Callable[[list[dict[str, Any]]], list[float]]) -> list[float]:
    """Batting-first chances of IPL rows with the smaller lean (rows after the powerplay come back as they are)."""
    early = [i for i, r in enumerate(rows) if r.get("balls_left_frac") is not None and _balls(r) < LEAN_BALLS]
    if not early:
        return probs
    asked = score([_before_the_match(rows[i], derive, swap) for i in early for swap in (False, True)])
    out = list(probs)
    for n, i in enumerate(early):
        lean = (_odds(asked[2 * n]) - _odds(1 - asked[2 * n + 1])) / 2  # what batting first itself adds (below 0: takes away)
        moved = _odds(probs[i]) - LEAN_OFF * lean * (1 - _balls(rows[i]) / LEAN_BALLS)
        out[i] = min(0.99, max(0.01, 1 / (1 + math.exp(-moved))))
    return out


def answer(name: str, shared: dict[str, Any], rows: list[dict[str, Any]], derive: Callable[[dict[str, Any]], dict[str, Any]],
           score: Callable[[dict[str, Any], list[dict[str, Any]]], list[Any]]) -> list[Any]:
    """score(model, rows) with the IPL rows sent to the IPL's model and every other row to the shared one."""
    own = bundle(name) if any(is_ipl(r) for r in rows) else None
    if not own:
        return score(shared, rows)
    ipl = [i for i, r in enumerate(rows) if is_ipl(r)]
    rest = [i for i, r in enumerate(rows) if not is_ipl(r)]
    out: list[Any] = [None] * len(rows)
    asked = [with_par(rows[i], derive) for i in ipl]
    values = score(own, asked)
    if name == "win":
        values = ease_lean(asked, values, derive, lambda more: score(own, more))
    for i, value in zip(ipl, values):
        out[i] = value
    if rest:
        for i, value in zip(rest, score(shared, [rows[i] for i in rest])):
            out[i] = value
    return out


def reload() -> None:
    _par.cache_clear()
    for read in (*_BUNDLES.values(), _break_bundle):
        read.cache_clear()
