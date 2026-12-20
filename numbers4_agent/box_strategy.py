"""BOX and SET research. Rank groups by any-win mass, then order SET digits."""
from __future__ import annotations

from collections import deque
from itertools import combinations, permutations
from pathlib import Path

from .box_finance import box_valid, load_box_payouts, signature
from .historical_archive import load_archive
from .online_learning import replay, uniform_rng
from .rules import (OUTCOMES, PRICE_PER_TICKET_YEN, four_digits, grade_number,
                    permutation_count, theoretical_odds)
from .statistics import binomial_right_tail

VERSION = "numbers4-distinct-box-v1"
SET_VERSION = "numbers4-distinct-set-v1"
WINDOW, WARMUP, ALPHA = 250, 30, 5
PAIRS = tuple(combinations(range(10), 2))
_PAIR_INDEX = {pair: i for i, pair in enumerate(PAIRS)}


def _splits(group):
    # Choose two digits for the first two positions. Each pair can occur
    # in either order, so the six disjoint splits cover all 6*2*2 orders.
    for first in combinations(group, 2):
        second = tuple(d for d in group if d not in first)
        yield _PAIR_INDEX[first], _PAIR_INDEX[second]


GROUPS = tuple(("".join(map(str, digits)), tuple(_splits(digits)))
               for digits in combinations(range(10), 4))


def distinct_reference(target_round: int, count: int = 1) -> list[str]:
    """Uniform ordered draws conditioned on four distinct digits; no repeat groups."""
    if type(target_round) is not int or target_round < 1 or type(count) is not int or not 1 <= count <= 5:
        raise ValueError("invalid BOX target or count")
    rng = uniform_rng(target_round)
    chosen = {}
    while len(chosen) < count:
        n = f"{rng.randrange(OUTCOMES):04d}"
        if len(set(n)) == 4:
            chosen.setdefault(signature(n), n)
    return list(chosen.values())


class BoxWindow:
    """Integer Dirichlet numerators with a fixed 250-draw trailing history."""

    def __init__(self):
        self.rows = deque()
        self.counts = [[ALPHA] * 10 for _ in range(4)]

    def observe(self, number: str) -> None:
        digits = tuple(map(int, four_digits(number)))
        if len(self.rows) == WINDOW:
            for column, digit in enumerate(self.rows.popleft()):
                self.counts[column][digit] -= 1
        self.rows.append(digits)
        for column, digit in enumerate(digits):
            self.counts[column][digit] += 1

    def masses(self):
        """Exact group numerators. The common denominator is (n+50)**4."""
        a, b, c, d = self.counts
        left = [a[i]*b[j] + a[j]*b[i] for i, j in PAIRS]
        right = [c[i]*d[j] + c[j]*d[i] for i, j in PAIRS]
        for group, splits in GROUPS:
            yield group, sum(left[i]*right[j] for i, j in splits)

    def _set_order(self, group: str) -> str:
        # The common denominator cancels. Compare integer products, retaining
        # the first (lexicographically lowest) permutation in a tie.
        a, b, c, d = self.counts
        best = max(permutations(map(int, sorted(group))),
                   key=lambda p: a[p[0]] * b[p[1]] * c[p[2]] * d[p[3]])
        return "".join(map(str, best))

    def as_set(self, box: dict) -> dict:
        """Keep all 24 covered orders. Pick one of them for the exact tier."""
        numbers = box["numbers"]
        if box["model"] != "uniform_distinct":
            numbers = [self._set_order(group) for group in numbers]
        odds = theoretical_odds(numbers[0], "set")
        return {**box, "version": SET_VERSION, "numbers": numbers,
                "theoretical_straight_rate": odds.straight,
                "theoretical_box_only_rate": odds.box_only}

    def forecast(self, target_round: int, *, count=1, method="positional") -> dict:
        if method not in {"positional", "uniform"}:
            raise ValueError("unknown BOX method")
        references = distinct_reference(target_round, count)
        trained = method == "positional" and len(self.rows) >= WARMUP
        numbers = references
        if trained:
            # Stable ordering resolves equal masses by lexicographic group.
            if count == 1:
                numbers = [max(self.masses(), key=lambda p: p[1])[0]]
            else:
                ordered = sorted(self.masses(), key=lambda p: -p[1])
                numbers = [g for g, _ in ordered[:count]]
        return {
            "version": VERSION, "target_round": target_round, "numbers": numbers,
            "reference_numbers": references, "training_rounds": len(self.rows),
            "model": "positional_250_alpha5" if trained else "uniform_distinct",
            "groups": len(GROUPS), "orders_per_ticket": 24,
            "theoretical_hit_rate": 24 / OUTCOMES, "actual_purchase": False,
            "prediction_skill_confirmed": False, "production_promotion_authorized": False,
        }


