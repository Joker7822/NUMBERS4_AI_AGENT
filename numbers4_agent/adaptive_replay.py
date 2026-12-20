"""Historical and witnessed comparisons using exactly one STRAIGHT number per policy."""
from __future__ import annotations

import csv
from datetime import date
from math import fsum
from pathlib import Path

from .adaptive import BASES, EXPERTS, MODELS, PROTOCOL, PROTOCOL_HASH, VERSION, Stream
from .historical_archive import load_archive
from . import consensus, ranking, rank_tracking
from .statistics import binomial_right_tail
from .store import canonical

SPLIT = 5000
PERIOD = 500
# Six non-reference policies, evaluated for the full history and both time segments.
COMPARISONS = (len(MODELS) - 1) * 3


class Results:
    """Accept scored forecasts only. A fallback draw is still one evaluation."""

    def __init__(self):
        self.scores = {name: [] for name in MODELS}
        self.fallbacks = 0
        self.demotions = {name: 0 for name in EXPERTS}
        self.deterioration = {name: 0 for name in EXPERTS}
        self.first = self.last = None

    def add(self, forecast, grades, previous=None):
        rnd = forecast.target_round
        if self.last is not None and rnd <= self.last:
            raise ValueError("duplicate or reversed evaluation")
        self.first = self.first or rnd
        self.last = rnd
        for name in MODELS:
            self.scores[name].append(grades[name])
        self.fallbacks += int("active" not in forecast.states.values())
        for name, state in forecast.states.items():
            self.deterioration[name] += int(state == "deteriorated")
            if previous and previous[name] == "active" and state != "active":
                self.demotions[name] += 1

    def summary(self, *, historical=False):
        n = len(self.scores["uniform"])
        metrics = {}
        for name, scores in self.scores.items():
            hits = sum(row[0] for row in scores)
            values = {
                "straight_hits": hits,
                "mean_log_edge": round(fsum(row[1] for row in scores) / n, 12) if n else None,
                "mean_brier_edge": round(fsum(row[2] for row in scores) / n, 15) if n else None,
            }
            if n and historical and name != "uniform":
                tail = binomial_right_tail(n, hits, 1 / 10000)
                values["hit_tail_exploratory"] = tail
                values["bonferroni_hit_tail_exploratory"] = min(1.0, COMPARISONS * tail)
            metrics[name] = values
        return {
            "first_round": self.first, "last_round": self.last, "evaluated_draws": n,
            "uniform_expected_hits": n / 10000, "models": metrics,
            "guarded_uniform_only_draws": self.fallbacks, "demotions": self.demotions.copy(),
            "deterioration_draws": self.deterioration.copy(),
            "prediction_skill_confirmed": False, "production_promotion_authorized": False,
            "actual_purchase": False,
        }


def stability(results, rows):
    """Describe disjoint complete blocks with no refitting, tests or model changes."""
    count, remainder = divmod(len(rows) - 1, PERIOD)
    positive = {name: 0 for name in MODELS if name != "uniform"}
    periods = []
    for index in range(count):
        start, stop = index * PERIOD, (index + 1) * PERIOD
        part = {"first_round": start + 2, "last_round": stop + 1,
                "first_date": rows[start + 1]["draw_date"], "last_date": rows[stop]["draw_date"]}
        for name in positive:
            scores = results.scores[name][start:stop]
            edge = round(fsum(r[1] for r in scores) / PERIOD, 12)
            brier = round(fsum(r[2] for r in scores) / PERIOD, 15)
            positive[name] += int(edge > 0 and brier > 0)
            if name == "adaptive":
                part.update(mean_log_edge=edge, mean_brier_edge=brier,
                            straight_hits=sum(r[0] for r in scores))
        periods.append(part)
    return {"block_size": PERIOD, "full_blocks": count, "remaining_draws": remainder,
            "both_scores_positive": positive, "adaptive_blocks": periods}


def _csv_header():
    return ["round", "draw_date", "data_cutoff_round", "actual",
            *(name + "_number" for name in MODELS),
            *(name + "_state" for name in EXPERTS),
            *(policy + "_" + name + "_weight" for policy in ("adaptive", "guarded") for name in BASES),
            "scope"]


