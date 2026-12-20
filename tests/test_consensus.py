"""Checks independent of the historical result used for the research note."""
import csv
from io import StringIO
import unittest

from numbers4_agent import consensus, ranking
from numbers4_agent.adaptive import Stream, independent
from numbers4_agent.adaptive_replay import ranked_reports


class ConsensusTests(unittest.TestCase):
    def test_minimax_then_sum_then_adaptive_and_no_overlap(self):
        head = list(range(100))
        other = list(range(100, 200))
        disjoint = consensus.rerank(head, other)
        self.assertEqual(disjoint.overlap, 0)
        self.assertEqual(disjoint.number, "0000")
        self.assertEqual(disjoint.ordered, tuple(head))
        other[1], other[3], other[6], other[30] = 3, 1, 2, 0
        mixed = consensus.rerank(head, other)
        self.assertEqual(mixed.ordered[:5], (1, 3, 2, 0, 4))
        other[1], other[0] = 101, 3
        self.assertEqual(consensus.rerank(head, other).number, "0003")
        self.assertEqual(mixed.score("0100", 101), 101)
        self.assertEqual(mixed.score("0000", 1), 4)
        self.assertEqual(mixed.score("0001", 2), 1)
        for invalid in ([], head[:-1], [0]*100, [10000, *head[1:]], [False, *head[1:]]):
            with self.assertRaises(ValueError):
                consensus.rerank(invalid, other)
        with self.assertRaises(ValueError):
            mixed.score("0001", 103)

    def test_fast_top_preserves_mode_and_numeric_ties(self):
        model = independent([[0.1]*10]*4, reference="9999")
        self.assertEqual(ranking.top_numbers(model), [9999, *range(99)])
        model = independent([[0.1]*10]*4, reference="0004")
        self.assertEqual(ranking.top_numbers(model), [4, 0, 1, 2, 3, *range(5, 100)])

    def test_next_pick_matches_full_export_and_tail_is_identical(self):
        rows = [dict(round=i+1, winning_number=n, draw_date=f"2000-05-{i+1:02}")
                for i,n in enumerate(["0000","0290","4444","9999","0427","0527","0111"])]
        stream = Stream()
        for row in rows:
            stream.observe(row["round"], row["winning_number"])
        pred = stream.predict(len(rows)+1)
        result = ranking.full_orders(pred, ranking.Selector())
        for key in ("adaptive", "adjacent"):
            self.assertEqual(ranking.top_numbers(pred.models[key]), result[key][:100])
        self.assertEqual(sorted(result["consensus"]), list(range(10000)))
        self.assertEqual(result["consensus"][100:], result["adaptive"][100:])
        _, report = ranked_reports(rows, "a"*40)
        choice = report["consensus"]["next"]
        self.assertEqual(choice["number"], f"{result['consensus'][0]:04}")
        self.assertEqual(choice, ranking.frozen_records(rows, 8, with_consensus=True)[1]["consensus"])
        out = StringIO()
        ranking.write_order(rows, 8, out)
        self.assertEqual([int(x["consensus"]) for x in csv.DictReader(StringIO(out.getvalue()))],
                         result["consensus"])

    def test_only_different_tickets_can_gain_or_lose(self):
        def result(i, rank, reference):
            return consensus.Score(i, rank, 0, dict.fromkeys(consensus.REFERENCES, reference),
                                   dict.fromkeys(consensus.REFERENCES, rank!=reference))
        items = [result(2,1,1), result(3,1,7), result(4,3,1), result(5,6,1)]
        summary = consensus.summarize(items)
        self.assertEqual(summary["paired"]["selector"],
                         {"changed":3, "baseline_hits":3, "gained":1, "lost":2})
        self.assertEqual(summary["hits"], {"1":2, "5":3, "10":4, "50":4, "100":4})
        self.assertIsNone(consensus.summarize([]))
