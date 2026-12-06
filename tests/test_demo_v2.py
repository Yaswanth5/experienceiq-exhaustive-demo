"""Demo V2: plan, review log, ranking, scorer, catalogue and isolation. No browser, no server."""

import ast
import json
import re
from pathlib import Path
from typing import Any

import pytest

from backend.demo_v2 import catalogue, plan, review, score

ROOT = Path(__file__).resolve().parents[1]
SITE_SRC = ROOT / "frontend" / "site" / "src"


# --- The plan ---


def test_plan_is_70_units_and_deterministic() -> None:
    units = plan.build_units()
    assert units == plan.build_units()
    assert len(units) == 70
    assert plan.check_units(units) == []
    roles = [u.role for u in units]
    assert (roles.count("problem"), roles.count("normal"), roles.count("lookalike"), roles.count("baseline")) == (24, 24, 12, 10)
    assert sum(u.device == "desktop" for u in units) == 31
    assert {u.device for u in units if u.scenario == "P5"} == {"mobile"}
    assert sum(u.scenario == "P5" for u in units) == 8


def test_smoke_is_a_strict_subset_with_the_same_seeds() -> None:
    units = plan.build_units()
    smoke = plan.smoke_units(units)
    assert len(smoke) == 14
    assert set(smoke) < set(units)
    assert {u.scenario for u in smoke} == {"P1", "P2", "P3", "P4", "P5", "P6", "L2", "B"}


def test_the_plan_checks_catch_mismatched_pairs() -> None:
    units = plan.build_units()
    broken = [u if u.unit_id != "P1-pair1-normal" else plan.Unit(**{**u.__dict__, "seed": 1}) for u in units]
    assert any("differ" in p for p in plan.check_units(broken))


def test_the_stored_plan_is_the_built_plan() -> None:
    document, units = plan.load_plan(plan.PLAN_FILE)
    assert units == plan.build_units()
    assert document["plan_sha256"] == plan.plan_document(units)["plan_sha256"]


def test_a_changed_plan_file_is_refused(tmp_path: Path) -> None:
    document = json.loads(plan.PLAN_FILE.read_text(encoding="utf-8"))
    document["units"][0]["role"] = "baseline" if document["units"][0]["role"] != "baseline" else "problem"
    changed = tmp_path / "plan.json"
    changed.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(ValueError, match="changed"):
        plan.load_plan(changed)


# --- The review log ---

REC = {"title": "Show loading feedback", "impact_level": 4, "effort_level": 2}


def _approve(path: Path, improvement: str | None = "loading_feedback", decision: str = "approve", rec_id: str = "REC-1") -> None:
    review.append_decision(workflow_sha256="a" * 64, recommendation_id=rec_id, recommendation=REC,
                           decision=decision, improvement=improvement, note="ok", path=path)  # fmt: skip


def test_decisions_chain_and_the_newest_counts(tmp_path: Path) -> None:
    log = tmp_path / "decisions.jsonl"
    _approve(log)
    _approve(log, None, "reject")
    entries = review.read_log(log)
    assert [e["seq"] for e in entries] == [1, 2]
    assert entries[1]["prev_sha256"] == entries[0]["line_sha256"]
    assert review.latest_decisions(entries)["REC-1"]["decision"] == "reject"
    assert all(e["reviewer"] == "reviewer" for e in entries)


@pytest.mark.parametrize("damage", ["edit", "delete_first", "swap", "blank"])
def test_any_change_to_the_log_is_refused(tmp_path: Path, damage: str) -> None:
    log = tmp_path / "decisions.jsonl"
    _approve(log)
    _approve(log, rec_id="REC-2")
    lines = log.read_text(encoding="utf-8").splitlines()
    if damage == "edit":
        lines[0] = lines[0].replace('"approve"', '"reject"')
    elif damage == "delete_first":
        lines = lines[1:]
    elif damage == "swap":
        lines = [lines[1], lines[0]]
    else:
        lines.insert(1, "")
    log.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(review.LogError):
        review.read_log(log)


