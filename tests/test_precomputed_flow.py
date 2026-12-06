"""M4d Phase 2: the precomputed-output loop end to end (next, fetch, ingest, replay), with the
orchestration test fakes standing in for interactive Claude Code sessions. No model, no API."""

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from backend.orchestration.agents import AgentCallError
from backend.orchestration.contracts import RunRequest, WorkflowResult
from backend.orchestration.supervisor import WorkflowAborted
from backend.orchestration.tools import EvidenceTools, ServedLedger, ToolError, bind_run
from backend.precomputed import __main__ as cli
from backend.precomputed.agents import PendingCollector, PendingWork, RunIdentity, StoredOutputAgent, task_scope
from backend.precomputed.evidence import MAX_CALLS, RequestRefused, check_requests, fixed_fetch, requested_fetch
from backend.precomputed.store import StoredData, Store, frozen, parse_task, preimage, task_key, thawed
from tests import orchestration_fakes as f

ROLE_ORDER = ("detection", "journey", "root_cause", "recommendation")


class Demo:
    """One store and one bundle folder in a temporary directory, driven through the CLI."""

    def __init__(self, base: Path) -> None:
        self.base = base
        self.pack = f.pack()
        self.access = f.access(self.pack)
        self.pack_file = base / "pack.json"
        self.pack_file.write_text(json.dumps(self.pack.model_dump()), encoding="utf-8")
        self.root = base / "s"
        self.bundle_root = base / "b"

    def common(self) -> list[str]:
        return ["--pack", str(self.pack_file), "--store", str(self.root)]

    def run_args(self, version: int = 1) -> list[str]:
        return ["--run", f.RUN, "--view", f.VIEW, "--version", str(version), *self.common()]

    def next(self, *extra: str) -> int:
        return cli.main(["next", *self.run_args(), "--bundles", str(self.bundle_root), *extra])

    def replay(self, *extra: str) -> int:
        return cli.main(["replay", *self.run_args(), *extra])

    def verify(self) -> int:
        return cli.main(["verify", *self.run_args()])

    def fetch(self, folder: Path) -> int:
        return cli.main(["fetch", str(folder), *self.common()])

    def ingest(self, folder: Path) -> int:
        return cli.main(["ingest", str(folder), *self.common(), "--bundles", str(self.bundle_root),
                         "--claude-version", "test", "--model", "test-model"])  # fmt: skip

    def store(self) -> Store:
        return Store(self.root, f.RUN, self.pack.pack_sha256, f.VIEW, 1)

    def bundles(self) -> list[Path]:
        return sorted(p.parent for p in self.bundle_root.rglob("bundle.json")) if self.bundle_root.exists() else []

    def open_bundles(self) -> list[Path]:
        return [b for b in self.bundles() if not (b / "output.json").exists()]

    def meta(self, folder: Path) -> dict[str, Any]:
        return json.loads((folder / "bundle.json").read_text(encoding="ascii"))  # type: ignore[no-any-return]

    def task(self, folder: Path) -> Any:
        meta = self.meta(folder)
        return parse_task(meta["agent"], json.loads((folder / "task.json").read_text(encoding="ascii")))

    def answer(self, folder: Path, output: Any = None) -> None:
        """A 'session': a valid answer built only from the evidence this task is served."""
        if output is None:
            role, task = self.meta(folder)["agent"], self.task(folder)
            bound = bind_run(RunRequest(run_id=f.RUN, pack_sha256=self.pack.pack_sha256, view=f.VIEW), self.access)
            ledger = ServedLedger()
            ledger.add_task(task)
            tools = EvidenceTools(bound, role, ledger, allowed_sessions=task_scope(task), max_tool_calls=40)
            output = f.BUILDERS[role](task, tools)
        (folder / "output.json").write_text(json.dumps(output), encoding="utf-8")

    def complete(self, writer: Any = None) -> list[list[str]]:
        """Answer every open bundle until nothing is pending. Returns the roles answered per round."""
        assert self.next() == 0
        rounds = []
        for _ in range(12):
            todo = self.open_bundles()
            if not todo:
                return rounds
            rounds.append(sorted(self.meta(b)["agent"] for b in todo))
            for folder in todo:
                (writer or self.answer)(folder)
                assert self.ingest(folder) == 0
        raise AssertionError("did not finish")

    def result(self) -> WorkflowResult:
        ctx = cli.open_context(f.RUN, f.VIEW, pack_file=self.pack_file, root=self.root, version=1)
        return cli.run_pass(ctx).result

    def replay_result(self) -> WorkflowResult:
        out = self.base / f"result-{len(list(self.base.glob('result-*')))}.json"
        assert self.replay("--result", str(out)) == 0
        return WorkflowResult.model_validate_json(out.read_text(encoding="utf-8"))


