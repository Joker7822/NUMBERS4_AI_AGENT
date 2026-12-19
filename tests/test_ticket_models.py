"""Independent checks of all-prior STRAIGHT and order-sensitive SET research."""
from contextlib import redirect_stderr, redirect_stdout
from datetime import date, timedelta
from io import StringIO
from itertools import permutations
import json
from math import prod
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from numbers4_agent import expanding
from numbers4_agent.cli import main
from numbers4_agent.historical_archive import load_archive
from numbers4_agent.models import ranked_candidates
from numbers4_agent.online_learning import positional_probs
from numbers4_agent.straight_challenger import evaluate, expanding_report


def history(numbers):
    start = date(1994, 10, 7)
    return [{"round": i, "winning_number": n, "draw_date": (start+timedelta(days=i)).isoformat()}
            for i, n in enumerate(numbers, 1)]


class TicketModelTests(unittest.TestCase):
    def test_set_best_order_inside_each_maximum_coverage_group(self):
        numbers = ["9301"]*32 + ["4902"]*9 + ["9356"]*4
        rows = history(numbers)
        box = ranked_candidates(rows, 46, mode="box", count=5)
        ordered = ranked_candidates(rows, 46, mode="set", count=5)
        self.assertEqual(ordered["numbers"][0], "9301")
        self.assertEqual(len(set(ordered["numbers"])), 5)
        self.assertAlmostEqual(ordered["theoretical_straight_rate"] +
                               ordered["theoretical_box_only_rate"], .0024)
        def weight(ticket):
            return prod(5 + sum(n[i] == d for n in numbers) for i, d in enumerate(ticket))
        for group, pick in zip(box["numbers"], ordered["numbers"]):
            self.assertEqual(group, "".join(sorted(pick)))
            self.assertEqual(pick, "".join(max(permutations(group), key=weight)))
        uniform = ranked_candidates(rows, 46, mode="set", count=5, method="uniform")
        self.assertEqual(uniform["numbers"], ordered["reference_numbers"])
        tie = ranked_candidates(history([str(i%10)*4 for i in range(30)]), 31, mode="set")
        self.assertEqual(tie["numbers"], ["0123"])

    def test_set_default_and_unavailable_expanding_are_read_only(self):
        with TemporaryDirectory() as root, redirect_stdout(StringIO()) as output:
            self.assertEqual(main(["--root", root, "recommend", "--mode", "set",
                                   "--target-round", "7140"]), 0)
            item = json.loads(output.getvalue())
            self.assertEqual(item["numbers"], ["0314"])
            self.assertEqual(item["model"], "uniform_distinct")
            self.assertFalse(item["purchase_authorized"])
            with redirect_stderr(StringIO()):
                self.assertEqual(main(["--root", root, "recommend", "--method", "expanding",
                                       "--target-round", "7140"]), 2)
            self.assertFalse(list(Path(root).iterdir()))

    def test_expanding_keeps_distant_observations_and_excludes_future(self):
        numbers = ["0987"] + [str(i%10)*4 for i in range(1050)]
        rows = history(numbers)
        model = expanding.ExpandingDigits()
        for n in numbers:
            model.append(n)
        self.assertEqual(model.probabilities(), positional_probs(numbers, 1000))
        pick = ranked_candidates(rows, 1052, method="expanding")
        self.assertEqual(pick["numbers"], ["0987"])
        self.assertEqual(pick["training_rounds"], len(numbers))
        self.assertFalse(pick["production_promotion_authorized"])
        self.assertEqual(pick["numbers"], expanding.forecast(rows, 1052, count=5)["numbers"][:1])
        for bad in (rows[::-1], rows+[rows[-1]], rows+[{"round": 1052, "winning_number": "0000"}]):
            with self.assertRaises(ValueError):
                expanding.forecast(bad, 1052)
        with self.assertRaises(ValueError):
            ranked_candidates(rows, 1052, method="expanding", mode="set")

    def test_no_lookahead_and_no_gating_change(self):
        rows = history(["0000","1234","1234","2345","2345"])
        result = evaluate(rows, split_round=3)
        rows[3]["winning_number"]="1234"
        changed = evaluate(rows, split_round=3)
        self.assertEqual(result["development"], changed["development"])
        self.assertEqual(result["development"]["models"][expanding.MODEL]["straight_hits"], 0)
        self.assertFalse(result["expanding_in_gated_selection"])
        self.assertNotIn(expanding.MODEL, result["all"]["models"]["past_only_gated"]["selected_model_counts"])
        self.assertEqual(changed["retrospective_holdout"]["models"][expanding.MODEL]["straight_hits"], 1)

    def test_full_period_scores_against_independent_audit(self):
        rows, meta = load_archive(Path(__file__).resolve().parents[1])
        data = expanding_report(rows, meta["git_blob_sha1"])
        self.assertEqual(data["next"]["training_rounds"], len(rows))
        self.assertEqual(data["all"]["evaluated_draws"], len(rows)-1)
        if meta["git_blob_sha1"] == "44e8ea45dab95161ebdd97406d83e8c78c15adb5":
            self.assertEqual(data["next"]["numbers"], ["6999"])
            self.assertEqual(data["all"]["straight_hits"], 1)
            self.assertEqual(data["all"]["uniform_reference_hits"], 1)
            self.assertEqual(data["late"]["straight_hits"], 0)
            self.assertAlmostEqual(data["late"]["mean_log_score_edge_vs_uniform"], 0.000064322, places=9)
