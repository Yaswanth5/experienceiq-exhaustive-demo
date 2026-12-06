"""M4b evidence access: view-level evidence isolation, strict requests, no hidden data.

Packs are built in memory from synthetic sessions: no database and no smoke-run file is read.
"""

from datetime import UTC, datetime
from typing import Any

import pytest

from backend.analysis.access import (
    MAX_LIMIT,
    TIMELINE_LIMITATION,
    AccessError,
    EvidenceAccess,
    MetricRequest,
)
from backend.analysis.models import EvidencePack
from backend.analysis.pack import build_pack
from backend.analysis.reader import RunSnapshot, SessionData
from tests.analysis_helpers import T0, Ev, click, end, mem_session, start, view

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)
A, B, C = "SES-AAAAAA01", "SES-BBBBBB01", "SES-CCCCCC01"  # valid, incomplete, no referenced evidence


def ev(kind: str, mono: float, **props: Any) -> Ev:
    return Ev(kind, props, mono)


def sessions(prefix: str = "") -> list[SessionData]:
    a = mem_session([start(), view("financials", 10), click(1000), click(4000, "fin.tab.balance_sheet"),
                     ev("viewport_cover", 4100, cover_id="notice.banner", target_id="fin.next", cover_ratio=0.9),
                     ev("state_loss", 4200, state_kind="filters", before_count=2, after_count=0),
                     ev("goal_visible", 4300, goal_type="statement_opened"), end(9000)], A)  # fmt: skip
    b = mem_session([start(), view("financials", 10), click(500),
                     Ev("session_end", {"reason": "left", "dropped_count": 1}, 4000, seq=5)], B)  # fmt: skip
    c = mem_session([Ev("page_hidden", {"visible_ms": 5.0}, 1)], C)  # no type any metric or rule cites
    return [a, b, c]


def make_pack(run_id: str = "RUN-ACCESS", extra: tuple[str, ...] = ()) -> EvidencePack:
    snapshot = RunSnapshot(run_id=run_id, data_class="simulated", created_at=T0,
                           issued_session_ids=(A, B, C, *extra), sessions=tuple(sessions()),
                           no_event_session_ids=extra, run_rejections={})  # fmt: skip
    return build_pack(snapshot, NOW)


@pytest.fixture(scope="module")
def pack() -> EvidencePack:
    return make_pack()


@pytest.fixture
def access(pack: EvidencePack) -> EvidenceAccess:
    return EvidenceAccess(pack)


def q(**fields: Any) -> dict[str, Any]:
    return {"run_id": "RUN-ACCESS"} | fields


# --- 1. Clusters and metrics in each view ---


@pytest.mark.parametrize("view_name", ["all_observed", "without_direct_symptoms", "valid_only"])
def test_clusters_and_metrics_match_the_pack_exactly(pack: EvidencePack, access: EvidenceAccess, view_name: str) -> None:
    stored = next(v for v in pack.views if v.view == view_name)
    got = access.get_signal_clusters(q(view=view_name, limit=MAX_LIMIT))
    assert [e.cluster.model_dump() for e in got.clusters] == [c.model_dump() for c in stored.clusters]
    for entry in got.clusters:
        assert entry.evidence_ids == sorted({i for h in entry.cluster.hits for i in h.evidence_ids})
    for metric in stored.metrics:
        answer = access.get_metric(q(view=view_name, metric_id=metric.metric_id))
        assert answer.metric.model_dump() == metric.model_dump()  # nothing recalculated
        assert (answer.run_id, answer.view) == ("RUN-ACCESS", view_name)


def test_cluster_filters(access: EvidenceAccess) -> None:
    s02 = access.get_signal_clusters(q(view="all_observed", rule_id="S02"))
    assert [e.cluster.cluster_id for e in s02.clusters] == ["CL-financials-unknown-S02"]
    entry = s02.clusters[0]
    assert (entry.cluster.hit_count, entry.cluster.not_assessable_count) == (2, 1)
    assert entry.cluster.component == "unknown"  # never inferred from element_id
    assert access.get_signal_clusters(q(view="all_observed", page_id="home")).clusters == []
    by_id = access.get_signal_clusters(q(view="all_observed", cluster_id="CL-financials-unknown-S12"))
    assert [e.cluster.rule_id for e in by_id.clusters] == ["S12"]