def forecast(history: list[dict], target_round: int, *, count=1, method="positional",
             mode="box") -> dict:
    """Requires ordered earlier rounds. No current or future outcomes are inputs."""
    last = 0
    for row in history:
        if type(row["round"]) is not int or not last < row["round"] < target_round:
            raise ValueError("BOX training rounds must increase and precede the target")
        last = row["round"]
    window = BoxWindow()
    for row in history[-WINDOW:]:
        window.observe(row["winning_number"])
    box = window.forecast(target_round, count=count, method=method)
    if mode == "set":
        return window.as_set(box)
    if mode != "box":
        raise ValueError("expected box or set")
    return box


def _set_summary(results):
    summary = {"tickets": len(results)}
    for k, model in enumerate(("uniform_distinct", "positional_distinct")):
        exact = sum(pair[k] == "set_straight" for pair in results)
        other = sum(pair[k] == "set_box" for pair in results)
        summary[model] = {"straight_hits": exact, "box_only_hits": other,
                          "total_hits": exact + other}
    return summary


def _summary(events):
    tickets = len(events)
    cost = tickets * PRICE_PER_TICKET_YEN
    result = {"tickets": tickets, "cost_yen": cost}
    for k, name in enumerate(("legacy", "uniform_distinct", "positional_distinct")):
        coverage = sum(row[0] for row in events) if k == 0 else tickets * 24
        hits = sum(row[2+k] for row in events)
        payout = sum(row[1] for row in events if row[2+k])
        result[name] = {
            "covered_orders": coverage, "expected_hits": coverage / OUTCOMES,
            "mean_theoretical_hit_rate": coverage / (OUTCOMES * tickets) if tickets else None,
            "hits": hits, "hit_rate": hits / tickets if tickets else None,
            "payout_yen": payout, "net_yen": payout - cost,
            "recovery_percent": 100 * payout / cost if cost else None,
        }
    # Condition on the recorded outcomes. An independent random choice of
    # one of the 210 groups can win only on a four-distinct outcome.
    opportunities = sum(row[5] for row in events)
    result["distinct_outcomes"] = opportunities
    result["descriptive_random_tail"] = (
        binomial_right_tail(opportunities, result["positional_distinct"]["hits"], 1 / len(GROUPS))
        if opportunities else None)
    return result


def compare(rows, grades, payouts, archive_sha, payout_sha):
    """Matched dates and costs, retaining the legacy replay's four-equal skips."""
    if len(rows) < 2 or len(grades) != len(rows)-1 or len(rows) != len(payouts):
        raise ValueError("incomplete BOX research inputs")
    window = BoxWindow()
    events, late = [], []
    set_events, set_late = [], []
    for index, draw in enumerate(rows):
        rnd = index + 1
        if draw["round"] != rnd:
            raise ValueError("BOX history is not consecutive")
        if index:
            grade = grades[index-1]
            if (grade["round"] != rnd or grade["data_cutoff_round"] != index
                    or grade["draw_date"] != draw["draw_date"]
                    or grade["actual"] != draw["winning_number"]):
                raise ValueError("BOX history and legacy reference disagree")
            old = grade["selected_numbers"]
            if box_valid(old):
                proposal = window.forecast(rnd)
                ref, candidate = proposal["reference_numbers"][0], proposal["numbers"][0]
                ordered = window.as_set(proposal)["numbers"][0]
                set_result = tuple(grade_number(n, draw["winning_number"], "set")
                                   for n in (ref, ordered))
                actual = signature(draw["winning_number"])
                prize = payouts[index]
                if box_valid(actual) != (prize is not None) or (
                        prize is not None and (type(prize) is not int or prize <= 0)):
                    raise ValueError("invalid BOX prize")
                event = (permutation_count(old), prize or 0, signature(old) == actual,
                         signature(ref) == actual, signature(candidate) == actual,
                         len(set(actual)) == 4)
                events.append(event)
                set_events.append(set_result)
                if rnd > 5000:
                    late.append(event)
                    set_late.append(set_result)
        # Skips still enter the history, but only after their own round.
        window.observe(draw["winning_number"])
    next_box = window.forecast(len(rows) + 1)
    common = {
        "scope": "secondary_history_research_only", "archive_git_blob_sha1": archive_sha,
        "last_round": len(rows), "last_draw_date": rows[-1]["draw_date"],
        "excluded_rounds": len(grades) - len(events), "officially_verified": False,
        "prediction_skill_confirmed": False, "production_promotion_authorized": False,
        "actual_purchase": False, "purchase_decision": "SKIP",
    }
    return {
        **common, "version": VERSION, "payout_git_blob_sha1": payout_sha,
        "all": _summary(events), "after_5000": _summary(late), "next": next_box,
        "set_strategy": {
            **common, "version": SET_VERSION, "next": window.as_set(next_box),
            "all": _set_summary(set_events), "after_5000": _set_summary(set_late),
            "payout_yen": None,  # No SET payout archive. Never use BOX payouts.
        },
    }


def audit(root: Path) -> dict:
    rows, meta = load_archive(root)
    if len(rows) < 2:
        raise ValueError("BOX replay requires a secondary history")
    payouts, payout_meta = load_box_payouts(root, rows)
    _, grades = replay(rows)
    return compare(rows, grades, payouts, meta["git_blob_sha1"], payout_meta["git_blob_sha1"])
