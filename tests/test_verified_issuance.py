"""Exercise genuine Git history and synthetic GitHub API events, without network."""
from datetime import datetime, timezone
from pathlib import Path
import json
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from numbers4_agent.automatic_learning import FORECAST_PATH, WITNESS_PATH, assess, scheduled_shadow
from numbers4_agent.dashboard import snapshot
from numbers4_agent.draw_schedule import register_review
from numbers4_agent.evaluation import graded_predictions
from numbers4_agent.issuance import (
    LEDGER, RECEIPTS, issuance_status, published_issues, recover_advice, witness_issues,
)
from numbers4_agent.ledger import issue, read_issued
from numbers4_agent.official_fetch import missing_predecessor
from numbers4_agent.publication_witness import verify_and_record
from numbers4_agent.sources import JST, record_observation
from numbers4_agent.store import append, file_hash, load
from numbers4_agent.preflight import audit_lines
from numbers4_agent.operational_health import INGESTION_PATH, compact_ingestion
from numbers4_agent.verified_cycle import prepare, readback

DAY = "2026-11-02"
BANK = "https://www.mizuhobank.co.jp/takarakuji/check/numbers/numbers4/index.html"
RAKUTEN = "https://takarakuji.rakuten.co.jp/backnumber/numbers4/"
T = datetime(2026, 11, 2, 16, 5, tzinfo=JST)
CUT = T.replace(hour=18, minute=0)


class IssuanceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git("init", "-q", "-b", "main")

    def git(self, *args):
        return subprocess.check_output(["git", "-c", "user.name=Test",
            "-c", "user.email=tests@example.invalid", "-c", "commit.gpgsign=false", *args],
            cwd=self.root, text=True).strip()

    def commit(self):
        self.git("add", ".")
        self.git("commit", "-qm", "test")
        return self.git("rev-parse", "HEAD")

    def approve(self, now=T.replace(hour=12)):
        register_review(self.root, target_round=7105, draw_date=DAY, source_url=BANK,
                        human_reviewed=True, now=now)

    def official(self, rnd=7104, day="2026-10-30", number="0031", at=None):
        return append(self.root / "data/auto_verified_draws.jsonl", {
            "round": rnd, "draw_date": day, "winning_number": number,
            "verification": "bank_primary_rakuten_publication_match",
            "not_a_digital_signature": True, "bank_url": BANK,
            "corroborator_url": RAKUTEN + day[:7].replace("-", "") + "/",
            "bank_response_sha256": "a" * 64, "corroborator_response_sha256": "b" * 64,
            "verified_at_jst": at or day + "T19:10:00+09:00",
        })

    def ready(self):
        self.approve()
        self.official()

    def run_api(self, commit, **changes):
        return {"workflow_runs": [{"id": 123, "event": "workflow_dispatch", "head_sha": commit,
            "head_branch": "main", "name": "Numbers4 CI", "created_at": DAY + "T07:06:00Z",
            **changes}]}

    def manual(self, day=DAY):
        issue(self.root, target_round=7105, draw_date=day, mode="box", numbers=["0123"],
              deadline_jst=day + "T18:30:00+09:00", model_version="manual", now=T)

    def cache(self, rnd):
        path = self.root / "research/historical_unverified.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({
            "version": "numbers4-research-source-v1", "verified_official": False,
            "publisher": "rakuten_lottery_publication_only", "rows_count": 1,
            "rows": [{"round": rnd, "draw_date": DAY if rnd == 7105 else "2026-10-30",
                      "winning_number": "0007"}],
        }), encoding="utf-8")
        return path

    def test_preflight_does_not_guess_a_target_or_train_on_publisher_cache(self):
        noon = T.replace(hour=12, minute=25)
        self.cache(7104)
        check = issuance_status(self.root, noon.astimezone(timezone.utc))["preflight"]
        self.assertEqual(check, {"window": "before", "previous": "no_target",
                                 "required_round": None, "latest_observed_round": 7104,
                                 "latest_verified_round": None, "outcome": "no_target"})
        self.approve()
        self.official(7103, "2026-10-29")
        status = issuance_status(self.root, noon)
        self.assertEqual(status["status"], "outside_window")
        self.assertEqual(status["preflight"]["required_round"], 7104)
        self.assertEqual(status["preflight"]["previous"], "missing")
        self.assertEqual(issuance_status(self.root, T)["status"], "missing_previous_verified_draw")
        self.assertEqual(assess(self.root)["verified_official_draws_available"], 1)
        self.official()
        before = self.git("status", "--porcelain", "--untracked-files=all")
        for stamp, phase in [(noon, "before"), (T.replace(hour=16, minute=0), "open"),
                             (CUT, "closed"), (CUT.replace(day=7), "weekend")]:
            self.assertEqual(issuance_status(self.root, stamp)["preflight"]["window"], phase)
        self.assertEqual(issuance_status(self.root, noon)["preflight"]["previous"], "verified")
        self.assertEqual(issuance_status(self.root, T)["status"], "ready_to_issue")
        self.assertEqual(before, self.git("status", "--porcelain", "--untracked-files=all"))
        self.assertFalse((self.root / LEDGER).exists())
        self.assertFalse((self.root / FORECAST_PATH).exists())

    def test_result_cache_stops_shadow_manual_and_automatic_publication(self):
        self.ready()
        self.cache(7105)
        self.assertEqual(scheduled_shadow(self.root, T)["status"], "outcome_already_observed")
        for at in (T.replace(hour=13), T):
            result = prepare(self.root, monitor=True, enabled=True, now=at)
            self.assertEqual(result["advice"]["preflight"]["outcome"], "observed")
            self.assertFalse(result["dispatch_ci"])
        self.assertEqual(recover_advice(self.root, now=T)["status"], "outcome_already_observed")
        with self.assertRaisesRegex(ValueError, "after latest observed"):
            self.manual()
        self.assertFalse((self.root / LEDGER).exists())
        self.assertFalse((self.root / FORECAST_PATH).exists())

    def test_future_round_in_archive_is_a_veto_only(self):
        self.ready()
        with patch("numbers4_agent.preflight.load_archive", return_value=([{"round": 7106}], {})):
            check = issuance_status(self.root, T)["preflight"]
            self.assertEqual(check["latest_verified_round"], 7104)
            self.assertEqual(check["latest_observed_round"], 7106)
            self.assertEqual(scheduled_shadow(self.root, T)["status"], "outcome_already_observed")
            self.assertEqual(recover_advice(self.root, now=T)["status"], "outcome_already_observed")
        self.assertFalse((self.root / FORECAST_PATH).exists())

    def test_result_appearing_after_freeze_protects_existing_record(self):
        self.ready()
        frozen = scheduled_shadow(self.root, T)
        original = (self.root / FORECAST_PATH).read_bytes()
        self.cache(7105)
        self.assertEqual(scheduled_shadow(self.root, T)["forecast_sha256"], frozen["forecast_sha256"])
        self.assertEqual(recover_advice(self.root, now=T)["status"], "outcome_already_observed")
        self.assertEqual((self.root / FORECAST_PATH).read_bytes(), original)
        self.assertFalse((self.root / LEDGER).exists())

    def test_invalid_observation_cannot_authorize_a_new_publication(self):
        self.ready()
        self.cache(True)
        state = recover_advice(self.root, now=T)
        self.assertEqual(state["status"], "integrity_blocked")
        self.assertEqual(state["preflight"]["outcome"], "invalid_evidence")
        with self.assertRaisesRegex(ValueError, "invalid publisher round"):
            scheduled_shadow(self.root, T)
        self.assertFalse((self.root / LEDGER).exists())
        self.assertFalse((self.root / FORECAST_PATH).exists())

    def test_last_ingestion_veto_and_daily_audit_are_read_only(self):
        self.ready()
        report = {"version": "numbers4-official-fetch-v1", "checked_at_jst": T.isoformat(),
                  "status": "blocked_no_bank_verified_results", "bank_rows": 0, "rakuten_rows": 1,
                  "publisher_matched_rows": 0, "new_verified_rows": 0,
                  "publisher_access_denials": {"mizuhobank": "raw error must remain private"},
                  "requests_skipped_after_access_denial": 11, "latest_observed_round": 7105,
                  "latest_matched_round": None, "automatic_model_promotion": False,
                  "verified_claim_only_on_matching_records": True,
                  "ledger_sha256": file_hash(self.root / "data/auto_verified_draws.jsonl")}
        (self.root / INGESTION_PATH).write_text(json.dumps(compact_ingestion(report)), encoding="utf-8")
        self.assertEqual(recover_advice(self.root, now=T)["status"], "outcome_already_observed")
        health = snapshot(self.root, T)["operational_health"]
        lines = "\n".join(audit_lines(health, advice_enabled=False, dedicated=False))
        for expected in ("取得拒否　みずほ銀行", "第7,104回　照合済み", "自動発行設定　無効",
                         "追加取得用ランナー　未設定", "公開証拠　未確認"):
            self.assertIn(expected, lines)
        self.assertNotIn("raw error", lines)
        self.assertFalse((self.root / LEDGER).exists())
        self.assertFalse((self.root / FORECAST_PATH).exists())

    def test_no_guess_from_weekday_and_no_backfill_at_cutoff(self):
        self.assertEqual(recover_advice(self.root, now=T)["status"], "no_reviewed_schedule")
        self.assertIsNone(missing_predecessor(self.root, now=T))
        self.ready()
        self.assertEqual(recover_advice(self.root, now=T.replace(hour=15))["status"], "outside_window")
        for stamp in (CUT, CUT.astimezone(timezone.utc), CUT.replace(hour=21)):
            self.assertEqual(recover_advice(self.root, now=stamp)["status"], "missed_deadline")
        self.assertFalse((self.root / LEDGER).exists())
        self.assertFalse((self.root / FORECAST_PATH).exists())
        self.assertEqual(issuance_status(self.root, now=T.replace(day=7))["status"], "outside_window")
        with self.assertRaisesRegex(ValueError, "aware"):
            recover_advice(self.root, now=T.replace(tzinfo=None))

    def test_recovery_targets_only_missing_immediate_predecessor(self):
        self.approve()
        self.official(7103, "2026-10-29")
        self.assertEqual(missing_predecessor(self.root, now=T), 7104)
        self.assertIsNone(missing_predecessor(self.root, now=CUT))
        self.assertIsNone(missing_predecessor(self.root, now=T.replace(hour=11)))
        self.assertEqual(recover_advice(self.root, now=T)["required_round"], 7104)
        self.official()
        self.assertIsNone(missing_predecessor(self.root, now=T))
        self.assertEqual(issuance_status(self.root, now=T)["status"], "ready_to_issue")
        self.assertFalse((self.root / LEDGER).exists())

    def test_future_approval_or_late_evidence_cannot_issue(self):
        self.approve(now=T.replace(hour=17))
        self.official(at=DAY + "T17:45:00+09:00")
        self.assertEqual(prepare(self.root, enabled=True, now=T)["advice"]["status"],
                         "review_not_yet_effective")
        with self.assertRaisesRegex(ValueError, "unavailable"):
            recover_advice(self.root, now=T.replace(hour=17))
        self.assertFalse((self.root / LEDGER).exists())

    def test_opt_out_still_runs_frozen_research_and_prevents_writes(self):
        self.ready()
        plan = prepare(self.root, enabled=False, monitor=True, now=T)
        self.assertTrue(plan["dispatch_ci"])
        self.assertEqual(plan["advice"]["status"], "ready_to_issue")
        self.assertEqual(len(load(self.root / FORECAST_PATH)), 1)
        self.assertFalse((self.root / LEDGER).exists())
        self.assertFalse(readback(self.root, plan, enabled=False, now=T)["publication_verified"])

    def test_existing_manual_advice_and_conflicting_day_are_protected(self):
        self.ready()
        self.manual()
        before = (self.root / LEDGER).read_bytes()
        state = recover_advice(self.root, now=T)
        self.assertEqual(state["status"], "existing_manual_advice")
        self.assertFalse(state["publication_verified"])
        self.assertEqual((self.root / LEDGER).read_bytes(), before)
        self.assertEqual(published_issues(self.root)[0]["numbers"], ["0123"])

    def test_conflicting_manual_round_fails_closed(self):
        self.ready()
        self.manual("2026-11-03")
        with self.assertRaisesRegex(ValueError, "conflicts"):
            recover_advice(self.root, now=T)

    def test_real_git_publish_confirm_grade_and_learn_exactly_once(self):
        self.ready()
        self.commit()
        plan = prepare(self.root, enabled=True, monitor=True, now=T.astimezone(timezone.utc))
        self.assertEqual(plan["advice"]["status"], "awaiting_publication_witness")
        self.assertTrue(plan["dispatch_ci"])
        advice = read_issued(self.root)[0]
        frozen = load(self.root / FORECAST_PATH)[0]
        self.assertEqual(advice["numbers"], [frozen["champion_number"]])
        self.assertEqual(advice["shadow_event_sha256"], frozen["event_sha256"])
        self.assertEqual(advice["mode"], "straight")
        self.assertFalse(advice["actual_purchase"])
        self.assertFalse(published_issues(self.root))
        self.assertIsNone(snapshot(self.root, T)["published_forecast"])
        sha = self.commit()
        # Another push must not be mistaken for the introducing commit.
        (self.root / "notes").write_text("later commit")
        self.commit()
        seen = []
        def fetch(commit):
            seen.append(commit)
            return self.run_api(commit)
        report = prepare(self.root, enabled=True, receipts_only=True, now=T.replace(minute=10), fetch=fetch)
        self.assertEqual(seen, [sha, sha])
        self.assertEqual(report["new_advice_receipts"], 1)
        self.commit()
        final = readback(self.root, plan, enabled=True, now=CUT)
        self.assertTrue(final["publication_verified"])
        self.assertEqual(final["github_head_sha"], sha)
        self.assertFalse(final["failed"])
        self.assertEqual(snapshot(self.root, CUT)["issued_draws"], 1)
        self.assertFalse(graded_predictions(self.root))
        self.official(7105, DAY, advice["numbers"][0])
        end = T.replace(hour=22)
        again = prepare(self.root, enabled=True, now=end, fetch=lambda _: self.fail("refetched"))
        self.assertFalse(again["dispatch_ci"])
        self.assertEqual(again["eligible_draws"], 1)
        self.assertEqual(graded_predictions(self.root)[0]["winning_tickets"], 1)
        self.assertEqual(len(load(self.root / RECEIPTS)), 1)
        self.assertEqual(len(read_issued(self.root)), 1)
        self.assertFalse(assess(self.root)["model_assessments"]["positional_60_alpha10"]["production_eligible"])

    def test_interrupted_after_push_retries_receipt_only_even_after_deadline(self):
        self.ready()
        initial = recover_advice(self.root, now=T)
        self.commit()
        before = (self.root / LEDGER).read_bytes()
        self.assertEqual(recover_advice(self.root, now=T.replace(hour=17)), initial)
        self.assertEqual(recover_advice(self.root, now=CUT)["status"], "unconfirmed_at_cutoff")
        result = prepare(self.root, enabled=True, now=CUT, fetch=self.run_api)
        self.assertTrue(result["advice"]["publication_verified"])
        self.assertEqual((self.root / LEDGER).read_bytes(), before)
        self.assertEqual(len(load(self.root / FORECAST_PATH)), 1)

    def test_separate_issue_commit_needs_its_own_exact_witness(self):
        self.ready()
        scheduled_shadow(self.root, T.replace(hour=15))
        first = self.commit()
        verify_and_record(self.root, fetch=self.run_api)
        recover_advice(self.root, now=T)
        second = self.commit()
        self.assertNotEqual(first, second)
        for bad in ({"created_at": DAY + "T09:00:00Z"}, {"head_sha": first},
                    {"created_at": DAY + "T07:04:59Z"}, {"event": "pull_request"},
                    {"head_branch": "feature"}, {"name": "Other workflow"}):
            self.assertEqual(witness_issues(self.root, fetch=lambda c: self.run_api(c, **bad)), 0)
        self.official(7105, DAY)
        self.assertEqual(graded_predictions(self.root), [])
        self.assertEqual(snapshot(self.root, CUT)["issued_draws"], 0)
        self.assertEqual(witness_issues(self.root, fetch=self.run_api), 1)
        self.assertEqual(graded_predictions(self.root)[0]["verification"],
                         "bank_primary_rakuten_publication_match")

    def test_manual_input_only_never_grades_automated_advice(self):
        self.ready()
        recover_advice(self.root, now=T)
        self.commit()
        prepare(self.root, enabled=True, now=CUT, fetch=self.run_api)
        for source, url in (("mizuhobank", BANK), ("takarakuji_official", "https://www.takarakuji-official.jp/")):
            record_observation(self.root, round_number=7105, draw_date=DAY, number="0011",
                               source=source, url=url, at=CUT.replace(hour=19))
        self.assertEqual(graded_predictions(self.root), [])

    def test_verified_outcome_prevents_any_forecast_for_that_draw(self):
        self.ready()
        self.official(7105, DAY)
        self.assertEqual(recover_advice(self.root, now=T)["status"], "outcome_already_observed")
        self.assertFalse((self.root / LEDGER).exists())

    def test_remote_readback_detects_missing_advice_and_missing_witness(self):
        self.ready()
        plan = prepare(self.root, enabled=True, now=T)
        self.assertTrue(readback(self.root, plan, enabled=True, now=CUT)["failed"])
        (self.root / LEDGER).unlink()
        with self.assertRaisesRegex(ValueError, "remote main"):
            readback(self.root, plan, enabled=True, now=T)

    def test_edited_advice_with_recomputed_checksum_is_rejected(self):
        self.ready()
        recover_advice(self.root, now=T)
        row = read_issued(self.root)[0]
        for key in ("previous_sha256", "event_sha256"):
            del row[key]
        row["numbers"] = ["0001" if row["numbers"] != ["0001"] else "0002"]
        (self.root / LEDGER).unlink()
        append(self.root / LEDGER, row)
        with self.assertRaisesRegex(ValueError, "frozen"):
            published_issues(self.root)

    def test_commit_without_ci_never_grades_or_passes_final_audit(self):
        self.ready()
        plan = prepare(self.root, enabled=True, now=T)
        self.commit()
        self.official(7105, DAY)
        pending = prepare(self.root, enabled=True, now=CUT.replace(hour=22),
                          fetch=lambda _: {"workflow_runs": []})
        self.assertTrue(readback(self.root, pending, enabled=True, now=CUT.replace(hour=22))["failed"])
        self.assertFalse((self.root / RECEIPTS).exists())
        self.assertFalse((self.root / WITNESS_PATH).exists())
        self.assertFalse(graded_predictions(self.root))
        self.assertEqual(assess(self.root)["eligible_prospective_draws"], 0)
        self.assertFalse(plan["advice"]["publication_verified"])

    def test_delayed_job_never_backdates_the_pending_ledger(self):
        self.ready()
        with patch("numbers4_agent.issuance._clock", side_effect=[T, T, CUT]):
            with self.assertRaises(ValueError):
                recover_advice(self.root)
        self.assertFalse((self.root / LEDGER).exists())

    def test_schedule_and_runner_isolation(self):
        workflows = Path(__file__).resolve().parents[1] / ".github/workflows"
        cycle = (workflows / "verified-autolearn.yml").read_text()
        self.assertIn("5,20,35,50 7-8 * * 1-5", cycle)
        self.assertIn("5 9 * * 1-5", cycle)
        self.assertIn("vars.NUMBERS4_AUTO_ISSUE_ADVICE", cycle)
        self.assertIn("github.ref == 'refs/heads/main'", cycle)
        self.assertIn("git merge-base --is-ancestor HEAD origin/main", cycle)
        self.assertIn("gh workflow run ci.yml --ref main", cycle)
        self.assertIn("verified_cycle readback", cycle)
        self.assertNotIn("--force", cycle)
        official = (workflows / "official-results.yml").read_text()
        self.assertIn("needs.fetch-and-verify.result == 'success'", official)
        self.assertIn("gh workflow run verified-autolearn.yml", official)
        self.assertIn('--require-round "$REQUIRED_ROUND"', official)
        self.assertIn("missing_predecessor", official)
