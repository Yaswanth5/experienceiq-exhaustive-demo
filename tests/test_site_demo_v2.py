"""Demo V2 site features in real Chromium, with the real API and a temporary database."""

import json
from typing import Any

from tests.test_site_navigation import MOBILE, ORIGIN, link, sync_api
from tests.test_site_tracker import (  # noqa: F401  the fixtures start the API and the built site
    api,
    browser,
    site,
    visit,
)

SWITCH = """window.__veridaneDemo = %s;"""


def demo(v: Any, release: str = "1.0", stressors: tuple[str, ...] = (), improvements: tuple[str, ...] = ()) -> Any:
    given = {"version": 2, "release": release, "stressors": list(stressors), "improvements": list(improvements)}
    v.context.add_init_script(SWITCH % json.dumps(given))
    return v


def of(v: Any, kind: str) -> list[dict[str, Any]]:
    return [e for e in v.events() if e["type"] == kind]


def search(v: Any, words: str) -> None:
    box = v.page.get_by_role("searchbox", name="Company name or ticker")
    box.fill(words)
    v.page.get_by_role("button", name="Search").click()
    v.settle()


def test_search_sends_codes_and_lengths_never_words(visit: Any) -> None:
    v = visit()
    v.go("/home")
    search(v, "Zorvalune Works")
    sync_api.expect(v.page.get_by_text("No companies found.")).to_be_visible()
    search(v, "ZVQ7")
    v.page.locator('[data-track-id="home.search.result"]').click()
    v.page.wait_for_url(ORIGIN + "/financials")
    v.finish()
    submits = [e["data"] for e in of(v, "search_submit")]
    assert submits == [{"query_token": "q_002", "query_length": 15}, {"query_token": "q_001", "query_length": 4}]
    assert [e["data"]["result_count"] for e in of(v, "search_result")] == [0, 1]
    assert [e["data"] for e in of(v, "result_open")] == [{"rank": 1, "company_id": "ZVQ7"}]
    clicks = {e["id"]: e["element"] for e in of(v, "click")}
    responses = [(clicks[e["data"]["cause_event_id"]], e["data"]["response_kind"]) for e in of(v, "ui_response")]
    assert responses == [("home.search.submit", "content_change"), ("home.search.submit", "content_change"),
                         ("home.search.result", "navigation")]  # fmt: skip
    sent = "".join(v.bodies).lower()
    assert "zorvalune" not in sent and "works" not in sent


def test_name_search_works_only_with_its_fix(visit: Any) -> None:
    v = demo(visit(), "1.1", improvements=("name_search",))
    v.go("/home")
    search(v, "Zorvalune Works")
    sync_api.expect(v.page.locator('[data-track-id="home.search.result"]')).to_be_visible()
    v.finish()
    assert [e["data"]["result_count"] for e in of(v, "search_result")] == [1]


def test_main_button_is_tracked_with_its_navigation(visit: Any) -> None:
    v = visit()
    v.go("/home")
    v.page.get_by_role("link", name="View financial statements").click()
    v.page.wait_for_url(ORIGIN + "/financials")
    v.finish()
    [click] = [e for e in of(v, "click") if e["element"] == "home.cta.financials"]
    assert [e["data"]["response_kind"] for e in of(v, "ui_response") if e["data"]["cause_event_id"] == click["id"]] == ["navigation"]


def test_download_failure_is_silent_in_release_1_0_and_recorded(visit: Any) -> None:
    v = visit()
    failures = [503]  # the first export fails, the next one goes through

    def export(route: Any) -> None:
        if failures:
            route.fulfill(status=failures.pop(), body="")
        else:
            route.continue_()

    v.context.route("**/data/zvq7-statements.csv", export)
    v.go("/financials")
    v.page.get_by_role("tablist", name="Statement").wait_for()
    button = v.page.get_by_role("button", name="Download statements (CSV)")
    button.click()
    v.page.wait_for_timeout(600)
    assert v.page.get_by_text("Download started").count() == 0  # nothing tells the visitor
    with v.page.expect_download():
        button.click()
    sync_api.expect(v.page.get_by_text("Download started")).to_be_visible()
    v.finish()
    assert [e["data"]["result"] for e in of(v, "download_result")] == ["failure", "success"]
    assert of(v, "download_result")[0]["data"]["error_code"] == "request_failed"
    exports = [(e["data"]["route_id"], e["data"]["status"]) for e in of(v, "request_end") if e["data"]["route_id"] == "export.get"]
    assert exports == [("export.get", 503), ("export.get", 200)]
    assert len(of(v, "download_attempt")) == 2


