"""CI-only Chrome check. Serve repository files and generated JSON in memory."""
from copy import deepcopy
import json
import mimetypes
from pathlib import Path
import sys
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright


def check_week(page, status):
    rows = status.get("recent_week", {}).get("research_replay", [])
    buttons = page.locator("#week-days button")
    assert buttons.count() == len(rows)
    assert page.locator("#week-preview").is_visible() == bool(rows)
    if not rows:
        return
    assert page.locator("#week-result").inner_text() == rows[0]["reference_result"]
    chosen = rows[-1]
    buttons.last.click()
    assert page.locator("#week-number").inner_text() == chosen["number"]
    assert page.locator("#week-verdict").inner_text() == ("参考一致" if chosen["straight_match"] else "不一致")
    with page.expect_response("**/data/status.json"):
        page.locator("#refresh").click()
    page.wait_for_selector('#dashboard-content[aria-busy="false"]')
    assert page.locator("#week-days [aria-pressed=true]").get_attribute("value") == str(chosen["round"])
    assert page.locator("#week-result").inner_text() == chosen["reference_result"]
    assert page.locator("#graded-count").text_content() == str(status["graded_issued_draws"])
    page.locator('#week-preview a[href="#recent-week-forecast-audit"]').click()
    page.wait_for_selector("#recent-week-forecast-audit:visible")
    assert page.locator("#results").is_visible()
    page.locator('.section-nav a[href="#overview"]').click()
    page.wait_for_selector("#overview:visible")


def shared_number_input(docs):
    # On a newer branch, continue to cover the original, shared-number schema.
    status = json.loads((docs / "data/status.json").read_text(encoding="utf-8"))
    for key in ("box_strategy", "expanding_straight", "adaptive_straight", "straight_ranks"):
        status.pop(key, None)
    for key in ("box_research", "additional_research", "adaptive_research", "rank_research"):
        (status.get("auto_learning") or {}).pop(key, None)
    (status.get("operational_health") or {}).pop("issuance", None)
    return status


