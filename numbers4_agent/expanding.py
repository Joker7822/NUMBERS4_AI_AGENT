"""Research-only STRAIGHT challenger. All preceding observations, no eviction."""
from __future__ import annotations

from .online_learning import best_five, grade_prob, uniform_numbers
from .rules import four_digits

VERSION = "numbers4-expanding-straight-v1"
MODEL = "positional_expanding_alpha1000"
ALPHA = 1000


class ExpandingDigits:
    """Fixed Dirichlet prior on each digit. Storage is independent of draw count."""

    def __init__(self):
        self.counts = [[ALPHA] * 10 for _ in range(4)]
        self.n = 0

    def append(self, number: str) -> None:
        for pos, digit in enumerate(four_digits(number)):
            self.counts[pos][int(digit)] += 1
        self.n += 1

    def probabilities(self):
        denominator = self.n + 10 * ALPHA
        return [[v / denominator for v in row] for row in self.counts]

    def top(self):
        # Independent marginals: their four modes maximize the joint mass.
        return "".join(str(c.index(max(c))) for c in self.counts)

    def candidate(self, target_round: int, cutoff: int, count=1):
        if (not self.n or type(target_round) is not int or type(cutoff) is not int
                or not 0 < cutoff < target_round):
            raise ValueError("expanding STRAIGHT requires earlier training results")
        if type(count) is not int or not 1 <= count <= 5:
            raise ValueError("expected 1-5 research candidates")
        q = self.probabilities()
        numbers = [self.top()] if count == 1 else best_five(q)[:count]
        return {
            "version": VERSION, "model": MODEL, "alpha": ALPHA, "mode": "straight",
            "target_round": target_round, "data_cutoff_round": cutoff,
            "training_rounds": self.n, "numbers": numbers, "q": q, "actual_purchase": False,
            "prediction_skill_confirmed": False, "production_promotion_authorized": False,
        }


def forecast(history, target_round, *, count=1):
    model = ExpandingDigits()
    last = 0
    for row in history:
        rnd = row["round"]
        if type(rnd) is not int or not last < rnd < target_round:
            raise ValueError("expanding STRAIGHT requires ordered past results")
        model.append(row["winning_number"])
        last = rnd
    return model.candidate(target_round, last, count)


def events(rows, *, reference=None):
    """Use the same fixed one-ticket reference as the existing rolling benchmark."""
    if len(rows) < 2:
        raise ValueError("at least two historical draws required")
    model = ExpandingDigits()
    selected = []
    build_reference = reference is None
    if build_reference:
        reference = []
    elif len(reference) != len(rows) - 1:
        raise ValueError("misaligned STRAIGHT reference")
    for rnd, row in enumerate(rows, 1):
        if type(row["round"]) is not int or row["round"] != rnd:
            raise ValueError("expanding history must be consecutive from round 1")
        if model.n:
            pick = model.top()
            actual = row["winning_number"]
            log_edge, brier = grade_prob(model.probabilities(), actual)
            selected.append({"hit": int(pick == actual), "log_edge": log_edge,
                             "brier_edge": brier, "selected_model": MODEL})
            if build_reference:
                reference.append({"hit": int(uniform_numbers(rnd)[0] == actual)})
        model.append(row["winning_number"])
    return selected, reference, model.candidate(len(rows) + 1, len(rows))