@pytest.fixture
def demo(tmp_path: Path) -> Demo:
    return Demo(tmp_path)


def by(demo: Demo, role: str, issue: str | None = None, kind: str = "normal") -> Path:
    found = [b for b in demo.bundles() if demo.meta(b)["agent"] == role and demo.meta(b)["issue_id"] == issue
             and demo.meta(b)["attempt_kind"] == kind]  # fmt: skip
    assert len(found) == 1, (role, issue, kind)
    return found[0]


# --- Production order, resume and replay ---


def test_production_runs_agent_1_first_then_each_stage(demo: Demo) -> None:
    rounds = demo.complete()
    assert rounds == [["detection"], ["journey", "journey"], ["root_cause", "root_cause"],
                      ["recommendation", "recommendation"]]  # fmt: skip
    assert len(demo.store().keys("outputs")) == 7


def test_the_first_pass_writes_only_the_detection_bundle(demo: Demo, capsys: pytest.CaptureFixture[str]) -> None:
    assert demo.next() == 0
    assert [demo.meta(b)["agent"] for b in demo.bundles()] == ["detection"]
    assert "Workflow status: incomplete" in capsys.readouterr().out


def test_resume_reuses_outputs_and_writes_no_duplicate_bundles(demo: Demo, capsys: pytest.CaptureFixture[str]) -> None:
    assert demo.next() == 0
    demo.answer(demo.bundles()[0])
    assert demo.ingest(demo.bundles()[0]) == 0
    before = {b: sorted(p.read_bytes() for p in b.rglob("*") if p.is_file()) for b in demo.bundles()}
    pending = demo.store().keys("pending")
    capsys.readouterr()
    assert demo.next() == 0 and demo.next() == 0
    assert "already there" in capsys.readouterr().out
    assert {b: sorted(p.read_bytes() for p in b.rglob("*") if p.is_file()) for b in demo.bundles()} == before
    assert demo.store().keys("pending") == pending
    assert len(demo.store().keys("outputs")) == 1


def test_a_full_replay_uses_the_normal_workflow_within_the_call_ceiling(demo: Demo) -> None:
    demo.complete()
    result = demo.replay_result()
    assert result.status == "awaiting_review" and result.pending == [] and result.failures == []
    assert [i.issue.issue_id for i in result.issues] == ["ISS-001", "ISS-002"]
    assert len(result.calls) == 7 <= 37 and cli.Limits().max_calls == 37
    assert {c.cost_kind for c in result.calls} == {"not_metered"} and result.cost.cost_source == "not_metered"
    assert result.cost.reported_usd is None and "precomputed_outputs" in result.limitations
    assert all(r.status == "proposed" for i in result.issues for r in i.recommendations)
    assert [c.role for c in result.calls][0] == "detection"


def test_replay_matches_the_final_production_pass(demo: Demo) -> None:
    demo.complete()
    final_pass = demo.result()
    replayed = demo.replay_result()
    strip = lambda r: [(c.call_index, c.role, c.issue_id, c.attempt_kind, c.outcome) for c in r.calls]  # noqa: E731
    assert strip(replayed) == strip(final_pass)
    assert replayed.issues == final_pass.issues


def test_replay_of_an_incomplete_store_exits_incomplete(demo: Demo, capsys: pytest.CaptureFixture[str]) -> None:
    assert demo.next() == 0
    assert demo.replay() == cli.INCOMPLETE
    assert "still pending" in capsys.readouterr().err


