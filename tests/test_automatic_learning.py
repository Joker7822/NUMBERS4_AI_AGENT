"""Bank-only, genuinely prepublished auto-learning and promotion gate tests."""
from datetime import datetime, timedelta, timezone
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from numbers4_agent.automatic_learning import (
    VERSION, PROTOCOL_HASH, SPECS, FORECAST_PATH, WITNESS_PATH,
    CHAMPION_PATH, STATUS_PATH, _candidate_models, _probability,
    _training_hash, _verified, assess, apply_policy, freeze_shadow,
    read_champion, recommend_champion, scheduled_shadow,
)
from numbers4_agent.sources import JST
from numbers4_agent.store import append, load, file_hash

VALID_BANK = "https://www.mizuhobank.co.jp/takarakuji/check/numbers/numbers4/index.html"
VALID_RAKUTEN = "https://takarakuji.rakuten.co.jp/backnumber/numbers4/202611/"
DAY = "2026-11-02"


def official(root, number, rnd, day, hour=19):
    return append(root/"data"/"auto_verified_draws.jsonl", {
        "round": rnd, "draw_date": day, "winning_number": number,
        "verification": "bank_primary_rakuten_publication_match",
        "not_a_digital_signature": True,
        "bank_url": VALID_BANK, "corroborator_url": VALID_RAKUTEN,
        "bank_response_sha256": "a"*64,
        "corroborator_response_sha256": "b"*64,
        "verified_at_jst": f"{day}T{hour:02d}:15:00+09:00",
    })


def witness(root, shadow, hour=15):
    append(root/WITNESS_PATH, {
        "version": VERSION, "round": shadow["round"],
        "forecast_event_sha256": shadow["event_sha256"],
        "github_repo": "Joker7822/NUMBERS4_AI_AGENT",
        "github_event": "push", "github_workflow": "Numbers4 CI",
        "github_head_sha": "a"*40, "github_run_id": 123456,
        "github_run_created_at": f"{shadow['draw_date']}T{hour:02d}:10:00+09:00",
        "github_server_verified": True,
    })


def approve(root, rnd=7105, day=DAY, **changes):
    item = {"round": rnd, "draw_date": day, "human_reviewed": True,
            "source_url": VALID_BANK, "reviewed_at_jst": "2026-11-01T12:00:00+09:00"}
    item.update(changes)
    path = root / "research/approved_draw_schedule.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"version": "numbers4-approved-draw-schedule-v1",
                                "rounds": [item]}), encoding="utf-8")
    return item


class AutomaticLearningTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.now = datetime(2026, 11, 2, 15, tzinfo=JST)

    def prepare(self):
        official(self.root, "1234", 7104, "2026-10-30")
        approve(self.root)

    def test_empty_bank_blocks_training_shadow_and_promotion(self):
        self.assertEqual(assess(self.root)["status"], "no_shadow_forecasts")
        self.assertEqual(read_champion(self.root)["champion"], "uniform")
        with self.assertRaisesRegex(ValueError,"bank-verified"):
            freeze_shadow(self.root, target_round=7105,
                          draw_date=DAY, now=self.now)
        state=apply_policy(self.root,now=self.now)
        self.assertEqual(state["production_champion"],"uniform")
        self.assertFalse(state["automatic_promotion_executed"])
        self.assertFalse((self.root/CHAMPION_PATH).exists())
        self.assertFalse((self.root/FORECAST_PATH).exists())
        self.assertTrue((self.root/STATUS_PATH).is_file())

    def test_pre_draw_shadow_one_ticket_only_and_no_purchase(self):
        self.prepare()
        frozen=freeze_shadow(self.root,target_round=7105,
                            draw_date=DAY,now=self.now)
        self.assertEqual(frozen["status"],
                         "shadow_frozen_requires_github_publication_witness")
        shadow=load(self.root/FORECAST_PATH)[0]
        self.assertEqual(shadow["baseline_number"],shadow["baseline_number"].zfill(4))
        self.assertEqual(shadow["training_verified_rounds"],1)
        self.assertEqual(shadow["training_last_round"],7104)
        self.assertEqual(shadow["protocol_sha256"],PROTOCOL_HASH)
        self.assertEqual(set(shadow["models"]),set(SPECS))
        self.assertTrue(all(len(m["number"])==4 for m in shadow["models"].values()))
        self.assertFalse(shadow["actual_purchase"])
        self.assertEqual(freeze_shadow(self.root,target_round=7105,
                                      draw_date=DAY,now=self.now)["status"],
                         "already_frozen")
        self.assertEqual(len(load(self.root/FORECAST_PATH)),1)
        self.assertFalse((self.root/"data/issued_forecasts.jsonl").exists())
        self.assertEqual(recommend_champion(self.root,7105)["selected_champion"],
                         "uniform")
        with self.assertRaises(ValueError):
            recommend_champion(self.root,7106)

    def test_unwitnessed_or_after_deadline_cannot_count_even_with_official_draw(self):
        self.prepare()
        freeze_shadow(self.root,target_round=7105,draw_date=DAY,now=self.now)
        official(self.root,"4321",7105,DAY)
        a=assess(self.root)
        self.assertEqual(a["integrity_blocker"],
                         "missing_independent_publication_witness")
        witness(self.root,load(self.root/FORECAST_PATH)[0],hour=19)
        with self.assertRaisesRegex(ValueError,"pre-draw GitHub"):
            assess(self.root)

    def test_scheduled_outcomes_do_not_invent_a_freeze(self):
        self.assertEqual(scheduled_shadow(self.root,self.now)["status"],"no_reviewed_schedule")
        approve(self.root)
        self.assertEqual(scheduled_shadow(self.root,self.now)["status"],"missing_previous_verified_draw")
        self.assertEqual(scheduled_shadow(self.root,self.now.replace(hour=18))["status"],"outside_freeze_window")
        self.assertFalse((self.root/FORECAST_PATH).exists())
        self.prepare()
        first=scheduled_shadow(self.root,self.now)
        retry=scheduled_shadow(self.root,self.now.replace(hour=17,minute=15))
        self.assertEqual(retry["status"],"already_frozen")
        self.assertEqual(retry["draw_date"],DAY)
        self.assertEqual(first["forecast_sha256"],retry["forecast_sha256"])
        self.assertEqual(len(load(self.root/FORECAST_PATH)),1)
        row=load(self.root/FORECAST_PATH)[0]
        witness(self.root,row)
        official(self.root,"0134",7105,DAY)
        box=assess(self.root)["box_research"]
        self.assertEqual((box["warmup_draws"],box["evaluated_draws"]),(1,0))
        extra=assess(self.root)["additional_research"]
        self.assertEqual((extra["evaluated_draws"],extra["set_evaluated_draws"]),(1,0))

    def test_unordered_box_score_requires_witness_and_can_never_promote(self):
        days=[]
        day=self.now.date()-timedelta(days=1)
        while len(days)<30:
            if day.weekday()<5:
                days.append(day.isoformat())
            day-=timedelta(days=1)
        for i, stamp in enumerate(reversed(days)):
            official(self.root,str(i%10)*4,7075+i,stamp)
        approve(self.root)
        scheduled_shadow(self.root,self.now)
        row=load(self.root/FORECAST_PATH)[0]
        self.assertEqual(row["box_research"]["numbers"],["0123"])
        official(self.root,"3012",7105,DAY)
        self.assertEqual(assess(self.root)["box_research"]["evaluated_draws"],0)
        witness(self.root,row)
        result=assess(self.root)
        box=result["box_research"]
        self.assertEqual((box["evaluated_draws"],box["positional_hits"]),(1,1))
        self.assertFalse(box["production_promotion_authorized"])
        self.assertEqual(result["eligible_champion"],"uniform")
        extra=result["additional_research"]
        self.assertEqual((extra["set_evaluated_draws"],extra["set_straight_hits"],
                          extra["set_box_only_hits"]),(1,0,1))
        # Even a self-consistent replacement ledger and witness must be reproduced.
        for path in (FORECAST_PATH,WITNESS_PATH):
            (self.root/path).unlink()
        changed={k:v for k,v in row.items() if k not in {"previous_sha256","event_sha256"}}
        changed["box_research"]["numbers"]=["5678"]
        witness(self.root,append(self.root/FORECAST_PATH,changed))
        result=assess(self.root)
        self.assertEqual(result["integrity_blocker"],"box_forecast_changed_after_publication")
        self.assertEqual(result["box_research"]["evaluated_draws"],0)

    def test_additional_candidates_require_identical_witnessed_reproduction(self):
        self.prepare()
        scheduled_shadow(self.root,self.now)
        row=load(self.root/FORECAST_PATH)[0]
        official(self.root,"1234",7105,DAY)
        self.assertEqual(assess(self.root)["additional_research"]["evaluated_draws"],0)
        witness(self.root,row)
        result=assess(self.root)
        self.assertEqual(result["additional_research"]["expanding_hits"],1)
        self.assertGreater(result["additional_research"]["mean_log_score_edge_vs_uniform"],0)
        self.assertGreater(result["additional_research"]["mean_brier_improvement_vs_uniform"],0)
        self.assertFalse(result["additional_research"]["production_promotion_authorized"])
        self.assertEqual(set(result["model_assessments"]),set(SPECS))
        self.assertEqual(result["eligible_champion"],"uniform")
        for key in ("set","expanding_straight",None):
            for path in (FORECAST_PATH,WITNESS_PATH):
                (self.root/path).unlink()
            updated=json.loads(json.dumps(row))
            del updated["previous_sha256"],updated["event_sha256"]
            if key:
                pick=updated["additional_research"][key]["numbers"][0]
                updated["additional_research"][key]["numbers"]=[pick[::-1] if key=="set" else "0000"]
            else:
                del updated["additional_research"]  # Pre-existing BOX-only event.
            witness(self.root,append(self.root/FORECAST_PATH,updated))
            result=assess(self.root)
            self.assertEqual(result["additional_research"]["evaluated_draws"],0)
            if key:
                self.assertEqual(result["integrity_blocker"],"additional_research_changed_after_publication")
                self.assertEqual(result["eligible_prospective_draws"],0)
                self.assertEqual(result["box_research"]["warmup_draws"],0)
            else:
                self.assertIsNone(result["integrity_blocker"])
                self.assertEqual(result["eligible_prospective_draws"],1)

    def test_adaptive_research_needs_witness_outcome_and_reproduction(self):
        self.prepare()
        scheduled_shadow(self.root,self.now)
        frozen=load(self.root/FORECAST_PATH)[0]
        self.assertEqual(frozen["adaptive_research"]["data_cutoff_round"],7104)
        official(self.root,frozen["adaptive_research"]["numbers"]["adaptive"],7105,DAY)
        self.assertEqual(assess(self.root)["adaptive_research"]["evaluated_draws"],0)
        witness(self.root,frozen)
        result=assess(self.root)
        research=result["adaptive_research"]
        self.assertEqual(research["evaluated_draws"],1)
        self.assertEqual(research["models"]["adaptive"]["straight_hits"],1)
        self.assertFalse(research["production_promotion_authorized"])
        self.assertEqual(set(result["model_assessments"]),set(SPECS))
        self.assertFalse((self.root/"data/issued_forecasts.jsonl").exists())
        for changed in ("weights","distribution","legacy"):
            for path in (FORECAST_PATH,WITNESS_PATH):
                (self.root/path).unlink()
            row=json.loads(json.dumps(frozen))
            del row["previous_sha256"],row["event_sha256"]
            if changed=="legacy":
                del row["adaptive_research"],row["rank_research"]
            elif changed=="weights":
                row["adaptive_research"]["weights"]["adaptive"]["lag"]=0
            else:
                row["adaptive_research"]["distribution_sha256"]="0"*64
            witness(self.root,append(self.root/FORECAST_PATH,row))
            result=assess(self.root)
            self.assertEqual(result["adaptive_research"]["evaluated_draws"],0)
            if changed=="legacy":
                self.assertIsNone(result["integrity_blocker"])
                self.assertEqual(result["eligible_prospective_draws"],1)
            else:
                self.assertEqual(result["integrity_blocker"],"adaptive_research_changed_after_publication")
                self.assertEqual(result["eligible_prospective_draws"],0)
                self.assertEqual(result["additional_research"]["evaluated_draws"],0)

    def test_rank_selector_requires_a_matching_publication_and_never_backfills(self):
        self.prepare()
        scheduled_shadow(self.root, self.now)
        frozen = load(self.root/FORECAST_PATH)[0]
        rank = frozen["rank_research"]
        self.assertEqual(rank["selected_model"], "uniform")
        self.assertEqual(rank["number"], frozen["baseline_number"])
        self.assertEqual(rank["window_sizes"], [0, 0])
        official(self.root, rank["number"], 7105, DAY)
        self.assertEqual(assess(self.root)["rank_research"]["evaluated_draws"], 0)
        witness(self.root, frozen)
        report = assess(self.root)
        self.assertEqual(report["rank_research"]["models"]["selector"]["hits"]["1"], 1)
        self.assertFalse(report["rank_research"]["production_promotion_authorized"])
        self.assertEqual(set(report["model_assessments"]), set(SPECS))
        for change in ("number", "window", "unbound", "legacy"):
            for path in (FORECAST_PATH, WITNESS_PATH):
                (self.root/path).unlink()
            row = json.loads(json.dumps(frozen))
            del row["previous_sha256"], row["event_sha256"]
            if change == "number":
                row["rank_research"]["number"] = f"{(int(rank['number'])+1)%10000:04}"
            elif change == "window":
                row["rank_research"]["recent_then_older_rank_sums"][0]["lag"] = 2
            elif change == "unbound":
                del row["adaptive_research"]
            else:
                del row["rank_research"]
            witness(self.root, append(self.root/FORECAST_PATH, row))
            report = assess(self.root)
            self.assertEqual(report["rank_research"]["evaluated_draws"], 0)
            self.assertEqual(report["eligible_prospective_draws"], int(change == "legacy"))
            self.assertEqual(report["adaptive_research"]["evaluated_draws"], int(change == "legacy"))
            if change == "legacy":
                self.assertIsNone(report["integrity_blocker"])
            else:
                self.assertTrue(report["integrity_blocker"].startswith("rank_research_"))
        self.assertFalse((self.root/"data/issued_forecasts.jsonl").exists())

    def test_top_choice_must_be_frozen_witnessed_and_identical_without_backfill(self):
        self.prepare()
        scheduled_shadow(self.root, self.now)
        frozen = load(self.root/FORECAST_PATH)[0]
        rank = frozen["rank_research"]
        official(self.root, rank["number"], 7105, DAY)
        self.assertIsNone(assess(self.root)["rank_research"]["top_comparison"]["period"])
        witness(self.root, frozen)
        period = assess(self.root)["rank_research"]["top_comparison"]["period"]
        self.assertEqual(period["models"]["challenger"]["hits"]["1"], 1)
        for change in ("number", "recent_then_older_points", "legacy"):
            for path in (FORECAST_PATH, WITNESS_PATH):
                (self.root/path).unlink()
            row = json.loads(json.dumps(frozen))
            del row["previous_sha256"], row["event_sha256"]
            r = row["rank_research"]
            if change == "legacy":
                del r["top_choice"], r["consensus"]
            elif change == "number":
                r["top_choice"]["number"] = f"{(int(rank['number'])+1)%10000:04}"
            else:
                r["top_choice"][change][0]["gap"] += 1
            witness(self.root, append(self.root/FORECAST_PATH, row))
            result = assess(self.root)
            self.assertEqual(result["rank_research"]["evaluated_draws"], int(change == "legacy"))
            self.assertIsNone(result["rank_research"]["top_comparison"]["period"])
            self.assertEqual(result["integrity_blocker"] is None, change == "legacy")

    def test_consensus_uses_witnessed_same_draw_pairs_and_rejects_modified_heads(self):
        self.prepare()
        scheduled_shadow(self.root, self.now)
        frozen = load(self.root/FORECAST_PATH)[0]
        selection = frozen["rank_research"]["consensus"]
        self.assertEqual(selection["data_cutoff_round"], 7104)
        official(self.root, selection["number"], 7105, DAY)
        def period():
            return assess(self.root)["rank_research"]["consensus"]["period"]
        self.assertIsNone(period())
        witness(self.root, frozen)
        self.assertEqual(period()["hits"]["1"], 1)
        self.assertEqual(period()["evaluated_draws"], 1)
        for mode in ("adaptive", "number", "legacy"):
            for path in (FORECAST_PATH, WITNESS_PATH):
                (self.root/path).unlink()
            row = json.loads(json.dumps(frozen))
            del row["previous_sha256"], row["event_sha256"]
            choice = row["rank_research"]["consensus"]
            if mode == "legacy":
                del row["rank_research"]["consensus"]
            elif mode == "adaptive":
                choice["adaptive"][-1] = choice["adaptive"][0]
            else:
                choice["number"] = f"{(int(selection['number'])+1)%10000:04}"
            witness(self.root, append(self.root/FORECAST_PATH, row))
            self.assertIsNone(period())
            result = assess(self.root)
            self.assertEqual(result["integrity_blocker"] is None, mode == "legacy")
            self.assertEqual(result["rank_research"]["evaluated_draws"], int(mode=="legacy"))
        self.assertFalse((self.root/"data/issued_forecasts.jsonl").exists())

    def test_multi_day_adaptive_replay_uses_each_verified_prefix_once(self):
        from numbers4_agent.draw_schedule import register_review
        self.prepare()
        for i in range(3):
            now=self.now+timedelta(days=i)
            day=now.date().isoformat()
            if i:
                register_review(self.root, target_round=7105+i, draw_date=day, source_url=VALID_BANK,
                                human_reviewed=True, now=now-timedelta(hours=2))
            scheduled_shadow(self.root,now)
            row=load(self.root/FORECAST_PATH)[-1]
            witness(self.root,row)
            self.assertEqual(assess(self.root)["adaptive_research"]["evaluated_draws"],i)
            official(self.root,"002"+str(i),7105+i,day)
            result=assess(self.root)
            self.assertIsNone(result["integrity_blocker"])
            self.assertEqual(result["adaptive_research"]["evaluated_draws"],i+1)
            self.assertEqual(result["rank_research"]["evaluated_draws"],i+1)
            self.assertEqual(result["rank_research"]["choices"]["uniform"],i+1)
            self.assertEqual(result["adaptive_research"]["guarded_uniform_only_draws"],i+1)

    def test_verified_prepublished_data_scored_but_500_draw_gate_blocks(self):
        self.prepare()
        freeze_shadow(self.root,target_round=7105,draw_date=DAY,now=self.now)
        row=load(self.root/FORECAST_PATH)[0]
        witness(self.root,row,hour=15)
        official(self.root,row["baseline_number"],7105,DAY)
        result=assess(self.root)
        self.assertEqual(result["eligible_prospective_draws"],1)
        self.assertIsNone(result["integrity_blocker"])
        self.assertEqual(result["eligible_champion"],"uniform")
        self.assertEqual(result["model_assessments"]["positional_250_alpha5"]
                         ["uniform_reference_straight_hits"],1)
        self.assertEqual(apply_policy(self.root)["production_champion"],"uniform")

    def test_tampered_model_training_and_untrusted_manual_data_rejected(self):
        self.prepare()
        freeze_shadow(self.root,target_round=7105,draw_date=DAY,now=self.now)
        row=load(self.root/FORECAST_PATH)[0]
        witness(self.root,row)
        official(self.root,"5678",7105,DAY)
        baseline=assess(self.root)
        self.assertEqual(baseline["eligible_prospective_draws"],1)
        # Simulate an attacker recomputing the SHA chain after changing the
        # frozen model's output: subsequent official scoring must catch it.
        p=self.root/FORECAST_PATH
        p.unlink()
        tamper={k:v for k,v in row.items() if k not in
                {"event_sha256","previous_sha256"}}
        tamper["models"]["positional_60_alpha10"]["number"]="9999"
        append(p,tamper)
        with self.assertRaisesRegex(ValueError,"publication lacks"):
            assess(self.root)

    def test_published_model_does_not_override_secondary_learning(self):
        self.prepare()
        self.assertEqual(len(_verified(self.root)),1)
        expected=_candidate_models(_verified(self.root),7105)
        self.assertEqual(len(expected),3)
        for model in expected.values():
            p=_probability(model["q"],"1234")
            self.assertGreater(p,0)
            self.assertTrue(0<=p<=1)
        with self.assertRaisesRegex(ValueError,"look-ahead"):
            _candidate_models(_verified(self.root),7104)

    def test_retroactive_or_weekend_forecasts_refused(self):
        self.prepare()
        for now,draw in [
            (datetime(2026,11,2,18,0,tzinfo=JST),DAY),
            (datetime(2026,11,1,15,0,tzinfo=JST),"2026-11-01"),
            (self.now,"2026-10-30"),
        ]:
            with self.assertRaises(ValueError):
                freeze_shadow(self.root,target_round=7105,
                              draw_date=draw,now=now)

    def test_direct_freeze_requires_exact_approved_schedule(self):
        self.prepare()
        (self.root/"research/approved_draw_schedule.json").unlink()
        with self.assertRaisesRegex(ValueError, "reviewed official schedule"):
            freeze_shadow(self.root, target_round=7105, draw_date=DAY, now=self.now)
        approve(self.root, rnd=7106)
        with self.assertRaisesRegex(ValueError, "reviewed official schedule"):
            freeze_shadow(self.root, target_round=7105, draw_date=DAY, now=self.now)
        self.assertFalse((self.root/FORECAST_PATH).exists())

    def test_schedule_review_after_issuance_and_training_after_issuance_refused(self):
        self.prepare()
        approve(self.root, reviewed_at_jst=DAY+"T16:00:00+09:00")
        with self.assertRaisesRegex(ValueError, "after forecast issuance"):
            freeze_shadow(self.root, target_round=7105, draw_date=DAY, now=self.now)
        approve(self.root)
        path=self.root/"data/auto_verified_draws.jsonl"
        row=load(path)[0]
        path.unlink()
        payload={k:v for k,v in row.items() if k not in {"event_sha256","previous_sha256"}}
        payload["verified_at_jst"]=DAY+"T16:00:00+09:00"
        append(path,payload)
        with self.assertRaisesRegex(ValueError, "not available"):
            freeze_shadow(self.root, target_round=7105, draw_date=DAY, now=self.now)

    def test_changed_approved_schedule_blocks_evidence(self):
        self.prepare()
        freeze_shadow(self.root,target_round=7105,draw_date=DAY,now=self.now)
        approve(self.root, source_url=VALID_BANK+"?revised=1")
        with self.assertRaisesRegex(ValueError, "schedule evidence changed"):
            assess(self.root)

    def test_policy_changes_only_when_rigorous_assessment_agrees(self):
        result=assess(self.root)
        result["status"]="eligible_under_preregistered_uniform_null"
        result["eligible_champion"]="positional_60_alpha10"
        result["integrity_blocker"]=None
        with patch("numbers4_agent.automatic_learning.assess",
                   return_value=result):
            new=apply_policy(self.root,now=self.now)
        self.assertTrue(new["automatic_promotion_executed"])
        self.assertEqual(new["production_champion"],"positional_60_alpha10")
        self.assertEqual(read_champion(self.root)["champion"],
                         "positional_60_alpha10")
        state=assess(self.root)
        self.assertEqual(state["status"],"no_shadow_forecasts")
        self.assertEqual(state["current_champion"],"positional_60_alpha10")
        # Fail-closed on evidence outage: do not roll back during an outage.
        state["integrity_blocker"]="official_outage"
        with patch("numbers4_agent.automatic_learning.assess",return_value=state):
            held=apply_policy(self.root,now=self.now)
        self.assertEqual(held["production_champion"],"positional_60_alpha10")
        state["integrity_blocker"]=None
        state["status"]="no_confirmed_advantage"
        with patch("numbers4_agent.automatic_learning.assess",return_value=state):
            undone=apply_policy(self.root,now=self.now)
        self.assertEqual(undone["production_champion"],"uniform")
        self.assertEqual(undone["action"],"rollback_to_uniform")


if __name__ == "__main__":
    unittest.main()
