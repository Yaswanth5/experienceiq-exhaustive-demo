"""Rules S01-S12 from component_architecture.md section 3.4, and per-session severity.

A rule that needs something to be absent reports "not_assessable" whenever the stored
data could be hiding that something. A not_assessable result is never counted as a hit.
Every reading the source text leaves open is listed in RULES as an assumption.
"""

from collections import Counter, defaultdict
from collections.abc import Callable, Sequence

from backend.analysis.models import Cluster, Hit, Rule, Scalar, SessionSeverity
from backend.analysis.reader import EventView, SessionData, observed_until_end, possible_loss, session_end

UNKNOWN = "unknown"
USEFUL_RESPONSES = frozenset({"content_change", "navigation"})
INTERACTIONS = frozenset({
    "click", "tab_change", "filter_change", "search_submit", "result_open",
    "form_start", "form_submit", "download_attempt",
})  # fmt: skip
WAIT_FIELDS = {"page_view": "load_ms", "ui_response": "delay_ms", "search_result": "latency_ms",
               "request_end": "duration_ms"}  # fmt: skip
DIRECT_SYMPTOM_RULES = frozenset({"S12"})

# Thresholds from the source table. "Within" includes the boundary; "over" does not.
S01_CLICKS, S01_WINDOW_MS = 3, 2000
S02_WINDOW_MS = 1500
S03_SEARCHES, S03_WINDOW_MS = 3, 60_000
S05_WINDOW_MS, S05_MAX_INTERACTIONS = 8000, 1  # "under 2"
S06_ROUND_TRIPS, S06_WINDOW_MS = 3, 180_000
S07_REPEATS = 2
S08_WAIT_MS, S08_EXIT_MS = 4000, 10_000
S09_CHANGES, S09_WINDOW_MS, S09_MIN_PX = 4, 5000, 300
S10_REPEATS = 2
S11_WINDOW_MS = 15_000

_WITHIN = "'Within N s' is taken to include N exactly; 'over N' to exclude it."

