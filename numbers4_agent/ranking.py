"""Research-only ranks of STRAIGHT outcomes and past-only one-ticket choices."""
from __future__ import annotations

from bisect import bisect_left
from collections import deque
import csv
from pathlib import Path

from .adaptive import MODELS, PROTOCOL_HASH as ADAPTIVE_HASH, Stream, WINDOW
from .online_learning import uniform_rng
from .rules import four_digits, OUTCOMES
from .statistics import binomial_right_tail
from .store import canonical, digest

VERSION = "numbers4-straight-rank-v1"
METHODS = (*MODELS, "selector")
CUTOFFS = (1, 5, 10, 50, 100)
EXPECTED = (OUTCOMES + 1) / 2
SCALE = 10**13
SPLIT = 5000
BLOCK = 500
TESTS = (len(METHODS) - 1) * len(CUTOFFS) * 3
PROTOCOL = {
    "version": VERSION, "adaptive_sha256": ADAPTIVE_HASH, "methods": METHODS,
    "ranking": "frozen_pick_first_then_descending_integer_product_then_ascending_number",
    "scale": SCALE, "uniform": "uniform_rng_full_sample_without_replacement",
    "selection": "minimize_worse_then_total_rank_sum_both_below_uniform_mean_then_protocol_order",
    "fallback": "uniform", "window": WINDOW, "windows": 2, "cutoffs": CUTOFFS,
    "split_round": SPLIT, "block_size": BLOCK,
}
PROTOCOL_HASH = digest(canonical(PROTOCOL))
SAFETY = {"production_promotion_authorized": False, "prediction_skill_confirmed": False,
          "actual_purchase": False, "tickets_per_model": 1}


def _mass(layers, n):
    a, b, c, d = n // 1000, (n // 100) % 10, (n // 10) % 10, n % 10
    first, second, third, fourth = layers
    return first[0][a] * second[a][b] * third[b][c] * fourth[c][d]


def rank_number(model, actual):
    """1-based rank over 0000..9999, keeping the already committed ticket first.

    For each of 100 prefixes, binary search its sorted 100 suffixes. Conditional
    layers need at most ten distinct suffix tables. Integer products make ties
    transitive and independent of the order of floating-point multiplication.
    """
    outcome = int(four_digits(actual))
    pick = int(four_digits(model.number))
    if pick == outcome:
        return 1
    tables = []
    for layer in model.layers:
        rows = [[round(x * SCALE) for x in row] for row in layer]
        tables.append(rows * 10 if len(rows) == 1 else rows)
    target = _mass(tables, outcome)
    first, second, third, fourth = tables
    prefix, suffix = divmod(outcome, 100)
    ahead = 0
    tails = None
    for b in range(10):
        if b == 0 or third[b] is not third[0]:
            tails = sorted((-p * q, 10*c + d) for c, p in enumerate(third[b])
                           for d, q in enumerate(fourth[c]))
        for a, p in enumerate(first[0]):
            quotient, remainder = divmod(target, p * second[a][b])
            # No suffix of mass 'quotient' can tie if the division was inexact.
            ab = 10*a + b
            boundary = 0 if remainder or ab > prefix else (suffix if ab == prefix else 100)
            ahead += bisect_left(tails, (-quotient, boundary))
    # Move the frozen winner ahead exactly once if rounding or a tie put it later.
    return 1 + ahead + int((-_mass(tables, pick), pick) > (-target, outcome))


def winning_ranks(forecast, actual):
    """Rank the result, never conditioning the order itself on that result."""
    outcome = int(four_digits(actual))
    reference = forecast.models["uniform"]
    order = uniform_rng(forecast.target_round).sample(range(OUTCOMES), OUTCOMES)
    if order[0] != int(reference.number):
        raise ValueError("ranking reference diverges from the one-ticket benchmark")
    ranks = {"uniform": order.index(outcome) + 1}
    for name in MODELS[1:]:
        model = forecast.models[name]
        ranks[name] = ranks["uniform"] if model is reference else rank_number(model, actual)
    return ranks