def test_only_approvals_name_an_improvement(tmp_path: Path) -> None:
    log = tmp_path / "decisions.jsonl"
    with pytest.raises(review.LogError):
        _approve(log, None)
    with pytest.raises(review.LogError):
        _approve(log, "loading_feedback", "reject")
    with pytest.raises(review.LogError):
        _approve(log, "something_else")
    _approve(log, review.NOT_IN_DEMO)
    assert not log.read_text(encoding="utf-8").count("something_else")


def test_only_approved_improvements_for_the_current_result_switch_on(tmp_path: Path) -> None:
    log, workflow = tmp_path / "decisions.jsonl", tmp_path / "workflow.json"
    workflow.write_text("{}", encoding="utf-8")
    current = review.sha256_bytes(workflow.read_bytes())
    for rec_id, improvement, decision in [("R1", "loading_feedback", "approve"), ("R2", "name_search", "approve"),
                                          ("R3", None, "needs_evidence"), ("R4", review.NOT_IN_DEMO, "approve")]:  # fmt: skip
        review.append_decision(workflow_sha256=current, recommendation_id=rec_id, recommendation=REC, decision=decision,
                               improvement=improvement, note="", path=log)  # fmt: skip
    review.append_decision(workflow_sha256=current, recommendation_id="R2", recommendation=REC, decision="reject",
                           improvement=None, note="changed my mind", path=log)  # fmt: skip
    review.append_decision(workflow_sha256="b" * 64, recommendation_id="R5", recommendation=REC, decision="approve",
                           improvement="keep_selection", note="older result", path=log)  # fmt: skip
    assert review.approved_improvements(log, workflow) == ["loading_feedback"]
    assert review.approved_improvements(log, tmp_path / "absent.json") == []


def test_ranking_shows_its_factors() -> None:
    pack = {"views": [{"view": "all_observed", "session_ids": [f"S{i}" for i in range(10)],
                       "clusters": [{"cluster_id": "C1", "hits": [{"session_id": "S1"}, {"session_id": "S2"}]}]}]}  # fmt: skip
    rec = {"title": "t", "impact_level": 4, "effort_level": 2, "hypothesis_status": "supported"}
    workflow = {"issues": [{"issue": {"issue_id": "ISS-1", "cluster_ids": ["C1"], "severity": "medium"},
                            "recommendations": [{"recommendation_id": "REC-1", "recommendation": rec}]}]}  # fmt: skip
    [ranked] = review.rank(workflow, pack)
    assert (ranked.reach, ranked.sessions) == (0.2, 2)
    assert ranked.score == pytest.approx(0.2 * 2.0 * 1.0 * 4 / 2)


# --- The scorer ---


def _unit(unit_id: str, scenario: str, role: str, session: str, goal: bool = True) -> dict[str, Any]:
    return {"unit_id": unit_id, "scenario": scenario, "role": role, "session_id": session, "device": "desktop",
            "seen": {"goal": goal}}  # fmt: skip