def test_replay_without_a_store_is_refused(demo: Demo) -> None:
    assert demo.replay() == cli.REFUSED


def test_every_output_records_where_it_came_from(demo: Demo) -> None:
    demo.complete()
    store = demo.store()
    for key in store.keys("outputs"):
        record = store.read("outputs", key) or {}
        assert record["generator"] == {"tool": "interactive Claude Code", "claude_code_version": "test",
                                       "model_id": "test-model", "model_id_source": "operator"}  # fmt: skip
        status = store.read("status", key) or {}
        assert status["status"] == "accepted" and status["independently_verified"] is False
        assert len(status["validator_sha256"]) == 64


# --- Corrections ---


def invalid_journey_for_iss_001(demo: Demo) -> Any:
    def writer(folder: Path) -> None:
        meta = demo.meta(folder)
        if meta["agent"] == "journey" and meta["issue_id"] == "ISS-001" and meta["attempt_kind"] == "normal":
            demo.answer(folder, {"schema_version": "1.0", "run_id": f.RUN})
        else:
            demo.answer(folder)

    return writer


def test_a_rejected_output_gets_a_self_contained_correction_bundle(demo: Demo) -> None:
    writer = invalid_journey_for_iss_001(demo)
    demo.complete(writer)
    first, correction = by(demo, "journey", "ISS-001"), by(demo, "journey", "ISS-001", "correction")
    assert json.loads((correction / "rejected_output.json").read_text()) == {"schema_version": "1.0", "run_id": f.RUN}
    assert json.loads((correction / "correction.json").read_text()) == {"correction_codes": ["invalid_output"]}
    assert (correction / "evidence_1.json").read_bytes() == (first / "evidence_1.json").read_bytes()
    statuses = {demo.meta(b)["attempt_kind"]: demo.store().read("status", demo.meta(b)["key"]) for b in (first, correction)}
    assert (statuses["normal"]["status"], statuses["normal"]["code"]) == ("rejected", "invalid_output")
    assert statuses["correction"]["status"] == "accepted"


def test_the_correction_is_re_presented_identically_on_replay(demo: Demo) -> None:
    demo.complete(invalid_journey_for_iss_001(demo))
    result = demo.replay_result()
    journey = [(c.issue_id, c.attempt_kind, c.outcome) for c in result.calls if c.role == "journey"]
    assert ("ISS-001", "normal", "invalid_output") in journey and ("ISS-001", "correction", "valid") in journey
    assert result.status == "awaiting_review" and len(result.issues[0].journeys) == 1
    assert [(x.stage, x.code) for x in result.failures] == [("journey", "invalid_output")]


def test_a_correction_that_fails_again_leaves_a_gap(demo: Demo) -> None:
    def writer(folder: Path) -> None:
        meta = demo.meta(folder)
        if meta["agent"] == "journey" and meta["issue_id"] == "ISS-001":
            demo.answer(folder, {"schema_version": "1.0"})
        else:
            demo.answer(folder)

    demo.complete(writer)
    result = demo.replay_result()
    assert result.issues[0].gaps[0].code == "agent_failed" and result.issues[1].status == "complete"


# --- Evidence requests ---


def detection_bundle(demo: Demo) -> Path:
    assert demo.next() == 0
    return by(demo, "detection")


def write_requests(folder: Path, requests: list[Any]) -> None:
    (folder / "requests.json").write_text(json.dumps({"requests": requests}), encoding="utf-8")


def metric_requests(demo: Demo, count: int) -> list[dict[str, str]]:
    return [{"tool": "get_metric", "metric_id": m} for m in sorted(f.metric_ids(demo.pack))[:count]]


def test_fetch_records_the_exact_requests_and_replay_reissues_them(demo: Demo) -> None:
    folder = detection_bundle(demo)
    requests = list(reversed(metric_requests(demo, 3)))  # an order that is not sorted: kept as written
    write_requests(folder, requests)
    assert demo.fetch(folder) == 0
    evidence_2 = json.loads((folder / "evidence_2.json").read_text())
    assert [e["call"] for e in evidence_2] == requests
    key = demo.meta(folder)["key"]
    record = demo.store().read("requests", key) or {}
    assert record["requests"] == requests and record["calls_used"] == 4
    demo.complete()
    assert (demo.store().read("outputs", key) or {})["requests"] == requests
    assert demo.replay() == 0


