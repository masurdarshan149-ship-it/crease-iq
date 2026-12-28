"""Par by wickets: for every point in the innings and every number of wickets down, the score at which the model
says the match is exactly 50/50.

First innings: the batting side's total-so-far that makes it an even game ("5 overs, 1 down: par 50; 2 down: 60;
3 down: 70"). Live chase: the score the chasing side needs by then to be on track for the target ("chasing 200,
after 15 overs with 7 down they need about 180").

It is the same model the app predicts with, asked "what if" for a grid of scores (nothing is saved). Everything
except the score, wickets and balls (teams, XIs, venue, your par / pitch) stays as you set it, so the par is for
these two teams at this ground. The search uses the fact that more runs never lower the batting side's chance.
"""

from __future__ import annotations

import math
import time
from typing import Any

from . import chase_fade, chase_model, ml_model
from .ml_features import FORMAT_MAX_BALLS, add_derived, app_lineup, app_lineup_known, expected_set

_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


def _dew(prob_chase: float, shift: float) -> float:
    """Same log-odds move the app applies for your dew call (webapp._dew_shift)."""
    if not shift:
        return prob_chase
    p = min(max(prob_chase, 0.001), 0.999)
    return 1 / (1 + math.exp(-(math.log(p / (1 - p)) + shift)))


PAIRS = [("bat_xi_bat", "chase_xi_bat"), ("bat_xi_bowl_econ", "chase_xi_bowl_econ"), ("bat_xi_exp", "chase_xi_exp"),
         ("bat_xi_form_bat", "chase_xi_form_bat"), ("bat_xi_form_econ", "chase_xi_form_econ"),
         ("bat_xi_death_sr", "chase_xi_death_sr"), ("bat_xi_death_econ", "chase_xi_death_econ"),
         ("prb_sr", "prc_sr"), ("prb_bpd", "prc_bpd"), ("prb_ec", "prc_ec"), ("prb_wk", "prc_wk"),  # player ratings
         *ml_model.V1_PAIRS]  # and the T20I model's own


def _even(base: dict[str, Any]) -> dict[str, Any]:
    """'Even teams': same rating and the same strength on both sides (the average of the two), no home edge."""
    row = dict(base)
    row["elo_diff"] = row["kal_diff"] = 0.0
    for a, b in PAIRS:
        if row.get(a) is not None and row.get(b) is not None:
            row[a] = row[b] = (float(row[a]) + float(row[b])) / 2
    row["home_diff"], row["venue_bf_rate"] = 0, 0.5
    if row.get("_chase_stats") is not None and row.get("_bat_stats") is not None:
        row["_chase_stats"] = row["_bat_stats"]  # who's in / next: the same depth for both sides
        row["_chase_ordered"] = row.get("_bat_ordered", False)
    return row


def _checkpoints(fam: str, max_balls: int) -> list[int]:
    step = 6 if fam == "t20" else 30  # every over in T20, every 5 overs in ODIs
    return list(range(step, max_balls, step))


def _first_variant(base: dict[str, Any], runs: int, wickets: int, balls: int, max_balls: int, fam: str) -> dict[str, Any]:
    row = {k: v for k, v in base.items() if not k.startswith("_")}
    row.update({"runs": runs, "wickets": wickets, "balls_left_frac": round((max_balls - balls) / max_balls, 4),
                "run_rate": round(runs * 6 / balls, 3) if balls else 0.0})
    return add_derived(row)


def _lineup(base: dict[str, Any], wickets: int, balls: int, fam: str) -> dict[str, float]:
    stats = base.get("_bat_stats") or []
    known = base.get("_bat_known") or []
    ordered = bool(base.get("_bat_ordered"))
    lineup = (app_lineup_known(stats, [s for s, _ in known], wickets, fam, ordered) if known
              else app_lineup(stats, wickets, fam, ordered))
    return {"bat_crease": lineup["crease"], "bat_next3": lineup["next3"],
            "bat_crease_set": expected_set(base.get("_set_table") or {}, fam, balls, wickets)}


