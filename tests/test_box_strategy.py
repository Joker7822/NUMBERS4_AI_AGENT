"""Exercise both the public BOX research branch and the one-ticket CLI."""
from collections import Counter
from contextlib import redirect_stdout
import io
from itertools import combinations, permutations
import json
from math import prod
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from numbers4_agent.box_strategy import BoxWindow, audit, compare, distinct_reference, forecast
from numbers4_agent.cli import main
from numbers4_agent.models import ranked_candidates
from numbers4_agent.online_learning import uniform_numbers


class BoxStrategyTests(unittest.TestCase):
    def test_all_masses_match_direct_permutations_and_evict_old_digits(self):
        numbers = [f"{(i*2017+19)%10000:04}" for i in range(359)]
        window = BoxWindow()
        for n in numbers:
            window.observe(n)
        frequencies = [Counter(n[i] for n in numbers[-250:]) for i in range(4)]
        expected = {
            "".join(g): sum(prod(frequencies[i][d]+5 for i, d in enumerate(order))
                            for order in permutations(g))
            for g in combinations("0123456789", 4)
        }
        self.assertEqual(len(expected), 210)
        self.assertEqual(dict(window.masses()), expected)
        top = sorted(expected, key=lambda k: -expected[k])[:5]
        self.assertEqual(window.forecast(360, count=5)["numbers"], top)

    def test_warmup_ties_zeros_and_no_lookahead(self):
        history = [{"round": i, "winning_number": str(i%10)*4} for i in range(1, 31)]
        warm = forecast(history[:-1], 30)
        self.assertEqual(warm["numbers"], warm["reference_numbers"])
        chosen = ranked_candidates(history, 31, mode="box", count=5)
        self.assertEqual(chosen["numbers"], ["0123", "0124", "0125", "0126", "0127"])
        self.assertEqual(chosen["data_cutoff_round"], 30)
        self.assertFalse(chosen["purchase_authorized"])
        self.assertEqual(chosen["theoretical_hit_rate"], 0.0024)
        for invalid in (history[::-1], history + [history[-1]], history + [{"round": 31}]):
            with self.assertRaises(ValueError):
                forecast(invalid, 31)

    def test_distinct_groups_use_the_previous_seed_and_do_not_replace_straight(self):
        self.assertEqual(uniform_numbers(7140), ["4404"])
        self.assertEqual(distinct_reference(7140), ["0314"])
        for rnd in range(1, 120):
            ref = distinct_reference(rnd, 5)
            self.assertTrue(all(len(set(n)) == 4 for n in ref))
            self.assertEqual(len({tuple(sorted(n)) for n in ref}), 5)
            original = uniform_numbers(rnd)[0]
            if len(set(original)) == 4:
                self.assertEqual(ref[0], original)
        for rnd, k in ((0, 1), (2, True), (3, 6)):
            with self.assertRaises(ValueError):
                distinct_reference(rnd, k)

    def test_matched_cost_including_non_winnable_draws(self):
        # The outcome never controls the decision to buy or skip.
        actual = distinct_reference(4)[0][::-1]
        rows = [{"round": i, "draw_date": f"2026-12-0{i}", "winning_number": n}
                for i, n in enumerate(("0102", "1111", "1234", actual), 1)]
        grades = [{"round": r["round"], "data_cutoff_round": r["round"]-1,
                   "draw_date": r["draw_date"], "actual": r["winning_number"],
                   "selected_numbers": n}
                  for r, n in zip(rows[1:], ["0012", "8888", "0001"])]
        def run():
            return compare(rows, grades, [10000, None, 20000, 30000], "a"*40, "b"*40)
        result = run()
        self.assertEqual(result["excluded_rounds"], 1)
        sets = result["set_strategy"]
        self.assertEqual(sets["all"]["tickets"], 2)
        self.assertEqual(sets["all"]["positional_distinct"],
                         {"straight_hits": 0, "box_only_hits": 1, "total_hits": 1})
        self.assertIsNone(sets["payout_yen"])
        all_rows = result["all"]
        self.assertEqual((all_rows["tickets"], all_rows["cost_yen"]), (2, 400))
        self.assertEqual(all_rows["legacy"]["covered_orders"], 16)
        self.assertEqual(all_rows["distinct_outcomes"], 1)
        self.assertAlmostEqual(all_rows["descriptive_random_tail"], 1/210)
        for model in ("positional_distinct", "uniform_distinct"):
            self.assertEqual(all_rows[model]["covered_orders"], 48)
            self.assertEqual(all_rows[model]["hits"], 1)
            self.assertEqual(all_rows[model]["net_yen"], 29600)
        self.assertIsNone(result["after_5000"]["legacy"]["hit_rate"])
        grades[0]["data_cutoff_round"] = 2
        with self.assertRaisesRegex(ValueError, "disagree"):
            run()

    def test_cli_does_not_issue_or_train_from_unverified_results(self):
        with TemporaryDirectory() as root, redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["--root", root, "recommend", "--mode", "box",
                                   "--target-round", "7140"]), 0)
            data = json.loads(out.getvalue())
            self.assertEqual(data["numbers"], ["0314"])
            self.assertEqual(data["training_rounds"], 0)
            self.assertFalse(data["production_promotion_authorized"])
            self.assertEqual(list(Path(root).iterdir()), [])

    def test_archive_public_projection_regression(self):
        result = audit(Path(__file__).resolve().parents[1])
        self.assertEqual(result["all"]["cost_yen"], result["all"]["tickets"]*200)
        self.assertEqual(result["next"]["target_round"], result["last_round"]+1)
        self.assertFalse(result["officially_verified"])
        self.assertEqual(result["purchase_decision"], "SKIP")
        if result["archive_git_blob_sha1"] == "44e8ea45dab95161ebdd97406d83e8c78c15adb5":
            sets = result["set_strategy"]
            self.assertEqual(sets["next"]["numbers"], ["9406"])
            self.assertEqual(sets["all"]["positional_distinct"],
                             {"straight_hits": 0, "box_only_hits": 21, "total_hits": 21})
            self.assertEqual(sets["all"]["uniform_distinct"],
                             {"straight_hits": 1, "box_only_hits": 19, "total_hits": 20})
            self.assertEqual(sets["after_5000"]["positional_distinct"]["total_hits"], 6)
            self.assertEqual(result["all"]["tickets"], 7128)
            self.assertEqual(result["next"]["numbers"], ["0469"])
            for name, hits, net in [("legacy", 14, -480500), ("uniform_distinct", 20, -667400),
                                    ("positional_distinct", 21, -764300)]:
                self.assertEqual(result["all"][name]["hits"], hits)
                self.assertEqual(result["all"][name]["net_yen"], net)
            self.assertAlmostEqual(result["all"]["descriptive_random_tail"], 0.21325979635)
