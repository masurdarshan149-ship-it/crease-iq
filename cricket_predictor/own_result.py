"""A match's own result must never help to predict that match.

The team ratings take in new results as soon as CricketData has them (kalman.newer_results). That is right for the next
match, but a match predicted again after it was over was then predicted with its own result: on 28 Dec 2026 Brisbane Heat
198/8 v Adelaide Strikers was 52% Adelaide before the result and 51% Brisbane a minute after it came in.
Every call on the page (Predict, the preview, Live chase) therefore asks day_of() first. If the app already has the
result of that very match, the ratings are the ones from the morning of its day (kalman.as_of), so the answer is the
same as before the result, and the save is marked "after_result": History shows it but doesn't count it.
"""

from __future__ import annotations

import functools
import logging
from contextlib import nullcontext
from contextvars import ContextVar
from datetime import date, datetime, timedelta
from typing import Any, Callable

NEXT_DAY_UNTIL = 15  # o'clock: until then a match dated yesterday can still be the one on the page; later it is the next one
SAME_SCORE_DAYS = 45  # this long after a match, the same teams, batting side, total and wickets still mean that match
_DAY: ContextVar[str | None] = ContextVar("own_result_day", default=None)


def current() -> str | None:
    """The day of the match being predicted when its result is already known, else None."""
    return _DAY.get()


def _finished(fam: str, bat: str, chase: str, since: str) -> list[tuple[str, str | None, int | None, int | None]]:
    """(day, side batting first, its total, its wickets) of the finished matches between these two teams since that day:
    CricketData's results (with the first innings when the scorecard is saved) and the downloaded files."""
    from . import live_results, ml_model, tracking

    key, out = ml_model._team_key, []
    for m in tracking._live():
        day = str(m.get("date") or "")[:10]
        if (day < since or (m.get("format") or "t20") != fam or (not m.get("winner") and m.get("result") != "tie")
                or {key(str(m.get("team1") or "")), key(str(m.get("team2") or ""))} != {bat, chase}):
            continue
        first = ((live_results.scorecard(str(m.get("id"))) or {}).get("innings") or [{}])[0]
        side = key(str(first.get("title") or ""))
        out.append((day, side if side in (bat, chase) else None, first.get("runs"), first.get("wickets")))
    # (read at start-up and after each update by tracking.warm_totals; a prediction never waits for it)
    for r in tracking._TOTALS.get("rows") or []:
        if str(r["date"]) >= since and r["format"] == fam and {key(str(r["bat"])), key(str(r["chase"]))} == {bat, chase}:
            out.append((str(r["date"])[:10], key(str(r["bat"])), r["total"], r.get("wickets")))
    return out


def day_of(fam: str, bat: str, chase: str, total: int | None = None, wickets: int | None = None,
           now: datetime | None = None) -> str | None:
    """The day ("2026-12-28") of the match on the page if the app already has its result, else None.
    total / wickets: how the first innings ended, when that is known. The same two teams today, or yesterday until the
    afternoon (a night match, or one dated the day before where it was played), are that match, unless yesterday's first
    innings was a different one. Older than that, it takes the same side batting first, the same total and the same wickets."""
    from . import ml_model

    b, c = ml_model._team_key(bat), ml_model._team_key(chase)
    now = now or datetime.now()
    today, best = now.date(), None
    for day, side, runs, wk in _finished(fam, b, c, (today - timedelta(days=SAME_SCORE_DAYS)).isoformat()):
        try:
            gap = (today - date.fromisoformat(day)).days
        except ValueError:
            continue
        known = total is not None and side is not None and runs is not None
        same = known and side == b and int(runs) == int(total) and (wickets is None or wk is None or int(wk) == int(wickets))
        if same or gap <= 0 or (gap == 1 and not known and now.hour < NEXT_DAY_UNTIL):
            best = max(best or day, day)
    return best


def _page_match(app: Any, payload: dict[str, Any], kind: str) -> str | None:
    from . import webapp

    mode = app._mode_key(payload.get("mode"))
    fmt = payload.get("format") if payload.get("format") in webapp.FORMAT_MAX_BALLS else getattr(getattr(webapp, "_LEAGUE", None), "FAM", "t20")
    bank = app._team_bank(mode)
    bat, chase = ((bank.get(str(payload.get(k) or "")) or {}).get("name") for k in ("batting", "chasing"))
    if not bat or not chase:
        return None
    total = wickets = None
    if kind == "par":  # the score-by-wickets table is for either innings
        kind = "chase" if payload.get("kind") == "chase" else "first"
    if kind == "chase":
        total = max(0, int(payload.get("target") or 1) - 1)
        wickets = payload.get("first_wickets")
    elif kind == "first":
        lost = max(0, min(10, int(payload.get("wickets") or 0)))
        if webapp._stage_of(webapp._clean_overs(payload.get("overs"), fmt), lost, fmt) == "innings_break":
            total, wickets = int(payload.get("runs") or 0), lost
    return day_of(fmt, bat, chase, total, None if wickets in (None, "") else int(wickets))


def left_out(kind: str) -> Callable:
    """For a call on the page: work it out without the match's own result (see above). kind: "first", "chase", "pre", "par"."""
    def wrap(fn: Callable) -> Callable:
        @functools.wraps(fn)
        def run(app: Any, payload: dict[str, Any]) -> dict[str, Any]:
            from . import chase_model, kalman

            if kalman._AS_OF.get() is not None:  # inside a check of a past match, or a call already set here
                return fn(app, payload)
            try:
                day = _page_match(app, payload, kind)
            except Exception:  # noqa: BLE001 - the prediction still works as it did
                logging.getLogger(__name__).warning("Could not check whether this match is over", exc_info=True)
                day = None
            if not day:
                return fn(app, payload)
            held = getattr(chase_model, "held_out_for", None)  # (main app: the copy that never saw this match)
            token, exact = _DAY.set(day), kalman._REBUILD.set(True)
            try:
                with kalman.as_of(day), held(day) if held else nullcontext():
                    out = fn(app, payload)
            finally:
                _DAY.reset(token)
                kalman._REBUILD.reset(exact)
            return {**out, "after_result": day} if isinstance(out, dict) else out
        return run
    return wrap
