"""Live predictions from the trained win model.

Loads data/ml/win_model.joblib (trained by scripts/train_win_model.py) and
data/ml/feature_store.json (built by scripts/build_training_data.py), turns a
MatchContext into the same features used in training, and returns a
PredictionResult. Returns None when the model can't be used (files missing,
libraries not installed, or a Test match) so the caller can fall back to the
original formula.
"""

from __future__ import annotations

import functools
import difflib
import json
import os
import threading
from pathlib import Path
from typing import Any

from .ml_features import (
    FORMAT_MAX_BALLS,
    FULL_MEMBERS,
    ELO_START,
    TEAM_NAME_ALIASES,
    VENUE_ALIASES,
    add_derived,
    normalize_name,
    venue_key,
    xi_features,
    xi_recent_form,
    app_lineup,
    app_lineup_known,
    crease_set,
    expected_set,
    xi_death_features,
    competition_group,
)
from .models import MatchContext
from . import ipl_models, kalman, player_ratings
from .once import locked_cache

ROOT = Path(__file__).resolve().parents[1]
MODEL_PATH = ROOT / "data" / "ml" / "win_model.joblib"
STORE_PATH = ROOT / "data" / "ml" / "feature_store.json"

# ---- records you linked yourself: "this squad name is that player in the data" (Find record, on the result)
_LINKS: dict[str, Any] = {"path": None, "data": {}}
_LINKS_LOCK = threading.Lock()


def links_path() -> Path:
    hist = os.environ.get("CRICKET_HISTORY_PATH")
    if hist:  # a test copy keeps its own
        return Path(hist).with_name(Path(hist).stem + "_player_links.json")
    return ROOT / "data" / "player_links.json"


def player_links() -> dict[str, dict[str, str]]:
    """{normalized squad name: {"name": squad name, "id": Cricsheet id}}, read once and kept until you change it."""
    path = links_path()
    if _LINKS["path"] != path:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        _LINKS.update(path=path, data=data if isinstance(data, dict) else {})
    return _LINKS["data"]


def set_player_link(name: str, pid: str | None) -> None:
    """Link a squad name to a player in the data (pid), or remove the link (pid None)."""
    with _LINKS_LOCK:
        data = dict(player_links())
        key = normalize_name(name)
        if pid:
            data[key] = {"name": name, "id": pid}
        else:
            data.pop(key, None)
        path = links_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
        _LINKS.update(path=path, data=data)


def linked_id(name: str) -> str | None:
    link = player_links().get(normalize_name(name))
    return link.get("id") if isinstance(link, dict) else None


def record_candidates(name: str, team_name: str | None = None, limit: int = 8) -> list[dict[str, Any]]:
    """Players in the data who could be this squad name: same surname first, then close spellings. Each with
    T20 / ODI matches, when they last played and their teams, so you can tell which one is right."""
    loaded = load_store()
    if not loaded:
        return []
    store = loaded["store"]
    parts = [p for p in name.replace(".", " ").split() if p]
    if not parts:
        return []
    ids: list[str] = list(loaded["by_last"].get(normalize_name(parts[-1]), []))
    for alias in _aliases(name):
        ids += loaded["by_name"].get(normalize_name(alias), [])
    if len(ids) < limit:  # a spelling that differs ("Tribe" / "Tribes"): the closest names in the data
        names = store["player_names"]
        close = set(difflib.get_close_matches(name, list(names.values()), n=limit, cutoff=0.75))
        ids += [pid for pid, n in names.items() if n in close]
    team = _team_key(team_name) if team_name else None
    teams_of = store.get("player_teams", {})
    seen, out = set(), []
    for pid in ids:
        if pid in seen:
            continue
        seen.add(pid)
        matches = {fam: int(store["players"][fam][pid].get("matches", 0)) for fam in FORMAT_MAX_BALLS if pid in store["players"].get(fam, {})}
        if not matches:
            continue
        played = list(teams_of.get(pid, []))
        out.append({"id": pid, "name": store["player_names"].get(pid, pid), "matches": matches,
                    "last": store["player_last_seen"].get(pid), "teams": played[:4], "for_team": bool(team and team in played)})
    first = normalize_name(parts[0])[:1]
    # played for this team first, then the same first initial, then the most recent and most experienced
    out.sort(key=lambda c: (c["last"] or "", sum(c["matches"].values())), reverse=True)
    out.sort(key=lambda c: (not c["for_team"], normalize_name(c["name"])[:1] != first))
    return out[:limit]


# Cricsheet spellings that the simple initials rule can't derive
MANUAL_NAME_ALIASES: dict[str, list[str]] = {
    "Virat Kohli": ["V Kohli"],
    "Rohit Sharma": ["RG Sharma"],
    "Surya Kumar Yadav": ["SA Yadav", "SK Yadav"],
    "Suryakumar Yadav": ["SA Yadav"],
    "Ruturaj Gaikwad": ["RD Gaikwad"],
    "Yashasvi Jaiswal": ["YBK Jaiswal"],
    "Phil Salt": ["PD Salt"],
    "Jasprit Bumrah": ["JJ Bumrah"],
    "Hardik Pandya": ["HH Pandya"],
    "Rishabh Pant": ["RR Pant"],
    "Mitchell Starc": ["MA Starc"],
    "Jos Buttler": ["JC Buttler"],
    "Travis Head": ["TM Head"],
    "Pat Cummins": ["PJ Cummins"],
    "Josh Hazlewood": ["JR Hazlewood"],
    "Shreyas Iyer": ["SS Iyer"],
    "Nitish Kumar Reddy": ["Nithish Kumar Reddy", "K Nitish Kumar Reddy"],
    "Varun Chakaravarthy": ["CV Varun"],
    "Varun Chakravarthy": ["CV Varun"],
    "Wanindu Hasaranga": ["PWH de Silva"],
    "Prabhsimran Singh": ["P Simran Singh"],
    "Kusal Mendis": ["BKG Mendis"],
    "Kamindu Mendis": ["PHKD Mendis"],
    "Kusal Perera": ["MDKJ Perera"],
    "Salman Agha": ["Agha Salman"],
    "Litton Das": ["Liton Das"],
    "Najmul Hossain Shanto": ["Nazmul Hossain Shanto"],
    "Mohammad Shami": ["Mohammed Shami"],
    "Sai Kishore": ["R Sai Kishore"],
    "Shahbaz Ahamad": ["Shahbaz Ahmed"],
    "Dushmantha Chameera": ["PVD Chameera"],
    "Rassie van der Dussen": ["HE van der Dussen"],
    # found missing in the Dec 2026 player audit (squad spelling v Cricsheet's)
    "Avishka Fernando": ["WIA Fernando"],
    "Hassan Ali": ["Hasan Ali"],
    "Ebadot Hossain": ["Ebadat Hossain"],
    "Naim Sheikh": ["Mohammad Naim"],
    "Digvesh Singh": ["DS Rathi"],
    "Digvesh Rathi": ["DS Rathi"],
    "Gus Atkinson": ["AAP Atkinson"],
    "Ollie Robinson": ["OE Robinson"],  # England's seamer (Sussex), not OG Robinson of Durham
    "Aman Khan": ["Aman Hakim Khan"],
    "Mehidy Hasan Miraz": ["Mehedi Hasan Miraz"],
}
NAME_SUFFIXES = {"jr", "jnr", "junior", "sr", "snr", "senior"}  # "Mohammad Wasim Jr" is "Mohammad Wasim" in Cricsheet

