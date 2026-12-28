"""The last over of a chase, one ball at a time.

The chase model learned from scores at the end of each over, so inside the last over it was guessing: 12 needed off one
ball still gave 23%, and 1 needed off one ball gave 75% (95% really won). Here a plain count of what happened on real balls in the last
two overs (men's IPL, T20 internationals and ODIs, up to the end of 2024) is worked out ball by ball for an average
side, and mixed with the model, which knows the teams. The mix was chosen on 2024 and tested on 2025 to Nov 2026:
last-ball error down 26%, whole last over down 10% (experiments/last_over, 26 Dec 2026). The mix is eased in from 12
balls out so the chance doesn't lurch as the last over starts: on the same unseen matches that took 3% off the error with
7-12 balls left (707 matches; ODIs alone 1%, within luck).
"""

from __future__ import annotations

import math
from collections import Counter
from functools import lru_cache

WEIGHT = {1: 0.6, 2: 0.4, 3: 0.4, 4: 0.3, 5: 0.3, 6: 0.3}  # share of the count, by balls left; the rest is the model's
WEIGHT.update({left: WEIGHT[6] * (13 - left) / 7 for left in range(7, 13)})  # eased in from 12 balls out, so no ball brings a lurch
_SMOOTH = 30  # balls of "any last-over ball" added to each group, so a small group isn't taken too literally

