"""JSON API + static files for the app's page (web/index.html).

main.py serves the page and forwards these routes here (the old server-made pages were removed on 26 Nov 2026):
  GET  /                      new app shell (web/index.html)
  GET  /static/<file>         CSS / JS
  GET  /api/config?mode=ipl   teams, squads, venues, model info
  POST /api/predict           JSON match input -> prediction
  GET  /api/history           recent predictions        POST /api/history/clear
  GET  /api/accuracy          model accuracy report + version history
  GET  /api/status            data + model status       POST /api/retrain
The `app` argument is the running main module (so we reuse its team banks,
form parser and history helpers without importing main.py a second time).
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import threading
import time
from contextlib import nullcontext
from datetime import datetime  # noqa: F811
from pathlib import Path
from types import ModuleType
from typing import Any
from urllib.parse import urlencode

from . import chase_end, chase_fade, own_result
from . import ipl_models, ml_model, settings
from .ml_features import FORMAT_MAX_BALLS

ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = ROOT / "web"
ML_DIR = ROOT / "data" / "ml"
STATIC_TYPES = {".css": "text/css; charset=utf-8", ".js": "application/javascript; charset=utf-8",
                ".svg": "image/svg+xml", ".html": "text/html; charset=utf-8",
                ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".avif": "image/avif",
                ".webmanifest": "application/manifest+json"}

ROLE_LABELS = {"batter": "Batter", "bowler": "Bowler", "all_rounder": "All-rounder", "wicket_keeper": "Keeper"}


# --------------------------------------------------------------------------- static
def static_file(path: str) -> tuple[bytes, str] | None:
    name = path.removeprefix("/static/")
    target = (WEB_DIR / name).resolve()
    if WEB_DIR.resolve() not in target.parents or not target.is_file():
        return None
    return target.read_bytes(), STATIC_TYPES.get(target.suffix, "application/octet-stream")


def index_html() -> bytes:
    return (WEB_DIR / "index.html").read_bytes()


# --------------------------------------------------------------------------- config
def _venue_payload(app: ModuleType, mode: str, code: str, venue: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "code": code, "name": venue["name"], "city": venue.get("city", ""), "country": venue.get("country", ""),
        "matches": venue.get("_matches", 0), "last": venue.get("_last"), "from_data": bool(venue.get("_from_data")),
    }
    for fmt in ("t20", "odi"):
        recent = app._venue_recent_average(venue, fmt)
        out[f"par_{fmt}"] = round(app._venue_average_score(venue, fmt))
        if recent and recent.get("n"):
            raw, shown = recent.get("raw"), out[f"par_{fmt}"]
            eased = raw is not None and abs(round(raw) - shown) >= 2  # (a few games say little, so the model leans on the usual score too)
            out[f"par_{fmt}_note"] = (f"Last {recent['n']} games here, older ones raised to how the IPL scores now (latest {recent['last']})" if recent.get("raised")
                                      else (f"Last {recent['n']} games here averaged {round(raw)}, eased toward the usual score" if eased
                                            else f"Average of last {recent['n']} games here") + f" (latest {recent['last']})")
        elif recent:
            out[f"par_{fmt}_note"] = "No recent games here, so the recent format average is used"
        else:
            out[f"par_{fmt}_note"] = "Preset value"
    return out


XI_SHAPE = (("wicket_keeper", 1), ("batter", 4), ("all_rounder", 2), ("bowler", 4))


def default_xi(squad: list[dict[str, Any]]) -> list[str]:
    """A balanced XI (1 keeper, 4 batters, 2 all-rounders, 4 bowlers) of the most experienced players.

    Squads are listed batters-first, so simply taking the first 11 names gave an XI with no bowlers.
    """
    if any(p.get("season_games") for p in squad):
        return _new_season_xi(squad)
    ranked = sorted(squad, key=lambda p: -(p.get("matches") or 0))  # stable: keeps squad order on ties
    picked: list[str] = []
    for role, count in XI_SHAPE:
        picked += [p["name"] for p in ranked if p["role"] == role][:count]
    for p in ranked:  # fill any role shortfall with the next most experienced players
        if len(picked) >= 11:
            break
        if p["name"] not in picked:
            picked.append(p["name"])
    order = {p["name"]: i for i, p in enumerate(squad)}
    return sorted(picked[:11], key=order.get)


def _new_season_xi(squad: list[dict[str, Any]]) -> list[str]:
    """A likely XI before an IPL side's first match of a season (squads._new_season): the captain, a keeper, then those
    who played most in last season's IPL, with 4 bowlers, an all-rounder and at most 4 overseas players."""
    ranked = sorted(squad, key=lambda p: (not p.get("captain"), -(p.get("season_games") or 0), -(p.get("matches") or 0)))
    keepers = [p for p in ranked if p["role"] == "wicket_keeper"]
    rounders = [p for p in ranked if p["role"] == "all_rounder"]
    picked: list[dict[str, Any]] = []
    for p in ranked[:1] + keepers[:1] + rounders[:1] + ranked:
        bowlers = sum(x["role"] == "bowler" for x in picked)
        full = bowlers >= 4 if p["role"] == "bowler" else len(picked) - bowlers >= 7
        if p in picked or full or (p.get("overseas") and sum(bool(x.get("overseas")) for x in picked) >= 4):
            continue
        picked.append(p)
    order = {p["name"]: i for i, p in enumerate(squad)}
    return sorted((p["name"] for p in picked), key=order.get)


def _custom_par(mode: str) -> dict[str, int | None]:
    """Recent average first-innings score for each format, used for grounds not in the data."""
    loaded = ml_model.load_store()
    groups = (loaded or {}).get("store", {}).get("group_recent", {})
    t20_group = "t20|club" if mode == "ipl" else "t20|international"
    out: dict[str, int | None] = {}
    for fmt, group in (("t20", t20_group), ("odi", "odi|international")):
        value = groups.get(group)
        out[fmt] = round(value) if value else {"t20": 165, "odi": 260}[fmt]
    return out


def _team_default_xi(app: ModuleType, mode: str, code: str | None) -> list[str]:
    preset = app._team_bank(mode).get(code or "")
    if not preset:
        return []
    latest = preset.get("_latest_xi", {}).get("t20", {}).get("xi")
    if latest:
        return latest
    squad = [{**p, "matches": ml_model.player_matches(p["name"], "t20", preset["name"])} for p in preset.get("squad", [])]
    return default_xi(squad)


def config(app: ModuleType, mode: str) -> dict[str, Any]:
    from . import saved_teams

    mode = app._mode_key(mode)
    kept = {} if getattr(app, "PUBLIC", False) else saved_teams.load()  # online each browser keeps its own
    teams = []
    for code, preset in app._team_bank(mode).items():
        squad = []
        for p in preset.get("squad", []):
            matches = ml_model.player_matches(p["name"], "t20", preset["name"])
            squad.append({
                "name": p["name"],
                "role": p["role"],
                "role_label": ROLE_LABELS.get(p["role"], p["role"]),
                "in_data": matches is not None,
                "matches": matches,
                **({"record_matches": {"t20": matches, "odi": ml_model.player_matches(p["name"], "odi", preset["name"])}}
                   if p.get("added") else {}),
                "recent": p.get("recent", True),
                "games": p.get("games", 0),
                **{k: p[k] for k in ("season_games", "overseas", "captain") if p.get(k)},  # a new IPL season's squad
                "added": bool(p.get("added")),  # you added this player (Update squad)
                # usual batting position per format: the Selected XI list starts in this order (the model's guess)
                "pos": {f: ml_model.player_position(p["name"], f, preset["name"]) for f in ("t20", "odi")},
            })
        latest = preset.get("_latest_xi", {})
        balanced = default_xi(squad)
        teams.append({
            "code": code,
            "name": preset["name"],
            "squad": squad,
            "squad_window": preset.get("_window"),
            "season": preset.get("season"),           # IPL: the season this squad list is for
            "new_season": preset.get("_new_season"),  # the same, only while the side has not played in it yet
            "latest_xi": latest,  # {"t20": {"date", "opponent", "venue", "xi"}, "odi": {...}}
            # the XI that actually played most recently (T20), else a balanced pick
            "default_xi": latest.get("t20", {}).get("xi") or balanced,
            "balanced_xi": balanced,
            "saved": saved_teams.of(mode, code, kept),  # the squad and XI you saved, per format
        })
    venues = [_venue_payload(app, mode, code, v) for code, v in app._venue_bank(mode).items()]
    bat, chase = app._default_team_codes(mode)
    info = _model_head()
    return {
        "mode": mode,
        "teams": teams,
        "venues": venues,
        "defaults": {"batting": bat, "chasing": chase, "venue": _home_ground(app, mode, bat)},
        "custom_par": _custom_par(mode),
        "max_balls": FORMAT_MAX_BALLS,
        "model": {
            "available": bool(info),
            "label": ml_model.MODEL_LABELS.get(info.get("chosen", ""), info.get("chosen")),
            "trained_at": info.get("trained_at"),
            "data_through": info.get("data_through"),
        },
    }


# --------------------------------------------------------------------------- predict
def _clean_overs(value: Any, fmt: str) -> float:
    try:
        overs = float(value)
    except (TypeError, ValueError):
        overs = FORMAT_MAX_BALLS.get(fmt, 120) / 6
    whole = int(overs)
    balls = min(5, int(round((overs - whole) * 10)))
    max_overs = FORMAT_MAX_BALLS.get(fmt, 120) // 6
    if whole >= max_overs:
        return float(max_overs)
    return whole + balls / 10


def run_limit(balls: int, fmt: str = "t20") -> int:
    """The most runs taken as a real score after this many balls: 400 in 20 overs, 600 in 50, looser early on. Above
    every innings in the data (the closest came to 86% of it), so it only catches slips (300 in 5 overs, 700 for 170).
    web/app.js has the same limits."""
    overs = balls / 6
    return int(min(20 + 40 * overs, 100 + (10 if fmt == "odi" else 15) * overs))


def score_problem(payload: dict[str, Any]) -> str | None:
    """Why this score can't be right, or None. The model has seen nothing like it, so it would only guess."""
    fmt = "odi" if payload.get("format") == "odi" else "t20"
    try:
        runs, target = int(payload.get("runs") or 0), int(payload.get("target") or 0)
    except (TypeError, ValueError):
        return "The score must be a whole number."
    overs = _clean_overs(payload.get("overs"), fmt)
    balls = int(overs) * 6 + round((overs % 1) * 10)
    if target and target - 1 > run_limit(FORMAT_MAX_BALLS[fmt], fmt):
        return f"A target of {target} isn't realistic in {'an ODI' if fmt == 'odi' else 'T20'}. Check the target."
    if runs > run_limit(balls, fmt):
        return f"{runs} in {overs:g} overs isn't a realistic {'ODI' if fmt == 'odi' else 'T20'} score. Check the runs and overs."
    return None


def whole_pcts(chasing_pct: float, live: bool = False) -> tuple[int, int]:
    """(batting first, chasing) in whole numbers, by the page's rule (whole() in app.js): the chasing side is rounded and
    the other side gets the rest of 100. Rounding each side by itself gave 54% on Live chase for 53% on First innings."""
    chasing = int(chasing_pct + 0.5)
    if live and chasing_pct > 0:  # (0 = even sixes can't win it: chase_model.out_of_reach)
        chasing = min(99, max(1, chasing))  # while the chase is on, nothing else is certain
    return 100 - chasing, chasing


def _at_break(app: ModuleType, payload: dict[str, Any], target: int, fmt: str) -> tuple[dict[str, Any], float]:
    """The innings-break prediction this chase started from and how far its average is from the chase model alone
    (chase_fade.py). ({}, 0) when the page doesn't know how the first innings ended (its wickets and overs)."""
    if payload.get("first_wickets") is None or payload.get("_no_blend"):
        return {}, 0.0
    try:
        brk = predict(app, {**payload, "runs": target - 1, "wickets": int(payload["first_wickets"]),
                            "overs": payload.get("first_overs") or FORMAT_MAX_BALLS[fmt] / 6, "save": False, "_no_agree": True, "_no_warm": True})
    except Exception:  # noqa: BLE001 - the chase model's own number still stands
        logging.getLogger(__name__).warning("Could not work out the innings-break average for the chase", exc_info=True)
        return {}, 0.0
    return (brk, chase_fade.distance(brk["blend"])) if brk.get("blend") else ({}, 0.0)


@own_result.left_out("chase")
def chase(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any]:
    """Live chase: chasing side's win chance from target, runs, wickets and overs."""
    from . import chase_model

    try:
        _warm_par(app, payload, "chase")
    except Exception:  # noqa: BLE001 - only a speed-up
        pass

    mode = app._mode_key(payload.get("mode"))
    fmt = payload.get("format") if payload.get("format") in {"t20", "odi"} else "t20"
    target = max(1, min(800, int(payload.get("target") or 1)))
    runs = max(0, min(800, int(payload.get("runs") or 0)))
    wickets = max(0, min(10, int(payload.get("wickets") or 0)))
    overs = _clean_overs(payload.get("overs"), fmt)
    # the team / venue / XI context is built exactly like a first-innings prediction
    context_payload = {**payload, "runs": target - 1, "wickets": 10, "overs": FORMAT_MAX_BALLS[fmt] / 6, "save": False}
    context, form = _build_context(app, context_payload)
    out = chase_model.predict(context, target, runs, wickets, overs)
    bat, chase_team = context.batting_first_team.name, context.chasing_team.name
    _pk, dew_key = _conditions(payload)
    dew_info = None
    if out["status"] == "live" and not out.get("beyond") and settings.dew_shift(dew_key):
        left = out["equation"]["balls_left"] / FORMAT_MAX_BALLS[fmt]
        shift = settings.dew_shift(dew_key) * left ** 0.5  # full effect at the start, fading to nothing at the end
        before = out["chase_pct"]
        out["chase_pct"] = round(_dew_shift(before / 100, shift) * 100, 2)
        dew_info = {"key": dew_key, "label": DEW[dew_key][0], "chase_pts": round(out["chase_pct"] - before, 1)}
    out["conditions"] = {"dew": dew_info, "pitch": _pk if _pk != "balanced" else None}
    # Before the first ball Live chase shows the same averaged number as the innings break, when the page knows how the
    # first innings ended; the average then fades out over the first half of the chase (chase_fade.py).
    out["blend"], out["fade"] = None, None
    balls, max_balls = out["equation"]["balls"], FORMAT_MAX_BALLS[fmt]
    brk, gap = _at_break(app, payload, target, fmt) if out["status"] == "live" and not out.get("beyond") and chase_fade.weight(balls, max_balls) else ({}, 0.0)
    if brk and runs == 0 and wickets == 0 and balls == 0:
        out["chase_pct"], out["blend"] = brk["blend"]["chasing_pct"], brk["blend"]
    elif brk:
        out["fade"] = {"chase_model": out["chase_pct"], "gone_by": brk["blend"]["gone_by"]}
        out["chase_pct"] = round(chase_fade.carry(out["chase_pct"], gap, balls, max_balls), 2)
    pct = out["chase_pct"]
    if out["status"] == "won":
        verdict, winner = f"{chase_team} have won", chase_team
    elif out["status"] == "lost":
        verdict, winner = f"{bat} have won", bat
    elif out["status"] == "tied":
        verdict, winner = "Scores level: tie (super over)", None
    elif out.get("beyond"):
        verdict, winner = "Out of reach · even sixes can't win it", bat
    else:
        lead = min(99.0, max(pct, 100 - pct))  # while the chase is live, nothing is certain
        verdict = ("Too close to call" if lead < 55 else "Slight edge" if lead < 62 else "Clear favourite" if lead < 75 else "Strong favourite") + f" · {max(whole_pcts(pct, live=True))}% chance"
        winner = chase_team if pct >= 50 else bat
    trust = None
    if out["status"] == "live":
        mb = FORMAT_MAX_BALLS.get(fmt, 120)
        done = (out.get("equation") or {}).get("balls_bowled")
        if done is None:
            done = mb - int((out.get("equation") or {}).get("balls_left") or mb)
        frac = done / mb
        phase = "start" if done <= 0 else "early" if frac <= 0.3 else "middle" if frac <= 0.75 else "late"
        trust = trust_level("chase", phase, mode, max(pct, 100 - pct))
        verdict = verdict_for_trust(verdict, trust)
    if payload.get("save"):
        eq = out["equation"]
        entry = {
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "type": "chase", "format": fmt.upper(),
            "batting_first_team": bat, "chasing_team": chase_team, "first_innings_score": target - 1,
            "chase_score": f"{runs}/{wickets} ({eq['overs_text']})", "target": target,
            "predicted_winner": winner or "Tie", "batting_first_win_probability": round(100 - pct, 2),
            "chasing_win_probability": pct, "confidence": round(abs(pct - 50) * 2, 2),
            "model": f"ML chase ({out.get('model_label', '')})", "mode": mode, "stage": "chase",
            "pitch": _pk, "dew": dew_key, "setup": _setup(payload),
            "trust": trust["level"] if trust else None,  # Strong / Lean / Toss-up when saved (History cheers a right Strong pick)
            "no_call_pct": _no_call_pct(app, payload, "chase"),  # (History: did your pitch / dew call help the pick?)
            "models": _model_stamp(mode=mode),  # which model versions made it (History shows and filters by it)
            **({"after_result": own_result.current()} if own_result.current() else {}),  # (its result was already in)
        }
        with saving(app):
            items = app._read_history()
            items.insert(0, entry)
            app._write_history(items[: app.HISTORY_LIMIT])
            _drop_repeat(app)
    recorded = None  # the page asks for this on the last ball ("note"), or when that ball is undone ("undo")
    if payload.get("chase_end"):
        end = None if out["status"] == "live" else chase_end.result(bat, chase_team, target, runs, wickets, True)
        items, changed = [], []
        if end or payload["chase_end"] == "undo":
            with saving(app):
                items = app._read_history()
                changed = chase_end.mark(items, bat, chase_team, fmt, target, end, first_known=payload.get("first_wickets") is not None)
                if changed:
                    app._write_history(items)
        if end and changed and _shows_chase_end(items, changed, end):
            recorded = chase_end.words(end)
    return {**out, "recorded": recorded, "batting_team": bat, "chasing_team": chase_team, "batting_code": form["batting_first_team_code"],
            "chasing_code": form["chasing_team_code"], "verdict": verdict, "winner": winner, "format": fmt, "trust": trust,
            "data_note": stand_in_note(fmt, bat, chase_team)}


@own_result.left_out("chase")
def chase_scenarios(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any]:
    """'What they need': win chance after the next ball / next over for different outcomes."""
    from . import chase_model

    fmt = payload.get("format") if payload.get("format") in {"t20", "odi"} else "t20"
    target = max(1, min(800, int(payload.get("target") or 1)))
    context, _ = _build_context(app, {**payload, "runs": target - 1, "wickets": 10, "overs": FORMAT_MAX_BALLS[fmt] / 6})
    out = chase_model.scenarios(
        context, target, max(0, int(payload.get("runs") or 0)), max(0, min(10, int(payload.get("wickets") or 0))),
        _clean_overs(payload.get("overs"), fmt),
    )
    _pk, dew_key = _conditions(payload)
    if out.get("live"):  # the same dew call and innings-break average as the live number (chase, above)
        max_balls = FORMAT_MAX_BALLS[fmt]
        balls = chase_model.balls_from_overs(_clean_overs(payload.get("overs"), fmt), max_balls)
        runs, wickets = max(0, int(payload.get("runs") or 0)), max(0, min(10, int(payload.get("wickets") or 0)))
        shift = (settings.dew_shift(dew_key) or 0.0) * max(0.0, 1 - balls / max_balls) ** 0.5
        gap = _at_break(app, payload, target, fmt)[1] if chase_fade.weight(balls, max_balls) else 0.0

        def adj(v: float, r: int, w: int, b: int, digits: int = 1) -> float:
            if r >= target or w >= 10 or b >= max_balls or chase_model.out_of_reach(target - r, max_balls - b):  # already decided: exact
                return v
            return round(chase_fade.carry(_dew_shift(v / 100, shift) * 100 if shift else v, gap, b, max_balls), digits)

        if shift or gap:
            out["now"] = adj(out["now"], runs, wickets, balls, 2)
            for item, (r, w) in zip(out["next_ball"], ((0, 0), (1, 0), (4, 0), (6, 0), (0, 1))):
                item["pct"] = adj(item["pct"], runs + r, wickets + w, balls + 1)
            out["grid"] = {k: [adj(v, runs + r, wickets + int(k), balls + out["over_balls"]) for r, v in zip(out["grid_runs"], row)]
                           for k, row in out["grid"].items()}
            out["runs_for_50"] = next((r for r, p in zip(out["grid_runs"], out["grid"]["0"]) if p >= 50), None)
    return out


def _side_players(app: ModuleType, mode: str, payload: dict[str, Any], side: str) -> list[str]:
    """The ticked XI plus the impact player (IPL), who joins as a 12th name: the model then picks the best
    7 batters and 5 bowlers from all 12, which is exactly the extra depth an impact substitute gives.

    Only from the innings break on (the first innings is over: the innings break and the chase), the way the models
    learned it: training rows count a substitute only from the ball he came in, and most come in at the break.
    Before the match and during the first innings the model sees the starting XI (data leakage audit, 20 Dec 2026)."""
    xi = list(payload.get(f"{side}_xi") or [])[:11] or _team_default_xi(app, mode, payload.get(side))
    impact = payload.get(f"{side}_impact") or {}
    sub = str(impact.get("in") or "").strip() if isinstance(impact, dict) else ""
    fmt = payload.get("format") if payload.get("format") in {"t20", "odi"} else "t20"
    try:
        over = int(payload.get("wickets") or 0) >= 10 or _clean_overs(payload.get("overs"), fmt) >= FORMAT_MAX_BALLS[fmt] // 6
    except (TypeError, ValueError):
        over = True
    if sub and sub not in xi and mode == "ipl" and over:
        xi = xi + [sub]
    return xi


def _attach_crease(payload: dict[str, Any], context: Any) -> None:
    """Batters at the crease from the optional 'At the crease' input (names + balls faced)."""
    out = {}
    for side, key in (("bat", "batting_crease"), ("chase", "chasing_crease")):
        rows = [r for r in (payload.get(key) or []) if isinstance(r, dict) and str(r.get("name") or "").strip()][:2]
        if rows:
            out[side] = [{"name": str(r["name"]).strip(), "balls": (max(0, int(r["balls"])) if r.get("balls") not in (None, "") else None)}
                         for r in rows]
    context.crease = out or None
    context.order = _batting_orders(payload)
    context.first_innings = _first_innings_typed(payload, context)


def _first_innings_typed(payload: dict[str, Any], context: Any) -> dict[str, int | None] | None:
    """The two optional innings-break numbers (powerplay score, wickets in the last overs) for the trial model
    (cricket_predictor/first_innings.py). Left out when empty or impossible (more than the score / wickets)."""
    def num(key: str, most: int) -> int | None:
        v = payload.get(key)
        if v in (None, ""):
            return None
        try:
            n = int(float(v))
        except (TypeError, ValueError):
            return None
        return n if 0 <= n <= most else None
    pp = num("powerplay_runs", max(0, int(context.first_innings_score or 0)))
    late = num("late_wickets", max(0, int(context.wickets_lost or 0)))
    return {"powerplay": pp, "late_wickets": late} if pp is not None or late is not None else None


def _batting_orders(payload: dict[str, Any]) -> dict[str, list[str] | None]:
    """The batting order the user set by dragging the Selected XI (the XI list in that order), per side; None when
    they didn't touch it, so the model keeps guessing from usual positions."""
    out = {}
    for side, key in (("bat", "batting"), ("chase", "chasing")):
        names = [str(n) for n in (payload.get(f"{key}_xi") or [])][:12]
        out[side] = names if payload.get(f"{key}_order_set") and names else None
    return out


def _attach_venue(app: ModuleType, mode: str, code: Any, context: Any) -> None:
    """Tell the model which ground this is (for home advantage and how often batting first wins there)."""
    venue = app._venue_bank(mode).get(str(code or "")) if code else None
    if venue and venue.get("_key"):
        context.venue = {"key": venue["_key"], "kind": venue.get("_kind") or ("club" if mode == "ipl" else "international"),
                         "name": venue.get("name", ""), "city": venue.get("city", "")}


def _build_context(app: ModuleType, payload: dict[str, Any]):
    mode = app._mode_key(payload.get("mode"))
    fmt = payload.get("format") if payload.get("format") in {"t20", "odi"} else "t20"
    payload, _pitch = _apply_pitch(app, mode, fmt, payload)
    form: dict[str, Any] = {
        "mode": mode,
        "format": fmt,
        "venue_code": payload.get("venue") or app._default_venue_code(mode),
        "batting_first_team_code": payload.get("batting"),
        "chasing_team_code": payload.get("chasing"),
        "first_innings_score": max(0, min(700, int(payload.get("runs") or 0))),
        "wickets_lost": max(0, min(10, int(payload.get("wickets") or 0))),
        "overs_faced": _clean_overs(payload.get("overs"), fmt),
        "batting_first_playing": _side_players(app, mode, payload, "batting"),
        "chasing_playing": _side_players(app, mode, payload, "chasing"),
    }
    if str(payload.get("venue") or "").startswith("custom:"):  # a ground that isn't in the data yet
        form["venue_code"] = app._default_venue_code(mode)
        if not payload.get("par"):
            payload = {**payload, "par": _custom_par(mode).get(fmt)}
    if payload.get("par"):
        form["average_first_innings_score"] = float(payload["par"])
    context = app.parse_form_body(urlencode(form, doseq=True).encode("utf-8"))
    _attach_venue(app, mode, payload.get("venue"), context)
    _attach_crease(payload, context)
    return context, form


# ---- conditions you set from the pitch report (not in the match data, so these are sensible settings, not learned)
PITCH = {  # multiplier on the par score
    "balanced": ("Balanced", 1.0), "flat": ("Flat / batting", 1.08), "green": ("Green / grassy", 0.94),
    "dry": ("Dry / turning", 0.93), "slow": ("Slow / low", 0.91),
}
DEW = {  # shift in the chasing side's log-odds: +0.25 is about +6 points in a 50/50 match
    "none": ("No effect", 0.0), "light": ("Light dew", 0.12), "heavy": ("Heavy dew", 0.25),
    "slowing": ("Pitch will slow down / no dew", -0.17),
}


def _conditions(payload: dict[str, Any]) -> tuple[str, str]:
    pitch = payload.get("pitch") if payload.get("pitch") in PITCH else "balanced"
    dew = payload.get("dew") if payload.get("dew") in DEW else "none"
    return pitch, dew