RULES: tuple[Rule, ...] = (
    Rule(rule_id="S01", name="Rage click", source_text="3+ clicks on one target in 2 s, with no useful page change",
         implementation="3+ clicks on the same non-empty element_id on the same page, last minus first <= 2000 ms, "
                        "and no content_change or navigation ui_response linked by cause_event_id to any of them.",
         assumptions=[_WITHIN,
                      "The source does not say that a page_view is a useful change; a page_view or new page load "
                      "alone is not counted, and a reload does not split a burst. The site sends a linked "
                      "navigation response when a click opens a page.",
                      "ui_response kinds message and other are not counted as useful.",
                      "Clicks without an element_id cannot be matched to one target and are skipped.",
                      "Overlapping bursts on one target merge into one result.",
                      "A linked useful response counts whatever its delay (the source sets no limit), so absence "
                      "is checked up to a recorded session end."],
         needs_absence="until_end", direct_symptom=False),
    Rule(rule_id="S02", name="Dead click", source_text="No visible response or request within 1.5 s",
         implementation="A click with no linked ui_response whose delay_ms <= 1500, and no request_end whose start "
                        "(mono_ms minus duration_ms) is between the click and 1500 ms after it.",
         assumptions=[_WITHIN,
                      "A request that starts in time may end later, so request_end is looked for up to the recorded "
                      "session end; without a recorded end the click is not assessable.",
                      "A session_end less than 1500 ms after the click cuts the window short: not assessable.",
                      "Disabled clicks are not exempt; enabled is reported in the detail."],
         needs_absence="until_end", direct_symptom=False),
    Rule(rule_id="S03", name="Repeated search", source_text="3+ edited searches in 60 s without opening a result",
         implementation="3+ search_submit events in total, last minus first <= 60000 ms, each after the first "
                        "differing from the previous one in query_token or query_length, and no result_open "
                        "between the first and last.",
         assumptions=[_WITHIN, "Two searches with the same token and length are not 'edited'."],
         needs_absence="bounded", direct_symptom=False),
    Rule(rule_id="S04", name="Zero results", source_text="Search returns 0 results",
         implementation="Each search_result with result_count 0.", assumptions=[],
         needs_absence="no", direct_symptom=False),
    Rule(rule_id="S05", name="Quick return", source_text="Returns within 8 s, with under 2 interactions",
         implementation="Consecutive page views A, B, A where the last comes from B, at most 8000 ms after B's "
                        "view, with fewer than 2 interactions recorded on B.",
         assumptions=[_WITHIN,
                      "The source does not define 'interactions'. Counted: click, tab_change, filter_change, "
                      "search_submit, result_open, form_start, form_submit, download_attempt. Scrolling is not "
                      "counted. Counting broadly can only make S05 rarer."],
         needs_absence="bounded", direct_symptom=False),
    Rule(rule_id="S06", name="Path loop",
         source_text="Moves back and forth between one page pair 3+ times in 3 min",
         implementation="Consecutive page views alternating between two pages for 3 complete round trips "
                        "(A, B, A, B, A, B, A), the six moves within 180000 ms.",
         assumptions=[_WITHIN, "The time is measured from the first move (arriving at B) to the last."],
         needs_absence="bounded", direct_symptom=False),
    Rule(rule_id="S07", name="Form error loop", source_text="Same field fails 2+ times",
         implementation="2+ field_error events with the same form_id and field_id in one session, any error_code.",
         assumptions=["The source sets no time limit, so none is applied."],
         needs_absence="no", direct_symptom=False),
    Rule(rule_id="S08", name="Long-wait exit", source_text="Session ends within 10 s after a wait over 4 s",
         implementation="A recorded session_end at most 10000 ms after an event reporting a wait over 4000 ms "
                        "(page_view load_ms, ui_response delay_ms, search_result latency_ms, request_end duration_ms).",
         assumptions=[_WITHIN, "The wait is timed at the event that reports it.",
                      "Any end reason counts; the reason is reported. It says how the visit ended, not why.",
                      "A long wait in a session without a recorded end is not assessable."],
         needs_absence="no", direct_symptom=False),
    Rule(rule_id="S09", name="Scroll thrash", source_text="4+ direction changes in 5 s, each over 300 px",
         implementation="Within one page load, consecutive scroll_samples moving the same way form a segment. A "
                        "direction change counts when the segments on both sides move over 300 px. 4+ counted "
                        "changes, first to fourth within 5000 ms.",
         assumptions=[_WITHIN,
                      "The source does not say whether 300 px is per sample or per movement. Samples are throttled "
                      "(at most 4 per second), so 300 px is applied to accumulated same-direction segments.",
                      "A change is timed at the first sample of the new segment.",
                      "Sampling can miss real thrashing; it cannot create it."],
         needs_absence="no", direct_symptom=False),
    Rule(rule_id="S10", name="Repeated failed action", source_text="Same action fails 2+ times",
         implementation="2+ failures of the same action in one session: form_submit failure (same form_id), "
                        "download_result failure (same page), or request_end failure (same route_id).",
         assumptions=["A request failure is status 0 or 400 and above.",
                      "Downloads have no file name in their result, so 'same' means the same page."],
         needs_absence="no", direct_symptom=False),
    Rule(rule_id="S11", name="Help escape", source_text="Opens help within 15 s after an error or dead click",
         implementation="help_open at most 15000 ms after an error (client_error, field_error, failed form_submit, "
                        "failed download_result, failed request_end) or an S02 hit.",
         assumptions=[_WITHIN, "The source does not list what counts as an error; the list above is used.",
                      "An S02 result that is not assessable cannot trigger S11."],
         needs_absence="no", direct_symptom=False),
    Rule(rule_id="S12", name="Lost work", source_text="Choices disappear after navigation or sign-in",
         implementation="A state_loss event with after_count lower than before_count.",
         assumptions=["'After navigation or sign-in' cannot be checked: no event records a sign-in. It is not "
                      "required.", "state_loss directly shows the symptom; see the without_direct_symptoms view."],
         needs_absence="no", direct_symptom=True),
)  # fmt: skip


