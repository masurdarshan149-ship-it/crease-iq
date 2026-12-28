"""The result of a match, read from its finished live chase.

The live chase knows who won as soon as the target is passed, the last wicket falls or the balls run out, but History
went on saying "Waiting for result" until the match data arrived or the result was set by hand (27 Dec 2026). Two ways in:
- a chase saved after its last ball says it all in its score (saved);
- a chase tapped to the end without saving it leaves the result on the saves of that match (mark).
A result you set yourself, and the real one from the match data, always win over this one (tracking.enrich).
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

FULL_OVERS = {"ODI": 50}  # 20 for T20 (and 20 sets of 5 in The Hundred)
_SCORE = re.compile(r"\s*(\d+)/(\d+)\s*\((\d+)")


def result(bat: str, chase: str, target: int, runs: int, wickets: int, balls_done: bool) -> dict[str, Any] | None:
    """{"winner", "margin"} of a chase that is over (winner None: scores level), or None while it is still going on."""
    if runs >= target:
        left = 10 - wickets
        return {"winner": chase, "margin": f"{left} wicket{'' if left == 1 else 's'}" if left > 0 else ""}
    if wickets < 10 and not balls_done:
        return None
    short = target - 1 - runs
    if short == 0:
        return {"winner": None, "margin": ""}
    return {"winner": bat, "margin": f"{short} run{'' if short == 1 else 's'}"}


def words(end: dict[str, Any]) -> str:
    if not end.get("winner"):
        return "scores level"
    return f"{end['winner']} won" + (f" by {end['margin']}" if end.get("margin") else "")


def saved(entry: dict[str, Any]) -> dict[str, Any] | None:
    """The result a saved live chase shows by its own score, when it was saved after the last ball."""
    if entry.get("type") != "chase":
        return None
    m = _SCORE.match(str(entry.get("chase_score") or ""))
    try:
        target = int(entry.get("target") or 0)
    except (TypeError, ValueError):
        return None
    if not m or target < 1:
        return None
    full = FULL_OVERS.get(str(entry.get("format") or "").upper(), 20)
    return result(str(entry.get("batting_first_team") or ""), str(entry.get("chasing_team") or ""), target,
                  int(m[1]), int(m[2]), int(m[3]) >= full)


def of(entry: dict[str, Any]) -> dict[str, Any] | None:
    """The chase result this save knows: noted on it (False: that ending was taken back), else its own final score."""
    noted = entry.get("chase_end")
    if noted is False:
        return None
    return noted if isinstance(noted, dict) else saved(entry)


def _day(entry: dict[str, Any]) -> date | None:
    try:
        return date.fromisoformat(str(entry.get("timestamp"))[:10])
    except ValueError:
        return None


def mark(items: list[dict[str, Any]], bat: str, chase: str, fmt: str, target: int, end: dict[str, Any] | None,
         first_known: bool = False, now: datetime | None = None) -> list[dict[str, Any]]:
    """Note the result on your saves of this match, or take it back (end None: the last ball was undone).
    This match: the same teams in the same order, saved in the last 2 days with this first-innings total. When the total
    was never saved but the page followed the whole first innings (first_known), the saves made today are the match.
    Returns the saves it changed."""
    now = now or datetime.now()
    mine = []
    for e in items:
        made = _day(e)
        if (made and not e.get("auto") and e.get("batting_first_team") == bat and e.get("chasing_team") == chase
                and str(e.get("format") or "").upper() == fmt.upper() and 0 <= (now.date() - made).days <= 2):
            mine.append(e)
    same = [e for e in mine if e.get("stage") not in ("pre_match", "mid_innings")
            and str(e.get("first_innings_score")).split("/")[0].strip() == str(target - 1)]
    changed: list[dict[str, Any]] = []
    if end is None:
        for e in mine:
            if isinstance(e.get("chase_end"), dict) and e["chase_end"].get("target") == target:
                e.pop("chase_end")
                changed.append(e)
        for e in same:
            if e.get("chase_end") is not False and saved(e):
                e["chase_end"] = False
                changed.append(e)
        return changed
    if not same and first_known:
        same = [e for e in mine if _day(e) == now.date()]
    note = {"winner": end["winner"], "margin": end["margin"], "target": target}
    for e in same:
        old = e.get("chase_end")
        if not isinstance(old, dict) or any(old.get(k) != v for k, v in note.items()):
            e["chase_end"] = {**note, "at": now.strftime("%Y-%m-%d %H:%M:%S")}
            changed.append(e)
    return changed