_TEAM_LOOKUP = {normalize_name(a): canonical for canonical, aliases in TEAM_NAME_ALIASES.items() for a in aliases}


@locked_cache  # one shared load even when several requests ask at once (see once.py)
def load_store() -> dict[str, Any] | None:
    """Just the feature store (team ratings, player stats, results) and the name look-ups - no model.

    Loading the model means importing LightGBM / scikit-learn, about 3.5 s on a cold start. The home page (team cards,
    squads, scorecard) only needs this store, so it no longer waits for that.
    """
    if not MODEL_PATH.exists() or not STORE_PATH.exists():
        return None
    store = json.loads(STORE_PATH.read_text(encoding="utf-8"))
    by_name: dict[str, list[str]] = {}
    by_surname: dict[str, list[tuple[str, str]]] = {}  # surname -> [(initials, id)]
    by_last: dict[str, list[str]] = {}  # last word of the name -> ids (the "same surname in this team" step)
    for pid, name in store["player_names"].items():
        by_name.setdefault(normalize_name(name), []).append(pid)
        tokens = name.split()
        if tokens:
            by_last.setdefault(normalize_name(tokens[-1]), []).append(pid)
        # Cricsheet style "MS Dhoni", "Q de Kock": leading all-caps token = initials
        if len(tokens) >= 2 and tokens[0].isupper() and tokens[0].isalpha() and len(tokens[0]) <= 4:
            by_surname.setdefault(normalize_name(" ".join(tokens[1:])), []).append((tokens[0], pid))
    return {"store": store, "by_name": by_name, "by_surname": by_surname, "by_last": by_last}


@locked_cache
def _load() -> dict[str, Any] | None:
    """Model + feature store (what a prediction needs)."""
    base = load_store()
    if not base:
        return None
    try:
        import joblib  # noqa: F401  (also pulls in lightgbm when unpickling)

        bundle = joblib.load(MODEL_PATH)
    except Exception:  # missing libraries or incompatible pickle
        return None
    return {**base, "bundle": bundle}


MODEL_LABELS = {
    "ensemble_lr_lgbm": "LightGBM + logistic regression",
    "lightgbm": "LightGBM",
    "lightgbm_calibrated": "LightGBM (calibrated)",
    "logistic_regression": "logistic regression",
}


def is_available() -> bool:
    return _load() is not None


def model_info() -> dict[str, Any] | None:
    loaded = _load()
    if not loaded:
        return None
    bundle = loaded["bundle"]
    return {
        "chosen": bundle.get("chosen"),
        "trained_at": bundle.get("trained_at"),
        "data_through": bundle.get("data_through"),
        "test_metrics": bundle.get("test_metrics"),
    }


def _aliases(full_name: str) -> list[str]:
    parts = [p for p in full_name.replace(".", " ").split() if p]
    aliases = [full_name, *MANUAL_NAME_ALIASES.get(full_name, [])]
    if len(parts) > 2 and parts[-1].lower() in NAME_SUFFIXES:  # drop "Jr" / "Sr"
        parts = parts[:-1]
        aliases.append(" ".join(parts))
    if len(parts) >= 2:
        surname = parts[-1]
        aliases.append(f"{''.join(p[0] for p in parts[:-1])} {surname}")
        aliases.append(f"{parts[0][0]} {surname}")
    return aliases


def _resolve_player(name: str, fam: str, loaded: dict[str, Any], team: str | None = None) -> dict[str, Any] | None:
    pid = _resolve_id(name, fam, loaded, team)
    return loaded["store"]["players"][fam][pid] if pid is not None else None


def resolve_id(name: str, fam: str, team_name: str | None = None) -> str | None:
    loaded = load_store()
    if not loaded or fam not in FORMAT_MAX_BALLS:
        return None
    return _resolve_id(name, fam, loaded, _team_key(team_name) if team_name else None)


def _initials_fit(first: str, cricsheet_name: str) -> bool:
    """Could this squad first name be the person behind this Cricsheet name? "Thomas" fits "THS Rew" and "Charith"
    fits "KIC Asalanka" (the initial is among the initials); "Zak" doesn't fit "AM Tribe" (Asa, his brother)."""
    tokens = cricsheet_name.split()[:-1]  # everything before the surname
    first = normalize_name(first)
    if not tokens or not first:
        return False
    spelled = [normalize_name(t) for t in tokens if not (t.isupper() and t.isalpha() and len(t) <= 6)]
    if spelled:  # given names written out ("M Prasidh Krishna"): the squad's first name must be one of them
        return any(sp.startswith(first) or first.startswith(sp)  # "Tom" / "Thomas" style short forms
                   or difflib.SequenceMatcher(None, first, sp).ratio() >= 0.75 for sp in spelled)  # "Aamir" / "Aamer"
    return first[0].upper() in tokens[0]  # initials only ("CBRLS Kumara" for Lahiru)