class Selector:
    """Only results through the last observed round can influence the next pick."""

    def __init__(self):
        self.windows = [deque(), deque()]
        self.totals = [dict.fromkeys(MODELS[1:], 0) for _ in self.windows]

    def update(self, ranks):
        row = {name: ranks[name] for name in MODELS[1:]}
        for window, sums in zip(self.windows, self.totals):
            for name, rank in row.items():
                sums[name] += rank
            window.append(row)
            if len(window) <= WINDOW:
                return
            row = window.popleft()
            for name, rank in row.items():
                sums[name] -= rank

    def choice(self):
        if len(self.windows[1]) < WINDOW:
            return "uniform", "warmup"
        candidates = []
        for i, name in enumerate(MODELS[1:]):
            pair = [sums[name] for sums in self.totals]
            if max(pair) < EXPECTED * WINDOW:
                candidates.append((max(pair), sum(pair), i, name))
        if not candidates:
            return "uniform", "no_eligible_model"
        return min(candidates)[-1], "two_windows"

    def record(self, adaptive_record):
        name, reason = self.choice()
        target = adaptive_record["target_round"]
        return {
            "version": VERSION, "protocol_sha256": PROTOCOL_HASH, **SAFETY,
            "target_round": target, "data_cutoff_round": target-1,
            "selected_model": name, "number": adaptive_record["numbers"][name], "reason": reason,
            "window_sizes": [len(w) for w in self.windows],
            "recent_then_older_rank_sums": [s.copy() for s in self.totals],
            "adaptive_record_sha256": digest(canonical(adaptive_record)),
        }


def advance(stream, selector, prior):
    """Recover the last two rank windows, discarding state across verified gaps."""
    for i, row in enumerate(prior):
        rnd, actual = row["round"], row["winning_number"]
        if stream.last_round and stream.last_round + 1 != rnd:
            selector = Selector()
        if stream.last_round and stream.last_round + 1 == rnd and i >= len(prior) - 2*WINDOW:
            prediction = stream.predict(rnd)
            selector.update(winning_ranks(prediction, actual))
            stream.observe(rnd, actual, prediction=prediction)
        else:
            stream.observe(rnd, actual)
    return selector


def frozen_records(prior, target):
    stream = Stream()
    selector = advance(stream, Selector(), prior)
    adaptive_record = stream.predict(target).record()
    return adaptive_record, selector.record(adaptive_record)


class Metrics:
    """Counts compare the same draws. Top-K coverage is not K purchases."""

    def __init__(self):
        self.n = 0
        self.first = self.last = None
        self.sums = dict.fromkeys(METHODS, 0)
        self.hits = {name: dict.fromkeys(CUTOFFS, 0) for name in METHODS}
        self.choices = dict.fromkeys(MODELS, 0)
        self.choice_hits = dict.fromkeys(MODELS, 0)

    def add(self, rnd, choice, ranks):
        if self.last is not None and rnd <= self.last:
            raise ValueError("ranking results must increase")
        self.first, self.last = self.first or rnd, rnd
        self.n += 1
        self.choices[choice] += 1
        self.choice_hits[choice] += int(ranks[choice] == 1)
        for name in METHODS:
            position = ranks[choice if name == "selector" else name]
            self.sums[name] += position
            for k in CUTOFFS:
                self.hits[name][k] += int(position <= k)

    def summary(self, *, tests=False):
        models = {}
        for name in METHODS:
            counts = self.hits[name]
            entry = {"mean_rank": round(self.sums[name]/self.n, 6) if self.n else None,
                     "hits": {str(k): n for k, n in counts.items()}}
            if tests and name != "uniform":
                entry["bonferroni_p"] = {
                    str(k): min(1.0, TESTS * binomial_right_tail(self.n, n, k/OUTCOMES))
                    for k, n in counts.items()}
            models[name] = entry
        return {"evaluated_draws": self.n, "first_round": self.first, "last_round": self.last,
                "choices": self.choices.copy(), "choice_hits": self.choice_hits.copy(),
                "models": models}