def test_a_changed_request_list_is_refused_after_acceptance(demo: Demo, capsys: pytest.CaptureFixture[str]) -> None:
    folder = detection_bundle(demo)
    write_requests(folder, metric_requests(demo, 2))
    assert demo.fetch(folder) == 0
    write_requests(folder, metric_requests(demo, 3))
    assert demo.fetch(folder) == cli.REFUSED
    assert "different request list" in capsys.readouterr().err
    write_requests(folder, metric_requests(demo, 2))
    assert demo.fetch(folder) == 0  # the same list again is fine (resume)


@pytest.mark.parametrize(("requests", "code"), [
    ([{"tool": "get_metric", "metric_id": "MET-NOPE"}], "unknown_metric"),
    ([{"tool": "get_metric"}], "malformed"),
    ([{"tool": "get_signal_clusters", "offset": 0}], "tool_not_permitted"),
    ([{"tool": "get_session_timeline", "session_id": "SES-ZZZZZZ99", "offset": 0}], "unknown_session"),
])  # fmt: skip
def test_a_bad_request_file_is_refused_whole_and_writes_nothing(demo: Demo, capsys: pytest.CaptureFixture[str],
                                                                requests: list[Any], code: str) -> None:  # fmt: skip
    folder = detection_bundle(demo)
    write_requests(folder, [*metric_requests(demo, 2), *requests])
    assert demo.fetch(folder) == cli.REFUSED
    assert code in capsys.readouterr().err
    assert not (folder / "evidence_2.json").exists() and demo.store().keys("requests") == []


def test_fixed_and_requested_calls_share_one_limit_of_forty(demo: Demo, capsys: pytest.CaptureFixture[str]) -> None:
    folder = detection_bundle(demo)
    fixed = len(json.loads((folder / "evidence_1.json").read_text()))
    assert fixed == 1 and json.loads((folder / "request_options.json").read_text())["calls_left"] == MAX_CALLS - fixed
    write_requests(folder, metric_requests(demo, MAX_CALLS - fixed + 1))
    assert demo.fetch(folder) == cli.REFUSED and "over_limit" in capsys.readouterr().err
    write_requests(folder, metric_requests(demo, MAX_CALLS - fixed))
    assert demo.fetch(folder) == 0
    assert (demo.store().read("requests", demo.meta(folder)["key"]) or {})["calls_used"] == MAX_CALLS


def test_ingest_refuses_requests_that_were_never_fetched(demo: Demo, capsys: pytest.CaptureFixture[str]) -> None:
    folder = detection_bundle(demo)
    write_requests(folder, metric_requests(demo, 1))
    demo.answer(folder)
    assert demo.ingest(folder) == cli.REFUSED and "run fetch first" in capsys.readouterr().err
    assert demo.store().keys("outputs") == []


@pytest.mark.parametrize("content", [None, "not json", "[1, 2]"])
def test_invalid_ingestion_is_refused_and_stores_nothing(demo: Demo, content: str | None) -> None:
    folder = detection_bundle(demo)
    if content is not None:
        (folder / "output.json").write_text(content, encoding="utf-8")
    assert demo.ingest(folder) == cli.REFUSED
    assert demo.store().keys("outputs") == []


def test_a_bundle_without_a_pending_record_is_refused(demo: Demo, tmp_path: Path) -> None:
    folder = detection_bundle(demo)
    meta = demo.meta(folder) | {"key": "0" * 64}
    (folder / "bundle.json").write_text(json.dumps(meta), encoding="ascii")
    demo.answer(folder)
    assert demo.ingest(folder) == cli.REFUSED


# --- Request checks (unit) ---

FIXED = [{"tool": "get_session_timeline", "session_id": "SES-AAAAAA01", "offset": 0, "limit": 100}]


