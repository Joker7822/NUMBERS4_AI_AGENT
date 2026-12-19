"""Independent enumeration, time isolation, ties and provenance for STRAIGHT ranks."""
import csv
from io import StringIO
from itertools import product
import json
from math import prod
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from numbers4_agent import ranking
from numbers4_agent.adaptive import independent, Stream, MODELS
from numbers4_agent.adaptive_replay import ranked_reports, evaluate
from numbers4_agent.historical_archive import load_archive
from numbers4_agent.online_learning import uniform_numbers, uniform_rng
from numbers4_agent.store import canonical

ROOT = Path(__file__).resolve().parents[1]


def example():
    return [dict(round=i+1, draw_date=f"2025-01-{i+1:02}", winning_number=n)
            for i, n in enumerate(["0291", "1200", "1001", "8904", "4411", "0000", "9938"])]


def enumerate_order(model):
    def value(digits):
        return prod(round(layer[0 if len(layer) == 1 else digits[i - 1]][digit]*10**13)
                    for i, (layer, digit) in enumerate(zip(model.layers, digits)))
    masses = [value(d) for d in product(range(10), repeat=4)]
    order = sorted(range(10000), key=lambda i: (-masses[i], i))
    order.remove(int(model.number))
    return [int(model.number), *order]


class RankTests(unittest.TestCase):
    def test_all_cutoff_boundaries_against_full_sort(self):
        stream = Stream()
        for row in example():
            stream.observe(row["round"], row["winning_number"])
        forecast = stream.predict(8)
        for name in MODELS[1:-1]:
            model = forecast.models[name]
            order = enumerate_order(model)
            for pos in (1, 2, 5, 6, 10, 11, 50, 51, 100, 101, 1439, 5000, 9999, 10000):
                with self.subTest(name=name, position=pos):
                    self.assertEqual(ranking.rank_number(model, f"{order[pos-1]:04}"), pos)

    def test_all_ties_and_frozen_top_pick_preserve_leading_zeroes(self):
        model = independent([[0.1]*10]*4, reference="0500")
        for actual, pos in (("0000", 2), ("0499", 501), ("0500", 1), ("0501", 502), ("9999", 10000)):
            self.assertEqual(ranking.rank_number(model, actual), pos)
        for bad in ("0", "00001", 500, "abcd"):
            with self.assertRaises(ValueError):
                ranking.rank_number(model, bad)

    def test_seeded_reference_and_guarded_fallback_share_the_whole_permutation(self):
        stream = Stream()
        stream.observe(7100, "0001")
        forecast = stream.predict(7101)
        order = uniform_rng(7101).sample(range(10000), 10000)
        self.assertEqual(len(set(order)), 10000)
        self.assertEqual(f"{order[0]:04}", uniform_numbers(7101)[0])
        for pos in (1, 11, 100, 4321, 10000):
            ranks = ranking.winning_ranks(forecast, f"{order[pos-1]:04}")
            self.assertEqual(ranks["guarded"], pos)
            self.assertEqual(ranks["uniform"], pos)

    def test_choice_uses_two_complete_windows_worst_mean_then_total_then_fixed_order(self):
        selector = ranking.Selector()
        def add(n, **overrides):
            for _ in range(n):
                selector.update({**dict.fromkeys(MODELS, 5001), **overrides})
        add(250, expanding=100, adjacent=400, adaptive=400, gap=4900)
        add(249, expanding=5000, adjacent=400, adaptive=400, gap=1)
        self.assertEqual(selector.choice(), ("uniform", "warmup"))
        add(1, expanding=5000, adjacent=400, adaptive=400, gap=1)
        self.assertEqual(selector.choice(), ("adjacent", "two_windows"))
        add(1, expanding=5000, adjacent=400, adaptive=399, gap=1)
        self.assertEqual(selector.choice(), ("adaptive", "two_windows"))
        add(250)
        self.assertEqual(selector.choice(), ("uniform", "no_eligible_model"))
        add(500, expanding=5000)
        self.assertEqual(selector.choice(), ("expanding", "two_windows"))

    def test_previous_result_can_change_next_selection_only(self):
        rows = example()
        def replay(data):
            out = StringIO()
            _, report = ranked_reports(data, "a"*40, csv_file=out)
            return list(csv.DictReader(StringIO(out.getvalue()))), report
        first, report = replay(rows)
        changed, _ = replay([*rows[:-1], dict(rows[-1], winning_number="8832")])
        self.assertEqual(first[:-1], changed[:-1])
        for key in ("selected_model", "selected_number", "reason", "data_cutoff_round"):
            self.assertEqual(first[-1][key], changed[-1][key])
        self.assertEqual(first[-1]["data_cutoff_round"], "6")
        self.assertEqual(report["all"]["choices"]["uniform"], 6)
        self.assertEqual(report["blocks"][0]["evaluated_draws"], 6)
        self.assertIsNone(report["late"])
        self.assertEqual(report["all"]["models"]["selector"]["hits"],
                         report["all"]["models"]["uniform"]["hits"])
        self.assertEqual(report["next"], ranking.frozen_records(rows, 8)[1])

    def test_incremental_rank_recovery_matches_a_fresh_verified_prefix_after_gaps(self):
        rows = example()
        rows += [dict(rows[0], round=10), dict(rows[1], round=11)]
        stream = Stream()
        selector = ranking.Selector()
        for i, row in enumerate(rows):
            selector = ranking.advance(stream, selector, [row])
            target = row["round"] + 1
            adaptive_record, record = ranking.frozen_records(rows[:i+1], target)
            self.assertEqual(adaptive_record, stream.predict(target).record())
            self.assertEqual(selector.record(adaptive_record), record)
        self.assertEqual(record["window_sizes"], [1, 0])
        self.assertEqual(adaptive_record["training_rounds"], 2)

    def test_full_recovery_can_skip_only_obsolete_ranks(self):
        rows = [{"round": n, "winning_number": f"{(n*31)%10000:04}"} for n in range(1, 521)]
        stream, selector = Stream(), ranking.Selector()
        def fixed(f, number):
            return dict.fromkeys(MODELS, f.target_round)
        with patch.object(ranking, "winning_ranks", side_effect=fixed) as score:
            selector = ranking.advance(stream, selector, rows)
            self.assertEqual(score.call_count, 500)
        self.assertEqual(selector.totals[0]["lag"], sum(range(271, 521)))
        self.assertEqual(selector.totals[1]["lag"], sum(range(21, 271)))
        self.assertEqual(stream.frequency.n, 520)

    def test_report_counts_and_corrected_tail(self):
        stats = ranking.Metrics()
        stats.add(2, "uniform", dict.fromkeys(MODELS, 1))
        stats.add(3, "lag", dict.fromkeys(MODELS, 6))
        stats.add(4, "gap", dict.fromkeys(MODELS, 101))
        result = stats.summary(tests=True)
        self.assertEqual(result["choice_hits"]["uniform"], 1)
        self.assertEqual(result["models"]["selector"]["hits"],
                         {"1": 1, "5": 1, "10": 2, "50": 2, "100": 2})
        self.assertAlmostEqual(result["models"]["selector"]["bonferroni_p"]["1"],
                               (1 - .9999**3) * 105)
        self.assertEqual(result["models"]["selector"]["mean_rank"], 36)
        with self.assertRaises(ValueError):
            stats.add(4, "lag", dict.fromkeys(MODELS, 1))

    def test_dashboard_acceleration_requires_matching_data_and_protocol(self):
        rows, _ = load_archive(ROOT)
        prefix = ranking.historical_prefix(ROOT, rows)
        self.assertEqual(len(prefix), 7138)
        self.assertEqual(ranking.historical_prefix(ROOT, rows[:7138]), ())
        self.assertEqual(ranking.historical_prefix(ROOT, rows + [rows[-1]]), prefix)
        with patch.object(ranking, "PROTOCOL_HASH", "a"*64):
            self.assertEqual(ranking.historical_prefix(ROOT, rows), ())
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "research/straight_ranks_7139.csv"
            path.parent.mkdir()
            path.write_text("untrusted", encoding="ascii")
            self.assertEqual(ranking.historical_prefix(Path(tmp), rows), ())
        rows[0]["winning_number"] = "1234"
        self.assertEqual(ranking.historical_prefix(ROOT, rows), ())

    def test_chronology_and_mismatched_rank_prefix_fail_closed(self):
        rows = example()
        with self.assertRaises(ValueError):
            ranked_reports(rows[:2]+rows[3:], "a"*40)
        bad = [{"round": "2", "actual": "1111", "selected_model": "uniform", "selected_number": "0012"}]
        with self.assertRaisesRegex(ValueError, "prefix"):
            ranked_reports(rows, "a"*40, prefix=bad)
        base, r = ranked_reports(rows, "a"*40)
        self.assertEqual(base["all"], evaluate(rows)["all"])
        self.assertFalse(r["actual_purchase"] or r["production_promotion_authorized"])
        self.assertEqual(r["next"]["target_round"], len(rows)+1)
        self.assertEqual(r["protocol_sha256"], ranking.PROTOCOL_HASH)
        fixed = json.loads((ROOT / "research/straight_ranks_7139.json").read_text())
        self.assertEqual(canonical(fixed["protocol"]), canonical(ranking.PROTOCOL))