def _resolve_id(name: str, fam: str, loaded: dict[str, Any], team: str | None = None) -> str | None:
    """The Cricsheet id for a squad name, in this format. The person is worked out once from all formats together
    (so a name is never one player in T20 and another in ODI) and returned only if they have a record in `fam`;
    otherwise None (new in this format). Dec 2026 player audit."""
    pid = _identify(name, loaded, team)
    return pid if pid is not None and pid in loaded["store"]["players"][fam] else None


REGISTER_PATH = ROOT / "data" / "register" / "people.csv"  # Cricsheet's player register (scripts/download_data.py)
_REGISTER: dict[str, Any] = {"mtime": None, "ids": {}}


def cricinfo_to_cricsheet(cricinfo_id: str | int | None) -> str | None:
    """The Cricsheet id for a Cricinfo player id (from the squad page's player links), or None if unknown."""
    if not cricinfo_id:
        return None
    try:
        mtime = REGISTER_PATH.stat().st_mtime
    except OSError:
        return None
    if _REGISTER["mtime"] != mtime:
        import csv

        ids: dict[str, str] = {}
        try:
            with REGISTER_PATH.open(encoding="utf-8", newline="") as fh:
                for row in csv.DictReader(fh):
                    for col in ("key_cricinfo", "key_cricinfo_2", "key_cricinfo_3"):
                        if row.get(col):
                            ids[row[col].strip()] = row["identifier"].strip()
        except (OSError, ValueError, KeyError):
            ids = {}
        _REGISTER.update(mtime=mtime, ids=ids)
    return _REGISTER["ids"].get(str(cricinfo_id).strip())


NEWCOMER = "new"  # a link meaning "nobody in the data is this player" (Player check: Not this player)


def _identify(name: str, loaded: dict[str, Any], team: str | None = None) -> str | None:
    return _identify_how(name, loaded, team)[0]


def identify(name: str, team_name: str | None = None) -> tuple[str | None, str]:
    """(Cricsheet id or None, how it was found) for the Player check. How: linked, newcomer (you said not this
    player), exact, spelling (an alias or close spelling), initials (surname + first initial at this team),
    surname (the only teammate with that surname), other_team (someone who never played for this team), none."""
    loaded = load_store()
    if not loaded:
        return None, "none"
    return _identify_how(name, loaded, _team_key(team_name) if team_name else None)


def _identify_how(name: str, loaded: dict[str, Any], team: str | None = None) -> tuple[str | None, str]:
    store = loaded["store"]
    t20, odi = store["players"].get("t20", {}), store["players"].get("odi", {})
    table = loaded.get("all_players")
    if table is None:  # every player in any format, with their matches over both (made once)
        table = {pid: {"matches": t20.get(pid, {}).get("matches", 0) + odi.get(pid, {}).get("matches", 0)}
                 for pid in set(t20) | set(odi)}
        loaded["all_players"] = table
    teams_of = store.get("player_teams", {})

    # Exact Cricsheet spelling first (squads built from match data use these names), but only if that
    # player actually played for this team: "Rohit Sharma" is also the exact name of an Indonesia player,
    # while India's Rohit is "RG Sharma" in Cricsheet.
    linked = linked_id(name)  # you linked this name yourself (Find record): that decides it
    if linked == NEWCOMER:
        return None, "newcomer"
    if linked:
        return (linked, "linked") if linked in table else (None, "none")

    # this season's IPL squads carry each player's record (ipl_squads.py), so a move to another side can't lose it
    from . import ipl_squads
    squad = _season_squad(team)
    listed = normalize_name(name) in squad
    if listed and squad[normalize_name(name)] in table:
        return squad[normalize_name(name)], "squad"
    found, how = _identify_by_name(name, loaded, team, table)
    if listed and found:  # no matches in the data when the list was made: a record counts only if it has since played
        # for this side ("Pratyush Kumar" is not RCB's old P Kumar, Praveen)
        if team not in teams_of.get(found, []) or store["player_last_seen"].get(found, "")[:4] < str(ipl_squads.SEASON):
            return None, "none"
    return found, how


_SEASON_SQUADS: dict[str, dict[str, str | None]] = {}


def _season_squad(team: str | None) -> dict[str, str | None]:
    """{normalized name: Cricsheet id or None} for an IPL side this season; {} for any other team."""
    if not _SEASON_SQUADS:
        from . import ipl_squads

        out: dict[str, dict[str, str | None]] = {}
        for code, rows in ipl_squads.SQUADS.items():
            side = out[_team_key(ipl_squads.NAMES[code])] = {normalize_name(n): pid for n, _, pid, _ in rows}
            side.update({normalize_name(other): side[normalize_name(n)] for other, n in ipl_squads.ALSO.items() if normalize_name(n) in side})
        _SEASON_SQUADS.update(out)
    return _SEASON_SQUADS.get(team or "", {})