def evaluate(rows, *, csv_file=None, ranks=None):
    if len(rows) < 2:
        raise ValueError("two or more historical draws required")
    writer = csv.writer(csv_file, lineterminator="\n") if csv_file is not None else None
    if writer:
        writer.writerow(_csv_header())
    stream = Stream()
    all_draws, early, late = Results(), Results(), Results()
    matches = []
    previous_states = None
    previous_date = ""
    for rnd, row in enumerate(rows, 1):
        day = row["draw_date"]
        if (type(row.get("round")) is not int or row["round"] != rnd or not isinstance(day, str)
                or date.fromisoformat(day).isoformat() != day or day <= previous_date):
            raise ValueError("adaptive history must be consecutive and chronological from draw 1")
        previous_date = day
        prediction = stream.predict(rnd) if rnd > 1 else None
        if prediction and ranks is not None:
            ranks.score(prediction, day, row["winning_number"])
        grades = stream.observe(rnd, row["winning_number"], prediction=prediction)
        if not prediction:
            continue
        all_draws.add(prediction, grades, previous_states)
        (early if rnd <= SPLIT else late).add(prediction, grades, previous_states)
        previous_states = prediction.states
        matched = [name for name in MODELS if grades[name][0]]
        if matched:
            matches.append({"round": rnd, "draw_date": day, "data_cutoff_round": rnd - 1,
                            "winning_number": row["winning_number"], "models": matched})
        if writer:
            writer.writerow([rnd, day, rnd-1, row["winning_number"],
                             *(prediction.models[name].number for name in MODELS),
                             *(prediction.states[name] for name in EXPERTS),
                             *(round(prediction.weights[k][name], 12)
                               for k in ("adaptive", "guarded") for name in BASES),
                             "secondary_replay_only_not_issued"])
    upcoming = stream.predict(len(rows)+1)
    if ranks is not None:
        ranks.consensus_next = ranking.consensus_head(upcoming).record(upcoming.target_round, ranking.PROTOCOL_HASH)
    return {
        "version": VERSION, "protocol": PROTOCOL, "protocol_sha256": PROTOCOL_HASH,
        "scope": "secondary_replay_only_not_issued",
        "first_evaluated_date": rows[1]["draw_date"], "last_draw_date": rows[-1]["draw_date"],
        "last_round": len(rows), "split_round": SPLIT, "tickets_per_model": 1,
        "all": all_draws.summary(historical=True), "early": early.summary(historical=True),
        "late": late.summary(historical=True) if len(rows) > SPLIT else None,
        "next": upcoming.record(), "hit_test_family_size": COMPARISONS,
        "historical_matches": matches,
        "stability": stability(all_draws, rows),
        "independent_holdout": False, "officially_verified": False,
        "prediction_skill_confirmed": False, "production_promotion_authorized": False,
        "actual_purchase": False, "purchase_decision": "SKIP",
    }


def audit(root: Path, *, csv_file=None):
    rows, meta = load_archive(root)
    report = evaluate(rows, csv_file=csv_file)
    report["archive_git_blob_sha1"] = meta["git_blob_sha1"]
    return report


def ranked_reports(rows, archive_hash, *, csv_file=None, prefix=()):
    ranks = ranking.Replay(csv_file, prefix)
    baseline = evaluate(rows, ranks=ranks)
    baseline["archive_git_blob_sha1"] = archive_hash
    report = ranks.report(baseline["next"], archive_hash, rows[-1]["draw_date"])
    for key in ("all", "early", "late"):
        if baseline[key] is None:
            continue
        for name in MODELS:
            if report[key]["models"][name]["hits"]["1"] != baseline[key]["models"][name]["straight_hits"]:
                raise ValueError("rank-one results differ from frozen tickets")
    report["tracking"] = rank_tracking.describe(ranks.history)
    report["consensus"] = consensus.report(ranks.consensus_scores, report["tracking"], ranks.consensus_next,
                                            ranking.PROTOCOL_HASH)
    return baseline, report


def audit_ranks(root: Path, *, csv_file=None):
    rows, meta = load_archive(root)
    return ranked_reports(rows, meta["git_blob_sha1"], csv_file=csv_file)[1]


class Prospective:
    """Advance through verified data once, with no fabricated legacy forecasts."""

    def __init__(self):
        self.stream = Stream()
        self.consumed = 0
        self.results = Results()
        self.rank_selector = ranking.Selector()
        self.rank_results = ranking.Metrics()
        self.top_rows = []
        self.consensus_scores = []
        self.integrity_blocker = None
        self.previous = None

    def reproduce(self, prior, forecast, actual):
        """Caller checks primary evidence, the freeze deadline and GitHub receipts."""
        rnd = forecast["round"]
        self.rank_selector = ranking.advance(self.stream, self.rank_selector, prior[self.consumed:])
        self.consumed = len(prior)
        prediction = self.stream.predict(rnd)
        record = prediction.record()
        if canonical(record) != canonical(forecast["adaptive_research"]):
            self.integrity_blocker = "adaptive_research_changed_after_publication"
            return False
        if "rank_research" in forecast:
            stored = forecast["rank_research"]
            # Legacy events never receive a synthetic second prediction or grade.
            legacy = isinstance(stored, dict) and "top_choice" not in stored
            choice = self.rank_selector.record(record, legacy=legacy)
            head = None
            if not legacy and isinstance(stored, dict) and "consensus" in stored:
                head = ranking.consensus_head(prediction)
                choice["consensus"] = head.record(rnd, ranking.PROTOCOL_HASH)
            if canonical(choice) != canonical(forecast["rank_research"]):
                self.integrity_blocker = "rank_research_changed_after_publication"
                return False
            ranks = ranking.winning_ranks(prediction, actual)
            baseline = choice["selected_model"]
            self.rank_results.add(rnd, baseline, ranks)
            if not legacy:
                other = choice["top_choice"]
                model = other["selected_model"]
                positions = {**ranks, "selector": ranks[baseline], "challenger": ranks[model]}
                self.top_rows.append(ranking.RankRow(rnd, forecast["draw_date"], actual,
                                                     baseline, model, choice["number"] != other["number"],
                                                     positions))
                if head is not None:
                    self.consensus_scores.append(consensus.score(
                        head, prediction, actual, positions, choice["number"], other["number"]))
        previous = self.previous if self.results.last == rnd - 1 else None
        self.results.add(prediction, prediction.grade(actual), previous)
        self.previous = prediction.states
        return True
