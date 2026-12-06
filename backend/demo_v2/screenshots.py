"""Real screenshots of the local site (release 1.0 and release 1.1) and the review dashboard, for the report.

    python -m backend.demo_v2.screenshots

Each picture is taken from the running local build with headless Chromium. Release 1.1 pictures use
the same automation-only switch the simulation uses, with only the four approved changes. Slow and
failed statement loads are produced with browser routes, exactly as in the browser tests. Writes PNG
files to demo/v2/final/screenshots/ and a manifest saying how each was made.
"""

import json
import subprocess
import sys
import threading
from typing import Any

from backend.demo_v2 import dashboard
from backend.demo_v2.pipeline import SITE_DIR, VITE, _port_free, _stop, _wait_for, build_site
from backend.demo_v2.plan import DEMO_DIR

OUT = DEMO_DIR / "final" / "screenshots"
SITE = "http://127.0.0.1:5174"
PORT = 8767
BOARD = f"http://127.0.0.1:{PORT}"
DESKTOP = {"width": 1280, "height": 800}
MOBILE = {"width": 390, "height": 844}
APPROVED = ["loading_feedback", "keep_selection", "name_search", "notice_in_flow"]


def switch(release: str, stressors: list[str] | None = None) -> str:
    given = {"version": 2, "release": release, "stressors": stressors or [], "improvements": APPROVED if release == "1.1" else []}
    return f"window.__veridaneDemo = {json.dumps(given)};"


