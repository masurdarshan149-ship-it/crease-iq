"""Pitch reports: read the text (typed, pasted or from a picture), pick the pitch and dew buttons it points to, and
later check those calls against what the first innings actually scored.

The reader is a simple word list, not a trained model: there is no free archive of past pitch reports to learn from.
Every call shows the words it went by, and you can always change the buttons. The History check (`checks`) builds the
record that tells us, over time, whether the pitch adjustments are about right.
"""

from __future__ import annotations

import base64
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any

# (phrase, weight). Longer phrases are matched first, and a word inside a phrase that matched is not counted again.
CUES: dict[str, list[tuple[str, float]]] = {
    "flat": [
        ("batting paradise", 2), ("good for batting", 2), ("great for batting", 2), ("batting friendly", 2),
        ("batting-friendly", 2), ("belter", 2), ("road", 1.5), ("shirtfront", 2), ("flat", 2), ("hard and true", 2),
        ("true bounce", 1.5), ("true surface", 1.5), ("high scoring", 2), ("high-scoring", 2), ("plenty of runs", 2),
        ("lots of runs", 2), ("a lot of runs", 2), ("runs on offer", 2), ("comes on to the bat", 1.5),
        ("comes onto the bat", 1.5), ("nicely on to the bat", 1.5), ("value for shots", 1.5), ("hard surface", 1),
        ("even bounce", 1), ("good batting", 1.5), ("batting track", 1.5), ("batting surface", 1.5),
        ("very good wicket", 2), ("very good pitch", 2), ("very good surface", 2), ("very good track", 2), ("very good deck", 2),
        ("good wicket", 1.5), ("good pitch", 1.5), ("good surface", 1.5), ("good track", 1.5), ("good deck", 1.5),
    ],
    "green": [
        ("green", 2), ("grassy", 2), ("grass", 1.5), ("tinge", 1.5), ("tinge of grass", 2), ("bit of grass", 1.5),
        ("lot of grass", 2.5), ("covering of grass", 2), ("grass covering", 2), ("live grass", 2), ("seam", 1.5), ("seamers", 1.5),
        ("seam movement", 2), ("swing", 1), ("moisture", 1.5), ("moist", 1.5), ("damp", 1.5), ("juice", 1.5),
        ("help for the quicks", 2), ("help for the pacers", 2), ("help for the fast bowlers", 2), ("pace and bounce", 1.5),
        ("lateral movement", 2), ("nibble", 1), ("overcast", 1), ("bouncy", 1), ("extra bounce", 1),
    ],
    "dry": [
        ("dry", 1.5), ("cracks", 2), ("crack", 1.5), ("rank turner", 2.5), ("turner", 2), ("turning", 2), ("turn", 1.5),
        ("spin", 1.5), ("spinners", 1.5), ("spin friendly", 2), ("spin-friendly", 2), ("dusty", 2), ("rough", 1),
        ("bare", 1), ("abrasive", 1), ("grip", 1), ("help for the spinners", 2),
    ],
    "slow": [
        ("slow", 1.5), ("sluggish", 2), ("two paced", 2), ("two-paced", 2), ("low bounce", 2), ("keeps low", 2),
        ("staying low", 2), ("variable bounce", 1.5), ("holding up", 1.5), ("stopping", 1.5), ("sticky", 1.5),
        ("tacky", 1.5), ("cutters", 1), ("slower balls", 1), ("slower ones", 1), ("tough to bat", 1.5),
        ("hard to score", 1.5), ("low scoring", 2), ("low-scoring", 2), ("not easy to bat", 1.5),
    ],
}
# "it is very hard": a hard pitch, ball comes on. Not "very hard to bat on", "hard work", "hard lengths". Counted once.
HARD = re.compile(r"(?<![a-z])(?:very|really|pretty|quite|rock|nice and)\s+hard(?!\s*(?:to|for|work|lengths?|on|by|at|yards|luck|chase)(?![a-z]))")
# praise for bowling, not batting
GOOD_TO_BOWL = re.compile(r"(?:very )?good (?:wicket|pitch|surface|track|deck) (?:to bowl|for (?:the )?(?:bowl|seam|spin|quick|pace|fast))[a-z]*")
BOWLING_GENERAL = ["bowler friendly", "bowler-friendly", "good for bowling", "bowlers will enjoy", "help for the bowlers",
                   "something for the bowlers", "bowling friendly", "bowling-friendly"]