def _identify_by_name(name: str, loaded: dict[str, Any], team: str | None, table: dict[str, Any]) -> tuple[str | None, str]:
    store = loaded["store"]
    teams_of = store.get("player_teams", {})
    joined = {pid for pid in _season_squad(team).values() if pid}  # in this side's squad now, even if yet to play for it

    def plays_for(pid: str) -> bool:
        return pid in joined or team in teams_of.get(pid, [])

    exact = [pid for pid in loaded["by_name"].get(normalize_name(name), [])
             if pid in table and name == store["player_names"].get(pid)]
    exact_for_team = [pid for pid in exact if team is None or plays_for(pid)]
    if exact_for_team:
        return max(exact_for_team, key=lambda pid: (table[pid].get("matches", 0), store["player_last_seen"].get(pid, ""))), "exact"

    def best(ids: list[str]) -> str | None:
        ids = [pid for pid in ids if pid in table]
        if not ids:
            return None
        # Prefer someone who has played for this team, then the most experienced
        return max(ids, key=lambda pid: (plays_for(pid), table[pid].get("matches", 0), store["player_last_seen"].get(pid, "")))

    # Each step below prefers a player who has played for this team; a match from another team is
    # only kept as a fallback, in case nothing better turns up.
    fallback: str | None = None

    def for_team(pid: str | None) -> bool:
        return pid is not None and (team is None or plays_for(pid))

    for alias in _aliases(name):
        found = best(loaded["by_name"].get(normalize_name(alias), []))
        if for_team(found):
            return found, ("exact" if store["player_names"].get(found) == name else "spelling")
        fallback = fallback or found
    from_alias = fallback is not None  # a spelled-out alias is better evidence than a shared initial

    # Same surname and same first initial ("Rajat Patidar" -> "RM Patidar")
    parts = [p for p in name.replace(".", " ").split() if p]
    if len(parts) >= 2:
        first_initial = parts[0][0].upper()
        surnames = {" ".join(parts[i:]) for i in range(1, len(parts))}
        ids = [
            pid
            for surname in surnames
            for initials, pid in loaded["by_surname"].get(normalize_name(surname), [])
            if initials[0] == first_initial
        ]
        found = best(ids)
        if for_team(found):
            return found, "initials"
        rivals = {pid for pid in ids if pid in table}
        if team and store.get("team_types", {}).get(team) == "club":  # an IPL squad: someone who has played IPL
            types = store.get("team_types", {})                       # ("Prashant Solanki" is CSK's PH, not PI)
            rivals = {pid for pid in rivals if any(types.get(t) == "club" for t in teams_of.get(pid, []))} or rivals
            found = best(list(rivals)) if rivals else found
        if not from_alias and len(rivals) > 1:
            found = None  # two other-team players fit the initial ("Ollie Robinson": OE or OG): can't tell which
        fallback = fallback or found

        # Last resort: a player who played for THIS team with the same surname,
        # accepted only if exactly one such player exists ("Charith Asalanka" -> "KIC Asalanka")
        if team:
            last = normalize_name(parts[-1])
            first = normalize_name(parts[0])
            # (a look-up made once when the data loads: scanning every name here cost about 2 ms per new player,
            # over a second each time the page opened)
            same_team = [pid for pid in loaded["by_last"].get(last, []) if pid in table and plays_for(pid)]
            # only someone whose initials fit: the only Tribe who played for England is Asa, but that doesn't make
            # "Zak Tribe" Asa (Dec 2026 player audit: brothers Tribe and Rew, K / N Pooran, Aman / Sarfaraz Khan)
            same_team = [pid for pid in same_team if _initials_fit(parts[0], store["player_names"][pid])]
            with_first = [pid for pid in same_team if first in normalize_name(store["player_names"][pid])]
            for group in (with_first, same_team):
                if len(group) == 1:
                    return group[0], "surname"
    # A namesake who only ever played for associate national sides (e.g. "Naman Tiwari" of Cyprus for an
    # uncapped IPL player) is almost certainly someone else: better to treat the player as a newcomer. League and
    # county sides count as real cricket (until Dec 2026 they counted as associates, so county-only players such as
    # Eddie Jack, Dan Lawrence or Mir Hamza got no record at all).
    if fallback and team:
        types = store.get("team_types", {})
        played = teams_of.get(fallback, [])
        if played and all(types.get(t) not in ("club", "league") and t not in FULL_MEMBERS for t in played):
            return None, "none"
        # someone who played for a different IPL side in its latest season is in that squad, not this one
        # ("Mangesh Yadav" of RCB is not LSG's Mayank, MP Yadav)
        if types.get(team) == "club" and _current_club(loaded).get(fallback, team) != team:
            # unless that squad lists them under this very name: the same person at another side (a trade, or a match
            # saved last season, "Akash Deep" of KKR)
            club = _current_club(loaded).get(fallback)
            if _season_squad(club).get(normalize_name(name)) == fallback:
                return fallback, "other_team"
            return None, "none"
    return fallback, ("other_team" if fallback else "none")


def _current_club(loaded: dict[str, Any]) -> dict[str, str]:
    """{player id: the IPL-type side they are with: this season's squads, or who they have played for this season; in a
    side with no list, its latest season} (made once per load)."""
    got = loaded.get("current_club")
    if got is None:
        store = loaded["store"]
        types = store.get("team_types", {})
        from . import ipl_squads

        got = {pid: team for team in (_team_key(n) for n in ipl_squads.NAMES.values()) for pid in _season_squad(team).values() if pid}
        for team, recent in store.get("team_recent", {}).items():
            if types.get(team) != "club":
                continue
            rows = [e for fam in ("t20", "odi") for e in recent.get(fam, [])]
            if not rows:
                continue
            year = max(e["date"][:4] for e in rows)
            if _season_squad(team) and year < str(ipl_squads.SEASON):  # last season's side: those not in a squad now are free
                continue
            for e in rows:
                if e["date"][:4] == year:
                    for pid in e["xi"]:
                        got[pid] = team
        loaded["current_club"] = got
    return got


def venue_catalog(kind: str) -> dict[str, dict[str, Any]]:
    """Every ground in the data: kind is 'club' (IPL) or 'international'."""
    loaded = load_store()
    if not loaded:
        return {}
    return loaded["store"].get("venue_catalog", {}).get(kind, {})


def preset_venue_key(venue_name: str, city: str) -> list[str]:
    """Catalogue keys a hand-entered app venue corresponds to (its name plus known aliases)."""
    return [venue_key(n, city) for n in [venue_name, *VENUE_ALIASES.get(venue_name, [])]]


def venue_average(venue_name: str, city: str, fam: str, team_type: str, key: str | None = None) -> dict[str, Any] | None:
    """Recent first-innings average for an app venue, using the model's own definition.

    Returns {"avg", "n", "last"}; n == 0 means no recent matches here, so the
    recent format average is used. None if the feature store isn't available.
    """
    loaded = load_store()
    if not loaded or fam not in FORMAT_MAX_BALLS:
        return None
    group = f"{fam}|{team_type}"
    store = loaded["store"]
    table = store.get("venue_recent", {}).get(group, {})
    keys = [key] if key else preset_venue_key(venue_name, city)
    candidates = [(k, table[k]) for k in keys if k in table]
    ipl = group == "t20|club" and ipl_models.ready()  # the IPL's averages keep up with its scoring (ipl_models.py)
    if candidates:
        name, best = max(candidates, key=lambda c: (c[1].get("n", 0), c[1].get("last", "")))
        return {"avg": ipl_models.ground(name) if ipl else best["avg"], "n": best["n"], "last": best.get("last"),
                **({"raised": True} if ipl else {"raw": best.get("raw_mean")})}
    fallback = ipl_models.ground(None) if ipl else store.get("group_recent", {}).get(group)
    return {"avg": fallback, "n": 0, "last": None} if fallback else None


