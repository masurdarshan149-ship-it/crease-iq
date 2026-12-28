"""Real-world validation: one locked, auditable record per real match and stage, scored once the result is known.

Each record keeps everything needed to judge the call later: the exact time (with time zone), the app, model and
data versions (with file fingerprints), both XIs with the record each player was matched to, the score, ground,
pitch and dew, and each model's own number (plus a trial "challenger" model's, when one is installed).

Rules (Batch 3, Dec 2026):
  - The first prediction of a match and stage locks it. Repeats go to the attempts log and never change it.
  - Records can't be changed or deleted (database triggers), and each carries a fingerprint chained to the one before,
    so an edit made outside the app shows up (chain_ok in the report).
  - Origin: genuine (desktop app, the match not finished anywhere the app can see), practice (test copies or marked
    practice) or reconstructed (made after the result was known). Only genuine records count in the headline.
  - Results come from Cricsheet first, then CricketData's saved results (no extra calls), then results you typed in
    (kept, but out of the headline until an official source agrees). Shortened and no-result matches are left out;
    an innings-break score that doesn't match the real one is reported as a score mismatch.
  - The report: accuracy (with a 95% range), log loss, Brier score and calibration for IPL, T20I and ODI, by stage,
    for the app's number, each model's own number and the challenger on the same matches.

Storage: data/validation.sqlite3 (test copies: <history name>_validation.sqlite3, always practice).
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import sqlite3
import subprocess
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
COMPETITIONS = ("IPL", "T20I", "ODI")
STAGES = ("pre_match", "innings_break")
STAGE_LABEL = {"pre_match": "Before the match", "innings_break": "Innings break"}
VARIANTS = ("app", "first_innings", "chase_start", "challenger", "previous_model")  # shown, each model's own, new / previous win model
PAIR_MIN = 30  # paired matches needed before the report says either win model is better (and only if the range is clear)
ORIGINS = ("genuine", "practice", "reconstructed", "legacy")
SOURCE_RANK = {"cricsheet": 0, "cricketdata": 1, "manual": 2}
MATCH_WINDOW = (-1, 2)  # a result counts for a record made from 1 day before the match to 2 days after (time zones)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS records (
    id INTEGER PRIMARY KEY, match_key TEXT NOT NULL, stage TEXT NOT NULL, origin TEXT NOT NULL,
    created_at TEXT NOT NULL, day TEXT NOT NULL, competition TEXT NOT NULL, format TEXT NOT NULL,
    batting TEXT NOT NULL, chasing TEXT NOT NULL, p_app REAL NOT NULL, probs TEXT NOT NULL,
    versions TEXT NOT NULL, inputs TEXT NOT NULL, prev_hash TEXT NOT NULL, row_hash TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS one_per_match ON records(match_key, stage, origin);
CREATE TRIGGER IF NOT EXISTS records_locked_update BEFORE UPDATE ON records
    BEGIN SELECT RAISE(ABORT, 'validation records are locked'); END;
CREATE TRIGGER IF NOT EXISTS records_locked_delete BEFORE DELETE ON records
    BEGIN SELECT RAISE(ABORT, 'validation records are locked'); END;
CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY, record_id INTEGER, match_key TEXT, stage TEXT, origin TEXT, created_at TEXT,
    p_app REAL, note TEXT
);
CREATE TABLE IF NOT EXISTS outcomes (
    record_id INTEGER NOT NULL, source TEXT NOT NULL, winner TEXT, batted_first TEXT, total INTEGER,
    wickets INTEGER, shortened INTEGER NOT NULL DEFAULT 0, no_result INTEGER NOT NULL DEFAULT 0, played TEXT,
    checked_at TEXT NOT NULL, PRIMARY KEY (record_id, source)
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS notes (id INTEGER PRIMARY KEY, match_key TEXT, kind TEXT, value INTEGER, at TEXT);
"""
_HASHED = ("match_key", "stage", "origin", "created_at", "day", "competition", "format", "batting", "chasing",
           "p_app", "probs", "versions", "inputs")


PAIR_REASONS = {"previous_missing": "Previous model unavailable", "new_missing": "New model unavailable",
                "identity_uncertain": "Model identity uncertain", "invalid": "Invalid probability"}


def _prob(x: Any) -> float | None:
    """A usable probability (a finite number from 0 to 1), else None. NaN, infinity, text and booleans are refused."""
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    x = float(x)
    return x if math.isfinite(x) and 0.0 <= x <= 1.0 else None


