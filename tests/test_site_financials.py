"""The Financials controls and the figures they show, in real Chromium."""

from collections.abc import Iterator
from typing import Any

import pytest

from tests.test_site_accessibility import SIZES, SMALLEST, check
from tests.test_site_navigation import (  # the fixtures start the built site
    ORIGIN,
    browser,  # noqa: F401
    go,
    open_page,
    site,  # noqa: F401
    sync_api,
)

LABEL = "Synthetic data: invented for this demonstration. Not real market data."
TABS = ["Income statement", "Balance sheet", "Cash flow"]
PERIODS = ["Annual", "Quarterly"]
FLOW_YEARS = [f"Year to 31 Dec {y}" for y in (2025, 2024, 2023)]
FLOW_QUARTERS = [f"3 months to {d} 2025" for d in ("31 Dec", "30 Sep", "30 Jun", "31 Mar")]
# Typed by hand: statement, period, headings, number of rows, some rows.
VIEWS = [
    (TABS[0], "Annual", FLOW_YEARS, 9, {
        "Revenue": ["94,200", "86,700", "80,100"],
        "Net income": ["12,270", "11,056", "9,993"],
    }),
    (TABS[0], "Quarterly", FLOW_QUARTERS, 9, {
        "Revenue": ["26,250", "23,650", "22,900", "21,400"],
        "Net income": ["3,506", "3,078", "2,962", "2,724"],
    }),
    (TABS[1], "Annual", [f"At 31 Dec {y}" for y in (2025, 2024, 2023)], 12, {
        "Cash": ["28,502", "21,458", "13,809"],
        "Total assets": ["74,196", "64,151", "53,688"],
        "Total liabilities and equity": ["74,196", "64,151", "53,688"],
    }),
    (TABS[1], "Quarterly", [f"At {d} 2025" for d in ("31 Dec", "30 Sep", "30 Jun", "31 Mar")], 12, {
        "Cash": ["28,502", "27,841", "25,599", "24,974"],
    }),
    (TABS[2], "Annual", FLOW_YEARS, 14, {
        "Cash from operations": ["14,844", "13,549", "11,409"],
        "Closing cash": ["28,502", "21,458", "13,809"],
    }),
    (TABS[2], "Quarterly", FLOW_QUARTERS, 14, {
        "Cash from operations": ["3,361", "3,642", "3,225", "4,616"],
    }),
]  # fmt: skip
VIEW_IDS = [f"{v[0]} {v[1]}" for v in VIEWS]


@pytest.fixture(params=SIZES.values(), ids=SIZES)
def page(request: pytest.FixtureRequest, browser: Any) -> Iterator[Any]:  # noqa: F811
    for page in open_page(browser, request.param):
        go(page, "/financials")
        yield page


@pytest.fixture
def smallest(browser: Any) -> Iterator[Any]:  # noqa: F811
    for page in open_page(browser, SMALLEST):
        go(page, "/financials")
        yield page


def tab(page: Any, name: str) -> Any:
    return page.get_by_role("tab", name=name)


def period(page: Any, name: str) -> Any:
    return page.get_by_role("group", name="Period").get_by_role("button", name=name)


def choose(page: Any, statement: str, length: str) -> None:
    tab(page, statement).click()
    period(page, length).click()
    sync_api.expect(page.locator("caption")).to_have_text(f"{statement}, {length.lower()}")


def selected(page: Any) -> tuple[list[str], list[str]]:
    return (
        page.locator("[role=tab][aria-selected=true]").all_text_contents(),
        page.locator("[aria-pressed=true]").all_text_contents(),
    )


@pytest.mark.parametrize("view", VIEWS, ids=VIEW_IDS)
def test_view_shows_the_right_figures(page: Any, view: Any) -> None:
    statement, length, headings, row_count, rows = view
    choose(page, statement, length)
    assert selected(page) == ([statement], [length])
    table = page.get_by_role("table", name=f"{statement}, {length.lower()}")
    assert table.get_by_role("columnheader").all_text_contents() == ["Line", *headings]
    assert table.get_by_role("rowheader").count() == row_count
    assert table.get_by_role("cell").count() == row_count * len(headings)
    for name, figures in rows.items():
        line = table.get_by_role("row").filter(
            has=page.get_by_role("rowheader", name=name, exact=True)
        )
        assert line.get_by_role("cell").all_text_contents() == figures, name
    assert page.locator("td", has_text="—").count() == 0
    assert page.locator("td", has_text="undefined").count() == 0


@pytest.mark.parametrize("view", VIEWS, ids=VIEW_IDS)
def test_view_has_no_accessibility_findings(page: Any, view: Any) -> None:
    choose(page, view[0], view[1])
    check(page)
    assert not page.evaluate("document.documentElement.scrollWidth > innerWidth")


@pytest.mark.parametrize("view", VIEWS, ids=VIEW_IDS)
def test_view_fits_the_smallest_screen(smallest: Any, view: Any) -> None:
    choose(smallest, view[0], view[1])
    check(smallest)
    assert not smallest.evaluate("document.documentElement.scrollWidth > innerWidth")


def test_first_view_label_and_units(page: Any) -> None:
    assert selected(page) == (["Income statement"], ["Annual"])
    assert page.get_by_text(LABEL, exact=True).is_visible()
    table = page.get_by_role("table")
    assert page.locator("#" + table.get_attribute("aria-describedby")).inner_text() == (
        "Thousands of demo credits (an invented currency). Newest period first."
    )