# group -> {(runs, wicket, legal ball): times seen}. "1:n" = last ball, n needed (5 = 5 or 6); "2:r" = 2 or 3 balls
# left and "4:r" = 4 or more left, r = up to this many a ball needed; "x" = more than six a ball
SEEN: dict[str, dict[str, dict[tuple[int, int, int], int]]] = {
    "t20": {
        "1:1": {(0, 1, 1): 10, (1, 0, 0): 3, (1, 0, 1): 20, (4, 0, 1): 7, (6, 0, 1): 7},
        "1:2": {(0, 1, 1): 9, (1, 0, 0): 1, (1, 0, 1): 9, (1, 1, 1): 7, (2, 0, 0): 2, (2, 0, 1): 15, (4, 0, 1): 12, (6, 0, 1): 1},
        "1:3": {(0, 0, 1): 3, (0, 1, 1): 7, (1, 0, 0): 1, (1, 0, 1): 3, (1, 1, 1): 7, (2, 0, 1): 4, (2, 1, 1): 1, (3, 0, 1): 1, (4, 0, 1): 3, (6, 0, 1): 8},
        "1:4": {(0, 0, 1): 5, (0, 1, 1): 4, (1, 0, 0): 1, (1, 0, 1): 9, (1, 1, 1): 2, (2, 0, 1): 7, (2, 1, 1): 2, (4, 0, 1): 5, (6, 0, 1): 3},
        "1:5": {(0, 0, 1): 12, (0, 1, 1): 12, (1, 0, 0): 4, (1, 0, 1): 26, (2, 0, 0): 1, (2, 0, 1): 7, (2, 1, 1): 1, (4, 0, 1): 8, (6, 0, 1): 7},
        "2:1": {(0, 0, 1): 36, (0, 1, 1): 43, (1, 0, 0): 5, (1, 0, 1): 88, (1, 1, 1): 2, (2, 0, 0): 1, (2, 0, 1): 29, (3, 0, 1): 1, (4, 0, 1): 53, (5, 0, 0): 1, (6, 0, 1): 19},
        "2:1.5": {(0, 0, 1): 7, (0, 1, 1): 15, (1, 0, 0): 1, (1, 0, 1): 37, (1, 1, 1): 3, (2, 0, 1): 20, (3, 0, 1): 1, (4, 0, 1): 15, (5, 0, 0): 1, (6, 0, 1): 6},
        "2:2": {(0, 0, 1): 17, (0, 1, 1): 16, (1, 0, 0): 3, (1, 0, 1): 36, (1, 1, 1): 2, (2, 0, 0): 1, (2, 0, 1): 26, (2, 1, 1): 2, (3, 0, 1): 2, (4, 0, 1): 14, (6, 0, 1): 14},
        "2:3": {(0, 0, 1): 30, (0, 1, 1): 37, (1, 0, 0): 5, (1, 0, 1): 60, (1, 1, 0): 1, (1, 1, 1): 5, (2, 0, 0): 1, (2, 0, 1): 40, (4, 0, 1): 26, (6, 0, 1): 19},
        "2:6": {(0, 0, 1): 98, (0, 1, 1): 62, (1, 0, 0): 16, (1, 0, 1): 143, (1, 1, 0): 1, (1, 1, 1): 17, (2, 0, 0): 2, (2, 0, 1): 67, (3, 0, 1): 1, (4, 0, 1): 48, (6, 0, 1): 53, (7, 0, 0): 1},
        "4:1": {(0, 0, 1): 771, (0, 1, 1): 248, (1, 0, 0): 126, (1, 0, 1): 1261, (1, 1, 0): 1, (1, 1, 1): 10, (2, 0, 0): 14, (2, 0, 1): 316, (3, 0, 0): 3, (3, 0, 1): 13, (4, 0, 1): 483, (5, 0, 0): 5, (6, 0, 1): 213, (7, 0, 0): 1},
        "4:1.5": {(0, 0, 1): 292, (0, 1, 1): 147, (1, 0, 0): 73, (1, 0, 1): 694, (1, 1, 1): 12, (2, 0, 0): 8, (2, 0, 1): 225, (3, 0, 0): 2, (3, 0, 1): 12, (4, 0, 1): 200, (5, 0, 0): 3, (6, 0, 1): 119, (7, 0, 0): 2},
        "4:2": {(0, 0, 1): 304, (0, 1, 1): 188, (1, 0, 0): 84, (1, 0, 1): 670, (1, 1, 0): 1, (1, 1, 1): 15, (2, 0, 0): 11, (2, 0, 1): 209, (2, 1, 0): 1, (3, 0, 0): 3, (3, 0, 1): 10, (4, 0, 1): 193, (5, 0, 0): 2, (6, 0, 1): 142},
        "4:3": {(0, 0, 1): 548, (0, 1, 1): 313, (1, 0, 0): 136, (1, 0, 1): 1034, (1, 1, 0): 3, (1, 1, 1): 36, (2, 0, 0): 18, (2, 0, 1): 335, (3, 0, 0): 7, (3, 0, 1): 14, (4, 0, 1): 314, (5, 0, 0): 8, (6, 0, 1): 243, (7, 0, 0): 3},
        "4:6": {(0, 0, 1): 1130, (0, 1, 1): 488, (1, 0, 0): 276, (1, 0, 1): 1633, (1, 1, 0): 4, (1, 1, 1): 33, (2, 0, 0): 24, (2, 0, 1): 483, (3, 0, 0): 9, (3, 0, 1): 16, (4, 0, 1): 476, (5, 0, 0): 20, (6, 0, 1): 379, (7, 0, 0): 6},
        "x": {(0, 0, 1): 1719, (0, 1, 1): 635, (1, 0, 0): 223, (1, 0, 1): 2093, (1, 1, 0): 1, (1, 1, 1): 29, (2, 0, 0): 17, (2, 0, 1): 437, (2, 1, 0): 1, (2, 1, 1): 1, (3, 0, 0): 1, (3, 0, 1): 15, (4, 0, 1): 510, (5, 0, 0): 11, (5, 0, 1): 2, (6, 0, 1): 307, (7, 0, 0): 3},
    },
    "odi": {
        "1:1": {(0, 1, 1): 4, (1, 0, 1): 6},
        "1:2": {(0, 1, 1): 2, (1, 0, 1): 3, (1, 1, 1): 1, (2, 0, 1): 1, (4, 0, 1): 1},
        "1:3": {(1, 0, 1): 4, (1, 1, 1): 1, (2, 0, 1): 2, (2, 1, 1): 1, (6, 0, 1): 1},
        "1:4": {(1, 0, 0): 1, (1, 0, 1): 4, (2, 1, 1): 1},
        "1:5": {(0, 0, 1): 7, (0, 1, 1): 1, (1, 0, 1): 7, (3, 0, 1): 1, (4, 0, 1): 2, (6, 0, 1): 1},
        "2:1": {(0, 0, 1): 16, (0, 1, 1): 9, (1, 0, 0): 1, (1, 0, 1): 32, (2, 0, 1): 5, (3, 0, 1): 1, (4, 0, 1): 14, (6, 0, 1): 4},
        "2:1.5": {(0, 1, 1): 8, (1, 0, 1): 4, (1, 1, 1): 1, (2, 0, 1): 3, (3, 0, 1): 1, (4, 0, 1): 4, (6, 0, 1): 1},
        "2:2": {(0, 0, 1): 5, (0, 1, 1): 7, (1, 0, 1): 9, (1, 1, 1): 2, (2, 0, 1): 4, (3, 0, 0): 1, (3, 0, 1): 1, (4, 0, 1): 3, (6, 0, 1): 2},
        "2:3": {(0, 0, 1): 9, (0, 1, 1): 6, (1, 0, 0): 1, (1, 0, 1): 11, (2, 0, 1): 4, (3, 0, 1): 1, (4, 0, 1): 3, (6, 0, 1): 3},
        "2:6": {(0, 0, 1): 15, (0, 1, 1): 10, (1, 0, 0): 2, (1, 0, 1): 21, (1, 1, 1): 4, (2, 0, 1): 10, (3, 0, 1): 2, (4, 0, 1): 8, (6, 0, 1): 6},
        "4:1": {(0, 0, 1): 369, (0, 1, 1): 71, (1, 0, 0): 29, (1, 0, 1): 430, (1, 1, 1): 4, (2, 0, 0): 4, (2, 0, 1): 106, (3, 0, 0): 1, (3, 0, 1): 6, (4, 0, 1): 180, (5, 0, 0): 1, (6, 0, 1): 51},
        "4:1.5": {(0, 0, 1): 95, (0, 1, 1): 51, (1, 0, 0): 12, (1, 0, 1): 190, (1, 1, 1): 1, (2, 0, 0): 3, (2, 0, 1): 54, (3, 0, 0): 1, (3, 0, 1): 2, (4, 0, 1): 50, (5, 0, 0): 2, (6, 0, 1): 30},
        "4:2": {(0, 0, 1): 92, (0, 1, 1): 38, (1, 0, 0): 9, (1, 0, 1): 151, (1, 1, 1): 9, (2, 0, 0): 2, (2, 0, 1): 55, (3, 0, 0): 1, (3, 0, 1): 2, (4, 0, 1): 44, (6, 0, 1): 15},
        "4:3": {(0, 0, 1): 123, (0, 1, 1): 68, (1, 0, 0): 15, (1, 0, 1): 194, (1, 1, 1): 4, (2, 0, 0): 2, (2, 0, 1): 53, (3, 0, 1): 4, (4, 0, 1): 58, (6, 0, 1): 35, (7, 0, 0): 1},
        "4:6": {(0, 0, 1): 205, (0, 1, 1): 68, (1, 0, 0): 18, (1, 0, 1): 255, (1, 1, 1): 5, (2, 0, 0): 2, (2, 0, 1): 72, (3, 0, 0): 1, (3, 0, 1): 3, (4, 0, 1): 74, (5, 0, 0): 1, (6, 0, 1): 27},
        "x": {(0, 0, 1): 491, (0, 1, 1): 107, (1, 0, 0): 37, (1, 0, 1): 436, (1, 1, 1): 4, (2, 0, 0): 5, (2, 0, 1): 70, (3, 0, 1): 4, (4, 0, 1): 101, (5, 0, 0): 4, (5, 0, 1): 2, (6, 0, 1): 32},
    },
}