def _hit(rule: str, s: SessionData, events: Sequence[EventView], *, status: str = "hit",
         page: EventView | None = None, pages: list[str] | None = None,
         detail: dict[str, Scalar] | None = None, reason: str | None = None) -> Hit:  # fmt: skip
    anchor = page or events[-1]
    ordered = sorted(events, key=lambda e: e.seq)
    return Hit(
        rule_id=rule, status=status, session_id=s.session_id,  # type: ignore[arg-type]
        page_id="multiple" if pages else anchor.page_id, pages=pages, component=UNKNOWN,
        element_ids=sorted({e.element_id for e in ordered if e.element_id and e.type == "click"}),
        detail=detail or {}, reason=reason, evidence_ids=[e.evidence_id for e in ordered],
    )  # fmt: skip


def _of(s: SessionData, *types: str) -> list[EventView]:
    return [e for e in s.events if e.type in types]


def _groups(items: list[EventView], ok: Callable[[list[EventView]], bool], size: int) -> list[list[EventView]]:
    """Merge every qualifying run of `size` consecutive items into maximal overlapping groups."""
    groups: list[list[EventView]] = []
    for i in range(len(items) - size + 1):
        window = items[i : i + size]
        if not ok(window):
            continue
        if groups and groups[-1][-1].seq >= window[0].seq:
            groups[-1].extend(e for e in window if e.seq > groups[-1][-1].seq)
        else:
            groups.append(list(window))
    return groups


def _within(limit_ms: float) -> Callable[[list[EventView]], bool]:
    return lambda w: w[-1].mono_ms - w[0].mono_ms <= limit_ms


def s01(s: SessionData, all_events: Sequence[EventView]) -> list[Hit]:
    hits = []
    by_target: dict[tuple[str, str], list[EventView]] = defaultdict(list)
    for e in _of(s, "click"):
        if e.element_id:
            by_target[(e.page_id, e.element_id)].append(e)
    useful = {e.props.get("cause_event_id") for e in all_events
              if e.type == "ui_response" and e.props.get("response_kind") in USEFUL_RESPONSES}  # fmt: skip
    for clicks in by_target.values():
        for group in _groups(clicks, _within(S01_WINDOW_MS), S01_CLICKS):
            if any(c.event_id in useful for c in group):
                continue
            detail: dict[str, Scalar] = {"clicks": len(group)}
            if observed_until_end(s, group[0].seq):
                hits.append(_hit("S01", s, group, detail=detail))
            else:
                hits.append(_hit("S01", s, group, status="not_assessable", detail=detail,
                                 reason="a linked response could be missing (gap or no recorded end)"))  # fmt: skip
    return hits


def s02(s: SessionData, all_events: Sequence[EventView]) -> list[Hit]:
    hits = []
    responded = {e.props.get("cause_event_id") for e in all_events
                 if e.type == "ui_response" and float(e.props.get("delay_ms", 1e12)) <= S02_WINDOW_MS}  # fmt: skip
    request_starts = [e.mono_ms - float(e.props.get("duration_ms", 0)) for e in all_events if e.type == "request_end"]
    for click in _of(s, "click"):
        if click.event_id in responded:
            continue
        if any(click.mono_ms <= start <= click.mono_ms + S02_WINDOW_MS for start in request_starts):
            continue
        detail: dict[str, Scalar] = {"enabled": bool(click.props.get("enabled"))}
        if observed_until_end(s, click.seq, click.mono_ms + S02_WINDOW_MS):
            hits.append(_hit("S02", s, [click], detail=detail))
        else:
            hits.append(_hit("S02", s, [click], status="not_assessable", detail=detail,
                             reason="a response or request could be missing (gap, no recorded end, "
                                    "or the visit ended within 1.5 s)"))  # fmt: skip
    return hits