def check(status_file, screenshots=None):
    docs = Path("docs").resolve()
    data = json.loads(Path(status_file).read_text(encoding="utf-8"))
    legacy = shared_number_input(docs)
    research = data["adaptive_straight"]
    expected = research["next"]["numbers"]

    def local_only(route):
        url = urlsplit(route.request.url)
        name = url.path.lstrip("/") or "index.html"
        path = (docs / name).resolve()
        if url.netloc != "numbers4.test" or not path.is_relative_to(docs):
            return route.abort()
        if name == "data/status.json":
            return route.fulfill(json=served)
        if not path.is_file():
            return route.abort()
        mime = ("text/javascript" if path.suffix in {".js", ".mjs"}
                else mimetypes.guess_type(name)[0])
        return route.fulfill(body=path.read_bytes(), content_type=mime or "application/octet-stream")

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        for width in (360, 1280, 320, 768):
            served = data
            errors = []
            page = browser.new_page(viewport={"width": width, "height": 900}, locale="ja-JP", timezone_id="Asia/Tokyo")
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.route("**/*", local_only)
            page.goto("https://numbers4.test/")
            page.wait_for_selector("#dashboard-content:not([hidden]), #error:not([hidden])")
            assert page.locator("#error").is_hidden(), page.locator("#error").text_content()
            def check_view(name):
                page.wait_for_selector("#"+name+":visible")
                assert page.locator("[data-view]:visible").count() == 1
                assert page.locator(".section-nav [aria-current=page]").get_attribute("href") == "#"+name
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (width, name)
                if screenshots and width in (360, 1280):
                    screenshots.mkdir(exist_ok=True, parents=True)
                    page.screenshot(path=screenshots / f"{name}-{width}.png", full_page=name=="overview")

            check_view("overview")
            health = data["operational_health"]
            preflight = health["issuance"]["preflight"]
            target = research["next"]["target_round"]
            held = (preflight["latest_observed_round"] or 0) >= target or data["source_status"] == "conflict"
            if held:
                assert page.locator("#latest-candidate-numbers .ticket").count() == 0
                assert page.locator("#candidate-source").is_hidden()
                assert page.locator("#expanding-pick").text_content() == "表示保留"
                assert page.locator("#evolution-next").text_content() == "表示保留"
                assert "確認待ち" in page.locator("#online-next-candidate").text_content()
            panel = page.locator("#issuance-checks")
            assert panel.is_visible() and not panel.evaluate("el=>el.open")
            panel.locator("summary").click()
            assert page.locator("#checks-feed").is_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            feed = health["official_ingestion"]
            if feed["matched_rows"] is not None:
                counts = "／".join(str(feed[k]) for k in ("bank_rows", "rakuten_rows", "matched_rows"))
                assert page.locator("#checks-counts").inner_text() == counts + "件"
            if "mizuhobank" in feed["denied_publishers"] and feed["state"] == "access_denied":
                assert "みずほ銀行" in page.locator("#checks-feed").inner_text()
            if preflight["required_round"] is None:
                assert page.locator("#checks-previous").inner_text() == "対象回未確定"
            else:
                assert f"{preflight['required_round']:,}" in page.locator("#checks-previous").inner_text()
            if screenshots and width in (360, 1280):
                panel.screenshot(path=screenshots / f"issuance-{width}.png")
            panel.locator("summary").click()
            check_week(page, data)
            if data["latest_research_forecast"] and not page.locator("#candidate-source").is_hidden():
                assert page.locator(".straight-pick strong").inner_text() == data["latest_research_forecast"]["number"]
            assert page.locator("#issue-empty").is_visible() == (data["published_forecast"] is None)
            assert "未発行" in page.locator(".research-flag").inner_text()
            for view in ("results", "returns", "operations"):
                page.locator(f'.section-nav a[href="#{view}"]').click()
                check_view(view)
            page.locator("#predictive-auto-learning summary").click()
            assert page.locator("#auto-learning-status").is_visible()
            page.go_back()
            page.wait_for_selector("#returns:visible")
            page.locator('.section-nav a[href="#overview"]').click()
            page.wait_for_selector("#overview:visible")
            page.locator("#adaptive-panel summary").click()
            rows = page.locator("#adaptive-rows tr")
            assert rows.count() == 7
            if held:
                assert page.locator("#adaptive-number").inner_text() == "表示保留"
            else:
                assert expected["adaptive"] in page.locator("#adaptive-number").inner_text()
                assert expected["guarded"] in page.locator("#adaptive-number").inner_text()
            for period in ("all", "early", "late"):
                cohort = research[period]
                if cohort is None:
                    continue
                page.locator("#adaptive-period").select_option(period)
                assert f"{cohort['evaluated_draws']:,}" in page.locator("#adaptive-range").inner_text()
                assert rows.nth(5).locator("td").first.inner_text() == str(cohort["models"]["adaptive"]["straight_hits"])+"回"
            panel = page.locator("#adaptive-panel")
            assert panel.evaluate("e => e.scrollWidth <= e.clientWidth + 1")
            rank = data["straight_ranks"]
            page.locator("#rank-panel summary").click()
            if held:
                assert page.locator("#rank-pick").inner_text() == "表示保留"
            else:
                assert rank["next"]["number"] in page.locator("#rank-pick").inner_text()
            methods = page.locator("#rank-rows tr")
            assert methods.count() == 10
            consensus = rank["consensus"]
            if held:
                assert page.locator("#consensus-pick").is_hidden()
                assert page.locator("#rank-challenger").is_hidden()
            else:
                assert consensus["next"]["number"] in page.locator("#consensus-number").inner_text()
                assert str(consensus["next"]["overlap"]) in page.locator("#consensus-reason").inner_text()
            tracked = rank["tracking"]["periods"]
            assert page.locator("#rank-model").input_value() == "selector"
            assert page.locator("#rank-trend polyline").count() == 1
            assert page.locator("#rank-trend").is_visible()
            assert page.locator("#rank-cutoffs tr").count() == 5
            for key in tracked["all"]["models"]:
                page.locator("#rank-model").select_option(key)
                expected_mean = tracked["last100"]["models"][key]["mean_rank"]
                assert f"{expected_mean:,.2f}位" in page.locator("#rank-moving").inner_text()
                best = rank["tracking"]["profiles"][key]["best"]
                assert tracked[best]["first_date"] in page.locator("#rank-best").inner_text()
                assert page.locator("#rank-cutoffs tr").last.locator("td").first.inner_text() == (
                    f"{tracked['all']['models'][key]['hits']['100']:,}回")
            page.locator("#rank-model").select_option("consensus")
            expected_mean = consensus["periods"]["last100"]["mean_rank"]
            assert f"{expected_mean:,.2f}位" in page.locator("#rank-moving").inner_text()
            assert page.locator("#rank-trend polyline").count() == 1
            if screenshots and width in (360, 1280):
                page.locator("#rank-panel").screenshot(path=screenshots / f"ranking-{width}.png")
            for period in ("all", "early", "late", "last100", "last250", "last500", "trained", "b2"):
                cohort = tracked[period]
                if cohort is None:
                    continue
                page.locator("#rank-period").select_option(period)
                assert f"{cohort['evaluated_draws']:,}" in page.locator("#rank-range").inner_text()
                for k in ("1", "5", "10", "50", "100"):
                    page.locator("#rank-k").select_option(k)
                    result = consensus["periods"][period]
                    count = result["hits"][k]
                    diff = result["paired"]["selector"]["changed"]
                    assert f"{diff:,}回" in page.locator("#consensus-paired").inner_text()
                    assert page.locator("#rank-cutoffs tr").nth(("1", "5", "10", "50", "100").index(k)).locator("td").first.inner_text()==f"{count:,}回"
                    old = cohort["models"]["challenger"]["hits"][k]
                    assert methods.nth(8).locator("td").nth(1).inner_text() == f"{old:,}回"
                    cells = methods.last.locator("td")
                    assert cells.nth(1).inner_text() == f"{count:,}回"
                    assert cells.nth(2).inner_text() == f"{count*100/cohort['evaluated_draws']:.4f}%"
            assert page.locator("#rank-panel").evaluate("e => e.scrollWidth <= e.clientWidth + 1")
            with page.expect_response("**/data/status.json"):
                page.locator("#refresh").click()
            page.wait_for_selector('#dashboard-content[aria-busy="false"]')
            assert page.locator("#rank-model").input_value() == "consensus"
            assert page.locator("#rank-period").input_value() == "b2"
            print("Verified five cutoffs, moving ranks and block profiles for ten methods at", width, "px")
            assert page.locator("#rank-k").input_value() == "100"
            assert page.locator("#rank-panel[open]").is_visible()
            assert page.locator("#issued-numbers .ticket").count() == len((data["published_forecast"] or {}).get("numbers", []))
            page.goto("https://numbers4.test/#historical-straight-finance")
            page.wait_for_selector("#historical-straight-finance[open]:visible")
            page.reload()
            page.wait_for_selector("#historical-straight-finance[open]:visible")
            assert page.locator("#returns").is_visible()
            print("Verified four dashboard views, history, deep links and refresh at", width, "px")
            print("Verified 10000-way ranking filters at", width, "px")
            # Exercise the same assets against the checked-in public file, with
            # no ranking or issuance additions. The live ledgers are never edited.
            served = legacy
            page.goto("https://numbers4.test/index.html")
            page.wait_for_selector("#overview:visible")
            assert page.locator("#comparisons").is_hidden()
            assert page.locator("#rank-link").is_hidden()
            assert page.locator("#issued-numbers .ticket").count() == len((legacy.get("published_forecast") or {}).get("numbers", []))
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if screenshots and width in (360, 1280):
                page.screenshot(path=screenshots / f"shared-number-{width}.png", full_page=True)
            check_week(page, legacy)
            if legacy.get("latest_research_forecast"):
                # Simulate a reference feed arriving before candidate generation.
                served = deepcopy(legacy)
                served["latest_unverified_draw"] = {
                    "round": legacy["latest_research_forecast"]["target_round"],
                    "winning_number": "0012",
                    "draw_date": legacy["generated_at_jst"][:10],
                    "source": "rakuten_lottery_publication_only",
                    "status": "publisher_only_not_officially_verified",
                }
                if not legacy.get("latest_consistent_draw") or (
                        legacy["latest_consistent_draw"]["round"] < served["latest_unverified_draw"]["round"]):
                    with page.expect_response("**/data/status.json"):
                        page.locator("#refresh").click()
                    page.wait_for_selector('#dashboard-content[aria-busy="false"]')
                    assert page.locator("#latest-candidate-numbers .ticket").count() == 0
                    assert "対象回の結果" in page.locator("#latest-candidate-numbers").inner_text()
                    assert page.locator("#draw-number").text_content() == "0012"
            print("Verified weekly lookup, shared-number view and refresh safety at", width, "px")
            assert not errors, errors
            print("Verified adaptive STRAIGHT comparison and issuance separation at", width, "px")
            page.close()
        browser.close()


if __name__ == "__main__":
    check(sys.argv[1], Path(sys.argv[2]) if len(sys.argv) > 2 else None)
