"""Metrics for one view of a run. Same input always gives the same output.

Three kinds of metric:
- Descriptive counts use every observed event. They are a lower bound when a counted
  session could be missing events.
- Follow-up shares count a starting event only if what follows it is fully observed.
- "Sessions with X" counts a session as "no" only if the whole session is fully observed.
  Otherwise the answer is unknown and the session is left out of the denominator.
"""

from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from statistics import median, quantiles

from backend.analysis.models import Distribution, Metric
from backend.analysis.reader import EventView, SessionData, fully_observed, observed_until_end, session_end
from backend.tracking.vocabulary import GOALS

SMALL_SAMPLE = 20  # dashboard_specification.md section 9.3


class _Builder:
    def __init__(self, sessions: Sequence[SessionData], no_event_ids: Sequence[str]) -> None:
        self.sessions = sessions
        self.no_event_ids = list(no_event_ids)
        self.incomplete_ids = {s.session_id for s in sessions if not fully_observed(s)}

    def events(self, *types: str) -> list[EventView]:
        return [e for s in self.sessions for e in s.events if e.type in types]

    def count(self, metric_id: str, category: str, definition: str, events: list[EventView],
              breakdown: Callable[[EventView], str] | None = None, *, direct: bool = False) -> Metric:  # fmt: skip
        sessions = {e.session_id for e in events}
        return Metric(
            metric_id=metric_id, category=category, definition=definition,  # type: ignore[arg-type]
            population="all observed events of the sessions in this view",
            status="observed" if events else "not_observed", count=len(events),
            breakdown=dict(sorted(Counter(breakdown(e) for e in events).items())) if breakdown else None,
            eligible_sessions=len(self.sessions), excluded_sessions={},
            lower_bound=bool(self.incomplete_ids), small_sample=len(sessions) < SMALL_SAMPLE,
            direct_symptom=direct, evidence_ids=[e.evidence_id for e in events],
        )  # fmt: skip

    def ratio(self, metric_id: str, category: str, definition: str, hits: list[EventView],
              base: list[EventView]) -> Metric:  # fmt: skip
        """A share of observed events, both sides observed (no absence is concluded)."""
        sessions = {e.session_id for e in base}
        return Metric(
            metric_id=metric_id, category=category, definition=definition,  # type: ignore[arg-type]
            population="observed events of the sessions in this view",
            status="observed" if base else "not_observed", count=len(hits),
            numerator=len(hits), denominator=len(base), value=_share(len(hits), len(base)),
            eligible_sessions=len(self.sessions), excluded_sessions={},
            lower_bound=False, small_sample=len(sessions) < SMALL_SAMPLE,
            evidence_ids=sorted({e.evidence_id for e in [*hits, *base]}),
        )  # fmt: skip

    def follow_up(self, metric_id: str, category: str, definition: str, starts: list[EventView],
                  followed: Callable[[SessionData, EventView], EventView | None],
                  until_ms: Callable[[EventView], float | None] = lambda e: None) -> Metric:  # fmt: skip
        """Share of starting events followed by something. A start without a follow-up
        counts only if the rest of its session is fully observed up to a recorded end."""
        by_id = {s.session_id: s for s in self.sessions}
        yes: list[EventView] = []
        no: list[EventView] = []
        skipped = 0
        for start in starts:
            s = by_id[start.session_id]
            after = followed(s, start)
            if after is not None:
                yes += [start, after]
            elif observed_until_end(s, start.seq, until_ms(start)):
                no.append(start)
            else:
                skipped += 1
        numerator = len(yes) // 2
        denominator = numerator + len(no)
        counted = {e.session_id for e in [*yes, *no]}
        status = "not_observed" if not starts else ("unknown" if denominator == 0 else "observed")
        return Metric(
            metric_id=metric_id, category=category, definition=definition,  # type: ignore[arg-type]
            population="starting events whose follow-up can be known", status=status,  # type: ignore[arg-type]
            count=len(starts), numerator=numerator, denominator=denominator,
            value=_share(numerator, denominator) if status == "observed" else None,
            eligible_sessions=len(counted),
            excluded_sessions={"follow_up_unknowable_events": skipped} if skipped else {},
            unknown_sessions=len({e.session_id for e in starts} - counted),
            lower_bound=False, small_sample=len(counted) < SMALL_SAMPLE,
            evidence_ids=sorted({e.evidence_id for e in [*yes, *no]}),
        )  # fmt: skip

    def sessions_with(self, metric_id: str, category: str, definition: str,
                      found: Callable[[SessionData], list[EventView]]) -> Metric:  # fmt: skip
        yes, no, evidence = 0, 0, []
        unknown = len(self.no_event_ids)
        for s in self.sessions:
            events = found(s)
            if events:
                yes += 1
                evidence += [e.evidence_id for e in events]
            elif fully_observed(s):
                no += 1
            else:
                unknown += 1
        denominator = yes + no
        return Metric(
            metric_id=metric_id, category=category, definition=definition,  # type: ignore[arg-type]
            population="sessions in this view; a session counts as 'no' only if fully observed",
            status="observed" if denominator else "unknown", count=yes, numerator=yes,
            denominator=denominator, value=_share(yes, denominator) if denominator else None,
            eligible_sessions=denominator,
            excluded_sessions={"not_fully_observed_or_no_events": unknown} if unknown else {},
            unknown_sessions=unknown, lower_bound=False, small_sample=denominator < SMALL_SAMPLE,
            evidence_ids=sorted(evidence),
        )  # fmt: skip

    def spread(self, metric_id: str, category: str, definition: str, events: list[EventView], name: str) -> Metric:
        values = [float(e.props[name]) for e in events if name in e.props]
        return Metric(
            metric_id=metric_id, category=category, definition=definition,  # type: ignore[arg-type]
            population="observed events of the sessions in this view",
            status="observed" if values else "not_observed", count=len(values),
            distribution=_distribution(values) if values else None,
            eligible_sessions=len(self.sessions), excluded_sessions={}, lower_bound=False,
            small_sample=len({e.session_id for e in events}) < SMALL_SAMPLE,
            evidence_ids=[e.evidence_id for e in events if name in e.props],
        )  # fmt: skip


