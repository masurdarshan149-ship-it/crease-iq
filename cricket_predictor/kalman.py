"""Kalman-filter (state-space) team ratings: each team's strength is a hidden number that drifts over time, plus how
sure we are of it. Replaced Elo as the win and chase models' team-strength input on 10 Nov 2026
(scripts/kalman_experiment.py: better log loss at every stage, on the 2024 tuning season and on unseen 2025-26).

Units: log-odds of winning. A team's uncertainty grows by DRIFT per day without a game (capped at a year, so an IPL
off-season counts but a five-year gap doesn't explode) and shrinks after each result; unsure teams move more.

Ratings are rebuilt from data/ml/training_rows.csv.gz (the same matches the models learn from) whenever a model is
trained, and the final state is saved to data/ml/kalman_ratings.json for the app.

Between downloads the app also adds newer results it already has from CricketData (men's T20 / ODI, full-length, won
by a side, both teams already rated), in memory only and in date order (newer_results / _live_state). They start the
day after the downloaded data ends, so once a retrain takes them in from Cricsheet they aren't counted twice.
scripts/ratings_lag_experiment.py: ratings even a week old score worse on unseen matches in every season tested.
A check of a past match uses only results from before its day (with as_of(...)), so it never sees its own result.
"""

from __future__ import annotations

import contextvars
import json
import math
from bisect import bisect_left
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any, Iterable

from .once import locked_cache

ROOT = Path(__file__).resolve().parents[1]
ROWS_PATH = ROOT / "data" / "ml" / "training_rows.csv.gz"
STATE_PATH = ROOT / "data" / "ml" / "kalman_ratings.json"

DRIFT = 0.001        # variance added per day without a game (picked on the 2024 tuning season)
START_VAR = 1.0      # a new team's uncertainty (also the ceiling)
MAX_GAP_DAYS = 365
FIRST_DAY = date(1990, 1, 1).toordinal()


def _drifted(var: float, days: int) -> float:
    return min(var + DRIFT * min(max(days, 0), MAX_GAP_DAYS), START_VAR)


def _update(fam: str, ma: float, va: float, mb: float, vb: float, a_won: int, margin: float | None = None,
            params: dict[str, Any] | None = None) -> tuple[float, float, float, float]:
    """One result: the win/loss update (the app's ratings), then, for the margin-aware ratings of the trial model
    (Batch 9 "E", cricket_predictor/margins.py), a second update on the margin against the one the gap led us to
    expect (margin ~ Normal(lam * gap, s2 / w)). margin: signed for side a; None = win/loss only."""
    d = ma - mb
    p = 1.0 / (1.0 + math.exp(-d))
    h = p * (1.0 - p)
    s = h * h * (va + vb) + h
    ka, kb = va * h / s, vb * h / s
    err = float(a_won) - p
    ma, mb = ma + ka * err, mb - kb * err
    va, vb = va * (1.0 - ka * h), vb * (1.0 - kb * h)
    if margin is not None and params:
        lam = params["lam"][fam]
        r = margin - lam * d  # the margin beyond what the pre-match gap led us to expect
        S = lam * lam * (va + vb) + params["s2"][fam] / params["w"]
        ga, gb = va * lam / S, vb * lam / S
        ma, mb = ma + ga * r, mb - gb * r
        va, vb = va * (1.0 - ga * lam), vb * (1.0 - gb * lam)
    return ma, va, mb, vb


