"""Exercise the actual Pages readiness check without a deployment or network."""
from pathlib import Path
import runpy
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
ACTION = ROOT / ".github/actions/publish-dashboard"
wait_for_upload = runpy.run_path(str(ACTION / "verify_upload.py"))["wait_for_upload"]


def listing(**updates):
    item = dict(name="github-pages-42-2", id=802, expired=False,
                size_in_bytes=200, workflow_run={"id": 42})
    item.update(updates)
    return {"total_count": 1, "artifacts": [item]}


EMPTY = {"total_count": 0, "artifacts": []}


class PagesUploadTests(unittest.TestCase):
    def test_delayed_listing_filters_out_the_previous_attempt(self):
        get, sleep = Mock(side_effect=[EMPTY, EMPTY, listing()]), Mock()
        wait_for_upload("42", "2", "802", get=get, sleep=sleep)
        self.assertEqual(get.call_count, 3)
        for args in get.call_args_list:
            self.assertTrue(args.args[0].endswith("runs/42/artifacts?name=github-pages-42-2"))

    def test_stale_duplicate_or_invalid_upload_cannot_publish(self):
        duplicate = {"total_count": 2, "artifacts": listing()["artifacts"] * 2}
        for case in [duplicate, listing(expired=True), listing(size_in_bytes=0), listing(id=801),
                     listing(name="github-pages-42-1"), listing(workflow_run={"id": 41})]:
            with self.subTest(case=case), self.assertRaises(ValueError):
                wait_for_upload("42", "2", "802", get=lambda _: case, sleep=Mock())
        with self.assertRaises(ValueError):
            wait_for_upload("42", "2", "", get=Mock(), sleep=Mock())

    def test_missing_upload_has_a_bounded_wait(self):
        sleep = Mock()
        with self.assertRaises(TimeoutError):
            wait_for_upload("42", "2", "802", get=lambda _: EMPTY, sleep=sleep)
        self.assertEqual(sum(c.args[0] for c in sleep.call_args_list), 32)

    def test_every_pages_job_uses_the_checked_attempt(self):
        action = (ACTION / "action.yml").read_text()
        name = "github-pages-${{ github.run_id }}-${{ github.run_attempt }}"
        self.assertIn("name: " + name, action)
        self.assertIn("artifact_name: " + name, action)
        self.assertIn("steps.upload.outputs.artifact_id", action)
        self.assertLess(action.index("verify_upload.py"), action.index("uses: actions/deploy-pages@"))
        for file in ("pages", "official-results", "online-learning", "predictive-research"):
            yml = (ROOT / f".github/workflows/{file}.yml").read_text()
            self.assertIn("actions: read", yml)
            self.assertIn("uses: ./.github/actions/publish-dashboard", yml)
            self.assertNotIn("uses: actions/deploy-pages@", yml)