def _apply_pitch(app: ModuleType, mode: str, fmt: str, payload: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """A typed par always wins; otherwise the venue's par is scaled by the pitch you chose."""
    pitch, _ = _conditions(payload)
    if pitch == "balanced" or payload.get("par"):
        return payload, None
    code = str(payload.get("venue") or "")
    if code.startswith("custom:"):
        base = _custom_par(mode).get(fmt)
    else:
        venue = app._venue_bank(mode).get(code)
        base = round(app._venue_average_score(venue, fmt)) if venue else None
    if not base:
        return payload, None
    par = round(base * settings.pitch_multiplier(pitch))
    return {**payload, "par": par}, {"key": pitch, "label": PITCH[pitch][0], "par_from": base, "par": par}


def _no_call_pct(app: ModuleType, payload: dict[str, Any], kind: str) -> float | None:
    """The chasing side's chance for this same prediction with the pitch Balanced and no dew call: kept with a save that
    used a call, so History can show whether the calls helped the pick. None when no call was made (or it fails)."""
    pitch, dew = _conditions(payload)
    if pitch == "balanced" and dew == "none":
        return None
    neutral = {**payload, "pitch": "balanced", "dew": "none", "save": False, "_no_agree": True, "_no_warm": True}
    try:
        r = chase(app, neutral) if kind == "chase" else predict(app, neutral)
        return r.get("chase_pct") if kind == "chase" else r.get("chasing_pct")
    except Exception:  # noqa: BLE001 - an extra; the save works without it
        return None


_CALLS_CACHE: dict[str, tuple[float | None, float | None]] = {}


def conditions_check(app: ModuleType) -> dict[str, Any]:
    """History card "Did your pitch & dew calls help the pick?": every settled save of yours that used a pitch or dew
    call, its pick with the call against the same prediction without it. A save made since 19 Dec 2026 keeps both
    numbers (same model); an older one is worked out again with today's model, both ways, once per run of the app.
    A match saved several times with the same setup counts once."""
    items, _ = _with_model_checks(app)
    stamp = "|".join(str(p.stat().st_mtime) for p in (ML_DIR / "win_model.joblib", ML_DIR / "chase_model.joblib", ipl_models.PAR_PATH,
                                                        settings.PATH) if p.exists())
    seen: set[str] = set()
    rows, waiting = [], 0
    for e in items:
        pitch, dew = e.get("pitch") or "balanced", e.get("dew") or "none"
        if e.get("auto") or e.get("replay_report") or e.get("is_practice") or e.get("after_result") or (pitch == "balanced" and dew == "none"):
            continue
        status = (e.get("outcome") or {}).get("status")
        if status == "waiting":
            waiting += 1
        if status not in ("right", "wrong") or not e.get("setup"):
            continue
        kind = "chase" if e.get("type") == "chase" else "first"
        key = json.dumps([kind, e["setup"]], sort_keys=True)
        if key in seen:
            continue
        seen.add(key)
        if e.get("no_call_pct") is not None:
            with_pct, without = e.get("chasing_win_probability"), e["no_call_pct"]
        else:
            if key + stamp not in _CALLS_CACHE:
                base = {**e["setup"], "save": False, "_no_agree": True, "_no_warm": True}
                try:
                    from . import chase_model, kalman
                    day = str(e.get("timestamp") or "")[:10] or None
                    # ratings as they were that day; the chase copy that never saw the match (the live one learned from it)
                    with kalman.as_of(day), chase_model.held_out_for(day):
                        r = chase(app, base) if kind == "chase" else predict(app, base)
                        _CALLS_CACHE[key + stamp] = (r.get("chase_pct") if kind == "chase" else r.get("chasing_pct"),
                                                     _no_call_pct(app, base, kind))
                except Exception:  # noqa: BLE001 - a save that can't be worked out again is left out
                    _CALLS_CACHE[key + stamp] = (None, None)
            with_pct, without = _CALLS_CACHE[key + stamp]
        if with_pct is None or without is None:
            continue
        picked_chase = e.get("predicted_winner") == e.get("chasing_team")
        chase_won = picked_chase == (status == "right")
        rows.append({"teams": f"{e.get('batting_first_team')} v {e.get('chasing_team')}", "date": str(e.get("timestamp", ""))[:10],
                     "stage": e.get("stage"), "pitch": PITCH.get(pitch, (pitch,))[0], "dew": DEW.get(dew, (dew,))[0],
                     "with": round(float(with_pct), 1), "without": round(float(without), 1), "chase_won": chase_won,
                     "right_with": (with_pct >= 50) == chase_won, "right_without": (without >= 50) == chase_won})
    changed = [r for r in rows if (r["with"] >= 50) != (r["without"] >= 50)]
    return {"matches": len(rows), "right_with": sum(r["right_with"] for r in rows),
            "right_without": sum(r["right_without"] for r in rows), "waiting": waiting, "enough": 100,
            "changed": [{**r, "helped": r["right_with"]} for r in changed],
            "avg_shift": round(sum(abs(r["with"] - r["without"]) for r in rows) / len(rows), 1) if rows else None}


def _dew_shift(prob_chase: float, shift: float) -> float:
    """Move the chasing side's chance by `shift` on the log-odds scale (bigger effect near 50%, small near 0/100)."""
    import math
    p = min(max(prob_chase, 0.001), 0.999)
    return 1 / (1 + math.exp(-(math.log(p / (1 - p)) + shift)))


_TRUST_CACHE: dict[str, Any] = {}
TRUST_STAGE_LABEL = {"pre_match": "before the match", "pre_match_last_xi": "before the match, with each side's last XI",
                     "mid_innings": "during the first innings", "innings_break": "at the innings break",
                     "start": "at the start of a chase", "early": "early in a chase", "middle": "in the middle of a chase",
                     "late": "late in a chase"}


# ---- an honest note on very sure ODI calls at the innings break: in 2022-24 they were right about as often as the
# model said, but in 2025-26 noticeably less (scripts/odi_confidence_experiment.py; softening the model didn't pass,
# so the model is unchanged and the note says how such calls really went)
SURE = 90.0
_SURE_CACHE: dict[str, Any] = {}


def sure_odi_note(fmt: str, stage: str, fav_pct: float) -> dict[str, Any] | None:
    if fmt != "odi" or stage != "innings_break" or fav_pct < SURE:
        return None
    try:
        from . import replay
        index = replay._quick_index() or []
        key = (len(index), (ML_DIR / "odi_confidence_experiment.json").stat().st_mtime
               if (ML_DIR / "odi_confidence_experiment.json").exists() else 0)
        if _SURE_CACHE.get("key") != key:
            recent = [m for m in index if m.get("m") and m["competition"] == "odi" and replay.reported(m)
                      and m["m"]["brk_conf"] >= SURE]
            now = None
            if recent:
                now = {"n": len(recent), "said": round(sum(m["m"]["brk_conf"] for m in recent) / len(recent)),
                       "right": round(sum(1 for m in recent if not m["m"]["brk_wrong"]) * 100 / len(recent))}
            before = None
            try:
                seasons = json.loads((ML_DIR / "odi_confidence_experiment.json").read_text(encoding="utf-8"))["seasons"]
                old = [s["sure_90"]["model"] for k, s in seasons.items() if k != "2025-26" and s["sure_90"]["model"].get("n")]
                n = sum(s["n"] for s in old)
                if n:
                    before = {"n": n, "said": round(sum(s["said"] * s["n"] for s in old) / n),
                              "right": round(sum(s["right"] * s["n"] for s in old) / n)}
            except (OSError, ValueError, KeyError):
                pass
            _SURE_CACHE.update(key=key, now=now, before=before)
        now, before = _SURE_CACHE["now"], _SURE_CACHE["before"]
    except Exception:  # noqa: BLE001 - a note, never in the way of a prediction
        return None
    if not now:
        return None
    text = (f"ODI calls this sure at the innings break were right {now['right']}% of the time in 2025-26 "
            f"({now['n']} matches, the model said {now['said']}% on average)")
    if before:
        text += f"; in 2022-24 they were right {before['right']}% ({before['n']} matches)"
    text += ". A big first-innings total in an ODI can still be chased, so treat this as likely, not certain."
    return {"text": text, "right": now["right"], "matches": now["n"]}


_VERDICT_RANK = {"Too close to call": 0, "Slight edge": 1, "Clear favourite": 2, "Strong favourite": 3}


def verdict_for_trust(verdict: str, trust: dict[str, Any] | None) -> str:
    """The heading never sounds surer than the trust badge under it: with a Lean badge "Clear / Strong favourite"
    becomes "Lean pick"; with a Toss-up badge anything above "Slight edge" becomes "Toss-up". Any " · 73% chance"
    ending is kept (after a Toss-up it reads " · model says 73%")."""
    if not trust:
        return verdict
    head, sep, tail = verdict.partition(" · ")
    rank = _VERDICT_RANK.get(head)
    if rank is None:
        return verdict
    if trust.get("level") == "lean" and rank >= 2:
        head = "Lean pick"
    elif trust.get("level") == "toss-up" and rank >= 2:
        head = "Toss-up"
        if tail.endswith("% chance"):  # "Toss-up · 71% chance" reads as a contradiction: it is the model's number
            tail = "model says " + tail[: -len(" chance")]
    return head + sep + tail


def trust_level(model: str, stage: str, mode: str, fav_pct: float) -> dict[str, Any] | None:
    """Strong / Lean / Toss-up for a prediction, with how often that level was right in unseen matches like it
    (scripts/trust_levels.py, rebuilt with every retrain). The competition's own figure is used; with few matches it
    says so, and with very few it falls back to all competitions. model "win_trial": the new T20I model's own record
    (scripts/trust_levels_trial.py, its unseen T20Is), read as "win"."""
    path = ML_DIR / ("trust_levels_trial.json" if model == "win_trial" else "trust_levels.json")
    if model == "win_trial" and not path.exists():  # no record yet: the previous model's figures
        path, model = ML_DIR / "trust_levels.json", "win"
    model = "win" if model == "win_trial" else model
    try:
        key = str(path.stat().st_mtime)
        cache = _TRUST_CACHE if path.name == "trust_levels.json" else _TRUST_CACHE.setdefault("trial", {})  # (tests read "data")
        if cache.get("key") != key:
            cache.update(key=key, data=json.loads(path.read_text(encoding="utf-8")))
        t = cache["data"]
    except (OSError, ValueError):
        return None
    band = "strong" if fav_pct >= t["strong_from"] else "lean" if fav_pct >= t["lean_from"] else "toss-up"
    groups = (t.get(model) or {}).get(stage) or {}
    comp = "ipl" if mode == "ipl" else "international"
    cell = (groups.get(comp) or {}).get(band) or {}
    whole = (groups.get("all") or {}).get(band) or {}
    if comp == "ipl" and stage in ("pre_match", "pre_match_last_xi"):
        # IPL before the match is close to a coin flip season after season (45-56% right in 2022-2026, and its
        # 60-70% calls won only 46% of 41 unseen matches), so every IPL pre-match call is a Toss-up, shown with the
        # IPL's own record of all its pre-match calls (not pulled toward the internationals' better one)
        cells = [c for c in (groups.get("ipl") or {}).values() if c.get("matches") and c.get("right_pct") is not None]
        n = sum(c["matches"] for c in cells)
        if not n:
            return None
        right = sum(c["matches"] * c["right_pct"] for c in cells) / n
        return {"level": "toss-up", "label": "Toss-up", "right_pct": round(right, 1), "matches": n, "few": False,
                "competition": "IPL", "stage_text": TRUST_STAGE_LABEL.get(stage, ""), "test_from": t.get("test_from", "")[:4],
                "note": f"IPL calls before the match: the favourite won {right:.0f}% of {n} unseen IPL matches since "
                        f"{t.get('test_from', '')[:4]}, close to a coin flip, so they are never called Lean or Strong. "
                        "The innings-break call tells far more."}
    if whole.get("right_pct") is None:
        return None
    n = cell.get("matches") or 0
    if n and cell.get("right_pct") is not None:
        # a small group (e.g. ~40 IPL matches) leans on all competitions; a big one speaks for itself
        right, used = (n * cell["right_pct"] + 50 * whole["right_pct"]) / (n + 50), comp
    else:
        right, used, n = whole["right_pct"], "all", whole.get("matches") or 0
    lean, strong = round(t["lean_from"]), round(t["strong_from"])
    return {"level": band, "band": {"strong": f"{strong}% or more", "lean": f"{lean}–{strong}%", "toss-up": f"under {lean}%"}[band], "label": {"strong": "Strong pick", "lean": "Lean", "toss-up": "Toss-up"}[band],
            "right_pct": round(right, 1), "matches": n, "few": n < t.get("min_matches", 25),
            "competition": {"ipl": "IPL", "international": "international", "all": "unseen"}[used],
            "stage_text": TRUST_STAGE_LABEL.get(stage, ""), "test_from": t.get("test_from", "")[:4]}


SETUP_KEYS = ("mode", "format", "batting", "chasing", "venue", "par", "pitch", "dew", "pitch_report", "par_by_report", "batting_xi", "chasing_xi",
              "batting_impact", "chasing_impact", "batting_order_set", "chasing_order_set", "runs", "wickets", "overs", "target",
              "powerplay_runs", "late_wickets", "batting_crease", "chasing_crease", "first_wickets", "first_overs")
# (Batch 18: the batters at the crease and how the first innings ended are saved too, so reopening a save gives the
# same inputs; older saves don't have them and are reopened without them, never with made-up values)


def _setup(payload: dict[str, Any]) -> dict[str, Any]:
    """What the Predict page had set (teams, ground, format, conditions, par, XIs, score), so History can reopen it."""
    out = {k: payload.get(k) for k in SETUP_KEYS if payload.get(k) not in (None, "", [])}
    for k in ("batting_xi", "chasing_xi"):
        if isinstance(out.get(k), list):
            out[k] = [str(x) for x in out[k]][:12]
    for k in ("batting_crease", "chasing_crease"):  # [{"name", "balls"}] - only real names
        got = [{"name": str(c.get("name")), "balls": c.get("balls")} for c in (out.get(k) or []) if isinstance(c, dict) and c.get("name")][:2]
        if got:
            out[k] = got
        else:
            out.pop(k, None)
    if "pitch_report" in out:  # the report you read, kept with the prediction (so a record of real reports builds up)
        out["pitch_report"] = str(out["pitch_report"])[:600]
    return out


def _stage_of(overs: float, wickets: int, fmt: str) -> str:
    balls = int(overs) * 6 + round((overs % 1) * 10)
    if balls <= 0:
        return "pre_match"
    if wickets >= 10 or balls >= FORMAT_MAX_BALLS.get(fmt, 120):
        return "innings_break"
    return "mid_innings"


def _model_stamp(shown: str | None = None, mode: str = "") -> dict[str, Any] | None:
    """Which models made a prediction (when each was trained, and the newest match it learned from), saved with it so
    History can tell predictions of an older model from the current one. Read from the models already loaded."""
    try:
        win = ml_model.model_info() or {}
        from . import chase_model  # (already loaded by the prediction)

        chase = chase_model._load() or {}
        if mode == "ipl":  # the IPL has its own copy of both models
            win, chase = ipl_models.bundle("win") or win, ipl_models.bundle("chase") or chase
    except Exception:  # noqa: BLE001 - a missing stamp never stops a save
        return None
    out = {"win": win.get("trained_at"), "win_data": win.get("data_through"),
           "chase": chase.get("trained_at"), "chase_data": chase.get("data_through")}
    if shown == "trial_t20i":  # the new T20I model made the first-innings number (settings "model.trial_t20i")
        trial = ml_model._challenger() or {}
        out.update(shown=shown, trial=trial.get("trained_at"), trial_data=trial.get("data_through"))
    return {k: v for k, v in out.items() if v} or None


def _why_record(result, dew_info: dict[str, Any] | None, own_bat: float, bat_pct: float, blend: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """What moved this prediction, kept with the save so History can show what the model leaned on when it was wrong.
    All numbers are percentage points toward the team batting first, the same steps as "Why this prediction":
    the three measured factors (each re-run with that factor neutral), how they combine, your dew call, and the
    averaging with the chase model at the innings break (then, in the IPL, with its innings-break model). They add up
    to the percentage shown."""
    factors = (result.details or {}).get("factors")
    if not factors:
        return None
    dew = -float((dew_info or {}).get("chase_pts") or 0)  # dew moves the chasing side; here toward batting first
    model = own_bat - dew  # the win model's own number, before the dew call
    two = 100 - (blend["first_innings"] + blend["chase_model"]) / 2 if (blend or {}).get("break_model") is not None else bat_pct
    out = {"factors": {k: round(float(v), 1) for k, v in factors.items()},
           "combine": round(model - 50 - sum(float(v) for v in factors.values()), 1),
           "dew": round(dew, 1), "blend": round(two - own_bat, 1), "shown": round(bat_pct, 1)}
    if two != bat_pct:
        out["break_model"] = round(bat_pct - two, 1)
    return out


# History is one file: every change reads the list, changes it and writes it back. Only one change at a time, so two tabs
# saving together can't lose or mix up each other's predictions. (Re-entrant: main.py's read and write take it too.)
HISTORY_LOCK = threading.RLock()


def saving(app: ModuleType) -> Any:
    """Hold History for one read-change-write. The online copy has no shared file, so nothing waits there."""
    return nullcontext() if getattr(app, "PUBLIC", False) else HISTORY_LOCK


def _tag_latest(app: ModuleType, extra: dict[str, Any]) -> None:
    """Add details to the prediction that was just saved (stage, competition…) for the History tracker.
    Call it inside the same saving(app) block as the save, so the newest entry is still that one."""
    with saving(app):
        items = app._read_history()
        if items:
            items[0].update({k: v for k, v in extra.items() if v is not None})
            app._write_history(items)


def _drop_repeat(app: ModuleType) -> None:
    """Pressing Predict again with nothing changed is not a new prediction: when the save just made is the same as the
    one before it, that same day, in everything but the time, only the earlier one stays."""
    with saving(app):
        items = app._read_history()
        if len(items) < 2:
            return
        new, old = items[0], items[1]
        if (str(new.get("timestamp"))[:10] == str(old.get("timestamp"))[:10]
                and all(old.get(k) == v for k, v in new.items() if k not in ("timestamp", "after_result"))):
            app._write_history(items[1:])


def stand_in_note(fmt: str, *teams: str) -> str | None:
    """A note when a side has no match data of its own (kalman.STAND_IN: Cricsheet doesn't publish its matches)."""
    from . import kalman

    names = [t for t in teams if t and kalman.stand_in(fmt, ml_model._team_key(t))]
    if not names:
        return None
    return (f"No {' or '.join(names)} match data: Cricsheet doesn't publish {'its' if len(names) == 1 else 'their'} "
            "matches, so team strength is a stand-in (about the level of Bangladesh, Sri Lanka and West Indies) and "
            "some player records are missing. Treat this call as rough.")


def _chase_opening_pct(context, dew_key: str) -> float:
    """The live chase model's chasing-side chance at 0 balls of the chase (your dew call included)."""
    from dataclasses import replace

    from . import chase_model

    # The chase has yet to start, so do not carry crease entries from a previous chase.
    opening = chase_model.predict(replace(context, crease=None), context.first_innings_score + 1, 0, 0, 0)
    chasing_pct = opening["chase_pct"]
    shift = settings.dew_shift(dew_key)
    if shift:
        chasing_pct = round(_dew_shift(chasing_pct / 100, shift) * 100, 2)
    return chasing_pct


def _track_innings_break(context, result, mode: str, dew_key: str, now: datetime, bat_prob: float | None = None,
                         chasing_pct: float | None = None) -> None:
    """Record the paired forecasts (each model's own number, before averaging) without changing the prediction or
    History."""
    from . import chase_model, innings_trial

    path = innings_trial.database_path()
    if path is None or (result.details or {}).get("engine") != "ml":
        return
    chase_version = chase_model._load()
    if not chase_version:
        return
    win_version = ml_model.model_info() or {}
    if mode == "ipl":
        win_version, chase_version = ipl_models.bundle("win") or win_version, ipl_models.bundle("chase") or chase_version
    fixture = innings_trial.Fixture(
        innings_trial.competition(mode, context.format),
        ml_model._team_key(result.batting_first_team),
        ml_model._team_key(result.chasing_team),
    )
    balls = chase_model.balls_from_overs(context.overs_faced, FORMAT_MAX_BALLS[context.format])
    checkpoint = innings_trial.Checkpoint(fixture, context.first_innings_score, context.wickets_lost, balls)
    if chasing_pct is None:
        chasing_pct = _chase_opening_pct(context, dew_key)
    if bat_prob is None:
        bat_prob = result.batting_first_win_probability
    innings_trial.record(
        path, now, checkpoint, bat_prob / 100, (100 - chasing_pct) / 100,
        win_version.get("trained_at"), chase_version.get("trained_at"),
    )


def _lock_validation(app: ModuleType, payload: dict[str, Any], context, result, mode: str, fmt: str, stage: str,
                     pitch_key: str, dew_key: str, now: datetime, own_bat: float | None, opening: float | None) -> dict[str, Any]:
    """Lock this prediction into the real-world record (cricket_predictor/validation.py), with everything needed to
    judge it later. Probabilities are for the batting-first side."""
    from . import validation

    bat, chase = result.batting_first_team, result.chasing_team
    origin = validation.origin_for(payload, validation.competition(mode, fmt), fmt, bat, chase, now.date())
    probs: dict[str, Any] = {}
    if stage == "innings_break":
        if own_bat is not None:
            probs["first_innings"] = round(own_bat / 100, 6)
        if opening is not None:
            probs["chase_start"] = round((100 - opening) / 100, 6)
    else:
        probs["first_innings"] = round(result.batting_first_win_probability / 100, 6)  # the win model, before a ball
    try:
        ch = ml_model.challenger_probability(context)
    except Exception:  # noqa: BLE001 - the trial model is optional
        ch = None
    # previous v new win model (Batch 18): both models' OWN numbers for this same match state (no dew call, no
    # innings-break average), whichever one is shown, so the comparison is like for like and never the new model
    # against itself (before 22 Dec 2026 the previous model's number was kept only while the new one was shown)
    # Batch 18.1: each number is stored only when it is a real probability, with the model that made it; when the
    # previous model gives none, the record simply has no pair (validation.pair_status) - nothing stands in for it
    ch = validation._prob(ch)
    if ch is not None:
        try:
            prev = validation._prob(ml_model.production_probability(context))
        except Exception:  # noqa: BLE001 - optional
            prev = None
        probs["challenger"] = {"p": round(ch, 6), "model": "new_t20i", "compare_with": "previous_model" if prev is not None else None}
        if prev is not None:
            probs["previous_model"] = {"p": round(prev, 6), "model": "previous", "compare_with": "challenger"}

    def ids(side: str, team: str) -> list[list[Any]]:
        out = []
        for name in payload.get(f"{side}_xi") or []:
            pid, how = ml_model.identify(str(name), team)
            out.append([name, pid, how])
        return out

    venue = (app._venue_bank(mode).get(str(payload.get("venue") or "")) or {}).get("name") or payload.get("venue")
    inputs = {
        "venue": venue, "pitch": pitch_key, "dew": dew_key, "par": payload.get("par"),
        "runs": context.first_innings_score, "wickets": context.wickets_lost, "overs": context.overs_faced,
        "balls": int(context.overs_faced) * 6 + round((context.overs_faced % 1) * 10),
        "batting_xi": list(payload.get("batting_xi") or []), "chasing_xi": list(payload.get("chasing_xi") or []),
        "batting_impact": payload.get("batting_impact"), "chasing_impact": payload.get("chasing_impact"),
        "xi_confirmed": bool(payload.get("xi_confirmed")),
        "first_innings_typed": getattr(context, "first_innings", None),
        "players": {"batting": ids("batting", bat), "chasing": ids("chasing", chase)},
        "shown_pct": round(result.batting_first_win_probability, 2), "saved_from": payload.get("saved_from"),
        "model_shown": (result.details or {}).get("model_version") or "previous",
    }
    out = validation.lock(validation.database_path(), now=now, stage=stage, mode=mode, fmt=fmt, batting=bat,
                          chasing=chase, origin=origin, p_app=result.batting_first_win_probability / 100,
                          probs=probs, inputs=inputs)
    return {**(out or {}), "origin": origin}


@own_result.left_out("first")
def predict(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any]:
    trial_requested = not getattr(app, "PUBLIC", False) and (
        payload.get("save") is True or payload.get("track_innings_break") is True
    )
    trial_time = datetime.now().astimezone() if trial_requested else None
    try:
        _warm_par(app, payload, "first")  # start the par-by-wickets grid now, so the page doesn't wait for it
    except Exception:  # noqa: BLE001 - only a speed-up
        pass
    mode = app._mode_key(payload.get("mode"))
    fmt = payload.get("format") if payload.get("format") in {"t20", "odi"} else "t20"
    early_stage = _stage_of(_clean_overs(payload.get("overs"), fmt), max(0, min(10, int(payload.get("wickets") or 0))), fmt)
    if mode == "international" and fmt == "t20" and early_stage == "innings_break" and settings.trial_t20i() \
            and ml_model._challenger() is not None:
        pitch_info = None  # the new T20I model reads the first innings itself (pitch call kept for the chase and History)
        if _conditions(payload)[0] != "balanced" and not payload.get("par"):
            pitch_info = {"key": _conditions(payload)[0], "label": PITCH[_conditions(payload)[0]][0], "par": None,
                          "note": "At the innings break the new T20I model reads the first innings itself, so the pitch call doesn't change the par here."}
    else:
        payload, pitch_info = _apply_pitch(app, mode, fmt, payload)
    _pitch_key, dew_key = _conditions(payload)
    form: dict[str, Any] = {
        "mode": mode,
        "format": fmt,
        "venue_code": payload.get("venue") or app._default_venue_code(mode),
        "batting_first_team_code": payload.get("batting"),
        "chasing_team_code": payload.get("chasing"),
        "first_innings_score": max(0, min(700, int(payload.get("runs") or 0))),
        "wickets_lost": max(0, min(10, int(payload.get("wickets") or 0))),
        "overs_faced": _clean_overs(payload.get("overs"), fmt),
        "batting_first_playing": _side_players(app, mode, payload, "batting"),
        "chasing_playing": _side_players(app, mode, payload, "chasing"),
    }
    custom_venue = str(payload.get("venue") or "").startswith("custom:")
    if custom_venue:  # a ground that isn't in the data yet: use the recent format average as par
        form["venue_code"] = app._default_venue_code(mode)
        if not payload.get("par"):
            payload = {**payload, "par": _custom_par(mode).get(fmt)}
    if payload.get("par"):
        form["average_first_innings_score"] = float(payload["par"])
    context = app.parse_form_body(urlencode(form, doseq=True).encode("utf-8"))
    _attach_venue(app, mode, payload.get("venue"), context)
    _attach_crease(payload, context)
    result = app.predict_match_winner(context)
    dew_info = None
    if settings.dew_shift(dew_key):  # your dew call moves the chasing side's chance
        before = result.chasing_win_probability
        after = round(_dew_shift(before / 100, settings.dew_shift(dew_key)) * 100, 2)
        result.chasing_win_probability = after
        result.batting_first_win_probability = round(100 - after, 2)
        result.predicted_winner = result.chasing_team if after >= 50 else result.batting_first_team
        result.confidence = round(abs(after - 50) * 2, 2)
        dew_info = {"key": dew_key, "label": DEW[dew_key][0], "chase_pts": round(after - before, 1)}
    stage = _stage_of(context.overs_faced, context.wickets_lost, fmt)
    # Innings break: the first-innings model and the live chase model (at 0 balls) answer the same moment, so the app
    # shows their average, here and on Live chase before the first ball (item 8, Dec 2026 audit; 1,310 unseen
    # matches: they picked different winners 6.9% of the time, the average was right 79.3% v 78.3% / 79.4%, log loss
    # 0.433 v 0.434 / 0.440 - scripts/break_agreement_experiment.py). The trial below still gets each model's own number.
    blend, own_bat, opening = None, result.batting_first_win_probability, None
    if stage == "innings_break" and (result.details or {}).get("engine") == "ml" and not payload.get("_no_blend"):
        try:
            opening = _chase_opening_pct(context, dew_key)
            first_chase = result.chasing_win_probability
            after = round((first_chase + opening) / 2, 2)
            result.chasing_win_probability = after
            result.batting_first_win_probability = round(100 - after, 2)
            result.predicted_winner = result.chasing_team if after >= 50 else result.batting_first_team
            result.confidence = round(abs(after - 50) * 2, 2)
            blend = {"first_innings": round(first_chase, 2), "chase_model": round(opening, 2), "chasing_pct": round(after, 2),
                     "gone_by": chase_fade.gone_by(FORMAT_MAX_BALLS[fmt])}
            own_break = ml_model.ipl_break_probability(context)  # the IPL's innings-break model, when both numbers are typed
            if own_break is not None:
                own_chase = round(_dew_shift(1 - own_break, settings.dew_shift(dew_key) or 0.0) * 100, 2)
                after = round((after + own_chase) / 2, 2)
                result.chasing_win_probability = after
                result.batting_first_win_probability = round(100 - after, 2)
                result.predicted_winner = result.chasing_team if after >= 50 else result.batting_first_team
                result.confidence = round(abs(after - 50) * 2, 2)
                blend.update(chasing_pct=round(after, 2), break_model=own_chase)
            result.explanation = [*(result.explanation or []),
                                  f"At the innings break this is the average of the first-innings model ({result.chasing_team} "
                                  f"{first_chase:.1f}%) and the live chase model before the first ball ({opening:.1f}%)"
                                  + (f", then averaged with the IPL innings-break model ({own_chase:.1f}%), which reads the powerplay "
                                     "score and late wickets you typed." if own_break is not None else ".")]
        except Exception:  # noqa: BLE001 - the first-innings model's own number still stands
            logging.getLogger(__name__).warning("Could not average with the chase model", exc_info=True)
    bat_pct = result.batting_first_win_probability
    # before the match the figures depend on whether the XIs are the announced ones (from a CREX link or a pasted team
    # sheet) or each side's last XI, which the app fills in until then: those calls are right less often (leakage
    # audit, 20 Dec 2026; scripts/trust_levels.py "pre_match_last_xi")
    trust_stage = "pre_match_last_xi" if stage == "pre_match" and not payload.get("xi_confirmed") else stage
    win_key = "win_trial" if (result.details or {}).get("model_version") == "trial_t20i" else "win"  # new T20I model: its own record
    trust = trust_level(win_key, trust_stage, mode, max(bat_pct, 100 - bat_pct)) if "ML" in str(result.model_used) else None
    if trust is None and trust_stage != stage:  # trust levels made before 20 Dec 2026 don't have the last-XI figures
        trust = trust_level(win_key, stage, mode, max(bat_pct, 100 - bat_pct)) if "ML" in str(result.model_used) else None
    # what the preview (before the first ball) picks for this same match: kept with your save (History counts it in
    # the "Before the match" pie and shows it beside your call) and, in T20 internationals at the innings break, used
    # for the "agree" / "careful" card. One extra model run; nothing about this prediction changes.
    pre = None
    t20i_break = stage == "innings_break" and mode != "ipl" and fmt == "t20"
    if stage != "pre_match" and "ML" in str(result.model_used) and not payload.get("_no_agree") and (payload.get("save", True) or t20i_break):
        pre = _preview_pick(app, payload)
    if payload.get("save", True):
        missing = (result.details or {}).get("players_missing")
        extra = {"pitch": _pitch_key, "dew": dew_key, "setup": _setup(payload),
                 "missing": missing if missing and any(missing.values()) else None,  # (for "What changed")
                 "trust": trust["level"] if trust else None,  # (History cheers a right Strong pick)
                 # "preview": saved from the match preview at the toss (Predict offers to continue it)
                 "saved_from": "preview" if payload.get("saved_from") == "preview" else None,
                 "forecast": _forecast_record(pre, context, stage),  # (History: the score it expected v the score they made)
                 "preview_call": pre,
                 "no_call_pct": _no_call_pct(app, payload, "first"),  # (History: did your call help the pick?)
                 "why": _why_record(result, dew_info, own_bat, bat_pct, blend),  # (History: what it leaned on if wrong)
                 "models": _model_stamp((result.details or {}).get("model_version"), mode),  # (History shows and filters by it)
                 "mode": mode, "venue": (app._venue_bank(mode).get(str(payload.get("venue") or "")) or {}).get("name"),
                 "wickets": context.wickets_lost, "overs": context.overs_faced,
                 "after_result": own_result.current(),  # the day of the match, when its result was already in (not counted)
                 "stage": stage}
        with saving(app):
            app._save_prediction(context, result)
            _tag_latest(app, extra)
    record = None  # Batch 18F: what the real-world record did with this save (shown under the result)
    if trial_time is not None and stage in ("pre_match", "innings_break") and (result.details or {}).get("engine") == "ml":
        try:  # Real-world record: the first call of this match and stage is locked (repeats never change it)
            got = _lock_validation(app, {**payload, "reconstructed": True} if own_result.current() else payload, context, result, mode, fmt, stage, _pitch_key, dew_key, trial_time, own_bat, opening) or {}
            record = {"origin": got.get("origin"), "locked": bool(got.get("locked")), "skipped": bool(got.get("skipped"))}
        except Exception:
            logging.getLogger(__name__).warning("Could not lock the real-world record", exc_info=True)
    if payload.get("save", True) and not (record or {}).get("locked"):  # a save that made the record always stays
        _drop_repeat(app)
    margin = abs(bat_pct - 50)
    verdict = "Too close to call" if margin < 5 else "Slight edge" if margin < 12 else "Clear favourite" if margin < 25 else "Strong favourite"
    verdict = verdict_for_trust(verdict, trust)
    agree = _preview_agreement(pre, result) if t20i_break and pre else None
    return {
        "batting_team": result.batting_first_team,
        "chasing_team": result.chasing_team,
        "batting_code": form["batting_first_team_code"],
        "chasing_code": form["chasing_team_code"],
        "batting_pct": bat_pct,
        "chasing_pct": result.chasing_win_probability,
        "winner": result.predicted_winner,
        "verdict": verdict,
        "trust": trust,
        "sure_note": sure_odi_note(fmt, stage, max(bat_pct, 100 - bat_pct)) if "ML" in str(result.model_used) else None,
        "model_used": result.model_used,
        "explanation": result.explanation,
        "details": result.details,
        "input": {"runs": form["first_innings_score"], "wickets": form["wickets_lost"], "overs": form["overs_faced"],
                  "format": fmt, "par": round(context.pitch_report.average_first_innings_score)},
        "projection": _projection(context),
        **({"why_record": _why_record(result, dew_info, own_bat, bat_pct, blend)} if payload.get("_why") else {}),
        "conditions": {"pitch": pitch_info, "dew": dew_info},
        "agree": agree,
        "blend": blend,
        "data_note": stand_in_note(fmt, result.batting_first_team, result.chasing_team),
        "inputs_used": _inputs_used(payload, result, mode, fmt, stage, pitch_info, blend),
        "record": record,
    }


def _inputs_used(payload: dict[str, Any], result, mode: str, fmt: str, stage: str, pitch_info, blend: dict[str, Any] | None = None) -> dict[str, Any]:
    """Batch 18F: which model made the number and which of your inputs it used, ignored or didn't have, from the same
    rules predict() follows (nothing is re-run). The new T20I model reads powerplay runs and late wickets (men's T20
    internationals at the innings break), and so does the IPL's innings-break model, when both are typed; every other
    model and stage ignores them."""
    d = result.details or {}
    new_model = d.get("model_version") == "trial_t20i"
    break_used = (blend or {}).get("break_model") is not None
    ipl_break = mode == "ipl" and stage == "innings_break" and ipl_models.break_model() is not None  # (it needs both numbers)
    engine = d.get("engine") or ("ml" if "ML" in str(result.model_used) else "formula")
    used, ignored, missing = [], [], []
    used.append("score, wickets and overs" if stage != "pre_match" else "teams and ground (before the first ball)")
    for side in ("batting", "chasing"):
        if not payload.get(f"{side}_xi"):
            missing.append(f"{side} XI (the usual XI was used)")
    scaled = bool(pitch_info and pitch_info.get("par_from") is not None)  # the pitch call scaled the ground's par
    if payload.get("par") and not scaled:
        used.append("your par")
    if (payload.get("pitch") or "balanced") != "balanced":
        if scaled:
            used.append("pitch call (it moved the par)")
        else:
            ignored.append("pitch call (your par replaces it)" if payload.get("par") else "pitch call (the new T20I model reads the innings itself)")
    if (payload.get("dew") or "none") != "none":
        used.append("dew call")
    for key, label in (("powerplay_runs", "powerplay runs"), ("late_wickets", "late wickets")):
        if payload.get(key) not in (None, ""):
            (used if new_model or (ipl_break and break_used) else ignored).append(label if not ipl_break or break_used else f"{label} (the IPL needs both numbers)")
        elif ipl_break:
            missing.append(f"{label} (the IPL innings-break model needs both numbers)")
        elif new_model:
            missing.append(f"{label} (counted as typical)")
    if stage == "mid_innings" and any(c.get("name") for c in (payload.get("batting_crease") or []) if isinstance(c, dict)):
        used.append("batters at the crease")
    return {"model": "new T20I model" if new_model else ("previous win model" if engine == "ml" else "original formula"),
            "fallback": engine != "ml", "used": used, "ignored": ignored, "missing": missing}


# ---- "Preview and innings break agree" / "Careful" cards (T20 internationals only). Measured on 1,310 unseen matches
# (Jan 2025 - Nov 2026, saved model, checked 12 Dec 2026): in T20 internationals, when the preview's pick (before the
# first ball) and the innings-break pick were the same team, that team won more often than the innings-break pick on
# its own; when they were different teams, the innings-break team won less often. In IPL and ODIs it made no real
# difference, so nothing is shown there. Nothing here changes the model.
# (right, matches) by group and by how sure the innings-break call is.
AGREE_RECORD = {
    "full": {0: (100, 123), 65: (84, 97), 70: (80, 88)},
    "associate": {0: (539, 632), 65: (499, 552), 70: (480, 515)},
}
DISAGREE_RECORD = {  # the innings-break team's record when the preview picked the other side
    "full": {0: (26, 43), 65: (14, 22), 70: (11, 16)},
    "associate": {0: (120, 177), 65: (83, 108), 70: (63, 80)},
}


def _slim_forecast(p: dict[str, Any] | None) -> dict[str, Any] | None:
    return {k: p.get(k) for k in ("mid", "low", "high", "typical_error")} if p else None


def _forecast_record(pre: dict[str, Any] | None, context: Any, stage: str) -> dict[str, Any] | None:
    """What the score forecast said, kept with a save: before the first ball, and at this point of the innings. History
    sets it beside the score they made (match_story). pre: _preview_pick's answer; its "score" moves in here."""
    before, now = (pre or {}).pop("score", None), _slim_forecast(_projection(context))  # (none once the innings is over)
    out = {"before": now} if stage == "pre_match" else {"before": before, "now": now}
    return {k: v for k, v in out.items() if v} or None


def _match_forecasts(app: ModuleType, main: dict[str, Any], group: list[dict[str, Any]], file_id: str | None) -> tuple[list[dict[str, Any]], bool]:
    """The first-innings score forecasts of one match for its details, first to last, and whether they were worked out
    now. New saves keep what was said then; for older ones, and model checks, it is worked out from the same teams, XIs,
    ground and conditions, with the ratings of that day."""
    from contextlib import nullcontext

    from . import chase_model, kalman, replay, score_model
    day = str(main.get("match_date") or main.get("timestamp") or "")[:10] or None
    held = getattr(chase_model, "held_out_for", None) or getattr(score_model, "held_out_for", None)  # (the copy that never saw this match)
    try:
        if main.get("auto"):
            mid = str(main.get("match_id") or "")
            rows = replay.forecasts(file_id or mid.removeprefix("cs:")) if file_id or mid.startswith("cs:") else []
            if rows or mid.startswith("cs:"):
                return rows, False
            chk = cached_check(app, mid)
            if not chk.get("available"):
                return [], False
            codes = chk["codes"]
            setup = {"mode": codes["mode"], "format": chk["format"], "batting": codes["bat"], "chasing": codes["chase"], "venue": codes["venue"],
                     "batting_xi": chk["xi"]["bat"], "chasing_xi": chk["xi"]["chase"]}
            with kalman.as_of(day), held(day) if held else nullcontext():
                score = (_preview_pick(app, setup) or {}).get("score")
            return ([{**score, "stage": "pre_match", "score": "", "balls": 0}] if score else []), False
        firsts = sorted((e for e in group if e.get("type") != "chase" and (e.get("setup") or e.get("forecast"))), key=lambda e: str(e.get("timestamp") or ""))
        if not firsts:  # an old save without its setup: the match data, if it has the match
            return (replay.forecasts(file_id) if file_id else []), True
        early = [e for e in firsts if e.get("stage") == "pre_match"]
        start = early[-1] if early else main if main in firsts else firsts[-1]
        out, again = [], False
        for e, key in [(start, "before"), *((e, "now") for e in firsts if e.get("stage") == "mid_innings")]:
            got = (e.get("forecast") or {}).get(key)
            if not got and e.get("setup"):
                with kalman.as_of(day), held(day) if held else nullcontext():
                    got = ((_preview_pick(app, e["setup"]) or {}).get("score") if key == "before" else
                           _slim_forecast(predict(app, {**e["setup"], "save": False, "_no_agree": True, "_no_warm": True, "_no_blend": True}).get("projection")))
                again = again or bool(got)
            if got:
                score = "" if key == "before" else f"{str(e.get('first_innings_score') or '').split('/')[0]}/{e.get('wickets') or 0}"
                out.append({**got, "stage": "pre_match" if key == "before" else "mid_innings", "score": score, "overs": e.get("overs")})
        return out, again
    except Exception:  # noqa: BLE001 - an extra; the details work without it
        logging.getLogger(__name__).warning("Score forecast of a past match failed", exc_info=True)
        return [], False


def _preview_pick(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any] | None:
    """The preview's pick for the same match: same teams, XIs, ground, pitch and dew, score 0/0 (as the match preview
    works it out). {"team", "pct", "bat_pct", "score"}; None if it can't be worked out."""
    try:
        base = {k: v for k, v in payload.items() if k not in ("runs", "wickets", "overs", "batting_crease", "chasing_crease",
                                                               "batting_surge", "chasing_surge", "track_innings_break")}
        base.update(save=False, runs=0, wickets=0, overs=0, _no_agree=True, _no_warm=True)
        pre = predict(app, base)
        bat = float(pre["batting_pct"])
        return {"team": pre["batting_team"] if bat >= 50 else pre["chasing_team"], "pct": round(max(bat, 100 - bat), 2),
                "bat_pct": round(bat, 2), "score": _slim_forecast(pre.get("projection"))}
    except Exception:  # noqa: BLE001 - an extra; the prediction never depends on it
        logging.getLogger(__name__).warning("Preview pick failed", exc_info=True)
        return None


def _preview_agreement(pre: dict[str, Any], result: Any) -> dict[str, Any] | None:
    """kind "agree" (both picks the same team) or "careful" (they differ), with how such T20 internationals went."""
    from .ml_features import FULL_MEMBERS

    bat_pct = float(result.batting_first_win_probability)
    same = (pre["bat_pct"] >= 50) == (bat_pct >= 50)
    fav_pct = max(bat_pct, 100 - bat_pct)
    group = "full" if (result.batting_first_team in FULL_MEMBERS and result.chasing_team in FULL_MEMBERS) else "associate"
    band = 70 if fav_pct >= 70 else 65 if fav_pct >= 65 else 0
    record = AGREE_RECORD if same else DISAGREE_RECORD
    if (result.details or {}).get("model_version") == "trial_t20i":  # the new T20I model's own record (trust_levels_trial.py)
        try:
            t = json.loads((ML_DIR / "trust_levels_trial.json").read_text(encoding="utf-8"))
            record = {g: {int(b): tuple(v) for b, v in bands.items()} for g, bands in t["agree_record" if same else "disagree_record"].items()}
        except (OSError, ValueError, KeyError):
            pass
    right, matches = record[group][band]
    base_right, base_matches = record[group][0]
    return {"kind": "agree" if same else "careful", "team": result.predicted_winner, "preview_team": pre["team"],
            "preview_pct": pre["pct"], "break_pct": round(fav_pct, 1), "group": group, "band": band,
            "right": right, "matches": matches, "pct": round(100 * right / matches, 1),
            "base_right": base_right, "base_matches": base_matches, "base_pct": round(100 * base_right / base_matches, 1)}


def _projection(context) -> dict[str, Any] | None:
    from . import score_model

    try:
        return score_model.project(context)
    except Exception:  # a projection problem must never break the prediction
        return None


# --------------------------------------------------------------------------- matchups & form
FIELDING_WINDOWS = {"ipl": (1, 2, 3), "international": (10, 20, 30)}
FIELDING_DEFAULT = {"ipl": 2, "international": 20}


def _fielding_sum(rows: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(rows)
    tot = {k: sum(r[k] for r in rows) for k in ("catches", "run_outs", "stumpings", "wickets", "balls")}
    return {
        "matches": n, **tot,
        "catches_pm": round(tot["catches"] / n, 2) if n else None,
        "run_outs_pm": round(tot["run_outs"] / n, 2) if n else None,
        "stumpings_pm": round(tot["stumpings"] / n, 2) if n else None,
        "wickets_pm": round(tot["wickets"] / n, 2) if n else None,
        "catch_share": round(tot["catches"] * 100 / tot["wickets"], 1) if tot["wickets"] else None,
        "first": rows[0]["date"] if rows else None, "last": rows[-1]["date"] if rows else None,
    }


def log_drop(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any]:
    """The Drop button: +1 (or -1 to undo) dropped catch by the fielding side in today's match. delta 0 = just read."""
    from . import drops

    mode = app._mode_key(payload.get("mode"))
    fmt = payload.get("format") if payload.get("format") in {"t20", "odi"} else "t20"
    fielding_t = ml_model._team_key(_team_name(app, mode, payload.get("fielding")))
    batting_t = ml_model._team_key(_team_name(app, mode, payload.get("batting")))
    delta = int(payload.get("delta") or 0)
    if not delta:
        return {"fielding": fielding_t, "drops": drops.today_count(fielding_t, batting_t, fmt)}
    return drops.log(fielding_t, batting_t, fmt, mode, max(-1, min(1, delta)))


def fielding(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any]:
    """Team fielding card: catches, run-outs and stumpings per match over a recent window.

    IPL: the last 1-3 seasons (default 2). International: each team's last 10/20/30 matches in this format (default 20).
    Dropped catches are not in Cricsheet: the drop % comes from drops you log with the Drop button (matched with the
    real catches after the next update), with an estimate shown until there are enough logged matches.
    """
    from . import drops
    mode = app._mode_key(payload.get("mode"))
    fmt = "t20" if mode == "ipl" else (payload.get("format") if payload.get("format") in {"t20", "odi"} else "t20")
    loaded = ml_model.load_store() or {}
    store = loaded.get("store", {})
    fields = store.get("fielding_fields", [])
    log = [dict(zip(fields, r)) for r in store.get("fielding_log", [])]
    windows = FIELDING_WINDOWS[mode]
    try:
        window = int(payload.get("window") or FIELDING_DEFAULT[mode])
    except (TypeError, ValueError):
        window = FIELDING_DEFAULT[mode]
    window = window if window in windows else FIELDING_DEFAULT[mode]
    names = {side: _team_name(app, mode, payload.get(key)) for side, key in (("bat", "batting"), ("chase", "chasing"))}
    out: dict[str, Any] = {"available": bool(log), "mode": mode, "format": fmt, "window": window, "windows": list(windows),
                           "note": "Dropped catches aren't recorded in the ball-by-ball data, so this shows catches taken, "
                                   "run-outs and stumpings, compared with the average side. Drop % is measured from drops "
                                   "you log with the Drop button while watching; until then it's an estimate.", "teams": {}}
    if not log:
        return out
    if mode == "ipl":
        rows = [r for r in log if r["kind"] == "club" and r["format"] == "t20"]
        seasons = sorted({r["season"] for r in rows}, reverse=True)[:window]
        rows = [r for r in rows if r["season"] in seasons]
        out["window_label"] = f"IPL {min(seasons)}–{max(seasons)}" if len(seasons) > 1 else f"IPL {seasons[0]}" if seasons else ""
        ipl_teams = {ml_model._team_key(p["name"]): code for code, p in app._team_bank("ipl").items()}
        by_team: dict[str, list] = {}
        for r in rows:
            if r["team"] in ipl_teams:
                by_team.setdefault(r["team"], []).append(r)
        table = [{"team": t, "code": ipl_teams[t], **_fielding_sum(rs)} for t, rs in by_team.items()]
        table.sort(key=lambda x: -(x["catches_pm"] or 0))
        for i, row in enumerate(table, 1):
            row["rank"] = i
        out["table"] = table
        out["benchmark"] = _fielding_sum(sorted((r for rs in by_team.values() for r in rs), key=lambda r: r["date"]))
        out["benchmark_label"] = "IPL average"
        for side, name in names.items():
            key = ml_model._team_key(name)
            out["teams"][side] = {"name": name, **_fielding_sum(by_team.get(key, [])),
                                  "rank": next((x["rank"] for x in table if x["team"] == key), None), "of": len(table)}
        for row in table:
            row["drop_estimate"] = drops.estimate(row["catches_pm"], out["benchmark"]["catches_pm"], fmt)
    else:
        rows = [r for r in log if r["kind"] == "international" and r["format"] == fmt]
        for side, name in names.items():
            key = ml_model._team_key(name)
            mine = [r for r in rows if r["team"] == key][-window:]
            out["teams"][side] = {"name": name, **_fielding_sum(mine)}
        # the yardstick: every full member's last `window` matches in this format
        from .ml_features import FULL_MEMBERS
        bench = []
        for team in FULL_MEMBERS:
            bench += [r for r in rows if r["team"] == team][-window:]
        out["benchmark"] = _fielding_sum(sorted(bench, key=lambda r: r["date"]))
        out["benchmark_label"] = "Full-member average"
        out["window_label"] = f"Last {window} {fmt.upper()} matches"
    # dropped catches: measured from your logged matches, else an estimate (clearly marked)
    for side, t in out["teams"].items():
        key = ml_model._team_key(t["name"])
        t["drops"] = drops.team_stats(key, fmt, log)
        t["drop_estimate"] = drops.estimate(t.get("catches_pm"), (out.get("benchmark") or {}).get("catches_pm"), fmt)
    return out


def _team_name(app: ModuleType, mode: str, code: str | None) -> str:
    preset = app._team_bank(mode).get(code or "")
    return preset["name"] if preset else (code or "")


def player_insights(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any]:
    """Form for both XIs plus every batter-v-bowler pairing with history (both directions)."""
    from . import insights

    mode = app._mode_key(payload.get("mode"))
    fmt = payload.get("format") if payload.get("format") in {"t20", "odi"} else "t20"
    bat_team = _team_name(app, mode, payload.get("batting"))
    chase_team = _team_name(app, mode, payload.get("chasing"))
    bat_xi = list(payload.get("batting_xi") or [])[:11]
    chase_xi = list(payload.get("chasing_xi") or [])[:11]
    return {
        "format": fmt,
        "batting_team": bat_team,
        "chasing_team": chase_team,
        "form": {
            "bat": [insights.form(n, bat_team) for n in bat_xi],
            "chase": [insights.form(n, chase_team) for n in chase_xi],
        },
        "battles": {
            "bat_v_chase": insights.key_battles(bat_xi, bat_team, chase_xi, chase_team, fmt),
            "chase_v_bat": insights.key_battles(chase_xi, chase_team, bat_xi, bat_team, fmt),
        },
    }


_WATCH_BASE = {"t20": {"sr": 130, "avg": 25, "econ": 8.0}, "odi": {"sr": 85, "avg": 35, "econ": 5.5}}


def players_to_watch(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any]:
    """Players to watch on each side (read-only): each player's reasons from data the app already has. Recent form
    (last 10 innings / spells), head-to-head with the other XI, record at this ground, powerplay / death strength, and
    recent games against this opponent. A reason needs enough balls; a player with no reason isn't listed.
    The side batting first is the one defending: only its bowlers are listed, on bowling alone, each with their record
    against the chasing batters. The chasing side is the mirror: only its batters, on batting alone, v the bowlers.
    payload: {"mode", "format", "batting", "chasing", "batting_xi", "chasing_xi", "venue"}."""
    from datetime import date, timedelta

    from . import insights

    mode = app._mode_key(payload.get("mode"))
    fam = payload.get("format") if payload.get("format") in {"t20", "odi"} else "t20"
    if mode == "ipl":
        fam = "t20"
    base = _WATCH_BASE[fam]
    data = insights._load() or {}
    if not data:
        return {"available": False}
    teams = {"bat": _team_name(app, mode, payload.get("batting")), "chase": _team_name(app, mode, payload.get("chasing"))}
    xis = {"bat": [str(n) for n in (payload.get("batting_xi") or [])][:12], "chase": [str(n) for n in (payload.get("chasing_xi") or [])][:12]}
    if not teams["bat"] or not teams["chase"] or not xis["bat"] or not xis["chase"]:
        raise ValueError("Pick both teams and their XIs first.")
    venue = app._venue_bank(mode).get(str(payload.get("venue") or "")) or {}
    vkey, vfields = venue.get("_key"), data.get("venue_player_fields", [])
    vtable = data.get("venue_players", {}).get(fam, {})
    pairs = data.get("pairs", {}).get(fam, {})
    ids = {s: {n: insights._pid(n, teams[s]) for n in xis[s]} for s in teams}
    phases = {s: {r["name"]: r for r in insights.phase_rows(xis[s], teams[s], fam)} for s in teams}
    ph_name = {"pp": "powerplay", "death": "death overs"}
    bank = app._team_bank(mode)
    short = {"batter": "bat", "bowler": "bowl", "all_rounder": "all", "wicket_keeper": "keep"}
    roles = {s: {p["name"]: short.get(p.get("role")) for p in (bank.get(payload.get(k) or "") or {}).get("squad", [])}
             for s, k in (("bat", "batting"), ("chase", "chasing"))}

    def outs(n: int) -> str:
        return "never out" if not n else "out once" if n == 1 else f"out {n} times"

    year_ago = (date.today() - timedelta(days=365)).isoformat()
    recs = {s: {n: (insights.form(n, teams[s]).get(fam) or {}) for n in xis[s]} for s in teams}

    def regular(s: str, name: str, kind: str) -> bool:
        """Really bowls / bats whatever the squad list says: 5+ spells or innings in the last year, 10+ balls each."""
        balls = [b.get("balls") or 0 for b in recs[s][name].get(kind, []) if str(b.get("date") or "") >= year_ago]
        return len(balls) >= 5 and sum(balls) >= 10 * len(balls)

    plays = {"bat": {n for n in xis["bat"] if roles["bat"].get(n) in {"bowl", "all"} or regular("bat", n, "bowling")},   # defending: the bowlers
             "chase": {n for n in xis["chase"] if roles["chase"].get(n) != "bowl" or regular("chase", n, "batting")}}     # chasing: the batters

    def records(s: str, pid: str) -> tuple[list[dict[str, Any]], float]:
        """A player's record against each opponent they'll face: the ones they own first, then the ones to fear."""
        other, mine, theirs = ("chase", "bowler", "batter") if s == "bat" else ("bat", "batter", "bowler")
        found = []
        for oname, oid in ids[other].items():
            if not oid or oname not in plays[other]:
                continue
            st = insights._pair_stats(pairs.get(f"{oid}|{pid}" if s == "bat" else f"{pid}|{oid}"))
            if not st or st["balls"] < 6:
                continue
            e = insights.edge(st, fam) if st["balls"] >= 12 else "even"  # too few balls to call it
            line = f"{st['runs']} off {st['balls']}, {outs(st['outs'])}"
            text = (f"Has {oname}'s number: {line}" if s == "bat" else f"Has the edge on {oname}: {line}") if e == mine else \
                f"{oname} is on top: {line}" if e == theirs else f"v {oname}: {line}"
            found.append(((mine, theirs, "even").index(e), -st["balls"], text))
        found.sort()
        return [{"kind": "h2h", "text": t} for _, _, t in found[:3]], 1.5 * sum(1 for f in found if f[0] == 0)

    def side(s: str) -> list[dict[str, Any]]:
        defending = s == "bat"
        other = "chase" if s == "bat" else "bat"
        rows = []
        for name in xis[s]:
            pid, tags, score = ids[s][name], [], 0.0
            if not pid or name not in plays[s]:
                continue
            form = recs[s][name]
            bs, ws = form.get("bat_summary") or {}, form.get("bowl_summary") or {}
            tags, score = records(s, pid)  # head-to-head with the opponents they'll face
            # recent form
            if defending:
                pass  # their batting is over
            elif bs.get("innings", 0) >= 4 and (bs.get("strike_rate") or 0) >= base["sr"] * 1.1 and (bs.get("average") or 99) >= base["avg"]:
                tags.append({"kind": "form", "text": f"{bs['runs']} runs in last {bs['innings']}, SR {bs['strike_rate']:.0f}"}); score += 2
            elif bs.get("fifties", 0) >= 2:
                tags.append({"kind": "form", "text": f"{bs['fifties']} fifties in last {bs['innings']} innings"}); score += 1.5
            if defending and ws.get("spells", 0) >= 4 and (ws.get("wickets", 0) >= ws["spells"] * 1.5 or ((ws.get("economy") or 99) <= base["econ"] * 0.85 and ws.get("wickets", 0) >= ws["spells"])):
                tags.append({"kind": "form", "text": f"{ws['wickets']} wickets in last {ws['spells']}, economy {ws['economy']}"}); score += 2
            # at this ground
            raw = vtable.get(f"{pid}|{vkey}") if vkey else None
            if raw:
                v = dict(zip(vfields, raw))
                if not defending and v["innings"] >= 3 and v["balls"] >= 40 and v["runs"] >= 100 and v["outs"] and v["runs"] / v["outs"] >= base["avg"] * 1.2:
                    tags.append({"kind": "venue", "text": f"Strong here: {v['runs']} runs in {v['innings']} innings, avg {v['runs'] / v['outs']:.0f}"}); score += 1.5
                if defending and v["spells"] >= 3 and v["balls_bowled"] >= 48 and v["wickets"] >= v["spells"] * 1.3:
                    tags.append({"kind": "venue", "text": f"Strong here: {v['wickets']} wickets in {v['spells']} spells"}); score += 1.5
            # phase strength
            ph = phases[s].get(name) or {}
            for p in ("pp", "death"):
                b, w = (ph.get("bat") or {}).get(p) or {}, (ph.get("bowl") or {}).get(p) or {}
                if not defending and b.get("sr") and not b.get("small") and b["sr"] >= base["sr"] * (1.25 if p == "death" else 1.15):
                    tags.append({"kind": "phase", "text": f"Dangerous in the {ph_name[p]}: SR {b['sr']:.0f}"}); score += 1
                if defending and w.get("econ") and not w.get("small") and w["econ"] <= base["econ"] * (1.05 if p == "death" else 0.9):
                    tags.append({"kind": "phase", "text": f"Tight in the {ph_name[p]}: economy {w['econ']}"}); score += 1
            # recent games against this opponent
            vs = [b for b in form.get("batting", []) if b.get("opponent") == teams[other]]
            if not defending and len(vs) >= 2 and sum(b["runs"] for b in vs) >= len(vs) * base["avg"] * 1.2:
                tags.append({"kind": "team", "text": f"{sum(b['runs'] for b in vs)} runs in the last {len(vs)} games vs {teams[other]}"}); score += 1
            vw = [b for b in form.get("bowling", []) if b.get("opponent") == teams[other]]
            if defending and len(vw) >= 2 and sum(b["wickets"] for b in vw) >= len(vw) * 1.5:
                tags.append({"kind": "team", "text": f"{sum(b['wickets'] for b in vw)} wickets in the last {len(vw)} games vs {teams[other]}"}); score += 1
            if tags:
                bats, bowls = bs.get("innings", 0) >= 3, ws.get("spells", 0) >= 3
                rows.append({"name": name, "role": roles[s].get(name) or ("all" if bats and bowls else "bowl" if bowls else "bat"),  # the squad list's own role
                             "score": round(score, 1), "level": "high" if score >= 5 else "watch", "tags": tags[:5]})
        rows.sort(key=lambda r: -r["score"])
        return rows[:5]

    return {"available": True, "format": fam, "venue": venue.get("name"), "teams": teams,
            "sides": {s: side(s) for s in teams},
            "note": "From recent form (last 10), head-to-head, this ground and phase records. Bowlers for the defending side, batters for the chasing side, with their records against each other. Chasing / defending splits aren't in the data yet."}


def compare_players(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any]:
    """Two players side by side: career, last 10, phases, record at the selected ground, and against each other."""
    from . import insights

    mode = app._mode_key(payload.get("mode"))
    fmt = payload.get("format") if payload.get("format") in {"t20", "odi"} else "t20"
    loaded = ml_model.load_store() or {}
    store = loaded.get("store", {})
    venue = app._venue_bank(mode).get(str(payload.get("venue") or "")) or {}
    vkey = venue.get("_key")
    data = insights._load() or {}
    vfields = data.get("venue_player_fields", [])
    vtable = data.get("venue_players", {}).get(fmt, {})

    def one(spec: dict[str, Any]) -> dict[str, Any]:
        name = str(spec.get("name") or "")
        team = _team_name(app, mode, spec.get("team"))
        pid = ml_model.resolve_id(name, fmt, team)
        c = store.get("players", {}).get(fmt, {}).get(pid) if pid else None
        out: dict[str, Any] = {"name": name, "team": team, "team_code": spec.get("team"), "found": bool(c)}
        if c:
            out["career"] = {
                "matches": c.get("matches", 0), "runs": c.get("runs", 0), "balls": c.get("balls", 0),
                "average": round(c["runs"] / c["outs"], 1) if c.get("outs") else None,
                "strike_rate": round(c["runs"] * 100 / c["balls"], 1) if c.get("balls") else None,
                "wickets": c.get("wickets", 0), "overs": round(c.get("balls_bowled", 0) / 6, 1),
                "economy": round(c["runs_conceded"] * 6 / c["balls_bowled"], 2) if c.get("balls_bowled") else None,
                "bowl_avg": round(c["runs_conceded"] / c["wickets"], 1) if c.get("wickets") else None,
                "usual_position": round(c["pos_sum"] / c["pos_n"], 1) if c.get("pos_n") else None,
            }
        f = insights.form(name, team)
        out["form"] = {k: (f.get(fmt) or {}).get(k) for k in ("bat_summary", "bowl_summary")} if f.get("found") else None
        ph = insights.phase_rows([name], team, fmt)[0]
        out["phases"] = {"bat": ph["bat"], "bowl": ph["bowl"], "bats": ph["bats"], "bowls": ph["bowls"]}
        raw = vtable.get(f"{pid}|{vkey}") if pid and vkey else None
        out["venue"] = dict(zip(vfields, raw)) if raw else None
        return out

    # each player is {"name", "team"} (the page); a plain name is accepted too
    a, b = ({"name": str(x)} if isinstance(x, str) else x if isinstance(x, dict) else {} for x in (payload.get("a"), payload.get("b")))
    pa, pb = one(a), one(b)
    vs = {
        "a_bats": insights.head_to_head(pa["name"], pa["team"], pb["name"], pb["team"]).get(fmt),
        "b_bats": insights.head_to_head(pb["name"], pb["team"], pa["name"], pa["team"]).get(fmt),
    }
    return {"format": fmt, "venue": venue.get("name"), "a": pa, "b": pb, "vs": vs,
            "phase_labels": (["Powerplay", "Middle", "Death"])}


def venue_report(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any]:
    """Everything about the selected ground: results, scoring by phase, toss, and the XIs' records there."""
    from . import insights

    mode = app._mode_key(payload.get("mode"))
    fmt = payload.get("format") if payload.get("format") in {"t20", "odi"} else "t20"
    code = str(payload.get("venue") or "")
    if code.startswith("custom:"):
        return {"available": False, "name": code[7:], "reason": "This ground isn't in the match data yet."}
    venue = app._venue_bank(mode).get(code)
    if not venue:
        return {"available": False, "name": code, "reason": "Unknown ground."}
    key = venue.get("_key")
    kind = venue.get("_kind") or ("club" if mode == "ipl" else "international")
    if mode == "ipl" and fmt == "odi":
        kind = "international"  # IPL grounds' ODI history comes from internationals
    loaded = ml_model.load_store()
    store = (loaded or {}).get("store", {})
    stats = store.get("venue_stats", {}).get(kind, {}).get(key or "", {}).get(fmt)
    base = {"name": venue["name"], "city": venue.get("city", ""), "country": venue.get("country", ""),
            "format": fmt, "competition": "IPL" if kind == "club" else "internationals"}
    if not stats:
        return {**base, "available": False, "reason": f"No {fmt.upper()} {base['competition']} at this ground in the data yet."}

    n = stats["matches"]
    pf = store["venue_stats_fields"]["phase"]
    ph = dict(zip(pf, stats["phase"]))
    labels = ("Powerplay (1–6)", "Middle (7–15)", "Death (16–20)") if fmt == "t20" else ("Powerplay (1–10)", "Middle (11–40)", "Death (41–50)")
    phases = [{"label": labels[i], "runs": round(ph[f"{p}_runs"] / n, 1), "wickets": round(ph[f"{p}_wkts"] / n, 1)}
              for i, p in enumerate(("pp", "mid", "death"))]
    recent = [dict(zip(store["venue_stats_fields"]["recent"], r)) for r in reversed(stats["recent"])]

    # the ticked XIs' records at this ground
    data = insights._load() or {}
    fields = data.get("venue_player_fields", [])
    table = data.get("venue_players", {}).get(fmt, {})

    def player_rows(names: list[str], team_code: str | None) -> list[dict[str, Any]]:
        team_name = _team_name(app, mode, team_code)
        rows = []
        for name in names:
            pid = ml_model.resolve_id(name, fmt, team_name) or ml_model.resolve_id(name, "t20" if fmt == "odi" else "odi", team_name)
            raw = table.get(f"{pid}|{key}") if pid else None
            r = dict(zip(fields, raw)) if raw else None
            rows.append({
                "name": name,
                "played": bool(r),
                "innings": r["innings"] if r else 0,
                "runs": r["runs"] if r else 0,
                "average": round(r["runs"] / r["outs"], 1) if r and r["outs"] else None,
                "strike_rate": round(r["runs"] * 100 / r["balls"], 1) if r and r["balls"] else None,
                "best": r["best"] if r else None,
                "fifties": r["fifties"] if r else 0,
                "wickets": r["wickets"] if r else 0,
                "economy": round(r["runs_conceded"] * 6 / r["balls_bowled"], 2) if r and r["balls_bowled"] else None,
                "bowl_spells": r["spells"] if r else 0,
            })
        return rows

    return {
        **base,
        "available": True,
        "matches": n,
        "bat_first_win_pct": round(stats["bat_first_won"] * 100 / stats["decided"], 1) if stats["decided"] else None,
        "chase_win_pct": round((stats["decided"] - stats["bat_first_won"]) * 100 / stats["decided"], 1) if stats["decided"] else None,
        "avg_first": round(stats["first_total_sum"] / n),
        "par": round(app._venue_average_score(venue, fmt)),
        "highest": stats["highest"],
        "lowest_defended": stats["lowest_defended"],
        "highest_chased": stats["highest_chased"],
        "toss": {
            "winner_won_pct": round(stats["toss_winner_won"] * 100 / stats["toss_decided"], 1) if stats["toss_decided"] else None,
            "chose_bowl_pct": round(stats["toss_chose_bowl"] * 100 / stats["toss_decided"], 1) if stats["toss_decided"] else None,
        },
        "phases": phases,
        "recent": recent,
        "players": {
            "bat": player_rows(list(payload.get("batting_xi") or [])[:11], payload.get("batting")),
            "chase": player_rows(list(payload.get("chasing_xi") or [])[:11], payload.get("chasing")),
        },
        "teams": {"bat": _team_name(app, mode, payload.get("batting")), "chase": _team_name(app, mode, payload.get("chasing"))},
    }


def phase_stats(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any]:
    """Powerplay / middle / death numbers for both ticked XIs, plus 'best at…' callouts."""
    from . import insights

    mode = app._mode_key(payload.get("mode"))
    fmt = payload.get("format") if payload.get("format") in {"t20", "odi"} else "t20"
    out: dict[str, Any] = {"format": fmt, "labels": (["Powerplay (1–6)", "Middle (7–15)", "Death (16–20)"] if fmt == "t20"
                                                    else ["Powerplay (1–10)", "Middle (11–40)", "Death (41–50)"]),
                           "min_bat_balls": insights.MIN_BAT_BALLS, "min_bowl_balls": insights.MIN_BOWL_BALLS, "teams": {}}
    for side, key, xi_key in (("bat", "batting", "batting_xi"), ("chase", "chasing", "chasing_xi")):
        team = _team_name(app, mode, payload.get(key))
        rows = insights.phase_rows(list(payload.get(xi_key) or [])[:11], team, fmt)
        out["teams"][side] = {"name": team, "rows": rows, "callouts": insights.phase_callouts(rows, fmt)}
    return out


def xi_read(app: ModuleType, payload: dict[str, Any], picture: bool = False) -> dict[str, Any]:
    """Playing XIs from a team sheet (pasted text, or a picture read by Windows): see xi_reader.py."""
    from . import pitch_report, xi_reader

    mode = app._mode_key(payload.get("mode"))
    fmt = payload.get("format") if payload.get("format") in {"t20", "odi"} else "t20"
    want = "chase" if payload.get("side") == "chase" else "bat"
    bank = app._team_bank(mode)
    teams = {}
    for side, key in (("bat", "batting"), ("chase", "chasing")):
        code = str(payload.get(key) or "")
        t = bank.get(code)
        if t:
            teams[side] = {"code": code, "name": t.get("name", code), "squad": [p["name"] for p in t.get("squad", [])]}
    if want not in teams:
        raise ValueError("Pick the team first.")
    text = pitch_report.image_text(str(payload.get("image") or "")) if picture else str(payload.get("text") or "")[:6000]
    if not text.strip():
        raise ValueError("Paste the team list first." if not picture else "No text found in that picture.")
    store = (ml_model.load_store() or {}).get("store") or {}

    def lookup(name: str, side: str) -> str | None:  # a player in the match data, outside this squad
        pid = ml_model.resolve_id(name, fmt, teams[side]["name"])
        return (store.get("player_names") or {}).get(pid) if pid else None

    out = xi_reader.read(text, teams, want, lookup)
    out["text"] = text
    out["from_picture"] = picture
    out["teams"] = {s: teams[s]["name"] for s in out["sides"]}
    out["codes"] = {s: teams[s]["code"] for s in out["sides"]}
    out["can_save_squad"] = False  # Big Bash keeps club squads you save from a team sheet
    return out


def xi_link(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any]:
    """Both Playing XIs from a CREX match link after the toss (crex_xi.py), matched like a pasted team sheet."""
    from . import crex_xi, match_link

    url = str(payload.get("url") or "").strip()
    if not url:
        raise ValueError("Paste the CREX match link first.")
    got = crex_xi.read(url)
    mode = app._mode_key(payload.get("mode"))
    names = {**match_link.SHORT, **{str(c).lower(): t.get("name", c) for c, t in app._team_bank(mode).items()}}
    picked = {_team_name(app, mode, payload.get(k)) for k in ("batting", "chasing")}
    on_page = [names.get(t["code"].lower(), t["code"]) for t in got["teams"]]
    if not picked & set(on_page):
        raise ValueError(f"That page is for {' v '.join(on_page)}. Pick those teams first.")
    out = xi_read(app, {**payload, "text": crex_xi.as_sheet(got, names)})
    out["link"] = {"confirmed": got["confirmed"], "heading": got["heading"], "url": got["url"], "teams": on_page}
    if not got["confirmed"]:
        out["note"] = "CREX hasn't published the Playing XIs yet (it shows the squads), so your XIs weren't changed. Try again after the toss."
    return out


def toss_advice(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any]:
    """Bat or bowl first? The model's pre-match chance for each team batting first and chasing (your pitch and dew
    calls included), plus how batting first has gone at this ground."""
    mode = app._mode_key(payload.get("mode"))
    a, b = payload.get("batting"), payload.get("chasing")
    base = {k: v for k, v in payload.items() if k not in ("batting_crease", "chasing_crease", "runs", "wickets", "overs", "save")}
    swapped = {**base, "batting": b, "chasing": a, "batting_xi": base.get("chasing_xi"), "chasing_xi": base.get("batting_xi"),
               "batting_impact": base.get("chasing_impact"), "chasing_impact": base.get("batting_impact"),
               "batting_order_set": base.get("chasing_order_set"), "chasing_order_set": base.get("batting_order_set")}
    _pk, dew_key = _conditions(payload)
    dew = settings.dew_shift(dew_key) or 0.0

    def bat_first(p: dict[str, Any]) -> float | None:
        v = _pre_match_chance(app, p)  # batting-first side's chance (pitch already in the par)
        if v is None:
            return None
        if dew:  # your dew call helps the chasing side, as in every prediction
            v = round(100 - _dew_shift(1 - v / 100, dew) * 100, 1)
        return v

    a_bat, b_bat = bat_first(base), bat_first(swapped)
    if a_bat is None or b_bat is None:
        return {"available": False}
    a_chase, b_chase = round(100 - b_bat, 1), round(100 - a_bat, 1)
    a_name, b_name = _team_name(app, mode, a), _team_name(app, mode, b)

    def pick(bat: float, chase: float) -> dict[str, Any]:
        edge = round(bat - chase, 1)
        return {"choice": "bat" if edge > 0 else "bowl", "edge": abs(edge), "close": abs(edge) < 2.0}

    venue = None
    try:
        v = venue_report(app, payload)
        if v.get("available"):
            venue = {"name": v.get("name"), "matches": v.get("matches"), "bat_first_win_pct": v.get("bat_first_win_pct"),
                     "chase_win_pct": v.get("chase_win_pct"), "toss": v.get("toss")}
    except Exception:  # noqa: BLE001 - the ground's record is extra context
        pass
    return {"available": True, "teams": {"a": {"code": a, "name": a_name, "bat": a_bat, "chase": a_chase, **pick(a_bat, a_chase)},
                                          "b": {"code": b, "name": b_name, "bat": b_bat, "chase": b_chase, **pick(b_bat, b_chase)}},
            "dew": DEW[dew_key][0] if dew else None, "venue": venue}


@own_result.left_out("pre")
def _pre_match_chance(app: ModuleType, payload: dict[str, Any]) -> float | None:
    """Model's pre-match batting-first win chance (%) for the XIs in the payload."""
    try:
        context, _ = _build_context(app, {**payload, "runs": 0, "wickets": 0, "overs": 0, "par": payload.get("par")})
        built = ml_model.build_features(context)
        if built is None:
            return None
        return round(ml_model.predict_probability([built[0]])[0] * 100, 1)
    except Exception:  # noqa: BLE001 - the comparison is a nice-to-have
        return None


def suggest_xi(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any]:
    """Strongest balanced XI for one side, with reasons, and the model's view of the change."""
    from . import saved_teams, selection

    mode = app._mode_key(payload.get("mode"))
    fmt = payload.get("format") if payload.get("format") in {"t20", "odi"} else "t20"
    side = "chase" if payload.get("side") == "chase" else "bat"
    own_key, opp_key = ("chasing", "batting") if side == "chase" else ("batting", "chasing")
    own_xi_key, opp_xi_key = ("chasing_xi", "batting_xi") if side == "chase" else ("batting_xi", "chasing_xi")
    preset = app._team_bank(mode).get(str(payload.get(own_key) or ""))
    if not preset:
        return {"available": False}
    opponent = _team_name(app, mode, payload.get(opp_key))
    opp_xi = list(payload.get(opp_xi_key) or [])[:11] or _team_default_xi(app, mode, payload.get(opp_key))
    foreign = None
    if mode == "ipl":
        national = {t["name"]: [p["name"] for p in t.get("squad", [])] for t in app._team_bank("international").values()}
        foreign = selection.foreign_players(national, ml_model.load_store() or {})
    out = selection.suggest(saved_teams.only_squad(preset.get("squad", []), mode, str(payload.get(own_key) or ""), fmt), preset["name"], opponent, opp_xi, fmt, is_ipl=mode == "ipl", foreign=foreign)
    if not out.get("available"):
        return out
    current = list(payload.get(own_xi_key) or [])[:11]
    out["side"] = side
    out["same_as_current"] = sorted(current) == sorted(out["xi"])
    out["changes"] = {"in": [n for n in out["xi"] if n not in current], "out": [n for n in current if n not in out["xi"]]}
    base = {**payload, opp_xi_key: opp_xi}
    now = _pre_match_chance(app, base) if len(current) == 11 else None
    new = _pre_match_chance(app, {**base, own_xi_key: out["xi"]})
    flip = (lambda v: None if v is None else round(100 - v, 1)) if side == "chase" else (lambda v: v)
    out["model_check"] = {"current": flip(now), "suggested": flip(new)}
    return out


def _par_key(payload: dict[str, Any]) -> str:
    return json.dumps({k: v for k, v in payload.items() if k not in ("runs", "wickets", "overs", "save")}, sort_keys=True, default=str)


def _warm_par(app: ModuleType, payload: dict[str, Any], kind: str) -> None:
    """Start working out the par-by-wickets grid as soon as a prediction comes in, so the page doesn't wait for it."""
    from . import par_grid as pg

    if payload.get("_no_warm"):  # the start-up practice run only loads things; it mustn't start heavy grid work
        return
    base = {k: v for k, v in payload.items() if k not in ("runs", "wickets", "overs", "save")}
    if kind == "first":
        fmt = "odi" if payload.get("format") == "odi" else "t20"
        wickets = int(payload.get("wickets") or 0)
        if wickets >= 10 or _clean_overs(payload.get("overs"), fmt) >= FORMAT_MAX_BALLS[fmt] / 6:
            # the innings is over: the page now shows the chase (web/app.js pgRequest)
            kind = "chase"
            base.update(target=int(payload.get("runs") or 0) + 1, first_wickets=wickets, first_overs=payload.get("overs"))
    todo = [{**base, "kind": kind, "even": even} for even in (False, True)]
    todo = [r for r in todo if not pg.is_fresh(_par_key(r))]
    if todo:
        threading.Thread(target=lambda: [par_grid(app, r) for r in todo], daemon=True, name="par-warm").start()


@own_result.left_out("par")
def par_grid(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any]:
    """Par by wickets: the 50/50 score for every over and number of wickets down (first innings or chase)."""
    from . import par_grid as pg

    fmt = payload.get("format") if payload.get("format") in {"t20", "odi"} else "t20"
    kind = "chase" if payload.get("kind") == "chase" else "first"
    _pk, dew_key = _conditions(payload)
    dew = settings.dew_shift(dew_key) or 0.0
    if kind == "chase":
        target = max(1, min(800, int(payload.get("target") or 1)))
        ctx_payload = {**payload, "runs": target - 1, "wickets": 10, "overs": FORMAT_MAX_BALLS[fmt] / 6, "save": False}
    else:
        target = None
        ctx_payload = {**payload, "runs": 0, "wickets": 0, "overs": 0, "save": False}
    key = _par_key(payload)

    def make():
        context, _ = _build_context(app, ctx_payload)
        even = bool(payload.get("even"))
        gap = _at_break(app, payload, target, fmt)[1] if kind == "chase" and not even else 0.0  # (two equal sides: no team's own break)
        return pg.chase(context, target, dew=dew, even=even, gap=gap) if kind == "chase" else pg.first_innings(context, dew=dew, even=even)

    out = pg.cached(key, make)
    return out or {"kind": kind, "grid": None}


def resources(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any]:
    """Batters still to come and the bowlers' overs left, for the result panels."""
    from . import resources as res
    return res.resources(app, payload, _team_name)


def _accuracy_report() -> dict[str, Any]:
    """The accuracy report with the IPL's row from its own models, as on the Accuracy page."""
    report = json.loads((ML_DIR / "accuracy_report.json").read_text(encoding="utf-8"))
    if ipl_models.ready():
        try:
            own = json.loads((ipl_models.FOLDER / "accuracy_report.json").read_text(encoding="utf-8"))
            report["by_competition"]["IPL"] = own["by_competition"]["IPL"]
        except (OSError, ValueError, KeyError, TypeError):
            pass
    return report


def scorecard(app: ModuleType) -> dict[str, Any]:
    """Home-page scorecard: per competition and season on unseen matches, plus your saved predictions' record."""

    try:
        out = json.loads((ML_DIR / "scorecard.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        out = {"groups": {}}
    try:  # the same "during the 1st innings" figure as the Accuracy page and History (every over counted once)
        report = _accuracy_report()
        for name, group in out["groups"].items():
            cell = ((report["by_competition"].get(name) or {}).get("mid_innings") or {}).get(report["chosen"])
            if cell and group.get("mid_innings"):
                group["mid_innings"]["pct"] = round(cell["accuracy"] * 100, 1)
    except (OSError, ValueError, KeyError, TypeError):
        pass
    try:
        _items, summary = _with_model_checks(app)
        out["yours"] = summary.get("all")
    except Exception:  # noqa: BLE001 - your record is a nice-to-have
        out["yours"] = None
    return out


def phase_par() -> dict[str, Any]:
    """Over-by-over par curves (scripts/phase_par.py): share of the total and wickets down after each over."""
    path = ROOT / "data" / "ml" / "phase_par.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"groups": {}}


def photos() -> dict[str, str]:
    """Photos for the page: {"hero": url, "ipl:hero": url, "logo:CSK": url, ...}.

    Theme-edited copies (web/img/theme) win over files dropped straight into web/img. "ipl:" photos are shown
    while the IPL switch is on; "logo:" entries are the cut-out team logos (scripts/team_logos.py).
    """
    out: dict[str, str] = {}
    ipl = WEB_DIR / "img" / "theme" / "ipl"
    if ipl.is_dir():
        for f in sorted(ipl.glob("*.jpg")):
            out[f"ipl:{f.stem.lower()}"] = f"/static/img/theme/ipl/{f.name}"
    logos = WEB_DIR / "img" / "logos"
    if logos.is_dir():
        for f in sorted(logos.glob("*.png")):
            out[f"logo:{f.stem.upper()}"] = f"/static/img/logos/{f.name}"
    # theme-edited copies (web/img/theme) first, then anything dropped straight into web/img
    for folder, prefix in ((WEB_DIR / "img" / "theme", "/static/img/theme/"), (WEB_DIR / "img", "/static/img/")):
        if not folder.is_dir():
            continue
        for ext in (".jpg", ".jpeg", ".webp", ".png", ".avif"):
            for f in sorted(folder.glob(f"*{ext}")):
                out.setdefault(f.stem.lower(), prefix + f.name)
    return out


def top_teams(app: ModuleType, mode: str) -> dict[str, Any]:
    """Home page: teams ranked by rating (Elo) with their last five T20 results."""
    from . import teams as team_data

    mode = app._mode_key(mode)
    loaded = ml_model.load_store()
    elo = ((loaded or {}).get("store", {}).get("elo", {}) or {}).get("t20", {})
    rows = []
    for code, preset in app._team_bank(mode).items():
        key = ml_model._team_key(preset["name"])
        if key not in elo:
            continue
        form = team_data.form(preset["name"], "t20", last=5)
        latest = preset.get("_latest_xi", {}).get("t20", {})
        rows.append({"code": code, "name": preset["name"], "elo": round(elo[key]),
                     "last5": [g["result"] for g in form["games"]], "win_pct": form["win_pct"],
                     "last_match": latest.get("date"), "squad": len(preset.get("squad", []))})
    rows.sort(key=lambda r: -r["elo"])
    return {"mode": mode, "teams": rows[:10]}


def team_record(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any]:
    """Team head-to-head (all meetings in this format) plus each side's last 10 results."""
    from . import teams

    mode = app._mode_key(payload.get("mode"))
    fmt = payload.get("format") if payload.get("format") in {"t20", "odi"} else "t20"
    bat = _team_name(app, mode, payload.get("batting"))
    chase = _team_name(app, mode, payload.get("chasing"))
    venue = app._venue_bank(mode).get(str(payload.get("venue") or "")) or {}
    return {
        "h2h": teams.head_to_head(bat, chase, fmt, venue.get("_key")),
        "form": {"bat": teams.form(bat, fmt), "chase": teams.form(chase, fmt)},
        "venue": venue.get("name"),
        "format": fmt,
    }


def head_to_head(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any]:
    from . import insights

    mode = app._mode_key(payload.get("mode"))
    return insights.head_to_head(
        str(payload.get("batter") or ""), _team_name(app, mode, payload.get("batter_team")),
        str(payload.get("bowler") or ""), _team_name(app, mode, payload.get("bowler_team")),
    )


# --------------------------------------------------------------------------- history
def _attach_pre_calls(items: list[dict[str, Any]]) -> None:
    """For each match in History, the model's own call before the first ball, from the replay archive: worked out with
    only what was known before that match and the XIs that actually played, and kept only for matches the model never
    trained on (from replay.TEST_START). Re-running today's model on a past match wouldn't be fair: its ratings already
    include that match's result. The archive keeps the favourite's chance and whether it lost (an upset), so the
    favourite is the winner, or the loser after an upset. Matched by the archive's own id, else teams, format and date
    (within a day). Sets e["pre_call"] = {"team", "pct", "right"}."""
    from datetime import date

    from . import replay

    def day(text: str) -> date | None:
        try:
            return date.fromisoformat(str(text)[:10])
        except ValueError:
            return None

    key = ml_model._team_key
    by_teams: dict[tuple, list[dict[str, Any]]] = {}
    by_id: dict[str, dict[str, Any]] = {}
    for m in replay._quick_index() or []:
        if not m.get("m") or m.get("date", "") < replay.TEST_START or m.get("bat_won") not in (0, 1):
            continue
        by_teams.setdefault((frozenset((key(m["bat"]), key(m["chase"]))), str(m.get("format") or "").lower()), []).append(m)
        by_id[str(m["id"])] = m
    for e in items:
        mid = str(e.get("match_id") or "")
        m = by_id.get(mid[3:]) if mid.startswith("cs:") else None
        if m is None:
            d0 = day(e.get("match_date") or e.get("timestamp") or "")
            teams = frozenset((key(str(e.get("batting_first_team") or "")), key(str(e.get("chasing_team") or ""))))
            near = [(abs((day(c["date"]) - d0).days), c) for c in by_teams.get((teams, str(e.get("format") or "").lower()), [])] if d0 else []
            near = [x for x in near if x[0] <= 1]
            m = min(near, key=lambda x: x[0])[1] if near else None
        if m is None:
            continue
        winner, loser = (m["bat"], m["chase"]) if m["bat_won"] else (m["chase"], m["bat"])
        right = not m["m"]["upset"]
        e["pre_call"] = {"team": winner if right else loser, "pct": round(float(m["m"]["fav"]), 1), "right": right}


def _attach_preview_calls(items: list[dict[str, Any]]) -> None:
    """Your own saves keep what the preview picked for that match when you saved it (predict: "preview_call"). That is
    the pick History shows as "Preview before the match" beside your call, and counts in the "Before the match" pie
    straight away, before the match data has the match. right: None while the result isn't in."""
    for e in items:
        pc = e.get("preview_call")
        if e.get("auto") or not isinstance(pc, dict) or not pc.get("team"):
            continue
        status = (e.get("outcome") or {}).get("status")
        right = None
        if status in ("right", "wrong"):
            pick, bat, chs = e.get("predicted_winner"), e.get("batting_first_team"), e.get("chasing_team")
            winner = pick if status == "right" else (chs if pick == bat else bat)
            right = pc["team"] == winner
        e["pre_call"] = {"team": pc["team"], "pct": pc.get("pct"), "right": right, "yours": True}


def _check_why(app: ModuleType, e: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    """What moved a model check, and a note. Checks saved before 27 Dec 2026 don't have it, so it is worked out again by
    today's model; that only explains the old call while it still picks the same team, and it says so."""
    try:
        mid = str(e.get("match_id") or "")
        why = cached_check(app, mid).get("why")
        if why is not None:
            return why, ""
        again = innings_break_check(app, mid)
        if not again.get("why") or again.get("pick") != e.get("predicted_winner"):
            return None, ""
        now, then = (int(float(p) + 0.5) for p in (again["pick_pct"], max(e["batting_first_win_probability"], e["chasing_win_probability"])))
        return again["why"], "" if now == then else f"The reasons were worked out again by today's model, which gives {again['pick']} {now}%."
    except Exception:  # noqa: BLE001 - an extra; the details work without it
        logging.getLogger(__name__).warning("Reasons of a model check failed", exc_info=True)
        return None, ""


_SHOWN: dict[str, Any] = {"app": None, "items": []}  # the History list this app last sent (never kept online: many visitors)


def match_details(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any]:
    """The small round icon on a History card: how the prediction and the match went (match_story)."""
    from . import live_results, match_story, tracking
    key, ts, auto = str(payload.get("key") or ""), str(payload.get("ts") or ""), bool(payload.get("auto"))

    def saves(items: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
        group = [e for e in items if e.get("match_key") == key and bool(e.get("auto")) == auto]
        return group, next((e for e in group if str(e.get("timestamp")) == ts), None)

    group, main = saves(_SHOWN["items"] if _SHOWN["app"] is app else [])  # what the page shows: no need to check it all again
    if not main:
        group, main = saves(history(app)["items"])
    if not main:
        raise ValueError("That match isn't in History any more.")
    why_note, why = "", main.get("why") or {}
    if why and abs(float(why.get("shown") or 0) - float(main.get("batting_first_win_probability") or 0)) > 1:
        main = {**main, "why": None}  # steps that don't lead to the number on the card explain nothing
    if auto and not main.get("why") and not str(main.get("match_id") or "").startswith("cs:"):
        why, why_note = _check_why(app, main)
        main = {**main, "why": why}
    when = None
    if not main.get("auto") and str(main.get("match_key") or "").startswith(("m|", "s|")):  # its own evening, not the match next to it
        when = tracking._d(main["match_date"]), set()
    hit, fetch = tracking.find_live(main, tracking._live(), when) if not when or main["match_key"].startswith("m|") else None, None
    if hit and not getattr(app, "PUBLIC", False) and live_results.status().get("enabled") and not live_results.scorecard(hit["id"]):
        fetch = {"id": hit["id"], "cost": live_results.SCORECARD_COST}
    out = match_story.tell(main, group, bool(fetch), str((hit or {}).get("margin") or "") if (hit or {}).get("result") == "won" else "",
                           lambda file_id: _match_forecasts(app, main, group, file_id))
    return {**out, "why_note": why_note, "fetch": fetch if (out["match"] or {}).get("source") in (None, "saves") else None}


def history(app: ModuleType) -> dict[str, Any]:
    """Saved predictions, each checked against the real result where one is known."""

    items, summary = _with_model_checks(app)  # your predictions + the model's checked matches, one per match
    try:
        _attach_pre_calls(items)  # the model's own call before the first ball, from the replay archive
    except Exception:  # noqa: BLE001 - an extra; History works without it
        logging.getLogger(__name__).warning("Before-the-match calls failed", exc_info=True)
    _attach_preview_calls(items)
    if not getattr(app, "PUBLIC", False):
        try:  # which save locked the real-world record (🔒), and which were repeats
            from . import validation
            validation.mark_history(validation.database_path(), items)
        except Exception:  # noqa: BLE001 - an extra; History works without it
            logging.getLogger(__name__).warning("Real-world record marks failed", exc_info=True)
    # the model's own score on unseen matches, for comparison with yours
    bench: dict[str, float] = {}
    try:
        rep = json.loads((ML_DIR / "accuracy_report.json").read_text(encoding="utf-8"))
        allm = rep["by_competition"]["All matches"]
        for stage in ("pre_match", "mid_innings", "innings_break"):
            bench[stage] = round(allm[stage][rep["chosen"]]["accuracy"] * 100, 1)
        ch = json.loads((ML_DIR / "chase_accuracy.json").read_text(encoding="utf-8"))
        bench["chase"] = round(ch["overall"][ch["chosen"]]["accuracy"] * 100, 1)
    except (OSError, KeyError, ValueError):
        pass
    summary["tracker"]["model_pct"] = bench
    try:  # your pitch calls against what the first innings actually made
        from . import pitch_report
        summary["pitch"] = pitch_report.checks(items, lambda e: _usual_par(app, e))
    except Exception:  # noqa: BLE001 - an extra; History works without it
        logging.getLogger(__name__).warning("Pitch-call check failed", exc_info=True)
    try:  # the text file of your pitch reports, the pars and what was really made
        from . import pitch_log
        pitch_log.update(app, items, lambda e: _usual_par(app, e), "main app, IPL and internationals")
    except Exception:  # noqa: BLE001 - an extra; History works without it
        logging.getLogger(__name__).warning("Pitch report record failed", exc_info=True)
    if not getattr(app, "PUBLIC", False):
        _SHOWN.update(app=app, items=items)
    return {"items": items, "summary": summary}


def _usual_par(app: ModuleType, entry: dict[str, Any]) -> int | None:
    """The ground's usual first-innings score for a saved prediction (before any pitch adjustment)."""
    setup = entry.get("setup") or {}
    mode = app._mode_key(setup.get("mode") or entry.get("mode"))
    fmt = str(setup.get("format") or entry.get("format") or "t20").lower()
    if fmt not in {"t20", "odi"}:
        return None
    code = str(setup.get("venue") or "")
    if not code:
        return None
    if code.startswith("custom:"):
        return _custom_par(mode).get(fmt)
    venue = app._venue_bank(mode).get(code)
    return round(app._venue_average_score(venue, fmt)) if venue else None


def _your_result(entry: dict[str, Any]) -> bool:
    return bool(entry.get("actual")) and "model check" not in str(entry["actual"].get("note") or "")


def _other_saves(items: list[dict[str, Any]], entry: dict[str, Any]) -> list[dict[str, Any]]:
    """Your other saves of the same match."""
    from . import tracking
    keys = [e["match_key"] for e in tracking.enrich(items)[0]]
    mine = keys[next(i for i, e in enumerate(items) if e is entry)]
    return [e for e, k in zip(items, keys) if k == mine and e is not entry and not e.get("auto")]


def set_result(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any]:
    """Set (or clear) the real result of the match of one saved prediction, found by its timestamp. A match has one
    result, so a result entered earlier on another save of it is replaced (or cleared) too."""
    stamp = str(payload.get("timestamp") or "")
    winner = payload.get("winner")  # a team name, "No result", or None to clear and use the data again
    with saving(app):
        items = app._read_history()
        for entry in items:
            if entry.get("timestamp") == stamp:
                # when the result was first entered: a call made after that is not counted (tracking.mark_late)
                known = [str(entry["actual"]["at"])] if (entry.get("actual") or {}).get("at") else []
                for other in _other_saves(items, entry):
                    if _your_result(other):
                        old = other.pop("actual")
                        known += [str(old["at"])] if old.get("at") else []
                if winner:
                    entry["actual"] = {"winner": str(winner), "note": "Result entered by you",
                                       "at": min([*known, datetime.now().strftime("%Y-%m-%d %H:%M:%S")])}
                else:
                    entry.pop("actual", None)
                break
        else:
            raise ValueError("That prediction wasn't found in your history.")
        app._write_history(items)
    return history(app)


def set_practice(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any]:
    """Mark a saved prediction (and so its match) as a practice run, not counted, or as a real match."""
    stamp = str(payload.get("timestamp") or "")
    with saving(app):
        items = app._read_history()
        for entry in items:
            if entry.get("timestamp") == stamp:
                entry["practice"] = bool(payload.get("practice"))
                try:  # the real-world record keeps the locked call and logs this note
                    from . import validation
                    fmt = str(entry.get("format") or "").lower()
                    validation.note_practice(validation.database_path(), validation.competition(str(entry.get("mode") or ""), fmt),
                                             fmt, entry.get("batting_first_team") or "", entry.get("chasing_team") or "",
                                             stamp[:10], bool(payload.get("practice")))
                except Exception:  # noqa: BLE001 - History's own switch still works
                    logging.getLogger(__name__).warning("Could not note practice in the real-world record", exc_info=True)
                break
        else:
            raise ValueError("That prediction wasn't found in your history.")
        app._write_history(items)
    return history(app)


def _shows_chase_end(items: list[dict[str, Any]], changed: list[dict[str, Any]], end: dict[str, Any]) -> bool:
    """Does History show this chase's result on the saves it was noted on? Not when you set the match's result yourself,
    on whichever save of it, or the match data has it: those stay, so the page must not say "Result saved"."""
    from . import tracking
    mine = {id(e) for e in changed}
    shown = [out["outcome"] for e, out in zip(items, tracking.enrich(items)[0]) if id(e) in mine]
    return any(o.get("source") == "chase" or (not end["winner"] and o["status"] == "waiting") for o in shown)


def _keep_chase_end(items: list[dict[str, Any]], entry: dict[str, Any]) -> None:
    """A finished live chase deleted from History leaves its result with the other saves of that match."""
    end = chase_end.of(entry)
    others = _other_saves(items, entry) if end else []
    if others and not any(chase_end.of(e) for e in others):
        others[0]["chase_end"] = {"target": entry.get("target"), "at": entry.get("timestamp"), **end}


def delete_entry(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any]:
    """Delete one saved prediction (found by its timestamp). The removed entry and its place in the list are sent
    back, so the page can offer Undo (restore_entries)."""
    stamp = str(payload.get("timestamp") or "")
    removed = None
    with saving(app):
        items = app._read_history()
        for i, entry in enumerate(items):
            if entry.get("timestamp") == stamp:
                if _your_result(entry):  # the result belongs to the match: it stays with the saves that are left
                    others = _other_saves(items, entry)
                    if others and not any(e.get("actual") for e in others):
                        others[0]["actual"] = dict(entry["actual"])
                _keep_chase_end(items, entry)
                del items[i]
                app._write_history(items)
                removed = [{"index": i, "entry": entry}]
                break
    if removed:
        return {**history(app), "removed": removed}
    mid = str(payload.get("match_id") or "")
    if mid:  # a model check: hidden from History (Undo shows it again)
        _set_hidden_check(mid, True)
        return {**history(app), "removed": [{"hidden": mid}]}
    raise ValueError("That prediction wasn't found in your history (maybe it was already deleted).")


def restore_entries(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any]:
    """Undo for delete / clear: put the removed entries back where they were (skipping any already there)."""
    removed = payload.get("removed")
    if not isinstance(removed, list):
        raise ValueError("Nothing to restore.")
    for r in removed:
        if isinstance(r, dict) and r.get("hidden"):
            _set_hidden_check(str(r["hidden"]), False)  # a deleted model check: show it again
    with saving(app):
        items = app._read_history()
        have = {e.get("timestamp") for e in items}
        good = [r for r in removed[: app.HISTORY_LIMIT] if isinstance(r, dict) and isinstance(r.get("entry"), dict)
                and isinstance(r["entry"].get("timestamp"), str)]
        for r in sorted(good, key=lambda r: int(r.get("index") or 0)):
            entry = r["entry"]
            if entry["timestamp"] in have:
                continue
            idx = min(max(int(r.get("index") or 0), 0), len(items))
            items.insert(idx, entry)
            have.add(entry["timestamp"])
        app._write_history(items[: app.HISTORY_LIMIT])
    return history(app)


def history_backups(app: ModuleType) -> dict[str, Any]:
    """Saved copies of the predictions file, newest first (none in the online copy: its history lives in the browser)."""
    if getattr(app, "PUBLIC", False):
        return {"backups": []}
    folder = app.HISTORY_BACKUP_DIR
    out = []
    for f in sorted(folder.glob("history_*.json"), key=lambda x: x.stat().st_mtime, reverse=True) if folder.is_dir() else []:
        try:
            items = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(items, list):
            continue
        parts = f.stem.split("_")  # history_<date>[_<time>]_<why>
        why = {"daily": "Daily copy", "clear": "Before Clear all", "restore": "Before a restore"}.get(parts[-1], "Copy")
        when = parts[1] + (f" {parts[2][:2]}:{parts[2][2:4]}" if len(parts) > 3 and parts[2].isdigit() else "")
        out.append({"name": f.name, "when": when, "why": why, "count": len(items),
                    "latest": max((str(e.get("timestamp", "")) for e in items), default="")})
    return {"backups": out}


def restore_backup(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any]:
    """Put a backup back as the saved predictions (the current list is backed up first, so this can be undone too)."""
    name = str(payload.get("name") or "")
    known = {b["name"] for b in history_backups(app)["backups"]}
    if name not in known:  # only a file from the list: never a path from the page
        raise ValueError("That backup wasn't found.")
    items = json.loads((app.HISTORY_BACKUP_DIR / name).read_text(encoding="utf-8"))
    with saving(app):
        app._backup_history(reason="before_restore")
        app._write_history(items[: app.HISTORY_LIMIT])
    return {**history(app), **history_backups(app), "restored": len(items)}


def clear_history(app: ModuleType) -> dict[str, Any]:
    with saving(app):
        items = app._read_history()
        app._write_history([])
    return {"items": [], "removed": [{"index": i, "entry": e} for i, e in enumerate(items)]}


# --------------------------------------------------------------------------- accuracy
def accuracy() -> dict[str, Any]:
    report_path = ML_DIR / "accuracy_report.json"
    history_path = ML_DIR / "accuracy_history.json"
    report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else None
    versions = json.loads(history_path.read_text(encoding="utf-8")) if history_path.exists() else []
    chase_path = ML_DIR / "chase_accuracy.json"
    chase = json.loads(chase_path.read_text(encoding="utf-8")) if chase_path.exists() else None
    score_path = ML_DIR / "score_accuracy.json"
    score = json.loads(score_path.read_text(encoding="utf-8")) if score_path.exists() else None
    if ipl_models.ready():  # the IPL's row is its own models' (the all-matches rows are the shared models')
        for whole, name in ((report, "accuracy_report.json"), (chase, "chase_accuracy.json")):
            try:
                whole["by_competition"]["IPL"] = json.loads((ipl_models.FOLDER / name).read_text(encoding="utf-8"))["by_competition"]["IPL"]
            except (OSError, ValueError, KeyError, TypeError):
                pass
    try:  # per competition and season, with 95% ranges (scripts/scorecard.py)
        ranges = json.loads((ML_DIR / "scorecard.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        ranges = None
    return {"report": report, "versions": versions, "chase": chase, "score": score, "health": model_health(), "ranges": ranges}


def model_health(n: int = 30) -> dict[str, Any]:
    """Is the model still as good as usual? Its innings-break call on the latest n unseen matches of each kind (the
    replay index has every match in the downloaded data with the model's call) against its rate on the earlier unseen
    ones. 30 matches is a small sample (about +-8 points is ordinary ups and downs), so only a big gap is a "dip".
    Matches from replay.HOLDOUT_START are left out (held back, Dec 2026)."""
    from . import replay

    rows_out = []
    index = replay._quick_index() or []
    for code, label in (("ipl", "IPL"), ("t20i", "T20 internationals"), ("odi", "ODIs")):
        rows = sorted((m for m in index if m.get("m") and replay.reported(m) and m.get("competition") == code),
                      key=lambda m: m["date"], reverse=True)
        if len(rows) < 10:
            continue
        recent, earlier = rows[:n], rows[n:]
        base = earlier if len(earlier) >= n else rows
        k = len(recent)
        right = sum(1 for m in recent if not m["m"]["brk_wrong"])
        usual = sum(1 for m in base if not m["m"]["brk_wrong"]) / len(base)
        sd = (usual * (1 - usual) / k) ** 0.5
        gap = right / k - usual
        status = "dip" if gap < -2 * sd else "low" if gap < -sd else "above" if gap > 2 * sd else "normal"
        rows_out.append({"kind": code, "label": label, "matches": k, "right": right, "pct": round(100 * right / k, 1),
                         "usual": round(100 * usual, 1), "usual_matches": len(base), "band": round(200 * sd, 1),
                         "status": status, "from": recent[-1]["date"], "to": recent[0]["date"]})
    return {"rows": rows_out, "n": n, "since": replay.TEST_START[:4], "held_back_from": replay.HOLDOUT_START}


# --------------------------------------------------------------------------- data status + retrain
class Retrainer:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.state: dict[str, Any] = {"state": "idle", "step": "", "log": [], "started_at": None, "finished_at": None}

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            return {**self.state, "log": self.state["log"][-12:]}

    def start(self, download: bool = False, label: str = "Retrained from the app") -> dict[str, Any]:
        """download=True: fetch the newest Cricsheet files first, and stop there if nothing is new."""
        if download:
            try:  # the app's own daily download writes the same files: don't run both at once
                from .update_service import UPDATE_SERVICE
                if UPDATE_SERVICE._state.state == "running":
                    return {**self.snapshot(), "error": "A data download is already running; try again in a minute."}
            except Exception:  # noqa: BLE001
                pass
        with self.lock:
            if self.state["state"] == "running":
                return {**self.state, "log": self.state["log"][-12:]}
            first = "Downloading the newest matches" if download else "Building training data"
            self.state = {"state": "running", "step": first, "log": [], "started_at": time.time(), "finished_at": None,
                          "mode": "update" if download else "retrain"}
        threading.Thread(target=self._run, args=(download, label), daemon=True, name="retrain").start()
        return self.snapshot()

    def _run(self, download: bool = False, label_text: str = "Retrained from the app") -> None:
        steps = [
            ("Building training data (a few minutes)", [sys.executable, str(ROOT / "scripts" / "build_training_data.py")]),
            ("Rating every player before every match (a few minutes)", [sys.executable, str(ROOT / "scripts" / "build_player_ratings.py")]),
            ("Opposition-adjusted ratings for the trial model (a few minutes)", [sys.executable, str(ROOT / "scripts" / "build_v1_ratings.py")]),
            ("Winning margins and margin-aware team ratings for the trial model (about a minute)", [sys.executable, str(ROOT / "scripts" / "build_margins.py")]),
            ("Measuring phase par (how innings are built, over by over)", [sys.executable, str(ROOT / "scripts" / "phase_par.py")]),
            ("Training and testing the first-innings model (about a minute)", [sys.executable, str(ROOT / "scripts" / "train_win_model.py"), label_text]),
            ("Training the new T20I model (a few minutes)", [sys.executable, str(ROOT / "scripts" / "train_challenger.py"), "--final"]),
            ("Training and testing the live chase model (about a minute)", [sys.executable, str(ROOT / "scripts" / "train_chase_model.py"), label_text]),
            ("Training and testing the projected-score model (about a minute)", [sys.executable, str(ROOT / "scripts" / "train_score_model.py"), label_text]),
            ("Training the IPL's own copy of the models (a few minutes)", [sys.executable, str(ROOT / "scripts" / "train_ipl_models.py"), label_text]),
            ("Scoring the models on unseen matches, season by season", [sys.executable, str(ROOT / "scripts" / "scorecard.py")]),
            ("Measuring how often each trust level was right", [sys.executable, str(ROOT / "scripts" / "trust_levels.py")]),
        ]
        if download:
            steps.insert(0, ("Downloading the newest matches from Cricsheet", [sys.executable, str(ROOT / "scripts" / "download_data.py")]))
        # step_no / steps let the Data page show "Step 5 of 8" and a bar of the steps done (step_no = steps + 1 while
        # the new models are loaded at the end)
        for no, (label, cmd) in enumerate(steps, 1):
            with self.lock:
                self.state.update(step=label, step_no=no, steps=len(steps))
            from . import cool_run  # 2 cores, below-normal priority: a cooler, quieter laptop while it retrains
            proc = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                    errors="replace", **cool_run.popen_kwargs())
            assert proc.stdout is not None
            for line in proc.stdout:
                line = line.rstrip()
                if line:
                    with self.lock:
                        self.state["log"].append(line)
            if proc.wait() != 0:
                with self.lock:
                    self.state.update(state="error", step=f"Failed: {label}", finished_at=time.time())
                return
            if download and cmd[-1].endswith("download_data.py"):
                with self.lock:
                    unchanged = any(line.strip() == "CHANGED 0" for line in self.state["log"])
                if unchanged and (ROOT / "data" / "ml" / "win_model.joblib").exists():
                    with self.lock:
                        self.state.update(state="done", step="Already up to date: no new matches on Cricsheet", finished_at=time.time())
                    return
        with self.lock:
            self.state.update(step="Loading the new models into the app", step_no=len(steps) + 1)
        ml_model.reload()
        ipl_models.reload()
        try:
            from . import kalman, player_ratings, v1_ratings
            player_ratings.reload()
            v1_ratings.reload()
            kalman.load_margin_state.cache_clear()
        except Exception:  # noqa: BLE001
            pass
        try:  # the Replay archive and its lists are prepared again for the new data / models, in the background
            from . import replay
            replay.refresh()
        except Exception:  # noqa: BLE001
            pass
        from . import chase_model, insights, score_model

        insights.reload()
        chase_model.reload()
        score_model.reload()
        with self.lock:
            self.state.update(state="done", step="Model retrained and loaded", finished_at=time.time())


RETRAINER = Retrainer()

# ---- automatic updates (Windows Task Scheduler runs scripts/auto_update.py every few days)
AUTO_TASK = "Crease IQ auto update"
AUTO_EVERY_DAYS = 3
AUTO_TIME = "07:30"
_auto_cache: dict[str, Any] = {"at": 0.0, "value": None}


def _pythonw() -> str:
    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    return str(w if w.exists() else exe)


def auto_schedule(force: bool = False) -> dict[str, Any]:
    """Is the scheduled task on, when does it run next, and how did the last run go?"""
    if not force and _auto_cache["value"] is not None and time.time() - _auto_cache["at"] < 30:
        return _auto_cache["value"]
    out: dict[str, Any] = {"supported": sys.platform == "win32", "enabled": False, "every_days": AUTO_EVERY_DAYS, "time": AUTO_TIME}
    if out["supported"]:
        try:
            q = subprocess.run(["schtasks", "/Query", "/TN", AUTO_TASK, "/FO", "LIST"], capture_output=True, text=True, timeout=15)
            if q.returncode == 0:
                out["enabled"] = True
                for line in q.stdout.splitlines():
                    if line.lower().startswith("next run time:"):
                        out["next_run"] = line.split(":", 1)[1].strip()
                    if line.lower().startswith("status:"):
                        out["task_status"] = line.split(":", 1)[1].strip()
        except (OSError, subprocess.SubprocessError):
            pass
    last = ROOT / "data" / "auto_update.json"
    if last.exists():
        try:
            out["last"] = json.loads(last.read_text(encoding="utf-8"))
        except ValueError:
            pass
    _auto_cache.update(at=time.time(), value=out)
    return out


def set_auto_schedule(enable: bool) -> dict[str, Any]:
    if sys.platform != "win32":
        return {**auto_schedule(True), "error": "Automatic updates use Windows Task Scheduler"}
    if enable:
        command = f'"{_pythonw()}" "{ROOT / "scripts" / "auto_update.py"}"'
        r = subprocess.run(["schtasks", "/Create", "/TN", AUTO_TASK, "/TR", command, "/SC", "DAILY", "/MO", str(AUTO_EVERY_DAYS),
                            "/ST", AUTO_TIME, "/F"], capture_output=True, text=True, timeout=30)
    else:
        r = subprocess.run(["schtasks", "/Delete", "/TN", AUTO_TASK, "/F"], capture_output=True, text=True, timeout=30)
    result = auto_schedule(True)
    if r.returncode != 0:
        result["error"] = (r.stderr or r.stdout).strip()
    return result


def _file_info(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    stat = path.stat()
    return {"name": path.name, "size_mb": round(stat.st_size / 1_048_576, 1),
            "modified": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M")}


def get_settings() -> dict[str, Any]:
    return {**settings.load(), "defaults": settings.DEFAULTS}


def save_settings(payload: dict[str, Any]) -> dict[str, Any]:
    return settings.save(payload or {})


_ROWS_CACHE: dict[str, Any] = {}


_LIGHT_CACHE: dict[str, Any] = {}


def _players_tracked() -> int | None:
    """Count of players with a form record. Only counted once the 19 MB player file is loaded anyway (the
    background warm-up does that); until then the last count is reused, so the page never waits for it."""
    from . import insights
    if insights._load.cache_info().currsize:  # already in memory: free to count
        _LIGHT_CACHE["players"] = len((insights._load() or {}).get("form", {})) or None
    return _LIGHT_CACHE.get("players")


def _store_head() -> dict[str, Any]:
    """Match / state counts from the 9 MB feature store, read once per file version (not on every page load)."""
    path = ML_DIR / "feature_store.json"
    if not path.exists():
        return {}
    key = f"{path.stat().st_mtime}"
    if _LIGHT_CACHE.get("store_key") != key:
        try:
            with path.open(encoding="utf-8") as fh:
                head = json.load(fh)
            _LIGHT_CACHE["store"] = {"matches": head.get("built_from_matches"), "latest_match": head.get("latest_match_date"),
                                     "states": head.get("training_rows") or _count_rows(ML_DIR / "training_rows.csv.gz")}
        except (OSError, json.JSONDecodeError):
            _LIGHT_CACHE["store"] = {}
        _LIGHT_CACHE["store_key"] = key
    return _LIGHT_CACHE["store"]


def _home_ground(app, mode: str, team_code: str | None) -> str:
    """Starting ground for the Predict page: the busiest ground in the batting side's country that has hosted a match
    in the last three years (international only), else the fixed default."""
    fallback = app._default_venue_code(mode)
    if app._mode_key(mode) != "international" or not team_code:
        return fallback
    try:
        team = (app._team_bank(mode).get(team_code) or {}).get("name")
        bank = app._venue_bank(mode)
        lasts = [str(v.get("_last") or "") for v in bank.values() if v.get("_last")]
        if not team or not lasts:
            return fallback
        newest = max(lasts)
        cutoff = f"{int(newest[:4]) - 3}{newest[4:]}"
        home = [(v.get("_matches") or 0, code) for code, v in bank.items()
                if v.get("country") == team and str(v.get("_last") or "") >= cutoff]
        return max(home)[1] if home else fallback
    except Exception:  # noqa: BLE001 - only a nicer starting point
        return fallback


def _model_head() -> dict[str, Any]:
    """Which model, when trained, data up to: from the small accuracy report, so the page doesn't wait for the models
    to load (falls back to the loaded model only if the report is missing)."""
    try:
        rep_ = json.loads((ML_DIR / "accuracy_report.json").read_text(encoding="utf-8"))
        return {"chosen": rep_.get("chosen"), "trained_at": rep_.get("trained_at"), "data_through": rep_.get("data_through")}
    except (OSError, ValueError):
        return ml_model.model_info() or {}


def _count_rows(path: Path) -> int | None:
    """Match states in the training file (counted once per file version)."""
    if not path.exists():
        return None
    key = f"{path}|{path.stat().st_mtime}"
    if key not in _ROWS_CACHE:
        import gzip
        try:
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                count = max(0, sum(1 for _ in fh) - 1)
        except (OSError, EOFError):  # half-written file (an update was interrupted): no count, but the page still loads
            return None
        _ROWS_CACHE.clear()
        _ROWS_CACHE[key] = count
    return _ROWS_CACHE[key]


_HEALTH_CACHE: dict[str, Any] = {}


def _gz_lines(path: Path) -> tuple[bool, str]:
    """Is this .csv.gz complete? (Read to the end; the answer is kept until the file changes.)"""
    if not path.exists():
        return False, "missing"
    key = f"{path}|{path.stat().st_size}|{path.stat().st_mtime}"
    if key not in _HEALTH_CACHE:
        import gzip
        try:
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                n = sum(1 for _ in fh) - 1
            _HEALTH_CACHE[key] = (n > 0, f"{n:,} rows" if n > 0 else "empty")
        except (OSError, EOFError):
            _HEALTH_CACHE[key] = (False, "damaged (half-written: an update was interrupted)")
    return _HEALTH_CACHE[key]


def health() -> dict[str, Any]:
    """Data page health check: is every file the app needs present, complete and consistent? What to do if not."""
    from . import chase_model, score_model

    items: list[dict[str, Any]] = []

    def add(label: str, ok: bool, detail: str, key: str) -> None:
        items.append({"key": key, "label": label, "ok": bool(ok), "detail": detail})

    for key, label, name in (("rows", "Match history (first innings)", "training_rows.csv.gz"), ("chase_rows", "Match history (chases)", "chase_rows.csv.gz")):
        ok, detail = _gz_lines(ML_DIR / name)
        add(label, ok, detail, key)
    store = _store_head()
    add("Player and team records", bool(store.get("matches")), f"{int(store['matches']):,} matches, up to {store.get('latest_match')}" if store.get("matches") else "missing or unreadable", "store")
    try:
        k = json.loads((ML_DIR / "kalman_ratings.json").read_text(encoding="utf-8"))
        n_teams = sum(len(v) for v in k.get("teams", {}).values())
        from datetime import date as _date

        from . import kalman
        newer = kalman.newer_results()
        extra = (f" · plus {len(newer)} newer results from CricketData, to {_date.fromordinal(newer[-1][0]):%d %b}"
                 if newer else "")
        add("Team ratings", n_teams > 0, f"{n_teams} teams rated{extra}", "ratings")
    except (OSError, ValueError):
        add("Team ratings", False, "missing or unreadable", "ratings")
    try:
        from . import player_ratings
        st = player_ratings.load_state()
        n_players = sum(len(v) for v in (st.get("players") or {}).values())
        ok_pr = player_ratings.MATCHES_PATH.exists() and n_players > 0
        add("Player ratings", ok_pr, f"{n_players:,} players rated" if ok_pr else "missing (Repair builds them)", "player_ratings")
    except Exception:  # noqa: BLE001
        add("Player ratings", False, "unreadable", "player_ratings")
    for key, label, mod in (("win", "Win model", ml_model), ("chase", "Live-chase model", chase_model), ("score", "Score projection model", score_model)):
        path = mod.MODEL_PATH
        if not path.exists():
            add(label, False, "missing", key)
            continue
        try:
            loaded = bool(mod.is_available()) if hasattr(mod, "is_available") else True
        except Exception:  # noqa: BLE001
            loaded = False
        add(label, loaded, f"trained {datetime.fromtimestamp(path.stat().st_mtime):%Y-%m-%d %H:%M}" if loaded else "won't load", key)
    ipl_ok = ipl_models.ready() and all(ipl_models.bundle(name) for name in ipl_models.MODELS)
    add("IPL models", ipl_ok, f"ground averages up to {(ipl_models.read_par() or {}).get('through')}" if ipl_ok
        else "missing (Repair builds them; until then the IPL uses the shared models)", "ipl")
    leftovers = [f.name for f in ML_DIR.glob("*.tmp")]
    add("No interrupted update left behind", not leftovers, "clean" if not leftovers else "leftover files: " + ", ".join(leftovers[:3]), "leftovers")
    rt = RETRAINER.snapshot()
    bad = [i for i in items if not i["ok"]]
    # an interrupted build's leftover file is harmless by itself; anything else needs the rebuild
    need = [i for i in bad if i["key"] != "leftovers"]
    return {"ok": not bad, "needs_repair": bool(need), "items": items, "problems": len(bad),
            "running": rt.get("state") == "running", "checked_at": datetime.now().strftime("%Y-%m-%d %H:%M")}


def status(update_snapshot: dict[str, Any]) -> dict[str, Any]:
    store_info = _store_head()
    info = _model_head()
    archives = [_file_info(ROOT / "data" / name) for name in ("cricsheet_ipl.zip", "cricsheet_t20s.zip", "cricsheet_odis.zip")]
    newest_archive = max((a["modified"] for a in archives if a), default=None)
    needs_retrain = bool(newest_archive and info.get("trained_at") and newest_archive > info["trained_at"])
    from . import backup
    return {
        "backup": backup.last(),  # the OneDrive copy of your personal files (Data page)
        "archives": [a for a in archives if a],
        "store": store_info,
        "model": {"label": ml_model.MODEL_LABELS.get(info.get("chosen", ""), info.get("chosen")),
                  "trained_at": info.get("trained_at"), "data_through": info.get("data_through"), "available": bool(info)},
        "needs_retrain": needs_retrain,
        "update": update_snapshot,
        "retrain": RETRAINER.snapshot(),
        "auto": auto_schedule(),
        "players_tracked": _players_tracked(),
        "cricsheet": _cricsheet_check(),
        "live": _live_status(),
    }


def _live_status() -> dict[str, Any]:
    try:
        from . import live_results
        return live_results.status(_known_teams())
    except Exception:  # noqa: BLE001 - optional extra
        return {"enabled": False}


def _known_teams() -> set[str] | None:
    """Team names in the app's IPL and international lists (so the Data page skips domestic and minor-league games)."""
    import sys

    app = sys.modules.get("__main__")
    bank = getattr(app, "_team_bank", None)
    if not bank:
        return None
    try:
        return {t["name"] for mode in ("ipl", "international") for t in bank(mode).values() if t.get("name")}
    except Exception:  # noqa: BLE001
        return None


def replay_recent(app: ModuleType, newest: str | None, query: str = "", competition: str = "") -> list[dict[str, Any]]:
    """Matches newer than the replay archive, from CricketData's results (only the result, no ball-by-ball, so they
    can't be replayed yet): shown as cards at the top of Replay's Latest list until Cricsheet publishes them."""
    try:
        from . import live_results
        rows = live_results.load().get("matches", [])
        ipl = {t["name"] for t in app._team_bank("ipl").values()}
        intl = {t["name"] for t in app._team_bank("international").values()}
    except Exception:  # noqa: BLE001 - optional extra
        return []
    words = [w for w in str(query or "").lower().split() if w]
    out = []
    for m in rows:
        if m.get("women") or (newest and m["date"] <= newest):
            continue
        pair = {m["team1"], m["team2"]}
        comp = "ipl" if pair <= ipl else ("odi" if m.get("format") == "odi" else "t20i" if m.get("format") == "t20" else "") if pair <= intl else ""
        if not comp or (competition and comp != competition):
            continue
        text = f"{m['team1']} {m['team2']} {m['date']} {m.get('name', '')}".lower()
        if any(w not in text for w in words):
            continue
        out.append({"id": m.get("id") or "", "date": m["date"], "competition": comp, "team1": m["team1"], "team2": m["team2"],
                    "winner": m.get("winner"), "result": m.get("status") or "", "venue": m.get("venue") or "",
                    "name": m.get("name") or "", "has_check": bool(live_results.scorecard(m.get("id") or "")),
                    "shortened": bool(m.get("shortened"))})
    return sorted(out, key=lambda r: r["date"], reverse=True)[:20]


# ---- model check at the innings break, for a match newer than Cricsheet (from a CricketData scorecard)
def _fold(s: str) -> str:
    return " ".join("".join(ch for ch in str(s).lower() if ch.isalpha() or ch == " ").split())


def _match_player(name: str, squad: list[str]) -> str | None:
    """CricketData's 'Mitchell Marsh' -> the app's 'MR Marsh' (full name first, then surname + first initial)."""
    f = _fold(name)
    exact = [s for s in squad if _fold(s) == f]
    if exact:
        return exact[0]
    parts = f.split()
    if not parts:
        return None
    sur, ini = parts[-1], parts[0][0]
    close = [s for s in squad if _fold(s).split()[-1:] == [sur] and _fold(s)[:1] == ini]
    return close[0] if len(close) == 1 else None


def _xi_from_card(app: ModuleType, mode: str, fmt: str, code: str, players: list[str]) -> tuple[list[str], list[str], list[str]]:
    """(the XI in app names, CricketData names we couldn't match, players filled in from the team's latest XI)."""
    t = app._team_bank(mode).get(code) or {}
    squad = [p["name"] for p in t.get("squad", [])]
    xi, missing = [], []
    for n in players:
        m = _match_player(n, squad)
        if m and m not in xi:
            xi.append(m)
        elif not m and n not in missing:
            missing.append(n)
    latest = ((t.get("_latest_xi") or {}).get(fmt) or (t.get("_latest_xi") or {}).get("t20") or {}).get("xi") or _team_default_xi(app, mode, code)
    filled = [n for n in latest if n not in xi][: max(0, 11 - len(xi))]
    return (xi + filled)[:11], missing, filled


def innings_break_check(app: ModuleType, match_id: str) -> dict[str, Any]:
    """What the model said at the innings break of a recent match (first-innings total, both XIs, the ground), and
    whether it was right. Uses a saved CricketData scorecard only, so it costs no calls."""
    from . import live_results
    card = live_results.scorecard(match_id)
    if not card or len(card.get("innings") or []) < 2:
        return {"available": False}
    first, second = card["innings"][0], card["innings"][1]
    bat_name, chase_name = first["title"], second["title"]
    mode = None
    for md in ("ipl", "international"):
        names = {t["name"]: c for c, t in app._team_bank(md).items()}
        if bat_name in names and chase_name in names:
            mode, bat, chs = md, names[bat_name], names[chase_name]
            break
    if not mode:
        return {"available": False, "reason": "These teams aren't in the app"}
    fmt = "odi" if " odi" in card["name"].lower() or ", odi" in card["name"].lower() else "t20"
    max_overs = 50 if fmt == "odi" else 20
    venue = next((c for c, v in app._venue_bank(mode).items()
                  if v.get("name") and v["name"].lower() in str(card.get("venue") or "").lower()), None)
    bat_xi, bat_miss, bat_fill = _xi_from_card(app, mode, fmt, bat, [b["name"] for b in first["batting"]] + [w["name"] for w in second["bowling"]])
    chs_xi, chs_miss, chs_fill = _xi_from_card(app, mode, fmt, chs, [b["name"] for b in second["batting"]] + [w["name"] for w in first["bowling"]])
    wk = int(first.get("wickets") or 0)
    overs = first.get("overs") or max_overs
    if wk >= 10 or float(overs) >= max_overs:  # innings over: the "innings break" state
        overs = max_overs if wk < 10 else overs
    payload = {"mode": mode, "format": fmt, "batting": bat, "chasing": chs, "venue": venue or "", "save": False,
               "runs": int(first.get("runs") or 0), "wickets": min(10, wk), "overs": str(overs),
               "batting_xi": bat_xi, "chasing_xi": chs_xi, "_no_warm": True, "_why": True}
    from . import kalman
    played = card.get("date") or next((m.get("date") for m in live_results.load().get("matches", []) if m.get("id") == match_id), None)
    from . import chase_model
    # team ratings without this match's own result or anything later (no date: none); the chase copy that never saw
    # it, if the live chase model (refitted on every match up to its data end) already learned from it
    with kalman.as_of(played or 1), chase_model.held_out_for(played or None):
        r = predict(app, payload)
    bat_pct = float(r.get("batting_pct") or 50)
    pick = bat_name if bat_pct >= 50 else chase_name
    winner = card.get("winner") or ""
    return {
        "available": True, "format": fmt, "mode": mode, "batting": bat_name, "chasing": chase_name,
        "score": f"{first.get('runs')}/{first.get('wickets')}", "overs": first.get("overs"),
        "venue": card.get("venue") or "", "venue_found": bool(venue),
        "pick": pick, "pick_pct": round(max(bat_pct, 100 - bat_pct), 1), "bat_pct": round(bat_pct, 2),
        "winner": winner, "result": card.get("status") or "", "super_over": bool(live_results.super_over_winner(card.get("status") or "")),
        "right": (pick.lower() == winner.lower()) if winner else None,
        "xi": {"bat": bat_xi, "chase": chs_xi},
        "filled": {"bat": bat_fill, "chase": chs_fill}, "unmatched": {"bat": bat_miss, "chase": chs_miss},
        "codes": {"mode": mode, "bat": bat, "chase": chs, "venue": venue or ""},  # for Open in Predict
        "toss": card.get("toss") or "", "wickets": min(10, wk), "why": r.get("why_record"),
        "second": {"title": second.get("title"), "runs": second.get("runs"), "wickets": second.get("wickets"),
                   "overs": second.get("overs")},
    }


def _is_shortened(match_id: str) -> bool:
    """Overs cut by rain (DLS / VJD targets, 'reduced to', 'N overs game'), from the result or the saved scorecard."""
    from . import live_results
    m = next((x for x in live_results.load().get("matches", []) if x.get("id") == str(match_id)), None)
    card = live_results.scorecard(match_id) or {}
    return bool((m and m.get("shortened")) or live_results.shortened(card.get("status")))


def _inputs_end() -> str:
    """The last match day the app's team and player inputs already include (the downloaded data), 'YYYY-MM-DD'."""
    from datetime import date as _date

    from . import kalman
    ends = [str(_store_head().get("latest_match") or "")[:10]]
    try:
        end = kalman._data_end(kalman.load_state().get("teams", {}))
        if end:
            ends.append(_date.fromordinal(end).isoformat())
    except Exception:  # noqa: BLE001 - the store's date alone still works
        pass
    return max(ends)


def _replay_bat_pct(played: str, fmt: str, bat: str, chase: str) -> float | None:
    """The batting side's chance at the innings break from Replay (the inputs as they stood on the day, unseen
    matches only), for this match: same teams and format, within a day."""
    from datetime import date as _date

    from . import replay
    key = ml_model._team_key
    teams = {key(bat), key(chase)}
    try:
        d0 = _date.fromisoformat(played[:10])
    except ValueError:
        return None
    best = None
    for m in replay._quick_index() or []:
        if (not m.get("m") or m.get("date", "") < replay.TEST_START or str(m.get("format") or "").lower() != fmt
                or {key(m["bat"]), key(m["chase"])} != teams or m.get("bat_won") not in (0, 1)):
            continue
        gap = abs((_date.fromisoformat(m["date"][:10]) - d0).days)
        if gap <= 1 and (best is None or gap < best[0]):
            best = (gap, m)
    if not best:
        return None
    m = best[1]
    won_side = m["bat"] if m["bat_won"] else m["chase"]
    lost_side = m["chase"] if m["bat_won"] else m["bat"]
    wrong, conf = replay.break_call(m)
    pick = lost_side if wrong else won_side
    pct = conf if pick == m["bat"] else 100 - conf
    return pct if key(m["bat"]) == key(bat) else 100 - pct


def cached_check(app: ModuleType, match_id: str) -> dict[str, Any]:
    """innings_break_check, kept once it was worked out fairly.

    Fair means the app's team and player inputs didn't include the match yet. That holds for a match played after the
    downloaded data ends (worked out with today's inputs, kalman.as_of keeping its own result out). Once a data update
    takes the match in, today's inputs include its result and its players' performances, so it is never worked out
    again that way: a check saved while it was fair is kept (even across retrains), and otherwise the number comes
    from Replay, which has the inputs as they stood on the day. (Before 20 Dec 2026 checks were re-run after every
    retrain, with inputs that already included the match.)"""
    from . import live_results
    if _is_shortened(match_id):  # rain-shortened: the models are for full-length matches (even if a check was saved)
        return {"available": False, "reason": "shortened"}
    stamp = str((_model_head() or {}).get("trained_at") or "")
    card = live_results.scorecard(match_id) or {}
    played = str(card.get("date") or next((m.get("date") for m in live_results.load().get("matches", [])
                                           if m.get("id") == str(match_id)), "") or "")[:10]
    end = _inputs_end()
    after = bool(played) and played > end
    got = live_results.saved_check(match_id, None)
    if got and (got.get("fair") or after):  # (an older save with no "fair" mark is fair while the match is after the data)
        return got
    chk = innings_break_check(app, match_id)
    if not chk.get("available"):
        return chk
    if not after:
        pct = _replay_bat_pct(played, str(chk.get("format") or ""), chk["batting"], chk["chasing"]) if played else None
        if pct is None:
            return {"available": False, "reason": "This match is already in the downloaded data and isn't in Replay, "
                                                  "so it can't be checked fairly."}
        pick = chk["batting"] if pct >= 50 else chk["chasing"]
        chk.update(bat_pct=round(pct, 2), pick=pick, pick_pct=round(max(pct, 100 - pct), 1), source="replay",
                   right=(pick.lower() == chk["winner"].lower()) if chk.get("winner") else None)
    chk["fair"] = True
    live_results.save_check(match_id, chk, stamp)
    return chk


def _recent_entry(m, c):
    bat_pct = float(c["bat_pct"])
    return {
        "timestamp": f"{m['date']} 00:00:00", "auto": True, "match_id": m["id"], "mode": c["mode"],
        "format": str(c["format"]).upper(), "batting_first_team": c["batting"], "chasing_team": c["chasing"],
        "first_innings_score": c["score"], "stage": "innings_break", "model": "Model check at the innings break",
        "predicted_winner": c["pick"], "batting_first_win_probability": round(bat_pct, 2),
        "chasing_win_probability": round(100 - bat_pct, 2),
        "actual": {"winner": c["winner"], "note": f"{c['result']} · model check, result from CricketData"},
    }


def model_check_entries(app: ModuleType, user_items: list[dict[str, Any]], include_archive: bool = True) -> list[dict[str, Any]]:
    """The model's checked matches (Last 5 / Check the model / the daily auto-check) as History entries: one per
    match, and none for a match you predicted yourself (your own prediction counts for that match instead)."""
    from datetime import timedelta as _td

    from . import live_results, ml_model, tracking
    try:
        matches = [m for m in live_results.load().get("matches", []) if m.get("winner") and live_results.scorecard(m["id"])]
    except Exception:  # noqa: BLE001 - optional extra
        return []
    key = ml_model._team_key

    def yours(m: dict[str, Any]) -> bool:
        played = tracking._d(m["date"])
        teams = {key(m["team1"]), key(m["team2"])}
        for e in user_items:
            made = tracking._d(e.get("timestamp"))
            if (made and played and {key(e.get("batting_first_team", "")), key(e.get("chasing_team", ""))} == teams
                    and made - _td(days=tracking.WINDOW_BEFORE) <= played <= made + _td(days=tracking.WINDOW_AFTER)):
                return True
        return False

    out, seen = [], set()
    for m in matches:
        if m["id"] in seen or yours(m):
            continue
        c = cached_check(app, m["id"])
        if not c.get("available") or c.get("right") is None:
            continue
        seen.add(m["id"])
        out.append(_recent_entry(m, c))
    if include_archive:  # matches you fetched from the downloaded data ("Fetch older matches into History")
        ids = set(_archive_ids())
        if ids:
            try:
                older = _kept_checks(app, ids)
            except Exception:  # noqa: BLE001 - the archive is an extra; History works without it
                older = []
            mine = [e for e in user_items if not e.get("auto")]
            cd = list(out)
            for e in older:
                if not any(_same_match(e, x) for x in cd) and not any(_same_match(e, x) for x in mine):
                    out.append(e)
    hidden = set(_hidden_checks())  # model checks you deleted
    return [e for e in out if str(e.get("match_id")) not in hidden] if hidden else out


# which part of History the page is showing: "both" (default), "yours" (your own predictions) or "model" (the model's
# checks). Set per request from the page's switch, so the record, tracker and pies follow it.
_VIEW = threading.local()


def set_view(source: Any) -> None:
    _VIEW.source = source if source in ("yours", "model") else "both"


def _with_model_checks(app: ModuleType) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Your saved predictions plus the model's checked matches, through the same record (one per match)."""
    from . import tracking
    stored = app._read_history()
    user = [e for e in stored if not e.get("replay_report")]
    source = getattr(_VIEW, "source", "both")
    checks = []
    if source != "yours":
        saved = [e for e in stored if e.get("replay_report")]
        # a match you only saved after its result is checked by the model too: that check counts, your late save doesn't
        late = {id(e) for e, x in zip(user, tracking.enrich(user)[0]) if x["outcome"]["status"] in tracking.NOT_COUNTED}
        auto = model_check_entries(app, [e for e in user if id(e) not in late])
        if saved:
            # A Replay check you saved stays in History even when you predicted that match yourself: it is shown as its
            # own card next to yours, and yours is the one that counts (tracking.enrich). The automatic checks still
            # skip your matches, and one match never gets two model checks.
            keys = tracking.assign_matches(user + saved + auto, tracking._results()[0], tracking._live())
            yours = {keys[id(e)][0] for e in user if id(e) not in late}
            seen = set()
            for entry in saved + auto:
                key = keys[id(entry)][0]
                if key in seen or (key in yours and not entry.get("replay_report")):
                    continue
                checks.append(entry)
                seen.add(key)
        else:
            checks = auto
    items, summary = tracking.enrich((user if source != "model" else []) + checks)
    summary["view"] = source
    for e in items:
        if e.get("auto"):
            e["outcome"] = {**e["outcome"], "source": "model"}
    summary["model_checks"] = sum(1 for e in items if e.get("auto"))
    return items, summary


AUTO_RESERVE = 20  # the daily auto-check stops 20 calls short of the app's limit, leaving those for your own clicks


def auto_check(app: ModuleType) -> dict[str, Any]:
    """Once a day: find the matches played since the ball-by-ball data ends (from each tour / league's schedule) and
    check the unchecked ones against the model, newest first, while the day's calls allow (about 10 each)."""
    from . import live_results, replay
    if not live_results.has_key():
        return {"note": "no key"}
    found = replay.search("", "", limit=1)
    if not found.get("ready"):
        return {"note": "archive not ready"}
    newest = found.get("newest") or "2000-01-01"
    wanted = {t["name"] for t in app._team_bank("international").values()} | {"indian premier league"}
    live_results.discover(newest, wanted)
    checked = 0
    for m in replay_recent(app, newest, "", ""):  # every competition, newest first
        if live_results._hits_left() < live_results.SCORECARD_COST + AUTO_RESERVE:
            break
        if m.get("winner") and not m.get("has_check") and not m.get("shortened"):
            if live_results.fetch_scorecard(m["id"]).get("card"):
                checked += 1
    for m in replay_recent(app, newest, "", ""):  # work out the checks now, so History opens quickly
        if m.get("has_check"):
            cached_check(app, m["id"])
    return {"note": f"checked {checked} new match{'es' if checked != 1 else ''}"}


def start_auto_check(app: ModuleType) -> None:
    """Run auto_check about a minute after the app starts and then every hour (it spends calls at most once a day
    per new match, and stops short of the daily limit)."""
    import os
    import threading as _th
    from . import live_results
    if os.environ.get("CREASE_NO_LIVE_RESULTS") or not live_results.has_key():
        return

    def loop() -> None:
        time.sleep(60)
        while True:
            try:
                auto_check(app)
            except Exception:  # noqa: BLE001 - a background helper never takes the app down
                pass
            time.sleep(3600)

    _th.Thread(target=loop, daemon=True, name="cricketdata-auto-check").start()


LAST5_KINDS = {"odi": "ODIs", "t20i": "T20 internationals", "ipl": "IPL"}


def last5(app: ModuleType, kind: str, fetch: bool = False) -> dict[str, Any]:
    """The model's innings-break call on the 5 most recent finished matches of one kind (ODIs, T20 internationals or
    IPL), and whether it was right. Matches in the ball-by-ball data cost nothing (the replay archive has the call);
    newer ones come from CricketData. fetch=True first looks for new matches (once a day) and checks the unchecked
    ones while the daily call budget allows (about 10 calls each)."""
    from . import live_results, replay
    kind = kind if kind in LAST5_KINDS else "odi"
    found = replay.search("", kind, limit=12)
    if not found.get("ready"):
        return {"ready": False}
    newest = found.get("newest")
    note = ""
    if fetch and live_results.has_key():
        wanted = ({"indian premier league"} if kind == "ipl"
                  else {t["name"] for t in app._team_bank("international").values()})
        note = live_results.discover(newest or "2000-01-01", wanted).get("note", "")
    recent = replay_recent(app, newest, "", kind)  # newer than the archive (CricketData), newest first
    if fetch:
        for m in recent[:5]:
            if not live_results.scorecard(m["id"]) and live_results._hits_left() >= live_results.SCORECARD_COST:
                got = live_results.fetch_scorecard(m["id"])
                note = got.get("error") or note
        recent = replay_recent(app, newest, "", kind)
    rows: list[dict[str, Any]] = []
    for m in recent:
        if len(rows) >= 5:
            break
        if not m.get("winner") or m.get("shortened"):  # abandoned / no result / rain-shortened: not checked, so it doesn't take one of the 5 places
            continue
        row = {"date": m["date"], "team1": m["team1"], "team2": m["team2"], "result": m["result"], "source": "cricketdata",
               "id": m["id"], "abandoned": not m.get("winner")}
        if m.get("has_check"):
            c = cached_check(app, m["id"])
            if c.get("available"):
                row.update({"bat": c["batting"], "score": c["score"], "pick": c["pick"], "pct": c["pick_pct"],
                            "winner": c["winner"], "right": c["right"]})
        rows.append(row)
    for m in found["matches"]:
        if len(rows) >= 5:
            break
        try:
            d = replay.replay(m["id"])
        except Exception:  # noqa: BLE001
            continue
        call = next((c for c in d.get("calls", []) if "innings break" in str(c.get("stage", "")).lower()), None)
        rows.append({"date": m["date"], "team1": m["bat"], "team2": m["chase"], "result": m["result"], "source": "archive",
                     "replay_id": m["id"], "bat": m["bat"], "score": str(m["total"]), "winner": m["winner"],
                     "pick": call and call["team"], "pct": call and call["pct"], "right": call and call["right"]})
    checked = [r for r in rows if r.get("right") is not None]
    st = live_results.status()
    return {"ready": True, "kind": kind, "label": LAST5_KINDS[kind], "rows": rows, "newest": newest,
            "right": sum(1 for r in checked if r["right"]), "checked": len(checked),
            "unchecked": sum(1 for r in rows if r["source"] == "cricketdata" and r.get("right") is None and not r["abandoned"]),
            "cost": live_results.SCORECARD_COST, "hits_today": st["hits_today"], "budget": st["budget"],
            "enabled": st.get("enabled", False), "note": note}


# ---- "Fetch older matches into History": each press walks further back through one kind of match, newest first,
# skipping matches already in History. Matches in the downloaded ball-by-ball data cost no calls (the archive already
# has the live model's innings-break call for each); only matches newer than that data use CricketData calls.
def _archive_path() -> Path:
    """Which matches you have fetched into History. A test copy (its own history file) keeps its own list."""
    if os.environ.get("CREASE_ARCHIVE_CHECKS_PATH"):
        return Path(os.environ["CREASE_ARCHIVE_CHECKS_PATH"])
    hist = os.environ.get("CRICKET_HISTORY_PATH")
    if hist:
        return Path(hist).with_name(Path(hist).stem + "_archive_checks.json")
    return ROOT / "data" / "archive_checks.json"


FREE_PER_PRESS = 20  # free matches added per press (so each press is one step back, as asked)


def _archive_ids() -> list[str]:
    try:
        return [str(x) for x in json.loads(_archive_path().read_text(encoding="utf-8")).get("ids", [])]
    except (OSError, ValueError, TypeError, AttributeError):
        return []


def _archive_file() -> dict[str, Any]:
    try:
        d = json.loads(_archive_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_archive_file(d: dict[str, Any]) -> None:
    path = _archive_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(d), encoding="utf-8")
    tmp.replace(path)


def _save_archive_ids(ids: list[str]) -> None:
    _write_archive_file({**_archive_file(), "ids": sorted({str(x) for x in ids})})  # keeps the deleted model checks


def _kept_checks(app: ModuleType, ids: set[str]) -> list[dict[str, Any]]:
    """The fetched older matches as History entries, newest first, each with the numbers it came in with ("kept" in the
    same small file). Their numbers come from Replay, and every data update rebuilds Replay."""
    kept = _archive_file().get("kept") or {}
    if any(i not in kept for i in ids):
        new = {str(m["id"]): _archive_entry(m) for m in _archive_pool(app) if str(m["id"]) in ids and str(m["id"]) not in kept}
        if new:
            kept = {**kept, **new}
            try:
                _write_archive_file({**_archive_file(), "kept": kept})
            except OSError:  # shown all the same; kept the next time
                logging.getLogger(__name__).warning("Could not keep the older model checks", exc_info=True)
    return sorted((kept[i] for i in ids if i in kept), key=lambda e: (e["timestamp"], e["match_id"]), reverse=True)


def keep_checks(app: ModuleType) -> None:
    """Right before a data update or a retrain: every model check History can show is worked out and saved, so the
    update changes none of them."""
    try:
        model_check_entries(app, [])
    except Exception:  # noqa: BLE001 - never in the way of the update
        logging.getLogger(__name__).warning("Could not save the model checks before the update", exc_info=True)


def _hidden_checks() -> list[str]:
    """Model checks you deleted from History (by match id; kept in the same small file as the fetched matches)."""
    return [str(x) for x in _archive_file().get("hidden", []) if x]


def _set_hidden_check(match_id: str, hide: bool) -> None:
    hidden = set(_hidden_checks())
    hidden = hidden | {match_id} if hide else hidden - {match_id}
    _write_archive_file({**_archive_file(), "hidden": sorted(hidden)})


def _archive_pool(app: ModuleType, kind: str = "") -> list[dict[str, Any]]:
    """Matches in the downloaded data the model never trained on (2025 on), between teams in the app, that have the
    model's innings-break call: newest first."""
    from . import replay
    index = replay._quick_index()
    if not index or not any(m.get("m") for m in index[:50]):
        index = (replay._tables() or {}).get("index") or []
    key = ml_model._team_key
    teams = {md: {key(t["name"]) for t in app._team_bank(md).values()} for md in ("ipl", "international")}
    out = []
    for m in index:
        if not m.get("m") or m["date"] < replay.TEST_START or (kind and m["competition"] != kind):
            continue
        md = "ipl" if m["competition"] == "ipl" else "international"
        if {key(m["bat"]), key(m["chase"])} <= teams[md]:
            out.append(m)
    return sorted(out, key=lambda m: (m["date"], m["id"]), reverse=True)


def _archive_entry(m: dict[str, Any]) -> dict[str, Any]:
    """A History entry (model check) for an archive match, from the live model's innings-break call."""
    from . import replay
    won = bool(m["bat_won"])
    wrong, conf = replay.break_call(m)  # the number Replay shows for this match
    right = not wrong
    winner = m["bat"] if won else m["chase"]
    pick = winner if right else (m["chase"] if won else m["bat"])
    bat_pct = conf if pick == m["bat"] else 100 - conf
    return {
        "timestamp": f"{m['date']} 00:00:00", "auto": True, "match_id": f"cs:{m['id']}",
        "mode": "ipl" if m["competition"] == "ipl" else "international", "format": str(m["format"]).upper(),
        "batting_first_team": m["bat"], "chasing_team": m["chase"], "first_innings_score": m["total"],
        "stage": "innings_break", "model": "Model check at the innings break",
        "predicted_winner": pick, "batting_first_win_probability": round(bat_pct, 2),
        "chasing_win_probability": round(100 - bat_pct, 2),
        "actual": {"winner": winner, "note": f"{m['result']} · model check, from your downloaded match data"},
    }


def _same_match(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Two History entries for one match: same two teams and format, played within a day of each other."""
    from . import tracking
    key = ml_model._team_key
    if {key(a["batting_first_team"]), key(a["chasing_team"])} != {key(b["batting_first_team"]), key(b["chasing_team"])}:
        return False
    if str(a.get("format", "")).upper() != str(b.get("format", "")).upper():
        return False
    da, db = tracking._d(a.get("timestamp")), tracking._d(b.get("timestamp"))
    return bool(da and db and abs((da - db).days) <= 1)


def go_back(app: ModuleType, kind: str) -> dict[str, Any]:
    """One press of "Fetch older matches into History" for one kind (ODIs, T20 internationals or IPL)."""
    from . import live_results, replay
    kind = kind if kind in LAST5_KINDS else "odi"
    found = replay.search("", kind, limit=1)
    if not found.get("ready"):
        return {"ready": False}
    newest = found.get("newest") or "2000-01-01"
    paid, calls_before, note = 0, live_results.used_today(), ""
    # 1. matches newer than the downloaded data: CricketData, newest first, while today's calls last
    if live_results.has_key():
        wanted = ({"indian premier league"} if kind == "ipl" else {t["name"] for t in app._team_bank("international").values()})
        note = live_results.discover(newest, wanted).get("note", "") or ""
        for m in replay_recent(app, newest, "", kind):
            if not m.get("winner") or m.get("shortened") or m.get("has_check"):
                continue
            if live_results._hits_left() < live_results.SCORECARD_COST:
                note = "Today's CricketData calls are used up; newer matches will be checked after midnight."
                break
            got = live_results.fetch_scorecard(m["id"])
            if got.get("card"):
                paid += 1
            elif got.get("error"):
                note = got["error"]
                break
    # 2. older matches from the downloaded data: free, the next FREE_PER_PRESS not yet in History
    ids = _archive_ids()
    have = set(ids)
    pool = _archive_pool(app, kind)
    user = app._read_history()
    cd_checks = model_check_entries(app, user, include_archive=False)
    added: list[dict[str, Any]] = []
    for m in pool:
        if len(added) >= FREE_PER_PRESS:
            break
        if str(m["id"]) in have:
            continue
        e = _archive_entry(m)
        if any(_same_match(e, x) for x in cd_checks) or any(_same_match(e, x) for x in user if not x.get("auto")):
            have.add(str(m["id"]))  # already in History (a CricketData check or your own prediction): skip, don't count
            ids.append(str(m["id"]))
            continue
        ids.append(str(m["id"]))
        have.add(str(m["id"]))
        added.append(m)
    _save_archive_ids(ids)
    left = sum(1 for m in pool if str(m["id"]) not in have)
    right = sum(1 for m in added if not replay.break_call(m)[0])
    st = live_results.status()
    return {
        "ready": True, "kind": kind, "label": LAST5_KINDS[kind], "paid": paid,
        "calls": max(0, live_results.used_today() - calls_before), "free": len(added), "free_right": right,
        "from": added[0]["date"] if added else None, "to": added[-1]["date"] if added else None,
        "left": left, "in_history": sum(1 for m in pool if str(m["id"]) in have), "newest_data": newest,
        "hits_today": st["hits_today"], "budget": st["budget"], "enabled": st.get("enabled", False), "note": note,
    }


# ---- Find record: link a squad name with no record to the right player in the data
def player_candidates(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any]:
    name = str(payload.get("name") or "").strip()[:80]
    if not name:
        raise ValueError("Which player?")
    mode = app._mode_key(payload.get("mode"))
    team = app._team_bank(mode).get(str(payload.get("team") or ""), {}).get("name")
    return {"name": name, "linked": ml_model.linked_id(name), "candidates": ml_model.record_candidates(name, team)}


def player_link(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any]:
    name = str(payload.get("name") or "").strip()[:80]
    pid = payload.get("id")
    if not name:
        raise ValueError("Which player?")
    if pid is not None:
        pid = str(pid)
        if pid != ml_model.NEWCOMER and pid not in (ml_model.load_store() or {}).get("store", {}).get("player_names", {}):
            raise ValueError("That player isn't in the match data.")
    ml_model.set_player_link(name, pid)
    app._TEAM_BANK_CACHE.clear()  # squads show who has a record: rebuild them with the link
    return {"ok": True, "name": name, "id": pid}


# ---- Player check: before predicting, which record each of the 22 (or 24) players gets, and how sure that is
_HOW_TEXT = {
    "linked": "you linked this record", "newcomer": "you said nobody in the data is this player",
    "squad": "IPL squad list", "exact": "exact name", "spelling": "known spelling or initials", "initials": "surname and first initial",
    "surname": "only teammate with this surname", "other_team": "never played for this team", "none": "no record",
}


def player_check(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any]:
    """payload: {"mode", "format", "batting_team", "chasing_team", "batting_xi", "chasing_xi",
    "batting_impact", "chasing_impact"}. Each player: the record used, how it was found, T20 / ODI matches, last
    game and status: ok (green), new (grey: no record in this format, counted as an average newcomer), check (amber:
    a guess worth a look) or missing (red: no record at all, or the same record as a teammate)."""
    mode = app._mode_key(payload.get("mode"))
    fam = "odi" if payload.get("format") == "odi" else "t20"
    loaded = ml_model.load_store()
    if not loaded:
        return {"available": False}
    store = loaded["store"]
    names = store.get("player_names", {})
    teams_of = store.get("player_teams", {})
    bank = app._team_bank(mode)
    sides = []
    for side in ("batting", "chasing"):
        code = str(payload.get(f"{side}_team") or "")
        team = bank.get(code)
        if not team:
            raise ValueError("Pick both teams first.")
        key = ml_model._team_key(team["name"])
        xi = [str(n) for n in (payload.get(f"{side}_xi") or [])][:11]
        impact = str(payload.get(f"{side}_impact") or "").strip()
        if mode == "ipl" and impact and impact not in xi:
            xi.append(impact)
        roles = {p["name"]: p.get("role") for p in team.get("squad", [])}
        rows = []
        for n in xi:
            pid, how = ml_model.identify(n, team["name"])
            counts = {f: store["players"][f][pid]["matches"] for f in ("t20", "odi") if pid and pid in store["players"][f]}
            words = n.replace(".", " ").split()
            namesakes = []
            if words and how in ("initials", "surname"):  # a teammate whose initials fit just as well
                namesakes = [x for x in loaded["by_last"].get(ml_model.normalize_name(words[-1]), [])
                             if x != pid and key in teams_of.get(x, []) and ml_model._initials_fit(words[0], names.get(x, ""))]
            notes = []
            if how == "none":
                status = "missing"
            elif namesakes or (how == "other_team" and names.get(pid) != n):  # an exact full name elsewhere is fine
                status = "check"
            elif how == "newcomer" or fam not in counts:
                status = "new"  # nobody to doubt: just no record in this format, so the model counts an average player
            else:
                status = "ok"
            if pid and fam not in counts:
                notes.append(f"no {fam.upper()} record: counts as an average newcomer in this format")
            if how == "other_team":
                notes.append("record from other teams: " + ", ".join((teams_of.get(pid) or [])[-3:]))
            if namesakes:
                notes.append("could also be " + ", ".join(sorted({names.get(x, x) for x in namesakes})[:3]))
            rows.append({"name": n, "id": pid, "record": names.get(pid) if pid else None, "how": how,
                         "how_text": _HOW_TEXT.get(how, how), "matches": counts,
                         "last": store.get("player_last_seen", {}).get(pid) if pid else None,
                         "teams": (teams_of.get(pid) or [])[-4:] if pid else [],
                         "role": roles.get(n), "impact": n == impact and mode == "ipl", "status": status, "notes": notes})
        seen: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            if r["id"]:
                seen.setdefault(r["id"], []).append(r)
        for group in seen.values():
            if len(group) > 1:
                for r in group:
                    r["status"] = "missing"
                    r["notes"].append("same record as " + ", ".join(x["name"] for x in group if x is not r))
        sides.append({"side": side, "team": team["name"], "code": code, "players": rows})
    every = [r for sd in sides for r in sd["players"]]
    covered = sum(1 for r in every if fam in r["matches"])
    return {"available": True, "format": fam, "sides": sides, "players": len(every), "covered": covered,
            "new": sum(1 for r in every if r["status"] == "new"),
            "check": sum(1 for r in every if r["status"] == "check"),
            "missing": sum(1 for r in every if r["status"] == "missing")}


# ---- What changed: the same match predicted again, compared with your last save of it
_CHANGE_GROUPS = (
    ("score", ("runs", "wickets", "overs", "target", "first_wickets", "first_overs")),
    ("xi", ("batting_xi", "chasing_xi", "batting_order_set", "chasing_order_set", "batting_impact", "chasing_impact")),
    ("crease", ("batting_crease", "chasing_crease")),
    ("innings_details", ("powerplay_runs", "late_wickets")),
    ("conditions", ("venue", "par", "pitch", "dew", "pitch_report")),
)


def _xi_text(team: str, old: list[str], new: list[str]) -> str:
    out_, in_ = [n for n in old if n not in new], [n for n in new if n not in old]
    if not out_ and not in_:
        return f"{team} batting order"
    return f"{team} XI: " + "; ".join(x for x in (", ".join(out_) + " out" if out_ else "", ", ".join(in_) + " in" if in_ else "") if x)


def _change_text(app: ModuleType, group: str, old: dict[str, Any], new: dict[str, Any], names: dict[str, str]) -> str:
    if group == "score":
        fmt = lambda s: f"{s.get('runs', 0)}/{s.get('wickets', 0)} ({s.get('overs', 0)} ov)"  # noqa: E731
        return f"Score {fmt(old)} → {fmt(new)}"
    if group == "xi":
        parts = [_xi_text(names[side], old.get(f"{side}_xi") or [], new.get(f"{side}_xi") or [])
                 for side in ("batting", "chasing")
                 if (old.get(f"{side}_xi") or []) != (new.get(f"{side}_xi") or [])
                 or bool(old.get(f"{side}_order_set")) != bool(new.get(f"{side}_order_set"))
                 or old.get(f"{side}_impact") != new.get(f"{side}_impact")]
        return " · ".join(parts) or "Playing XIs"
    if group == "crease":
        who = lambda s, side: ", ".join(f"{c['name']}{'' if c.get('balls') in (None, '') else f' ({c['balls']} balls)'}" for c in s.get(f"{side}_crease") or []) or "not set"  # noqa: E731
        return " · ".join(f"At the crease ({names[side]}): {who(old, side)} → {who(new, side)}" for side in ("batting", "chasing")
                          if (old.get(f"{side}_crease") or []) != (new.get(f"{side}_crease") or []))
    if group == "innings_details":
        val = lambda s, k: "not typed" if s.get(k) is None else str(s.get(k))  # noqa: E731
        return " · ".join(f"{label} {val(old, k)} → {val(new, k)}" for k, label in (("powerplay_runs", "Powerplay runs"), ("late_wickets", "Late wickets"))
                          if old.get(k) != new.get(k))
    labels = {"venue": "ground", "par": "your par", "pitch": "pitch", "dew": "dew / second innings", "pitch_report": "pitch report"}
    bits = []
    for k in ("venue", "par", "pitch", "dew", "pitch_report"):
        if old.get(k) != new.get(k):
            if k in ("pitch", "dew", "par") and (old.get(k) or new.get(k)):
                bits.append(f"{labels[k]} {old.get(k) or 'none'} → {new.get(k) or 'none'}")
            else:
                bits.append(labels[k])
    return "Conditions: " + ", ".join(bits)


def _model_change_text(then: dict[str, Any] | None, now: dict[str, Any] | None) -> str | None:
    """'The win model was retrained (20 Dec → 22 Dec)' from the saved and current model stamps, or None if the same
    or unknown (saves before 22 Dec 2026 have no stamp)."""
    if not then or not now:
        return None
    bits = []
    for key, label in (("win", "win model"), ("chase", "chase model"), ("shown", "model shown")):
        a, b = then.get(key), now.get(key)
        if a and b and a != b:
            bits.append(f"{label} {str(a)[:16]} → {str(b)[:16]}")
    return "Model changed since: " + ", ".join(bits) if bits else None


def what_changed(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any]:
    """A save of this match against the inputs now, with the points each change moved: the same saved inputs again
    today first (a different answer there = the model, player records or match data changed since), then the score,
    the XIs, the batters at the crease, the typed innings details and the conditions, one group at a time.

    Which save: payload["compare_to"] (a History timestamp: reopening that save), else your last save of the same
    teams, format and stage in the last two days. Every step is a real re-run of the app's own prediction, so the steps
    add up exactly to the change; each group is measured after the ones above it (with features interacting, another
    order could split the total differently). The last number is checked against a straight prediction of the inputs
    now, i.e. the card; any gap is shown as unexplained rather than hidden. Read-only: nothing is saved."""
    cur = _setup({k: v for k, v in {**payload, "mode": app._mode_key(payload.get("mode"))}.items() if k != "compare_to"})
    need = ("mode", "format", "batting", "chasing")
    if any(not cur.get(k) for k in need):
        return {"found": False}
    stage_of = lambda s: _stage_of(_clean_overs(s.get("overs"), s.get("format") or "t20"), int(s.get("wickets") or 0), s.get("format") or "t20")  # noqa: E731
    stage = stage_of(cur)
    now = datetime.now()
    prev = None
    want = str(payload.get("compare_to") or "")
    for e in app._read_history():
        s = e.get("setup") or {}
        if want:
            if str(e.get("timestamp")) == want and e.get("type") != "chase" and all(s.get(k) == cur.get(k) for k in need):
                prev = e
                break
            continue
        if e.get("auto") or e.get("type") == "chase" or any(s.get(k) != cur.get(k) for k in need) or stage_of(s) != stage:
            continue
        try:
            age = (now - datetime.strptime(str(e.get("timestamp")), "%Y-%m-%d %H:%M:%S")).total_seconds()
        except ValueError:
            continue
        if age > 2 * 86400:
            break  # History is newest first
        if age < 20 and s == cur:
            continue  # the save you just made
        prev = e
        break
    if not prev or prev.get("batting_first_win_probability") is None or not prev.get("setup"):
        return {"found": False}
    old = dict(prev["setup"])

    def pct(setup: dict[str, Any]) -> float:
        return float(predict(app, {**setup, "save": False, "_no_agree": True, "_no_warm": True})["batting_pct"])

    bank = app._team_bank(cur["mode"])
    names = {side: (bank.get(cur[side]) or {}).get("name", cur[side]) for side in ("batting", "chasing")}
    saved = float(prev["batting_first_win_probability"])
    steps = []
    first = predict(app, {**old, "save": False, "_no_agree": True, "_no_warm": True})
    last = float(first["batting_pct"])
    if abs(last - saved) >= 0.05:
        then = prev.get("missing") or {}
        now_missing = (first.get("details") or {}).get("players_missing") or {}
        found = [n for side in ("batting", "chasing") for n in then.get(side, []) if n not in now_missing.get(side, [])]
        reasons = [t for t in (_model_change_text(prev.get("models"), _model_stamp((first.get("details") or {}).get("model_version"), cur["mode"])),
                               f"records now found for {', '.join(found)}" if found else None) if t]
        steps.append({"what": "records", "pts": round(last - saved, 1),
                      "text": ("Same saved inputs, today's answer: " + "; ".join(reasons) if reasons else
                               "Same saved inputs, different answer today: player records, team ratings or match data changed since"),
                      "identified": bool(reasons)})
    for group, keys in _CHANGE_GROUPS:
        if all(old.get(k) == cur.get(k) for k in keys):
            continue
        text = _change_text(app, group, old, cur, names)
        for k in keys:
            if k in cur:
                old[k] = cur[k]
            else:
                old.pop(k, None)
        new = pct(old)
        steps.append({"what": group, "pts": round(new - last, 1), "text": text, "identified": True})
        last = new
    card = pct(cur) if old != cur else last  # what the card shows for the inputs now
    if abs(card - last) >= 0.05:
        steps.append({"what": "other", "pts": round(card - last, 1), "text": "Other inputs that differ from the save", "identified": False})
        last = card
    return {"found": True, "at": prev["timestamp"], "then_pct": saved, "now_pct": last, "total_pts": round(last - saved, 1),
            "batting": names["batting"], "chasing": names["chasing"], "steps": steps, "saved_models": prev.get("models"),
            "order_note": "Each change is measured after the ones listed above it; the steps add up to the total (before rounding)."}


def save_replay_report(app, payload):
    from . import live_results, replay, tracking

    mid = str(payload.get("id") or "")
    provider = payload.get("provider")
    if provider == "recent" and any(e.get("replay_report") and e.get("match_id") == mid for e in app._read_history()):
        return {"already": True}
    if provider == "archive":
        match = replay.replay(mid)
        call = next((c for c in match["calls"] if c["stage"] == "At the innings break"), None)
        if not call or live_results.shortened(match["result"]):
            raise ValueError("This replay has no eligible innings-break prediction to score.")
        bat_pct = call["pct"] if call["team"] == match["bat"] else 100 - call["pct"]
        entry = {
            "match_id": f"cs:{mid}", "timestamp": match["date"] + " 00:00:00",
            "mode": "ipl" if match["competition"] == replay.COMPETITIONS["ipl"] else "international",
            "format": match["format"], "batting_first_team": match["bat"], "chasing_team": match["chase"],
            "first_innings_score": match["total"], "predicted_winner": call["team"],
            "batting_first_win_probability": round(bat_pct, 2), "chasing_win_probability": round(100 - bat_pct, 2),
            "actual": {"winner": match["winner"], "note": match["result"] + " · model check from Replay"},
            "model": "Replay model check" if match["unseen"] else "Replay model check (training match)",
        }
    elif provider == "recent":
        if getattr(app, "PUBLIC", False):
            raise ValueError("Recent CricketData checks are available in the desktop app.")
        match = next((m for m in live_results.load().get("matches", []) if m.get("id") == mid), None)
        if not match or not match.get("winner") or _is_shortened(mid):
            raise ValueError("This match needs a confirmed winner and a full-length innings-break check.")
        if not live_results.scorecard(mid) and payload.get("fetch") is not True:
            return {"needs_scorecard": True, "cost": live_results.SCORECARD_COST}
        result = live_check(app, mid, fetch=payload.get("fetch") is True)
        check = result["check"]
        if not check.get("available") or check.get("right") is None:
            raise ValueError(result.get("error") or "The scorecard has no innings-break report to save yet.")
        entry = _recent_entry(match, check)
    else:
        raise ValueError("Select a match in Replay.")
    entry.update(auto=True, replay_report=True, stage="innings_break")
    with saving(app):
        stored = app._read_history()
        keys = tracking.assign_matches(stored + [entry], tracking._results()[0], tracking._live())
        # one saved model check per match; your own prediction of the match doesn't stop it (it is shown beside yours)
        if any(e.get("replay_report") and (e.get("match_id") == entry["match_id"] or keys[id(e)][0] == keys[id(entry)][0])
               for e in stored):
            return {"already": True}
        beside_yours = any(not e.get("auto") and keys[id(e)][0] == keys[id(entry)][0] for e in stored)
        app._write_history([entry, *stored])
    return {"saved": True, "beside_yours": beside_yours}


def live_check(app: ModuleType, match_id: str, fetch: bool = False) -> dict[str, Any]:
    """The innings-break model check for a recent match. Needs its CricketData scorecard: a saved one costs nothing;
    fetch=True gets it now (about 10 of the day's calls). The scorecard itself isn't shown, only what the check needs."""
    from . import live_results
    note, error = "", ""
    if _is_shortened(match_id):  # never spend calls on a rain-shortened match
        st = live_results.status()
        return {"check": {"available": False, "reason": "shortened"}, "error": "", "note": "",
                "hits_today": st["hits_today"], "budget": st["budget"], "cost": live_results.SCORECARD_COST}
    if fetch and not live_results.scorecard(match_id):
        got = live_results.fetch_scorecard(match_id)
        error, note = got.get("error") or "", got.get("note") or ""
    check = cached_check(app, match_id) if live_results.scorecard(match_id) else {"available": False}
    st = live_results.status()
    return {"check": check, "error": error, "note": note,
            "hits_today": st["hits_today"], "budget": st["budget"], "cost": live_results.SCORECARD_COST}


def live_refresh(payload: dict[str, Any]) -> dict[str, Any]:
    """'Check now' on the Data page: fetch CricketData's latest results (within the daily call budget)."""
    from . import live_results
    r = live_results.refresh(force=True)
    return {"note": r.get("note"), **live_results.status(_known_teams())}


def _cricsheet_check() -> dict[str, Any]:
    """When the app last asked Cricsheet for new files, and when Cricsheet last published one (written by
    scripts/download_data.py). Explains a gap between today and the latest match: Cricsheet publishes in batches."""
    try:
        d = json.loads((ROOT / "data" / "cricsheet_check.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    dates = list((d.get("files") or {}).values())
    for path in (ROOT / "data").glob("cricsheet_*.zip"):  # files that came another way still show how fresh the data is
        dates.append(datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M"))
    published = max(dates, default=None)
    checked = max((x for x in (d.get("checked_at"), published) if x), default=None)
    return {"checked_at": checked, "published": published} if checked else {}


# --------------------------------------------------------------------------- pre-match preview (12 Nov 2026)
_PREVIEW_CACHE: dict[str, Any] = {}


def _history_stats(mode: str, fmt: str) -> dict[str, Any]:
    """How matches like this usually go since 2021 (IPL, or internationals between full members), from the match log
    and the chase table: first-innings totals, how often chases succeed, how far failed chases fall short, and chases
    that turned (no model involved, just what happened)."""
    path = ML_DIR / "feature_store.json"
    key = (mode, fmt, path.stat().st_mtime if path.exists() else None)
    if key in _PREVIEW_CACHE:
        return _PREVIEW_CACHE[key]
    from .ml_features import FULL_MEMBERS
    kind = "club" if mode == "ipl" else "international"
    since = "2021-01-01"
    out: dict[str, Any] = {"since": since[:4], "competition": "IPL" if mode == "ipl" else f"{fmt.upper()} internationals"}
    log = ((ml_model.load_store() or {}).get("store") or {}).get("match_log", [])
    games = [m for m in log if m[1] == fmt and m[2] == kind and not m[7] and m[0] >= since and len(m[11]) == 2
             and (mode == "ipl" or (m[3] in FULL_MEMBERS and m[4] in FULL_MEMBERS))]
    if games:
        q = lambda arr, f: arr[min(len(arr) - 1, int(f * len(arr)))] if arr else None  # noqa: E731
        firsts = sorted(m[11][0][1] for m in games)
        chased = [m for m in games if m[5] and m[5] == m[11][1][0]]
        short = sorted(m[11][0][1] - m[11][1][1] for m in games if m[5] and m[5] == m[11][0][0])
        out.update({"matches": len(games), "chase_win_pct": round(len(chased) * 100 / len(games), 1),
                    "first_median": q(firsts, 0.5), "first_q25": q(firsts, 0.25), "first_q75": q(firsts, 0.75),
                    "short_median": q(short, 0.5), "short_q25": q(short, 0.25), "short_q75": q(short, 0.75)})
    try:  # chases at the halfway point (T20: 10 overs, ODI: 25)
        import pandas as pd
        df = pd.read_csv(ML_DIR / "chase_rows.csv.gz", usecols=["date", "is_ipl", "is_odi", "is_club", "batting_team", "chasing_team",
                                                               "balls", "runs", "wickets", "target", "label_chase_won"])
        half, hard, easy = (150, 8.0, 5.5) if fmt == "odi" else (60, 11.0, 8.0)
        d = df[(df["balls"] == half) & (df["date"] >= since) & (df["is_odi"] == int(fmt == "odi"))]
        d = d[d["is_ipl"] == 1] if mode == "ipl" else d[(d["is_club"] == 0) & d["batting_team"].isin(FULL_MEMBERS) & d["chasing_team"].isin(FULL_MEMBERS)]
        left = (300 if fmt == "odi" else 120) - half
        rrr = (d["target"] - d["runs"]) * 6 / left
        h, e = d[rrr >= hard], d[(rrr <= easy) & (d["wickets"] <= 2)]
        out["halfway_overs"] = half // 6
        out["comeback"] = {"n": int(len(h)), "won": int(h["label_chase_won"].sum()), "rate": hard}
        out["collapse"] = {"n": int(len(e)), "lost": int((1 - e["label_chase_won"]).sum()), "rate": easy}
    except Exception:  # noqa: BLE001 - extra context only
        pass
    _PREVIEW_CACHE[key] = out
    return out


def _pre_match_record(mode: str, fmt: str) -> dict[str, Any] | None:
    """How often the model's pre-match favourite actually won, on unseen 2025-26 matches (accuracy report)."""
    try:
        rep = _accuracy_report()
    except (OSError, ValueError):
        return None
    comp = "IPL" if mode == "ipl" else ("ODI · full members" if fmt == "odi" else "T20I · full members")
    row = (rep.get("by_competition", {}).get(comp, {}).get("pre_match") or {}).get(rep.get("chosen"))
    if not row:
        return None
    return {"competition": comp, "pct": round(row["accuracy"] * 100, 1), "matches": row.get("matches"), "test_period": rep.get("test_period")}


@own_result.left_out("pre")
def match_preview(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any]:
    """Before the first ball, for the batting order you picked: who wins (the pre-match model), the first-innings
    total and range, the chase from that total, and how often matches like this turned around. Nothing is saved."""
    mode = app._mode_key(payload.get("mode"))
    fmt = payload.get("format") if payload.get("format") in {"t20", "odi"} else "t20"
    a, b = payload.get("batting"), payload.get("chasing")
    if not a or not b or a == b:
        return {"available": False, "reason": "Pick two different teams."}
    base = {k: v for k, v in payload.items() if k not in ("runs", "wickets", "overs", "save", "batting_crease", "chasing_crease")}
    base.update(save=False, runs=0, wickets=0, overs=0, _no_warm=True)
    first = predict(app, base)  # batting side's pre-match chance (pitch + dew included) and the projected total at ball 0
    bat_pct = first["batting_pct"]
    proj = first.get("projection") or {}
    bat = {"code": a, "name": first["batting_team"]}
    chs = {"code": b, "name": first["chasing_team"]}
    chase_at = None
    if proj.get("mid"):
        def chance(total: int) -> float | None:
            try:
                return chase(app, {**base, "target": int(total) + 1}).get("chase_pct")
            except Exception:  # noqa: BLE001
                return None
        chase_at = {k: {"total": proj[k], "chase_pct": chance(proj[k])} for k in ("low", "mid", "high")}
    fav, lead = (bat, bat_pct) if bat_pct >= 50 else (chs, round(100 - bat_pct, 2))
    return {
        "available": True, "format": fmt, "mode": mode,
        "bat": {**bat, "win": round(bat_pct, 2)}, "chase": {**chs, "win": round(100 - bat_pct, 2)},
        "favourite": {**fav, "pct": lead},
        "first": proj or None, "chase_at": chase_at,
        "record": _pre_match_record(mode, fmt),
        "history": _history_stats(mode, fmt),
        "compare": _team_compare(app, mode, fmt, a, b, payload),
    }


# ---- team comparison (the preview's spider chart): the model's own team inputs, each team ranked among the app's teams
COMPARE_AXES = [
    ("rating", "Team rating", "results over recent seasons, recent ones count more", True),
    ("sr", "Scoring rate", "how fast the XI's batters score", True),
    ("bpd", "Staying in", "how long the XI's batters last (balls per dismissal)", True),
    ("wk", "Wicket-taking", "how often the XI's bowlers take wickets", True),
    ("ec", "Economy", "runs the XI's bowlers give away (fewer is better)", False),
    ("exp", "Experience", "matches the XI has played", True),
]
_COMPARE_CACHE: dict[Any, dict[str, dict[str, float]]] = {}


def _xi_names(app: ModuleType, mode: str, code: str, fmt: str) -> list[str]:
    """A team's latest real XI in this format (else the T20 one, else a balanced pick from the squad)."""
    preset = app._team_bank(mode).get(code) or {}
    latest = (preset.get("_latest_xi", {}).get(fmt) or {}).get("xi")
    return list(latest or _team_default_xi(app, mode, code))[:11]


def _team_profile(team_name: str, names: list[str], fmt: str, loaded: dict[str, Any]) -> dict[str, float]:
    """The per-team inputs the trained model uses: team rating (kal), the XI's player ratings, its experience."""
    from . import kalman, player_ratings
    from .ml_features import xi_features

    key = ml_model._team_key(team_name)
    ids = [ml_model._resolve_id(n, fmt, loaded, key) for n in names]
    pr = player_ratings.for_xis(ids, ids, fmt)
    stats = [loaded["store"]["players"][fmt][i] if i is not None else None for i in ids]
    rating = kalman.team_rating(fmt, key)
    return {"rating": rating[0] if rating else 0.0, "sr": pr["prb_sr"], "bpd": pr["prb_bpd"], "wk": pr["prb_wk"],
            "ec": pr["prb_ec"], "exp": xi_features(stats, fmt)["exp"]}


def _team_compare(app: ModuleType, mode: str, fmt: str, a: str, b: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    """Who is ahead on each of the model's team inputs, and by how much: the gap between the two sides (with the XIs
    ticked) measured against how much the app's teams usually differ on that input (their spread, each team with its
    latest XI). Not a league table: the player numbers aren't adjusted for opposition (associate sides mostly play each
    other), and the model itself only uses the gap between the two sides. Chart scores: 50 = level, 0-100."""
    import statistics

    try:
        loaded = ml_model.load_store()
        if not loaded or fmt not in FORMAT_MAX_BALLS:
            return None
        bank = app._team_bank(mode)
        names = {code: _xi_names(app, mode, code, fmt) for code in bank}
        key = (mode, fmt, id(loaded), tuple((c, tuple(n)) for c, n in names.items()), own_result.current())
        if key not in _COMPARE_CACHE:
            _COMPARE_CACHE.clear()
            _COMPARE_CACHE[key] = {code: _team_profile(bank[code]["name"], n, fmt, loaded) for code, n in names.items()}
        population = _COMPARE_CACHE[key]
        sides = {}
        for code, xi_key in ((a, "batting_xi"), (b, "chasing_xi")):
            if code not in bank:
                return None
            xi = [str(n) for n in (payload.get(xi_key) or [])][:11]
            sides[code] = _team_profile(bank[code]["name"], xi, fmt, loaded) if xi else population[code]
        axes = []
        for axis, label, hint, higher in COMPARE_AXES:
            spread = statistics.pstdev([p[axis] for p in population.values()]) or 1.0
            gap = (sides[a][axis] - sides[b][axis]) / spread * (1 if higher else -1)  # + = the side batting first is ahead
            gap = max(-2.0, min(2.0, gap))
            size = abs(gap)
            word = "level" if size < 0.25 else "slight edge" if size < 0.75 else "clear edge" if size < 1.5 else "big edge"
            axes.append({"key": axis, "label": label, "hint": hint, "edge": round(gap, 2), "word": word,
                         "ahead": None if word == "level" else ("bat" if gap > 0 else "chase"),
                         "bat": round(50 + 25 * gap), "chase": round(50 - 25 * gap)})
        home = None
        if mode != "ipl":  # the model gives a home side a small lift in internationals only
            from .venue_countries import country_for
            v = app._venue_bank(mode).get(str(payload.get("venue") or "")) or {}
            country = country_for(v.get("name", ""), v.get("city", ""), None) if v else None
            home = next((bank[c]["name"] for c in (a, b) if bank[c]["name"] == country), None)
        from .ml_features import FULL_MEMBERS
        associate = next((bank[c]["name"] for c in (a, b) if mode != "ipl" and bank[c]["name"] not in FULL_MEMBERS), None)
        return {"axes": axes, "home": home, "teams": len(population), "associate": associate,
                "group": "IPL teams" if mode == "ipl" else "international teams in the app"}
    except Exception:  # noqa: BLE001 - an extra; the preview works without it
        logging.getLogger(__name__).warning("Team comparison failed", exc_info=True)
        return None


def clear_fetched(app: ModuleType, kind: str = "") -> dict[str, Any]:
    """Take the matches Fetch older added for one kind back out of History (they can be fetched again any time).
    Only the list of fetched matches changes: your own predictions and CricketData checks are not touched."""
    ids = _archive_ids()
    mine = {str(m["id"]) for m in _archive_pool(app, kind)}
    keep = [i for i in ids if i not in mine]
    _save_archive_ids(keep)
    return {"removed": len(ids) - len(keep), "left": len(keep)}


# ---- "How honest are the percentages?" (Accuracy page): when the model said 50-60%, 60-70% ..., how often that side
# really won, on matches it never trained on. Before the match and at the innings break, per kind of match.
BANDS = ((50, 60), (60, 70), (70, 80), (80, 90), (90, 101))


def _band_rows(calls: list[tuple[float, bool]]) -> list[dict[str, Any]]:
    """calls: (the favourite's % as the model said it, did the favourite win)."""
    rows = []
    for lo, hi in BANDS:
        b = [(p, ok) for p, ok in calls if lo <= p < hi]
        if b:
            rows.append({"band": f"{lo}-{min(hi, 100)}%", "matches": len(b), "said": round(sum(p for p, _ in b) / len(b), 1),
                         "won": round(sum(1 for _, ok in b if ok) * 100 / len(b), 1)})
    return rows


def _index_calls(kind: str = "") -> dict[str, list[tuple[float, bool]]]:
    from . import replay
    index = replay._quick_index() or []
    rows = [m for m in index if m.get("m") and replay.reported(m) and (not kind or m["competition"] == kind)]
    return {"pre_match": [(m["m"]["fav"], not m["m"]["upset"]) for m in rows],
            "innings_break": [(m["m"]["brk_conf"], not m["m"]["brk_wrong"]) for m in rows]}


def accuracy_breakdown() -> dict[str, Any]:
    """Accuracy dashboard: right / matches (with 95% ranges) by month, team and ground, before the match and at the
    innings break, from the same unseen-match calls as the honesty table (_index_calls), plus the T20I model check
    (Batch 17, same matches for both models) when its results file is here. Read-only."""
    from collections import defaultdict

    from . import replay
    from .validation import _wilson

    rows = [m for m in (replay._quick_index() or []) if m.get("m") and replay.reported(m)]
    comp = {"ipl": "IPL", "t20i": "T20I", "odi": "ODI"}
    tally: dict[str, Any] = {k: defaultdict(lambda: [0, 0, 0, 0]) for k in ("monthly", "teams", "venues")}
    for m in rows:
        pre, brk = int(not m["m"]["upset"]), int(not m["m"]["brk_wrong"])
        c = comp.get(m["competition"], str(m["competition"]).upper())
        keys = {"monthly": [("All", m["date"][:7]), (c, m["date"][:7])], "teams": [(c, m["bat"]), (c, m["chase"])], "venues": [(c, m["venue"])]}
        for kind, ks in keys.items():
            for k in ks:
                t = tally[kind][k]
                t[0] += pre; t[1] += 1; t[2] += brk; t[3] += 1

    def cell(right: int, n: int) -> dict[str, Any]:
        lo, hi = _wilson(right, n) if n else (0.0, 100.0)
        return {"right": right, "n": n, "pct": round(100 * right / n, 1) if n else None, "lo": lo, "hi": hi}

    def listed(kind: str, name_key: str, name=lambda v: v) -> list[dict[str, Any]]:
        return [{"group": g, name_key: name(v), "pre": cell(t[0], t[1]), "brk": cell(t[2], t[3])}
                for (g, v), t in sorted(tally[kind].items(), key=lambda kv: kv[0][1])]

    out: dict[str, Any] = {"source": "Unseen matches the model never trained on (the same calls as Replay and the honesty table)",
                           "from": min((m["date"] for m in rows), default=None), "to": max((m["date"] for m in rows), default=None),
                           "matches": len(rows), "monthly": listed("monthly", "month"), "teams": listed("teams", "name"),
                           "venues": listed("venues", "name", replay._venue_name)}
    try:  # the T20I model check: previous v new model on the same matches (not shipped online; the table is then left out)
        res = json.loads((ROOT / "data" / "experiments" / "batch17_final" / "results.json").read_text(encoding="utf-8"))
        out["model_compare"] = {"seasons": res["matches"]["seasons"], "by_competition": {"T20I": res["by_competition"]["T20I"]}}
    except (OSError, ValueError, KeyError):
        pass
    return out


def honesty(app: ModuleType) -> dict[str, Any]:
    kinds = [("", "All"), ("ipl", "IPL"), ("t20i", "T20 internationals"), ("odi", "ODIs")]
    stages = {}
    for stage, title in (("pre_match", "Before the match"), ("innings_break", "At the innings break")):
        cols = []
        for code, name in kinds:
            calls = _index_calls(code)[stage]
            cols.append({"name": name, "matches": len(calls), "rows": _band_rows(calls)})
        stages[stage] = {"title": title, "kinds": cols}
    from . import replay
    return {"stages": stages, "source": f"Unseen matches since {replay.TEST_START[:4]} (the model never trained on them)"}


# ---- Update squad (XI box): the players of the team's latest match on CricketData, and players added by name
def squad_update(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any]:
    """payload: {"mode", "team", "add": [names]} or {"remove": name}. Added players stay in the team's squad."""
    mode = app._mode_key(payload.get("mode"))
    code = str(payload.get("team") or "")
    if code not in app._team_bank(mode):
        raise ValueError("Pick the team first.")
    data = app._squad_additions()
    names = data.setdefault(mode, {}).setdefault(code, [])
    if payload.get("remove"):
        gone = str(payload["remove"])
        data[mode][code] = [n for n in names if n != gone]
        note = f"{gone} taken out of the squad."
    else:
        team = app._team_bank(mode)[code]
        squad = {p["name"] for p in team["squad"]}

        def record(n: str) -> str | None:
            return ml_model.resolve_id(n, "t20", team["name"]) or ml_model.resolve_id(n, "odi", team["name"])

        by_record = {pid: p["name"] for p in team["squad"] if (pid := record(p["name"]))}
        new = [str(n).strip() for n in (payload.get("add") or []) if str(n).strip()]
        fresh, known = [], []
        for n in dict.fromkeys(new):
            if n in squad or n in names:
                continue
            listed = by_record.get(record(n) or "")
            if listed:  # the same player under the data's spelling ("Thomas Rew" is "THS Rew"): no second entry
                known.append(f"{n} (listed as {listed})")
                continue
            fresh.append(n)
        fresh = fresh[:20]
        names.extend(fresh)
        parts = [f"Added to the squad: {', '.join(fresh)}." if fresh else ""]
        if known:
            parts.append(f"Already in the squad: {', '.join(known)}.")
        note = " ".join(x for x in parts if x) or "They're already in the squad."
    app._save_squad_additions(data)
    return {"ok": True, "note": note, "added": app._squad_additions().get(mode, {}).get(code, [])}


def latest_players(app: ModuleType, payload: dict[str, Any], fetch: bool = False) -> dict[str, Any]:
    """The players of the team's most recent match on CricketData (batters, and bowlers from the other innings), each
    matched to the squad. Uses a saved scorecard; fetch=True gets the latest match's scorecard (about 10 calls)."""
    from . import live_results
    mode = app._mode_key(payload.get("mode"))
    code = str(payload.get("team") or "")
    team = app._team_bank(mode).get(code)
    if not team:
        raise ValueError("Pick the team first.")
    name = team["name"]
    matches = sorted((m for m in live_results.load().get("matches", [])
                      if not m.get("women") and name in (m.get("team1"), m.get("team2"))), key=lambda m: m["date"], reverse=True)
    st = live_results.status()
    left = max(0, st["budget"] - st["hits_today"])
    if not matches:
        return {"found": False, "note": f"No recent {name} match on CricketData yet. Use Add a player instead.", "calls_left": left}
    latest = matches[0]
    if payload.get("older"):  # the newest match with a saved scorecard (costs nothing)
        latest = next((m for m in matches if live_results.scorecard(m["id"])), latest)
    card = live_results.scorecard(latest["id"])
    if not card and fetch:
        got = live_results.fetch_scorecard(latest["id"])
        if got.get("error"):
            return {"found": False, "note": got["error"], "calls_left": left}
        card = live_results.scorecard(latest["id"])
    if not card:
        saved = next((m for m in matches[1:] if live_results.scorecard(m["id"])), None)
        return {"found": False, "needs_fetch": True, "match": {"name": latest.get("name"), "date": latest["date"]},
                "older": {"name": saved.get("name"), "date": saved["date"]} if saved else None,
                "cost": live_results.SCORECARD_COST, "calls_left": left,
                "enabled": bool(st.get("enabled", False))}
    own = [i for i in card.get("innings", []) if i.get("title") == name]
    other = [i for i in card.get("innings", []) if i.get("title") != name]
    seen = [b["name"] for i in own for b in i.get("batting", [])] + [w["name"] for i in other for w in i.get("bowling", [])]
    squad = [p["name"] for p in team["squad"]]
    players = []
    for n in dict.fromkeys(seen):
        m = _match_player(n, squad)
        players.append({"name": n, "in_squad": m})
    return {"found": True, "match": {"name": card.get("name") or latest.get("name"), "date": card.get("date") or latest["date"],
                                     "result": card.get("status") or latest.get("status")},
            "players": players, "calls_left": max(0, live_results.status()["budget"] - live_results.status()["hits_today"])}
def official_squad(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any]:
    from . import crex_squads, cricinfo_squads, xi_reader
    mode = app._mode_key(payload.get("mode"))
    code = str(payload.get("team") or "")
    team = app._team_bank(mode).get(code)
    if not team:
        raise ValueError("Pick the team first.")
    url = payload.get("series_url")
    if cricinfo_squads.handles(url):
        got = cricinfo_squads.squad(team["name"], url)
    else:
        got = crex_squads.squad(team["name"], mode, url, payload.get("format", "t20"))
    if not got.get("found"):
        return got
    squad = [p["name"] for p in team["squad"]]
    store = (ml_model.load_store() or {}).get("store") or {}
    players, withdrawn = [], []
    for p in got["players"]:
        if p["withdrawn"]:
            withdrawn.append(p["name"])
            continue
        exact = ml_model.cricinfo_to_cricsheet(p.get("cricinfo_id"))  # Cricinfo's own player id: no guessing by name
        if exact:
            mine = next((n for n in squad if ml_model.identify(n, team["name"])[0] == exact), None)
            if mine:
                players.append({"name": p["name"], "in_squad": mine, "status": "squad", "exact": True, "cricinfo_id": p.get("cricinfo_id")})
                continue
            known = (store.get("player_names") or {}).get(exact)
            players.append({"name": known or p["name"], "in_squad": None, "status": "data" if known else "new", "exact": True,
                            "cricinfo_id": p.get("cricinfo_id")})
            continue
        best, strength, _ = xi_reader._best(p["name"], squad)
        mine = best if best and strength >= xi_reader.SURE else _match_player(p["name"], squad)
        if mine:
            players.append({"name": p["name"], "in_squad": mine, "status": "squad"})
            continue
        fmt = "odi" if payload.get("format") == "odi" else "t20"  # a record in either format counts (the chosen one first)
        pid = ml_model.resolve_id(p["name"], fmt, team["name"]) or ml_model.resolve_id(p["name"], "t20" if fmt == "odi" else "odi", team["name"])
        known = (store.get("player_names") or {}).get(pid) if pid else None
        players.append({"name": known or p["name"], "in_squad": None, "status": "data" if known else "new"})
    return {"found": True, "team": team["name"], "season": got["season"], "source": got["title"], "url": got["url"],
            "players": players, "withdrawn": withdrawn}


def saved_team(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any]:
    """Save a team's squad or playing XI for one format, until a new one is saved (saved_teams.py).
    payload: {"what": "squad" | "xi", "mode", "team", "format"} with {"names", "source"}, {"xi", "order"} or {"clear": true}."""
    from . import saved_teams

    mode, code = app._mode_key(payload.get("mode")), str(payload.get("team") or "")
    fmt, what = "odi" if payload.get("format") == "odi" else "t20", str(payload.get("what") or "")
    team = app._team_bank(mode).get(code)
    if not team:
        raise ValueError("Pick the team first.")
    if payload.get("clear"):
        saved_teams.put(what, mode, code, fmt, None)
        return {"ok": True, "saved": None, "note": f"{team['name']}: back to the full list." if what == "squad" else ""}
    names = list(dict.fromkeys(str(n).strip()[:80] for n in (payload.get("xi" if what == "xi" else "names") or []) if str(n).strip()))
    if what == "xi":
        if len(names) != 11:
            raise ValueError("A playing XI has 11 players.")
        listed = {p["name"] for p in team["squad"]}
        got = saved_teams.put("xi", mode, code, fmt, {"xi": names, "order": bool(payload.get("order")),
                                                      "extra": [n for n in names if n not in listed]})
        return {"ok": True, "saved": got, "note": ""}
    if not 11 <= len(names) <= 40:
        raise ValueError("A squad needs 11 to 40 players.")
    listed = {p["name"] for p in team["squad"]}
    missing = [n for n in names if n not in listed]
    if missing:
        for i in range(0, len(missing), 20):  # players the app doesn't list for this team yet
            squad_update(app, {"mode": mode, "team": code, "add": missing[i:i + 20]})
        listed = {p["name"] for p in app._team_bank(mode)[code]["squad"]}

    def in_app(n: str) -> str | None:  # the app's own spelling ("Thomas Rew" is "THS Rew" in the data)
        if n in listed:
            return n
        pid = ml_model.resolve_id(n, "t20", team["name"]) or ml_model.resolve_id(n, "odi", team["name"])
        same = next((s for s in listed if pid and pid in (ml_model.resolve_id(s, "t20", team["name"]),
                                                          ml_model.resolve_id(s, "odi", team["name"]))), None)
        return same or _match_player(n, sorted(listed))

    kept = list(dict.fromkeys(x for x in map(in_app, names) if x))
    got = saved_teams.put("squad", mode, code, fmt, {"names": kept, "source": str(payload.get("source") or "")[:40]})
    return {"ok": True, "saved": got, "note": f"{team['name']} squad saved: {len(kept)} players. It stays until you save a new one."}


def squad_review(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any]:
    """Update Squad review (read-only; adding stays with squad_update after you tick and confirm).
    payload: {"mode", "team", "format": "t20" | "odi", "players": [name or {"name", "cricinfo_id"?}], "withdrawn": [names]}.
    Each player: status "squad" (already in the squad), "data" (has a record, not in the squad), "new" (no record yet),
    or "duplicate" (close to a squad player, or the same record as another imported name); plus matches in each
    format and in the chosen one. Uses the same matching as the CREX / Cricinfo squad lookup (official_squad)."""
    from . import xi_reader
    mode = app._mode_key(payload.get("mode"))
    team = app._team_bank(mode).get(str(payload.get("team") or ""))
    if not team:
        raise ValueError("Pick the team first.")
    fam = "odi" if payload.get("format") == "odi" else "t20"
    raw = payload.get("players")
    if not isinstance(raw, list) or not raw:
        raise ValueError("No players to check: paste a link, names or a team sheet first.")
    loaded = ml_model.load_store() or {}
    store = loaded.get("store") or {}
    names_of = store.get("player_names") or {}
    squad = [p["name"] for p in team["squad"]]

    def counts(pid: str | None) -> dict[str, int]:
        return {f: store["players"][f][pid]["matches"] for f in ("t20", "odi")
                if pid and pid in (store.get("players") or {}).get(f, {})}

    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in raw[:60]:
        name = str((item.get("name") if isinstance(item, dict) else item) or "").strip()[:80]
        if not name or _fold(name) in seen:
            continue
        seen.add(_fold(name))
        cid = item.get("cricinfo_id") if isinstance(item, dict) else None
        row: dict[str, Any] = {"name": name, "in_squad": None, "record": None, "id": None, "status": "new", "note": None}
        exact = ml_model.cricinfo_to_cricsheet(cid) if cid else None
        if exact:
            row.update(id=exact, record=names_of.get(exact), exact=True)
            mine = next((n for n in squad if ml_model.identify(n, team["name"])[0] == exact), None)
            row.update(status="squad", in_squad=mine) if mine else row.update(status="data" if exact in names_of else "new")
        else:
            best, strength, _ = xi_reader._best(name, squad)
            mine = best if best and strength >= xi_reader.SURE else _match_player(name, squad)
            if mine:
                pid = ml_model.identify(mine, team["name"])[0]
                row.update(status="squad", in_squad=mine, id=pid, record=names_of.get(pid) if pid else None)
            else:
                pid = ml_model.resolve_id(name, fam, team["name"]) or ml_model.resolve_id(name, "t20" if fam == "odi" else "odi", team["name"])
                row.update(id=pid, record=names_of.get(pid) if pid else None, status="data" if pid and pid in names_of else "new")
                if best and strength >= xi_reader.MAYBE:  # close to a squad player, not close enough to be sure
                    row.update(status="duplicate", duplicate_of=best, note=f"looks like {best}, already in the squad")
        if exact and row["record"] and xi_reader._score(name, row["record"]) < xi_reader.MAYBE and not (
                row["in_squad"] and xi_reader._score(name, row["in_squad"]) >= xi_reader.MAYBE):
            row["note"] = f"the link says {name}, but its record is {row['record']}: check the link"
        c = counts(row["id"])
        row.update(matches=c, format_matches=c.get(fam, 0))
        if row["status"] == "new":
            row["note"] = "no record yet: the model counts an average newcomer"
        elif row["note"]:
            pass
        elif row["status"] == "data" and not c.get(fam):
            row["note"] = f"no {fam.upper()} matches yet"
        rows.append(row)
    by_id: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        if r["id"] and r["status"] != "squad":
            by_id.setdefault(r["id"], []).append(r)
    for group in by_id.values():  # two imported names, one person
        if len(group) > 1:
            for r in group[1:]:
                r.update(status="duplicate", duplicate_of=group[0]["name"], note=f"same record as {group[0]['name']}")
    first_for: dict[str, str] = {}
    for r in rows:  # two imported names for the same squad player
        if r["status"] == "squad" and r["in_squad"]:
            if r["in_squad"] in first_for:
                r.update(status="duplicate", duplicate_of=first_for[r["in_squad"]], note=f"same player as {first_for[r['in_squad']]}")
            else:
                first_for[r["in_squad"]] = r["name"]
    withdrawn = [str(n).strip()[:80] for n in (payload.get("withdrawn") or []) if str(n).strip()][:30]
    order = {"new": 0, "duplicate": 1, "data": 2, "squad": 3}
    rows.sort(key=lambda r: (order[r["status"]], -r["format_matches"], r["name"]))
    tally = {k: sum(r["status"] == k for r in rows) for k in order}
    return {"team": team["name"], "format": fam, "players": rows, "withdrawn": withdrawn, "counts": tally,
            "squad_size": len(squad)}


MODES = ("international", "ipl")
WOMEN_OK = False


def _discover(app: ModuleType, since: str, teams: set[str]) -> None:
    """A targeted search for this match's series (not the once-a-day scan, which may already have run today)."""
    from . import live_results
    ipl = {t["name"] for t in app._team_bank("ipl").values()}
    live_results.look_for(sorted(teams), "Indian Premier League" if teams and set(teams) <= ipl else None)


def _link_note(fmt: str, pct: float):
    return sure_odi_note(fmt, "innings_break", pct)



# ---- Check a match from a link (Replay): the link's own words say which match it is (the website isn't read); the
# match, its scorecard and the result come from CricketData, the check is the model's call at the innings break
def link_check(app: ModuleType, payload: dict[str, Any]) -> dict[str, Any]:
    from datetime import date as _date, timedelta as _td

    from . import live_results, match_link, replay
    url = str(payload.get("url") or "").strip()
    if not url:
        raise ValueError("Paste the match link first.")
    names = sorted({t["name"] for md in MODES for t in app._team_bank(md).values()})
    info = match_link.parse(url, names)
    st = live_results.status()
    left = max(0, st["budget"] - st["hits_today"])
    base = {"link": {"teams": info["teams"], "match": info["match"], "women": info["women"]}, "calls_left": left,
            "enabled": bool(st.get("enabled", False)), "cost": live_results.SCORECARD_COST}
    past = replay.from_link(url, info["teams"])  # in the app's own match data already: Replay shows it, no calls needed
    if not past and info["women"] and not WOMEN_OK:
        return {**base, "state": "unknown", "note": "That's a women's match: this app's models are for men's cricket"
                + (" (use the Big Bash app's WBBL side for WBBL matches)." if MODES != ("ipl",) else " (switch to WBBL at the top).")}
    if not past and not info["women"] and WOMEN_OK:
        return {**base, "state": "unknown", "note": "That's a men's match: this is the WBBL side (switch to BBL at the top)."}
    if not past and not info["teams"]:
        return {**base, "state": "unknown", "note": "This link doesn't name two teams the app knows (it needs a match "
                "page link with 'team-vs-team' in it, from ESPNcricinfo, Cricbuzz or similar)."}
    key = ml_model._team_key
    league_only = MODES == ("ipl",)  # Big Bash: each side's results are its own league only (no women's flag to check)
    m = match_link.find(info, live_results.load().get("matches", []), key, check_women=not league_only)
    if past and not (m and live_results.scorecard(m["id"])):
        return {**base, "state": "past", "match": past}
    if not m and payload.get("look") and live_results.has_key():
        since = (_date.today() - _td(days=45)).isoformat()
        _discover(app, since, set(info["teams"]))
        m = match_link.find(info, live_results.load().get("matches", []), key, check_women=not league_only)
    if not m:
        return {**base, "state": "not_found", "can_look": live_results.has_key(),
                "note": f"{' v '.join(info['teams'])}{' · ' + info['match'] if info['match'] else ''} isn't in the app's "
                        "list of recent CricketData results yet. For an older match, search for the teams in Replay."}
    summary = {"id": m["id"], "name": m.get("name"), "date": m.get("date"), "result": m.get("status") or m.get("result"),
               "venue": m.get("venue")}
    if m.get("shortened") or _is_shortened(m["id"]):
        return {**base, "state": "shortened", "match": summary,
                "note": "Shortened by rain: the models are for full-length matches, so this one isn't checked."}
    if not m.get("winner") and "won" not in str(m.get("status") or "").lower():
        return {**base, "state": "not_finished", "match": summary, "note": "This match had no result, so there is nothing to check." if m.get("result") == "no_result" else "Tied, with no Super Over winner given, so there is no winner to check against." if m.get("result") == "tie" else "No result yet."}
    if not live_results.scorecard(m["id"]):
        if not payload.get("fetch"):
            return {**base, "state": "needs_fetch", "match": summary}
        got = live_results.fetch_scorecard(m["id"])
        if not live_results.scorecard(m["id"]):
            return {**base, "state": "error", "match": summary, "note": got.get("error") or "Couldn't get the scorecard."}
    chk = cached_check(app, m["id"])  # fair: never with inputs that already include this match
    if not chk.get("available"):
        return {**base, "state": "unsupported", "match": summary, "note": chk.get("reason") or "This match can't be checked."}
    pct = float(chk["pick_pct"])
    st = live_results.status()
    return {**base, "state": "ok", "match": summary, "check": chk, "calls_left": max(0, st["budget"] - st["hits_today"]),
            "trust": trust_level("win", "innings_break", chk["mode"], pct), "sure_note": _link_note(chk["format"], pct)}


def real_world(app: ModuleType) -> dict[str, Any]:
    """Accuracy → Real-world record: locked predictions of real matches, scored once the result is known."""
    from . import validation

    try:
        hist = app._read_history()
    except Exception:  # noqa: BLE001 - results you typed in are only an extra source
        hist = []
    return validation.report(validation.database_path(), hist)

