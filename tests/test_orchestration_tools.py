"""M4c Phase 1b: run binding, the per-call EvidenceTools facade and the served-reference ledger.

Packs are built in memory (tests/test_analysis_access.py); no database or file is read.
"""

from typing import Any

import pytest

from backend.analysis.access import EvidenceAccess
from backend.analysis.models import EvidencePack
from backend.orchestration import contracts as c
from backend.orchestration.tools import (
    TOOLS_BY_ROLE,
    BindingError,
    BoundRun,
    EvidenceTools,
    Served,
    ServedLedger,
    ToolError,
    bind_run,
)
from tests.test_analysis_access import A, B, C, make_pack

ALL_TOOLS = {"get_signal_clusters", "get_metric", "get_session_timeline"}


@pytest.fixture(scope="module")
def pack() -> EvidencePack:
    return make_pack()


@pytest.fixture
def access(pack: EvidencePack) -> EvidenceAccess:
    return EvidenceAccess(pack)


@pytest.fixture
def bound(access: EvidenceAccess) -> BoundRun:
    return bind_run(c.RunRequest(run_id="RUN-ACCESS", pack_sha256=access.pack_sha256, view="all_observed"), access)


def tools(bound: BoundRun, role: str, sessions: frozenset[str] | None = None, limit: int = 40) -> EvidenceTools:
    if sessions is None and role in ("journey", "root_cause"):
        sessions = frozenset({A})
    return EvidenceTools(bound, role, ServedLedger(), allowed_sessions=sessions, max_tool_calls=limit)  # type: ignore[arg-type]


def with_ledger(bound: BoundRun, role: str, sessions: frozenset[str] | None = None) -> tuple[EvidenceTools, ServedLedger]:
    ledger = ServedLedger()
    return EvidenceTools(bound, role, ledger, allowed_sessions=sessions, max_tool_calls=40), ledger  # type: ignore[arg-type]


# --- Binding ---


def test_binding_accepts_the_matching_run_pack_and_view(access: EvidenceAccess) -> None:
    for view in ("all_observed", "without_direct_symptoms", "valid_only"):
        got = bind_run(c.RunRequest(run_id="RUN-ACCESS", pack_sha256=access.pack_sha256, view=view), access)
        assert (got.run_id, got.pack_sha256, got.view) == ("RUN-ACCESS", access.pack_sha256, view)


def test_binding_refuses_mismatches_before_any_agent_call(access: EvidenceAccess) -> None:
    calls = []

    def start(request: Any) -> None:  # the orchestrator's order: bind first, then call agents
        bind_run(request, access)
        calls.append("agent")

    cases = [
        (c.RunRequest(run_id="RUN-OTHER", pack_sha256=access.pack_sha256, view="all_observed"), "wrong_run"),
        (c.RunRequest(run_id="RUN-ACCESS", pack_sha256="0" * 64, view="all_observed"), "pack_mismatch"),
        (c.RunRequest.model_construct(run_id="RUN-ACCESS", pack_sha256=access.pack_sha256, view="everything",
                                      max_issues=12), "invalid_request"),  # fmt: skip
        ({"run_id": "RUN-ACCESS", "pack_sha256": access.pack_sha256, "view": "all_observed"}, "invalid_request"),
    ]
    for request, code in cases:
        with pytest.raises(BindingError) as caught:
            start(request)
        assert caught.value.code == code
    assert calls == []
    with pytest.raises(BindingError, match="invalid_request"):
        bind_run(c.RunRequest(run_id="RUN-ACCESS", pack_sha256=access.pack_sha256, view="all_observed"),
                 object())  # type: ignore[arg-type]  # fmt: skip


def test_a_request_for_another_pack_of_the_same_run_is_refused(access: EvidenceAccess) -> None:
    other = make_pack(extra=("SES-DDDDDD01",))  # same run ID, different content
    assert other.pack_sha256 != access.pack_sha256
    with pytest.raises(BindingError, match="pack_mismatch"):
        bind_run(c.RunRequest(run_id="RUN-ACCESS", pack_sha256=other.pack_sha256, view="all_observed"), access)


# --- Facade: permissions and scope ---