def checked(role: str, requests: list[Any], scope: frozenset[str] | None = None, fixed: list[Any] = FIXED) -> Any:
    return check_requests(role, {"requests": requests}, fixed, metric_ids=frozenset({"MET-A", "MET-B"}),  # type: ignore[arg-type]
                          session_ids=frozenset({"SES-AAAAAA01", "SES-BBBBBB02"}), scope=scope)  # fmt: skip


@pytest.mark.parametrize(("role", "requests", "scope", "code"), [
    ("detection", [{"tool": "get_metric", "metric_id": "MET-A"}] * 2, None, "duplicate"),
    ("journey", [{"tool": "get_session_timeline", "session_id": "SES-AAAAAA01"}], frozenset({"SES-AAAAAA01"}), "duplicate"),
    ("journey", [{"tool": "get_session_timeline", "session_id": "SES-BBBBBB02"}], frozenset({"SES-AAAAAA01"}),
     "session_not_in_task"),
    ("recommendation", [{"tool": "get_session_timeline", "session_id": "SES-AAAAAA01"}], None, "tool_not_permitted"),
    ("detection", [{"tool": "drop_table"}], None, "tool_not_permitted"),
    ("detection", [{"tool": "get_metric", "metric_id": "MET-A", "run_id": "RUN-X"}], None, "malformed"),
    ("detection", [{"tool": "get_session_timeline", "session_id": "SES-AAAAAA01", "offset": -1}], None, "malformed"),
    ("detection", ["get_metric"], None, "malformed"),
    ("detection", [{"tool": "get_metric", "metric_id": "MET-C"}], None, "unknown_metric"),
    ("detection", [{"tool": "get_session_timeline", "session_id": "SES-CCCCCC03"}], None, "unknown_session"),
])  # fmt: skip
def test_request_checks(role: str, requests: list[Any], scope: Any, code: str) -> None:
    with pytest.raises(RequestRefused) as refused:
        checked(role, [{"tool": "get_metric", "metric_id": "MET-B"}, *requests], scope)
    assert code in refused.value.codes


def test_request_checks_count_the_fixed_calls() -> None:
    many = [{"tool": "get_session_timeline", "session_id": "SES-AAAAAA01", "offset": n} for n in range(100, 4000, 100)]
    assert len(checked("detection", many)) == 39  # 1 fixed + 39 requested = 40
    with pytest.raises(RequestRefused, match="over_limit"):
        checked("detection", [*many, {"tool": "get_metric", "metric_id": "MET-A"}])
    for bad in (None, [], {"requests": "x"}, {"requests": [], "extra": 1}):
        with pytest.raises(RequestRefused, match="malformed"):
            check_requests("detection", bad, FIXED, metric_ids=frozenset(), session_ids=frozenset(), scope=None)


def test_the_facade_itself_stops_at_forty_calls(demo: Demo) -> None:
    bound = bind_run(RunRequest(run_id=f.RUN, pack_sha256=demo.pack.pack_sha256, view=f.VIEW), demo.access)
    tools = EvidenceTools(bound, "detection", ServedLedger(), allowed_sessions=None, max_tool_calls=40)
    task = cli.parse_task("detection", {"run_id": f.RUN, "cluster_ids": [], "metric_ids": [], "max_issues": 1})
    fixed = fixed_fetch("detection", task, tools)
    metrics = [{"tool": "get_metric", "metric_id": m} for m in sorted(f.metric_ids(demo.pack))]
    with pytest.raises(ToolError, match="tool_limit"):
        requested_fetch(tools, metrics[: 41 - len(fixed)])


# --- Pending work, the collector and its cross-check ---


def test_concurrent_pending_pipelines_keep_separate_work(demo: Demo) -> None:
    assert demo.next() == 0
    demo.answer(demo.bundles()[0])
    assert demo.ingest(demo.bundles()[0]) == 0
    ctx = cli.open_context(f.RUN, f.VIEW, pack_file=demo.pack_file, root=demo.root, version=1)
    p = cli.run_pass(ctx)
    works = sorted(p.collector.pending.values(), key=lambda w: w.issue_id or "")
    assert [(w.role, w.issue_id) for w in works] == [("journey", "ISS-001"), ("journey", "ISS-002")]
    assert len({w.key for w in works}) == 2 and cli.cross_check(p.collector, p.result) == []
    for work in works:
        task = parse_task("journey", json.loads(work.task_json))
        served = {e["call"]["session_id"] for e in json.loads(work.evidence_json)}
        assert served == task.session_ids  # its own sessions only, every one of them
        assert task.issue.issue_id == work.issue_id