@functools.lru_cache(maxsize=4096)  # (History asks a quarter of a million times)
def _team_key(name: str) -> str:
    return _TEAM_LOOKUP.get(normalize_name(name), name)


def _balls_from_overs(overs: float, max_balls: int) -> int:
    whole = int(overs)
    part = int(round((overs - whole) * 10))
    return max(0, min(max_balls, whole * 6 + min(part, 5)))


def _xi_form(names: list[str], fam: str, loaded: dict[str, Any], team: str | None) -> dict[str, float]:
    """Recent form (last 10 innings / spells) of an XI, from the same table the Form tab shows."""
    from . import insights  # imported here: insights imports this module

    table = (insights._load() or {}).get("form", {})
    bats, bowls = [], []
    for name in names:
        pid = _resolve_id(name, fam, loaded, team)
        entry = table.get(pid, {}).get(fam, {}) if pid else {}
        bats.append(entry.get("bat"))
        bowls.append(entry.get("bowl"))
    return xi_recent_form(bats, bowls, fam)


def build_features(context: MatchContext) -> tuple[dict[str, Any], dict[str, Any]] | None:
    loaded = _load()
    fam = context.format
    if not loaded or fam not in FORMAT_MAX_BALLS:
        return None
    store = loaded["store"]
    max_balls = FORMAT_MAX_BALLS[fam]
    bat_name = _team_key(context.batting_first_team.name)
    chase_name = _team_key(context.chasing_team.name)
    elo_table = store["elo"][fam]
    team_types = store.get("team_types", {})
    is_club = int(team_types.get(bat_name) == "club" or team_types.get(chase_name) == "club")

    bat_stats = [_resolve_player(p.name, fam, loaded, bat_name) for p in context.batting_first_team.players]
    chase_stats = [_resolve_player(p.name, fam, loaded, chase_name) for p in context.chasing_team.players]
    bat_xi = xi_features(bat_stats, fam)
    chase_xi = xi_features(chase_stats, fam)
    pratings = player_ratings.for_xis([_resolve_id(p.name, fam, loaded, bat_name) for p in context.batting_first_team.players],
                                      [_resolve_id(p.name, fam, loaded, chase_name) for p in context.chasing_team.players], fam)
    bat_form = _xi_form([p.name for p in context.batting_first_team.players], fam, loaded, bat_name)
    chase_form = _xi_form([p.name for p in context.chasing_team.players], fam, loaded, chase_name)

    balls = _balls_from_overs(context.overs_faced, max_balls)
    wickets = max(0, min(10, context.wickets_lost))
    if wickets >= 10:
        balls = balls or max_balls
    runs = max(0, context.first_innings_score)
    row = {
        "is_odi": int(fam == "odi"),
        "is_club": is_club,
        "is_ipl": is_club,  # the app's franchise teams are all IPL sides
        "balls_left_frac": round((max_balls - balls) / max_balls, 4),
        "runs": runs,
        "wickets": wickets,
        "run_rate": round(runs * 6 / balls, 3) if balls else 0.0,
        "venue_avg": float(context.pitch_report.average_first_innings_score),
        "elo_diff": elo_table.get(bat_name, ELO_START) - elo_table.get(chase_name, ELO_START),
        # team strength the win / chase models use: Kalman rating gap + uncertainty as of today (kalman.py)
        **dict(zip(("kal_diff", "kal_unc"), kalman.gap(fam, bat_name, chase_name))),
        "bat_xi_bat": bat_xi["bat"], "bat_xi_bowl_econ": bat_xi["bowl_econ"], "bat_xi_exp": bat_xi["exp"],
        "chase_xi_bat": chase_xi["bat"], "chase_xi_bowl_econ": chase_xi["bowl_econ"], "chase_xi_exp": chase_xi["exp"],
        **pratings,
        "bat_xi_form_bat": bat_form["bat"], "bat_xi_form_econ": bat_form["econ"],
        "chase_xi_form_bat": chase_form["bat"], "chase_xi_form_econ": chase_form["econ"],
    }
    # home advantage and how often batting first wins at this ground (same definitions as training)
    venue = getattr(context, "venue", None) or {}
    vkey = venue.get("key")
    group = competition_group(fam, "club" if is_club else "international", [bat_name, chase_name])
    bf = store.get("venue_bf", {}).get(f"{group}|{vkey}") if vkey else None
    venue_bf_rate = round((bf[0] + 5.0) / (bf[1] + 10.0), 3) if bf else 0.5

    def is_home(team: str) -> int:
        if not vkey:
            return 0
        if is_club:
            return 0  # IPL "home grounds" didn't help on the three-season backtest; internationals only
        from .venue_countries import country_for
        return int(country_for(venue.get("name", ""), venue.get("city", ""), None) == team)

    crease = (getattr(context, "crease", None) or {})
    set_table = store.get("crease_set_expect", {})

    def known(side_rows, names, stats):
        """[(stats, balls)] for the batters the user said are in (only XI members count)."""
        picked = []
        for r in side_rows or []:
            if r["name"] in names:
                picked.append((stats[names.index(r["name"])], r.get("balls")))
        return picked

    bat_names = [p.name for p in context.batting_first_team.players]
    chase_names = [p.name for p in context.chasing_team.players]

    def in_order(names, stats, wanted):
        """The XI's stats in the batting order the user set (None: they didn't, so the model guesses it)."""
        if not wanted:
            return stats, False
        pos = {n: i for i, n in enumerate(wanted)}
        idx = sorted(range(len(names)), key=lambda i: (pos.get(names[i], len(pos)), i))
        return [stats[i] for i in idx], True

    order = getattr(context, "order", None) or {}
    bat_line, bat_ordered = in_order(bat_names, bat_stats, order.get("bat"))
    chase_line, chase_ordered = in_order(chase_names, chase_stats, order.get("chase"))
    bat_known = known(crease.get("bat"), bat_names, bat_stats)
    if bat_known:
        lineup = app_lineup_known(bat_line, [s for s, _ in bat_known], wickets, fam, bat_ordered)
    else:
        lineup = app_lineup(bat_line, wickets, fam, bat_ordered)
    row["bat_crease"], row["bat_next3"] = lineup["crease"], lineup["next3"]
    balls_known = [b for _, b in bat_known if b is not None]
    row["bat_crease_set"] = (crease_set(balls_known) if len(balls_known) == 2
                             else expected_set(set_table, fam, balls, wickets))
    row["_chase_known"] = known(crease.get("chase"), chase_names, chase_stats)
    row["_set_table"] = set_table
    # death-overs hitting and bowling of both XIs (same per-player phase totals the Phases tab shows)
    from . import insights
    ph = (insights._load() or {}).get("phase_stats", {}).get(fam, {})
    bd = xi_death_features([ph.get(_resolve_id(p.name, fam, loaded, bat_name)) for p in context.batting_first_team.players], fam)
    cd = xi_death_features([ph.get(_resolve_id(p.name, fam, loaded, chase_name)) for p in context.chasing_team.players], fam)
    row.update({"bat_xi_death_sr": bd["sr"], "bat_xi_death_econ": bd["econ"], "chase_xi_death_sr": cd["sr"], "chase_xi_death_econ": cd["econ"]})
    row["home_diff"] = is_home(bat_name) - is_home(chase_name)
    row["venue_bf_rate"] = venue_bf_rate
    # in batting order (the user's if set, flagged by _ordered; else XI order and the model sorts by usual position)
    row["_chase_stats"], row["_chase_ordered"] = chase_line, chase_ordered  # the chase model works out who's in from this
    row["_bat_stats"], row["_bat_known"], row["_bat_ordered"] = bat_line, bat_known, bat_ordered  # par-by-wickets grid
    add_derived(row)
    meta = {
        "balls": balls,
        "max_balls": max_balls,
        "bat_elo": elo_table.get(bat_name), "chase_elo": elo_table.get(chase_name),
        "bat_matched": sum(s is not None for s in bat_stats), "bat_total": len(bat_stats),
        "chase_matched": sum(s is not None for s in chase_stats), "chase_total": len(chase_stats),
        # who has no record (counted as an average player) and whose record you linked yourself, per side
        "bat_missing": [p.name for p, s in zip(context.batting_first_team.players, bat_stats) if s is None],
        "chase_missing": [p.name for p, s in zip(context.chasing_team.players, chase_stats) if s is None],
        "bat_linked": [p.name for p in context.batting_first_team.players if linked_id(p.name)],
        "chase_linked": [p.name for p in context.chasing_team.players if linked_id(p.name)],
    }
    return row, meta