def test_scorer_separates_problems_controls_and_lookalikes() -> None:
    units = [_unit("P2-pair1-problem", "P2", "problem", "S1"), _unit("P2-pair1-normal", "P2", "normal", "S2"),
             _unit("L2-desktop", "L2", "lookalike", "S3"), _unit("B-01", "B", "baseline", "S4")]  # fmt: skip
    hit = lambda s: {"rule_id": "S02", "status": "hit", "session_id": s, "evidence_ids": [f"EV:{s}:000001"]}  # noqa: E731
    pack = {"run": {"run_id": "RUN-A"}, "pack_sha256": "p", "evidence": [{"evidence_id": "EV:S1:000001"}],
            "views": [{"view": "all_observed", "session_ids": ["S1", "S2", "S3", "S4"],
                       "clusters": [{"cluster_id": "CL-financials-unknown-S02", "session_count": 2,
                                     "hits": [hit("S1"), hit("S3")]}]}]}  # fmt: skip
    report = {"run_id": "RUN-A", "label": "t", "release": "1.0", "improvements": [], "plan_sha256": "x", "units": units}
    result = score.score_run(report, pack)
    p2 = result["simulation"]["problems"]["P2"]
    assert p2["problem_sessions_with_rule"] == {"S02": 1} and p2["normal_sessions_with_rule"] == {"S02": 0}
    assert result["simulation"]["lookalikes"]["L2"]["as_expected"]
    assert result["simulation"]["baseline_clean"]
    [cluster] = result["clusters"]
    assert cluster["contaminated_by"] == ["L2:lookalike"] and cluster["mainly_planted"]
    workflow = {"issues": [{"issue": {"title": "Ignored tab", "cluster_ids": ["CL-financials-unknown-S02"]},
                            "recommendations": [], "journeys": [{"evidence_ids": ["EV:S1:000001", "EV:S9:000001"]}]}]}  # fmt: skip
    agents = score.score_run(report, pack, workflow)["agent_level"]
    assert agents["planted_covered"] == ["P2"]
    assert agents["evidence_ids_not_in_pack"] == 1
    with pytest.raises(ValueError):
        score.score_run(report | {"run_id": "RUN-B"}, pack)


# --- Inventory and catalogue ---


def test_inventory_sources_exist_and_cover_every_tracked_element() -> None:
    for item in catalogue.INVENTORY:
        path = item["source"].split(" ")[0]
        assert (ROOT / path).is_file(), path
    listed = " ".join(i["interaction"] + " " + i["events"] for i in catalogue.INVENTORY)
    tracked = set()
    for file in SITE_SRC.rglob("*.ts*"):
        tracked |= set(re.findall(r'data-track-id="([\w.]+)"', file.read_text(encoding="utf-8")))
    tracked |= {"nav.home", "nav.financials", "nav.help"}  # set in routes.ts
    prefixes = {t.rsplit(".", 1)[0] if t.startswith("fin.") else t for t in tracked}
    missing = [t for t in prefixes if t not in listed]
    assert missing == []
    ids = [i["id"] for i in catalogue.INVENTORY]
    assert len(ids) == len(set(ids))


def test_catalogue_counts_only_executed_scenarios_as_covered() -> None:
    for entry in catalogue.CATALOGUE:
        for code in entry.get("scenarios", []):
            assert code in plan.PROBLEMS or code in plan.LOOKALIKES
        if entry["status"] == "executed":
            assert entry.get("scenarios"), entry["class"]
        assert set(entry["inventory"]) <= {i["id"] for i in catalogue.INVENTORY}
    executed = {c for e in catalogue.CATALOGUE if e["status"] == "executed" for c in e["scenarios"]}
    assert executed == set(plan.PROBLEMS) | set(plan.LOOKALIKES)


# --- Isolation: hidden V2 data never reaches agents or the analysis ---

AGENT_SIDE = ["backend/analysis", "backend/orchestration", "backend/precomputed", "backend/tracking"]


