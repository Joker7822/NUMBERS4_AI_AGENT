"""CI-only Chrome check. Serve repository files and generated JSON in memory."""
import json
import mimetypes
from pathlib import Path
import sys
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright


def check(status_file):
    docs = Path("docs").resolve()
    data = json.loads(Path(status_file).read_text(encoding="utf-8"))
    research = data["adaptive_straight"]
    expected = research["next"]["numbers"]

    def local_only(route):
        url = urlsplit(route.request.url)
        name = url.path.lstrip("/") or "index.html"
        path = (docs / name).resolve()
        if url.netloc != "numbers4.test" or not path.is_relative_to(docs):
            return route.abort()
        if name == "data/status.json":
            return route.fulfill(json=data)
        if not path.is_file():
            return route.abort()
        mime = ("text/javascript" if path.suffix in {".js", ".mjs"}
                else mimetypes.guess_type(name)[0])
        return route.fulfill(body=path.read_bytes(), content_type=mime or "application/octet-stream")

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        for width in (360, 1280):
            errors = []
            page = browser.new_page(viewport={"width": width, "height": 900}, locale="ja-JP")
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.route("**/*", local_only)
            page.goto("https://numbers4.test/")
            page.wait_for_selector("#dashboard-content:not([hidden]), #error:not([hidden])")
            assert page.locator("#error").is_hidden(), page.locator("#error").text_content()
            page.locator("#adaptive-panel summary").click()
            rows = page.locator("#adaptive-rows tr")
            assert rows.count() == 7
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
            assert rank["next"]["number"] in page.locator("#rank-pick").inner_text()
            methods = page.locator("#rank-rows tr")
            assert methods.count() == 8
            for period in ("all", "early", "late", "b2"):
                cohort = rank["blocks"][0] if period == "b2" else rank[period]
                if cohort is None:
                    continue
                page.locator("#rank-period").select_option(period)
                assert f"{cohort['evaluated_draws']:,}" in page.locator("#rank-range").inner_text()
                for k in ("1", "5", "10", "50", "100"):
                    page.locator("#rank-k").select_option(k)
                    count = cohort["models"]["selector"]["hits"][k]
                    cells = methods.last.locator("td")
                    assert cells.nth(1).inner_text() == f"{count:,}回"
                    assert cells.nth(2).inner_text() == f"{count*100/cohort['evaluated_draws']:.3f}%"
            assert page.locator("#rank-panel").evaluate("e => e.scrollWidth <= e.clientWidth + 1")
            print("Verified 10000-way ranking filters at", width, "px")
            assert page.locator("#issued-numbers .ticket").count() == len((data["published_forecast"] or {}).get("numbers", []))
            assert not errors, errors
            print("Verified adaptive STRAIGHT comparison and issuance separation at", width, "px")
            page.close()
        browser.close()


if __name__ == "__main__":
    check(sys.argv[1])