def test_the_collector_accepts_an_identical_entry_and_refuses_a_different_one() -> None:
    collector = PendingCollector()
    work = PendingWork(key="a" * 64, role="journey", issue_id="ISS-001", attempt_kind="normal", correction_codes=None,
                       preimage_json="{}", task_json="{}", evidence_json="[]", evidence_sha256="b" * 64, calls_used=0)  # fmt: skip
    collector.add(work)
    collector.add(work)
    with pytest.raises(ValueError):
        collector.add(PendingWork(**(work.__dict__ | {"evidence_sha256": "c" * 64})))
    assert list(collector.pending) == ["a" * 64]


def test_a_failed_cross_check_writes_no_bundles(demo: Demo, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "cross_check", lambda collector, result: ["pending in the result only: test"])
    assert demo.next() == cli.INTEGRITY
    assert demo.bundles() == [] and demo.store().keys("pending") == []


def test_the_cross_check_notices_a_missing_or_extra_entry(demo: Demo) -> None:
    assert demo.next() == 0
    ctx = cli.open_context(f.RUN, f.VIEW, pack_file=demo.pack_file, root=demo.root, version=1)
    p = cli.run_pass(ctx)
    assert cli.cross_check(p.collector, p.result) == []
    assert cli.cross_check(PendingCollector(), p.result) != []
    assert cli.cross_check(p.collector, p.result.model_copy(update={"pending": []})) != []


def test_an_aborted_run_writes_no_bundles(demo: Demo, monkeypatch: pytest.MonkeyPatch) -> None:
    real = cli.run_workflow

    async def aborted(*args: Any, **kwargs: Any) -> Any:
        result = await real(*args, **kwargs)
        raise WorkflowAborted(result, ())

    monkeypatch.setattr(cli, "run_workflow", aborted)
    assert demo.next() == cli.FAILED
    assert demo.bundles() == [] and demo.store().keys("pending") == []


# --- Integrity: stored outputs only answer exactly their own task ---


def stored_agent(demo: Demo, data: StoredData, collector: PendingCollector, **identity: Any) -> StoredOutputAgent:
    ctx = cli.open_context(f.RUN, f.VIEW, pack_file=demo.pack_file, root=demo.root, version=1)
    fields = {"run_id": f.RUN, "pack_sha256": demo.pack.pack_sha256, "view": f.VIEW, "versions": ctx.versions} | identity
    return StoredOutputAgent("detection", data, collector, RunIdentity(**fields))


def call(demo: Demo, agent: StoredOutputAgent) -> Any:
    bound = bind_run(RunRequest(run_id=f.RUN, pack_sha256=demo.pack.pack_sha256, view=f.VIEW), demo.access)
    tools = EvidenceTools(bound, "detection", ServedLedger(), allowed_sessions=None, max_tool_calls=40)
    task = cli.parse_task("detection", {"run_id": f.RUN, "cluster_ids": [], "metric_ids": [], "max_issues": 1})
    return asyncio.run(agent.run(task, tools, None))


def one_output(demo: Demo) -> tuple[StoredData, dict[str, Any]]:
    demo.complete()
    data = demo.store().load()
    ctx = cli.open_context(f.RUN, f.VIEW, pack_file=demo.pack_file, root=demo.root, version=1)
    task = cli.parse_task("detection", {"run_id": f.RUN, "cluster_ids": [], "metric_ids": [], "max_issues": 1})
    image = preimage("detection", task, None, run_id=f.RUN, pack_sha256=demo.pack.pack_sha256, view=f.VIEW,
                     versions=ctx.versions)  # fmt: skip
    record = thawed(next(iter(data.outputs.values()))) | {"key": task_key(image), "preimage": image}
    return data, record