def predict_probability(rows: list[dict[str, Any]]) -> list[float]:
    """Batting-first win probability (0-1) for each feature row."""
    loaded = _load()
    if not loaded:
        raise RuntimeError("ML model not available")
    # IPL rows go to the IPL's own copy (ipl_models.py); T20 internationals and ODIs keep this one
    return ipl_models.answer("win", loaded["bundle"], rows, add_derived, _bundle_probability)


CHALLENGER_PATH = ROOT / "data" / "ml" / "challenger" / "win_model.joblib"  # a trial model, scored alongside (never shown)
_CHALLENGER: dict[str, Any] = {"stamp": None, "bundle": None}


def _challenger() -> dict[str, Any] | None:
    try:
        st = CHALLENGER_PATH.stat()
    except OSError:
        return None
    stamp = (st.st_mtime_ns, st.st_size)
    if _CHALLENGER["stamp"] != stamp:
        try:
            import joblib

            bundle = joblib.load(CHALLENGER_PATH)
        except Exception:  # noqa: BLE001 - a broken trial model is simply not used
            bundle = None
        _CHALLENGER.update(stamp=stamp, bundle=bundle)
    return _CHALLENGER["bundle"]


def challenger_info() -> dict[str, Any] | None:
    """The trial model's version (Real-world record compares it with the app's model on the same future matches)."""
    bundle = _challenger()
    if not bundle:
        return None
    from . import validation

    return {"trained_at": bundle.get("trained_at"), "chosen": bundle.get("chosen"), "label": bundle.get("label"),
            "file": validation.file_hash(CHALLENGER_PATH)}


def challenger_probability(context: MatchContext) -> float | None:
    """The trial model's batting-first win probability for this match state, or None (no trial model, or it needs
    inputs this app's feature builder doesn't make)."""
    got = _challenger_row(context)
    return _bundle_probability(got[0], [got[1]])[0] if got else None


# The new model is shown for T20 internationals (settings "model.trial_t20i"; Batch 17 final comparison, approved
# 21 Dec 2026): on 2022 - Nov 2026 unseen T20Is, before the match 70.3% -> 72.0% right (log loss better 5/5 seasons),
# innings break log loss better 5/5. IPL, ODIs and club T20s keep the previous model (gain not proven there).
TRIAL_LABEL = "new T20I model"


def trial_applies(row: dict[str, Any]) -> bool:
    """A men's T20 international (not IPL, not a club league, not an ODI) with the switch on and the model present."""
    from . import settings

    return (not row.get("is_odi") and not row.get("is_ipl") and not row.get("is_club")
            and settings.trial_t20i() and _challenger() is not None)


def production_probability(context: MatchContext) -> float | None:
    """The previous (production) win model's own batting-first chance, kept in the real-world record next to the new
    model's own number whichever one is shown (Batch 18), so the two are compared on the same real matches."""
    built = build_features(context)
    return predict_probability([built[0]])[0] if built else None


def _challenger_row(context: MatchContext, built: Any = None) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """(trial bundle, its input row) for this match state, or None."""
    bundle = _challenger()
    if not bundle:
        return None
    built = built if built is not None else build_features(context)
    if built is None:
        return None
    row = dict(built[0])
    feats = set(bundle.get("features", []))
    fam = context.format
    if any(c.startswith("v1_") for c in feats):  # opposition-adjusted player ratings (cricket_predictor/v1_ratings.py)
        from . import v1_ratings

        if not v1_ratings.is_available():
            return None
        loaded = _load()
        bat_name, chase_name = _team_key(context.batting_first_team.name), _team_key(context.chasing_team.name)
        row.update(v1_ratings.for_xis([_resolve_id(p.name, fam, loaded, bat_name) for p in context.batting_first_team.players],
                                      [_resolve_id(p.name, fam, loaded, chase_name) for p in context.chasing_team.players], fam))
    if bundle.get("margin_params"):  # margin-aware team ratings (Batch 9; kalman.margin_gap): instead of the app's
        got = kalman.margin_gap(fam, _team_key(context.batting_first_team.name), _team_key(context.chasing_team.name))
        if got is None:
            return None
        row["kal_diff"], row["kal_unc"] = got
    if any(c.startswith("fi_") for c in feats):  # the two typed innings-break numbers (cricket_predictor/first_innings.py)
        from . import first_innings

        typed = getattr(context, "first_innings", None) or {}
        over = row.get("balls_left_frac", 1) <= 0 or row.get("wickets", 0) >= 10
        norms = bundle.get("fi_norms")
        row.update(first_innings.features(fam, typed.get("powerplay"), typed.get("late_wickets"), norms) if over
                   else first_innings.unknown(fam, norms))
    if not feats <= set(row):
        return None
    return bundle, row


