"""The built Veridane site in real Chromium: routes, menu, keyboard, and focus. No API."""

import os
import shutil
import socket
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest

from backend.config import PROJECT_ROOT

sync_api = pytest.importorskip("playwright.sync_api")

SITE = PROJECT_ROOT / "frontend" / "site"
VITE = SITE / "node_modules" / "vite" / "bin" / "vite.js"
ORIGIN = "http://127.0.0.1:5174"
DESKTOP, MOBILE = (1440, 900), (390, 844)
PAGES = [("/home", "Home"), ("/financials", "Financials"), ("/support", "Support")]


def port_is_open() -> bool:
    with socket.socket() as probe:
        return probe.connect_ex(("127.0.0.1", 5174)) == 0


@pytest.fixture(scope="module")
def site(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    node = shutil.which("node")
    if node is None or not VITE.is_file():
        pytest.skip("run npm ci in frontend/site first")
    if port_is_open():
        pytest.skip("port 5174 is in use")
    folder = tmp_path_factory.mktemp("site") / "dist"
    env = {n: v for n, v in os.environ.items() if not n.upper().startswith(("EIQ_", "ANTHROPIC_"))}
    vite = [node, str(VITE)]
    built = subprocess.run(
        [*vite, "build", "--outDir", str(folder)], cwd=SITE, env=env, capture_output=True
    )
    assert built.returncode == 0, built.stderr.decode(errors="replace")
    server = subprocess.Popen(
        [*vite, "preview", "--outDir", str(folder)],
        cwd=SITE,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        deadline = time.monotonic() + 20
        while not port_is_open():
            assert server.poll() is None and time.monotonic() < deadline, "site did not start"
            time.sleep(0.05)
        yield
    finally:
        server.terminate()
        server.wait(timeout=10)


@pytest.fixture(scope="module")
def browser(site: None) -> Iterator[Any]:
    with sync_api.sync_playwright() as playwright:
        chromium = playwright.chromium.launch()
        yield chromium
        chromium.close()


@pytest.fixture(params=[DESKTOP, MOBILE], ids=["desktop", "mobile"])
def size(request: pytest.FixtureRequest) -> tuple[int, int]:
    return request.param


def open_page(browser: Any, size: tuple[int, int]) -> Iterator[Any]:
    """Any script problem or visit to another address fails the test."""
    context = browser.new_context(viewport={"width": size[0], "height": size[1]})
    page = context.new_page()
    page.set_default_timeout(5000)
    problems: list[str] = []
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on("console", lambda m: m.type in ("error", "warning") and problems.append(m.text))
    page.on(
        "request",
        lambda r: r.url.startswith(ORIGIN + "/") or problems.append("other address: " + r.url),
    )
    yield page
    stored = page.evaluate("[localStorage.length, sessionStorage.length, document.cookie]")
    context.close()
    assert problems == []
    assert stored == [0, 0, ""]


@pytest.fixture
def page(browser: Any, size: tuple[int, int]) -> Iterator[Any]:
    yield from open_page(browser, size)


@pytest.fixture
def desktop(browser: Any) -> Iterator[Any]:
    yield from open_page(browser, DESKTOP)


@pytest.fixture
def mobile(browser: Any) -> Iterator[Any]:
    yield from open_page(browser, MOBILE)


def go(page: Any, path: str) -> None:
    page.goto(ORIGIN + path)
    page.wait_for_selector("h1")


def path_of(page: Any) -> str:
    return page.evaluate("location.pathname + location.search + location.hash")


def heading(page: Any) -> str:
    return page.inner_text("h1")


def current(page: Any) -> list[str]:
    return page.locator("[aria-current=page]").all_text_contents()


def focused(page: Any) -> str:
    return page.evaluate("document.activeElement.textContent.trim()")


def menu(page: Any) -> Any:
    return page.get_by_role("button", name="Menu")


def link(page: Any, label: str) -> Any:
    return page.get_by_role("navigation", name="Primary").get_by_role("link", name=label)


def arrive(page: Any, path: str, label: str) -> None:
    """Wait for the page itself: the address changes a moment before it is drawn."""
    page.wait_for_url(ORIGIN + path)
    sync_api.expect(page.locator("h1")).to_have_text(label)
    sync_api.expect(page.locator("h1")).to_be_focused()


def choose(page: Any, label: str) -> None:
    if menu(page).is_visible():
        menu(page).click()
    link(page, label).click()


def test_exact_origin_and_security_headers(desktop: Any) -> None:
    reply = desktop.goto(ORIGIN + "/home")
    assert desktop.evaluate("location.origin") == ORIGIN
    assert "unsafe" not in reply.headers["content-security-policy"]


def test_busy_port_stops_the_site_instead_of_moving_it(site: None) -> None:
    second = subprocess.run(
        [shutil.which("node"), str(VITE), "preview"], cwd=SITE, capture_output=True, timeout=30
    )
    assert second.returncode != 0


@pytest.mark.parametrize(("path", "label"), PAGES)
def test_direct_visit_and_reload(page: Any, path: str, label: str) -> None:
    for step in ("visit", "reload"):
        go(page, path) if step == "visit" else page.reload()
        page.wait_for_selector("h1")
        assert (path_of(page), heading(page)) == (path, label)
        assert current(page) == [label]
        assert page.title() == f"{label} | Veridane Markets (fictional)"
        assert not page.evaluate("document.documentElement.scrollWidth > innerWidth")


@pytest.mark.parametrize(
    ("start", "end"),
    [("/", "/home"), ("/home/", "/home"), ("/financials/", "/financials"), ("/?a=1", "/home")],
)
def test_redirects_to_an_exact_path(desktop: Any, start: str, end: str) -> None:
    desktop.goto(ORIGIN + start)
    desktop.wait_for_url(ORIGIN + end)
    assert path_of(desktop) == end


@pytest.mark.parametrize("path", ["/nothing", "/financials/AVL7", "/Home", "/search"])
def test_unknown_address(page: Any, path: str) -> None:
    go(page, path)
    assert (path_of(page), heading(page), current(page)) == (path, "Page not found", [])
    assert page.title() == "Page not found | Veridane Markets (fictional)"
    page.get_by_role("link", name="Go to Home").click()
    arrive(page, "/home", "Home")


def test_links_move_without_reloading_and_history_works(page: Any) -> None:
    go(page, "/home")
    page.evaluate("window.sameLoad = true")
    for path, label in (PAGES[1], PAGES[2], PAGES[0]):
        choose(page, label)
        arrive(page, path, label)
        assert current(page) == [label]
    page.go_back()
    arrive(page, "/support", "Support")
    assert current(page) == ["Support"]
    page.go_forward()
    arrive(page, "/home", "Home")
    assert current(page) == ["Home"]
    assert page.evaluate("window.sameLoad") is True


def test_desktop_shows_links_and_no_menu_button(desktop: Any) -> None:
    go(desktop, "/home")
    assert not menu(desktop).is_visible()
    assert all(link(desktop, label).is_visible() for _, label in PAGES)


def test_mobile_menu_opens_and_closes(mobile: Any) -> None:
    go(mobile, "/home")
    button = menu(mobile)
    for expanded in (False, True, False):
        assert button.get_attribute("aria-expanded") == str(expanded).lower()
        assert all(link(mobile, label).is_visible() is expanded for _, label in PAGES)
        button.click()


def test_mobile_menu_closes_after_choosing(mobile: Any) -> None:
    go(mobile, "/home")
    choose(mobile, "Financials")
    arrive(mobile, "/financials", "Financials")
    assert menu(mobile).get_attribute("aria-expanded") == "false"


def test_mobile_menu_closes_on_the_back_button(mobile: Any) -> None:
    go(mobile, "/home")
    choose(mobile, "Support")
    arrive(mobile, "/support", "Support")
    menu(mobile).click()
    mobile.go_back()
    mobile.wait_for_url(ORIGIN + "/home")
    sync_api.expect(menu(mobile)).to_have_attribute("aria-expanded", "false")


def test_choosing_the_current_page_keeps_focus_visible(mobile: Any) -> None:
    go(mobile, "/home")
    choose(mobile, "Home")
    assert (path_of(mobile), focused(mobile)) == ("/home", "Menu")
    assert menu(mobile).get_attribute("aria-expanded") == "false"


def test_mobile_menu_by_keyboard(mobile: Any) -> None:
    go(mobile, "/home")
    mobile.keyboard.press("Tab")
    mobile.keyboard.press("Tab")
    assert focused(mobile) == "Menu"
    mobile.keyboard.press("Enter")
    mobile.keyboard.press("Tab")
    assert focused(mobile) == "Home"
    mobile.keyboard.press("Escape")
    assert (focused(mobile), menu(mobile).get_attribute("aria-expanded")) == ("Menu", "false")
    mobile.keyboard.press("Space")
    for _ in range(2):
        mobile.keyboard.press("Tab")
    mobile.keyboard.press("Enter")
    arrive(mobile, "/financials", "Financials")


def test_closed_menu_links_cannot_get_focus(mobile: Any) -> None:
    go(mobile, "/home")
    seen = []
    for _ in range(4):
        mobile.keyboard.press("Tab")
        seen.append(focused(mobile))
    assert not {"Home", "Financials", "Support"} & set(seen)


def test_desktop_keyboard_order_and_visible_focus(desktop: Any) -> None:
    go(desktop, "/home")
    for label in ("Skip to main content", "Home", "Financials", "Support"):
        desktop.keyboard.press("Tab")
        assert focused(desktop) == label
        style, width = desktop.evaluate(
            "(() => { const s = getComputedStyle(document.activeElement);"
            " return [s.outlineStyle, parseFloat(s.outlineWidth)] })()"
        )
        assert style == "solid" and width >= 2


def test_skip_link_moves_focus_to_main(page: Any) -> None:
    go(page, "/financials")
    page.keyboard.press("Tab")
    assert page.get_by_role("link", name="Skip to main content").bounding_box()["y"] >= 0
    page.keyboard.press("Enter")
    assert page.evaluate("document.activeElement.id") == "main"
    assert heading(page) == "Financials"
    assert page.evaluate("location.pathname") == "/financials"


def test_landmarks_names_and_both_notices(page: Any) -> None:
    for path in ("/home", "/financials", "/support", "/nothing"):
        go(page, path)
        for role in ("banner", "main", "contentinfo", "complementary"):
            assert page.get_by_role(role).count() == 1, (path, role)
        assert page.get_by_role("navigation", name="Primary").count() == 1
        assert page.evaluate("document.documentElement.lang") == "en"
        text = page.inner_text("body")
        assert "Fictional data — simulation only" in text
        assert "Independent educational demonstration. Not affiliated with any real company or organisation. All companies, figures and visits are fictional." in text


def test_menu_survives_turning_the_phone(mobile: Any) -> None:
    go(mobile, "/home")
    menu(mobile).click()
    mobile.set_viewport_size({"width": 1024, "height": 768})
    assert not menu(mobile).is_visible()
    assert all(link(mobile, label).is_visible() for _, label in PAGES)


def test_site_sends_nothing_to_the_api(page: Any) -> None:
    for path, _ in PAGES:
        go(page, path)
    # open_page fails the test if any request left the site's own address.


def test_built_site_is_reachable_only_by_its_exact_address(site: None) -> None:
    with httpx.Client(trust_env=False) as client:
        assert client.get(ORIGIN + "/home").status_code == 200
        assert "access-control-allow-origin" not in client.get(ORIGIN + "/home").headers


# The only source files that may use each of these.
ONLY_IN = {
    "localStorage": set(),
    "document.cookie": set(),
    "indexedDB": set(),
    "console.": set(),
    "sendBeacon": set(),
    "XMLHttpRequest": set(),
    "dangerouslySetInnerHTML": set(),
    "sessionStorage": {"index.ts"},
    # Demo V2: the statements and the CSV export are fetched (fetchExport is the export helper).
    "fetch": {"index.ts", "sender.ts", "tracker.ts", "loadStatements.ts", "DownloadButton.tsx"},
    "eiq_rt_": {"handoff.ts"},
    "X-Run-Token": {"sender.ts"},
}


def test_risky_code_is_only_where_it_belongs() -> None:
    sources = [p for p in Path(SITE / "src").rglob("*") if p.suffix in (".ts", ".tsx")]
    assert sources
    for word, allowed in ONLY_IN.items():
        used = {p.name for p in sources if word in p.read_text(encoding="utf-8")}
        assert used <= allowed, word


def test_tracker_never_reads_what_a_visitor_types() -> None:
    for path in (SITE / "src" / "tracker").glob("*.ts"):
        text = path.read_text(encoding="utf-8")
        for word in (
            "keydown", "keyup", "keypress", '"input"', '"change"', ".value;", "textContent",
            "innerText", "innerHTML", "FormData", "location", "document.title", "friction",
            "F03",
        ):  # fmt: skip
            assert word not in text, (path.name, word)
