"""Numbers4 command line entry point. No network writes or lottery purchases."""
from __future__ import annotations
import argparse
from pathlib import Path
import json
import os
import sys

from .dashboard import snapshot, write_dashboard
from .evaluation import graded_predictions, walk_forward
from .ledger import issue
from .issuance import issuance_status, recover_advice, witness_issues
from .models import ranked_candidates
from .sources import corroborated_draws, record_observation, reconcile
from .official_fetch import PublisherAccessDenied, sync
from .draw_schedule import register_review
from .operational_health import compact_ingestion, INGESTION_PATH
from .proof import run as research_proof, save_report
from .historical_archive import archive_summary, load_archive
from .ranking import write_order
from .online_learning import write_replay
from .box_strategy import audit as audit_box
from .return_audit import audit as audit_returns
from .payout_research import audit as audit_payouts
from .integrated_audit import audit as audit_integrated
from .straight_challenger import write_report as write_straight_benchmark
from .adaptive_replay import audit as audit_adaptive, audit_ranks
from .open_web import inspect_urls as inspect_public_web
from .research_discovery import (
    DEFAULT_TOPICS, write_research_cycle as write_predictive_research_cycle,
)
from .secondary_feed import refresh as refresh_secondary, audit_related
from .automatic_learning import (freeze_shadow, assess as assess_prospective,
                                  apply_policy, recommend_champion)
from .publication_witness import verify_and_record as verify_shadow_publication
from .evolution import cycle as evolve_research_cycle


