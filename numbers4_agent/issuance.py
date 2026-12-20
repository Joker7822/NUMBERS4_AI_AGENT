"""Pre-draw one-number advice. A local ledger entry alone is never a release."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from .automatic_learning import (
    FORECAST_PATH, MODELS, PROTOCOL_HASH, VERSION, _training_hash,
    _validated_witnesses, _verified, assess, recommend_champion, scheduled_shadow,
    validate_publication_receipt,
)
from .draw_schedule import DEADLINE_CLOCK, target_for_date
from .ledger import AUTO_PREFIX, ISSUED_FILE, issue, read_issued
from .publication_witness import _find_introduction_commit, publication_receipt
from .preflight import OPEN, checks
from .sources import JST, aware_time
from .store import append, load

RECEIPTS = Path("data/issued_publication_witnesses.jsonl")
LEDGER = Path("data") / ISSUED_FILE
RECEIPT_VERSION = "numbers4-issued-publication-v1"


def _clock(now: datetime | None) -> datetime:
    now = now or datetime.now(JST)
    if now.utcoffset() is None:
        raise ValueError("an aware timestamp is required")
    return now.astimezone(JST)


def _check_advice(row: dict, shadow: dict) -> None:
    """Bind the exact number and policy, including the earlier automatic cutoff."""
    champion = shadow["champion_at_issue"]
    expected = shadow["baseline_number"] if champion == "uniform" else (
        shadow["models"][champion]["number"] if champion in MODELS else None)
    when = aware_time(row["issued_at_jst"]).astimezone(JST)
    if (shadow.get("version") != VERSION or shadow.get("protocol_sha256") != PROTOCOL_HASH
            or shadow.get("actual_purchase") is not False or row.get("promotion_eligible") is not False
            or shadow.get("source_status") != "bank_primary_rakuten_publication_match"
            or row["shadow_event_sha256"] != shadow["event_sha256"]
            or row["target_round"] != shadow["round"] or row["draw_date"] != shadow["draw_date"]
            or row["model_version"] != AUTO_PREFIX + champion
            or row["mode"] != "straight" or row["numbers"] != [expected]
            or shadow["champion_number"] != expected
            or row["freeze_deadline_jst"] != shadow["freeze_deadline_jst"]
            or when.date().isoformat() != row["draw_date"] or not OPEN <= when.time() < DEADLINE_CLOCK
            or when < aware_time(shadow["issued_at_jst"])):
        raise ValueError("issued advice does not reproduce the frozen candidate")


def _evidence(root: Path) -> tuple[list[dict], dict, dict]:
    rows = read_issued(root)
    auto = {r["target_round"]: r for r in rows if "shadow_event_sha256" in r}
    receipts = load(root / RECEIPTS)
    if not auto and not receipts:
        return rows, {}, {}
    shadows = load(root / FORECAST_PATH)
    proofs = _validated_witnesses(root, shadows)
    by_round = {s["round"]: s for s in shadows}
    for rnd, row in auto.items():
        if rnd not in by_round:
            raise ValueError("issued advice is missing its frozen candidate")
        _check_advice(row, by_round[rnd])
    verified = {}
    for receipt in receipts:
        rnd = receipt.get("round")
        if (type(rnd) is not int or rnd not in auto or rnd in verified or rnd not in proofs
                or receipt.get("shadow_event_sha256") != auto[rnd]["shadow_event_sha256"]):
            raise ValueError("orphan, duplicate or mismatched advice receipt")
        validate_publication_receipt(receipt, auto[rnd], RECEIPT_VERSION)
        verified[rnd] = receipt
    return rows, proofs, verified


def published_issues(root: Path) -> list[dict]:
    """Preserve legacy/manual entries and exclude all unconfirmed automatic rows."""
    rows, _, receipts = _evidence(root)
    return [row for row in rows
            if "shadow_event_sha256" not in row or row["target_round"] in receipts]


def witness_issues(root: Path, *, fetch=None) -> int:
    """Backfill receipts only, never predictions. Works after the cutoff as well."""
    rows, proofs, receipts = _evidence(root)
    added = 0
    for row in rows:
        rnd = row["target_round"]
        if "shadow_event_sha256" not in row or rnd in receipts or rnd not in proofs:
            continue
        commit = _find_introduction_commit(root, row, LEDGER)
        receipt = publication_receipt(row, commit, fetch=fetch)
        if receipt:
            append(root / RECEIPTS, {"version": RECEIPT_VERSION, "round": rnd,
                                    "shadow_event_sha256": row["shadow_event_sha256"], **receipt})
            added += 1
    return added


def issuance_status(root: Path, now: datetime | None = None) -> dict:
    """Read today's target only. No fallback from a weekday, mirror or prior draw."""
    now = _clock(now)
    day = now.date().isoformat()
    target = target_for_date(root, day)
    rows, _, receipts = _evidence(root)
    result = {"draw_date": day, "target_round": target["round"] if target else None,
              "publication_verified": False, "actual_purchase": False}
    prior = _verified(root)
    check = checks(root, now, result["target_round"], prior)
    result["preflight"] = check
    if target is None:
        return {**result, "status": "outside_window" if now.weekday() >= 5 else "no_reviewed_schedule"}
    rnd = target["round"]
    for row in rows:
        if row["target_round"] != rnd and row["draw_date"] != day:
            continue
        if row["target_round"] != rnd or row["draw_date"] != day:
            raise ValueError("issued round/date conflicts with reviewed schedule")
        result["event_sha256"] = row["event_sha256"]
        if "shadow_event_sha256" not in row:
            return {**result, "status": "existing_manual_advice"}
        if rnd in receipts:
            receipt = receipts[rnd]
            return {**result, "status": "publication_verified", "publication_verified": True,
                    "github_run_id": receipt["github_run_id"],
                    "github_head_sha": receipt["github_head_sha"]}
        return {**result, "status": "unconfirmed_at_cutoff" if now.time() >= DEADLINE_CLOCK
                else "awaiting_publication_witness"}
    if now.time() >= DEADLINE_CLOCK:
        return {**result, "status": "missed_deadline"}
    if now.time() < OPEN:
        return {**result, "status": "outside_window"}
    if aware_time(target["reviewed_at_jst"]) > now:
        return {**result, "status": "review_not_yet_effective"}
    if check["outcome"] == "invalid_evidence":
        return {**result, "status": "integrity_blocked", "reason": "invalid_observation_evidence"}
    if check["outcome"] == "observed":
        return {**result, "status": "outcome_already_observed"}
    if check["previous"] == "missing":
        return {**result, "status": "missing_previous_verified_draw", "required_round": rnd - 1}
    if check["previous"] != "verified":
        raise ValueError("training evidence unavailable at issuance")
    blocker = assess(root)["integrity_blocker"]
    if blocker:
        return {**result, "status": "integrity_blocked", "reason": blocker}
    return {**result, "status": "ready_to_issue"}


