"""F03 in the built site: the first tab click is ignored. Real Chromium and the real API."""

import json
from collections.abc import Iterator
from typing import Any

import pytest

from tests.test_site_accessibility import SIZES, SMALLEST, check
from tests.test_site_navigation import (  # the fixtures start the built site
    DESKTOP,
    MOBILE,
    ORIGIN,
    SITE,
    browser,  # noqa: F401
    link,
    menu,
    site,  # noqa: F401
    sync_api,
)
from tests.test_site_tracker import (
    EVENTS,
    Visit,
    api,  # noqa: F401
    assert_complete,
)

TURN_ON = """if (location.origin === "http://127.0.0.1:5174")
  window.__veridaneBehavior = {version: 1, first_tab_click: "ignore"};"""


@pytest.fixture
def visit(site: None, api: Any, browser: Any) -> Iterator[Any]:  # noqa: F811
    opened: list[Visit] = []

    def start(on: bool = True, size: tuple[int, int] = DESKTOP, **options: Any) -> Visit:
        v = Visit(api, options.pop("chromium", browser), size, **options)
        opened.append(v)
        if on:
            v.context.add_init_script(TURN_ON)
        return v

    yield start
    for item in opened:
        item.context.close()


@pytest.fixture
def ordinary(browser: Any) -> Iterator[Any]:  # noqa: F811
    """The same Chromium, but without the mark that a program controls it."""
    chromium = browser.browser_type.launch(
        args=["--disable-blink-features=AutomationControlled"]
    )
    yield chromium
    chromium.close()


def shows(v: Visit, caption: str) -> None:
    v.settle()
    assert v.page.locator("caption").inner_text() == caption


def of_type(v: Visit, kind: str) -> list[dict[str, Any]]:
    return [event for event in v.events() if event["type"] == kind]


def test_off_first_click_works(visit: Any) -> None:
    v = visit(on=False)
    v.go("/financials")
    v.tab("Cash flow").click()
    shows(v, "Cash flow, annual")
    v.finish()
    (click,), (response,) = of_type(v, "click"), of_type(v, "ui_response")
    assert response["data"]["cause_event_id"] == click["id"]


@pytest.mark.parametrize("size", SIZES.values(), ids=SIZES)
def test_on_first_click_is_recorded_but_ignored_and_second_works(visit: Any, size: Any) -> None:
    v = visit(size=size)
    v.go("/financials")
    before = v.page.inner_text("main")
    v.tab("Cash flow").click()
    shows(v, "Income statement, annual")
    assert v.page.inner_text("main") == before
    v.tab("Cash flow").click()
    shows(v, "Cash flow, annual")
    report = v.finish()
    events = v.events()
    assert_complete(events)
    first, second = of_type(v, "click")
    assert first["element"] == second["element"] == "fin.tab.cash_flow"
    assert first["data"]["enabled"] is True and first["data"]["target_kind"] == "tab"
    (response,) = of_type(v, "ui_response")
    assert response["data"]["cause_event_id"] == second["id"]
    assert response["data"]["response_kind"] == "content_change"
    (change,) = of_type(v, "tab_change")
    assert change["data"] == {"from_tab": "income_statement", "to_tab": "cash_flow"}
    assert first["seq"] < second["seq"] < change["seq"] < response["seq"]
    assert (report["refused"], report["dropped"], report["unconfirmed"]) == ({}, 0, 0)


def test_only_one_click_is_ignored_whichever_tab_comes_next(visit: Any) -> None:
    v = visit()
    v.go("/financials")
    for name, caption in (
        ("Balance sheet", "Income statement"),
        ("Cash flow", "Cash flow"),
        ("Income statement", "Income statement"),
        ("Balance sheet", "Balance sheet"),
    ):
        v.tab(name).click()
        shows(v, f"{caption}, annual")
    v.finish()
    clicks, responses = of_type(v, "click"), of_type(v, "ui_response")
    assert [r["data"]["cause_event_id"] for r in responses] == [c["id"] for c in clicks[1:]]


@pytest.mark.parametrize("pause", [0, 300, 1500])
def test_waiting_makes_no_difference(visit: Any, pause: int) -> None:
    v = visit()
    v.go("/financials")
    v.page.wait_for_timeout(pause)
    v.tab("Balance sheet").click()
    shows(v, "Income statement, annual")
    v.page.wait_for_timeout(pause)
    v.tab("Balance sheet").click()
    shows(v, "Balance sheet, annual")