def with_output(data: StoredData, record: dict[str, Any]) -> StoredData:
    return StoredData(outputs={record["key"]: frozen(record)}, requests={}, pending={}, status={})


def test_a_stored_output_is_returned_only_for_its_exact_identity(demo: Demo) -> None:
    data, record = one_output(demo)
    record["evidence_sha256"] = cli.evidence_sha256([])  # placeholder, replaced below
    collector = PendingCollector()
    agent = stored_agent(demo, with_output(data, record), collector)
    with pytest.raises(AgentCallError) as raised:
        call(demo, agent)  # the evidence hash is wrong: integrity, not a returned output
    assert raised.value.kind == "integrity" and collector.integrity
    for change in ({"run_id": "RUN-OTHER"}, {"view": "valid_only"}, {"pack_sha256": "f" * 64}):
        collector = PendingCollector()
        with pytest.raises(AgentCallError) as raised:
            call(demo, stored_agent(demo, with_output(data, record), collector, **change))
        assert raised.value.kind == "pending"  # a different identity is a different key: never reused


def test_a_stored_preimage_that_differs_is_an_integrity_failure(demo: Demo) -> None:
    data, record = one_output(demo)
    record["preimage"] = record["preimage"] | {"view": "valid_only"}  # stored under the right key, wrong identity
    collector = PendingCollector()
    with pytest.raises(AgentCallError) as raised:
        call(demo, stored_agent(demo, with_output(data, record), collector))
    assert raised.value.kind == "integrity" and collector.integrity[0][1] == "stored output identity differs"


def tamper(store: Store, kind: str, key: str, change: Any) -> None:
    path = store.folder / kind / f"{key[:32]}.json"
    record = json.loads(path.read_text(encoding="ascii"))
    change(record)
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="ascii")
    store.write_manifest()  # as if the manifest were regenerated too: only replay can notice


def test_changed_evidence_fails_replay_as_integrity(demo: Demo, capsys: pytest.CaptureFixture[str]) -> None:
    demo.complete()
    store = demo.store()
    key = demo.meta(by(demo, "journey", "ISS-002"))["key"]
    tamper(store, "outputs", key, lambda r: r.update({"evidence_sha256": "0" * 64}))
    assert demo.verify() == 0  # consistent files: only the replay's rebuilt evidence shows the difference
    assert demo.replay() == cli.INTEGRITY
    err = capsys.readouterr()
    assert "evidence differs" in err.err and "integrity_error" in err.out and "agent_error" not in err.out


def test_reordered_requests_fail_replay_as_integrity(demo: Demo, capsys: pytest.CaptureFixture[str]) -> None:
    folder = detection_bundle(demo)
    write_requests(folder, metric_requests(demo, 3))
    assert demo.fetch(folder) == 0
    demo.complete()
    assert demo.replay() == 0
    key = demo.meta(folder)["key"]
    for kind in ("requests", "outputs"):
        tamper(demo.store(), kind, key, lambda r: r.update({"requests": list(reversed(r["requests"]))}))
    assert demo.verify() == 0
    assert demo.replay() == cli.INTEGRITY
    assert "evidence differs" in capsys.readouterr().err


def test_a_status_that_disagrees_with_validation_refuses_replay(demo: Demo, capsys: pytest.CaptureFixture[str]) -> None:
    demo.complete()
    key = demo.meta(by(demo, "root_cause", "ISS-001"))["key"]
    tamper(demo.store(), "status", key, lambda r: r.update({"status": "rejected", "code": "invalid_output"}))
    assert demo.replay() == cli.INTEGRITY
    assert "recorded rejected, now accepted" in capsys.readouterr().err


def test_a_different_pack_finds_no_store(demo: Demo, tmp_path: Path) -> None:
    demo.complete()
    other = f.pack()
    changed = other.model_dump()
    changed["run"] = changed["run"] | {"events": changed["run"]["events"] + 1}
    from backend.analysis.hashing import pack_hash

    changed["pack_sha256"] = pack_hash(changed)
    demo.pack_file.write_text(json.dumps(changed), encoding="utf-8")
    assert demo.replay() == cli.REFUSED  # a different pack hash names a different store folder