def recover_advice(root: Path, *, now: datetime | None = None) -> dict:
    """One pre-draw attempt. Refuse to replace any existing manual or automatic row."""
    stamp = _clock(now)
    state = issuance_status(root, stamp)
    if state["status"] != "ready_to_issue":
        return state
    rnd = state["target_round"]
    frozen = scheduled_shadow(root, stamp)
    if "forecast_sha256" not in frozen:
        raise ValueError("shadow forecast could not be frozen")
    shadow = load(root / FORECAST_PATH)[-1]
    prior = _verified(root)
    recommendation = recommend_champion(root, rnd)
    if (shadow["round"] != rnd or shadow["event_sha256"] != frozen["forecast_sha256"]
            or shadow["training_sha256"] != _training_hash(prior)
            or shadow["training_last_round"] != rnd - 1
            or shadow["training_verified_rounds"] != len(prior)
            or any(aware_time(r["verified_at_jst"]) > aware_time(shadow["issued_at_jst"]) for r in prior)
            or recommendation["selected_champion"] != shadow["champion_at_issue"]
            or recommendation["numbers"] != [shadow["champion_number"]]):
        raise ValueError("frozen champion or training prefix changed")
    # A slow assessment must never use a stale pre-cutoff timestamp.
    stamp = _clock(now)
    advice = dict(target_round=rnd, draw_date=state["draw_date"], mode="straight",
                  numbers=recommendation["numbers"], model_version=AUTO_PREFIX + shadow["champion_at_issue"],
                  shadow_event_sha256=shadow["event_sha256"])
    _check_advice({**advice, "issued_at_jst": stamp.isoformat(), "promotion_eligible": False,
                   "freeze_deadline_jst": shadow["freeze_deadline_jst"]}, shadow)
    row = issue(root, **advice, deadline_jst=shadow["freeze_deadline_jst"], now=stamp)
    pending = issuance_status(root, stamp)
    if pending["status"] != "awaiting_publication_witness" or pending["event_sha256"] != row["event_sha256"]:
        raise ValueError("issued advice readback mismatch")
    return pending