def _crossing(runs_list: list[int], probs: list[float], want_high: bool) -> float | None:
    """Score where the chance crosses 50% (linear between grid points). want_high: chance rises with runs."""
    vals = [p if want_high else 1 - p for p in probs]
    if vals[0] >= 0.5:
        return float(runs_list[0])
    for i in range(1, len(vals)):
        if vals[i] >= 0.5:
            r0, r1, p0, p1 = runs_list[i - 1], runs_list[i], vals[i - 1], vals[i]
            return r0 + (r1 - r0) * ((0.5 - p0) / (p1 - p0) if p1 != p0 else 1.0)
    return None


COARSE = 4  # the first pass looks at every 4th score of the grid; the second only between the two around 50%


def _crossings(cells: list[tuple[Any, list[int]]], row_of, predict, value_of) -> dict[Any, float | None]:
    """The 50% score of every cell (key, scores), in two passes instead of asking the model about every score: first
    every COARSE-th score (and the last), then only the scores between the two coarse points around 50%. Because more
    runs never lower the batting side's chance, this finds the same crossing as the full grid with about a third of
    the model work. row_of(key, runs) builds a model row; predict(rows) gives chances; value_of(key, p) turns a chance
    into the one that rises with runs (with your dew call applied)."""
    coarse_rows, coarse_at = [], []
    for key, runs_list in cells:
        idx = list(range(0, len(runs_list), COARSE))
        if idx[-1] != len(runs_list) - 1:
            idx.append(len(runs_list) - 1)
        coarse_at.append((len(coarse_rows), idx))
        coarse_rows.extend(row_of(key, runs_list[i]) for i in idx)
    coarse_p = predict(coarse_rows) if coarse_rows else []
    out: dict[Any, float | None] = {}
    fine_rows, fine_at = [], []
    for (key, runs_list), (start, idx) in zip(cells, coarse_at):
        vals = {i: value_of(key, coarse_p[start + n]) for n, i in enumerate(idx)}
        j = next((n for n, i in enumerate(idx) if vals[i] >= 0.5), None)
        if j is None:
            out[key] = None
        elif j == 0:
            out[key] = float(runs_list[idx[0]])
        else:
            lo, hi = idx[j - 1], idx[j]
            between = list(range(lo + 1, hi))
            fine_at.append((key, runs_list, lo, hi, vals, len(fine_rows), between))
            fine_rows.extend(row_of(key, runs_list[i]) for i in between)
    fine_p = predict(fine_rows) if fine_rows else []
    for key, runs_list, lo, hi, vals, start, between in fine_at:
        for n, i in enumerate(between):
            vals[i] = value_of(key, fine_p[start + n])
        seq = list(range(lo, hi + 1))
        out[key] = _crossing([runs_list[i] for i in seq], [vals[i] for i in seq], want_high=True)
    return out


def _in_order(found: dict[Any, float | None], last: int) -> dict[Any, float | None]:
    """Par can't drop when a wicket falls or as the overs go by. The T20I models are a little uneven (1-3 runs the wrong
    way in 2% of the women's table, 28 Dec 2026): neighbours in the wrong order share their average. last: the end of the
    innings, which keeps its own number."""
    for balls in {b for b, _ in found}:
        groups: list[list[Any]] = []  # [sum, wickets]
        for w in sorted(w for b, w in found if b == balls and found[(b, w)] is not None):
            groups.append([found[(balls, w)], [w]])
            while len(groups) > 1 and groups[-2][0] / len(groups[-2][1]) > groups[-1][0] / len(groups[-1][1]):
                total, ws = groups.pop()
                groups[-1][0] += total
                groups[-1][1] += ws
        for total, ws in groups:
            for w in ws:
                found[(balls, w)] = total / len(ws)
    for w in {w for _, w in found}:
        high = 0.0
        for balls in sorted(b for b, k in found if k == w and b < last and found[(b, k)] is not None):
            high = found[(balls, w)] = max(high, found[(balls, w)])
    return found


# The slowest starts real teams make: the share of the target (batting first: of the ground's average) on the board after
# each tenth of the innings. About 1 innings in 30 is slower. The same curve fits T20s, ODIs and The Hundred, men and
# women, both innings (about 9,000 innings, measured 28 Dec 2026).
SLOW_START = (0.0, 0.03, 0.08, 0.14, 0.20, 0.27, 0.34, 0.41, 0.48, 0.55)
ANY_SCORE = 0.55  # still above this on the slowest real score: "any score is ahead", shown as 0