def _edited(a: EventView, b: EventView) -> bool:
    return (a.props.get("query_token"), a.props.get("query_length")) != (
        b.props.get("query_token"), b.props.get("query_length"))  # fmt: skip


def s03(s: SessionData, all_events: Sequence[EventView]) -> list[Hit]:
    submits = _of(s, "search_submit")
    edited = {b.seq for a, b in zip(submits, submits[1:], strict=False) if _edited(a, b)}

    def ok(w: list[EventView]) -> bool:
        return w[-1].mono_ms - w[0].mono_ms <= S03_WINDOW_MS and all(e.seq in edited for e in w[1:])

    opens = [e.seq for e in all_events if e.type == "result_open"]
    hits = []
    for group in _groups(submits, ok, S03_SEARCHES):
        first, last = group[0].seq, group[-1].seq
        if any(first < seq < last for seq in opens):
            continue
        detail: dict[str, Scalar] = {"searches": len(group)}
        if possible_loss(s, first, last):
            hits.append(_hit("S03", s, group, status="not_assessable", detail=detail,
                             reason="a result_open could be missing between the searches"))  # fmt: skip
        else:
            hits.append(_hit("S03", s, group, detail=detail))
    return hits


def s04(s: SessionData, _all: Sequence[EventView]) -> list[Hit]:
    return [_hit("S04", s, [e]) for e in _of(s, "search_result") if e.props.get("result_count") == 0]


def s05(s: SessionData, all_events: Sequence[EventView]) -> list[Hit]:
    views = _of(s, "page_view")
    hits = []
    for a, b, back in zip(views, views[1:], views[2:], strict=False):
        if not (a.page_id == back.page_id != b.page_id and back.props.get("from_page") == b.page_id):
            continue
        if back.mono_ms - b.mono_ms > S05_WINDOW_MS:
            continue
        done = [e for e in all_events if b.seq < e.seq < back.seq and e.type in INTERACTIONS]
        if len(done) > S05_MAX_INTERACTIONS:
            continue
        detail: dict[str, Scalar] = {"interactions": len(done), "stay_ms": round(back.mono_ms - b.mono_ms, 1)}
        if possible_loss(s, b.seq, back.seq):
            hits.append(_hit("S05", s, [b, back, *done], page=b, status="not_assessable", detail=detail,
                             reason="interactions could be missing during the visit to the page"))  # fmt: skip
        else:
            hits.append(_hit("S05", s, [b, back, *done], page=b, detail=detail))
    return hits


def s06(s: SessionData, _all: Sequence[EventView]) -> list[Hit]:
    views = _of(s, "page_view")
    size = 2 * S06_ROUND_TRIPS + 1

    def ok(w: list[EventView]) -> bool:
        a, b = w[0].page_id, w[1].page_id
        alternating = a != b and all(v.page_id == (a if i % 2 == 0 else b) for i, v in enumerate(w))
        return alternating and w[-1].mono_ms - w[1].mono_ms <= S06_WINDOW_MS

    hits = []
    for group in _groups(views, ok, size):
        pages = sorted({group[0].page_id, group[1].page_id})
        detail: dict[str, Scalar] = {"page_views": len(group)}
        if possible_loss(s, group[0].seq, group[-1].seq):
            hits.append(_hit("S06", s, group, pages=pages, status="not_assessable", detail=detail,
                             reason="a page view of another page could be missing"))  # fmt: skip
        else:
            hits.append(_hit("S06", s, group, pages=pages, detail=detail))
    return hits


