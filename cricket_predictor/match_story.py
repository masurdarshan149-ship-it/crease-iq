"""The details of one match in History: what the model said, what went as it said and what didn't, and how the match went.

Opened from the small round icon on a match card. Everything here is a fact from the saves, the scorecard (CricketData) or the
downloaded ball-by-ball files. Nothing is guessed: with no scorecard yet, the player details are simply left out.
"""

from __future__ import annotations

import json
import re
import zipfile
from datetime import timedelta
from typing import Any, Callable

from . import chase_end, live_results, ml_model, tracking

WHEN = {"pre_match": "before the match", "mid_innings": "during the first innings", "innings_break": "at the innings break",
        "chase": "during the chase"}
SMALL = 3  # points: a push smaller than this is not worth a line
MOVES = 12  # saves shown in "How the prediction moved" (the latest ones)
NEAR = {"T20": 10, "ODI": 15}  # runs: a score forecast this close was a good one
CLOSE_CALL = 55  # below this the pick was close to a coin toss
SURE = 65
# (comfortable from, close up to), in runs and in wickets
IN_OVERS = getattr(getattr(tracking, "_LEAGUE", None), "BALLS_PER_OVER", 6) == 6  # The Hundred has no overs
RUNS = {"T20": (30, 10), "ODI": (70, 20)}
WICKETS = (7, 3)
PHASES = {"T20": (("First 6 overs", 0, 6), ("Middle overs", 6, 15), ("Last 5 overs", 15, 20)),
          "ODI": (("First 10 overs", 0, 10), ("Middle overs", 10, 40), ("Last 10 overs", 40, 50)),
          "HUNDRED": (("First 25 balls", 0, 5), ("Middle 50 balls", 5, 15), ("Last 25 balls", 15, 20))}


def _key(team: Any) -> str:
    return ml_model._team_key(str(team or ""))


def _club(name: str) -> str:
    """'Sydney Sixers Women' -> 'Sydney Sixers', where the app does that."""
    return getattr(live_results, "_team", str.strip)(name)


