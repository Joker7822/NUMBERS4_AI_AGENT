"""Small full-enumeration oracles and past-only tests for STRAIGHT research."""
import csv
from datetime import date, timedelta
from io import StringIO
from itertools import product
from math import fsum, log
from pathlib import Path
import tempfile
import unittest

from numbers4_agent.adaptive import (
    EXPERTS, LAGS, MODELS, PRIOR, WINDOW, Scores, Stream, chain, frozen_record, weights,
)
from numbers4_agent.adaptive_replay import COMPARISONS, audit, evaluate
from numbers4_agent.expanding import ExpandingDigits
from numbers4_agent.online_learning import uniform_numbers


def history(n, start=1):
    return [{"round": i, "draw_date": (date(1998, 1, 1) + timedelta(days=i)).isoformat(),
             "winning_number": f"{(i * i * 379 + i * 7) % 10000:04d}"}
            for i in range(start, n + start)]


def train(rows):
    stream = Stream()
    for r in rows:
        stream.observe(r["round"], r["winning_number"])
    return stream


class AdaptiveTests(unittest.TestCase):
    def test_exact_map_score_and_normalization_over_10000_strings(self):
        state = train(history(80))
        prediction = state.predict(81)
        self.assertEqual(tuple(prediction.models), MODELS)
        for name, model in prediction.models.items():
            with self.subTest(name=name):
                q = []
                for digits in product(range(10), repeat=4):
                    p = 1.0
                    for pos, layer in enumerate(model.layers):
                        self.assertIn(len(layer), (1, 10))
                        p *= layer[0 if len(layer) == 1 else digits[pos-1]][digits[pos]]
                    q.append(p)
                self.assertAlmostEqual(fsum(q), 1.0, places=12)
                self.assertGreater(min(q), 0)
                self.assertAlmostEqual(q[int(model.number)], max(q), places=15)
                self.assertAlmostEqual(model.norm2, fsum(v*v for v in q), places=15)
                hit, edge, brier = prediction.grade("0072")[name]
                self.assertEqual(hit, int(model.number == "0072"))
                self.assertAlmostEqual(edge, log(q[72] * 10000), places=14)
                self.assertAlmostEqual(brier, 2*q[72] - fsum(v*v for v in q) - .0001, places=15)

    def test_mode_is_joint_not_greedy_and_ties_preserve_leading_zero(self):
        even = [.1] * 10
        tables = [[even], [even] * 10, [even] * 10, [even] * 10]
        self.assertEqual(chain(tables).number, "0000")
        tables[0] = [[.4, .36] + [.03] * 8]
        tables[1] = [even, [.91] + [.01] * 9] + [even] * 8
        self.assertEqual(chain(tables).number, "1000")

    def test_rebuilding_training_prefix_agrees_with_online_learning(self):
        rows = history(530)
        state = Stream()
        for row in rows:
            n = row["round"]
            f = state.predict(n) if n > 1 else None
            state.observe(n, row["winning_number"], prediction=f)
        self.assertEqual(state.predict(531).record(), frozen_record(rows, 531))
        self.assertNotIn("warming_up", state.predict(531).states.values())
        self.assertEqual(state.predict(531).models["uniform"].number, uniform_numbers(531)[0])

    def test_gap_age_and_exposures_are_computed_before_learning(self):
        state = Stream()
        for i, number in enumerate(["0000", "0100", "2000"], 1):
            state.observe(i, number)
        self.assertEqual(state.gaps[0][0], [2, 1])
        self.assertEqual(state.gaps[1][1], [1, 1])
        self.assertEqual(state._gap(0, 2), state.gaps[0][0])
        self.assertEqual(state._gap(0, 0), state.gaps[0][1])
        self.assertIsNone(state._gap(0, 9))
        self.assertGreater(state._gap_rows()[0][2], state._gap_rows()[0][9])

    def test_lags_have_exact_opportunities_and_same_position_counts(self):
        rows = history(40)
        state = train(rows)
        for pos in range(4):
            expected = [0.0] * 10
            for lag in LAGS:
                hits = sum(r["winning_number"][pos] == old["winning_number"][pos]
                           for r, old in zip(rows[lag:], rows))
                prob = (hits + PRIOR / 10) / (len(rows) - lag + PRIOR)
                previous = int(rows[-lag]["winning_number"][pos])
                for digit in range(10):
                    expected[digit] += (prob if digit == previous else (1 - prob) / 9) / len(LAGS)
            for actual, oracle in zip(state._lag_rows()[pos], expected):
                self.assertAlmostEqual(actual, oracle)

    def test_no_imputation_across_a_missing_draw(self):
        rows = history(25) + history(3, start=40)
        self.assertEqual(frozen_record(rows, 43), frozen_record(rows[-3:], 43))
        self.assertEqual(frozen_record(rows, 43)["training_rounds"], 3)
        for target in (40, 42, 44, True):
            with self.assertRaises(ValueError):
                frozen_record(rows, target)
        with self.assertRaisesRegex(ValueError, "increase"):
            frozen_record(rows + rows[-1:], 43)

    def test_warmup_demotion_exclusion_and_recovery(self):
        state = train(history(2))
        memory = Scores()
        state.scores["gap"] = memory
        for _ in range(2 * WINDOW - 1):
            memory.append((.02, .00001))
        self.assertEqual(memory.status(), "warming_up")
        self.assertEqual(state.predict(3).models["guarded"].number, uniform_numbers(3)[0])
        memory.append((.02, .00001))
        self.assertEqual(memory.status(), "active")
        f = state.predict(3)
        self.assertGreater(f.weights["guarded"]["gap"], f.weights["guarded"]["uniform"])
        self.assertEqual(f.weights["guarded"]["lag"], 0.0)
        for _ in range(WINDOW):
            memory.append((.02, -.00001))
        self.assertEqual(memory.status(), "deteriorated")
        f = state.predict(3)
        self.assertEqual(f.weights["guarded"]["gap"], 0.0)
        self.assertEqual(f.models["guarded"].number, uniform_numbers(3)[0])
        for _ in range(2 * WINDOW):
            memory.append((.02, .00001))
        self.assertEqual(memory.status(), "active")
        self.assertAlmostEqual(sum(weights(state.scores, EXPERTS).values()), 1)

    def test_change_actual_leaves_current_numbers_weights_and_states_unchanged(self):
        rows = history(515)
        def collect():
            buffer = StringIO()
            report = evaluate(rows, csv_file=buffer)
            return list(csv.DictReader(StringIO(buffer.getvalue()))), report
        before, report = collect()
        rows[-1]["winning_number"] = "9999"
        after, updated = collect()
        self.assertNotEqual(before[-1].pop("actual"), after[-1].pop("actual"))
        self.assertEqual(before, after)
        self.assertNotEqual(report["next"]["distribution_sha256"], updated["next"]["distribution_sha256"])
        self.assertEqual(len(before), len(rows)-1)
        for i, row in enumerate(before, 2):
            self.assertEqual(int(row["data_cutoff_round"]), i - 1)
            self.assertEqual(row["scope"], "secondary_replay_only_not_issued")
            self.assertEqual(row["uniform_number"], uniform_numbers(i)[0])
            self.assertEqual(len(row["adaptive_number"]), 4)

    def test_exact_random_tail_and_research_authority(self):
        rows = history(8)
        for r in rows:
            r["winning_number"] = "0000"
        r = evaluate(rows)
        self.assertEqual(r["early"], r["all"])
        self.assertIsNone(r["late"])
        e = r["all"]["models"]["adjacent"]
        self.assertEqual(e["straight_hits"], 7)
        self.assertAlmostEqual(e["hit_tail_exploratory"]/1e-28, 1)
        self.assertAlmostEqual(e["bonferroni_hit_tail_exploratory"]/1e-28, COMPARISONS)
        self.assertEqual(r["next"]["numbers"]["expanding"], "0000")
        self.assertFalse(r["production_promotion_authorized"])
        self.assertFalse(r["prediction_skill_confirmed"])
        self.assertFalse(r["independent_holdout"])
        self.assertFalse(r["actual_purchase"])

    def test_stability_counts_only_complete_blocks_without_resetting_training(self):
        rows = history(1005)
        replay = evaluate(rows)
        audit = replay["stability"]
        self.assertEqual((audit["full_blocks"], audit["remaining_draws"]), (2, 4))
        self.assertEqual(replay["all"]["evaluated_draws"], 1004)
        self.assertEqual([(b["first_round"], b["last_round"]) for b in audit["adaptive_blocks"]],
                         [(2, 501), (502, 1001)])
        self.assertEqual(audit["both_scores_positive"]["adaptive"],
                         sum(min(r["mean_log_edge"], r["mean_brier_edge"]) > 0
                             for r in audit["adaptive_blocks"]))
        self.assertEqual(evaluate(rows[:1001])["stability"]["adaptive_blocks"], audit["adaptive_blocks"])
        self.assertEqual(evaluate(rows[:500])["stability"]["full_blocks"], 0)

    def test_position_counts_and_shrunk_conditional(self):
        rows = history(53)
        state = train(rows)
        baseline = ExpandingDigits()
        for row in rows:
            baseline.append(row["winning_number"])
        self.assertEqual(state.predict(54).models["expanding"].number, baseline.top())
        adj = state.predict(54).models["adjacent"]
        for pos in range(1, 4):
            parent = rows[0]["winning_number"][pos - 1]
            child = rows[0]["winning_number"][pos]
            matching = [r for r in rows if r["winning_number"][pos - 1] == parent]
            hits = sum(r["winning_number"][pos] == child for r in matching)
            expected = (hits + PRIOR * baseline.probabilities()[pos][int(child)]) / (len(matching) + PRIOR)
            self.assertAlmostEqual(adj.layers[pos][int(parent)][int(child)], expected)

    def test_malformed_histories_and_empty_archive_fail_closed(self):
        for key, value in (("round", 4), ("round", True), ("winning_number", "123"),
                           ("draw_date", "1998-01-02"), ("draw_date", "1998-02-31")):
            rows = history(3)
            rows[1][key] = value
            with self.assertRaises(ValueError):
                evaluate(rows)
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                audit(Path(tmp))
            self.assertEqual(list(Path(tmp).iterdir()), [])