def s07(s: SessionData, _all: Sequence[EventView]) -> list[Hit]:
    by_field: dict[tuple[str, str], list[EventView]] = defaultdict(list)
    for e in _of(s, "field_error"):
        by_field[(str(e.props.get("form_id")), str(e.props.get("field_id")))].append(e)
    return [_hit("S07", s, errs, detail={"form_id": form, "field_id": fld, "errors": len(errs)})
            for (form, fld), errs in sorted(by_field.items()) if len(errs) >= S07_REPEATS]  # fmt: skip


def _wait(e: EventView) -> float | None:
    name = WAIT_FIELDS.get(e.type)
    return float(e.props[name]) if name and name in e.props else None


def s08(s: SessionData, _all: Sequence[EventView]) -> list[Hit]:
    waits = [e for e in s.events if (_wait(e) or 0) > S08_WAIT_MS]
    if not waits:
        return []
    end = session_end(s)
    if end is None:
        return [_hit("S08", s, waits, status="not_assessable", detail={"long_waits": len(waits)},
                     reason="no recorded session end")]  # fmt: skip
    near = [w for w in waits if w.seq < end.seq and 0 <= end.mono_ms - w.mono_ms <= S08_EXIT_MS]
    if not near:
        return []
    detail: dict[str, Scalar] = {"end_reason": str(end.props.get("reason")), "longest_wait_ms": max(_wait(w) or 0 for w in near)}
    return [_hit("S08", s, [*near, end], page=near[-1], detail=detail)]


def s09(s: SessionData, _all: Sequence[EventView]) -> list[Hit]:
    hits = []
    by_load: dict[str, list[EventView]] = defaultdict(list)
    for e in _of(s, "scroll_sample"):
        by_load[e.page_load_id].append(e)
    for samples in by_load.values():
        segments: list[tuple[int, float, list[EventView]]] = []  # direction, distance, samples
        for e in samples:
            move = float(e.props.get("to_y", 0)) - float(e.props.get("from_y", 0))
            if move == 0:
                continue
            way = 1 if move > 0 else -1
            if segments and segments[-1][0] == way:
                _, dist, items = segments[-1]
                segments[-1] = (way, dist + abs(move), [*items, e])
            else:
                segments.append((way, abs(move), [e]))
        changes = [(segments[i + 1][2][0], segments[i][2] + segments[i + 1][2]) for i in range(len(segments) - 1)
                   if segments[i][1] > S09_MIN_PX and segments[i + 1][1] > S09_MIN_PX]  # fmt: skip
        picked: list[list[EventView]] = []
        last_end = -1
        for i in range(len(changes) - S09_CHANGES + 1):
            window = changes[i : i + S09_CHANGES]
            if window[-1][0].mono_ms - window[0][0].mono_ms > S09_WINDOW_MS:
                continue
            events = sorted({e.seq: e for _, seg in window for e in seg}.values(), key=lambda e: e.seq)
            if picked and window[0][0].seq <= last_end:
                merged = {e.seq: e for e in [*picked[-1], *events]}
                picked[-1] = sorted(merged.values(), key=lambda e: e.seq)
            else:
                picked.append(events)
            last_end = window[-1][0].seq
        hits += [_hit("S09", s, group, detail={"samples": len(group)}) for group in picked]
    return hits


def _failed(e: EventView) -> bool:
    if e.type in ("form_submit", "download_result"):
        return e.props.get("result") == "failure"
    if e.type == "request_end":
        status = int(e.props.get("status", 0))
        return status == 0 or status >= 400
    return False


def s10(s: SessionData, _all: Sequence[EventView]) -> list[Hit]:
    by_action: dict[tuple[str, str], list[EventView]] = defaultdict(list)
    for e in s.events:
        if _failed(e):
            key = {"form_submit": str(e.props.get("form_id")), "download_result": e.page_id,
                   "request_end": str(e.props.get("route_id"))}[e.type]  # fmt: skip
            by_action[(e.type, key)].append(e)
    return [_hit("S10", s, fails, detail={"action": kind, "target": key, "failures": len(fails)})
            for (kind, key), fails in sorted(by_action.items()) if len(fails) >= S10_REPEATS]  # fmt: skip