def test_agent_side_code_never_imports_demo_v2() -> None:
    for folder in AGENT_SIDE:
        for file in (ROOT / folder).rglob("*.py"):
            tree = ast.parse(file.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else (
                    [node.module or ""] if isinstance(node, ast.ImportFrom) else [])  # fmt: skip
                assert not any(n.startswith("backend.demo_v2") for n in names), file


def test_hidden_words_never_reach_the_site_or_its_events() -> None:
    hidden = set(plan.PROBLEMS) | set(plan.LOOKALIKES) | {"problem", "lookalike", "baseline", "pair1", plan.MASTER_SEED}
    contract = (SITE_SRC / "tracker" / "contract.json").read_text(encoding="utf-8")
    vocabulary = (ROOT / "backend" / "tracking" / "vocabulary.py").read_text(encoding="utf-8")
    for word in hidden:
        pattern = re.compile(rf"\b{re.escape(word)}\b", re.IGNORECASE)
        assert not pattern.search(contract), word
        assert not pattern.search(vocabulary), word


@pytest.mark.parametrize("pack", sorted((ROOT / "demo" / "v2" / "evidence").glob("*.json")), ids=lambda p: p.name)
def test_v2_packs_hold_no_hidden_plan_data(pack: Path) -> None:
    text = pack.read_text(encoding="utf-8")
    for word in [*plan.PROBLEMS, *plan.LOOKALIKES]:
        assert not re.search(rf'"{word}"|\b{word}-pair|\b{word}-(desktop|mobile)\b', text), word
    for word in ("pair_id", "unit_id", "lookalike", plan.MASTER_SEED, "mobile_notice", "loading_feedback",
                 "keep_selection", "name_search", "notice_in_flow"):  # fmt: skip
        assert word not in text, word


# --- The review dashboard ---


@pytest.fixture
def dashboard_url() -> Any:
    import threading

    from backend.demo_v2 import dashboard

    server = dashboard.serve(0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}", server.server_address
    finally:
        server.shutdown()
        server.server_close()


def test_dashboard_pages_render_and_listen_on_localhost_only(dashboard_url: Any) -> None:
    import httpx

    from backend.demo_v2 import dashboard

    url, address = dashboard_url
    assert address[0] == "127.0.0.1"
    with httpx.Client(trust_env=False, timeout=30) as client:
        for path in dashboard.PAGES:
            page = client.get(url + path)
            assert page.status_code == 200, path
            assert "ExperienceIQ" in page.text and "<script" not in page.text
        assert client.get(url + "/nowhere").status_code == 404
        foreign = client.post(url + "/decide", data={"decision": "approve"}, headers={"Origin": "http://evil.example"})
        assert foreign.status_code == 403
        stale = client.post(url + "/decide", data={"decision": "approve", "workflow_sha256": "0" * 64,
                                                   "recommendation_id": "REC-X", "note": "x"})  # fmt: skip
        assert stale.status_code in (400, 403)


# --- The before/after comparison ---


def _runs(after_fires: bool, normal_after_fires: bool = False, goal_after: bool = True, pairs: int = 4) -> Any:
    from backend.demo_v2 import compare

    def build(release: str, fires: bool, normal_fires: bool, goal: bool) -> tuple[dict[str, Any], dict[str, Any]]:
        units, hits, quality = [], [], []
        for n in range(1, pairs + 1):
            for role in ("problem", "normal"):
                sid = f"SES-{release[-1]}{n}{role[0].upper()}"
                seen = {"stressor_requests_held": 1, "goal": goal if role == "problem" else True}
                units.append({"unit_id": f"P1-pair{n}-{role}", "scenario": "P1", "role": role, "pair_id": f"P1-pair{n}",
                              "session_id": sid, "status": "completed", "end_reason": "completed", "seen": seen})  # fmt: skip
                quality.append({"session_id": sid, "quality": "valid"})
                if (role == "problem" and fires) or (role == "normal" and normal_fires):
                    hits.append({"rule_id": "S08", "status": "hit", "session_id": sid})
        report = {"run_id": f"RUN-{release}", "label": f"release-{release}", "release": release, "plan_sha256": "x",
                  "improvements": ["loading_feedback"] if release == "1.1" else [], "units": units}  # fmt: skip
        pack = {"pack_sha256": release, "quality": {"sessions": quality, "valid": len(quality), "incomplete": 0, "invalid": 0, "no_events": 0},
                "views": [{"view": "all_observed", "clusters": [{"cluster_id": "C", "hits": hits}]}]}  # fmt: skip
        return report, pack

    result = compare.compare(build("1.0", True, False, False), build("1.1", after_fires, normal_after_fires, goal_after))
    return {r["code"]: r for r in result["rows"]}["P1"]


def test_comparison_needs_more_than_a_silent_signal() -> None:
    assert _runs(after_fires=False)["verdict"] == "improved"
    assert _runs(after_fires=True)["verdict"] == "persisted"
    assert _runs(after_fires=False, normal_after_fires=True)["verdict"] == "worse"
    assert _runs(after_fires=False, pairs=3)["verdict"] == "insufficient"


# --- The submission report ---


def test_report_says_pending_instead_of_inventing_results() -> None:
    from backend.demo_v2 import report

    text = report.build_markdown()
    if not report.review.read_log():
        assert "No decision has been recorded. Nothing has been approved." in text
    if not (report.DEMO_DIR / "comparison" / "comparison.json").exists():
        assert "Release 1.1: pending human approval." in text
    if report.workflow()[0] is None:
        assert "No fixture or placeholder output is used in its place." in text
    page = report.to_html("# T\n\n| a | b |\n|---|---|\n| <x> | `c` |\n\n- one\n- two")
    assert "&lt;x&gt;" in page and "<code>c</code>" in page and "<li>two</li>" in page


# --- The agent operator prompt ---


def test_operator_prompt_names_every_restricted_word_and_nothing_hidden() -> None:
    import re

    from backend.demo_v2 import agent_sessions as a
    from backend.orchestration import validation as v

    listed = a.RESTRICTED_WORDS + ", " + a.CAUSE_ONLY_WORDS
    for pattern in (*v.PROOF_WORDS, *v.COMPARISON_WORDS, *v.REVENUE_WORDS, *v.CAUSE_WORDS):
        assert re.search(r"(?i)(?<![A-Za-z0-9])(?:" + pattern + r")(?![A-Za-z0-9])", listed), pattern
    assert a.STYLE_RULES not in a.prompt_for(3) and a.STYLE_RULES in a.prompt_for(4)
    for hidden in ("planted", "scenario", "persona", "look-alike", "lookalike", "stressor", "answer key", "P1 ", "P5"):
        assert hidden.lower() not in a.prompt_for(4).lower()


def test_correction_diagnosis_reads_only_the_rejected_answer() -> None:
    from backend.demo_v2.agent_sessions import diagnose

    found = diagnose("detection", {"run_id": "RUN-X", "claims": [], "issues": [], "dismissed": [], "limitations": ["Income was certainly due to one thing"]})
    text = " ".join(found)
    assert "Income" in text and "certainly" in text and "due to" in text and "one" in text


def test_dashboard_decisions_need_an_explicit_change_and_go_to_the_log(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                                        dashboard_url: Any) -> None:  # fmt: skip
    import functools
    import re

    import httpx

    from backend.demo_v2 import review

    if not review.WORKFLOW.exists():
        pytest.skip("no replayed workflow result yet")
    log = tmp_path / "decisions.jsonl"
    real = review.DECISIONS
    monkeypatch.setattr(review, "append_decision", functools.partial(review.append_decision, path=log))
    original_read = review.read_log
    monkeypatch.setattr(review, "read_log", lambda *_a, **_k: original_read(log))
    url, _ = dashboard_url
    real_before = real.read_bytes() if real.exists() else None
    with httpx.Client(trust_env=False, timeout=30) as client:
        page = client.get(url + "/recommendations").text
        sha = re.search(r'name="workflow_sha256" value="([0-9a-f]{64})"', page).group(1)
        rec = re.search(r'name="recommendation_id" value="(REC-\d+)"', page).group(1)
        form = {"workflow_sha256": sha, "recommendation_id": rec, "note": "test"}
        refused = client.post(url + "/decide", data=form | {"decision": "approve", "improvement": ""})
        assert refused.status_code == 400 and not log.exists()  # approving needs an explicit change
        recorded = client.post(url + "/decide", data=form | {"decision": "needs_evidence", "improvement": ""})
        assert recorded.status_code in (200, 303)
    entries = original_read(log)
    assert [(x["recommendation_id"], x["decision"], x["improvement"]) for x in entries] == [(rec, "needs_evidence", None)]
    assert (real.read_bytes() if real.exists() else None) == real_before  # the real log is never touched