def test_double_click_ignores_only_the_first_half(visit: Any) -> None:
    v = visit()
    v.go("/financials")
    v.tab("Cash flow").dblclick()
    shows(v, "Cash flow, annual")
    v.finish()
    first, second = of_type(v, "click")
    (response,) = of_type(v, "ui_response")
    assert response["data"]["cause_event_id"] == second["id"] != first["id"]


def test_other_controls_do_not_use_it_up_and_are_not_affected(visit: Any) -> None:
    v = visit()
    v.go("/financials")
    v.tab("Income statement").click()  # already chosen
    v.period("Quarterly").click()
    shows(v, "Income statement, quarterly")
    v.page.locator(".table-scroll").click()
    v.tab("Cash flow").click()
    shows(v, "Income statement, quarterly")
    v.tab("Cash flow").click()
    shows(v, "Cash flow, quarterly")


def test_arrow_keys_work_and_do_not_use_it_up(visit: Any) -> None:
    v = visit()
    v.go("/financials")
    v.tab("Income statement").focus()
    v.page.keyboard.press("ArrowRight")
    shows(v, "Balance sheet, annual")
    v.tab("Cash flow").click()
    shows(v, "Balance sheet, annual")
    v.page.keyboard.press("Enter")  # a second click, on the tab that now has focus
    shows(v, "Cash flow, annual")


def test_scripted_click_works_and_does_not_use_it_up(visit: Any) -> None:
    v = visit()
    v.go("/financials")
    v.page.evaluate("document.querySelector('#tab-balance_sheet').click()")
    shows(v, "Balance sheet, annual")
    v.tab("Cash flow").click()
    shows(v, "Balance sheet, annual")


def test_moving_between_pages_does_not_set_it_again(visit: Any) -> None:
    v = visit()
    v.go("/financials")
    v.tab("Cash flow").click()
    shows(v, "Income statement, annual")
    link(v.page, "Home").click()
    v.page.wait_for_url(ORIGIN + "/home")
    link(v.page, "Financials").click()
    v.page.wait_for_url(ORIGIN + "/financials")
    v.tab("Cash flow").click()
    shows(v, "Cash flow, annual")


def test_it_waits_while_other_pages_are_visited(visit: Any) -> None:
    v = visit()
    v.go("/home")
    link(v.page, "Support").click()
    v.page.wait_for_url(ORIGIN + "/support")
    link(v.page, "Financials").click()
    v.page.wait_for_url(ORIGIN + "/financials")
    v.tab("Cash flow").click()
    shows(v, "Income statement, annual")


def test_reload_sets_it_again_every_time(visit: Any) -> None:
    v = visit()
    v.go("/financials")
    for _ in range(3):
        v.tab("Cash flow").click()
        shows(v, "Income statement, annual")
        v.tab("Cash flow").click()
        shows(v, "Cash flow, annual")
        v.page.reload()
        v.page.wait_for_selector("h1")
        v.settle()
    v.finish()
    assert_complete(v.events())
    assert len(of_type(v, "click")) == 6 and len(of_type(v, "ui_response")) == 3


def test_ten_visits_behave_the_same(visit: Any) -> None:
    results = set()
    for _ in range(10):
        v = visit()
        v.go("/financials")
        v.tab("Balance sheet").click()
        v.settle()
        v.tab("Balance sheet").click()
        v.finish()
        results.add(tuple((e["type"], e["element"]) for e in v.events()))
    assert len(results) == 1


# --- Never by accident ---


def test_ordinary_browser_ignores_the_request(visit: Any, ordinary: Any) -> None:
    v = visit(chromium=ordinary)
    v.go("/financials")
    assert v.page.evaluate("navigator.webdriver") is False
    assert v.page.evaluate("typeof __veridaneBehavior") == "undefined"
    v.tab("Cash flow").click()
    shows(v, "Cash flow, annual")


def test_addresses_and_storage_cannot_turn_it_on(visit: Any) -> None:
    v = visit(on=False)
    v.go("/home")
    v.page.evaluate(
        """() => {
          for (const store of [localStorage, sessionStorage]) {
            store.setItem("__veridaneBehavior", '{"version":1,"first_tab_click":"ignore"}');
          }
          document.cookie = "first_tab_click=ignore";
        }"""
    )
    v.go("/financials?first_tab_click=ignore&f03=1&__veridaneBehavior=1#first_tab_click=ignore")
    v.tab("Cash flow").click()
    shows(v, "Cash flow, annual")


