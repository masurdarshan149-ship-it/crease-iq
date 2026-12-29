"""The pitch report record: every match you gave a pitch report for, in one plain text file (29 Dec 2026).

For each match: the full report, what the app read from it, the ground's par, the report's own number, the par used, the
score the app expected and what the team really made. The top of the file says which number was closest on average, so the
rule for choosing the par (pitch_report.par_to_use) can be judged on real matches later.

pitch_reports.txt is written again from your saves each time History is loaded; nothing in your saves is changed.
pitch_reports_full.json keeps the full words of every report as you gave it (a save keeps only the first 600 letters)."""

from __future__ import annotations

import json
import logging
import os
import re
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from . import pitch_report

LOCK = threading.Lock()
KEEP = 600        # letters of a report kept in a save: how the two are matched
ENOUGH = 30       # matches before the averages say much
LINE = "=" * 78


def folder(app) -> Path:
    """Next to the saves: data/ (main app), data/<league>/ (the other apps), or beside a test copy's own history file."""
    root = Path(app.HISTORY_PATH).parent
    return root / "data" if not os.environ.get("CRICKET_HISTORY_PATH") and (root / "data").is_dir() else root


def _write(path: Path, data: bytes) -> None:
    if path.exists() and path.read_bytes() == data:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}-{threading.get_ident()}.tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def _full(app) -> dict[str, Any]:
    path = folder(app) / "pitch_reports_full.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))  # a broken file raises: it is never written over with an empty one


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def keep(app, read: dict[str, Any], par: float | None) -> dict[str, Any]:
    """Called for each report you give: keep its full words. Never stops the report from being read."""
    try:
        text = _clean(read.get("text"))
        if len(text) >= 15 and not getattr(app, "PUBLIC", False):
            with LOCK:
                full = _full(app)
                old = full.get(text[:KEEP].strip()) or {}
                full[text[:KEEP].strip()] = {"text": text, "first_read": old.get("first_read") or f"{datetime.now():%Y-%m-%d %H:%M}",
                                             "ground_par": round(par) if par else None, "par_use": read.get("par_use")}
                _write(folder(app) / "pitch_reports_full.json", json.dumps(full, ensure_ascii=False, indent=1).encode("utf-8"))
    except Exception:  # noqa: BLE001 - an extra; the report is read without it
        logging.getLogger(__name__).warning("Pitch report not kept", exc_info=True)
    return read


def _total(e: dict[str, Any]) -> int | None:
    done = e.get("type") == "chase" or e.get("stage") == "innings_break"
    m = re.match(r"\d+", str(e.get("first_innings_score") or ""))
    return int(m.group()) if done and m and int(m.group()) else None


def rows(app, items: list[dict[str, Any]], base_par) -> list[dict[str, Any]]:
    """One row per match with a pitch report, newest first."""
    from . import tracking

    full = _full(app)
    groups: dict[str, list[dict[str, Any]]] = {}
    for e in items:
        if not (e.get("auto") or e.get("is_practice") or e.get("after_result")):
            groups.setdefault(e.get("match_key") or tracking.match_key(e), []).append(e)
    out = []
    for saves in groups.values():
        saves.sort(key=lambda e: str(e.get("timestamp", "")))
        with_report = [e for e in saves if (e.get("setup") or {}).get("pitch_report")]
        if not with_report:
            continue
        e, setup = with_report[-1], with_report[-1]["setup"]
        short = _clean(setup["pitch_report"])
        kept = full.get(short[:KEEP].strip()) or {}
        ground = kept.get("ground_par") or base_par(e)
        fmt = str(setup.get("format") or e.get("format") or "t20").lower()
        read = pitch_report.read(kept.get("text") or short, ground, "odi" if fmt == "odi" else "t20")
        pitch = setup.get("pitch") or e.get("pitch") or "balanced"
        used = setup.get("par")
        if not used and ground:
            from . import settings
            used = round(ground * settings.pitch_multiplier(pitch))
        told = next((f for f in (((s.get("forecast") or {}).get("before") or {}).get("mid") for s in saves) if f), None)
        made = next((t for t in map(_total, reversed(saves)) if t), None)
        res = next((s["outcome"] for s in reversed(saves) if (s.get("outcome") or {}).get("status") in ("right", "wrong", "no_result")), {})
        last = saves[-1]
        out.append({
            "date": str(e.get("match_date") or e.get("timestamp") or "")[:10], "format": fmt.upper(),
            "batting": e.get("batting_first_team"), "chasing": e.get("chasing_team"), "ground": next((s["venue"] for s in reversed(saves) if s.get("venue")), "not kept"),
            "report": kept.get("text") or short, "cut": not kept and len(short) >= KEEP - 5,
            "pitch": pitch_report.LABELS.get(pitch, pitch), "dew": pitch_report.DEW_LABELS.get(setup.get("dew") or "none", "No effect"),
            "read_as": read["pitch_label"], "ground_par": round(ground) if ground else None, "ground_now": not kept.get("ground_par"),
            "report_par": read["stated_par"], "par_used": round(used) if used else None,
            "expected": round(told) if told else None, "made": made, "pick": last.get("predicted_winner"),
            "winner": res.get("winner"), "status": res.get("status"),
        })
    return sorted(out, key=lambda r: r["date"], reverse=True)


