"""One-ticket STRAIGHT research. All decisions precede their matching outcome."""
from __future__ import annotations

from bisect import bisect_left
from collections import deque
from dataclasses import dataclass
from math import exp, fsum, log, prod

from .expanding import ALPHA, ExpandingDigits
from .online_learning import uniform_numbers
from .rules import four_digits
from .store import canonical, digest

VERSION = "numbers4-adaptive-straight-v1"
EXPERTS = ("expanding", "adjacent", "gap", "lag")
BASES = ("uniform", *EXPERTS)
MODELS = (*BASES, "adaptive", "guarded")
WINDOW = 250
LAGS = (1, 2, 5, 10, 20)
GAP_LIMITS = (0, 2, 5, 9, 19)
PRIOR = 1000
RATE = 0.5
PROTOCOL = {
    "version": VERSION, "models": MODELS, "gap_upper_bounds": GAP_LIMITS,
    "lags": LAGS, "pseudo_observations": PRIOR, "expanding_alpha_per_digit": ALPHA,
    "weight_rate": RATE, "window": WINDOW, "windows_required": 2,
    "pooling": "arithmetic_blend_of_conditional_rows",
    "guard": "positive_log_and_brier_edges_in_both_preceding_windows",
    "tie_break": "first_lexicographic_maximum_except_uniform_reference",
}
PROTOCOL_HASH = digest(canonical(PROTOCOL))


@dataclass
class Distribution:
    """Each layer has one shared row or ten rows indexed by the preceding digit."""
    layers: list
    number: str
    norm2: float

    def probability(self, digits: tuple[int, ...]) -> float:
        return prod(table[0 if len(table) == 1 else digits[i-1]][digit]
                    for i, (table, digit) in enumerate(zip(self.layers, digits)))

    def score(self, digits: tuple[int, ...]) -> tuple[float, float]:
        p = self.probability(digits)
        return log(p * 10000), 2 * p - self.norm2 - 0.0001


def independent(rows, *, reference=None):
    number = reference or "".join(str(row.index(max(row))) for row in rows)
    return Distribution([[row] for row in rows], number,
                        prod(fsum(p*p for p in row) for row in rows))


def chain(layers):
    """Backward recursion for the global mode and sum of all 10,000 squared masses."""
    best, total = [1.0] * 10, [1.0] * 10
    path = []
    for matrix in reversed(layers):
        maxima, sums, choices = [], [], []
        for row in matrix:
            masses = [p * b for p, b in zip(row, best)]
            top = max(masses)
            maxima.append(top)
            choices.append(masses.index(top))
            sums.append(fsum(p * p * s for p, s in zip(row, total)))
        best, total = maxima, sums
        path.append(choices)
    prev = 0
    number = ""
    for choices in reversed(path):
        prev = choices[prev]
        number += str(prev)
    return Distribution(layers, number, total[0])


def blend(models, weights):
    """Pool normalized conditional rows. The resulting joint is a Markov chain."""
    if weights["uniform"] == 1.0:
        return models["uniform"]
    layers = []
    for i in range(4):
        shared = [0.0] * 10
        for name in ("uniform", "expanding", "gap", "lag"):
            for digit, p in enumerate(models[name].layers[i][0]):
                shared[digit] += weights[name] * p
        tables = models["adjacent"].layers[i]
        layers.append([[base + weights["adjacent"] * p for base, p in zip(shared, row)]
                       for row in tables])
    return chain(layers)


class Scores:
    """Two disjoint rolling windows. Removed models still receive shadow scores."""

    def __init__(self):
        self.recent = deque()
        self.older = deque()
        self.sums = [[0, 0], [0, 0]]

    def append(self, score):
        # Fixed-point sums avoid cancellation when a window of neutral scores rolls in.
        incoming = (round(score[0] * 10**12), round(score[1] * 10**16))
        for window, totals in zip((self.recent, self.older), self.sums):
            for i in (0, 1):
                totals[i] += incoming[i]
            window.append(incoming)
            if len(window) <= WINDOW:
                break
            incoming = window.popleft()
            for i in (0, 1):
                totals[i] -= incoming[i]

    def status(self):
        if len(self.older) < WINDOW:
            return "warming_up"
        recent, older = (min(total) > 0 for total in self.sums)
        if older:
            return "active" if recent else "deteriorated"
        return "insufficient_consistency"


def weights(scores, allowed):
    """Uniform is always eligible, including during warm-up and after demotion."""
    logs = {"uniform": 0.0}
    logs.update({name: RATE * scores[name].sums[0][0] / 10**12 for name in allowed})
    peak = max(logs.values())
    raw = {name: exp(value - peak) for name, value in logs.items()}
    total = fsum(raw.values())
    return {name: raw.get(name, 0.0) / total for name in BASES}