def run(matches: Iterable[tuple], margin_params: dict[str, Any] | None = None,
        trail: dict[tuple[str, str], list[list[float]]] | None = None) -> tuple[dict[Any, tuple[float, float]], dict[str, dict[str, list[float]]]]:
    """matches: (match_id, day ordinal, fam, batting-first team, chasing team, 1 if batting first won[, margin]),
    oldest first. With margin_params, the 7th item (signed margin for the side batting first, or None) also moves the
    ratings (the trial model's margin-aware ratings); without, results are win/loss only (the app's ratings).

    trail: an empty dict to also get every team's rating after each of its matches, {(fam, team): [[mean, var, day], ...]}.

    Returns the pre-match (rating gap bat - chase, uncertainty) per match and the final state {fam: {team: [mean, var, day]}}.
    """
    mean: dict[tuple[str, str], float] = {}
    var: dict[tuple[str, str], float] = {}
    last: dict[tuple[str, str], int] = {}
    out: dict[Any, tuple[float, float]] = {}
    for item in matches:
        match_id, day, fam, bat, chase, bat_won = item[:6]
        a, b = (fam, bat), (fam, chase)
        for t in (a, b):
            if t not in mean:
                mean[t], var[t], last[t] = 0.0, START_VAR, day
            else:
                var[t] = _drifted(var[t], day - last[t])
                last[t] = day
        d = mean[a] - mean[b]
        out[match_id] = (d, math.sqrt(var[a] + var[b]))
        margin = item[6] if margin_params is not None and len(item) > 6 else None
        mean[a], var[a], mean[b], var[b] = _update(fam, mean[a], var[a], mean[b], var[b], bat_won, margin, margin_params)
        if trail is not None:
            for t in (a, b):
                trail.setdefault(t, []).append([round(mean[t], 5), round(var[t], 6), day])
    state: dict[str, dict[str, list[float]]] = {}
    for (fam, team), m in mean.items():
        state.setdefault(fam, {})[team] = [round(m, 5), round(var[(fam, team)], 6), last[(fam, team)]]
    return out, state


def _read_training_matches() -> list[tuple]:
    import pandas as pd

    cols = ["match_id", "date", "fam", "batting_team", "chasing_team", "label_batting_first_won"]
    df = pd.read_csv(ROWS_PATH, usecols=cols)
    first = df.sort_values(["date", "match_id"]).groupby("match_id", sort=False).first().reset_index()
    return [(r.match_id, date.fromisoformat(str(r.date)[:10]).toordinal(), r.fam, r.batting_team, r.chasing_team,
            int(r.label_batting_first_won)) for r in first.itertuples(index=False)]


def from_training_rows(save: bool = False) -> dict[Any, tuple[float, float]]:
    """Per-match pre-match ratings for every match in the training rows (optionally saving the final state)."""
    seq = _read_training_matches()
    per_match, state = run(seq)
    if save:
        STATE_PATH.write_text(json.dumps({"drift": DRIFT, "start_var": START_VAR, "teams": state}), encoding="utf-8")
        load_state.cache_clear()
    return per_match


def add_columns(df, per_match: dict[Any, tuple[float, float]]):
    """kal_diff / kal_unc columns for a frame of match states (by match_id)."""
    df["kal_diff"] = df["match_id"].map(lambda i: per_match.get(i, (0.0, 0.0))[0])
    df["kal_unc"] = df["match_id"].map(lambda i: per_match.get(i, (0.0, math.sqrt(2 * START_VAR)))[1])
    return df


@locked_cache
def load_state() -> dict[str, Any]:
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


# the day a check of a past match is "on": only results from before it count (None = today, every result known)
_AS_OF: contextvars.ContextVar[int | None] = contextvars.ContextVar("kalman_as_of", default=None)


@contextmanager
def as_of(day: str | int | None):
    """Ratings as they stood on the morning of `day` ('2026-12-05' or a day number) inside this block."""
    if isinstance(day, str):
        try:
            day = date.fromisoformat(day[:10]).toordinal()
        except ValueError:
            day = None
    token = _AS_OF.set(day)
    try:
        yield
    finally:
        _AS_OF.reset(token)


# Teams Cricsheet doesn't publish (Afghanistan: none of its matches are in the downloads, checked 20 Dec 2026), so they
# have no rating of their own. Instead of the default 0 (far below every full member in T20s) they start at the
# average of peer teams' current ratings, with the uncertainty at its ceiling so the model treats it as a guess. Newer
# CricketData results then move it like any other rating (newer_results). The app shows a note for these teams.
STAND_IN: dict[str, tuple[str, ...]] = {"Afghanistan": ("Bangladesh", "Sri Lanka", "West Indies")}


def _with_stand_ins(teams: dict[str, dict[str, list[float]]]) -> dict[str, dict[str, list[float]]]:
    """The saved ratings plus a stand-in for each STAND_IN team that has none (peers' average, full uncertainty)."""
    end = _data_end(teams)
    out = teams
    for team, peers in STAND_IN.items():
        for fam, table in teams.items():
            got = [table[p][0] for p in peers if p in table]
            if team in table or not got:
                continue
            if out is teams:
                out = {f: dict(t) for f, t in teams.items()}
            out[fam][team] = [round(sum(got) / len(got), 5), START_VAR, end]
    return out