def test_unknown_and_not_observed_metrics_stay_that_way(access: EvidenceAccess) -> None:
    search = access.get_metric(q(view="all_observed", metric_id="MET-SEARCH-SUBMITS")).metric
    assert search.status == "not_observed" and search.value is None and search.evidence_ids == []
    journeys = access.get_metric(q(view="all_observed", metric_id="MET-NAV-JOURNEYS")).metric
    assert journeys.unknown_sessions == 2 and journeys.excluded_sessions == {"has_gaps_or_no_recorded_end": 2}
    goal = access.get_metric(q(view="all_observed", metric_id="MET-OUT-SESSIONS-WITH-GOAL-STATEMENT-OPENED")).metric
    assert (goal.numerator, goal.denominator, goal.unknown_sessions, goal.small_sample) == (1, 1, 2, True)


# --- 2. Unknown IDs ---


def test_unknown_ids_are_refused(access: EvidenceAccess) -> None:
    with pytest.raises(AccessError, match="unknown_cluster"):
        access.get_signal_clusters(q(view="all_observed", cluster_id="CL-home-unknown-S01"))
    with pytest.raises(AccessError, match="unknown_metric"):
        access.get_metric(q(view="all_observed", metric_id="MET-DOES-NOT-EXIST"))
    with pytest.raises(AccessError, match="unknown_session"):
        access.get_session_timeline(q(view="all_observed", session_id="SES-ZZZZZZ99"))


# --- 3 and 13. Invalid inputs and unexpected fields ---


@pytest.mark.parametrize(
    "request_fields",
    [{"view": "everything"}, {"view": "ALL_OBSERVED"}, {"view": "all_observed", "limit": 0},
     {"view": "all_observed", "limit": MAX_LIMIT + 1}, {"view": "all_observed", "offset": -1},
     {"view": "all_observed", "limit": True}, {"view": "all_observed", "limit": "10"},
     {"view": "all_observed", "rule_id": "S13"}, {"view": "all_observed", "rule_id": "s02"},
     {"view": "all_observed", "page_id": "../data"}, {"view": "all_observed", "cluster_id": "CL-x;DROP"},
     {"view": "all_observed", "sql": "SELECT 1"}, {"view": "all_observed", "path": "data/hidden"},
     {"view": "all_observed", "run_id": None}],  # fmt: skip
)
def test_bad_cluster_requests_fail_closed(access: EvidenceAccess, request_fields: dict[str, Any]) -> None:
    with pytest.raises(AccessError, match="invalid_request|wrong_run"):
        access.get_signal_clusters(q(**request_fields))


def test_bad_metric_and_timeline_requests_fail_closed(access: EvidenceAccess) -> None:
    with pytest.raises(AccessError, match="invalid_request"):
        access.get_metric(q(view="all_observed", metric_id="MET-NAV-PAGE-VIEWS", include_hidden=True))
    with pytest.raises(AccessError, match="invalid_request"):
        access.get_metric(q(view="all_observed", metric_id="met-nav-page-views"))
    with pytest.raises(AccessError, match="invalid_request"):
        access.get_session_timeline(q(view="all_observed", session_id=A, limit=101))
    with pytest.raises(AccessError, match="invalid_request"):
        access.get_session_timeline(q(view="all_observed", session_id="../../etc"))
    with pytest.raises(AccessError, match="invalid_request"):
        access.get_metric(["not", "a", "mapping"])  # type: ignore[arg-type]
    with pytest.raises(AccessError, match="invalid_offset"):
        access.get_session_timeline(q(view="all_observed", session_id=A, offset=999))


def test_typed_requests_are_accepted_too(access: EvidenceAccess) -> None:
    typed = MetricRequest(run_id="RUN-ACCESS", view="all_observed", metric_id="MET-INT-CLICKS")
    assert access.get_metric(typed).metric.count == 3


# --- 4. Cross-run isolation ---


def test_requests_for_another_run_are_refused(access: EvidenceAccess) -> None:
    other = make_pack("RUN-OTHER")
    other_access = EvidenceAccess(other)
    for method, fields in ((access.get_signal_clusters, {}), (access.get_metric, {"metric_id": "MET-INT-CLICKS"}),
                           (access.get_session_timeline, {"session_id": A})):  # fmt: skip
        with pytest.raises(AccessError, match="wrong_run"):
            method({"run_id": "RUN-OTHER", "view": "all_observed", **fields})
    assert other_access.get_metric({"run_id": "RUN-OTHER", "view": "all_observed",
                                    "metric_id": "MET-INT-CLICKS"}).run_id == "RUN-OTHER"  # fmt: skip


# --- 5 and 7. Evidence that exists in the pack but not in the selected view ---


