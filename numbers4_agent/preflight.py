"""Read-only checks shared by draw-day diagnostics and new forecast creation."""
from __future__ import annotations

from datetime import datetime, time
import json
from pathlib import Path

from .draw_schedule import DEADLINE_CLOCK
from .historical_archive import load_archive
from .official_fetch import RAW_RESEARCH
from .online_ops import pending_secondary
from .operational_health import ingestion_health
from .rules import four_digits
from .sources import JST, aware_time, iso_date, reconcile

OPEN = time(16)


def latest_observed_round(root: Path, now: datetime) -> int | None:
    """A known outcome can veto a new forecast. It cannot qualify a training row."""
    last = max(reconcile(root), default=0)
    report = ingestion_health(root, now)
    if report["state"] == "invalid_evidence":
        raise ValueError("invalid official ingestion evidence")
    last = max(last, report.get("latest_observed_round") or 0)
    archive, _ = load_archive(root)
    if archive:
        last = max(last, archive[-1]["round"])
    pending = pending_secondary(root)
    if pending is not None:
        if pending > len(archive) + 1:
            raise ValueError("unmatched round is inconsistent with the archive")
        last = max(last, pending)
    path = root / "research" / RAW_RESEARCH
    if path.is_file():
        cache = json.loads(path.read_text(encoding="utf-8"))
        if (not isinstance(cache, dict) or cache.get("version") != "numbers4-research-source-v1"
                or cache.get("publisher") != "rakuten_lottery_publication_only"
                or cache.get("verified_official") is not False or not isinstance(cache.get("rows"), list)
                or type(cache.get("rows_count")) is not int or cache["rows_count"] != len(cache["rows"])):
            raise ValueError("invalid publisher result cache")
        for row in cache["rows"]:
            if not isinstance(row, dict) or type(row.get("round")) is not int or row["round"] < 1:
                raise ValueError("invalid publisher round")
            iso_date(row["draw_date"])
            four_digits(row["winning_number"])
            last = max(last, row["round"])
    return last or None


def checks(root: Path, now: datetime, target: int | None, verified: list[dict]) -> dict:
    """Report all prerequisites even before opening. Never infer a target."""
    now = now.astimezone(JST)
    window = ("weekend" if now.weekday() >= 5 else "before" if now.time() < OPEN
              else "closed" if now.time() >= DEADLINE_CLOCK else "open")
    try:
        observed = latest_observed_round(root, now)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        observed, outcome = None, "invalid_evidence"
    else:
        outcome = ("no_target" if target is None else
                   "observed" if observed is not None and observed >= target else "not_seen")
    required = target - 1 if target else None
    latest = verified[-1]["round"] if verified else None
    prior = next((row for row in verified if row["round"] == required), None)
    previous = ("no_target" if target is None else "missing" if not prior else
                "unavailable" if any(r["draw_date"] >= now.date().isoformat()
                                     or aware_time(r["verified_at_jst"]) > now
                                     for r in verified if r["round"] <= required) else "verified")
    return {"window": window, "required_round": required, "previous": previous,
            "latest_verified_round": latest, "latest_observed_round": observed, "outcome": outcome}


def audit_lines(health: dict, *, advice_enabled: bool, dedicated: bool) -> list[str]:
    """Summarize the same snapshot as the dashboard without disclosing runner labels."""
    feed, schedule = health["official_ingestion"], health["schedule"]
    advice = health.get("issuance", {})
    check = advice.get("preflight", {})
    denied = "・".join({"mizuhobank": "みずほ銀行", "rakuten": "楽天"}[name]
                      for name in feed["denied_publishers"])
    required = check.get("required_round")
    previous = {"verified": "照合済み", "unavailable": "確認日時に不整合", "missing": "照合待ち"}
    count = schedule["reviewed_entries_today_or_later"]
    target = schedule["target_round"]
    lines = [
        "## 正式予測の発行前確認（日本時間）",
        "- 対象日　" + advice.get("draw_date", "日程を要確認") + (f"　第{target:,}回" if target else ""),
        f"- 日程　{schedule['state']}" + (f"（本日以降の登録数 {count}）" if count is not None else ""),
        f"- 公式取得　{feed['state']}" + (f"（取得拒否　{denied}）" if denied else ""),
        "- 前回の取得確認　" + (feed["checked_at_jst"] or "確認記録なし"),
        "- 直前回　" + (f"第{required:,}回　{previous[check['previous']]}" if required else "対象回未確定"),
        "- 自動発行設定　" + ("有効" if advice_enabled else "無効"),
        "- 15時20分の追加取得用ランナー　" + ("設定あり（稼働は未確認）" if dedicated else "未設定"),
    ]
    if check.get("outcome") == "observed":
        lines.append("- 対象回以降の結果が記録済みのため新規発行を停止")
    elif check.get("outcome") == "invalid_evidence":
        lines.append("- 結果の記録に不整合があるため新規発行を停止")
    lines.extend([
        f"- 発行状況　{advice.get('status', '日程を要確認')}",
        "- 締切前の自動発行の公開証拠　" + ("確認済み" if advice.get("publication_verified") else "未確認"),
        "",
        "[日程登録と公式照合の復旧手順](https://github.com/Joker7822/NUMBERS4_AI_AGENT/blob/main/docs/official_ingestion_recovery.md)",
        "",
    ])
    return lines