def slow_start(balls: int, max_balls: int, total: float) -> int:
    at = min(9.0, 10 * balls / max_balls)
    k = min(8, int(at))
    return round(total * (SLOW_START[k] + (SLOW_START[k + 1] - SLOW_START[k]) * (at - k)))


def _real_starts(found: dict[Any, float | None], max_balls: int, total: float, chance) -> tuple[dict[Any, float | None], dict[str, Any]]:
    """Par never goes below the slowest scores real teams make. The model has hardly seen slower ones, so its 50/50
    point there is a guess: a par chasing 176 was 1 run after 4 overs (28 Dec 2026). Where the batting side is still clearly
    ahead on the slowest real score there is no par (0 = any score is ahead); otherwise par is that score. The win % is
    not touched. chance([(cell, runs)]) gives the batting side's chance. Also returns that score for every point, and
    "raw": the model's own 50/50 point where par was changed, for a side that really is slower (17/0 after 8 overs is not on par)."""
    slow = {b: slow_start(b, max_balls, total) for b in sorted({b for b, _ in found if b < max_balls})}
    low = sorted(key for key, x in found.items() if x is not None and key[0] in slow and x < slow[key[0]])
    raw: dict[str, dict[str, int]] = {}
    ahead = dict(zip(low, chance([(key, slow[key[0]]) for key in low]))) if low else {}
    for balls, w in low:
        raw.setdefault(str(balls), {})[str(w)] = round(found[(balls, w)])
        free = ahead[(balls, w)] >= ANY_SCORE and all(found.get((balls, k)) in (0.0, None) for k in range(w))
        found[(balls, w)] = 0.0 if free else float(slow[balls])
    return found, {"slow": {str(b): s for b, s in slow.items()}, "raw": raw}


def _at_the_end(base: dict[str, Any], fam: str, max_balls: int, par: float, wickets: int, dew: float, settle, predict) -> dict[str, int | None]:
    """The 50/50 total once all the overs are gone, by wickets down. The win % shown then is the average of this model and
    the chase model before its first ball (webapp.predict), so the total comes from that same average. settle(average):
    the chasing side's chance as the app shows it."""
    totals = list(range(int(par * 0.5), int(par * 1.9), 4))
    fresh = {k: v for k, v in base.items() if k not in ("_chase_known",)}  # nobody is in yet
    chase_p = [_dew(p, dew) for p in chase_model._probabilities([chase_model._row(fresh, r + 1, 0, 0, 0) for r in totals])[0]]
    rows = []
    for w in range(wickets + 1):
        extra = _lineup(base, w, max_balls, fam)
        rows += [{**_first_variant(base, r, w, max_balls, max_balls, fam), **extra} for r in totals]
    first_p = [_dew(1 - p, dew) for p in predict(rows)]
    out: dict[str, int | None] = {}
    for w in range(wickets + 1):
        mine = first_p[w * len(totals):(w + 1) * len(totals)]
        x = _crossing(totals, [1 - settle((a + b) / 2 * 100) / 100 for a, b in zip(mine, chase_p)], want_high=True)
        out[str(w)] = round(x) if x is not None else None
    return out