@pytest.mark.parametrize("role", list(TOOLS_BY_ROLE))
def test_each_role_has_exactly_its_tools(bound: BoundRun, role: str) -> None:
    facade = tools(bound, role)
    assert facade.permitted_tools == TOOLS_BY_ROLE[role]
    calls = {"get_signal_clusters": lambda: facade.get_signal_clusters(),
             "get_metric": lambda: facade.get_metric("MET-INT-CLICKS"),
             "get_session_timeline": lambda: facade.get_session_timeline(A)}  # fmt: skip
    for name in ALL_TOOLS:
        if name in facade.permitted_tools:
            calls[name]()
        else:
            with pytest.raises(ToolError, match="tool_not_permitted"):
                calls[name]()


def test_role_permissions_match_the_specification() -> None:
    assert TOOLS_BY_ROLE == {
        "detection": frozenset(ALL_TOOLS),
        "journey": frozenset({"get_metric", "get_session_timeline"}),
        "root_cause": frozenset({"get_metric", "get_session_timeline"}),
        "recommendation": frozenset({"get_metric"}),
    }
    assert set().union(*TOOLS_BY_ROLE.values()) == ALL_TOOLS  # only the three M4b tools exist


def test_the_facade_exposes_nothing_else(bound: BoundRun) -> None:
    facade = tools(bound, "detection")
    public = {n for n in dir(facade) if not n.startswith("_")}
    assert public == {"close", "closed", "get_metric", "get_session_timeline", "get_signal_clusters",
                      "permitted_tools", "role"}  # fmt: skip
    for name in ("session_facts", "access", "pack", "bound", "ledger", "run_id", "view"):
        assert not hasattr(facade, name)
    assert not hasattr(facade, "__dict__")  # no attributes can be added


def test_agents_cannot_choose_run_or_view(bound: BoundRun) -> None:
    facade = tools(bound, "detection")
    for kwargs in ({"run_id": "RUN-OTHER"}, {"view": "valid_only"}, {"sql": "SELECT 1"}):
        with pytest.raises(ToolError, match="invalid_request"):
            facade.get_signal_clusters(**kwargs)
        with pytest.raises(ToolError, match="invalid_request"):
            facade.get_metric("MET-INT-CLICKS", **kwargs)
        with pytest.raises(ToolError, match="invalid_request"):
            facade.get_session_timeline(A, **kwargs)
    answer = facade.get_metric("MET-INT-CLICKS")
    assert (answer.run_id, answer.view) == ("RUN-ACCESS", "all_observed")


def test_the_view_is_fixed_by_the_binding(access: EvidenceAccess) -> None:
    fair = bind_run(c.RunRequest(run_id="RUN-ACCESS", pack_sha256=access.pack_sha256,
                                 view="without_direct_symptoms"), access)  # fmt: skip
    facade = tools(fair, "detection")
    with pytest.raises(ToolError, match="unknown_cluster"):
        facade.get_signal_clusters(cluster_id="CL-financials-unknown-S12")  # exists only in all_observed
    valid = bind_run(c.RunRequest(run_id="RUN-ACCESS", pack_sha256=access.pack_sha256, view="valid_only"), access)
    with pytest.raises(ToolError, match="unknown_session"):
        tools(valid, "detection").get_session_timeline(B)  # B is not in valid_only


def test_journey_and_cause_agents_see_only_their_task_sessions(bound: BoundRun) -> None:
    for role in ("journey", "root_cause"):
        facade = tools(bound, role, frozenset({A, C}))
        assert facade.get_session_timeline(A).session_id == A
        facade.get_session_timeline(C)
        with pytest.raises(ToolError, match="session_not_in_task"):
            facade.get_session_timeline(B)
    detection = tools(bound, "detection")
    for session in (A, B, C):  # Agent 1: any session in the view
        detection.get_session_timeline(session)


def test_session_scope_is_required_exactly_where_it_applies(bound: BoundRun) -> None:
    for role in ("journey", "root_cause"):
        for scope in (None, frozenset()):
            with pytest.raises(ValueError):
                EvidenceTools(bound, role, ServedLedger(), allowed_sessions=scope, max_tool_calls=40)  # type: ignore[arg-type]
        with pytest.raises(ValueError):
            EvidenceTools(bound, role, ServedLedger(), allowed_sessions={A}, max_tool_calls=40)  # type: ignore[arg-type]  # a set, not frozenset
    for role in ("detection", "recommendation"):
        with pytest.raises(ValueError):
            EvidenceTools(bound, role, ServedLedger(), allowed_sessions=frozenset({A}), max_tool_calls=40)  # type: ignore[arg-type]
    for bad in (0, 41, True, 2.0):
        with pytest.raises(ValueError):
            EvidenceTools(bound, "detection", ServedLedger(), allowed_sessions=None, max_tool_calls=bad)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        EvidenceTools(bound, "orchestrator", ServedLedger(), allowed_sessions=None, max_tool_calls=1)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        EvidenceTools(object(), "detection", ServedLedger(), allowed_sessions=None, max_tool_calls=1)  # type: ignore[arg-type]