def ipl_break_probability(context: MatchContext) -> float | None:
    """The IPL innings-break model's batting-first chance, or None: not an IPL innings break, one of the two numbers
    (powerplay score, late wickets) not typed, or no such model. It was tested with both typed, so it never guesses one."""
    from . import chase_model, first_innings, v1_ratings

    typed = getattr(context, "first_innings", None) or {}
    if context.format != "t20" or typed.get("powerplay") is None or typed.get("late_wickets") is None:
        return None
    built, bundle = build_features(context), ipl_models.break_model()
    if built is None or not bundle or not ipl_models.is_ipl(built[0]) or not v1_ratings.is_available():
        return None
    row = dict(built[0])
    if row["balls_left_frac"] > 0 and row["wickets"] < 10:
        return None
    loaded, sides = _load(), []
    for team in (context.batting_first_team, context.chasing_team):
        sides.append([_resolve_id(p.name, "t20", loaded, _team_key(team.name)) for p in team.players])
    row.update(v1_ratings.for_xis(*sides, "t20"))
    row.update(first_innings.features("t20", typed["powerplay"], typed["late_wickets"], bundle.get("fi_norms")))
    # a past match looked at again: the copy that never saw it (as chase_model.held_out_for)
    parts = (bundle["held_out"] if chase_model._HELD_OUT.get() else bundle)["parts"]
    import pandas as pd

    X = pd.DataFrame([row])[bundle["features"]]
    trees = sum(float(p["model"].predict_proba(X)[0, 1]) for p in parts) / len(parts)
    line = sum(float(p["logreg"].predict_proba(X)[0, 1]) for p in parts) / len(parts)
    return min(0.99, max(0.01, average_models(trees, line, float(row.get("runs_vs_par") or 0.0))))


# Far above par the trees have seen almost nothing and stay flat (about 80% for 320 and for 450), which held the average
# under 90%. From FAR_PAR[0] to FAR_PAR[1] runs above par the logistic half takes over. Picked on 2024, better on unseen
# 2025 to Nov 2026 (IPL, T20 internationals; first innings and chase; no pick at the break changed for the IPL):
# experiments/big_totals, 26 Dec 2026.
FAR_PAR = (40.0, 60.0)


def average_models(trees: float, logreg: float, above_par: float) -> float:
    """The two models' average for the batting-first side; far above par it leans on the logistic one, never downwards."""
    mean = (trees + logreg) / 2.0
    far = min(1.0, max(0.0, (above_par - FAR_PAR[0]) / (FAR_PAR[1] - FAR_PAR[0])))
    return max(mean, mean + far * (logreg - mean))


def _bundle_probability(bundle: dict[str, Any], rows: list[dict[str, Any]]) -> list[float]:
    import pandas as pd

    X = pd.DataFrame(rows)[bundle["features"]]
    chosen = bundle.get("chosen", "lightgbm")
    gbm = bundle["model"].predict_proba(X)[:, 1]
    if chosen == "logistic_regression":
        probs = bundle["logreg"].predict_proba(X)[:, 1]
    elif chosen == "ensemble_lr_lgbm":
        lr = bundle["logreg"].predict_proba(X)[:, 1]
        above = [0.0 if row.get("is_odi") else float(row.get("runs_vs_par") or 0.0) for row in rows]  # no par: the plain average
        probs = [average_models(t, p, x) for t, p, x in zip(gbm, lr, above)]
    elif bundle.get("isotonic") is not None:
        probs = bundle["isotonic"].predict(gbm)
    else:
        probs = gbm
    return [float(min(0.99, max(0.01, p))) for p in probs]


V1_PAIRS = [("v1_b_sr", "v1_c_sr"), ("v1_b_bpd", "v1_c_bpd"), ("v1_b_ec", "v1_c_ec"), ("v1_b_wk", "v1_c_wk")]


def factor_effects(row: dict[str, Any], bundle: dict[str, Any] | None = None) -> dict[str, float]:
    """How many percentage points each factor moves the batting-first chance.

    Each factor is reset to a neutral value and the model is re-run; the
    difference is that factor's effect. bundle: measure the new T20I model
    instead of the production one (its player inputs are the V1 ratings, and
    the two typed innings-break numbers are a fourth factor when you typed one).
    """
    neutral_score = dict(row)
    max_balls = FORMAT_MAX_BALLS["odi" if row["is_odi"] else "t20"]
    balls_done = max_balls * (1 - row["balls_left_frac"])
    neutral_score["runs"] = round(row["venue_avg"] * balls_done / max_balls)
    neutral_score["run_rate"] = round(neutral_score["runs"] * 6 / balls_done, 3) if balls_done else 0.0
    add_derived(neutral_score)

    neutral_elo = dict(row, elo_diff=0.0, kal_diff=0.0)

    neutral_xi = dict(row)
    for a, b in (("bat_xi_bat", "chase_xi_bat"), ("bat_xi_bowl_econ", "chase_xi_bowl_econ"), ("bat_xi_exp", "chase_xi_exp"), *player_ratings.PAIRS, *V1_PAIRS):
        if a in row and b in row:
            mean = (row[a] + row[b]) / 2.0
            neutral_xi[a] = neutral_xi[b] = mean

    rows = [row, neutral_score, neutral_elo, neutral_xi]
    typed = bundle is not None and (row.get("fi_pp_known") or row.get("fi_late_known"))
    if typed:  # the typed powerplay score / late wickets, set back to "not typed"
        from . import first_innings

        rows.append({**row, **first_innings.unknown("odi" if row["is_odi"] else "t20", bundle.get("fi_norms"))})
    probs = _bundle_probability(bundle, rows) if bundle is not None else predict_probability(rows)
    base, p_score, p_elo, p_xi = probs[:4]
    out = {
        "probability": base,
        "score_vs_par": (base - p_score) * 100,
        "team_ratings": (base - p_elo) * 100,
        "playing_xi": (base - p_xi) * 100,
    }
    if typed:
        out["innings_details"] = (base - probs[4]) * 100
    return out