@dataclass
class Forecast:
    target_round: int
    training_rounds: int
    models: dict
    weights: dict
    states: dict

    def record(self):
        """Bind the forecast, selection and conditional probabilities before scoring."""
        distribution = {name: [[[round(p, 13) for p in row] for row in matrix]
                               for matrix in model.layers]
                        for name, model in self.models.items()}
        return {
            "version": VERSION, "protocol_sha256": PROTOCOL_HASH,
            "target_round": self.target_round, "data_cutoff_round": self.target_round - 1,
            "training_rounds": self.training_rounds,
            "distribution_sha256": digest(canonical(distribution)),
            "numbers": {name: model.number for name, model in self.models.items()},
            "weights": {key: {name: round(w, 12) for name, w in values.items()}
                        for key, values in self.weights.items()},
            "states": self.states, "mode": "straight", "tickets_per_model": 1,
            "actual_purchase": False, "production_promotion_authorized": False,
            "prediction_skill_confirmed": False,
        }

    def grade(self, actual):
        digits = tuple(map(int, four_digits(actual)))
        results = {}
        for name, model in self.models.items():
            # Keep reference draws and uniform-only fallbacks exactly neutral.
            edges = (0.0, 0.0) if model is self.models["uniform"] else model.score(digits)
            results[name] = (int(model.number == actual), *edges)
        return results


class Stream:
    """Contiguous training data only. Missing draws cannot count as absent digits."""

    def __init__(self):
        self.last_round = 0
        self.frequency = ExpandingDigits()
        self.pairs = [[[0] * 10 for _ in range(10)] for _ in range(3)]
        self.last_seen = [[None] * 10 for _ in range(4)]
        self.gaps = [[[0, 0] for _ in range(len(GAP_LIMITS) + 1)] for _ in range(4)]
        self.repeats = [[0] * 4 for _ in LAGS]
        self.history = deque(maxlen=max(LAGS))
        self.scores = {name: Scores() for name in EXPERTS}

    def _gap(self, pos, digit):
        last = self.last_seen[pos][digit]
        if last is None:
            return None
        return self.gaps[pos][bisect_left(GAP_LIMITS, self.last_round - last)]

    def _gap_rows(self):
        rows = []
        for pos in range(4):
            row = []
            for digit in range(10):
                trials, hits = self._gap(pos, digit) or (0, 0)
                row.append((hits + PRIOR / 10) / (trials + PRIOR))
            total = fsum(row)
            rows.append([p / total for p in row])
        return rows

    def _lag_rows(self):
        rows = []
        for pos in range(4):
            mass = [0.0] * 10
            base = 0.0
            for lag, matches in zip(LAGS, self.repeats):
                if len(self.history) < lag:
                    base += 0.1
                    continue
                trials = self.frequency.n - lag
                p = (matches[pos] + PRIOR / 10) / (trials + PRIOR)
                other = (1 - p) / 9
                base += other
                mass[self.history[-lag][pos]] += p - other
            rows.append([(base + delta) / len(LAGS) for delta in mass])
        return rows

    def _experts(self):
        marginals = self.frequency.probabilities()
        layers = [[marginals[0]]]
        for counts, q in zip(self.pairs, marginals[1:]):
            matrix = []
            for row in counts:
                total = sum(row) + PRIOR
                matrix.append([(c + PRIOR * p) / total for c, p in zip(row, q)])
            layers.append(matrix)
        return {"expanding": independent(marginals), "adjacent": chain(layers),
                "gap": independent(self._gap_rows()), "lag": independent(self._lag_rows())}

    def predict(self, rnd):
        if type(rnd) is not int or not self.last_round or rnd != self.last_round + 1:
            raise ValueError("adaptive forecast requires the immediately preceding result")
        models = {"uniform": independent([[0.1] * 10] * 4, reference=uniform_numbers(rnd)[0]),
                  **self._experts()}
        states = {name: memory.status() for name, memory in self.scores.items()}
        active = [name for name in EXPERTS if states[name] == "active"]
        policy = {"adaptive": weights(self.scores, EXPERTS), "guarded": weights(self.scores, active)}
        for name, vector in policy.items():
            models[name] = blend(models, vector)
        return Forecast(rnd, self.frequency.n, models, policy, states)

    def observe(self, rnd, actual, *, prediction=None):
        """Score a fixed prediction, update expert windows, then learn this outcome."""
        digits = tuple(map(int, four_digits(actual)))
        if type(rnd) is not int or rnd <= self.last_round:
            raise ValueError("adaptive history must increase strictly")
        if prediction is not None and (rnd != prediction.target_round or rnd != self.last_round + 1):
            raise ValueError("forecast and result are misaligned")
        if self.last_round and rnd != self.last_round + 1:
            self.__init__()
        grades = None
        if self.last_round:
            if prediction is not None:
                grades = prediction.grade(actual)
                for name in EXPERTS:
                    self.scores[name].append(grades[name][1:])
            else:
                # Rebuilding a verified prefix needs no ensemble ranking.
                for name, model in self._experts().items():
                    self.scores[name].append(model.score(digits))
        for pos, digit in enumerate(digits):
            for candidate in range(10):
                bucket = self._gap(pos, candidate)
                if bucket is not None:
                    bucket[0] += 1
                    bucket[1] += int(candidate == digit)
            self.last_seen[pos][digit] = rnd
            if pos:
                self.pairs[pos - 1][digits[pos - 1]][digit] += 1
        for lag, matches in zip(LAGS, self.repeats):
            if len(self.history) >= lag:
                for pos, digit in enumerate(digits):
                    matches[pos] += int(self.history[-lag][pos] == digit)
        self.history.append(digits)
        self.frequency.append(actual)
        self.last_round = rnd
        return grades


def frozen_record(prior, target):
    stream = Stream()
    for row in prior:
        stream.observe(row["round"], row["winning_number"])
    return stream.predict(target).record()