PAIR_LABELS = {"challenger": "new_t20i", "previous_model": "previous"}  # the "model" stored with each number


def _label_contradicts(probs: dict[str, Any]) -> bool:
    """A stored "model" label that names a different model than its slot. No label (before Batch 18.1) is fine."""
    return any(isinstance(probs.get(k), dict) and probs[k].get("model") not in (None, want) for k, want in PAIR_LABELS.items())


def pair_status(rec: dict[str, Any]) -> tuple[tuple[float, float] | None, str | None]:
    """((previous win model, new T20I model), None) when this record holds an independent number from EACH model for
    the same match state, else (None, reason) with a PAIR_REASONS key.

    Batch 18.1: which model made a number is decided only from what was stored for that purpose, never from the
    numbers themselves. "challenger" is always the new model's own number; "previous_model" is always the previous
    model's own number (kept since Batch 17 while the new model was shown, and since Batch 18 always). Without
    "previous_model" there is no genuine previous-model number: "first_innings" is the number the app showed, which may
    be the new model's own number rounded (0.6123 v 0.612345) or have the dew call in it, so it is never used here. Two
    real numbers that happen to be equal still pair. Missing numbers are never rebuilt with today's model."""
    probs = rec.get("probs") or {}
    if _label_contradicts(probs):
        return None, "identity_uncertain"
    ch = probs.get("challenger")
    if not isinstance(ch, dict) or ch.get("p") is None:
        return None, "new_missing"
    new = _prob(ch.get("p"))
    if new is None:
        return None, "invalid"
    prev_d = probs.get("previous_model")
    if isinstance(prev_d, dict) and prev_d.get("p") is not None:
        prev = _prob(prev_d.get("p"))
        return ((prev, new), None) if prev is not None else (None, "invalid")
    # no previous-model number: since Batch 18 "model_shown" says which model the app used; before it, nobody knows
    return None, ("previous_missing" if (rec.get("inputs") or {}).get("model_shown") else "identity_uncertain")


def model_pair(rec: dict[str, Any]) -> tuple[float, float] | None:
    """(previous, new) or None: see pair_status."""
    return pair_status(rec)[0]


# ---------------------------------------------------------------------------------------------- where and what
def is_test_copy() -> bool:
    return bool(os.environ.get("CRICKET_HISTORY_PATH")) and not os.environ.get("CREASE_VALIDATION_PATH")


def database_path() -> Path:
    configured = os.environ.get("CREASE_VALIDATION_PATH")
    if configured:
        return Path(configured)
    hist = os.environ.get("CRICKET_HISTORY_PATH")
    if hist:  # a test copy keeps its own file, and everything in it is practice
        return Path(hist).with_name(Path(hist).stem + "_validation.sqlite3")
    return DATA / "validation.sqlite3"


def competition(mode: str, fmt: str) -> str:
    return "IPL" if mode == "ipl" else "ODI" if str(fmt).lower() == "odi" else "T20I"


def _team(name: str) -> str:
    from . import ml_model

    return ml_model._team_key(str(name or ""))


def match_key(comp: str, fmt: str, a: str, b: str, day: str) -> str:
    return f"{comp}|{str(fmt).lower()}|{'~'.join(sorted((_team(a), _team(b))))}|{day}"


def _canon(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)


# ---------------------------------------------------------------------------------------------- versions
_FILE_HASH: dict[str, tuple[tuple[int, int], str]] = {}


def file_hash(path: Path) -> str | None:
    """sha256 of a model file (first 16 hex), cached until the file changes."""
    try:
        st = path.stat()
    except OSError:
        return None
    stamp = (st.st_mtime_ns, st.st_size)
    got = _FILE_HASH.get(str(path))
    if got and got[0] == stamp:
        return got[1]
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    _FILE_HASH[str(path)] = (stamp, h.hexdigest()[:16])
    return _FILE_HASH[str(path)][1]


_APP_VERSION: dict[str, str | None] = {}


def app_version() -> str | None:
    """The app's Git commit (None in the online copy, which has no Git folder)."""
    if "v" not in _APP_VERSION:
        try:
            out = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"], capture_output=True,
                                 text=True, timeout=5)
            _APP_VERSION["v"] = (out.stdout.strip() or None) if out.returncode == 0 else None
        except (OSError, subprocess.SubprocessError):
            _APP_VERSION["v"] = None
    return _APP_VERSION["v"]


