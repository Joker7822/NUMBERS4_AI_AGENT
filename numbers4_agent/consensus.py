"""Rerank the adaptive head, preserving its membership and the entire tail."""
from __future__ import annotations

from typing import NamedTuple

from .rules import four_digits
from .store import canonical, digest

SIZE = 100
VERSION = "numbers4-straight-consensus-v1"
FLAGS = {"tickets_per_model": 1, "actual_purchase": False, "prediction_skill_confirmed": False,
         "production_promotion_authorized": False}
REFERENCES = ("uniform", "adjacent", "adaptive", "selector", "challenger")
CUTOFFS = (1, 5, 10, 50, 100)


def spec(rank_hash):
    return {"version": VERSION, "ranking_sha256": rank_hash, "limit": SIZE,
            "head": "adaptive", "comparison": "adjacent",
            "order": "shared_first_min_worst_then_sum_then_adaptive_rank",
            "remainder": "original_adaptive_order", "primary_endpoint": "straight_top_1"}


class Head(NamedTuple):
    adaptive: tuple[int, ...]
    adjacent: tuple[int, ...]
    ordered: tuple[int, ...]
    overlap: int

    @property
    def number(self):
        return f"{self.ordered[0]:04}"

    def score(self, actual, adaptive_rank):
        n = int(four_digits(actual))
        if adaptive_rank > SIZE:
            if n in self.adaptive:
                raise ValueError("adaptive result unexpectedly in top 100")
            return adaptive_rank
        if self.adaptive[adaptive_rank-1] != n:
            raise ValueError("adaptive rank disagrees with consensus head")
        return self.ordered.index(n) + 1

    def record(self, target, rank_hash):
        return {**FLAGS, "version": VERSION, "protocol_sha256": digest(canonical(spec(rank_hash))),
                "target_round": target, "data_cutoff_round": target-1, "number": self.number,
                "adaptive": [f"{n:04}" for n in self.adaptive],
                "adjacent": [f"{n:04}" for n in self.adjacent], "overlap": self.overlap}


def rerank(adaptive, adjacent):
    """The original rank is the final tie breaker. No outcome is an argument."""
    first, second = tuple(adaptive), tuple(adjacent)
    if any(len(s) != SIZE or len(set(s)) != SIZE or
           any(type(n) is not int or not 0 <= n < 10000 for n in s) for s in (first, second)):
        raise ValueError("expected two unique top 100 lists")
    other = {n: i for i, n in enumerate(second, 1)}
    shared = [(max(i, other[n]), i+other[n], i, n)
              for i, n in enumerate(first, 1) if n in other]
    order = tuple(item[-1] for item in sorted(shared)) + tuple(n for n in first if n not in other)
    return Head(first, second, order, len(shared))


class Score(NamedTuple):
    rnd: int
    rank: int
    overlap: int
    reference_ranks: dict
    changed: dict


def score(head, forecast, actual, positions, selected, challenger):
    rank = head.score(actual, positions["adaptive"])
    if (rank == 1) != (head.number == actual):
        raise ValueError("consensus rank and ticket disagree")
    tickets = {k: forecast.models[k].number for k in REFERENCES[:3]}
    tickets.update(selector=selected, challenger=challenger)
    return Score(forecast.target_round, rank, head.overlap, {k: positions[k] for k in REFERENCES},
                 {k: head.number != tickets[k] for k in REFERENCES})


def summarize(rows):
    """Paired first-place gains/losses use identical draws, including warmup."""
    if not rows:
        return None
    n = len(rows)
    changes = {}
    for key in REFERENCES:
        changes[key] = {
            "changed": sum(r.changed[key] for r in rows),
            "baseline_hits": sum(r.reference_ranks[key] == 1 for r in rows),
            "gained": sum(r.rank == 1 < r.reference_ranks[key] for r in rows),
            "lost": sum(r.rank > 1 and r.reference_ranks[key] == 1 for r in rows),
        }
    return {"first_round": rows[0].rnd, "last_round": rows[-1].rnd, "evaluated_draws": n,
            "mean_rank": round(sum(r.rank for r in rows)/n, 6),
            "hits": {str(k): sum(r.rank <= k for r in rows) for k in CUTOFFS},
            "no_overlap": sum(r.overlap == 0 for r in rows), "paired": changes}


def report(rows, tracking, next_record, rank_hash):
    if len(rows) != tracking["periods"]["all"]["evaluated_draws"]:
        raise ValueError("consensus and rank replay coverage differ")
    periods = {}
    for key, period in tracking["periods"].items():
        part = rows[period["first_round"]-2:period["last_round"]-1]
        stats = summarize(part)
        if (stats["evaluated_draws"] != period["evaluated_draws"]
                or stats["hits"]["100"] != period["models"]["adaptive"]["hits"]["100"]):
            raise ValueError("reranking changed adaptive top-100 membership")
        periods[key] = stats
    return {**FLAGS, "scope": "secondary_replay_only_not_issued", "independent_holdout": False,
            "officially_verified": False, "protocol": spec(rank_hash),
            "recent_ranks": [r.rank for r in rows[-len(tracking["recent_rows"]):]],
            "protocol_sha256": next_record["protocol_sha256"], "next": next_record, "periods": periods}