def stand_in(fam: str, team: str) -> bool:
    """True when this team's rating is a stand-in (no matches of its own in the downloaded data)."""
    return team in STAND_IN and team not in (load_state().get("teams", {}).get(fam) or {})


def _data_end(teams: dict[str, dict[str, list[float]]]) -> int:
    return max((int(v[2]) for t in teams.values() for v in t.values()), default=0)


def newer_results(teams: dict[str, dict[str, list[float]]] | None = None) -> list[tuple[int, str, str, str, int, str]]:
    """CricketData results after the downloaded data ends that the ratings can take in, oldest first:
    (day, fam, team1, team2, 1 if team1 won, match id). Only rated teams, so a new side or an odd spelling can't
    start a rating of its own."""
    from . import live_results
    from .ml_model import _team_key

    teams = _with_stand_ins(load_state().get("teams", {})) if teams is None else teams
    end = _data_end(teams)
    out, seen = [], set()
    try:
        matches = live_results.load().get("matches", [])
    except Exception:  # noqa: BLE001 - an extra: the downloaded ratings work on their own
        return []
    for m in matches:
        fam, t1, t2 = m.get("format"), _team_key(str(m.get("team1") or "")), _team_key(str(m.get("team2") or ""))
        win = _team_key(str(m.get("winner") or ""))
        if (fam not in ("t20", "odi") or m.get("result") != "won" or m.get("shortened") or m.get("women")
                or " women" in f" {m.get('team1')} {m.get('team2')}".lower() or m.get("id") in seen
                or win not in (t1, t2) or t1 == t2 or t1 not in teams.get(fam, {}) or t2 not in teams.get(fam, {})):
            continue
        try:
            day = date.fromisoformat(str(m.get("date") or "")[:10]).toordinal()
        except ValueError:
            continue
        if day > end:
            seen.add(m.get("id"))
            out.append((day, fam, t1, t2, int(win == t1), str(m.get("id") or "")))
    return sorted(out)


_LIVE: dict[Any, Any] = {}
# set while a finished match is predicted again (own_result.py): only then are the ratings of a day inside the downloaded
# data rebuilt; the checks of past matches keep working exactly as they did
_REBUILD: contextvars.ContextVar[bool] = contextvars.ContextVar("kalman_rebuild", default=False)
_MORNINGS: dict[Any, dict[tuple[str, str], list[list[float]]]] = {}


def _state_on(day: int, params: dict[str, Any] | None = None) -> dict[str, dict[str, list[float]]]:
    """The ratings from the downloaded matches before `day` only. The saved ratings are the ones after its last match, so
    for a day inside the data they would hold that day's own results (28 Dec 2026). The matches are gone through once
    per data update, keeping each team's rating after every match; a day then just looks up the last one before it."""
    key = (ROWS_PATH.stat().st_mtime_ns, params is not None)
    if key not in _MORNINGS:
        trail: dict[tuple[str, str], list[list[float]]] = {}
        run(margin_sequence(params) if params else _read_training_matches(), params, trail)
        _MORNINGS[key] = trail
    state: dict[str, dict[str, list[float]]] = {}
    for (fam, team), steps in _MORNINGS[key].items():
        i = bisect_left(steps, day, key=lambda step: step[2])
        if i:
            state.setdefault(fam, {})[team] = steps[i - 1]
    return state


def _live_state(day: int | None, margin: bool = False) -> dict[str, dict[str, list[float]]]:
    """The saved ratings plus the newer results from before `day` (all of them for None), worked out once per change.
    margin=True: the trial model's margin-aware ratings (load_margin_state), whose newer results also use the margin
    when a scorecard of the match is saved (none is fetched for this); otherwise win/loss only."""
    from . import live_results

    saved_all = load_margin_state() if margin else load_state()
    saved = saved_all.get("teams", {})
    params = saved_all.get("params") if margin else None
    try:
        stamp = live_results.CACHE_PATH.stat().st_mtime_ns
    except OSError:
        stamp = 0
    key = (id(saved), stamp, day, margin, _REBUILD.get())
    if key in _LIVE:
        return _LIVE[key]
    if day is not None and _REBUILD.get() and FIRST_DAY < day <= _data_end(saved) and ROWS_PATH.exists():  # a day inside the data (day 1: no date known)
        _LIVE[key] = _with_stand_ins(_state_on(day, params))
        return _LIVE[key]
    base = _with_stand_ins(saved)
    extra = [r for r in newer_results(base) if day is None or r[0] < day]
    if not extra:
        state = base
    else:
        state = {fam: dict(t) for fam, t in base.items()}
        texts = _margin_texts() if params else {}
        for d, fam, t1, t2, won, mid in extra:
            (ma, va, la), (mb, vb, lb) = state[fam][t1], state[fam][t2]
            va, vb = _drifted(va, d - int(la)), _drifted(vb, d - int(lb))
            m = None
            if params and mid in texts:
                from . import margins

                m = margins.from_scorecard(live_results.scorecard(mid), fam, won, texts[mid], params)
            ma, va, mb, vb = _update(fam, ma, va, mb, vb, won, m, params)
            state[fam][t1] = [ma, va, d]
            state[fam][t2] = [mb, vb, d]
    if len(_LIVE) > 64:
        _LIVE.clear()
    _LIVE[key] = state
    return state