DEW_CUES: dict[str, list[str]] = {
    "none": ["no dew", "not much dew", "little dew", "dew won't", "dew will not", "dew is not expected", "no sign of dew"],
    "heavy": ["heavy dew", "lot of dew", "lots of dew", "plenty of dew", "dew will play a big", "dew will be a big",
              "dew is a big", "big dew", "dew factor", "wet ball", "dew could be a factor", "dew will be a factor"],
    "light": ["some dew", "bit of dew", "light dew", "little bit of dew", "dew later", "dew expected", "dew could",
              "dew might", "dew may", "dew"],
    "slowing": ["slow down", "get slower", "slower as the game", "slower later", "deteriorate", "wear and tear",
                "tougher to bat second", "harder to bat second", "spin more later", "grip more later",
                "hold up more later", "difficult to chase"],
}
NEGATORS = {"no", "not", "hardly", "barely", "without", "isn't", "wont", "won't", "never", "nor", "lack", "minimal",
            "less", "shaved", "shaven", "removed"}  # "not much grass", "hardly any turn", "shaved the grass" ("much" / "any" alone don't negate)
# ... and the same said after the word: "the spinners won't get much help", "seamers will have to work hard", "dew is unlikely"
AFTER_NEG = re.compile(r"^\W*(?:(?:will|may|might|would|should|could|is|are|be)\s+)?(?:won't|wont|will not|don't|do not|doesn't|does not|"
                       r"aren't|are not|isn't|is not|not likely|unlikely|not expected|not going to|have to work hard|will struggle|"
                       r"struggle|find it hard|won't find|get nothing|get no)(?![a-z])")
# weather, not the pitch ("it's been dry all week")
WEATHER = ["dry all week", "dry weather", "dry spell", "been dry", "dry day", "dry evening", "dry night"]
# help for the bowlers early only, then easier batting: an even pitch overall
EASIER = ["batting gets easier", "gets easier to bat", "easier to bat", "easier for batting", "becomes easier", "gets better to bat",
          "better for batting later", "settles down", "will settle", "flattens out", "flatten out"]
# a par the report states (the clearest thing most toss-time reports say). The first one in the text is used.
_N = r"(\d{2,3})(?:\s*(?:-|–|to)\s*(\d{2,3}))?"
PAR_PATTERNS = [
    re.compile(r"(?<![a-z])par(?:\s+score|\s+total)?(?:\s+(?:here|today|tonight|on this \w+))?\s*(?:is|of|would be|will be|should be|"
               r"looks like|could be|at|:|-|–|=)?\s*(?:set at\s+)?(?:around|about|roughly|close to|~|somewhere around)?\s*" + _N),
    re.compile(_N + r"\s*(?:\+|plus)?\s*(?:runs\s*)?(?:is|would be|will be|should be|could be|looks|looks like|as)\s+(?:a\s+|the\s+)?"
               r"(?:new\s+)?(?:par|good|competitive|decent|defendable|winning|above par|enough|par total|par score)(?![a-z])"),
    re.compile(r"average (?:first[- ]innings |1st[- ]innings )?(?:score|total)[^.\d]{0,50}?(\d{2,3})()"),
    # "if you score 180-190, you will have a chance to win"
    re.compile(r"if (?:you|they|we|a team|the side batting first) (?:can )?(?:score|scores|get|gets|make|makes|post|posts|reach|put up)\s+(?:around |about |roughly |somewhere around )?"
               + _N + r"(?:(?!not |n't )[^.\d]){0,50}?(?:chance|win|in the game|competitive|defend|good|enough|happy)(?![a-z])"),
]
PAR_RANGE = {"t20": (90, 280), "odi": (150, 450)}
PAR_MOVE = 0.10  # the par the app uses goes halfway to the report's number, never further than this from the ground's par
PAR_STEP = 0.05  # a stated par 5% or more off the ground's usual par says the pitch is better / worse for batting
LABELS = {"balanced": "Balanced", "flat": "Flat / batting", "green": "Green / grassy", "dry": "Dry / turning",
          "slow": "Slow / low"}
DEW_LABELS = {"none": "No effect", "light": "Light dew", "heavy": "Heavy dew", "slowing": "Pitch slows / no dew"}
MAX_TEXT = 6000


def _find(text: str, phrase: str, taken: list[tuple[int, int]]) -> list[tuple[int, int]]:
    hits = []
    for m in re.finditer(r"(?<![a-z])" + re.escape(phrase) + r"(?![a-z])", text):
        span = (m.start(), m.end())
        if not any(a < span[1] and span[0] < b for a, b in taken):
            hits.append(span)
    return hits