# --- Facade: closing and limits ---


def test_close_revokes_every_tool(bound: BoundRun) -> None:
    facade = tools(bound, "detection")
    facade.get_metric("MET-INT-CLICKS")
    facade.close()
    assert facade.closed
    for call in (lambda: facade.get_signal_clusters(), lambda: facade.get_metric("MET-INT-CLICKS"),
                 lambda: facade.get_session_timeline(A)):  # fmt: skip
        with pytest.raises(ToolError, match="tools_closed"):
            call()


def test_tool_call_limit(bound: BoundRun) -> None:
    facade = tools(bound, "detection")
    for _ in range(40):
        facade.get_metric("MET-INT-CLICKS")
    with pytest.raises(ToolError, match="tool_limit"):
        facade.get_metric("MET-INT-CLICKS")
    small = tools(bound, "recommendation", limit=2)
    small.get_metric("MET-INT-CLICKS")
    with pytest.raises(ToolError, match="unknown_metric"):
        small.get_metric("MET-NOPE")  # refused calls count too
    with pytest.raises(ToolError, match="tool_limit"):
        small.get_metric("MET-INT-CLICKS")


def test_access_errors_become_fixed_tool_codes(bound: BoundRun) -> None:
    facade = tools(bound, "detection")
    cases = [(lambda: facade.get_metric("MET-NOPE"), "unknown_metric"),
             (lambda: facade.get_metric("met-lower"), "invalid_request"),
             (lambda: facade.get_signal_clusters(cluster_id="CL-home-unknown-S01"), "unknown_cluster"),
             (lambda: facade.get_signal_clusters(limit=101), "invalid_request"),
             (lambda: facade.get_session_timeline("SES-ZZZZZZ99"), "unknown_session"),
             (lambda: facade.get_session_timeline(A, offset=999), "invalid_offset")]  # fmt: skip
    for call, code in cases:
        with pytest.raises(ToolError) as caught:
            call()
        assert caught.value.code == code and str(caught.value) == code  # no evidence in the message


# --- Served-reference ledger ---


def test_the_ledger_records_exactly_what_was_served(bound: BoundRun) -> None:
    facade, ledger = with_ledger(bound, "detection")
    assert ledger.snapshot() == Served(*(frozenset() for _ in range(9)))
    metric = facade.get_metric("MET-INT-CLICKS")
    after_metric = ledger.snapshot()
    assert after_metric.metric_ids == {"MET-INT-CLICKS"}
    assert after_metric.evidence_ids == set(metric.metric.evidence_ids)
    assert not (after_metric.session_ids or after_metric.cluster_ids or after_metric.rule_ids)

    clusters = facade.get_signal_clusters(rule_id="S02")
    snap = ledger.snapshot()
    assert snap.cluster_ids == {e.cluster.cluster_id for e in clusters.clusters}
    assert snap.rule_ids == {"S02"}
    hits = [h for e in clusters.clusters for h in e.cluster.hits]
    assert snap.session_ids == {h.session_id for h in hits}
    assert snap.evidence_ids == set(metric.metric.evidence_ids) | {i for h in hits for i in h.evidence_ids}
    assert snap.element_ids == {i for e in clusters.clusters for i in e.cluster.element_ids} | {
        i for h in hits for i in h.element_ids}  # fmt: skip

    timeline = facade.get_session_timeline(C)
    assert timeline.records == [] and C in ledger.snapshot().session_ids


def test_refused_calls_add_nothing(bound: BoundRun) -> None:
    facade, ledger = with_ledger(bound, "journey", frozenset({A}))
    before = ledger.snapshot()
    for call in (lambda: facade.get_metric("MET-NOPE"), lambda: facade.get_session_timeline(B),
                 lambda: facade.get_signal_clusters()):  # fmt: skip
        with pytest.raises(ToolError):
            call()
    facade.close()
    with pytest.raises(ToolError):
        facade.get_metric("MET-INT-CLICKS")
    assert ledger.snapshot() == before