def s11(s: SessionData, _all: Sequence[EventView], dead_clicks: Sequence[Hit]) -> list[Hit]:
    dead = {h.evidence_ids[0] for h in dead_clicks if h.status == "hit"}
    triggers = [e for e in s.events if e.type in ("client_error", "field_error") or _failed(e) or e.evidence_id in dead]
    hits = []
    for help_open in _of(s, "help_open"):
        before = [t for t in triggers if t.seq < help_open.seq and 0 <= help_open.mono_ms - t.mono_ms <= S11_WINDOW_MS]
        if before:
            hits.append(_hit("S11", s, [*before, help_open], page=help_open,
                             detail={"triggers": len(before)}))  # fmt: skip
    return hits


def s12(s: SessionData, _all: Sequence[EventView]) -> list[Hit]:
    return [_hit("S12", s, [e], detail={"state_kind": str(e.props.get("state_kind"))}) for e in _of(s, "state_loss")
            if int(e.props.get("after_count", 0)) < int(e.props.get("before_count", 0))]  # fmt: skip


def session_hits(s: SessionData) -> list[Hit]:
    """Every rule result for one session, from the events given to the view."""
    events = s.events
    dead = s02(s, events)
    hits = [*s01(s, events), *dead, *s03(s, events), *s04(s, events), *s05(s, events), *s06(s, events),
            *s07(s, events), *s08(s, events), *s09(s, events), *s10(s, events), *s11(s, events, dead),
            *s12(s, events)]  # fmt: skip
    return sorted(hits, key=lambda h: (h.rule_id, h.evidence_ids))


# --- Severity: the table in component_architecture.md section 3.4, per session ---

QUIET_PAIR = frozenset({"S05", "S09"})
HIGH_B = "high_b_two_types_then_unmet_visible_goal"


def severity(session_id: str, hits: Sequence[Hit]) -> SessionSeverity:
    types = sorted({h.rule_id for h in hits if h.status == "hit"})
    unassessable = sorted({h.rule_id for h in hits if h.status == "not_assessable"})
    unassessed: list[str] = []
    if not types:
        level = "none"
    elif len(types) == 1 or set(types) == QUIET_PAIR:
        level = "low"
    elif len(types) == 2:
        level = "medium"
        # "Two followed by an unmet visible goal" needs the visitor's intended goal, which is hidden.
        unassessed.append(HIGH_B)
    else:
        level = "high"
    unassessed += [f"rule_not_assessable:{rule}" for rule in unassessable]
    return SessionSeverity(
        session_id=session_id, signal_types=types, severity=level,  # type: ignore[arg-type]
        severity_status="partial" if unassessed else "complete", unassessed=unassessed,
    )  # fmt: skip


def clusters(hits: Sequence[Hit], severities: dict[str, SessionSeverity]) -> list[Cluster]:
    """Grouped by page, component and rule (agent_specifications.md section 8.2)."""
    groups: dict[tuple[str, str, str], list[Hit]] = defaultdict(list)
    for h in hits:
        groups[(h.page_id, h.component, h.rule_id)].append(h)
    out = []
    for (page, component, rule), members in sorted(groups.items()):
        found = [h for h in members if h.status == "hit"]
        sessions = sorted({h.session_id for h in found})
        out.append(Cluster(
            cluster_id=f"CL-{page}-{component}-{rule}", page_id=page, component=component, rule_id=rule,
            direct_symptom=rule in DIRECT_SYMPTOM_RULES, hit_count=len(found),
            not_assessable_count=len(members) - len(found), session_count=len(sessions),
            element_ids=dict(sorted(Counter(el for h in found for el in h.element_ids).items())),
            sessions_by_severity=dict(sorted(Counter(severities[sid].severity for sid in sessions).items())),
            hits=members,
        ))  # fmt: skip
    return out