def _margin_texts() -> dict[str, str]:
    """CricketData result id -> its margin text ('25 runs', '7 wkts')."""
    from . import live_results

    try:
        return {str(m.get("id")): str(m.get("margin") or "") for m in live_results.load().get("matches", [])}
    except Exception:  # noqa: BLE001
        return {}


# ---- the trial model's margin-aware ratings (Batch 9): same filter, plus each result's margin v the expected margin
MARGIN_STATE_PATH = ROOT / "data" / "ml" / "kalman_margin_ratings.json"


@locked_cache
def load_margin_state() -> dict[str, Any]:
    try:
        return json.loads(MARGIN_STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def margin_sequence(params: dict[str, Any], rows_path: Path = ROWS_PATH, before: str | None = None) -> list[tuple]:
    """Every rated match (as from_training_rows) with its signed margin under these settings, oldest first."""
    from . import margins

    seq = margins.sequence(rows_path, before=before)
    ms = margins.margins_for(seq, params)
    return [(r.match_id, date.fromisoformat(str(r.date)[:10]).toordinal(), r.fam, r.batting_team, r.chasing_team,
             int(r.label_batting_first_won), m) for r, m in zip(seq.itertuples(index=False), ms)]


def build_margin_state(params: dict[str, Any], rows_path: Path = ROWS_PATH, save: bool = True) -> dict[Any, tuple[float, float]]:
    """Margin-aware ratings for every training match (pre-match gap, uncertainty), optionally saving the final state."""
    per_match, state = run(margin_sequence(params, rows_path), params)
    if save:
        tmp = MARGIN_STATE_PATH.with_name(MARGIN_STATE_PATH.name + ".tmp")
        tmp.write_text(json.dumps({"drift": DRIFT, "start_var": START_VAR, "params": params, "teams": state}), encoding="utf-8")
        tmp.replace(MARGIN_STATE_PATH)
        load_margin_state.cache_clear()
    return per_match


def margin_gap(fam: str, bat: str, chase: str, day: int | None = None) -> tuple[float, float] | None:
    """(margin-aware rating gap bat - chase, uncertainty) for the trial model, like gap(); None if not built."""
    if not load_margin_state().get("teams"):
        return None
    when = day if day is not None else _AS_OF.get()
    state = _live_state(when, margin=True)
    today = when or date.today().toordinal()

    def one(team):
        e = (state.get(fam) or {}).get(team)
        return (e[0], _drifted(e[1], today - int(e[2]))) if e else (0.0, START_VAR)
    a, b = one(bat), one(chase)
    return a[0] - b[0], math.sqrt(a[1] + b[1])


def team_rating(fam: str, team: str, day: int | None = None) -> tuple[float, float] | None:
    """(rating, uncertainty variance) for a team today (drift since its last game added); None if never seen.
    Includes the newer CricketData results (inside as_of(...), only those from before that day)."""
    when = day if day is not None else _AS_OF.get()
    entry = (_live_state(when).get(fam) or {}).get(team)
    if not entry:
        return None
    m, v, last = entry
    return m, _drifted(v, (when or date.today().toordinal()) - int(last))


def gap(fam: str, bat: str, chase: str, day: int | None = None) -> tuple[float, float]:
    """(rating gap bat - chase, uncertainty) for a match today, the same way training measured it."""
    a = team_rating(fam, bat, day) or (0.0, START_VAR)
    b = team_rating(fam, chase, day) or (0.0, START_VAR)
    return a[0] - b[0], math.sqrt(a[1] + b[1])