def _group(need: int, left: int) -> str:
    if need > 6 * left:
        return "x"
    if left == 1:
        return f"1:{min(need, 5)}"
    rate = need / left
    return f"{'2' if left <= 3 else '4'}:{1 if rate <= 1 else 1.5 if rate <= 1.5 else 2 if rate <= 2 else 3 if rate <= 3 else 6}"


@lru_cache(maxsize=None)
def _balls(fam: str) -> dict[str, list[tuple[tuple[int, int, int], float]]]:
    """Chance of each kind of ball in each group (a ball that changes nothing is left out: it is simply bowled again)."""
    every: Counter = Counter()
    for seen in SEEN[fam].values():
        every.update(seen)
    total, out = sum(every.values()), {}
    for group, seen in SEEN[fam].items():
        size = sum(seen.values()) + _SMOOTH
        chance = {ball: (seen.get(ball, 0) + _SMOOTH * n / total) / size for ball, n in every.items()}
        again = chance.pop((0, 0, 0), 0.0)
        out[group] = [(ball, p / (1 - again)) for ball, p in chance.items()]
    return out


@lru_cache(maxsize=None)
def counted(fam: str, need: int, left: int, wickets: int) -> float:
    """An average side's chance to get `need` off `left` balls, from the counts alone. Level scores count as half."""
    if need <= 0:
        return 1.0
    if left <= 0 or wickets >= 10:
        return 0.5 if need == 1 else 0.0
    if need > 6 * left + 14:  # out of reach even with no-balls and wides
        return 0.0
    return sum(p * counted(fam, need - runs, left - legal, wickets + out) for (runs, out, legal), p in _balls(fam)[_group(need, left)])


def _log_odds(p: float) -> float:
    p = min(1 - 1e-4, max(1e-4, p))
    return math.log(p / (1 - p))


def mix(chance: float, need: int, left: int, wickets: int, is_odi: bool = False) -> float:
    """The model's chance for the chasing side, corrected in the last 12 balls (unchanged before them)."""
    weight = WEIGHT.get(int(left))
    if not weight or need <= 0 or wickets >= 10:
        return chance
    count = counted("odi" if is_odi else "t20", int(need), int(left), int(wickets))
    return 1 / (1 + math.exp(-(weight * _log_odds(count) + (1 - weight) * _log_odds(chance))))