def shots(browser: Any) -> list[dict[str, str]]:
    made: list[dict[str, str]] = []

    def context(size: dict[str, int], script: str | None = None, mobile: bool = False) -> Any:
        ctx = browser.new_context(viewport=size, is_mobile=mobile, has_touch=mobile, device_scale_factor=1)
        if script:
            ctx.add_init_script(script)
        return ctx

    def save(page: Any, name: str, about: str, full: bool = False) -> None:
        page.wait_for_timeout(250)
        page.screenshot(path=str(OUT / f"{name}.png"), full_page=full)
        made.append({"file": f"{name}.png", "about": about})

    def search(page: Any, words: str) -> None:
        page.get_by_role("searchbox", name="Company name or ticker").fill(words)
        page.get_by_role("button", name="Search").click()
        page.wait_for_timeout(400)

    # Release 1.0, as every ordinary visitor gets it.
    ctx = context(DESKTOP)
    page = ctx.new_page()
    page.goto(f"{SITE}/home")
    save(page, "site_10_home", "Release 1.0 home page, desktop.")
    search(page, "Zorvalune Works")
    save(page, "site_10_search_name", "Release 1.0: a search by company name finds nothing (planted problem P4).")
    page.goto(f"{SITE}/financials")
    page.get_by_role("tablist", name="Statement").wait_for()
    save(page, "site_10_financials", "Release 1.0 financials page with the statements loaded.", full=True)
    page.goto(f"{SITE}/support")
    save(page, "site_10_support", "Release 1.0 support page (help guide and glossary).")
    ctx.close()

    ctx = context(MOBILE, switch("1.0", ["mobile_notice"]), mobile=True)
    page = ctx.new_page()
    page.goto(f"{SITE}/home")
    page.wait_for_timeout(500)
    save(page, "site_10_mobile_notice", "Release 1.0 on a phone with the planted notice (P5): its clear layer lies over the main button.")
    ctx.close()

    # Release 1.1 with the four approved changes.
    ctx = context(MOBILE, switch("1.1", ["mobile_notice"]), mobile=True)
    page = ctx.new_page()
    page.goto(f"{SITE}/home")
    page.get_by_role("button", name="Dismiss the figures notice").wait_for()
    save(page, "site_11_t4_notice_in_flow", "Release 1.1, T4: the notice sits in the page flow with a Dismiss button; the main button is free.")
    ctx.close()

    ctx = context(DESKTOP, switch("1.1"))
    page = ctx.new_page()
    page.goto(f"{SITE}/home")
    search(page, "Zorvalune Works Ltd.")
    save(page, "site_11_t3_search_name", "Release 1.1, T3: the same kind of name search now finds the company.")
    search(page, "works")
    save(page, "site_11_t3_no_match", "Release 1.1, T3: a word from the middle of the name still finds nothing (no broad matching).")
    page.goto(f"{SITE}/financials")
    page.get_by_role("tab", name="Balance sheet").click()
    page.get_by_role("group", name="Period").get_by_role("button", name="Quarterly").click()
    page.get_by_role("navigation", name="Primary").get_by_role("link", name="Support").click()
    page.wait_for_url(f"{SITE}/support")
    page.get_by_role("navigation", name="Primary").get_by_role("link", name="Financials").click()
    page.get_by_role("tablist", name="Statement").wait_for()
    page.get_by_role("tablist", name="Statement").scroll_into_view_if_needed()
    save(page, "site_11_t2_kept_choices", "Release 1.1, T2: after a visit to Support, Balance sheet and Quarterly are still chosen.")
    ctx.close()

    ctx = context(DESKTOP, switch("1.1"))
    held: list[Any] = []
    ctx.route("**/data/zvq7.json", lambda route: held.append(route))
    page = ctx.new_page()
    page.goto(f"{SITE}/financials")
    page.get_by_role("status").filter(has_text="Loading statements").wait_for()
    page.get_by_role("status").scroll_into_view_if_needed()
    save(page, "site_11_t1_loading", "Release 1.1, T1: a loading notice appears when the statements take longer than 300 ms (request held by a browser route).")
    for route in held:
        route.abort()
    ctx.close()

    ctx = context(DESKTOP, switch("1.1"))
    failures = [503]
    ctx.route("**/data/zvq7.json", lambda route: route.fulfill(status=failures.pop(), body="") if failures else route.continue_())
    page = ctx.new_page()
    page.goto(f"{SITE}/financials")
    page.get_by_role("button", name="Try again").wait_for()
    page.get_by_role("button", name="Try again").scroll_into_view_if_needed()
    save(page, "site_11_t1_retry", "Release 1.1, T1: after a failed load (a 503 served by a browser route) the page offers Try again.")
    ctx.close()

    # The review dashboard.
    ctx = context(DESKTOP)
    page = ctx.new_page()
    for path, name, about in [("/", "board_overview", "Dashboard overview: lifecycle and data-source badges."),
                              ("/recommendations", "board_recommendations", "Dashboard: ranked recommendations with hypothesis, evidence and decision."),
                              ("/review", "board_review_log", "Dashboard: the hash-chained decision log, verified."),
                              ("/improvements", "board_improvements", "Dashboard: the four prepared changes approved by the reviewer."),
                              ("/comparison", "board_comparison", "Dashboard: release 1.0 against release 1.1, visit by visit."),
                              ("/evaluation", "board_evaluation", "Dashboard: offline evaluation and limitations.")]:  # fmt: skip
        page.goto(BOARD + path)
        save(page, name, about)
    ctx.close()
    return made


def main() -> int:
    from playwright.sync_api import sync_playwright

    for port in (5174, PORT):
        if not _port_free(port):
            print(f"port {port} is busy")
            return 1
    OUT.mkdir(parents=True, exist_ok=True)
    build_site()
    site = subprocess.Popen(["node", str(VITE), "preview"], cwd=SITE_DIR, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    server = dashboard.serve(PORT)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        _wait_for(f"{SITE}/home")
        with sync_playwright() as p:
            browser = p.chromium.launch()
            made = shots(browser)
            browser.close()
    finally:
        _stop(site)
        server.shutdown()
        server.server_close()
    (OUT / "manifest.json").write_bytes((json.dumps({"how": __doc__.strip().splitlines()[0], "shots": made}, indent=2) + "\n").encode())
    print(f"{len(made)} screenshots in {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