def _negated(text: str, start: int, end: int | None = None) -> bool:
    """'no grass', 'not much in it for the spinners', 'hardly any swing' (a negating word in the 6 words before, same
    clause), or 'the spinners won't get much help', 'dew is unlikely' (straight after, same clause)."""
    before = re.split(r"[.;!?,:]| but | then ", text[max(0, start - 45):start])[-1]
    if any(w in NEGATORS for w in re.findall(r"[a-z']+", before)[-6:]):
        return True
    if end is None:
        return False
    after = re.split(r"[.;!?,:]| but | then ", text[end:end + 45])[0]
    return bool(AFTER_NEG.search(after))


def stated_par(text: str, fam: str = "t20") -> tuple[int, str] | None:
    """(par, the words it came from) when the report gives a par ("par is around 185", "180-190 is par", "150 is a
    good total", "average first-innings score ... 148"); None if it doesn't. The first one in the text is used."""
    low = str(text or "").lower().replace("’", "'")
    lo, hi = PAR_RANGE.get(fam, PAR_RANGE["t20"])
    best = None
    for pat in PAR_PATTERNS:
        for m in pat.finditer(low):
            a, b = int(m.group(1)), (int(m.group(2)) if m.group(2) else None)
            v = round((a + b) / 2) if b and lo <= b <= hi and abs(b - a) <= 40 else a
            if lo <= v <= hi and (best is None or m.start() < best[0]):
                best = (m.start(), v, str(text)[m.start():m.end()].strip())
            break  # first match of each pattern
    return (best[1], best[2]) if best else None



def par_to_use(stated: int | None, par: float | None) -> int | None:
    """The app's own choice when a report gives a score: halfway between it and the ground's par, within PAR_MOVE.
    A commentator's number already includes what the pitch looks like, so the pitch buttons don't scale it again."""
    if not stated or not par:
        return None
    par = float(par)
    return round(min(par * (1 + PAR_MOVE), max(par * (1 - PAR_MOVE), (stated + par) / 2)))


RAIN = re.compile(r"(?<![a-z])(?:rain|showers?|drizzle)(?![a-z])")


def notes(low: str, words: list[dict[str, Any]], pitch: str) -> list[str]:
    """What the report means for the match, in plain words."""
    out = []
    helps = {k: [w for w in words if w["means"] == k and not w.get("ignored")] for k in CUES}
    against = {k: [w for w in words if w["means"] == k and w.get("ignored")] for k in CUES}
    if helps["green"]:
        out.append("Fast bowlers should get some help, mostly with the new ball.")
    elif against["green"]:
        out.append("Not much help for the fast bowlers.")
    if helps["dry"]:
        out.append("Spinners should get some help.")
    elif against["dry"]:
        out.append("Not much help for the spinners.")
    if helps["slow"]:
        out.append("The ball may come on slowly, so scoring can be harder.")
    if pitch in ("balanced", "flat") and helps["flat"]:
        out.append("Good for batting once set.")
    rain = next((m for m in RAIN.finditer(low) if not _negated(low, *m.span())), None)
    if rain:
        near = re.search(r"(\d{1,2})\s*(?:%|per ?cent)", re.split(r"[.;]", low[rain.end():rain.end() + 40])[0]) \
            or re.search(r"(\d{1,2})\s*(?:%|per ?cent)[^.;]{0,20}$", low[max(0, rain.start() - 40):rain.start()])
        out.append(f"Rain is possible{f' ({near.group(1)}%)' if near else ''}. A shorter match would change these numbers.")
    return out


