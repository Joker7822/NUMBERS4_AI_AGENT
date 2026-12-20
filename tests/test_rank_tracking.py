"""Checks for order exports, out-of-sample timing, paired changes and rolling ranks."""
import csv
from datetime import date, timedelta
from io import StringIO
import unittest
from unittest.mock import patch

from numbers4_agent import ranking as rank
from numbers4_agent.adaptive import MODELS, Stream
from numbers4_agent.adaptive_replay import ranked_reports
from numbers4_agent.rank_tracking import describe


def draws(n):
    return [{"round": i, "winning_number": f"{(i*137)%10000:04}",
             "draw_date": (date(2000, 1, 1)+timedelta(days=i)).isoformat()} for i in range(1, n+1)]


def row(**kwargs):
    return {**dict.fromkeys(MODELS, 5200), **kwargs}


def selection_history():
    # Expanding wins the average comparison; lag wins five top-100 points per window.
    return [row(expanding=1000, lag=100 if i < 5 else 2000) for i in range(250)]


class TrackingTests(unittest.TestCase):
    def test_export_is_a_permutation_for_every_method_and_uses_no_target_outcome(self):
        rows = draws(9)
        def export():
            out = StringIO()
            rank.write_order(rows, 8, out)
            return out.getvalue()
        before = export()
        rows[7]["winning_number"] = "9999"
        rows[8]["winning_number"] = "0000"
        self.assertEqual(before, export())
        lines = list(csv.DictReader(StringIO(before)))
        self.assertEqual(len(lines), 10000)
        possible = {f"{n:04}" for n in range(10000)}
        stream = Stream()
        for r in rows[:7]:
            stream.observe(r["round"], r["winning_number"])
        forecast = stream.predict(8)
        for name in rank.TRACKED:
            self.assertEqual({r[name] for r in lines}, possible)
        for number in ["0000", "9999", "3468"]:
            ranks = rank.winning_ranks(forecast, number)
            for name in MODELS:
                self.assertEqual(lines[ranks[name]-1][name], number)
        self.assertEqual(lines[0]["data_cutoff_round"], "7")
        self.assertEqual(lines[0]["selector"], lines[0]["challenger"])
        for target in [0, 1, 11, False]:
            with self.assertRaises(ValueError):
                rank.write_order(rows, target, StringIO())

    def test_points_nested_boundaries_and_invalid_rank(self):
        self.assertEqual([rank.points(k) for k in [1, 2, 5, 6, 10, 11, 50, 51, 100, 101, 10000]],
                         [5, 4, 4, 3, 3, 2, 2, 1, 1, 0, 0])
        for bad in (True, 1.0, 0, 10001):
            with self.assertRaises(ValueError):
                rank.Selector().update(row(lag=bad))

    def test_both_windows_must_pass_and_expired_points_leave(self):
        s = rank.Selector()
        values = selection_history()*2
        for r in values[:-1]:
            s.update(r)
        self.assertEqual(s.top_choice(), ("uniform", "warmup"))
        s.update(values[-1])
        self.assertEqual(s.choice()[0], "expanding")
        self.assertEqual(s.top_choice(), ("lag", "top_in_both"))
        s.update(row(expanding=1000, lag=2000))
        self.assertEqual([p["lag"] for p in s.top_points], [4, 5])
        self.assertEqual(s.top_choice(), ("expanding", "retain"))

    def test_incumbent_must_be_beaten_in_both_windows_and_ties_are_stable(self):
        s = rank.Selector()
        for i, previous in enumerate(selection_history()*2):
            s.update({**previous, "gap": previous["lag"], "expanding": 100 if i<5 else 1000})
        self.assertEqual(s.top_choice(), ("expanding", "retain"))
        for previous in selection_history():
            s.update({**previous, "gap": previous["lag"]})
        self.assertEqual(s.top_choice(), ("gap", "top_in_both"))

    def test_same_round_never_trains_its_own_selector_or_order(self):
        rows = draws(502)
        # Last covered draw is the first eligible choice after warm-up.
        def replay():
            out = StringIO()
            with patch.object(rank, "winning_ranks", return_value=row()):
                ranked_reports(rows, "b"*40, csv_file=out)
            return list(csv.DictReader(StringIO(out.getvalue())))
        # Controlled ranks must agree with all frozen first-place tickets.
        stream = Stream()
        for i, r in enumerate(rows, 1):
            if i > 1:
                prediction = stream.predict(i)
                excluded = {m.number for m in prediction.models.values()}
                excluded.update(f"{n:04}" for n in rank.top_numbers(prediction.models["adaptive"]))
                values = [f"{j:04}" for j in range(120) if f"{j:04}" not in excluded]
                r["winning_number"] = values[0]
            stream.observe(i, r["winning_number"])
        first = replay()
        rows[-1]["winning_number"] = values[-1]
        second = replay()
        self.assertEqual(first[:-1], second[:-1])
        for key in ("selected_model", "selected_number", "challenger_model", "challenger_number",
                    "challenger_reason", "data_cutoff_round", "consensus_number", "consensus_overlap"):
            self.assertEqual(first[-1][key], second[-1][key])
        self.assertEqual(first[-1]["challenger_reason"], "retain")

    def test_rolling_csv_and_subset_counts_cross_check(self):
        out = StringIO()
        _, report = ranked_reports(draws(108), "a"*40, csv_file=out)
        records = list(csv.DictReader(StringIO(out.getvalue())))
        t = report["tracking"]
        self.assertEqual(len(t["recent_rows"]), 107)
        self.assertNotIn("trained", t["periods"])
        self.assertIsNone(t["profiles"]["adaptive"]["best"])
        for name in rank.TRACKED:
            key = name+"_mean_last100"
            self.assertEqual(records[98][key], "")
            for i in range(99, len(records)):
                values = [int(v[name+"_rank"]) for v in records[i-99:i+1]]
                self.assertAlmostEqual(sum(values)/100, float(records[i][key]))
            p = t["periods"]["last100"]["models"][name]
            self.assertEqual(p["mean_rank"], float(records[-1][key]))
            for k in rank.CUTOFFS:
                self.assertEqual(p["hit_percent"][str(k)], sum(x <= k for x in values))

    def test_paired_wins_and_partial_block_are_separate(self):
        rows = []
        for i in range(1001):
            a, b = (2, 1) if i == 500 else (1, 4) if i == 501 else (500, 500)
            positions = {**row(expanding=a, lag=b), "selector": a, "challenger": b}
            positions["adaptive"] = 3000 if i<500 else 9000 if i<1000 else 1
            rows.append(rank.RankRow(i+2, (date(2000, 1, 1)+timedelta(days=i)).isoformat(), "0001", "expanding",
                                     "lag" if a!=b else "expanding", a!=b, positions))
        result = describe(rows)
        self.assertEqual(result["complete_blocks"], 2)
        self.assertEqual(result["profiles"]["adaptive"]["best"], "b2")
        self.assertEqual(result["profiles"]["adaptive"]["worst"], "b502")
        self.assertEqual(result["periods"]["b1002"]["evaluated_draws"], 1)
        p = result["periods"]["trained"]
        self.assertEqual((p["changed_ticket"], p["gained"]["1"], p["lost"]["1"]), (2, 1, 1))
        self.assertEqual(len(result["recent_rows"]), 129)
        with self.assertRaises(ValueError):
            describe(rows[1:])
