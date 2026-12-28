"""Squads and playing XIs you save: kept for that team until you save new ones (28 Dec 2026).

A squad fetched from CREX or Cricinfo (or a list you paste) stays that team's squad, and the XI you last set is ready for
the team's next match. One entry per team and format, in one small file per app (per league in the league apps). Nothing
here touches the match data, the models or the saved predictions."""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

KINDS = ("squad", "xi")
_lock = threading.Lock()


def path() -> Path:
    if os.environ.get("CREASE_SAVED_TEAMS_PATH"):
        return Path(os.environ["CREASE_SAVED_TEAMS_PATH"])
    try:
        from . import league
        folder, tag = league.DATA_DIR, f"_{league.CODE}"
    except ImportError:  # the main app: one file, its modes keep IPL and internationals apart
        folder, tag = Path(__file__).resolve().parents[1] / "data", ""
    hist = os.environ.get("CRICKET_HISTORY_PATH")
    if hist:  # a test copy keeps its own
        return Path(hist).with_name(Path(hist).stem + f"{tag}_saved_teams.json")
    return Path(folder) / "saved_teams.json"


def load() -> dict[str, Any]:
    try:
        d = json.loads(path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def of(mode: str, code: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
    """{"squad": {"t20": {...}, "odi": {...}}, "xi": {...}} for one team (empty when nothing is saved)."""
    d = load() if data is None else data
    return {k: ((d.get(k) or {}).get(mode) or {}).get(code) or {} for k in KINDS}


def put(kind: str, mode: str, code: str, fmt: str, value: dict[str, Any] | None) -> dict[str, Any] | None:
    """Save (it replaces the one before) or, with None, forget. Returns what was saved, with the time it was saved."""
    if kind not in KINDS:
        raise ValueError("Nothing to save.")
    with _lock:
        p = path()
        d = load()
        if not d and p.exists() and p.stat().st_size > 2:  # unreadable: keep a copy rather than write over it
            p.replace(p.with_suffix(".broken"))
        teams = d.setdefault(kind, {}).setdefault(mode, {}).setdefault(code, {})
        if value is None:
            teams.pop(fmt, None)
        else:
            teams[fmt] = value = {**value, "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(p)
    return value


def only_squad(players: list[dict[str, Any]], mode: str, code: str, fmt: str) -> list[dict[str, Any]]:
    """These players without the ones outside the squad you saved for this team and format (all of them if none is saved)."""
    names = set((of(mode, code)["squad"].get(fmt) or {}).get("names") or [])
    mine = [p for p in players if p.get("name") in names]
    return mine if len(mine) >= 11 else players