def read(text: str, par: float | None = None, fam: str = "t20") -> dict[str, Any]:
    """Pick the pitch (balanced / flat / green / dry / slow) and dew call a pitch report points to, with the words used.
    par: the app's usual par for the ground (as the page shows it), so a par the report states can say flat or slow."""
    raw = re.sub(r"\s+", " ", str(text or ""))[:MAX_TEXT].strip()
    low = raw.lower().replace("’", "'")
    scores = {k: 0.0 for k in CUES}
    words: list[dict[str, Any]] = []
    # "will slow down later" is about the second innings (dew box), so it doesn't make the pitch itself slow
    taken: list[tuple[int, int]] = [s for p in DEW_CUES["slowing"] + WEATHER for s in _find(low, p, [])]
    for m in GOOD_TO_BOWL.finditer(low):
        taken.append(m.span()); scores["flat"] -= 1.0
        words.append({"text": raw[m.start():m.end()], "means": "bowling", "at": m.start()})
    hard = next((m for m in HARD.finditer(low) if not _negated(low, *m.span())), None)
    if hard:
        taken.append(hard.span()); scores["flat"] += 1.0
        words.append({"text": raw[hard.start():hard.end()], "means": "flat", "at": hard.start()})
    cues = sorted(((k, p, w) for k, lst in CUES.items() for p, w in lst), key=lambda c: -len(c[1]))
    for key, phrase, weight in cues:
        for span in _find(low, phrase, taken):
            taken.append(span)
            if _negated(low, span[0], span[1]):
                words.append({"text": raw[span[0]:span[1]], "means": key, "ignored": True})
                if key in ("green", "dry"):  # "no grass", "hardly any turn", "spinners won't get much help": a batting surface
                    scores["flat"] += 0.5
                continue
            scores[key] += weight
            words.append({"text": raw[span[0]:span[1]], "means": key, "at": span[0]})
    general = sum(len(_find(low, p, taken)) for p in BOWLING_GENERAL)
    if general:
        scores["flat"] -= 1.0 * general  # "good for the bowlers" without saying how: counts against a batting pitch
        words.append({"text": "good for bowlers", "means": "bowling", "at": -1})

    # dew (and "the pitch will slow down later"), most specific first
    dew, dew_words, dtaken = "none", [], []
    found: dict[str, int] = {}
    for key in ("none", "heavy", "slowing", "light"):
        for phrase in DEW_CUES[key]:
            for span in _find(low, phrase, dtaken):
                dtaken.append(span)
                if key == "light" and _negated(low, span[0], span[1]):
                    key_used = "none"
                else:
                    key_used = key
                found[key_used] = found.get(key_used, 0) + 1
                dew_words.append({"text": raw[span[0]:span[1]], "means": key_used})
    if found.get("heavy"):
        dew = "heavy"
    elif found.get("light") and not found.get("none"):
        dew = "light"
    elif found.get("slowing") and not found.get("light"):
        dew = "slowing"

    # a stated par against the ground's usual par: clearly higher = better for batting, clearly lower = harder
    got = stated_par(raw, fam)
    par_note = None
    if got and par:
        diff = got[0] / float(par) - 1
        if diff >= PAR_STEP:
            scores["flat"] += 2.5
            words.append({"text": got[1], "means": "flat", "at": low.find(got[1].lower())})
        elif diff <= -PAR_STEP:
            bowl = max(("green", "dry", "slow"), key=lambda k: scores[k])
            kind = bowl if scores[bowl] >= 1.5 else "slow"
            scores[kind] += 2.5
            words.append({"text": got[1], "means": kind, "at": low.find(got[1].lower())})
        else:
            par_note = f"The report's par ({got[0]}) is about the ground's usual ({round(par)})."

    # "slowing" phrases mean a later change, so they don't also make the pitch itself slow
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])
    (top, best), (second, next_best) = ranked[0], ranked[1]
    if best < 1.5:
        pitch, why = "balanced", "Nothing clear about the pitch in this report." if raw else "No text to read."
    elif {top, second} == {"green", "flat"} and next_best >= 3 and best - next_best <= 2.5:
        pitch, why = "balanced", "Grass on it, but the report also calls it a good pitch to bat on."
    elif best - next_best < 1.0 and next_best >= 1.5 and {top, second} != {"dry", "slow"}:
        pitch, why = "balanced", f"Mixed signals: {LABELS[top].split(' /')[0].lower()} and {LABELS[second].split(' /')[0].lower()} both mentioned."
    else:
        pitch = top
        why = f"Mostly {LABELS[top].lower()} words."
        if next_best >= 1.5:
            why += f" Some {LABELS[second].split(' /')[0].lower()} words too."
    easier = [p for p in EASIER if _find(low, p, [])]
    if easier and pitch in ("green", "dry", "slow") and best < 4.5:
        pitch, why = "balanced", f"Some help for the bowlers early, then easier batting (\"{easier[0]}\")."
    if par_note:
        why += f" {par_note}"
    words.sort(key=lambda w: w.get("at", 10**6))
    for w in words:
        w.pop("at", None)
    return {
        "pitch": pitch, "pitch_label": LABELS[pitch], "dew": dew, "dew_label": DEW_LABELS[dew],
        "why": why, "words": words, "dew_words": dew_words,
        "scores": {k: round(v, 1) for k, v in scores.items()}, "text": raw,
        "notes": notes(low, words, pitch), "par_use": par_to_use(got[0] if got else None, par),
        "stated_par": got[0] if got else None, "par_text": got[1] if got else None,
    }


# ---- pictures: Windows' own text recognition (offline). Not available in the online copy.
OCR_SCRIPT = Path(__file__).with_name("ocr_windows.ps1")
MAX_IMAGE_BYTES = 8 * 1024 * 1024