def first_innings(context: Any, wickets_shown: int = 9, dew: float = 0.0, even: bool = False, settle=lambda pct: pct) -> dict[str, Any] | None:
    built = ml_model.build_features(context)
    if built is None:
        return None
    base, _ = built
    predict = ml_model.predict_probability
    trial = ml_model._challenger_row(context, built) if ml_model.trial_applies(base) else None
    if trial:  # men's T20 internationals: the win % on the page comes from the T20I model, so this table does too
        base = {**base, **trial[1]}
        predict = lambda rows: ml_model._bundle_probability(trial[0], rows)  # noqa: E731
    if even:
        base = _even(base)
    fam = context.format
    max_balls = FORMAT_MAX_BALLS[fam]
    par = float(base["venue_avg"])
    step = 3 if fam == "t20" else 5
    cells, extras = [], {}
    for balls in _checkpoints(fam, max_balls) + [max_balls]:
        top = int(min(par * 1.9 + 40, par * 1.9 * balls / max_balls + 60))
        runs_list = list(range(0, top + step, step))
        for w in range(0, wickets_shown + 1):
            extras[(balls, w)] = _lineup(base, w, balls, fam)
            cells.append(((balls, w), runs_list))

    def row_of(key, runs):
        row = _first_variant(base, runs, key[1], key[0], max_balls, fam)
        row.update(extras[key])
        return row

    found = _crossings(cells, row_of, predict, lambda key, p: 1 - _dew(1 - p, dew))
    grid: dict[str, dict[str, int | None]] = {}
    found, slow = _real_starts(_in_order(found, max_balls), max_balls, par, lambda cells: [
        1 - _dew(1 - p, dew) for p in predict([
            row_of(k, r) for k, r in cells])])
    for (balls, w), x in found.items():
        grid.setdefault(str(balls), {})[str(w)] = round(x) if x is not None else None
    if chase_model.is_available():
        grid[str(max_balls)] = _at_the_end(base, fam, max_balls, par, wickets_shown, dew, settle, predict)
    return {"kind": "first", "even": even, "format": fam, "max_balls": max_balls, "venue_par": round(par), "grid": grid, **slow}


def chase(context: Any, target: int, wickets_shown: int = 9, dew: float = 0.0, even: bool = False,
          gap: float = 0.0) -> dict[str, Any] | None:
    """gap: the innings-break average carried into the chase (chase_fade.py), so par matches the live number."""
    if not chase_model.is_available():
        return None
    built = ml_model.build_features(context)
    if built is None:
        return None
    first, _ = built
    if even:
        first = _even(first)
    fam = context.format
    max_balls = FORMAT_MAX_BALLS[fam]
    step = 3 if fam == "t20" else 5
    cells = []
    for balls in _checkpoints(fam, max_balls):
        runs_list = list(range(0, target, step))
        if runs_list:
            for w in range(0, wickets_shown + 1):
                cells.append(((balls, w), runs_list))

    def shift(balls: int) -> float:
        return dew * max(0.0, 1 - balls / max_balls) ** 0.5  # fades through the chase, as in the app

    found = _crossings(cells, lambda key, runs: chase_model._row(first, target, runs, key[1], key[0]),
                       lambda rows: chase_model._probabilities(rows)[0], lambda key, p: chase_fade.carry(_dew(p, shift(key[0])) * 100, gap, key[0], max_balls) / 100)
    grid: dict[str, dict[str, int | None]] = {}
    found, slow = _real_starts(_in_order(found, max_balls), max_balls, target, lambda cells: [
        chase_fade.carry(_dew(p, shift(k[0])) * 100, gap, k[0], max_balls) / 100
        for (k, _), p in zip(cells, chase_model._probabilities([chase_model._row(first, target, r, k[1], k[0]) for k, r in cells])[0])])
    for (balls, w), x in found.items():
        grid.setdefault(str(balls), {})[str(w)] = round(x) if x is not None else None
    return {"kind": "chase", "even": even, "format": fam, "max_balls": max_balls, "target": target, "grid": grid, **slow}


_INFLIGHT: dict[str, Any] = {}
_LOCK = __import__("threading").Lock()


def is_fresh(key: str) -> bool:
    hit = _CACHE.get(key)
    return bool(hit and time.time() - hit[0] < 600)


def cached(key: str, make) -> dict[str, Any] | None:
    """Cached for 10 minutes. If the same grid is already being worked out (e.g. the background warm-up started
    when you pressed Predict), wait for it instead of doing the work twice."""
    import threading

    if is_fresh(key):
        return _CACHE[key][1]
    with _LOCK:
        ev = _INFLIGHT.get(key)
        mine = ev is None
        if mine:
            ev = _INFLIGHT[key] = threading.Event()
    if not mine:
        ev.wait(timeout=30)
        if is_fresh(key):
            return _CACHE[key][1]
    try:
        out = make()
        if out is not None:
            if len(_CACHE) > 40:
                _CACHE.clear()
            _CACHE[key] = (time.time(), out)
        return out
    finally:
        if mine:
            with _LOCK:
                _INFLIGHT.pop(key, None)
            ev.set()