def _choose_then_visit_support(v: Any) -> None:
    v.go("/financials")
    v.tab("Balance sheet").click()
    v.period("Quarterly").click()
    v.settle()
    link(v.page, "Support").click()
    v.page.wait_for_url(ORIGIN + "/support")
    v.settle()
    link(v.page, "Financials").click()
    v.page.wait_for_url(ORIGIN + "/financials")
    v.page.get_by_role("tablist", name="Statement").wait_for()
    v.settle()


def test_choices_lost_after_visiting_support_are_recorded(visit: Any) -> None:
    v = visit()
    _choose_then_visit_support(v)
    assert v.page.get_by_role("tab", selected=True).inner_text() == "Income statement"
    v.finish()
    assert [e["data"] for e in of(v, "state_loss")] == [{"state_kind": "filters", "before_count": 2, "after_count": 0}]


def test_keep_selection_fix_keeps_choices_and_records_no_loss(visit: Any) -> None:
    v = demo(visit(), "1.1", improvements=("keep_selection",))
    _choose_then_visit_support(v)
    assert v.page.get_by_role("tab", selected=True).inner_text() == "Balance sheet"
    v.finish()
    assert of(v, "state_loss") == []


def _hold_statements(v: Any) -> list[Any]:
    held: list[Any] = []
    v.context.route("**/data/zvq7.json", lambda route: held.append(route))
    return held


def test_a_request_the_visitor_did_not_wait_for_ends_with_status_0(visit: Any) -> None:
    v = visit()
    held = _hold_statements(v)
    v.go("/financials")
    v.page.wait_for_timeout(300)
    assert held and v.page.get_by_text("Loading statements").count() == 0  # release 1.0: no feedback
    v.finish("left")
    types = v.types()
    assert types.index("request_end") < types.index("session_end")
    [request] = of(v, "request_end")
    assert request["data"]["status"] == 0 and request["data"]["duration_ms"] >= 300


def test_loading_feedback_shows_only_with_its_fix(visit: Any) -> None:
    v = demo(visit(), "1.1", improvements=("loading_feedback",))
    _hold_statements(v)
    v.go("/financials")
    notice = v.page.get_by_role("status").filter(has_text="Loading statements")
    sync_api.expect(notice).to_be_visible()
    assert notice.get_attribute("aria-busy") == "true"
    v.finish("left")


def _cta_centre(v: Any) -> tuple[float, float]:
    box = v.page.locator('[data-track-id="home.cta.financials"]').bounding_box()
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def test_notice_layer_catches_clicks_on_the_main_button(visit: Any) -> None:
    v = demo(visit(size=MOBILE), stressors=("mobile_notice",))
    v.go("/home")
    v.page.wait_for_timeout(500)
    v.page.mouse.click(*_cta_centre(v))
    v.page.wait_for_timeout(500)
    assert v.page.evaluate("location.pathname") == "/home"
    v.finish()
    assert [e["element"] for e in of(v, "click")] == ["notice.banner"]
    assert of(v, "ui_response") == []
    [cover] = of(v, "viewport_cover")
    assert cover["data"]["cover_id"] == "notice.banner" and cover["data"]["target_id"] == "home.cta.financials"
    assert cover["data"]["cover_ratio"] > 0.9


def test_notice_in_flow_fix_frees_the_button(visit: Any) -> None:
    v = demo(visit(size=MOBILE), "1.1", stressors=("mobile_notice",), improvements=("notice_in_flow",))
    v.go("/home")
    v.page.get_by_role("button", name="Dismiss").wait_for()
    v.page.mouse.click(*_cta_centre(v))
    v.page.wait_for_url(ORIGIN + "/financials")
    v.finish()
    assert of(v, "viewport_cover") == []
    assert [e["element"] for e in of(v, "click")] == ["home.cta.financials"]