GUESSES = (("ground_par", "The ground's usual par"), ("report_par", "The report's own number"), ("par_used", "The par the app used"),
           ("expected", "The score the app expected"))


def summary(data: list[dict[str, Any]]) -> list[str]:
    out = []
    for fmt in sorted({r["format"] for r in data}, reverse=True):
        done = [r for r in data if r["format"] == fmt and r["made"]]
        if not done:
            continue
        name = "ONE-DAY" if fmt == "ODI" else fmt
        out.append(f"{name}: {len(done)} match{'es' if len(done) != 1 else ''} with a finished first innings. How far each number was from the real score, on average:")
        for key, label in GUESSES:
            miss = [r["made"] - r[key] for r in done if r[key]]
            if not miss:
                out.append(f"   {label:<28} none yet")
                continue
            lean = sum(miss) / len(miss)
            out.append(f"   {label:<28} {sum(map(abs, miss)) / len(miss):3.0f} runs away   ({len(miss)} match{'es' if len(miss) != 1 else ''}; teams made {abs(lean):.0f} {'more' if lean >= 0 else 'less'} than it on average)")
        if len(done) < ENOUGH:
            out.append(f"   Too few to be sure yet: wait for about {ENOUGH} matches before changing anything.")
        out.append("")
    return out


def _wrap(text: str, width: int = 76) -> list[str]:
    import textwrap
    return textwrap.wrap(text, width) or [""]


def render(data: list[dict[str, Any]], title: str) -> str:
    out = [LINE, f"PITCH REPORT RECORD: {title}", LINE, "Every match you gave a pitch report for, newest first. The app writes this file by itself",
           "when it opens your History, so anything typed in here is replaced.", ""]
    out += summary(data) or ["No match here has a finished first innings yet.", ""]
    for r in data:
        diff = lambda v: "" if not (v and r["made"]) else f"   (real score was {abs(r['made'] - v)} {'more' if r['made'] > v else 'less'})" if r["made"] != v else "   (exactly right)"
        num = lambda v: "not known" if v is None else str(v)
        out += [LINE, f"{r['date']}  {r['batting']} v {r['chasing']}  ({r['format']})", f"Ground: {r['ground']}", "", "PITCH REPORT YOU GAVE" + (" (only the first part was kept before 29 Dec 2026)" if r["cut"] else "")]
        out += [f"   {x}" for x in _wrap(r["report"])]
        out += ["", "WHAT THE APP USED", f"   Pitch: {r['pitch']}   Second innings: {r['dew']}"]
        if r["read_as"] != r["pitch"]:
            out.append(f"   (today's reader would say: {r['read_as']})")
        out += ["", "NUMBERS", f"   Ground's usual par:   {num(r['ground_par'])}{diff(r['ground_par'])}{'   [as it is today]' if r['ground_now'] and r['ground_par'] else ''}",
                f"   Report's own number:  {'none in the report' if not r['report_par'] else str(r['report_par']) + diff(r['report_par'])}",
                f"   Par used:             {num(r['par_used'])}{diff(r['par_used'])}",
                f"   Score app expected:   {num(r['expected'])}{diff(r['expected'])}",
                f"   TEAM REALLY MADE:     {r['made'] or 'not known yet'}", ""]
        won = {"right": f"{r['winner']} won. The app picked {r['pick']}: right.", "wrong": f"{r['winner']} won. The app picked {r['pick']}: wrong.",
               "no_result": "No result."}.get(r["status"], f"Not known yet. The app picked {r['pick']}.")
        out += [f"RESULT: {won}", ""]
    return "\n".join(out) + "\n"


def update(app, items: list[dict[str, Any]], base_par, title: str) -> Path | None:
    """Write pitch_reports.txt again (only when something changed). Not online, where nothing is kept."""
    if getattr(app, "PUBLIC", False):
        return None
    path = folder(app) / "pitch_reports.txt"
    with LOCK:
        data = rows(app, items, base_par)
        if data or path.exists():
            _write(path, render(data, title).replace("\n", "\r\n").encode("utf-8-sig"))
    return path if data else None