def test_period_stays_when_the_statement_changes(page: Any) -> None:
    period(page, "Quarterly").click()
    for statement in TABS:
        tab(page, statement).click()
        assert selected(page) == ([statement], ["Quarterly"])
        assert page.locator("thead th").count() == 5
    period(page, "Annual").click()
    assert selected(page) == (["Cash flow"], ["Annual"])
    assert page.locator("thead th").count() == 4


def test_first_click_on_every_control_works(page: Any) -> None:
    for control, caption in (
        (tab(page, "Balance sheet"), "Balance sheet, annual"),
        (period(page, "Quarterly"), "Balance sheet, quarterly"),
        (tab(page, "Cash flow"), "Cash flow, quarterly"),
        (tab(page, "Income statement"), "Income statement, quarterly"),
        (period(page, "Annual"), "Income statement, annual"),
    ):
        control.click()
        assert page.locator("caption").inner_text() == caption


def test_choosing_the_same_thing_again_changes_nothing(page: Any) -> None:
    before = page.inner_text("main")
    tab(page, "Income statement").click()
    period(page, "Annual").click()
    assert page.inner_text("main") == before


def test_reload_shows_the_same_first_view(page: Any) -> None:
    before = page.inner_text("main")
    choose(page, "Cash flow", "Quarterly")
    page.reload()
    page.wait_for_selector("h1")
    assert page.inner_text("main") == before


def test_tabs_by_keyboard(page: Any) -> None:
    tab(page, "Income statement").focus()
    for key, name in (
        ("ArrowRight", "Balance sheet"),
        ("ArrowRight", "Cash flow"),
        ("ArrowRight", "Income statement"),
        ("ArrowLeft", "Cash flow"),
        ("Home", "Income statement"),
        ("End", "Cash flow"),
    ):
        page.keyboard.press(key)
        sync_api.expect(tab(page, name)).to_be_focused()
        assert selected(page)[0] == [name]
        assert page.locator("caption").inner_text() == f"{name}, annual"


def test_other_keys_and_shortcuts_do_not_change_the_tab(page: Any) -> None:
    tab(page, "Income statement").focus()
    for key in ("ArrowDown", "x", "Control+ArrowRight", "Shift+ArrowRight"):
        page.keyboard.press(key)
        assert selected(page)[0] == ["Income statement"]


def test_keyboard_reaches_tabs_periods_and_table_in_order(page: Any) -> None:
    tab(page, "Income statement").focus()
    page.keyboard.press("Tab")  # only the chosen tab is a stop, as the tab pattern requires
    sync_api.expect(period(page, "Annual")).to_be_focused()
    page.keyboard.press("Tab")
    sync_api.expect(period(page, "Quarterly")).to_be_focused()
    page.keyboard.press("Space")
    assert selected(page)[1] == ["Quarterly"]
    page.keyboard.press("Shift+Tab")
    page.keyboard.press("Enter")
    assert selected(page)[1] == ["Annual"]
    page.keyboard.press("Tab")
    page.keyboard.press("Tab")
    sync_api.expect(page.get_by_role("region", name="Income statement")).to_be_focused()


def test_tabs_and_panel_point_to_each_other(page: Any) -> None:
    for name in TABS:
        tab(page, name).click()
        panel = page.get_by_role("tabpanel", name=name)
        assert panel.count() == 1
        assert tab(page, name).get_attribute("aria-controls") == panel.get_attribute("id")


def test_change_is_announced(page: Any) -> None:
    choose(page, "Balance sheet", "Quarterly")
    assert page.get_by_role("status").inner_text() == "Showing Balance sheet, quarterly"


def test_line_names_stay_in_view_while_figures_slide(smallest: Any) -> None:
    choose(smallest, "Income statement", "Quarterly")
    box = smallest.get_by_role("region", name="Income statement")
    before = smallest.get_by_role("rowheader").first.bounding_box()["x"]
    box.evaluate("e => { e.scrollLeft = e.scrollWidth }")
    assert box.evaluate("e => e.scrollLeft") > 100
    assert abs(smallest.get_by_role("rowheader").first.bounding_box()["x"] - before) < 2
    last = smallest.get_by_role("cell").nth(3).bounding_box()
    assert last["x"] + last["width"] <= SMALLEST[0]


def test_controls_are_big_enough_to_touch(smallest: Any) -> None:
    for button in smallest.locator(".choices button").all():
        assert button.bounding_box()["height"] >= 44


def test_chosen_control_is_marked_in_high_contrast_mode(page: Any) -> None:
    page.emulate_media(forced_colors="active")
    width = "e => parseFloat(getComputedStyle(e).borderTopWidth)"
    assert tab(page, "Income statement").evaluate(width) > tab(page, "Cash flow").evaluate(width)


def test_home_shows_the_same_figures_and_label(page: Any) -> None:
    go(page, "/home")
    assert page.get_by_text(LABEL, exact=True).is_visible()
    text = page.inner_text("main")
    for part in ("Zorvalune Works (ZVQ7)", "94,200", "12,270", "28,502", "At 31 Dec 2025"):
        assert part in text
    page.get_by_role("link", name="View financial statements").click()
    page.wait_for_url(ORIGIN + "/financials")
    sync_api.expect(page.get_by_role("definition").filter(has_text="ZVQ7")).to_be_visible()


def test_support_leads_to_the_statements(page: Any) -> None:
    go(page, "/support")
    page.get_by_role("link", name="the statements of Zorvalune Works").click()
    page.wait_for_url(ORIGIN + "/financials")
    sync_api.expect(page.locator("h1")).to_have_text("Financials")