def test_direct_symptom_evidence_never_leaks_into_the_fair_view(pack: EvidencePack, access: EvidenceAccess) -> None:
    symptoms = {e.evidence_id for e in pack.evidence if e.type in ("state_loss", "viewport_cover")}
    assert symptoms  # they exist in the shared evidence list
    full = access.get_session_timeline(q(view="all_observed", session_id=A, limit=MAX_LIMIT))
    fair = access.get_session_timeline(q(view="without_direct_symptoms", session_id=A, limit=MAX_LIMIT))
    assert symptoms <= {r.evidence_id for r in full.records}
    assert not symptoms & {r.evidence_id for r in fair.records}
    clusters = access.get_signal_clusters(q(view="without_direct_symptoms", limit=MAX_LIMIT))
    assert not symptoms & {i for e in clusters.clusters for i in e.evidence_ids}
    with pytest.raises(AccessError, match="unknown_cluster"):
        access.get_signal_clusters(q(view="without_direct_symptoms", cluster_id="CL-financials-unknown-S12"))


def test_sessions_outside_the_view_are_refused_although_their_evidence_exists(pack: EvidencePack,
                                                                               access: EvidenceAccess) -> None:  # fmt: skip
    assert any(e.session_id == B for e in pack.evidence)
    with pytest.raises(AccessError, match="unknown_session"):
        access.get_session_timeline(q(view="valid_only", session_id=B))


def test_timeline_holds_only_this_views_evidence(pack: EvidencePack, access: EvidenceAccess) -> None:
    for view_name in ("all_observed", "without_direct_symptoms"):
        stored = next(v for v in pack.views if v.view == view_name)
        allowed = {i for m in stored.metrics for i in m.evidence_ids}
        allowed |= {i for c in stored.clusters for h in c.hits for i in h.evidence_ids}
        for sid in (A, B):
            got = access.get_session_timeline(q(view=view_name, session_id=sid, limit=MAX_LIMIT))
            ids = {r.evidence_id for r in got.records}
            assert ids <= allowed and all(r.session_id == sid for r in got.records)
            assert ids == {i for i in allowed if i.startswith(f"EV:{sid}:")}


# --- 6, 8 and 9. Ordering, pagination, empty and incomplete timelines ---


def test_timeline_is_ordered_and_paginated(access: EvidenceAccess) -> None:
    whole = access.get_session_timeline(q(view="all_observed", session_id=A, limit=MAX_LIMIT))
    seqs = [r.seq for r in whole.records]
    assert seqs == sorted(seqs) and whole.page.next_offset is None
    pages, offset = [], 0
    while True:
        part = access.get_session_timeline(q(view="all_observed", session_id=A, offset=offset, limit=3))
        pages += [r.seq for r in part.records]
        assert part.page.total == len(seqs) and part.page.returned == len(part.records) <= 3
        if part.page.next_offset is None:
            break
        offset = part.page.next_offset
    assert pages == seqs


def test_session_without_referenced_evidence_gives_an_empty_labelled_timeline(access: EvidenceAccess) -> None:
    got = access.get_session_timeline(q(view="all_observed", session_id=C))
    assert got.records == [] and got.page.total == 0 and got.page.next_offset is None
    assert got.complete is False and got.limitation == TIMELINE_LIMITATION and got.stored_event_count == 1


def test_every_timeline_is_labelled_incomplete(access: EvidenceAccess) -> None:
    got = access.get_session_timeline(q(view="all_observed", session_id=A, limit=MAX_LIMIT))
    assert got.complete is False and got.completeness == "selected_evidence_only"
    assert "not the session's complete history" in got.limitation
    assert got.stored_event_count == 8 and len(got.records) <= got.stored_event_count


# --- 10. No mutation ---


def test_the_pack_is_never_changed(pack: EvidencePack) -> None:
    before = pack.model_dump()
    service = EvidenceAccess(pack)
    answer = service.get_signal_clusters(q(view="all_observed", limit=MAX_LIMIT))
    answer.clusters[0].cluster.hits.clear()  # a caller changing a response
    timeline = service.get_session_timeline(q(view="all_observed", session_id=A))
    timeline.records[0].properties["entry_page"] = "home"
    metric = service.get_metric(q(view="all_observed", metric_id="MET-INT-CLICKS")).metric
    metric.evidence_ids.append("EV:SES-ZZZZZZ99:000001")
    assert pack.model_dump() == before
    again = service.get_signal_clusters(q(view="all_observed", limit=MAX_LIMIT))
    assert again.clusters[0].cluster.hits  # the service's own copy is untouched
    assert "EV:SES-ZZZZZZ99:000001" not in service.get_metric(q(view="all_observed", metric_id="MET-INT-CLICKS")).metric.evidence_ids


