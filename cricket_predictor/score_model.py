"""Projected first-innings total (with a likely range), from data/ml/score_model.joblib.

Uses the same match-state, venue-par, team and XI features as the win model
(via ml_model.build_features). The 10-90% band is widened by the factor that
made it cover 80% of the 2024 tuning season (see scripts/train_score_model.py).
The live copy has learned from every match; a past match is re-scored with the
copy that never saw 2024 on, as with the live chase model (chase_model.held_out_for).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from . import ipl_models, ml_model
from .ml_features import FORMAT_MAX_BALLS, add_derived
from .models import MatchContext
from .once import locked_cache

MODEL_PATH = Path(__file__).resolve().parents[1] / "data" / "ml" / "score_model.joblib"


@locked_cache  # one shared load even when several requests ask at once (see once.py)
def _load() -> dict[str, Any] | None:
    if not MODEL_PATH.exists():
        return None
    try:
        import joblib

        return joblib.load(MODEL_PATH)
    except Exception:
        return None


def reload() -> None:
    _load.cache_clear()


def project(context: MatchContext) -> dict[str, Any] | None:
    """{"mid", "low", "high", "current_rate", "par"} or None if the innings is over / no model."""
    bundle = _load()
    built = ml_model.build_features(context)
    if not bundle or not built:
        return None
    if ipl_models.is_ipl(built[0]):  # the IPL's own copy (ipl_models.py)
        bundle = ipl_models.bundle("score") or bundle
    return _project(bundle, *built, context.format)


def past(row: dict[str, Any]) -> dict[str, Any] | None:
    """The same forecast for one training row (a moment of a past match, see replay.forecasts), from the copy that never
    saw it: the live copy has learned from every match in the data."""
    bundle = _load()
    if not bundle:
        return None
    fam = "odi" if int(row["is_odi"]) else "t20"
    meta = {"max_balls": FORMAT_MAX_BALLS[fam], "balls": int(row["balls"])}
    if ipl_models.is_ipl(row):
        bundle, row = ipl_models.bundle("score") or bundle, ipl_models.with_par(row)
    return _project(bundle, add_derived(dict(row)), meta, fam, unseen=True)


def _at_over_ends(row: dict[str, Any], balls: int, max_balls: int, per: int) -> list[tuple[dict[str, Any], float]]:
    """(row, share) to forecast from. The model has only seen scores at the end of an over, so inside one it answered as if
    the whole over was still to come: 133/7 with 3 balls left was projected to reach 145 (30 Dec 2026). A ball inside an
    over now lies between the forecasts for the over's two ends, and the end of the innings adds nothing. On innings it
    never saw, 3 balls from the end: off by 2-3 runs instead of 3-6."""
    done = balls % per
    if not done:
        return [(row, 1.0)]
    out = []
    for at, share in ((balls - done, 1 - done / per), (balls - done + per, done / per)):
        if at < max_balls:
            moved = {**row, "balls_left_frac": round((max_balls - at) / max_balls, 4)}
            if "run_rate" in row:
                moved["run_rate"] = round(float(row["run_rate"]) * balls / at, 3) if at else 0.0
            out.append((add_derived(moved), share))
    return out


def _project(bundle: dict[str, Any], row: dict[str, Any], meta: dict[str, Any], fam: str,
             unseen: bool = False) -> dict[str, Any] | None:
    max_balls = meta["max_balls"]
    balls = meta["balls"]
    if balls >= max_balls or row["wickets"] >= 10:
        return None  # innings complete: nothing to project
    import pandas as pd

    per = 6
    ends = _at_over_ends(row, balls, max_balls, per)
    X = pd.DataFrame([e for e, _ in ends])[bundle["features"]]
    from . import chase_model

    models = bundle.get("held_out") if unseen or chase_model._HELD_OUT.get() else None  # (re-scoring a match the live copy learned from)
    raw = {k: m.predict(X) for k, m in (models or bundle["models"]).items()}
    widen = bundle.get("widen", 1.0)
    mid = below = above = 0.0
    for n, (_, share) in enumerate(ends):
        at = {k: max(0.0, float(v[n])) for k, v in raw.items()}
        lo, hi = min(at["low"], at["mid"]), max(at["high"], at["mid"])
        lo = max(0.0, at["mid"] - widen * (at["mid"] - lo))
        hi = at["mid"] + widen * (hi - at["mid"])
        mid += share * at["mid"]
        below += share * (at["mid"] - lo) ** 2  # (what is left to happen shrinks with the balls, its spread with their root)
        above += share * (hi - at["mid"]) ** 2
    lo, hi = max(0.0, mid - below ** 0.5), mid + above ** 0.5
    runs = row["runs"]
    left = max_balls - balls
    crr_total = runs + (runs / balls * left if balls else row["venue_avg"] * left / max_balls)
    # how far off the projection typically is at this stage of the innings (from the unseen test years)
    over = balls // 6
    if row["is_odi"]:
        stage = "ODI · before the match" if balls == 0 else "ODI · overs 1–10" if over <= 10 else "ODI · overs 11–40" if over <= 40 else "ODI · overs 41–49"
    else:
        stage = "T20 · before the match" if balls == 0 else "T20 · overs 1–6" if over <= 6 else "T20 · overs 7–15" if over <= 15 else "T20 · overs 16–19"
    test = bundle.get("test") or {}
    acc = (test.get(stage) or test.get("ODI · overs 1–10" if stage == "ODI · before the match" else "") or test.get("All ODI states" if row["is_odi"] else "All T20 states") or {}).get("model", {})
    miss = acc.get("mae")
    if miss is not None and left <= per:  # the last over: the stage's usual miss is measured with 1-4 overs to go
        miss = round(miss * (left / per) ** 0.5 * 0.6, 1)
    return {
        "mid": round(runs + mid), "low": round(runs + lo), "high": round(runs + hi),
        "current_rate": round(crr_total), "par": round(row["venue_avg"]),
        "balls_left": left, "typical_error": miss, "coverage": acc.get("coverage_80"), "stage": stage,
    }
