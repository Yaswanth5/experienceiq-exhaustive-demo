"""Automatic accessibility scans with axe-core, in the Chromium the other tests use.

A scan finds only some problems. It does not replace checks by a person.
"""

import json
import time
from collections.abc import Iterator
from functools import cache
from typing import Any

import pytest

from tests.test_site_navigation import (  # the fixtures start the built site
    DESKTOP,
    MOBILE,
    ORIGIN,
    PAGES,
    SITE,
    browser,  # noqa: F401
    go,
    menu,
    open_page,
    site,  # noqa: F401
    sync_api,
)

AXE = SITE / "node_modules" / "axe-core" / "axe.min.js"
PATHS = [path for path, _ in PAGES]
SIZES = {"desktop": DESKTOP, "mobile": MOBILE}
SMALLEST = (320, 640)  # the same width as 400% zoom on a 1280-pixel screen

RUN = """async () => {
  const pick = (list) => list.flatMap((rule) => rule.nodes.map((node) => ({
    impact: rule.impact, rule: rule.id, element: node.target.join(" "), help: rule.help,
  })));
  const done = await axe.run(document, {resultTypes: ["violations", "incomplete", "passes"]});
  return {
    version: axe.version,
    violations: pick(done.violations),
    unsure: pick(done.incomplete),
    passes: done.passes.length,
  };
}"""


@cache
def axe_source() -> str:
    return AXE.read_text(encoding="utf-8")


def scan(page: Any) -> dict[str, Any]:
    page.evaluate(axe_source())  # works without weakening the site's security rules
    return page.evaluate(RUN)


def check(page: Any) -> None:
    result = scan(page)
    assert result["passes"] > 10, "axe checked almost nothing"
    assert result["violations"] == [], json.dumps(result["violations"], indent=1)
    assert result["unsure"] == [], json.dumps(result["unsure"], indent=1)


@pytest.fixture(params=SIZES.values(), ids=SIZES)
def page(request: pytest.FixtureRequest, browser: Any) -> Iterator[Any]:  # noqa: F811
    yield from open_page(browser, request.param)


@pytest.fixture
def mobile(browser: Any) -> Iterator[Any]:  # noqa: F811
    yield from open_page(browser, MOBILE)


@pytest.fixture
def smallest(browser: Any) -> Iterator[Any]:  # noqa: F811
    yield from open_page(browser, SMALLEST)


def test_axe_is_the_approved_version(mobile: Any) -> None:
    wanted = json.loads((SITE / "package.json").read_text(encoding="utf-8"))
    assert wanted["devDependencies"]["axe-core"] == "4.14.1"
    assert "axe-core" not in wanted["dependencies"]
    go(mobile, "/home")
    assert scan(mobile)["version"] == "4.14.1"


@pytest.mark.parametrize("path", [*PATHS, "/nothing"])
def test_page_has_no_findings(page: Any, path: str) -> None:
    go(page, path)
    check(page)


@pytest.mark.parametrize("path", PATHS)
def test_open_mobile_menu_has_no_findings(mobile: Any, path: str) -> None:
    go(mobile, path)
    menu(mobile).click()
    check(mobile)


def test_open_answers_have_no_findings(page: Any) -> None:
    go(page, "/support")
    for summary in page.locator("summary").all():
        summary.click()
    assert page.locator("details[open]").count() == page.locator("details").count() == 4
    check(page)


@pytest.mark.parametrize(
    ("breakage", "rule"),
    [
        ("document.querySelector('h1').style.color = '#e8e4da'", "color-contrast"),
        ("document.querySelector('main').append(document.createElement('button'))", "button-name"),
        ("document.documentElement.removeAttribute('lang')", "html-has-lang"),
        (
            "document.querySelector('.table-scroll').removeAttribute('tabindex')",
            "scrollable-region-focusable",
        ),
    ],
)
def test_scan_notices_a_planted_problem(mobile: Any, breakage: str, rule: str) -> None:
    go(mobile, "/financials")
    mobile.evaluate("() => { " + breakage + " }")
    assert rule in {found["rule"] for found in scan(mobile)["violations"]}


# --- Checks that axe does not make ---


@pytest.mark.parametrize("path", PATHS)
def test_headings_never_skip_a_level(page: Any, path: str) -> None:
    go(page, path)
    levels = page.evaluate("[...document.querySelectorAll('h1,h2,h3,h4')].map(h => +h.tagName[1])")
    assert levels[0] == 1 and levels.count(1) == 1
    assert all(b - a <= 1 for a, b in zip(levels, levels[1:], strict=False)), levels


@pytest.mark.parametrize("path", PATHS)
def test_page_fits_the_smallest_screen(smallest: Any, path: str) -> None:
    go(smallest, path)
    assert not smallest.evaluate("document.documentElement.scrollWidth > innerWidth")


def test_table_scrolls_by_keyboard_inside_its_own_box(smallest: Any) -> None:
    go(smallest, "/financials")
    box = smallest.get_by_role("region", name="Income statement")
    box.focus()
    smallest.keyboard.press("ArrowRight")
    deadline = time.monotonic() + 5  # wait_for_function is blocked by the site's security rules
    while box.evaluate("e => e.scrollLeft") == 0:
        assert time.monotonic() < deadline, "table did not scroll"
        smallest.wait_for_timeout(50)


def test_controls_are_on_and_figures_are_shown(page: Any) -> None:
    go(page, "/financials")
    controls = page.locator(".choices button")
    assert controls.count() == 5
    assert all(control.is_enabled() for control in controls.all())
    table = page.get_by_role("table", name="Income statement, annual")
    assert table.get_by_role("columnheader").count() == 4
    assert table.get_by_role("rowheader").count() == 9
    assert all(any(c.isdigit() for c in cell) for cell in page.locator("td").all_text_contents())


@pytest.mark.parametrize("path", PATHS)
def test_pages_collect_nothing_and_link_only_inside_the_site(page: Any, path: str) -> None:
    go(page, path)
    # Demo V2: Home has one search form (one search box and its button); nothing else collects input.
    # What is typed never leaves the page: see test_site_demo_v2.py.
    expected = 2 if path == "/home" else 0
    assert page.locator("form, input, textarea, select, [contenteditable]").count() == expected
    if path == "/home":
        assert page.locator('form[role="search"] input[type="search"]:not([name])').count() == 1
    links = page.evaluate("[...document.links].map(a => a.href)")
    assert links and all(link.startswith(ORIGIN + "/") for link in links)


def test_support_links_move_focus_to_their_section(page: Any) -> None:
    go(page, "/support")
    contents = page.get_by_role("navigation", name="On this page")
    for title in ("Getting started", "Common questions", "Glossary", "Contact"):
        contents.get_by_role("link", name=title).click()
        # The link has the same text, so make sure it is the heading that has focus.
        sync_api.expect(page.get_by_role("heading", level=2, name=title)).to_be_focused()


def test_page_links_lead_to_the_right_place(page: Any) -> None:
    for start, name, end in (
        ("/home", "View financial statements", "Financials"),
        ("/home", "help guide and glossary", "Support"),
        ("/financials", "help guide and glossary", "Support"),
    ):
        go(page, start)
        page.get_by_role("main").get_by_role("link", name=name).click()
        page.get_by_role("heading", level=1, name=end).wait_for()