def test_changes_to_the_callers_pack_after_loading_do_not_reach_the_service() -> None:
    own = make_pack()
    service = EvidenceAccess(own)
    own.views[0].metrics.clear()
    assert service.get_metric(q(view="all_observed", metric_id="MET-INT-CLICKS")).metric.count == 3


def test_a_tampered_or_incomplete_pack_is_refused(pack: EvidencePack) -> None:
    data = pack.model_dump()
    data["views"][0]["metrics"][0]["count"] += 1  # changed after hashing
    with pytest.raises(AccessError, match="pack_sha256"):
        EvidenceAccess(EvidencePack.model_validate(data))
    with pytest.raises(AccessError, match="invalid_pack"):
        EvidenceAccess(pack.model_dump())  # type: ignore[arg-type]


# --- 11 and 12. No hidden fields; deterministic ---

FORBIDDEN_KEYS = {"persona", "persona_id", "scenario", "scenario_id", "role", "pair", "pair_id", "seed",
                  "master_seed", "behaviour_seed", "raw_seed", "seed_fingerprint", "fault", "fault_code",
                  "friction_code", "planted_condition", "family", "family_id", "run_code", "plan",
                  "plan_version", "slot", "run_order", "is_decoy", "true_outcome", "goal_met", "exit_reason",
                  "answer_key", "path", "sql", "database", "connection", "events"}  # fmt: skip


def keys(value: Any) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in keys(v)}
    return set()


def all_responses(service: EvidenceAccess, pack: EvidencePack) -> list[dict[str, Any]]:
    out = []
    for v in pack.views:
        out.append(service.get_signal_clusters(q(view=v.view, limit=MAX_LIMIT)).model_dump())
        out += [service.get_metric(q(view=v.view, metric_id=m.metric_id)).model_dump() for m in v.metrics]
        out += [service.get_session_timeline(q(view=v.view, session_id=s, limit=MAX_LIMIT)).model_dump()
                for s in v.session_ids]  # fmt: skip
    return out


def test_no_hidden_fields_in_any_response(pack: EvidencePack, access: EvidenceAccess) -> None:
    for response in all_responses(access, pack):
        assert not keys(response) & FORBIDDEN_KEYS


def test_outputs_are_deterministic(pack: EvidencePack) -> None:
    first, second = EvidenceAccess(pack), EvidenceAccess(make_pack())
    assert all_responses(first, pack) == all_responses(first, pack) == all_responses(second, make_pack())


def test_the_access_layer_opens_nothing() -> None:
    import ast

    from backend.config import PROJECT_ROOT

    source = (PROJECT_ROOT / "backend" / "analysis" / "access.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    imported |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert not {m for m in imported if m.split(".")[0] in {"sqlite3", "sqlalchemy", "os", "pathlib", "httpx",
                                                            "urllib", "socket", "subprocess", "shutil"}}  # fmt: skip
    assert "backend.analysis.reader" not in imported and "backend.simulation" not in " ".join(imported)
    calls = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    assert "open" not in calls


# --- M4c Phase 1a: hashing module, pack_sha256, session facts, import boundary ---

FORBIDDEN_MODULES = ("sqlite3", "sqlalchemy", "backend.analysis.reader", "backend.analysis.pack", "backend.database",
                     "backend.config", "backend.simulation", "backend.evaluation", "claude_agent_sdk", "mcp")  # fmt: skip


def test_pack_hash_is_the_same_function_on_both_import_paths(pack: EvidencePack) -> None:
    from backend.analysis import hashing
    from backend.analysis import pack as pack_module

    assert pack_module.pack_hash is hashing.pack_hash
    assert hashing.pack_hash(pack.model_dump()) == pack.pack_sha256
    later = pack.model_dump() | {"generated_at": "2030-01-01T00:00:00Z"}
    assert hashing.pack_hash(later) == pack.pack_sha256  # generated_at is not part of the hash


def test_pack_sha256_property_is_read_only(pack: EvidencePack, access: EvidenceAccess) -> None:
    assert access.pack_sha256 == pack.pack_sha256
    with pytest.raises(AttributeError):
        access.pack_sha256 = "0" * 64  # type: ignore[misc]


