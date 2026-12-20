"""Descriptive rank tracking only. No aggregates below feed back into a choice."""
from __future__ import annotations

from .ranking import (
    BLOCK, CUTOFFS, EXPECTED, SAFETY, SPLIT, TOP_HASH, TOP_PROTOCOL, TRACKED, RankRow,
)
from .rules import OUTCOMES
from .statistics import binomial_right_tail

ROLLING = 100
POINTS = 30
TESTS = (len(TRACKED) - 1) * len(CUTOFFS) * 3


def summarize(rows: list[RankRow], *, tests=False):
    """Compare selectors on exactly the same draws, including unchanged picks."""
    if not rows:
        return None
    n = len(rows)
    models = {}
    for name in TRACKED:
        positions = [r.positions[name] for r in rows]
        hits = {str(k): sum(x <= k for x in positions) for k in CUTOFFS}
        stats = {"mean_rank": round(sum(positions)/n, 6), "hits": hits,
                 "hit_percent": {k: round(100*v/n, 8) for k, v in hits.items()}}
        if tests and name != "uniform":
            stats["bonferroni_p"] = {
                k: min(1.0, TESTS*binomial_right_tail(n, v, int(k)/OUTCOMES))
                for k, v in hits.items()}
        models[name] = stats
    pairs = [(r.positions["selector"], r.positions["challenger"]) for r in rows]
    return {
        "first_round": rows[0].rnd, "last_round": rows[-1].rnd,
        "first_date": rows[0].day, "last_date": rows[-1].day, "evaluated_draws": n,
        "models": models,
        "changed_model": sum(r.baseline != r.challenger for r in rows),
        "changed_ticket": sum(r.changed_ticket for r in rows),
        "gained": {str(k): sum(new <= k < old for old, new in pairs) for k in CUTOFFS},
        "lost": {str(k): sum(old <= k < new for old, new in pairs) for k in CUTOFFS},
    }


def describe(rows: list[RankRow]):
    """Exclude short blocks from extrema. Do not omit them from the main sample."""
    if not rows or any(row.rnd != i for i, row in enumerate(rows, 2)):
        raise ValueError("rank tracking requires consecutive draws from round 2")
    periods = {"all": summarize(rows, tests=True), "early": summarize(rows[:SPLIT-1], tests=True)}
    if len(rows) >= SPLIT:
        periods["late"] = summarize(rows[SPLIT-1:], tests=True)
    if len(rows) > BLOCK:
        periods["trained"] = summarize(rows[BLOCK:])
    for n in (100, 250, 500):
        if len(rows) >= n:
            periods[f"last{n}"] = summarize(rows[-n:])
    complete = []
    for start in range(0, len(rows), BLOCK):
        part = summarize(rows[start:start+BLOCK])
        key = f"b{part['first_round']}"
        periods[key] = part
        if part["evaluated_draws"] == BLOCK:
            complete.append(key)
    profiles = {}
    for name in TRACKED:
        means = {k: periods[k]["models"][name]["mean_rank"] for k in complete}
        profiles[name] = {
            "best": min(means, key=means.get, default=None),
            "worst": max(means, key=means.get, default=None),
            "above_expectation": sum(v < EXPECTED for v in means.values()),
            "below_expectation": sum(v > EXPECTED for v in means.values()),
        }
    # Ship enough original ranks for the client to reconstruct all 30 moving
    # averages, including the 99 observations before the first displayed point.
    tail = rows[-(ROLLING + POINTS - 1):]
    return {
        "protocol": TOP_PROTOCOL, "protocol_sha256": TOP_HASH, **SAFETY,
        "scope": "secondary_replay_only_not_issued", "independent_holdout": False,
        "officially_verified": False, "hit_test_family_size": TESTS, "periods": periods,
        "complete_blocks": len(complete), "profiles": profiles,
        "recent_rows": [{"round": r.rnd, "draw_date": r.day, "actual": r.actual,
                         "baseline": r.baseline, "challenger": r.challenger,
                         "positions": r.positions} for r in tail],
    }