def image_text(data_url: str) -> str:
    """The text in a picture (a data: URL from the page), read by Windows. Raises ValueError with a plain message."""
    if os.name != "nt" or not OCR_SCRIPT.exists():
        raise ValueError("Reading pictures needs Windows' text recognition, which isn't available here. Paste the text instead.")
    head, _, body = str(data_url or "").partition(",")
    if not head.startswith("data:image/") or not body:
        raise ValueError("That doesn't look like a picture. Try a PNG or JPG.")
    ext = {"image/png": ".png", "image/jpeg": ".jpg", "image/jpg": ".jpg", "image/bmp": ".bmp", "image/gif": ".gif",
           "image/webp": None}.get(head[5:].split(";")[0], ".png")
    if ext is None:
        raise ValueError("Windows can't read WebP pictures. Save it as PNG or JPG, or take a screenshot.")
    try:
        blob = base64.b64decode(body, validate=False)
    except ValueError:
        raise ValueError("The picture couldn't be read.") from None
    if len(blob) > MAX_IMAGE_BYTES:
        raise ValueError("That picture is too big (over 8 MB). Crop it to the pitch report, or take a screenshot.")
    fd, path = tempfile.mkstemp(suffix=ext, prefix="crease_pitch_")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(blob)
        run = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(OCR_SCRIPT), path],
            capture_output=True, timeout=45, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise ValueError("Reading the picture took too long. Try a smaller or clearer picture.") from None
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    text = run.stdout.decode("utf-8", "replace").strip()
    if run.returncode != 0 and not text:
        raise ValueError("Windows couldn't read that picture. Try a clearer one, or paste the text.")
    if not text:
        raise ValueError("No text found in that picture. Try a clearer one, or paste the text.")
    return text


def read_image(data_url: str, par: float | None = None, fam: str = "t20") -> dict[str, Any]:
    out = read(image_text(data_url), par, fam)
    out["from_picture"] = True
    return out


# ---- History: was the pitch call right? (first-innings total against the ground's usual par)
ABOUT_PAR = 5  # within 5 runs of the usual par counts as "about par", neither right nor wrong


def _verdict(pitch: str, diff: int) -> str:
    if abs(diff) <= ABOUT_PAR:
        return "par"
    batting = pitch == "flat"
    return "right" if (diff > 0) == batting else "wrong"


def checks(items: list[dict[str, Any]], base_par) -> dict[str, Any]:
    """For each match where you called the pitch (not Balanced) and the full first-innings total is known, compare the
    total with the ground's usual par. `base_par(entry)` gives that par (or None). Adds e["pitch_check"] to every save
    of the match and returns a summary by call."""
    from . import tracking

    groups: dict[str, list[dict[str, Any]]] = {}
    for e in items:
        if e.get("auto") or e.get("is_practice"):  # model checks and practice runs aren't your pitch calls on a real match
            continue
        groups.setdefault(e.get("match_key") or tracking.match_key(e), []).append(e)
    summary: dict[str, dict[str, int]] = {}
    rows = []
    for saves in groups.values():
        saves.sort(key=lambda e: str(e.get("timestamp", "")))
        latest = saves[-1]
        pitch = latest.get("pitch") or (latest.get("setup") or {}).get("pitch")
        if pitch not in LABELS or pitch == "balanced":
            continue
        totals = [int(e["first_innings_score"]) for e in saves
                  if e.get("first_innings_score") is not None and (e.get("type") == "chase" or e.get("stage") == "innings_break")]
        par = base_par(latest)
        if not totals or not par:
            check = {"pitch": pitch, "label": LABELS[pitch], "status": "waiting",
                     "detail": f"Called {LABELS[pitch].lower()}: checked once the first innings is finished and saved."}
        else:
            total, par = totals[-1], int(round(par))
            diff = total - par
            status = _verdict(pitch, diff)
            side = f"{abs(diff)} {'above' if diff > 0 else 'below'} the usual par of {par}" if diff else f"exactly the usual par of {par}"
            word = {"right": "right", "wrong": "wrong", "par": "about par (not counted)"}[status]
            check = {"pitch": pitch, "label": LABELS[pitch], "status": status, "total": total, "par": par, "diff": diff,
                     "detail": f"Called {LABELS[pitch].lower()}: first innings made {total}, {side}. Call {word}."}
            s = summary.setdefault(pitch, {"right": 0, "wrong": 0, "par": 0})
            s[status] += 1
            rows.append(check)
        for e in saves:
            e["pitch_check"] = check
    right = sum(s["right"] for s in summary.values())
    wrong = sum(s["wrong"] for s in summary.values())
    return {"by_call": {k: {**v, "label": LABELS[k]} for k, v in summary.items()}, "right": right, "wrong": wrong,
            "par": sum(s["par"] for s in summary.values()), "checked": len(rows)}