def test_asking_after_the_page_started_does_nothing(visit: Any) -> None:
    v = visit(on=False)
    v.go("/financials")
    v.page.evaluate(TURN_ON)
    v.tab("Cash flow").click()
    shows(v, "Cash flow, annual")


def test_nothing_on_the_page_or_in_the_events_shows_it(visit: Any) -> None:
    v = visit()
    v.go("/financials")
    assert v.page.evaluate("typeof __veridaneBehavior") == "undefined"
    html = v.page.content()
    v.tab("Cash flow").click()
    v.settle()
    records = "".join(v.bodies) + v.stored() + " ".join(v.seen) + html
    v.finish()
    records += "".join(v.bodies)
    for word in ("behavior", "first_tab_click", "ignore", "friction", "f03"):
        assert word not in records.lower(), word


def test_events_have_the_same_form_on_and_off(visit: Any) -> None:
    forms = []
    for on in (True, False):
        v = visit(on=on)
        v.go("/financials")
        v.tab("Cash flow").click()
        v.finish()
        events = [e for body in v.bodies for e in json.loads(body)["events"]]
        (click,) = [e for e in events if e["event_type"] == "click"]
        steady = {k: v for k, v in click.items() if k not in (
            "event_id", "run_id", "session_id", "mono_ms", "occurred_at", "page_load_id",
            "sequence_number",
        )}  # fmt: skip
        forms.append(steady)
    assert forms[0] == forms[1]


# --- Independent of the tracker ---


def test_works_without_the_tracker(visit: Any) -> None:
    v = visit(token="")
    v.go("/financials")
    assert v.page.evaluate("typeof testControl") == "undefined"
    v.tab("Cash flow").click()
    shows(v, "Income statement, annual")
    v.tab("Cash flow").click()
    shows(v, "Cash flow, annual")
    assert v.bodies == [] and v.stored() == "[{},{}]"


def test_works_the_same_while_the_api_is_unreachable(visit: Any) -> None:
    v = visit()
    v.page.route(EVENTS, lambda route: route.abort())
    v.go("/financials")
    v.tab("Cash flow").click()
    shows(v, "Income statement, annual")
    v.tab("Cash flow").click()
    shows(v, "Cash flow, annual")


def test_source_of_each_never_mentions_the_other() -> None:
    switch = (SITE / "src" / "behavior" / "firstTabClick.ts").read_text(encoding="utf-8")
    assert "import" not in switch
    for word in ("random", "Date", "setTimeout", "performance", "torage", "location", "cookie"):
        assert word not in switch, word
    for path in (SITE / "src" / "tracker").iterdir():
        text = path.read_text(encoding="utf-8")
        for word in ("ehavior", "firstTabClick", "ignoresTabClick", "webdriver"):
            assert word not in text, (path.name, word)


# --- Accessibility and layout stay the same ---


@pytest.mark.parametrize("size", [*SIZES.values(), SMALLEST], ids=[*SIZES, "smallest"])
def test_no_accessibility_findings_before_and_after_the_ignored_click(
    visit: Any, size: Any
) -> None:
    v = visit(size=size)
    v.go("/financials")
    check(v.page)
    v.tab("Balance sheet").click()
    shows(v, "Income statement, annual")
    check(v.page)
    sync_api.expect(v.tab("Income statement")).to_have_attribute("aria-selected", "true")
    sync_api.expect(v.tab("Balance sheet")).to_have_attribute("aria-selected", "false")
    assert v.page.get_by_role("status").inner_text() == "Showing Income statement, annual"
    assert not v.page.evaluate("document.documentElement.scrollWidth > innerWidth")
    v.tab("Balance sheet").click()
    shows(v, "Balance sheet, annual")
    check(v.page)


# --- The confirmed goal meanings ---


def goals(v: Visit) -> list[tuple[str, str]]:
    return [(e["data"]["goal_type"], e["element"]) for e in of_type(v, "goal_visible")]


def bring_table_into_view(v: Visit) -> None:
    v.page.locator("tbody tr").nth(1).evaluate("e => e.scrollIntoView({block: 'center'})")
    v.page.wait_for_timeout(500)


def test_wide_screen_shows_several_periods_at_once(visit: Any) -> None:
    v = visit(on=False)
    v.go("/financials")
    v.period("Quarterly").click()
    v.settle()
    v.finish()
    assert goals(v) == [
        ("statement_opened", "fin.tab.income_statement"),
        ("periods_compared", "fin.tab.income_statement"),
        ("period_changed", "fin.period.quarterly"),
    ]


