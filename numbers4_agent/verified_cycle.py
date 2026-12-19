"""Trusted main-branch workflow. Keep creation, witnessing and remote readback distinct."""
from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import sys

from .automatic_learning import (
    FORECAST_PATH, _validated_witnesses, apply_policy, assess, scheduled_shadow,
)
from .draw_schedule import DEADLINE_CLOCK
from .evaluation import graded_predictions
from .issuance import _clock, issuance_status, recover_advice, witness_issues, LEDGER
from .ledger import read_issued
from .publication_witness import verify_and_record
from .sources import aware_time
from .store import load


def prepare(root: Path, *, enabled: bool, monitor=False, receipts_only=False,
            now: datetime | None = None, fetch=None) -> dict:
    """Recover missed CI receipts first. Receipt-only runs never modify forecasts."""
    proof = verify_and_record(root, fetch=fetch)
    new_advice = witness_issues(root, fetch=fetch)
    changed = bool(proof["new_verified_witnesses"] or new_advice)
    if changed or not (monitor or receipts_only):
        review = apply_policy(root, now=now)
    else:
        review = assess(root)
    state = issuance_status(root, now)
    previous = (root / LEDGER).read_bytes() if (root / LEDGER).exists() else b""
    if not receipts_only:
        if enabled and state["status"] == "ready_to_issue":
            state = recover_advice(root, now=now)
        elif state["status"] not in {"integrity_blocked", "outcome_already_observed",
                                    "review_not_yet_effective"}:
            # Shadow comparisons are independent of consent to issue advice.
            scheduled_shadow(root, _clock(now))
    if (root / LEDGER).exists():
        current = (root / LEDGER).read_bytes()
        if current != previous:
            if (not enabled or receipts_only or not current.startswith(previous)
                    or len(current[len(previous):].splitlines()) != 1
                    or state["status"] != "awaiting_publication_witness"
                    or state["event_sha256"] != read_issued(root)[-1]["event_sha256"]):
                raise ValueError("unexpected change to the issued ledger")
    elif previous:
        raise ValueError("issued ledger was removed")
    shadows = load(root / FORECAST_PATH)
    witnesses = _validated_witnesses(root, shadows)
    rnd = state["target_round"]
    today = next((r for r in shadows if r["round"] == rnd), None)
    needs_ci = bool(today and _clock(now) < aware_time(today["freeze_deadline_jst"]) and
                    (rnd not in witnesses or state["status"] == "awaiting_publication_witness"))
    return {"advice": state, "dispatch_ci": needs_ci, "new_advice_receipts": new_advice,
            "shadow_event": today["event_sha256"] if today else None,
            "eligible_draws": review["eligible_prospective_draws"],
            "integrity_blocker": review["integrity_blocker"]}


def readback(root: Path, plan: dict, *, enabled: bool, now: datetime | None = None) -> dict:
    """Called after fetching origin/main. Never report a local plan as confirmed."""
    stamp = _clock(now)
    state = issuance_status(root, stamp)
    expected = plan["advice"]
    if (expected["draw_date"], expected["target_round"]) != (state["draw_date"], state["target_round"]):
        raise ValueError("target changed before remote readback")
    if expected.get("event_sha256") and expected["event_sha256"] != state.get("event_sha256"):
        raise ValueError("remote main does not contain the expected advice")
    rnd = state["target_round"]
    shadows = load(root / FORECAST_PATH)
    witnesses = _validated_witnesses(root, shadows)
    today = next((r for r in shadows if r["round"] == rnd), None)
    if plan["shadow_event"] and (not today or today["event_sha256"] != plan["shadow_event"]):
        raise ValueError("remote main does not contain the expected shadow")
    reviewed = rnd is not None
    closed = stamp.time() >= DEADLINE_CLOCK
    shadow_status = ("no_reviewed_target" if not reviewed else
                     "verified" if rnd in witnesses else
                     "pending" if today else "absent")
    # Manual entries are protected, never reported as auto-confirmed.
    failure = bool(reviewed and closed and (shadow_status != "verified" or
                   (enabled and state["status"] not in {"existing_manual_advice", "publication_verified"})))
    review = assess(root)
    if state["status"] == "unconfirmed_at_cutoff" or review["integrity_blocker"]:
        failure = True
    return {**state, "automatic_advice_enabled": enabled, "shadow_status": shadow_status,
            "integrity_blocker": review["integrity_blocker"], "failed": failure,
            "graded_draws": len(graded_predictions(root)),
            "eligible_draws": review["eligible_prospective_draws"]}


def main() -> int:
    phase = sys.argv[1]
    root = Path(".")
    enabled = os.environ.get("AUTO_ADVICE") == "true"
    if phase in {"prepare", "confirm"}:
        data = prepare(root, enabled=enabled, monitor=os.environ.get("MONITOR") == "true",
                       receipts_only=phase == "confirm")
        print(json.dumps(data))
        return 0
    if phase != "readback":
        raise ValueError("unknown publication phase")
    plan = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
    result = readback(root, plan, enabled=enabled)
    print(json.dumps(result))
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as out:
        print("### Numbers4 —", result["draw_date"], "JST", file=out)
        print("- Reviewed target", result["target_round"], file=out)
        print("- Automatic advice enabled", enabled, file=out)
        print("- Advice on main", result["status"], file=out)
        print("- Shadow on main", result["shadow_status"], file=out)
        print("- Graded advice / eligible prospective draws", result["graded_draws"], "/",
              result["eligible_draws"], file=out)
        if result["publication_verified"]:
            print("- Pre-deadline GitHub run", result["github_run_id"], result["github_head_sha"], file=out)
        print("- No purchases. No claim of predictive advantage.", file=out)
    if result["failed"]:
        print("::error::Missing or unverified publication at cutoff, or inconsistent evidence.")
        return 1
    if result["status"] in {"missing_previous_verified_draw", "no_reviewed_schedule",
                             "awaiting_publication_witness", "review_not_yet_effective"}:
        print("::warning::No confirmed automatic advice:", result["status"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