@pytest.mark.parametrize("view_name", ["all_observed", "without_direct_symptoms", "valid_only"])
def test_session_facts_hold_exactly_the_stored_values(pack: EvidencePack, access: EvidenceAccess,
                                                       view_name: str) -> None:  # fmt: skip
    stored = next(v for v in pack.views if v.view == view_name)
    quality = {r.session_id: r.quality for r in pack.quality.sessions}
    levels = {s.session_id: s for s in stored.severities}
    facts = access.session_facts("RUN-ACCESS", view_name)
    assert [f.session_id for f in facts] == sorted(stored.session_ids)
    for f in facts:
        assert set(f.model_dump()) == {"session_id", "quality", "severity", "severity_status"}
        assert f.quality == quality[f.session_id]
        assert (f.severity, f.severity_status) == (levels[f.session_id].severity, levels[f.session_id].severity_status)
    if view_name == "valid_only":
        assert {f.quality for f in facts} == {"valid"}


def test_session_facts_cover_the_fixture_sessions(access: EvidenceAccess) -> None:
    facts = {f.session_id: f for f in access.session_facts("RUN-ACCESS", "all_observed")}
    assert set(facts) == {A, B, C}
    assert facts[A].quality == "valid" and facts[B].quality != "valid"
    assert [f.session_id for f in access.session_facts("RUN-ACCESS", "valid_only")] == [A]


def test_session_facts_refuse_bad_runs_and_views(access: EvidenceAccess) -> None:
    with pytest.raises(AccessError, match="wrong_run"):
        access.session_facts("RUN-OTHER", "all_observed")
    for run_id, view_name in (("run-access", "all_observed"), ("RUN-ACCESS", "everything"),
                              (None, "all_observed"), ("RUN-ACCESS", None)):  # fmt: skip
        with pytest.raises(AccessError, match="invalid_request"):
            access.session_facts(run_id, view_name)  # type: ignore[arg-type]


def test_session_facts_are_copies(access: EvidenceAccess) -> None:
    first = access.session_facts("RUN-ACCESS", "all_observed")
    with pytest.raises(Exception):  # frozen
        first[0].severity = "high"  # type: ignore[misc]
    assert access.session_facts("RUN-ACCESS", "all_observed") == first
    assert access.session_facts("RUN-ACCESS", "all_observed")[0] is not first[0]


def test_session_facts_hold_no_hidden_fields(access: EvidenceAccess) -> None:
    for view_name in ("all_observed", "without_direct_symptoms", "valid_only"):
        for f in access.session_facts("RUN-ACCESS", view_name):
            assert not keys(f.model_dump()) & FORBIDDEN_KEYS


def test_a_view_session_without_quality_or_severity_is_refused(pack: EvidencePack) -> None:
    from backend.analysis.hashing import pack_hash

    data = pack.model_dump()
    data["views"][0]["severities"] = data["views"][0]["severities"][1:]
    data["pack_sha256"] = pack_hash(data)  # consistent hash, inconsistent content
    with pytest.raises(AccessError, match="invalid_pack"):
        EvidenceAccess(EvidencePack.model_validate(data))


def loaded_after_import(module: str) -> list[str]:
    """Import one module in a fresh interpreter and list which forbidden modules it loaded."""
    import json
    import os
    import subprocess
    import sys

    from backend.config import PROJECT_ROOT

    code = ("import importlib, json, sys; sys.path.insert(0, sys.argv[1]); importlib.import_module(sys.argv[2]); "
            "print(json.dumps(sorted(m for m in sys.modules if m.split('.')[0] in ('sqlite3', 'sqlalchemy', "
            "'claude_agent_sdk', 'mcp') or m.startswith(('backend.analysis.reader', 'backend.analysis.pack', "
            "'backend.database', 'backend.config', 'backend.simulation', 'backend.evaluation')))))")  # fmt: skip
    done = subprocess.run([sys.executable, "-E", "-s", "-c", code, str(PROJECT_ROOT), module],
                          capture_output=True, text=True, timeout=120, cwd=PROJECT_ROOT,
                          env={"SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
                               "PYTHONDONTWRITEBYTECODE": "1"})  # fmt: skip
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@pytest.mark.parametrize("module", ["backend.analysis.access", "backend.analysis.hashing"])
def test_the_access_layer_loads_no_database_code_even_indirectly(module: str) -> None:
    assert loaded_after_import(module) == []


def test_the_import_probe_notices_a_leak() -> None:
    loaded = loaded_after_import("backend.analysis.pack")
    assert {"backend.analysis.reader", "sqlite3", "sqlalchemy"} <= set(loaded)
    assert set(FORBIDDEN_MODULES) & set(loaded)