def test_phone_table_below_the_screen_is_not_yet_opened(visit: Any) -> None:
    v = visit(on=False, size=MOBILE)
    v.go("/financials")
    assert v.page.locator("tbody td").first.bounding_box()["y"] > MOBILE[1]
    v.page.wait_for_timeout(400)
    bring_table_into_view(v)
    v.finish()
    assert goals(v) == [("statement_opened", "fin.tab.income_statement")]
    order = [e["type"] for e in v.events()]
    assert order.index("scroll_sample") < order.index("goal_visible")


def test_changing_mode_alone_is_not_comparing(visit: Any) -> None:
    """On this screen only one period fits, in either mode."""
    v = visit(on=False, size=SMALLEST)
    v.go("/financials")
    bring_table_into_view(v)
    v.period("Quarterly").click()
    bring_table_into_view(v)
    v.period("Annual").click()
    bring_table_into_view(v)
    v.finish()
    names = [name for name, _ in goals(v)]
    assert names == ["statement_opened", "period_changed", "period_changed"]


def recorded_goals(v: Visit) -> list[str]:
    """Goals recorded so far, whether or not they have been sent yet."""
    queue = v.page.evaluate("JSON.parse(sessionStorage.getItem('veridane.tracker')).queue")
    sent = [e for body in v.bodies for e in json.loads(body)["events"]]
    events = {e["event_id"]: e for e in [*sent, *map(json.loads, queue)]}
    ordered = sorted(events.values(), key=lambda e: e["sequence_number"])
    return [e["event_properties"]["goal_type"] for e in ordered if e["event_type"] == "goal_visible"]


def test_two_quarters_that_fit_on_a_phone_are_comparing(visit: Any) -> None:
    v = visit(on=False, size=MOBILE)
    v.go("/financials")
    bring_table_into_view(v)
    assert recorded_goals(v) == ["statement_opened"]  # one year fits, not two
    v.page.evaluate("scrollTo(0, 0)")
    v.page.wait_for_timeout(500)
    v.period("Quarterly").click()
    v.page.wait_for_timeout(500)
    assert v.page.locator("tbody td").first.bounding_box()["y"] > MOBILE[1]
    assert recorded_goals(v) == ["statement_opened", "period_changed"]  # switching alone
    bring_table_into_view(v)
    assert recorded_goals(v)[-1] == "periods_compared"  # two quarters now on screen together
    for length in ("Annual", "Quarterly"):
        v.period(length).click()
        bring_table_into_view(v)
    v.finish()
    assert [name for name, _ in goals(v)] == [
        "statement_opened", "period_changed", "periods_compared", "period_changed",
        "period_changed",
    ]  # fmt: skip


def test_periods_seen_one_after_another_are_not_comparing(visit: Any) -> None:
    v = visit(on=False, size=MOBILE)
    v.go("/financials")
    bring_table_into_view(v)
    for part in (0.5, 1):
        v.page.locator(".table-scroll").evaluate("(e, p) => { e.scrollLeft = e.scrollWidth * p }", part)
        v.page.wait_for_timeout(500)
    v.finish()
    assert "periods_compared" not in [name for name, _ in goals(v)]


def test_widening_the_screen_can_bring_periods_together(visit: Any) -> None:
    v = visit(on=False, size=MOBILE)
    v.go("/financials")
    bring_table_into_view(v)
    v.page.set_viewport_size({"width": 1440, "height": 900})
    bring_table_into_view(v)
    v.finish()
    assert goals(v).count(("periods_compared", "fin.tab.income_statement")) == 1


def test_covered_table_is_not_visible(visit: Any) -> None:
    v = visit(on=False)
    v.go("/home")
    v.page.evaluate(
        """() => { const cover = document.createElement("div"); cover.className = "menu-button";
          const s = cover.style; s.display = "block"; s.position = "fixed"; s.inset = "400px 0 0 0";
          s.zIndex = "9"; document.body.append(cover); }"""
    )
    v.page.evaluate("document.querySelector('[data-track-id=\"nav.financials\"]').focus()")
    v.page.keyboard.press("Enter")
    v.page.wait_for_url(ORIGIN + "/financials")
    v.finish()
    assert goals(v) == []