def test_a_switch_of_the_wrong_shape_changes_nothing(visit: Any) -> None:
    v = visit(size=MOBILE)
    # Release 1.0 cannot carry fixes, so the whole switch is ignored, stressor included.
    v.context.add_init_script(SWITCH % json.dumps({"version": 2, "release": "1.0", "stressors": ["mobile_notice"],
                                                   "improvements": ["notice_in_flow"]}))  # fmt: skip
    v.go("/home")
    v.page.wait_for_timeout(400)
    assert v.page.locator('[data-track-id="notice.banner"]').count() == 0
    assert v.page.get_by_text("Figures updated").count() == 0
    v.finish()


# --- Release 1.1: the four approved changes (T1-T4) ---

SAW_LOADING = """new MutationObserver(() => {
  if (document.body && document.body.innerText.includes("Loading statements")) window.__sawLoading = true;
}).observe(document, {subtree: true, childList: true, characterData: true});"""


def test_t1_a_fast_load_never_flashes_the_loading_notice(visit: Any) -> None:
    v = demo(visit(), "1.1", improvements=("loading_feedback",))
    v.context.add_init_script(SAW_LOADING)
    v.go("/financials")
    v.page.get_by_role("tablist", name="Statement").wait_for()
    v.page.wait_for_timeout(400)
    assert v.page.evaluate("window.__sawLoading === true") is False
    v.finish()


def _fail_first_statements_request(v: Any) -> None:
    failures = [503]

    def statements(route: Any) -> None:
        if failures:
            route.fulfill(status=failures.pop(), body="")
        else:
            route.continue_()

    v.context.route("**/data/zvq7.json", statements)


def test_t1_a_failed_load_offers_a_retry_that_works(visit: Any) -> None:
    v = demo(visit(), "1.1", improvements=("loading_feedback",))
    _fail_first_statements_request(v)
    v.go("/financials")
    retry = v.page.get_by_role("button", name="Try again")
    sync_api.expect(retry).to_be_visible()
    assert v.page.get_by_role("alert").inner_text().startswith("The statements could not be loaded.")
    retry.click()
    v.page.get_by_role("tablist", name="Statement").wait_for()
    v.finish()
    assert [e["data"]["status"] for e in of(v, "request_end") if e["data"]["route_id"] == "financials.get"] == [503, 200]


def test_t1_release_1_0_keeps_its_reload_message_and_no_retry(visit: Any) -> None:
    v = visit()
    _fail_first_statements_request(v)
    v.go("/financials")
    sync_api.expect(v.page.get_by_role("alert")).to_contain_text("Reload the page to try again.")
    assert v.page.get_by_role("button", name="Try again").count() == 0
    v.finish()


def test_t2_a_fresh_visit_starts_from_the_defaults(visit: Any) -> None:
    v = demo(visit(), "1.1", improvements=("keep_selection",))
    _choose_then_visit_support(v)
    assert v.page.get_by_role("tab", selected=True).inner_text() == "Balance sheet"
    v.page.reload()  # a fresh page load is a fresh visit: page memory is empty
    v.page.get_by_role("tablist", name="Statement").wait_for()
    assert v.page.get_by_role("tab", selected=True).inner_text() == "Income statement"
    v.finish()


def test_t4_desktop_notice_in_flow_leaves_the_button_free_and_dismisses_by_keyboard(visit: Any) -> None:
    v = demo(visit(), "1.1", stressors=("mobile_notice",), improvements=("notice_in_flow",))
    v.go("/home")
    dismiss = v.page.get_by_role("button", name="Dismiss the figures notice")
    dismiss.focus()
    v.page.keyboard.press("Enter")
    sync_api.expect(v.page.get_by_text("Figures updated")).to_have_count(0)
    v.page.mouse.click(*_cta_centre(v))
    v.page.wait_for_url(ORIGIN + "/financials")
    v.finish()
    assert of(v, "viewport_cover") == []