def test_each_call_has_its_own_ledger(bound: BoundRun) -> None:
    first, first_ledger = with_ledger(bound, "detection")
    second, second_ledger = with_ledger(bound, "recommendation")
    first.get_signal_clusters()
    assert second_ledger.snapshot().evidence_ids == frozenset()
    second.get_metric("MET-INT-CLICKS")
    assert first_ledger.snapshot().metric_ids == frozenset()


def test_snapshots_are_immutable(bound: BoundRun) -> None:
    facade, ledger = with_ledger(bound, "detection")
    facade.get_metric("MET-INT-CLICKS")
    snap = ledger.snapshot()
    with pytest.raises(AttributeError):
        snap.evidence_ids.add("EV:SES-ZZZZZZ99:000001")  # type: ignore[attr-defined]
    with pytest.raises(AttributeError):
        snap.metric_ids = frozenset()  # type: ignore[misc]
    facade.get_metric("MET-NAV-PAGE-VIEWS")
    assert "MET-NAV-PAGE-VIEWS" not in snap.metric_ids  # a snapshot does not change later


EV1, EV2, EV3 = "EV:SES-AAAAAA01:000003", "EV:SES-AAAAAA01:000004", "EV:SES-AAAAAA01:000005"
CL = "CL-financials-unknown-S02"


def derived() -> c.DerivedIssue:
    return c.DerivedIssue(issue_id="ISS-001", title="Tabs often need another click", cluster_ids=[CL],
                          page_id="financials", component="unknown", components=["unknown"], severity="low",
                          severity_status="complete", why_flagged="Repeated clicks lacked a page response")  # fmt: skip


def journeys() -> list[c.ValidatedJourney]:
    j = c.Journey(session_id=A, sample="primary", inferred_goal="Open the balance sheet", goal_certainty="low",
                  visible_outcome="unknown", steps=[c.JourneyStep(evidence_ids=[EV1], label="Clicked the tab")],
                  breakpoint_evidence_id=EV2, claim_ids=["C1"])  # fmt: skip
    return [c.ValidatedJourney(journey_id="JRN-001", journey=j)]


def test_task_input_ids_are_served_before_the_call() -> None:
    ledger = ServedLedger()
    ledger.add_task(c.DetectionTask(run_id="RUN-ACCESS", cluster_ids=[CL], metric_ids=["MET-INT-CLICKS"], max_issues=12))
    assert (ledger.snapshot().cluster_ids, ledger.snapshot().metric_ids) == ({CL}, {"MET-INT-CLICKS"})

    ledger = ServedLedger()
    ledger.add_task(c.JourneyTask(issue=derived(), primary_session_ids=[A], contrast_session_ids=[C]))
    snap = ledger.snapshot()
    assert (snap.issue_ids, snap.cluster_ids, snap.session_ids, snap.evidence_ids) == (
        {"ISS-001"}, {CL}, {A, C}, frozenset())  # fmt: skip

    ledger = ServedLedger()
    ledger.add_task(c.CauseTask(issue=derived(), journeys=journeys(), metric_ids=["MET-INT-CLICKS"], component="unknown"))
    snap = ledger.snapshot()
    assert (snap.journey_ids, snap.session_ids, snap.evidence_ids) == ({"JRN-001"}, {A}, {EV1, EV2})

    hypothesis = c.Hypothesis(cause_category="control_response", statement="The first click may be ignored",
                              status="hypothesis", confidence="low", supporting_evidence=[EV1],
                              opposing_evidence=[EV3], would_disprove="First clicks respond normally",
                              claim_ids=["C1"])  # fmt: skip
    ledger = ServedLedger()
    ledger.add_task(c.RecommendationTask(issue=derived(), journeys=journeys(), metric_ids=[],
                                         hypotheses=[c.ValidatedHypothesis(hypothesis_id="HYP-001", component="unknown",
                                                                           hypothesis=hypothesis)]))  # fmt: skip
    snap = ledger.snapshot()
    assert (snap.hypothesis_ids, snap.evidence_ids) == ({"HYP-001"}, {EV1, EV2, EV3})
    with pytest.raises(TypeError):
        ledger.add_task({"run_id": "RUN-ACCESS"})  # type: ignore[arg-type]