def versions() -> dict[str, Any]:
    from . import chase_model, ipl_models, ml_model

    info = ml_model.model_info() or {}
    chase = chase_model._load() or {}
    store = (ml_model.load_store() or {}).get("store") or {}
    try:
        published = json.loads((DATA / "cricsheet_check.json").read_text(encoding="utf-8")).get("files")
    except (OSError, ValueError):
        published = None
    out = {
        "app": app_version(),
        "win_model": {"trained_at": info.get("trained_at"), "chosen": info.get("chosen"), "file": file_hash(ml_model.MODEL_PATH)},
        "chase_model": {"trained_at": chase.get("trained_at"), "file": file_hash(DATA / "ml" / "chase_model.joblib")},
        "ipl_models": {name: file_hash(path) for name, path in ipl_models.MODELS.items()} if ipl_models.ready() else None,
        "data": {"through": info.get("data_through"), "matches": store.get("built_from_matches"),
                 "store_file": file_hash(ml_model.STORE_PATH), "cricsheet_published": published},
    }
    ch = ml_model.challenger_info()
    if ch:
        out["challenger"] = ch
    return out


# ---------------------------------------------------------------------------------------------- database
def _connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=5)
    db.row_factory = sqlite3.Row
    db.executescript(_SCHEMA)
    return db


def _row_hash(prev: str, content: dict[str, Any]) -> str:
    return hashlib.sha256((prev + _canon({k: content[k] for k in _HASHED})).encode("utf-8")).hexdigest()