def historical_prefix(root: Path, rows):
    """Optional dashboard acceleration, never used for official or CLI scoring.

    Tie all three inputs to the dated audit. If any differ, compute fresh ranks.
    Future draws still run through the complete rolling history.
    """
    path = root / "research/straight_ranks_7139.csv"
    if (len(rows) < 7139 or not path.is_file() or
            PROTOCOL_HASH != "43bdeb6813d715e7317d324f54f2009dd4b64eac7de0e8eced3fc2fd74305e3e" or
            digest(canonical(rows[:7139])) != "20d507f436e2547d02516e5d28a36a182afb71c4ebe0fe7b79de9d67d0b8ac55"):
        return ()
    data = path.read_bytes()
    if digest(data) != "a5fee3cd0b1f98b745f4adc049184127906282a9b619d855e530664d297eead3":
        return ()
    return list(csv.DictReader(data.decode("ascii").splitlines()))


class Replay:
    """Share the adaptive replay's forecast objects without changing its state."""

    def __init__(self, csv_file=None, prefix=()):
        self.prefix = prefix
        self.selector = Selector()
        self.all, self.early, self.late = Metrics(), Metrics(), Metrics()
        self.blocks = []
        self.matches = []
        self.writer = csv.writer(csv_file, lineterminator="\n") if csv_file is not None else None
        if self.writer:
            self.writer.writerow(["round", "draw_date", "data_cutoff_round", "actual",
                                  "selected_model", "selected_number", "reason",
                                  *(name+"_rank" for name in METHODS), "scope"])

    def score(self, forecast, day, actual):
        rnd = forecast.target_round
        if rnd != self.all.n + 2:
            raise ValueError("rank replay must start at draw 2 and be consecutive")
        choice, reason = self.selector.choice()
        selected = forecast.models[choice].number
        if self.all.n < len(self.prefix):
            row = self.prefix[self.all.n]
            if (int(row["round"]), row["actual"], row["selected_model"], row["selected_number"]) != (
                    rnd, actual, choice, selected):
                raise ValueError("ranking prefix differs from the original replay")
            ranks = {name: int(row[name+"_rank"]) for name in MODELS}
        else:
            ranks = winning_ranks(forecast, actual)
        if any((ranks[name] == 1) != (forecast.models[name].number == actual) for name in MODELS):
            raise ValueError("ranking first place does not match the frozen ticket")
        if self.all.n % BLOCK == 0:
            self.blocks.append(Metrics())
        if ranks[choice] == 1:
            self.matches.append({"round": rnd, "draw_date": day, "number": selected,
                                 "selected_model": choice, "reason": reason})
        for part in (self.all, self.early if rnd <= SPLIT else self.late, self.blocks[-1]):
            part.add(rnd, choice, ranks)
        if self.writer:
            self.writer.writerow([rnd, day, rnd-1, actual, choice, selected, reason,
                                  *(ranks[name] for name in MODELS), ranks[choice],
                                  "secondary_replay_only_not_issued"])
        self.selector.update(ranks)

    def report(self, adaptive_record, archive_hash, day):
        if not self.all.n or self.all.last + 1 != adaptive_record["target_round"]:
            raise ValueError("rank replay does not cover the forecast prefix")
        return {
            "version": VERSION, "protocol": PROTOCOL, "protocol_sha256": PROTOCOL_HASH,
            **SAFETY, "archive_git_blob_sha1": archive_hash, "last_draw_date": day,
            "scope": "secondary_replay_only_not_issued", "last_round": self.all.last,
            "independent_holdout": False, "officially_verified": False,
            "uniform_expected_rank": EXPECTED, "hit_test_family_size": TESTS,
            "historical_selector_matches": self.matches,
            "all": self.all.summary(tests=True), "early": self.early.summary(tests=True),
            "late": self.late.summary(tests=True) if self.late.n else None,
            "blocks": [m.summary() for m in self.blocks], "next": self.selector.record(adaptive_record),
        }