def _share(part: int, whole: int) -> float | None:
    return round(part / whole, 6) if whole else None


def _distribution(values: list[float]) -> Distribution:
    ordered = sorted(values)
    if len(ordered) == 1:
        p25 = p75 = ordered[0]
    else:
        p25, _, p75 = quantiles(ordered, n=4, method="inclusive")
    return Distribution(n=len(ordered), median=round(median(ordered), 3), p25=round(p25, 3),
                        p75=round(p75, 3), minimum=ordered[0], maximum=ordered[-1])  # fmt: skip


def _p(e: EventView, *names: str) -> str:
    return ":".join(str(e.props.get(n)) for n in names)


def _next(s: SessionData, start: EventView, kind: str, stop: Iterable[str] = (), match: Callable[[EventView], bool] = lambda e: True) -> EventView | None:  # noqa: E501
    for e in s.events:
        if e.seq <= start.seq:
            continue
        if e.type == kind and match(e):
            return e
        if e.type in stop:
            return None
    return None


def _journey(s: SessionData) -> str:
    pages: list[str] = []
    for e in s.events:
        if e.type == "page_view" and (not pages or pages[-1] != e.page_id):
            pages.append(e.page_id)
    return ">".join(pages) or "(no page view)"


def build_metrics(sessions: Sequence[SessionData], no_event_ids: Sequence[str]) -> list[Metric]:
    b = _Builder(sessions, no_event_ids)
    clicks, responses = b.events("click"), b.events("ui_response")
    linked = {e.props.get("cause_event_id"): e for e in responses}
    views = b.events("page_view")
    results = b.events("search_result")
    submits = b.events("form_submit")
    requests = b.events("request_end")
    failed = [e for e in requests if int(e.props.get("status", 0)) == 0 or int(e.props.get("status", 0)) >= 400]
    downloads = b.events("download_result")

    complete = [s for s in sessions if fully_observed(s)]
    journeys = Counter(_journey(s) for s in complete)
    journey = Metric(
        metric_id="MET-NAV-JOURNEYS", category="navigation",
        definition="Each fully observed session's page order (repeats in a row collapsed), counted",
        population="fully observed sessions in this view", status="observed" if complete else "unknown",
        count=len(complete), breakdown=dict(sorted(journeys.items())),
        eligible_sessions=len(complete),
        excluded_sessions={"has_gaps_or_no_recorded_end": len(sessions) - len(complete)}
        if len(sessions) > len(complete) else {},
        unknown_sessions=len(sessions) - len(complete), lower_bound=False,
        small_sample=len(complete) < SMALL_SAMPLE,
        evidence_ids=sorted(e.evidence_id for s in complete for e in s.events if e.type == "page_view"),
    )  # fmt: skip

    goal_metrics = [
        b.sessions_with(f"MET-OUT-SESSIONS-WITH-GOAL-{goal.upper().replace('_', '-')}", "outcomes",
                        f"Sessions with a goal_visible of type {goal} / sessions whose answer is known. "
                        "Visible is not understood, and not proof the visitor's task succeeded.",
                        lambda s, g=goal: [e for e in s.events if e.type == "goal_visible"
                                           and e.props.get("goal_type") == g])  # fmt: skip
        for goal in sorted(GOALS)
    ]
    ends: Counter[str] = Counter()
    end_events = []
    for s in sessions:
        end = session_end(s)
        ends[str(end.props.get("reason")) if end else "unknown_no_recorded_end"] += 1
        if end:
            end_events.append(end)
    ends.update({"unknown_no_events": len(no_event_ids)} if no_event_ids else {})
    end_reasons = Metric(
        metric_id="MET-OUT-END-REASONS", category="outcomes",
        definition="Recorded session_end reasons. 'left' is how a visit ended, not why. "
                   "No recorded end means the outcome is unknown, not failed.",
        population="all sessions in this view, plus issued sessions that never stored an event",
        status="observed" if end_events else ("unknown" if ends else "not_observed"), count=len(end_events),
        breakdown=dict(sorted(ends.items())), eligible_sessions=len(sessions), excluded_sessions={},
        unknown_sessions=ends["unknown_no_recorded_end"] + ends["unknown_no_events"], lower_bound=False,
        small_sample=len(sessions) < SMALL_SAMPLE, evidence_ids=[e.evidence_id for e in end_events],
    )  # fmt: skip

    return [
        # Navigation
        b.count("MET-NAV-PAGE-VIEWS", "navigation", "page_view events, by page", views, lambda e: e.page_id),
        b.count("MET-NAV-TRANSITIONS", "navigation", "page_view events with a from_page, by from>to",
                [e for e in views if e.props.get("from_page")], lambda e: f"{e.props['from_page']}>{e.page_id}"),
        b.count("MET-NAV-ENTRY-PAGES", "navigation", "session_start events, by entry_page",
                b.events("session_start"), lambda e: _p(e, "entry_page")),
        journey,
        b.spread("MET-NAV-PAGE-LOAD-MS", "navigation", "page_view load_ms", views, "load_ms"),
        # Interaction
        b.count("MET-INT-CLICKS", "interaction", "click events, by target_kind", clicks, lambda e: _p(e, "target_kind")),
        b.ratio("MET-INT-DISABLED-CLICK-SHARE", "interaction", "clicks with enabled false / clicks",
                [e for e in clicks if e.props.get("enabled") is False], clicks),
        b.follow_up("MET-INT-CLICK-RESPONSE-RATE", "interaction",
                    "clicks with a linked ui_response (any kind, any delay) / clicks whose follow-up can be known",
                    clicks, lambda s, c: linked.get(c.event_id)),
        b.count("MET-INT-UI-RESPONSES", "interaction", "ui_response events, by response_kind", responses,
                lambda e: _p(e, "response_kind")),
        b.spread("MET-INT-RESPONSE-DELAY-MS", "interaction", "ui_response delay_ms", responses, "delay_ms"),
        b.count("MET-INT-TAB-CHANGES", "interaction", "tab_change events, by from>to", b.events("tab_change"),
                lambda e: f"{e.props.get('from_tab')}>{e.props.get('to_tab')}"),
        b.count("MET-INT-FILTER-CHANGES", "interaction", "filter_change events, by filter_id",
                b.events("filter_change"), lambda e: _p(e, "filter_id")),
        # Search: only approved tokens and lengths exist; there is no search text to expose.
        b.count("MET-SEARCH-SUBMITS", "search", "search_submit events, by query_token", b.events("search_submit"),
                lambda e: _p(e, "query_token")),
        b.spread("MET-SEARCH-QUERY-LENGTH", "search", "search_submit query_length", b.events("search_submit"),
                 "query_length"),
        b.count("MET-SEARCH-RESULTS", "search", "search_result events", results),
        b.ratio("MET-SEARCH-ZERO-RESULT-RATE", "search", "search_result events with result_count 0 / search_result events",
                [e for e in results if e.props.get("result_count") == 0], results),
        b.spread("MET-SEARCH-LATENCY-MS", "search", "search_result latency_ms", results, "latency_ms"),
        b.count("MET-SEARCH-RESULT-OPENS", "search", "result_open events", b.events("result_open")),
        b.follow_up("MET-SEARCH-RESULT-OPEN-RATE", "search",
                    "search results with at least one result followed by a result_open before the next search, "
                    "/ such results whose follow-up can be known",
                    [e for e in results if int(e.props.get("result_count", 0)) > 0],
                    lambda s, r: _next(s, r, "result_open", stop=("search_submit",))),
        # Forms
        b.count("MET-FORM-STARTS", "forms", "form_start events, by form_id", b.events("form_start"),
                lambda e: _p(e, "form_id")),
        b.count("MET-FORM-FIELD-ERRORS", "forms", "field_error events, by form_id:field_id:error_code",
                b.events("field_error"), lambda e: _p(e, "form_id", "field_id", "error_code")),
        b.count("MET-FORM-SUBMITS", "forms", "form_submit events, by form_id:result", submits,
                lambda e: _p(e, "form_id", "result")),
        b.ratio("MET-FORM-SUBMIT-SUCCESS-RATE", "forms", "form_submit with result success / form_submit",
                [e for e in submits if e.props.get("result") == "success"], submits),
        b.follow_up("MET-FORM-START-TO-SUBMIT-RATE", "forms",
                    "form_start followed by a form_submit of the same form / form_starts whose follow-up can be known",
                    b.events("form_start"),
                    lambda s, f: _next(s, f, "form_submit", match=lambda e: e.props.get("form_id") == f.props.get("form_id"))),
        # Technical
        b.count("MET-TECH-REQUESTS", "technical", "request_end events, by route_id:status", requests,
                lambda e: _p(e, "route_id", "status")),
        b.ratio("MET-TECH-REQUEST-FAILURE-RATE", "technical", "request_end with status 0 or >= 400 / request_end",
                failed, requests),
        b.spread("MET-TECH-REQUEST-DURATION-MS", "technical", "request_end duration_ms", requests, "duration_ms"),
        b.count("MET-TECH-CLIENT-ERRORS", "technical", "client_error events, by error_code:component",
                b.events("client_error"), lambda e: _p(e, "error_code", "component")),
        b.count("MET-TECH-LAYOUT-SHIFTS", "technical", "layout_shift events, by nearby_element",
                b.events("layout_shift"), lambda e: _p(e, "nearby_element")),
        b.spread("MET-TECH-LAYOUT-SHIFT-SCORE", "technical", "layout_shift score", b.events("layout_shift"), "score"),
        b.count("MET-TECH-VIEWPORT-COVERS", "technical", "viewport_cover events, by cover_id>target_id",
                b.events("viewport_cover"), lambda e: f"{e.props.get('cover_id')}>{e.props.get('target_id')}",
                direct=True),
        b.count("MET-TECH-STATE-LOSS", "technical", "state_loss events, by state_kind", b.events("state_loss"),
                lambda e: _p(e, "state_kind"), direct=True),
        # Outcomes
        *goal_metrics,
        end_reasons,
        b.count("MET-OUT-DOWNLOAD-ATTEMPTS", "outcomes", "download_attempt events, by file_kind",
                b.events("download_attempt"), lambda e: _p(e, "file_kind")),
        b.count("MET-OUT-DOWNLOAD-RESULTS", "outcomes", "download_result events, by result", downloads,
                lambda e: _p(e, "result")),
        b.ratio("MET-OUT-DOWNLOAD-SUCCESS-RATE", "outcomes", "download_result success / download_result",
                [e for e in downloads if e.props.get("result") == "success"], downloads),
        b.count("MET-OUT-HELP-OPENS", "outcomes", "help_open events, by source_page", b.events("help_open"),
                lambda e: _p(e, "source_page")),
    ]