def _insert(db: sqlite3.Connection, content: dict[str, Any]) -> int:
    last = db.execute("SELECT row_hash FROM records ORDER BY id DESC LIMIT 1").fetchone()
    prev = last["row_hash"] if last else ""
    row = {**content, "prev_hash": prev, "row_hash": _row_hash(prev, content)}
    cols = (*_HASHED, "prev_hash", "row_hash")
    cur = db.execute(f"INSERT INTO records ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                     [row[c] for c in cols])
    return int(cur.lastrowid)


def lock(path: Path, *, now: datetime, stage: str, mode: str, fmt: str, batting: str, chasing: str, origin: str,
         p_app: float, probs: dict[str, Any], inputs: dict[str, Any], version: dict[str, Any] | None = None) -> dict[str, Any]:
    """Lock the first prediction of this match and stage (for this origin). Returns {"id", "locked": True if this call
    made the record, False if one already existed (then only the attempt is logged)}. Probabilities are for `batting`."""
    if stage not in STAGES or origin not in ORIGINS:
        raise ValueError("unknown stage or origin")
    if not (batting and chasing and _team(batting) != _team(chasing)) or not 0 <= p_app <= 1:
        return {"id": None, "locked": False, "skipped": True}
    day = now.date().isoformat()
    comp = competition(mode, fmt)
    key = match_key(comp, fmt, batting, chasing, day)
    when = now.isoformat(timespec="seconds")
    with closing(_connect(path)) as db, db:
        _import_legacy(db)
        found = db.execute("SELECT id FROM records WHERE match_key=? AND stage=? AND origin=?", (key, stage, origin)).fetchone()
        if found:
            db.execute("INSERT INTO attempts (record_id, match_key, stage, origin, created_at, p_app, note) VALUES (?,?,?,?,?,?,?)",
                       (found["id"], key, stage, origin, when, p_app, "repeat: the locked record is kept"))
            return {"id": found["id"], "locked": False}
        content = {"match_key": key, "stage": stage, "origin": origin, "created_at": when, "day": day,
                   "competition": comp, "format": str(fmt).lower(), "batting": batting, "chasing": chasing,
                   "p_app": round(float(p_app), 6), "probs": _canon(probs), "versions": _canon(version or versions()),
                   "inputs": _canon(inputs)}
        rid = _insert(db, content)
        db.execute("INSERT INTO attempts (record_id, match_key, stage, origin, created_at, p_app, note) VALUES (?,?,?,?,?,?,?)",
                   (rid, key, stage, origin, when, p_app, "locked"))
        return {"id": rid, "locked": True}


def _import_legacy(db: sqlite3.Connection) -> None:
    """The innings-break trial's forecasts (Nov-Dec 2026) come across once, as "legacy": made before the result, but
    without XIs, ground or data version, so they are reported apart from the headline."""
    if db.execute("SELECT 1 FROM meta WHERE key='legacy_imported'").fetchone():
        return
    from . import innings_trial

    old = DATA / "innings_break_trial.sqlite3"
    rows = []
    if not is_test_copy() and not os.environ.get("CREASE_VALIDATION_PATH") and old.is_file():
        try:
            with closing(sqlite3.connect(f"{old.resolve().as_uri()}?mode=ro", uri=True, timeout=2)) as src:
                src.row_factory = sqlite3.Row
                rows = src.execute("SELECT * FROM forecasts ORDER BY captured_at, rowid").fetchall()
        except sqlite3.Error:
            rows = []
    seen = set()
    for r in rows:
        fmt = "odi" if r["competition"] == "ODI" else "t20"
        key = match_key(r["competition"], fmt, r["batting"], r["chasing"], r["day"])
        if key in seen:  # one per match, the earliest
            continue
        seen.add(key)
        when = datetime.fromtimestamp(r["captured_at"]).astimezone().isoformat(timespec="seconds")
        _insert(db, {"match_key": key, "stage": "innings_break", "origin": "legacy", "created_at": when, "day": r["day"],
                     "competition": r["competition"], "format": fmt, "batting": r["batting"], "chasing": r["chasing"],
                     "p_app": round(float(r["blend"]), 6),
                     "probs": _canon({"first_innings": r["first_innings"], "chase_start": r["chase_start"]}),
                     "versions": _canon({"win_model": {"trained_at": r["win_version"]}, "chase_model": {"trained_at": r["chase_version"]}}),
                     "inputs": _canon({"runs": r["runs"], "wickets": r["wickets"], "balls": r["balls"],
                                       "from": innings_trial.__name__})})
    db.execute("INSERT OR REPLACE INTO meta VALUES ('legacy_imported', ?)", (str(len(seen)),))


def records(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    with closing(_connect(path)) as db, db:
        _import_legacy(db)
        out = []
        for r in db.execute("SELECT * FROM records ORDER BY id"):
            d = dict(r)
            for k in ("probs", "versions", "inputs"):
                d[k] = json.loads(d[k])
            out.append(d)
        return out


def chain_ok(path: Path) -> bool:
    """Every record's fingerprint still matches its content and the record before it."""
    if not path.is_file():
        return True
    with closing(_connect(path)) as db:
        prev = ""
        for r in db.execute("SELECT * FROM records ORDER BY id"):
            d = dict(r)
            if d["prev_hash"] != prev or d["row_hash"] != _row_hash(prev, d):
                return False
            prev = d["row_hash"]
    return True


# ---------------------------------------------------------------------------------------------- origin
def origin_for(payload: dict[str, Any], comp: str, fmt: str, batting: str, chasing: str, day: date,
               finished: set | None = None) -> str:
    """genuine / practice / reconstructed for a prediction being made now."""
    if is_test_copy() or payload.get("practice"):
        return "practice"
    if payload.get("reconstructed") or payload.get("saved_from") == "replay":
        return "reconstructed"
    if finished is None:
        finished = _finished()
    teams = frozenset((_team(batting), _team(chasing)))
    f = str(fmt).lower()
    if any(((day + timedelta(days=d)).isoformat(), f, teams) in finished for d in (-1, 0, 1)):
        return "reconstructed"  # the result is already known to the app
    return "genuine"


def _finished() -> set:
    from . import innings_trial

    try:
        return innings_trial._finished_fixtures()
    except Exception:  # noqa: BLE001 - no result lists: nothing is known to be finished
        return set()


# ---------------------------------------------------------------------------------------------- results
def _result_lists() -> tuple[list[dict[str, Any]], list[dict[str, Any]], str | None]:
    from . import tracking

    try:
        archived, latest = tracking._results()
    except Exception:  # noqa: BLE001
        archived, latest = [], None
    try:
        totals = tracking.first_innings_totals()
    except Exception:  # noqa: BLE001
        totals = []
    by_key: dict[tuple, dict[str, Any]] = {}
    for t in totals:
        by_key[(t["date"], t["format"], frozenset((_team(t["bat"]), _team(t["chase"]))))] = t
    cs = []
    for m in archived:
        teams = frozenset((_team(m.get("team1")), _team(m.get("team2"))))
        t = by_key.get((m.get("date"), m.get("format"), teams)) or {}
        cs.append({"source": "cricsheet", "date": m.get("date"), "format": m.get("format"), "teams": teams,
                   "winner": m.get("winner") or t.get("winner"), "batted_first": m.get("batted_first") or t.get("bat"),
                   "total": t.get("total"), "wickets": t.get("wickets"),
                   "shortened": bool(t.get("method")) or "D/L" in str(m.get("margin") or "") or "DLS" in str(m.get("margin") or ""),
                   "no_result": not (m.get("winner") or t.get("winner"))})
    live = tracking._live()
    cd = [{"source": "cricketdata", "date": m.get("date"), "format": m.get("format"),
           "teams": frozenset((_team(m.get("team1")), _team(m.get("team2")))), "winner": m.get("winner"),
           "batted_first": None, "total": None, "wickets": None, "shortened": bool(m.get("shortened")),
           "no_result": not m.get("winner")} for m in live]
    return cs, cd, latest


def _manual(history: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    out = []
    for e in history or []:
        actual = e.get("actual")
        if isinstance(actual, str):
            try:
                import ast
                actual = ast.literal_eval(actual)
            except (ValueError, SyntaxError):
                actual = None
        if not isinstance(actual, dict) or not actual.get("winner") or "Replay" in str(actual.get("note") or ""):
            continue
        out.append({"source": "manual", "date": str(e.get("timestamp") or "")[:10], "format": str(e.get("format") or "").lower(),
                    "teams": frozenset((_team(e.get("batting_first_team")), _team(e.get("chasing_team")))),
                    "winner": actual["winner"], "batted_first": None, "total": None, "wickets": None,
                    "shortened": False, "no_result": False})
    return out


def verify(path: Path, history: list[dict[str, Any]] | None = None, now: datetime | None = None) -> int:
    """Look up results for records that don't have one from each source yet. Returns how many were added."""
    if not path.is_file():
        return 0
    cs, cd, _latest = _result_lists()
    pool = {"cricsheet": cs, "cricketdata": cd, "manual": _manual(history)}
    checked = (now or datetime.now().astimezone()).isoformat(timespec="seconds")
    added = 0
    with closing(_connect(path)) as db, db:
        _import_legacy(db)
        have = {(r["record_id"], r["source"]) for r in db.execute("SELECT record_id, source FROM outcomes")}
        for r in db.execute("SELECT id, day, format, batting, chasing FROM records").fetchall():
            day = date.fromisoformat(r["day"])
            teams = frozenset((_team(r["batting"]), _team(r["chasing"])))
            window = {(day + timedelta(days=d)).isoformat() for d in range(MATCH_WINDOW[0], MATCH_WINDOW[1] + 1)}
            for source, results in pool.items():
                if (r["id"], source) in have:
                    continue
                hits = [m for m in results if m["teams"] == teams and m["format"] == r["format"] and m["date"] in window]
                if not hits:
                    continue
                m = min(hits, key=lambda x: abs((date.fromisoformat(x["date"]) - day).days))
                db.execute("INSERT OR IGNORE INTO outcomes VALUES (?,?,?,?,?,?,?,?,?,?)",
                           (r["id"], source, m["winner"], m["batted_first"], m["total"], m["wickets"],
                            int(m["shortened"]), int(m["no_result"]), m["date"], checked))
                added += 1
    return added


def judge(rec: dict[str, Any], outcomes: list[dict[str, Any]]) -> dict[str, Any]:
    """What a record's result is: status ok / provisional / waiting / shortened / no_result / score_mismatch /
    manual_only, and won (did `batting` win)."""
    if not outcomes:
        return {"status": "waiting", "won": None, "source": None}
    best = min(outcomes, key=lambda o: SOURCE_RANK.get(o["source"], 9))
    if best["no_result"] or not best["winner"]:
        return {"status": "no_result", "won": None, "source": best["source"]}
    if best["shortened"]:
        return {"status": "shortened", "won": None, "source": best["source"]}
    won = _team(best["winner"]) == _team(rec["batting"])
    if best["source"] == "manual":
        return {"status": "manual_only", "won": won, "source": "manual"}
    official = [o for o in outcomes if o["source"] != "manual" and o["winner"]]
    if len({_team(o["winner"]) for o in official}) > 1:
        note = "sources disagree on the winner (Cricsheet used)"
    else:
        note = None
    score_checked = False
    if rec["stage"] == "innings_break" and best["source"] == "cricsheet" and best["total"] is not None:
        inp = rec["inputs"]
        same_side = best["batted_first"] is None or _team(best["batted_first"]) == _team(rec["batting"])
        if not same_side or inp.get("runs") != best["total"] or inp.get("wickets") != best["wickets"]:
            return {"status": "score_mismatch", "won": won, "source": "cricsheet",
                    "note": f"entered {inp.get('runs')}/{inp.get('wickets')}, real first innings "
                            f"{best['total']}/{best['wickets']} by {best['batted_first']}"}
        score_checked = best["batted_first"] is not None  # score, wickets AND the side batting first all matched
    status = "ok" if best["source"] == "cricsheet" or rec["stage"] == "pre_match" else "provisional"
    # "verified" = good enough for the official previous v new verdict: both stages need Cricsheet (Batch 18.2; a
    # CricketData-only winner before the match is status "ok" for ordinary accuracy, but awaits verification here).
    # Innings break: Cricsheet must also match the first innings you typed (score, wickets, side).
    verified = status == "ok" and best["source"] == "cricsheet" and (rec["stage"] != "innings_break" or score_checked)
    return {"status": status, "won": won, "source": best["source"], "note": note, "verified": verified}


# ---------------------------------------------------------------------------------------------- report
def _wilson(right: int, n: int) -> tuple[float, float]:
    if not n:
        return (0.0, 0.0)
    z, p = 1.96, right / n
    c = (p + z * z / (2 * n)) / (1 + z * z / n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (round(100 * (c - h), 1), round(100 * (c + h), 1))


def metrics(samples: list[tuple[float, int]]) -> dict[str, Any]:
    """samples: (probability for the side, 1 if that side won)."""
    n = len(samples)
    if not n:
        return {"n": 0}
    right = sum((p >= 0.5) == bool(w) for p, w in samples)
    eps = 1e-4
    loss = -sum(math.log(min(1 - eps, max(eps, p)) if w else 1 - min(1 - eps, max(eps, p))) for p, w in samples) / n
    brier = sum((p - w) ** 2 for p, w in samples) / n
    bins = []
    for lo, hi in ((50, 60), (60, 70), (70, 80), (80, 90), (90, 101)):
        cell = [(max(p, 1 - p), int((p >= 0.5) == bool(w))) for p, w in samples if lo <= 100 * max(p, 1 - p) < hi]
        if cell:
            bins.append({"band": f"{lo}–{min(hi, 100)}%", "n": len(cell), "said": round(100 * sum(c for c, _ in cell) / len(cell), 1),
                         "happened": round(100 * sum(r for _, r in cell) / len(cell), 1)})
    ece = sum(b["n"] * abs(b["said"] - b["happened"]) for b in bins) / n
    lo, hi = _wilson(right, n)
    return {"n": n, "right": right, "accuracy": round(100 * right / n, 1), "lo": lo, "hi": hi,
            "log_loss": round(loss, 4), "brier": round(brier, 4), "calibration": bins, "calibration_gap": round(ece, 1)}


def _paired(a: list[float], b: list[float], won: list[int], draws: int = 2000) -> dict[str, Any]:
    """New (b) minus previous (a) win model on the same matches: accuracy, log loss and Brier differences with 95%
    bootstrap ranges (log loss / Brier below zero = the new model did better), and a verdict that only names a
    better model when there are PAIR_MIN matches and the log-loss range is clear of zero."""
    import random

    n = len(won)
    if n < 2:
        return {"n": n, "verdict": "too_few"}
    eps = 1e-4

    def ll(p: float, w: int) -> float:
        p = min(1 - eps, max(eps, p))
        return -math.log(p if w else 1 - p)

    d_ll = [ll(b[i], won[i]) - ll(a[i], won[i]) for i in range(n)]
    d_br = [(b[i] - won[i]) ** 2 - (a[i] - won[i]) ** 2 for i in range(n)]
    rng = random.Random(7)

    def boot(d: list[float]) -> tuple[float, float]:
        means = sorted(sum(d[rng.randrange(n)] for _ in range(n)) / n for _ in range(draws))
        return (round(means[int(0.025 * draws)], 4), round(means[int(0.975 * draws) - 1], 4))

    ra = [int((p >= 0.5) == bool(w)) for p, w in zip(a, won)]
    rb = [int((p >= 0.5) == bool(w)) for p, w in zip(b, won)]
    d_acc = [100.0 * (rb[i] - ra[i]) for i in range(n)]
    ll_range = boot(d_ll)
    if n < PAIR_MIN:
        verdict = "too_few"
    elif ll_range[1] < 0:
        verdict = "new_better"
    elif ll_range[0] > 0:
        verdict = "previous_better"
    else:
        verdict = "no_clear_difference"
    acc_range = boot(d_acc)  # winners picked: a separate question from probability quality (log loss / Brier)
    if n < PAIR_MIN:
        acc_verdict = "too_few"
    elif acc_range[0] > 0:
        acc_verdict = "new_more_accurate"
    elif acc_range[1] < 0:
        acc_verdict = "previous_more_accurate"
    else:
        acc_verdict = "no_clear_difference"
    return {"n": n, "log_loss_diff": round(sum(d_ll) / n, 4), "log_loss_range": ll_range,
            "brier_diff": round(sum(d_br) / n, 4), "brier_range": boot(d_br),
            "right_previous": sum(ra), "right_new": sum(rb),
            "accuracy_previous": round(100 * sum(ra) / n, 1), "accuracy_new": round(100 * sum(rb) / n, 1),
            "accuracy_diff": round(sum(d_acc) / n, 1), "accuracy_range": acc_range, "accuracy_verdict": acc_verdict,
            "right_current": sum(ra), "right_challenger": sum(rb),  # older names, same numbers
            "verdict": verdict, "min_for_verdict": PAIR_MIN}


VERDICT_TEXT = {"too_few": "Insufficient verified matches", "no_clear_difference": "No clear difference yet",
                "new_better": "New model has better probability quality", "previous_better": "Previous model has better probability quality"}
_RESULT_EXCLUDED = {"score_mismatch": "Score mismatch", "manual_only": "Only your typed result",
                    "shortened": "Shortened match", "no_result": "No result / abandoned", "marked_practice": "Marked practice"}


def _count_comparison(info: dict[str, dict[str, Any]], rec: dict[str, Any], j: dict[str, Any]) -> None:
    """Batch 18.1: per competition and stage, the genuine records that could be compared and why each is not (yet) in
    the official verdict: awaiting verification (provisional, or a result without the score check), or excluded (no
    fair pair, or a result that can't be used). Provisional right counts are kept for information only."""
    pair, why = pair_status(rec)
    for comp in ("All", rec["competition"]):
        g = info.setdefault(f"{comp}|{rec['stage']}", {"awaiting": 0, "excluded": {}, "provisional": {"n": 0, "right_previous": 0, "right_new": 0}})
        reason = PAIR_REASONS[why] if pair is None else _RESULT_EXCLUDED.get(j["status"])
        if reason:
            g["excluded"][reason] = g["excluded"].get(reason, 0) + 1
        elif j["status"] in ("ok", "provisional") and j["won"] is not None and not j.get("verified"):
            g["awaiting"] += 1
            pv = g["provisional"]
            pv["n"] += 1
            pv["right_previous"] += int((pair[0] >= 0.5) == bool(j["won"]))
            pv["right_new"] += int((pair[1] >= 0.5) == bool(j["won"]))


def report(path: Path, history: list[dict[str, Any]] | None = None, refresh: bool = True) -> dict[str, Any]:
    if refresh:
        try:
            verify(path, history)
        except Exception:  # noqa: BLE001 - the report still shows what is known
            pass
    recs = records(path)
    outs: dict[int, list[dict[str, Any]]] = {}
    if recs:
        with closing(_connect(path)) as db:
            for o in db.execute("SELECT * FROM outcomes"):
                outs.setdefault(o["record_id"], []).append(dict(o))
    counts = {o: 0 for o in ORIGINS}
    status_counts: dict[str, int] = {}
    groups: dict[str, dict[str, dict[str, list]]] = {}
    legacy: list[tuple[float, int]] = []
    pairs: dict[str, list] = {}
    cmp_info: dict[str, dict[str, Any]] = {}
    rows_out = []
    marked = _practice_notes(path) if recs else {}
    try:  # the newest match in the downloaded data: a record still without a result well before it had no real match
        from . import tracking
        latest = tracking._results()[1] or ""
    except Exception:  # noqa: BLE001
        latest = ""
    for rec in recs:
        counts[rec["origin"]] = counts.get(rec["origin"], 0) + 1
        j = judge(rec, outs.get(rec["id"], []))
        if j["status"] == "waiting" and latest and (date.fromisoformat(rec["day"]) + timedelta(days=4)).isoformat() < latest:
            j = {**j, "status": "no_match"}  # no real match between these teams around that day
        if rec["origin"] == "genuine" and marked.get(rec["match_key"]):
            j = {**j, "status": "marked_practice"}  # you marked it as practice after it was locked (counted below)
        rows_out.append({"id": rec["id"], "day": rec["day"], "stage": rec["stage"], "origin": rec["origin"],
                         "competition": rec["competition"], "batting": rec["batting"], "chasing": rec["chasing"],
                         "p_app": rec["p_app"], "status": j["status"], "won": j["won"], "source": j["source"],
                         "note": j.get("note"), "created_at": rec["created_at"]})
        if rec["origin"] in ("genuine", "legacy"):
            status_counts[j["status"]] = status_counts.get(j["status"], 0) + 1
        if rec["origin"] == "genuine" and (rec["probs"].get("challenger") is not None or rec["probs"].get("previous_model") is not None):
            _count_comparison(cmp_info, rec, j)
        if j["status"] not in ("ok", "provisional") or j["won"] is None:
            continue
        won = int(j["won"])
        if rec["origin"] == "legacy":
            legacy.append((rec["p_app"], won))
            continue
        if rec["origin"] != "genuine":
            continue
        probs = {"app": rec["p_app"], **{k: v for k, v in rec["probs"].items() if isinstance(v, (int, float))}}
        for k in ("challenger", "previous_model"):  # nested {"p": ..., "compare_with": ...}
            nested = rec["probs"].get(k)
            if isinstance(nested, dict) and isinstance(nested.get("p"), (int, float)):
                probs[k] = nested["p"]
        pair = model_pair(rec)
        for comp in ("All", rec["competition"]):
            g = groups.setdefault(comp, {}).setdefault(rec["stage"], {})
            for variant, p in probs.items():
                if variant in VARIANTS:
                    g.setdefault(variant, []).append((float(p), won))
            if pair is not None and j.get("verified"):  # only verified results count toward the official verdict
                pairs.setdefault(f"{comp}|{rec['stage']}", []).append((pair[0], pair[1], won))
    out_groups = {comp: {stage: {v: metrics(s) for v, s in g.items()} for stage, g in stages.items()}
                  for comp, stages in groups.items()}
    challenger = {k: _paired([a for a, _, _ in v], [b for _, b, _ in v], [w for _, _, w in v]) for k, v in pairs.items()}
    for k, info in cmp_info.items():  # counts beside each verdict; provisional results are shown, never counted
        c = challenger.setdefault(k, _paired([], [], []))
        c.update(awaiting=info["awaiting"], excluded=info["excluded"], excluded_n=sum(info["excluded"].values()),
                 provisional=info["provisional"])
    for c in challenger.values():
        c.setdefault("awaiting", 0); c.setdefault("excluded", {}); c.setdefault("excluded_n", 0)
        c["verdict_text"] = VERDICT_TEXT.get(c.get("verdict"), VERDICT_TEXT["too_few"])
    return {"path": str(path.name), "chain_ok": chain_ok(path), "recorded": counts, "status": status_counts,
            "groups": out_groups, "challenger": challenger, "legacy": metrics(legacy),
            "records": list(reversed(rows_out))[:60], "competitions": COMPETITIONS, "stages": STAGE_LABEL}


def mark_history(path: Path, items: list[dict[str, Any]]) -> None:
    """History: e["locked"] = "locked" on the save that made a genuine record, "repeat" on later saves of the same
    match and stage (they never change the record)."""
    if not path.is_file() or not items:
        return
    made: dict[tuple[str, str], str] = {}
    for rec in records(path):
        if rec["origin"] == "genuine":
            made[(rec["match_key"], rec["stage"])] = rec["created_at"][:19].replace("T", " ")
    if not made:
        return
    for e in items:
        stage, ts = e.get("stage"), str(e.get("timestamp") or "")
        if stage not in STAGES or not ts or not e.get("batting_first_team"):
            continue
        fmt = str(e.get("format") or "").lower()
        key = match_key(competition(str(e.get("mode") or ""), fmt), fmt, e["batting_first_team"], e.get("chasing_team") or "", ts[:10])
        when = made.get((key, stage))
        if when:
            close = abs((datetime.fromisoformat(ts[:19]) - datetime.fromisoformat(when)).total_seconds()) <= 3
            e["locked"] = "locked" if close else "repeat" if ts[:19] > when else None


def note_practice(path: Path, comp: str, fmt: str, a: str, b: str, day: str, practice: bool) -> None:
    """History's "practice run" switch, after a record was locked: logged (never deleted), the latest note wins, and
    the report counts matches taken out this way."""
    if not path.is_file():
        return
    with closing(_connect(path)) as db, db:
        db.execute("INSERT INTO notes (match_key, kind, value, at) VALUES (?, 'practice', ?, ?)",
                   (match_key(comp, fmt, a, b, day), int(practice), datetime.now().astimezone().isoformat(timespec="seconds")))


def _practice_notes(path: Path) -> dict[str, bool]:
    with closing(_connect(path)) as db:
        return {r["match_key"]: bool(r["value"]) for r in db.execute("SELECT match_key, value FROM notes WHERE kind='practice' ORDER BY id")}

