"""The innings-break average runs on into the chase and fades out, instead of stopping at the first ball.

At the innings break the app shows the average of the first-innings model and the live chase model. Until 26 Dec 2026
the chase model stood alone from the first ball, so where the two disagreed the number jumped on a dot ball (Stars v
Scorchers: 53% to 64%). Now the distance between the average and the chase model (in log-odds) is carried on and
shrinks in a straight line to nothing at half the chase. Checked on 3,611 matches the models never saw, in 12 competition
groups: slightly closer to the results over the first half of the chase in 10 of 12, the same share of right picks, and
moves of more than 10 points in the first over down from 17% to 12% of matches."""
from __future__ import annotations

import math

SHARE = 0.5  # the average is gone after this share of the chase: 10 overs of a T20, 25 of an ODI, 50 balls of The Hundred


def _logit(pct: float) -> float:
    p = min(max(pct / 100, 1e-4), 1 - 1e-4)
    return math.log(p / (1 - p))


def weight(balls: int, max_balls: int) -> float:
    """How much of the innings-break average is left: 1 before the first ball, 0 from half the chase on."""
    return max(0.0, 1 - balls / (SHARE * max_balls))


def distance(blend: dict | None) -> float:
    """From the chase model alone to the innings-break average, before the first ball (log-odds)."""
    return _logit(blend["chasing_pct"]) - _logit(blend["chase_model"]) if blend else 0.0


def carry(pct: float, gap: float, balls: int, max_balls: int) -> float:
    """The chase model's chance (0-100) with what is left of the innings-break average added."""
    left = weight(balls, max_balls)
    return 100 / (1 + math.exp(-(_logit(pct) + gap * left))) if gap and left else pct


def gone_by(max_balls: int, balls_per_over: int = 6) -> str:
    """When the average is gone, for the page: "10 overs", or "50 balls" in The Hundred."""
    balls = SHARE * max_balls
    return f"{balls / 6:g} overs" if balls_per_over == 6 else f"{balls:g} balls"