def print_json(data: object) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False))


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="numbers4-agent", description="Numbers4 research and read-only audit toolkit")
    ap.add_argument("--root", type=Path, default=Path("."), help="repository root")
    sub = ap.add_subparsers(dest="command", required=True)
    observe = sub.add_parser("observe", help="append a human-entered official-source observation")
    observe.add_argument("--round", type=int, required=True)
    observe.add_argument("--draw-date", required=True)
    observe.add_argument("--number", required=True, help="exactly four digits including leading zero")
    observe.add_argument("--source", choices=["mizuhobank", "takarakuji_official"], required=True)
    observe.add_argument("--url", required=True, help="actual official page containing this draw")
    recommend = sub.add_parser("recommend", help="produce non-issued research candidates")
    recommend.add_argument("--target-round", type=int, required=True)
    recommend.add_argument("--mode", choices=["straight", "box", "set"], default="straight")
    recommend.add_argument("--method", choices=["champion", "uniform", "positional", "expanding"],
                           help="BOX/SET default to positional, STRAIGHT to champion. Expanding is STRAIGHT research.")
    recommend.add_argument("--count", type=int, default=1)
    publish = sub.add_parser("issue", help="append one explicit advice-only, pre-deadline forecast")
    publish.add_argument("--target-round", type=int, required=True)
    publish.add_argument("--draw-date", required=True)
    publish.add_argument("--deadline-jst", required=True, help="draw day and no later than 18:30 +09:00")
    publish.add_argument("--mode", choices=["straight", "box", "set"], required=True)
    publish.add_argument("--numbers", nargs=1, required=True, metavar="NNNN")
    publish.add_argument("--model-version", required=True)
    publish.add_argument("--ack-advice-only", action="store_true", required=True)
    frozen = sub.add_parser("freeze-shadow",
                            help="freeze one-bank-verified-history, draw-day shadow model forecast")
    frozen.add_argument("--target-round", type=int, required=True)
    frozen.add_argument("--draw-date", required=True)
    sub.add_parser("witness-shadow", help="verify public GitHub push-run predraw publication receipts")
    sub.add_parser("issuance-status", help="check today's reviewed target and published advice")
    recovery = sub.add_parser("recover-advice", help="prepare one missing pre-draw forecast for publication")
    recovery.add_argument("--ack-advice-only", action="store_true", required=True)
    sub.add_parser("witness-advice", help="verify committed shadow and advice against GitHub server times")
    sub.add_parser("assess-challengers", help="audit true prospective official-only candidate metrics")
    sub.add_parser("auto-promote", help="advance or rollback champion ONLY if rigorous gates pass")
    sub.add_parser("audit", help="print snapshot and source conflicts")
    review = sub.add_parser("register-reviewed-draw", help="append a human-reviewed official draw schedule entry")
    review.add_argument("--target-round", type=int, required=True)
    review.add_argument("--draw-date", required=True)
    review.add_argument("--source-url", required=True, help="official page documenting this exact round/date")
    review.add_argument("--human-reviewed", action="store_true", required=True)
    sub.add_parser("evaluate", help="grade published advice against matching approved sources")
    sub.add_parser("backtest", help="historical walk-forward, never prospective confirmation")
    returns = sub.add_parser("audit-returns", help="read-only historical random-ticket return audit")
    returns.add_argument("--simulations", type=int, default=10000)
    returns.add_argument("--seed", type=int, default=20261126)
    sub.add_parser("audit-payouts", help="read-only prior-observation payout research audit")
    integrated = sub.add_parser("audit-integrated", help="read-only integrated evidence audit")
    integrated.add_argument("--simulations", type=int, default=10000)
    integrated.add_argument("--seed", type=int, default=20261126)
    sub.add_parser("audit-history", help="validate full secondary archive from round 1 (not officially verified)")
    sub.add_parser("replay-history", help="research-only predict each draw starting from round 2")
    sub.add_parser("benchmark-box", help="compare distinct BOX models on matched historical dates and costs")
    sub.add_parser("benchmark-set", help="compare exact and unordered SET hits on the same dates as BOX")
    adaptive = sub.add_parser("benchmark-adaptive", help="compare past-only conditional STRAIGHT models")
    adaptive.add_argument("--csv", action="store_true", help="emit one research row per draw to stdout")
    ranks = sub.add_parser("benchmark-ranks", help="audit ranks over 0000-9999 and a past-only selector")
    ranks.add_argument("--csv", action="store_true", help="emit one row of ranks per historical draw")
    order = sub.add_parser("rank-order", help="write all 10000 research numbers by rank as CSV")
    order.add_argument("--target-round", type=int, help="historical draw or next draw (default)")
    challenger = sub.add_parser("benchmark-straight",
                               help="research-only rolling STRAIGHT models against a uniform reference")
    challenger.add_argument("--split-round", type=int, default=5000,
                            help="last historical development round (default 5000)")
    challenger.add_argument("--output", type=Path, default=Path("research/straight_challenger_report.json"),
                            help="exploratory report only; never overwrite issuance ledgers")
    sub.add_parser("refresh-secondary", help="append only corroborated two-mirror secondary history")
    sub.add_parser("audit-references", help="read-only check allowlisted online official rules and statistical methods")
    evolution = sub.add_parser("evolve-research",
        help="search method hypotheses, evolve safe learners and FULL-replay draw 2 onward")
    evolution.add_argument("--query", action="append", default=[],
                           help="optional research query (repeat without a fixed query-count cap)")
    evolution.add_argument("--split-round", type=int, default=5000,
                           help="reused historical development split, never prospective proof")
    evolution.add_argument("--search-requests", type=int, default=8,
                           help="bounded API request budget per generation (1-100); no lifetime source cap")
    evolution.add_argument("--offline", action="store_true",
                           help="explicit offline fallback (no online retrieval) for testing")
    scientific = sub.add_parser("research-cycle",
        help="search for predictive-method research and benchmark frozen STRAIGHT challengers")
    scientific.add_argument("--query", action="append", default=[],
                            help="research question; repeat for multiple searches (max 8)")
    scientific.add_argument("--output", type=Path,
                            default=Path("research/predictive_research_cycle.json"),
                            help="research-only evidence report")
    research_web = sub.add_parser("research-web",
                                  help="inspect opt-in public HTTPS pages beyond the official source allowlist")
    research_web.add_argument("--url", action="append", default=[],
                              help="one public HTTPS page, repeat for additional pages")
    research_web.add_argument("--url-file", type=Path,
                              help="optional UTF-8 file of one HTTPS URL per line; no fixed total")
    research_web.add_argument("--start-index", type=int, default=0,
                              help="resume URL list from zero-based index")
    research_web.add_argument("--batch-size", type=int, default=25,
                              help="pages to process this run; next_start_index continues the remaining list")
    fetch = sub.add_parser("fetch-official", help="retrieve bank/Rakuten and verify identical published draw rows")
    fetch.add_argument("--months-back", type=int, default=12)
    fetch.add_argument("--require-round", type=int,
                       help="require a fresh two-source match for this round before writing any rows")
    fetch.add_argument("--save-status", action="store_true", help="save the compact ingestion status for authorized local recovery")
    fetch.add_argument("--bank-browser-fallback", action="store_true",
                       help="render the approved Mizuho result page with Chromium if raw HTML is empty")
    proof = sub.add_parser("prove", help="run preregistration-limited exploratory historical test")
    proof.add_argument("--output", type=Path, default=Path("research/historical_backtest.json"))
    dash = sub.add_parser("build-dashboard", help="produce public snapshot without changing evidence")
    dash.add_argument("--output", type=Path, default=Path("docs/data/status.json"))
    return ap


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    root = args.root.resolve()
    try:
        if args.command == "observe":
            result = record_observation(root, round_number=args.round, draw_date=args.draw_date,
                                        number=args.number, source=args.source, url=args.url)
        elif args.command == "recommend":
            if args.method is None:
                args.method = "champion" if args.mode == "straight" else "positional"
            if args.method == "champion":
                if args.count != 1 or args.mode != "straight":
                    raise ValueError("automatic champion is a one-ticket STRAIGHT-only model")
                result = recommend_champion(root, args.target_round)
            else:
                result = ranked_candidates(corroborated_draws(root), args.target_round,
                                           mode=args.mode, count=args.count, method=args.method)
        elif args.command == "register-reviewed-draw":
            result = register_review(root, target_round=args.target_round, draw_date=args.draw_date,
                                     source_url=args.source_url, human_reviewed=args.human_reviewed)
        elif args.command == "freeze-shadow":
            result = freeze_shadow(root, target_round=args.target_round,
                                   draw_date=args.draw_date)
        elif args.command == "witness-shadow":
            result = verify_shadow_publication(root)
        elif args.command == "issuance-status":
            result = issuance_status(root)
        elif args.command == "recover-advice":
            result = recover_advice(root)
        elif args.command == "witness-advice":
            shadow = verify_shadow_publication(root)
            result = {"shadow": shadow, "new_advice_receipts": witness_issues(root),
                      "today": issuance_status(root)}
        elif args.command == "assess-challengers":
            result = assess_prospective(root)
        elif args.command == "auto-promote":
            result = apply_policy(root)
        elif args.command == "issue":
            result = issue(root, target_round=args.target_round, draw_date=args.draw_date,
                           mode=args.mode, numbers=args.numbers,
                           deadline_jst=args.deadline_jst, model_version=args.model_version)
        elif args.command == "evaluate":
            result = {"status": "matched_sources_only", "graded": graded_predictions(root)}
        elif args.command == "backtest":
            result = walk_forward(root)
        elif args.command == "audit-returns":
            result = audit_returns(root, simulations=args.simulations, seed=args.seed)
        elif args.command == "audit-payouts":
            result = audit_payouts(root)
        elif args.command == "audit-integrated":
            result = audit_integrated(root, simulations=args.simulations, seed=args.seed)
        elif args.command == "audit-history":
            result = archive_summary(root)
        elif args.command == "replay-history":
            result = write_replay(root)
        elif args.command == "benchmark-box":
            result = audit_box(root)
        elif args.command == "benchmark-set":
            result = audit_box(root)["set_strategy"]
        elif args.command in ("benchmark-adaptive", "benchmark-ranks"):
            run = audit_adaptive if args.command == "benchmark-adaptive" else audit_ranks
            result = run(root, csv_file=sys.stdout if args.csv else None)
            if args.csv:
                return 0
        elif args.command == "rank-order":
            rows, _ = load_archive(root)
            target = len(rows)+1 if args.target_round is None else args.target_round
            write_order(rows, target, sys.stdout)
            return 0
        elif args.command == "benchmark-straight":
            result = write_straight_benchmark(root, output=args.output,
                                              split_round=args.split_round)
        elif args.command == "refresh-secondary":
            result = refresh_secondary(root)
            report=root/"research/online_source_audit.json"
            report.parent.mkdir(parents=True,exist_ok=True)
            report.write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
        elif args.command == "audit-references":
            result = audit_related()
            report=root/"research/online_reference_audit.json"
            report.parent.mkdir(parents=True,exist_ok=True)
            report.write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
        elif args.command == "evolve-research":
            result = evolve_research_cycle(
                root, queries=args.query or None,
                offline=args.offline, split_round=args.split_round,
                search_request_budget=args.search_requests,
                brave_api_key=os.environ.get("BRAVE_SEARCH_API_KEY") or None,
            )
        elif args.command == "research-cycle":
            result = write_predictive_research_cycle(
                root, args.output,
                queries=args.query or list(DEFAULT_TOPICS),
                brave_api_key=os.environ.get("BRAVE_SEARCH_API_KEY") or None,
            )
        elif args.command == "research-web":
            urls = list(args.url)
            if args.url_file is not None:
                urls.extend(line.strip() for line in
                            args.url_file.read_text(encoding="utf-8-sig").splitlines()
                            if line.strip() and not line.lstrip().startswith("#"))
            result = inspect_public_web(urls, start_index=args.start_index,
                                        batch_size=args.batch_size)
        elif args.command == "fetch-official":
            result = sync(root, months_back=args.months_back,
                          bank_browser_fallback=args.bank_browser_fallback, require_round=args.require_round)
            if args.save_status:
                path = root / INGESTION_PATH
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(compact_ingestion(result), ensure_ascii=False,
                                           indent=2) + "\n", encoding="utf-8")
        elif args.command == "prove":
            result = save_report(root, root / args.output)
        elif args.command == "build-dashboard":
            result = write_dashboard(root, args.output)
        else:
            result = snapshot(root)
            result["source_rounds"] = reconcile(root)
        print_json(result)
        return 0
    except PublisherAccessDenied as exc:
        print(f"公開元が取得を拒否しました: {exc}", file=sys.stderr)
        return 3
    except (ValueError, TypeError, KeyError, OSError) as exc:
        print(f"検証エラー: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