def predict(context: MatchContext, formula_probability: float | None = None):
    from .predictor import PredictionResult  # local import avoids a cycle

    built = build_features(context)
    if built is None:
        return None
    row, meta = built
    trial = _challenger_row(context, built) if trial_applies(row) else None
    effects = factor_effects(trial[1], trial[0]) if trial else factor_effects(row)
    bat_pct = round(effects["probability"] * 100, 2)
    chase_pct = round(100 - bat_pct, 2)
    bat = context.batting_first_team.name
    chase = context.chasing_team.name
    info = model_info() or {}
    test = (info.get("test_metrics") or {}).get("innings_break", {}).get(info.get("chosen", ""), {})
    label = MODEL_LABELS.get(info.get("chosen", ""), info.get("chosen", "ML"))
    if trial:
        label = f"{label}, {TRIAL_LABEL}"

    overs_text = f"{meta['balls'] // 6}.{meta['balls'] % 6}"
    par = row["venue_avg"] * (meta["max_balls"] - row["balls_left_frac"] * meta["max_balls"]) / meta["max_balls"]

    def signed(points: float, team: str, other: str) -> str:
        if abs(points) < 0.5:
            return "roughly neutral"
        return f"{abs(points):.1f} pts toward {team if points > 0 else other}"

    def elo_text(value: float | None) -> str:
        return f"{value:.0f}" if value is not None else "no history (1500)"

    explanation = [
        f"Machine-learning model ({label}) learned from {_load()['store']['built_from_matches']:,} men's T20/ODI matches on Cricsheet "
        f"up to {info.get('data_through', '?')}"
        + (f"; it picked the right winner in {test['accuracy']:.0%} of unseen 2025–26 matches at the innings break." if test else "."),
        f"Score: {row['runs']}/{row['wickets']} after {overs_text} overs vs a par of about {par:.0f} at this venue — "
        f"{signed(effects['score_vs_par'], bat, chase)}.",
        f"Team ratings (Elo): {bat} {elo_text(meta['bat_elo'])} vs {chase} {elo_text(meta['chase_elo'])} — "
        f"{signed(effects['team_ratings'], bat, chase)}.",
        f"Playing XI records (players found in data: {meta['bat_matched']}/{meta['bat_total']} and "
        f"{meta['chase_matched']}/{meta['chase_total']}) — {signed(effects['playing_xi'], bat, chase)}.",
    ]
    if trial:
        explanation[0] = ("New T20I model: player ratings adjusted for the opposition faced, team ratings that also learn from "
                          "winning margins, and the powerplay score / late wickets you type at the innings break. On unseen "
                          "2022–2026 T20 internationals it was right 72.0% of the time before the match (previous model 70.3%) "
                          "and as often at the innings break (79%), with fewer badly wrong confident calls.")
        if "innings_details" in effects:
            explanation.append(f"Innings details you typed (powerplay score / late wickets) — {signed(effects['innings_details'], bat, chase)}.")
    if formula_probability is not None:
        explanation.append(f"For comparison, the old hand-tuned formula gave {bat} {formula_probability:.1f}%.")
    explanation.append("Pitch sliders and dew aren't in the historical data, so the model uses only the venue average for conditions.")

    return PredictionResult(
        batting_first_team=bat,
        chasing_team=chase,
        batting_first_win_probability=bat_pct,
        chasing_win_probability=chase_pct,
        predicted_winner=bat if bat_pct >= chase_pct else chase,
        confidence=round(abs(bat_pct - chase_pct), 2),
        explanation=explanation,
        model_used=f"ML ({label})",
        details={
            "engine": "ml",
            "model_label": label,
            "test_accuracy_innings_break": test.get("accuracy"),
            "par": round(par),
            "venue_avg": round(row["venue_avg"]),
            "overs_text": overs_text,
            "runs": row["runs"],
            "wickets": row["wickets"],
            "factors": {
                "score_vs_par": round(effects["score_vs_par"], 1),
                "team_ratings": round(effects["team_ratings"], 1),
                "playing_xi": round(effects["playing_xi"], 1),
                **({"innings_details": round(effects["innings_details"], 1)} if "innings_details" in effects else {}),
            },
            "model_version": "trial_t20i" if trial else "production",
            "bat_elo": round(meta["bat_elo"]) if meta["bat_elo"] is not None else None,
            "chase_elo": round(meta["chase_elo"]) if meta["chase_elo"] is not None else None,
            "players_found": {"batting": [meta["bat_matched"], meta["bat_total"]], "chasing": [meta["chase_matched"], meta["chase_total"]]},
            "players_missing": {"batting": meta["bat_missing"], "chasing": meta["chase_missing"]},
            "players_linked": {"batting": meta["bat_linked"], "chasing": meta["chase_linked"]},
            "formula_probability": formula_probability,
        },
    )


def player_found(name: str, fam: str, team_name: str) -> bool:
    return player_matches(name, fam, team_name) is not None


def player_matches(name: str, fam: str, team_name: str) -> int | None:
    """Matches played in this format (None if the player isn't in the data)."""
    loaded = load_store()
    if not loaded or fam not in FORMAT_MAX_BALLS:
        return None
    stats = _resolve_player(name, fam, loaded, _team_key(team_name))
    return int(stats.get("matches", 0)) if stats is not None else None


def player_position(name: str, fam: str, team_name: str) -> float:
    """Usual batting position in this format (1 = opener); players with no record count as batting low.
    The same number the model sorts by when it guesses the batting order."""
    from .ml_features import typical_position

    loaded = load_store()
    if not loaded or fam not in FORMAT_MAX_BALLS:
        return typical_position(None)
    return round(typical_position(_resolve_player(name, fam, loaded, _team_key(team_name))), 2)


def reload() -> None:
    """Drop cached model + feature store so a fresh retrain is picked up."""
    load_store.cache_clear()
    _load.cache_clear()