def _s(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _of(team: Any) -> str:
    return f"{team}'" if str(team).endswith("s") else f"{team}'s"


def pick_pct(e: dict[str, Any]) -> int:
    """The percentage on the card: whole numbers, by the page's own rounding rule."""
    chasing = e.get("chasing_win_probability")
    chasing = 50.0 if chasing is None else float(chasing)
    c = int(chasing + 0.5)
    if e.get("type") == "chase" and 0 < chasing < 100:
        c = min(99, max(1, c))
    return 100 - c if e.get("predicted_winner") == e.get("batting_first_team") else c


# ---- the match itself: from a saved scorecard, or from the downloaded ball-by-ball files

def _best(innings: dict[str, Any], bat: list[dict[str, Any]], bowl: list[dict[str, Any]]) -> dict[str, Any]:
    innings["bat"] = sorted(bat, key=lambda b: (-b["r"], b["b"]))[:3]
    innings["bowl"] = [w for w in sorted(bowl, key=lambda w: (-w["w"], w["r"])) if w["w"]][:3]
    innings["players"] = {"bat": bat, "bowl": bowl}
    innings["fours"], innings["sixes"] = sum(b["fours"] for b in bat), sum(b["sixes"] for b in bat)
    return innings


def _from_card(card: dict[str, Any]) -> dict[str, Any] | None:
    n = lambda v: int(v or 0)  # noqa: E731
    out = []
    for inn in (card.get("innings") or [])[:2]:
        if inn.get("runs") is None:
            break
        out.append(_best({"team": inn.get("title") or "", "runs": n(inn["runs"]), "wickets": n(inn.get("wickets")), "overs": inn.get("overs") if IN_OVERS else ""},
                         [{"name": b["name"], "r": n(b.get("r")), "b": n(b.get("b")), "fours": n(b.get("fours")), "sixes": n(b.get("sixes"))}
                          for b in inn.get("batting") or [] if b.get("name")],
                         [{"name": w["name"], "w": n(w.get("w")), "r": n(w.get("r")), "o": str(w.get("o") or "")}
                          for w in inn.get("bowling") or [] if w.get("name")]))
    if not out:
        return None
    status = str(card.get("status") or "")
    return {"innings": out, "winner": card.get("winner") or None, "result": re.sub(r"\bwkts?\b", lambda m: "wickets" if m[0] == "wkts" else "wicket", status),
            "margin": status, "toss": card.get("toss") or "", "venue": card.get("venue") or "", "date": card.get("date") or "",
            "rain": bool(re.search(r"\bDLS?\b|D/L|reduced", status)), "best": [], "phases": [], "source": "scorecard"}


def _innings(inn: dict[str, Any], bpo: int) -> dict[str, Any]:
    bat: dict[str, dict[str, Any]] = {}
    bowl: dict[str, dict[str, Any]] = {}
    phases = {}
    runs = wickets = balls = 0
    stand: dict[str, Any] = {"runs": 0, "pair": set()}
    best_stand = stand
    for over in inn.get("overs", []):
        got = [0, 0]
        for d in over.get("deliveries", []):
            extras = d.get("extras") or {}
            r, total = d["runs"]["batter"], d["runs"]["total"]
            b = bat.setdefault(d["batter"], {"name": d["batter"], "r": 0, "b": 0, "fours": 0, "sixes": 0})
            w = bowl.setdefault(d["bowler"], {"name": d["bowler"], "w": 0, "r": 0, "balls": 0})
            b["r"] += r
            b["b"] += "wides" not in extras
            if not d["runs"].get("non_boundary"):
                b["fours"] += r == 4
                b["sixes"] += r == 6
            w["r"] += r + extras.get("wides", 0) + extras.get("noballs", 0)
            legal = "wides" not in extras and "noballs" not in extras
            w["balls"] += legal
            balls += legal
            runs += total
            got[0] += total
            stand["runs"] += total
            stand["pair"] |= {d["batter"], d["non_striker"]}
            for x in d.get("wickets") or []:
                if x.get("kind") == "retired hurt":
                    continue
                wickets += 1
                got[1] += 1
                w["w"] += x.get("kind") not in ("run out", "retired out", "obstructing the field")
                if stand["runs"] > best_stand["runs"]:
                    best_stand = stand
                stand = {"runs": 0, "pair": set()}
        phases[over["over"]] = got
    if stand["runs"] > best_stand["runs"]:
        best_stand = stand
    for w in bowl.values():
        w["o"] = f"{w['balls']} balls" if bpo != 6 else f"{w['balls'] // 6}{f'.{w_left}' if (w_left := w['balls'] % 6) else ''}"
    out = _best({"team": inn.get("team") or "", "runs": runs, "wickets": wickets, "balls": balls,
                 "overs": f"{balls} balls" if bpo != 6 else f"{balls // 6}{f'.{balls % 6}' if balls % 6 else ''}"}, list(bat.values()), list(bowl.values()))
    out["by_over"] = phases
    out["stand"] = {"runs": best_stand["runs"], "pair": sorted(best_stand["pair"], key=lambda n: -bat.get(n, {"r": 0})["r"])}
    return out


def _from_balls(data: dict[str, Any]) -> dict[str, Any] | None:
    info = data.get("info") or {}
    bpo = int(info.get("balls_per_over") or 6)
    real = [i for i in data.get("innings") or [] if not i.get("super_over")][:2]
    if len(real) < 2:
        return None
    inns = [_innings(i, bpo) for i in real]
    kind = "HUNDRED" if bpo == 5 else "ODI" if int(info.get("overs") or 20) > 20 else "T20"
    phases = []
    for name, lo, hi in PHASES[kind]:
        both = [[sum(v[k] for o, v in i["by_over"].items() if lo <= o < hi) for k in (0, 1)] for i in inns]
        if any(lo <= o < hi for o in inns[1]["by_over"]):
            phases.append({"name": name, "scores": both, "full": all(sum(lo <= o < hi for o in i["by_over"]) == hi - lo for i in inns)})
    o = info.get("outcome") or {}
    winner = o.get("winner") or o.get("eliminator") or o.get("bowl_out")
    by = o.get("by") or {}
    margin = _s(by["runs"], "run") if by.get("runs") else _s(by["wickets"], "wicket") if by.get("wickets") else ""
    toss = info.get("toss") or {}
    return {"innings": inns, "winner": winner, "margin": margin,
            "result": f"{winner} won{' the tie-breaker' if o.get('result') == 'tie' else f' by {margin}' if margin else ''}{' (rain rule)' if o.get('method') else ''}" if winner else "No winner",
            "toss": f"{toss['winner']} won the toss and chose to {'bat' if toss.get('decision') == 'bat' else 'bowl'}" if toss.get("winner") else "",
            "venue": info.get("venue") or "", "date": (info.get("dates") or [""])[0], "rain": bool(o.get("method")),
            "best": info.get("player_of_match") or [], "phases": phases, "source": "balls"}


def _card_for(e: dict[str, Any]) -> dict[str, Any] | None:
    mid = str(e.get("match_id") or "")
    if mid and not mid.startswith("cs:"):
        return live_results.scorecard(mid)
    day = tracking._d(e.get("match_date"))
    teams = {_key(e.get("batting_first_team")), _key(e.get("chasing_team"))}
    slack = 0 if str(e.get("match_key") or "").startswith("m|") else 1
    hits = []
    for cid, raw in live_results._scorecards().items():
        played = tracking._d(raw.get("date"))
        if not day or not played or abs((played - day).days) > slack:
            continue
        card = live_results.scorecard(cid) or {}
        named = {_key(_club(n)) for n in str(card.get("name") or "").split(",")[0].split(" vs ")}
        if named == teams or {_key(i.get("title")) for i in (card.get("innings") or [])[:2]} == teams:
            hits.append((abs((played - day).days), card))
    return min(hits, key=lambda h: h[0])[1] if hits else None


def _file_id(e: dict[str, Any]) -> str | None:
    """The match's number in the downloaded files (also what Replay uses)."""
    mid = str(e.get("match_id") or "")
    if mid.startswith("cs:"):
        return mid[3:]
    from . import replay
    day = tracking._d(e.get("match_date"))
    table = replay._tables() if day else None
    if not table:
        return None
    teams = {_key(e.get("batting_first_team")), _key(e.get("chasing_team"))}
    fmt = "odi" if str(e.get("format") or "").upper() == "ODI" else "t20"
    slack = 0 if str(e.get("match_key") or "").startswith("m|") else 1
    hits = [m for m in table["by_id"].values() if m["format"] == fmt and {_key(m["bat"]), _key(m["chase"])} == teams
            and abs(((tracking._d(m["date"]) or day - timedelta(days=99)) - day).days) <= slack]
    return str(min(hits, key=lambda m: abs((tracking._d(m["date"]) - day).days))["id"]) if hits else None


def _balls_for(file_id: str) -> dict[str, Any] | None:
    for path in tracking._archives():
        try:
            with zipfile.ZipFile(path) as z:
                return _from_balls(json.loads(z.read(f"{file_id}.json")))
        except (OSError, KeyError, ValueError, zipfile.BadZipFile):
            continue
    return None


def match_facts(e: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """(how the match went, its number for Replay). The ball-by-ball file knows more, so it comes first."""
    file_id = _file_id(e)
    facts = _balls_for(file_id) if file_id else None
    if not facts:
        card = _card_for(e)
        facts = _from_card(card) if card else None
    return facts, file_id


def _from_saves(group: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Both scores, from your own live chase saved after the last ball: all there is until a scorecard comes (no players)."""
    last = next((e for e in sorted(group, key=lambda x: str(x.get("timestamp") or ""), reverse=True) if chase_end.saved(e)), None)
    m = re.match(r"\s*(\d+)/(\d+)\s*(?:\(([\d.]+)\))?", str((last or {}).get("chase_score") or ""))
    if not last or not m:
        return None
    end, first = chase_end.saved(last), int(last["target"]) - 1
    broke = next((int(e["wickets"]) for e in group if e.get("stage") == "innings_break" and e.get("wickets")
                  and str(e.get("first_innings_score") or "").split("/")[0] == str(first)), None)
    overs = (m[3] or "").removesuffix(".0") if IN_OVERS else ""
    blank = {"bat": [], "bowl": [], "fours": 0, "sixes": 0, "players": {"bat": [], "bowl": []}}
    return {"innings": [{"team": last.get("batting_first_team"), "runs": first, "wickets": broke, "overs": "", **blank},
                        {"team": last.get("chasing_team"), "runs": int(m[1]), "wickets": int(m[2]), "overs": overs, **blank}],
            "winner": end["winner"], "margin": end["margin"], "result": chase_end.words(end) if end["winner"] else "Scores level",
            "toss": "", "venue": last.get("venue") or "", "date": "", "rain": False, "best": [], "phases": [], "source": "saves"}


# ---- putting it into words

def _size(margin: str, fmt: str) -> str:
    m = re.search(r"(\d+)\s*(run|wk|wicket)", str(margin or ""))
    if not m:
        return ""
    n, (big, small) = int(m[1]), RUNS.get(fmt, RUNS["T20"]) if m[2] == "run" else WICKETS
    return "big" if n >= big else "close" if n <= small else ""


def _find(players: list[dict[str, Any]], name: str) -> dict[str, Any] | None:
    """The player on the scorecard: the same name, or the only one with that surname and first letter."""
    want = name.lower().split()
    same = [p for p in players if p["name"].lower().split() == want]
    near = same or [p for p in players if want and p["name"].lower().split()[-1:] == want[-1:] and p["name"][:1].lower() == want[0][:1]]
    return near[0] if len(near) == 1 else None


def _bat(p: dict[str, Any]) -> str:
    return f"{p['r']} off {p['b']}"


def _bowl(p: dict[str, Any]) -> str:
    return f"{p['w']} for {p['r']}"


def _headline(e: dict[str, Any], status: str, winner: str | None, margin: str) -> dict[str, str]:
    pick, pct = e.get("predicted_winner") or "", pick_pct(e)
    when = WHEN.get(str(e.get("stage") or ("chase" if e.get("type") == "chase" else "")), "")
    said = f"The model gave {pick} {pct}%{f' {when}' if when else ''}"
    won = f"{winner} won{f' by {margin}' if margin else ''}."
    toss_up = pct < CLOSE_CALL
    if status in tracking.NOT_COUNTED:
        why = "this was saved when the result was already in" if status == "late" else "the match never had this score"
        return {"kind": "none", "word": "Not counted", "text": f"{said}, but {why}, so it isn't counted. {won}"}
    if status == "right":
        return {"kind": "right", "word": "Right, but only just" if toss_up else "Right call",
                "text": f"{said}{', close to a coin toss' if toss_up else ''}. {won}"}
    if status == "wrong":
        return {"kind": "wrong", "word": "Wrong, but it was close to a coin toss" if toss_up else "Wrong call", "text": f"{said}. {won}"}
    if status == "finished":
        return {"kind": "none", "word": "Final score", "text": f"This was saved after the last ball, so it isn't a prediction. {won if winner else ''}".strip()}
    return {"kind": "none", "word": "No right or wrong here", "text": f"{said}. The match had no winner to check it against."}


def _points(e: dict[str, Any], status: str, winner: str, margin: str, facts: dict[str, Any] | None) -> tuple[list[str], list[str], list[str]]:
    """(what went as the model said, what went differently, what it couldn't know)"""
    good: list[str] = []
    bad: list[str] = []
    unknown: list[str] = []
    fmt, pct, size = str(e.get("format") or "").upper(), pick_pct(e), None
    bat, chase, pick = e.get("batting_first_team"), e.get("chasing_team"), e.get("predicted_winner")
    size = _size(margin, fmt)
    if status == "right":
        if pct >= SURE and size == "big":
            good.append(f"It was sure of {winner}, and they won comfortably.")
        elif pct >= SURE and size == "close":
            bad.append(f"It was sure of {winner}, but the match went close.")
        elif pct < CLOSE_CALL and size == "close":
            good.append("It said the match was close, and it was.")
        elif pct < CLOSE_CALL and size == "big":
            bad.append(f"It said the match was close, but {winner} won comfortably.")
        elif pct >= SURE:
            good.append(f"It was sure of {winner}, and it was right.")
        elif size == "big":
            good.append(f"It picked {winner}, and they won more easily than {pct}% suggests.")
    elif pct >= SURE:
        bad.append(f"It was sure of {pick}, but {winner} won{' comfortably' if size == 'big' else ' a close one' if size == 'close' else ''}.")
    elif pct < CLOSE_CALL and size == "close":
        good.append("It said the match was close, and it was. It just leaned to the wrong side.")
    else:
        bad.append(f"It leaned to {pick}, but {winner} won{' comfortably' if size == 'big' else ''}.")

    stage, score = e.get("stage"), str(e.get("first_innings_score") or "").split("/")[0]
    why = e.get("why") or {}
    pushes = {**(why.get("factors") or {}), "dew": why.get("dew"), "blend": why.get("blend"), "tilt": why.get("tilt"), "break_model": why.get("break_model")}
    for name, value in pushes.items():
        v = float(value or 0)
        if abs(v) < SMALL:
            continue
        team, n = (bat if v > 0 else chase), _s(int(abs(v) + 0.5), "point")
        if name == "score_vs_par":
            what = f"{_of(bat)} {score}" if stage == "innings_break" else f"{_of(bat)} start"
            line = f"{what} looked {'like a good score' if v > 0 else 'like a low score'} to the model: {n} toward {team}."
        else:
            label = {"team_ratings": "The team ratings", "playing_xi": "The playing XIs", "innings_details": "The innings details you typed",
                     "dew": "Your dew call", "blend": "The chase model", "break_model": "The IPL innings-break model",
                     "tilt": "Recent league results (chasing sides winning more)"}.get(name)
            if not label:
                continue
            line = f"{label} pointed to {team}, by {n}."
        (good if team == winner else bad).append(line)

    pc = e.get("pitch_check") or {}
    if pc.get("status") in ("right", "wrong"):
        diff = int(pc.get("diff") or 0)
        side = f"{pc.get('total')} was {abs(diff)} {'above' if diff > 0 else 'below'} the usual {pc.get('par')} there"
        (good if pc["status"] == "right" else bad).append(
            f"Your pitch call ({str(pc.get('label') or '').lower()}) {'was right' if pc['status'] == 'right' else 'was off'}: {side}.")
    pre = e.get("pre_call") or {}
    if pre.get("team") and pre.get("right") is not None and stage != "pre_match":
        was = int(float(pre.get("pct") or 50) + 0.5)
        (good if pre["right"] else bad).append(f"Before the match it picked {pre['team']} at {was}%.")
        before = was if _key(pre["team"]) == _key(pick) else 100 - was
        if stage == "innings_break" and pct - before >= 8:
            (good if status == "right" else bad).append(f"The first innings took {pick} from {before}% to {pct}%.")

    if facts:
        for side, own in (("batting", 0), ("chasing", 1)):
            for name in (e.get("missing") or {}).get(side) or []:
                b, w = (_find(facts["innings"][i]["players"][k], name) if i < len(facts["innings"]) else None
                        for i, k in ((own, "bat"), (1 - own, "bowl")))
                did = ([f"made {_bat(b)}"] if b and b["r"] >= 25 else []) + ([f"took {_bowl(w)}"] if w and w["w"] >= 2 else [])
                if did:
                    unknown.append(f"{name} {' and '.join(did)}, but had no record in the data, so the model had counted an average newcomer.")
        real = facts["innings"][0]
        if stage == "innings_break" and score.isdigit() and _key(real["team"]) == _key(bat) and int(score) != real["runs"]:
            unknown.append(f"The save has {score} as the first-innings score. The scorecard says {real['runs']}.")
        if facts["rain"]:
            unknown.append("Rain changed the match, so the target was revised.")
    return good, bad, unknown


def _decided(e: dict[str, Any], facts: dict[str, Any], winner: str, loser: str) -> list[str]:
    first, second = facts["innings"][0], facts["innings"][-1]
    if first is second:  # CricketData sometimes has only one innings of a match
        own = _key(first["team"]) == _key(winner)
        return ([f"{first['bat'][0]['name']} made {_bat(first['bat'][0])}, the best for {first['team']}."] if first["bat"] else []) + (
            [f"{first['bowl'][0]['name']} took {_bowl(first['bowl'][0])}, the best bowling for {loser if own else winner}."] if first["bowl"] else [])
    won, lost = (first, second) if _key(first["team"]) == _key(winner) else (second, first)
    out = []
    if e.get("stage") == "mid_innings" and _key(first["team"]) == _key(e.get("batting_first_team")):
        out.append(f"{first['team']} went on from {str(e.get('first_innings_score') or '').split('/')[0]} to {first['runs']}/{first['wickets']}.")
    if won["bat"]:
        out.append(f"{won['bat'][0]['name']} made {_bat(won['bat'][0])}, the best for {winner}.")
    if lost["bowl"]:
        out.append(f"{lost['bowl'][0]['name']} took {_bowl(lost['bowl'][0])}, the best bowling for {winner}.")
    if won is first:
        out.append(f"{loser} {'were all out for' if second['wickets'] >= 10 else 'finished on'} {second['runs']}{'' if second['wickets'] >= 10 else '/' + str(second['wickets'])}"
                   f"{'' if facts['rain'] else f', chasing {first['runs'] + 1}'}.")
    else:
        left = 10 - second["wickets"]
        out.append(f"{winner} got there with {_s(left, 'wicket')} left." if not facts["rain"] else f"{winner} reached the revised target with {_s(left, 'wicket')} left.")
    gaps = [(a[0] - b[0], p["name"], a, b) for p in facts["phases"] if p["full"]
            for a, b in [(p["scores"][0], p["scores"][1]) if won is first else (p["scores"][1], p["scores"][0])]]
    if gaps and max(gaps, key=lambda g: g[0])[0] >= 8:
        gap, name, a, b = max(gaps, key=lambda g: g[0])
        out.append(f"{name}: {winner} {a[0]}/{a[1]}, {loser} {b[0]}/{b[1]}. That was the biggest gap.")
    edge = (won["fours"] * 4 + won["sixes"] * 6) - (lost["fours"] * 4 + lost["sixes"] * 6)
    if abs(edge) >= 12:
        out.append(f"Boundaries: {winner} {_s(won['fours'], 'four')} and {_s(won['sixes'], 'six').replace('sixs', 'sixes')}, "
                   f"{loser} {_s(lost['fours'], 'four')} and {_s(lost['sixes'], 'six').replace('sixs', 'sixes')}.")
    stand = max((i["stand"] | {"team": i["team"]} for i in facts["innings"] if i.get("stand")), key=lambda s: s["runs"], default=None)
    if stand and stand["runs"] >= 50 and len(stand["pair"]) == 2:
        out.append(f"Biggest stand: {stand['runs']} by {' and '.join(stand['pair'])} for {stand['team']}.")
    if lost["bat"] and lost["bat"][0]["r"] >= 40:
        out.append(f"Best for {loser}: {lost['bat'][0]['name']}, {_bat(lost['bat'][0])}.")
    if facts["best"]:
        out.append(f"Player of the match: {' and '.join(facts['best'])}.")
    return out


def _forecast(bat: str, group: list[dict[str, Any]], facts: dict[str, Any] | None, rows: list[dict[str, Any]], again: bool, fmt: str) -> dict[str, Any] | None:
    """The first-innings score the model expected v the score they made, before the match and as the innings went on."""
    first = facts["innings"][0] if facts else None
    made = first["runs"] if first and _key(first["team"]) == _key(bat) else None
    if made is None:  # no scorecard: the total you saved at the break, or the live chase's target
        saved = [e for e in group if _key(e.get("batting_first_team")) == _key(bat)]
        score = next((str(e.get("first_innings_score") or "").split("/")[0] for e in reversed(saved) if e.get("stage") == "innings_break"), "")
        made = int(score) if score.isdigit() else next((int(e["target"]) - 1 for e in saved if e.get("type") == "chase" and e.get("target")), None)
    rows = [r for r in rows if r.get("mid") is not None]
    if made is None or not rows or rows[0]["stage"] != "pre_match":
        return None

    def off(r: dict[str, Any]) -> int:
        return int(made) - int(r["mid"])

    def when(r: dict[str, Any]) -> str:
        if r.get("balls") is None:
            overs = f"{float(r.get('overs') or 0):g}"
            whole, _, part = overs.partition(".")
            at = f"{overs} overs" if IN_OVERS else f"{int(whole) * 5 + int(part or 0)} balls"
        else:
            at = f"{r['balls'] // 6} overs" if IN_OVERS else f"{r['balls']} balls"
        return f"{r['score']} after {at}"

    start, gap, rain = rows[0], off(rows[0]), bool((facts or {}).get("rain"))
    usual, near = int(float(start.get("typical_error") or 0) + 0.5), NEAR.get(fmt, 10)
    inside = start["low"] <= made <= start["high"]
    if rain:
        verdict = "Rain changed the match, so the two can't be compared fairly."
    elif abs(gap) <= near:
        verdict = "Spot on." if not gap else "Very close."
    elif not inside:
        verdict = "A surprise: outside the likely range."
    elif usual and abs(gap) <= usual:
        verdict = "Closer than usual."
    else:
        verdict = "Further off than usual, but inside the likely range." if usual else "Inside the likely range."
    if usual and not rain:
        verdict += f" Before a match, the forecast is about {usual} runs off on average."
    said = "Exactly what it expected" if not gap else f"{_s(abs(gap), 'run')} {'more' if gap > 0 else 'fewer'} than it expected"
    later: list[dict[str, Any]] = []
    for r in rows[1:]:
        row = {"when": when(r), "mid": r["mid"], "off": off(r)}
        later = [x for x in later if x["when"] != row["when"]] + [row]  # the same score saved twice: once
    return {"team": bat, "mid": start["mid"], "low": start["low"], "high": start["high"], "made": int(made), "off": gap, "said": said, "verdict": verdict,
            "later": later, "again": again, "judge": None if rain else "right" if abs(gap) <= near else "wrong" if not inside else None}


def _moves(group: list[dict[str, Any]], winner: str | None) -> list[dict[str, Any]]:
    out = []
    for e in sorted(group, key=lambda x: str(x.get("timestamp") or "")):
        over = chase_end.saved(e)
        score = str(e.get("chase_score") or "") if e.get("type") == "chase" else str(e.get("first_innings_score") or "")
        stage = e.get("stage") or ("chase" if e.get("type") == "chase" else "")
        out.append({"ts": e.get("timestamp"), "stage": "Final score" if over else tracking.STAGES.get(stage, "Saved"),
                    "score": "" if stage == "pre_match" else score, "team": e.get("predicted_winner"), "pct": pick_pct(e),
                    "right": None if over or not winner else _key(e.get("predicted_winner")) == _key(winner)})
    # the same prediction saved again adds nothing, and one final score is enough
    same = lambda a, b: all(a[k] == b[k] for k in ("stage", "score", "team", "pct"))  # noqa: E731
    out = [m for i, m in enumerate(out) if i + 1 == len(out) or not same(m, out[i + 1])]
    last = max((i for i, m in enumerate(out) if m["stage"] == "Final score"), default=None)
    return [m for i, m in enumerate(out) if m["stage"] != "Final score" or i == last]


def tell(main: dict[str, Any], group: list[dict[str, Any]], can_fetch: bool = False, live_margin: str = "",
         forecasts: Callable[[str | None], tuple[list[dict[str, Any]], bool]] | None = None) -> dict[str, Any]:
    """Everything the window shows for one match. main: the save on its card, group: all saves of the match,
    live_margin: "25 runs", from CricketData's list of results. forecasts: the match's score forecasts (webapp)."""
    out_of = main.get("outcome") or {}
    status = str(out_of.get("status") or "waiting")
    if status in ("waiting", "unmatched"):
        raise ValueError("This match has no result yet. The details open once it has one.")
    bat, chase = main.get("batting_first_team") or "", main.get("chasing_team") or ""
    name = lambda t: next((n for n in (bat, chase) if _key(n) == _key(t)), t) if t else None  # noqa: E731
    winner = name(out_of.get("winner"))
    if not winner and status in ("right", "wrong", "finished") and main.get("predicted_winner") in (bat, chase):
        winner = main["predicted_winner"] if status == "right" else None
    if winner not in (bat, chase):
        winner = None
    facts, file_id = match_facts(main)
    scorecard = bool(facts)
    facts = facts or _from_saves(group)
    note = ""
    if facts:
        for inn in facts["innings"]:
            inn["team"] = name(inn["team"])
        facts["winner"] = name(facts["winner"])
        if winner and facts["winner"] and facts["winner"] != winner:  # your result and the scorecard disagree: say so, explain nothing
            note = f"The result in History says {winner} won, but {'the scorecard' if scorecard else 'your live chase'} says {facts['winner']} won."
    end = next((x for x in (chase_end.of(e) for e in group) if x and x.get("winner") == winner), None)
    said = re.search(r"won by (\d+ (?:runs?|wkts?|wickets?))", str(out_of.get("detail") or ""))
    margin = (facts or {}).get("margin") or (end or {}).get("margin") or (said[1] if said else "") or live_margin
    m = re.search(r"\d+ (?:runs?|wkts?|wickets?)", margin)
    margin = re.sub(r"wkt(s?)", r"wicket\1", m[0]) if m and not note else ""
    good, bad, unknown = _points(main, status, winner, margin, None if note else facts) if winner and status in ("right", "wrong") else ([], [], [])
    rows, again = forecasts(file_id) if forecasts and not note else ([], False)
    score = _forecast(bat, group, facts, rows, again, str(main.get("format") or "").upper())
    if score and score["judge"]:
        words = "was close" if score["judge"] == "right" else "was well off"
        (good if score["judge"] == "right" else bad).append(f"The score forecast {words}: it expected {score['mid']} from {bat}, and they made {score['made']}.")
    if winner and not good and not bad and status not in tracking.NOT_COUNTED:
        good.append(f"It picked {winner}, and they won.")
    loser = chase if winner == bat else bat
    if facts and len(facts["innings"]) == 1 and not note:
        note = "CricketData has only the first innings of this match."
    if not scorecard:
        note = (f"{note} " if note else "") + ("No scorecard for this match yet, so the players aren't here. " +
                ("You can get it now." if can_fetch else "They appear once the match is in the downloaded data."))
    shown = None
    if facts:
        shown = {k: facts[k] for k in ("result", "toss", "venue", "date", "phases", "source")}
        shown["innings"] = [{k: i[k] for k in ("team", "runs", "wickets", "overs", "bat", "bowl")} for i in facts["innings"]]
        shown["decided"] = _decided(main, facts, winner, loser) if winner and facts["winner"] == winner else []
    return {"title": [bat, chase], "date": main.get("match_date") or str(main.get("timestamp") or "")[:10], "format": main.get("format"),
            "venue": (shown or {}).get("venue") or main.get("venue") or "", "headline": _headline(main, status, winner, margin),
            "pick": main.get("predicted_winner"), "pct": pick_pct(main), "right": good, "wrong": bad, "unknown": unknown,
            "forecast": score, "why": main.get("why"), "match": shown, "moves": (moves := _moves([e for e in group if not e.get("after_result")] or group, winner))[-MOVES:], "moves_left_out": max(0, len(moves) - MOVES), "replay_id": file_id, "note": note,
            "model_check": bool(main.get("auto"))}