def test_ignored_click_reaches_no_goal(visit: Any) -> None:
    v = visit()
    v.go("/financials")
    v.tab("Cash flow").click()
    v.settle()
    v.finish()
    assert ("statement_opened", "fin.tab.cash_flow") not in goals(v)


def test_menu_still_works_on_a_phone(visit: Any) -> None:
    v = visit(size=MOBILE)
    v.go("/home")
    menu(v.page).click()
    link(v.page, "Financials").click()
    v.page.wait_for_url(ORIGIN + "/financials")
    sync_api.expect(v.page.locator("h1")).to_be_focused()


def test_arriving_from_home_invents_no_response(visit: Any) -> None:
    """Regression: the table appears before the tracker knows the page has changed."""
    v = visit()
    v.go("/home")
    link(v.page, "Financials").click()
    v.page.wait_for_url(ORIGIN + "/financials")
    v.settle()
    v.tab("Cash flow").click()
    shows(v, "Income statement, annual")
    v.tab("Cash flow").click()
    shows(v, "Cash flow, annual")
    v.finish()
    events = v.events()
    assert_complete(events)
    clicks = {e["id"]: e for e in of_type(v, "click")}
    assert [c["element"] for c in clicks.values()] == ["nav.financials", *["fin.tab.cash_flow"] * 2]
    responses = of_type(v, "ui_response")
    assert [(r["page"], r["element"]) for r in responses] == [
        ("financials", "nav.financials"),
        ("financials", "fin.tab.cash_flow"),
    ]
    nav, tab = list(clicks.values())[0], list(clicks.values())[2]
    assert [r["data"]["cause_event_id"] for r in responses] == [nav["id"], tab["id"]]
    assert all(e["page"] == "financials" for e in events if e["element"] != "nav.financials"
               and e["type"] != "session_start" and e["seq"] > nav["seq"])


# --- A tab that is hidden, then shown again ---

HIDE = """(start) => {
  window.hiddenNow = start;
  Object.defineProperty(document, "visibilityState", {get: () => hiddenNow ? "hidden" : "visible"});
}"""


def set_hidden(v: Visit, hidden: bool) -> None:
    v.page.evaluate(
        "h => { window.hiddenNow = h; document.dispatchEvent(new Event('visibilitychange')) }",
        hidden,
    )
    v.page.wait_for_timeout(300)


def test_goals_drawn_while_hidden_are_sent_when_shown(visit: Any) -> None:
    v = visit(on=False)
    v.context.add_init_script(f"({HIDE})(true)")  # hidden from the very start
    v.go("/financials")
    v.page.wait_for_timeout(400)
    assert recorded_goals(v) == []  # drawn, but nobody could see it
    set_hidden(v, False)
    assert recorded_goals(v) == ["statement_opened", "periods_compared"]
    for _ in range(3):
        set_hidden(v, True)
        set_hidden(v, False)
    v.finish()
    assert [name for name, _ in goals(v)] == ["statement_opened", "periods_compared"]
    assert v.types().count("page_hidden") == 3


def test_tab_changed_while_hidden_reaches_its_goal_once_shown(visit: Any) -> None:
    v = visit(on=False)
    v.go("/financials")
    v.page.evaluate(HIDE, False)
    set_hidden(v, True)
    v.tab("Income statement").focus()  # arrow keys: no click, so no response is expected
    v.page.keyboard.press("ArrowRight")
    v.page.wait_for_timeout(400)
    assert recorded_goals(v) == ["statement_opened", "periods_compared"]
    set_hidden(v, False)
    set_hidden(v, True)
    set_hidden(v, False)
    v.finish()
    assert goals(v) == [
        ("statement_opened", "fin.tab.income_statement"),
        ("periods_compared", "fin.tab.income_statement"),
        ("statement_opened", "fin.tab.balance_sheet"),
        ("periods_compared", "fin.tab.balance_sheet"),
    ]


def test_showing_the_tab_again_never_repeats_a_goal(visit: Any) -> None:
    v = visit(on=False, size=MOBILE)
    v.go("/financials")
    v.page.evaluate(HIDE, False)
    v.period("Quarterly").click()
    bring_table_into_view(v)
    before = recorded_goals(v)
    assert before.count("periods_compared") == 1
    for _ in range(3):
        set_hidden(v, True)
        set_hidden(v, False)
    v.page.set_viewport_size({"width": 1440, "height": 900})
    set_hidden(v, True)
    set_hidden(v, False)
    assert recorded_goals(v) == before
