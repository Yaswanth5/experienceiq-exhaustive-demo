"""The offline answer-key scorer for demo V2. Hidden data: never part of any agent's input.

It reads the hidden plan and run report (which visit played which role) together with an
evidence pack, and, when they exist, the agents' replayed workflow result. It runs only after
the agent outputs are stored, and writes only under demo/v2/evaluation/.

Three questions are kept apart:
1. Simulation check: did each planted cause produce its expected signal, and only there?
2. Rule-level detection: do the pack's clusters separate planted problems from look-alikes?
3. Agent-level evaluation: which planted problems did the agents' issues cover, which did they miss,
   and do their evidence references exist? A validator-accepted output is not thereby correct.
"""

import argparse
import json
import sys
from collections import Counter, defaultdict
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from backend.demo_v2.plan import DEMO_DIR, LOOKALIKES, PLAN_FILE, PROBLEMS, load_plan

EVALUATION_DIR = DEMO_DIR / "evaluation"
VIEW = "all_observed"
EXPECTED_LOOKALIKE_RULES = {"L2": {"S02"}}  # a known false-positive path; every other look-alike: none


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def hits_by_session(pack: dict[str, Any], view: str = VIEW) -> dict[str, list[dict[str, Any]]]:
    found: dict[str, list[dict[str, Any]]] = defaultdict(list)
    chosen = next(v for v in pack["views"] if v["view"] == view)
    for cluster in chosen["clusters"]:
        for hit in cluster["hits"]:
            found[hit["session_id"]].append(hit | {"cluster_id": cluster["cluster_id"]})
    return found


def _rate(part: int, whole: int) -> float | None:
    return round(part / whole, 3) if whole else None


def score_run(report: dict[str, Any], pack: dict[str, Any], workflow: dict[str, Any] | None = None) -> dict[str, Any]:
    if report["run_id"] != pack["run"]["run_id"]:
        raise ValueError("the report and the pack are for different runs")
    hits = hits_by_session(pack)
    units = report["units"]
    fired = {u["unit_id"]: sorted({h["rule_id"] for h in hits.get(u["session_id"], []) if h["status"] == "hit"})
             for u in units}  # fmt: skip

    # 1. Simulation check, per planted problem.
    problems = {}
    for code, about in PROBLEMS.items():
        primary = about["rules"][0]
        rows = {role: [u for u in units if u["scenario"] == code and u["role"] == role] for role in ("problem", "normal")}
        problems[code] = {
            "name": about["name"],
            "page": about["page"],
            "expected_rules": about["rules"],
            "problem_sessions": len(rows["problem"]),
            "problem_sessions_with_rule": {r: sum(r in fired[u["unit_id"]] for u in rows["problem"]) for r in about["rules"]},
            "normal_sessions_with_rule": {r: sum(r in fired[u["unit_id"]] for u in rows["normal"]) for r in about["rules"]},
            "reproduced": sum(primary in fired[u["unit_id"]] for u in rows["problem"]) >= 3,
            "clean_controls": all(primary not in fired[u["unit_id"]] for u in rows["normal"]),
            "other_rules_in_normal_sessions": sorted({r for u in rows["normal"] for r in fired[u["unit_id"]]}),
            "goal_reached": {role: sum(bool(u["seen"].get("goal")) for u in rows[role]) for role in rows},
            "devices": dict(Counter(u["device"] for u in rows["problem"])),
        }  # fmt: skip

    # Look-alikes and baseline visits.
    lookalikes = {}
    for code, about in LOOKALIKES.items():
        rows = [u for u in units if u["scenario"] == code]
        expected = EXPECTED_LOOKALIKE_RULES.get(code, set())
        rules = sorted({r for u in rows for r in fired[u["unit_id"]]})
        lookalikes[code] = {"name": about["name"], "expected": about["expect"], "rules_fired": rules,
                            "as_expected": set(rules) == expected,
                            "by_session": {u["unit_id"]: fired[u["unit_id"]] for u in rows}}  # fmt: skip
    baseline = {u["unit_id"]: fired[u["unit_id"]] for u in units if u["scenario"] == "B"}

    # 2. Rule-level detection: what each cluster holds, by hidden role.
    chosen = next(v for v in pack["views"] if v["view"] == VIEW)
    by_session = {u["session_id"]: u for u in units}
    clusters = []
    for cluster in chosen["clusters"]:
        members = Counter()
        for hit in cluster["hits"]:
            if hit["status"] != "hit":
                continue
            u = by_session[hit["session_id"]]
            members[f"{u['scenario']}:{u['role']}"] += 1
        planted = sum(n for k, n in members.items() if k.endswith(":problem"))
        total = sum(members.values())
        clusters.append({"cluster_id": cluster["cluster_id"], "session_count": cluster["session_count"],
                         "hits": total, "planted_problem_hits": planted, "members": dict(members),
                         "contaminated_by": sorted(k for k in members if not k.endswith(":problem")),
                         "mainly_planted": total > 0 and planted / total >= 0.5})  # fmt: skip
    patterns = {code: f"CL-{about['page']}-unknown-{about['rules'][0]}" for code, about in PROBLEMS.items()}
    present = {c["cluster_id"]: c for c in clusters}
    found_patterns = {code: cid in present and present[cid]["planted_problem_hits"] > 0 for code, cid in patterns.items()}
    rule_level = {
        "planted_patterns": patterns,
        "recall": _rate(sum(found_patterns.values()), len(patterns)),
        "precision": _rate(sum(c["mainly_planted"] for c in clusters), len(clusters)),
        "found": found_patterns,
        "clusters_not_mainly_planted": [c["cluster_id"] for c in clusters if not c["mainly_planted"]],
    }  # fmt: skip

    result = {
        "about": "Offline evaluation against the hidden answer key. Agents never see this file.",
        "run_id": report["run_id"], "label": report["label"], "release": report["release"],
        "improvements": report["improvements"], "plan_sha256": report["plan_sha256"],
        "pack_sha256": pack["pack_sha256"],
        "simulation": {"problems": problems, "lookalikes": lookalikes, "baseline_rules_fired": baseline,
                       "baseline_clean": all(not r for r in baseline.values())},
        "rule_level_detection": rule_level,
        "clusters": clusters,
        "devices": {d: dict(Counter(f"{u['scenario']}:{u['role']}" for u in units if u["device"] == d))
                    for d in ("desktop", "mobile")},
        "agent_level": score_agents(workflow, pack, clusters, patterns) if workflow else
        {"status": "not_available", "note": "No replayed agent workflow result was given."},
    }  # fmt: skip
    return result


def score_agents(workflow: dict[str, Any], pack: dict[str, Any], clusters: list[dict[str, Any]],
                 patterns: dict[str, str]) -> dict[str, Any]:  # fmt: skip
    """Maps each agent issue to planted problems through the clusters it cites."""
    known_evidence = {e["evidence_id"] for e in pack["evidence"]}
    by_cluster = {c["cluster_id"]: c for c in clusters}
    pattern_owner = {cid: code for code, cid in patterns.items()}
    issues = []
    covered: set[str] = set()
    cited_total = cited_unknown = 0
    for issue in workflow.get("issues", []):
        text = json.dumps(issue)
        cited = sorted({c for c in by_cluster if c in text})
        evidence = sorted(set(_evidence_ids(issue)))
        cited_total += len(evidence)
        cited_unknown += sum(e not in known_evidence for e in evidence)
        planted = sorted({pattern_owner[c] for c in cited if c in pattern_owner})
        covered.update(planted)
        issues.append({"title": _title(issue), "clusters": cited, "planted_problems": planted,
                       "contaminated_clusters": [c for c in cited if by_cluster[c]["contaminated_by"]],
                       "evidence_ids_cited": len(evidence),
                       "recommendations": len(_recommendations(issue))})  # fmt: skip
    true_issues = sum(bool(i["planted_problems"]) for i in issues)
    return {
        "status": "scored",
        "issues": issues,
        "planted_covered": sorted(covered),
        "planted_missed": sorted(set(patterns) - covered),
        "recall": _rate(len(covered), len(patterns)),
        "precision": _rate(true_issues, len(issues)),
        "evidence_ids_cited": cited_total,
        "evidence_ids_not_in_pack": cited_unknown,
        "dismissed": len(workflow.get("dismissed", [])),
        "left_out": len(workflow.get("left_out", [])),
        "note": "Issue-to-problem matching uses the cluster IDs each issue cites. Journey, root-cause and "
                "recommendation quality need a person's reading; see the review dashboard.",
    }  # fmt: skip


def _evidence_ids(node: Any) -> list[str]:
    if isinstance(node, str):
        return [node] if node.startswith("EV:") else []
    if isinstance(node, dict):
        return [e for v in node.values() for e in _evidence_ids(v)]
    if isinstance(node, list):
        return [e for v in node for e in _evidence_ids(v)]
    return []


def _title(issue: dict[str, Any]) -> str:
    if isinstance(issue.get("issue"), dict) and isinstance(issue["issue"].get("title"), str):
        return issue["issue"]["title"]
    for key in ("title", "summary", "name"):
        if isinstance(issue.get(key), str):
            return issue[key]
    detection = issue.get("detection") or issue.get("detected") or {}
    return str(detection.get("title") or detection.get("summary") or issue.get("issue_id") or "issue")


def _recommendations(issue: dict[str, Any]) -> list[Any]:
    for key in ("recommendations", "recommendation"):
        value = issue.get(key)
        if isinstance(value, list):
            return value
        if isinstance(value, dict):
            return value.get("recommendations", [value])
    return []


def markdown(score: dict[str, Any]) -> str:
    sim = score["simulation"]
    lines = [f"# Offline evaluation: {score['label']} ({score['run_id']})", "",
             f"Release {score['release']}; improvements: {', '.join(score['improvements']) or 'none'}. "
             "Synthetic visitors only. Hidden data: not for agents.", "",
             "## 1. Did each planted cause produce its signal?", "",
             "| Problem | Expected rule(s) | Problem visits with rule | Normal visits with rule | Reproduced | Clean controls | Goal reached (problem / normal) |",
             "|---|---|---|---|---|---|---|"]  # fmt: skip
    for code, p in sim["problems"].items():
        got = ", ".join(f"{r}: {n}/{p['problem_sessions']}" for r, n in p["problem_sessions_with_rule"].items())
        ctl = ", ".join(f"{r}: {n}" for r, n in p["normal_sessions_with_rule"].items())
        goals = f"{p['goal_reached']['problem']} / {p['goal_reached']['normal']}"
        lines.append(f"| {code} {p['name']} | {', '.join(p['expected_rules'])} | {got} | {ctl} | "
                     f"{'yes' if p['reproduced'] else 'no'} | {'yes' if p['clean_controls'] else 'no'} | {goals} |")  # fmt: skip
    lines += ["", "## Look-alikes and baseline visits", "", "| Look-alike | Expected | Rules fired | As expected |", "|---|---|---|---|"]
    for code, item in sim["lookalikes"].items():
        lines.append(f"| {code} {item['name']} | {item['expected']} | {', '.join(item['rules_fired']) or 'none'} | "
                     f"{'yes' if item['as_expected'] else 'no'} |")  # fmt: skip
    fired_base = {k: v for k, v in sim["baseline_rules_fired"].items() if v}
    lines += ["", f"Baseline visits with any rule: {len(fired_base)} of {len(sim['baseline_rules_fired'])}"
              + (f" ({fired_base})" if fired_base else "") + ".", "",
              "## 2. Rule-level clusters", "", "| Cluster | Sessions | Rule hits by scenario:role | Mainly planted |", "|---|---|---|---|"]  # fmt: skip
    for c in score["clusters"]:
        members = ", ".join(f"{k} {n}" for k, n in sorted(c["members"].items()))
        lines.append(f"| `{c['cluster_id']}` | {c['session_count']} | {members} | {'yes' if c['mainly_planted'] else 'no'} |")
    rl = score["rule_level_detection"]
    lines += ["", f"Rule-level recall {rl['recall']} (planted patterns with a cluster); precision {rl['precision']} "
              "(clusters that are mostly planted-problem hits).", "", "## 3. Agent-level evaluation", ""]  # fmt: skip
    agents = score["agent_level"]
    if agents["status"] != "scored":
        lines.append(agents["note"])
    else:
        lines += [f"Planted problems covered: {', '.join(agents['planted_covered']) or 'none'}; missed: "
                  f"{', '.join(agents['planted_missed']) or 'none'}. Recall {agents['recall']}, precision {agents['precision']}.",
                  f"Evidence IDs cited: {agents['evidence_ids_cited']}; not found in the pack: {agents['evidence_ids_not_in_pack']}.",
                  "", "| Issue | Clusters cited | Planted problems | Contaminated clusters |", "|---|---|---|---|"]  # fmt: skip
        for i in agents["issues"]:
            lines.append(f"| {i['title']} | {', '.join(i['clusters'])} | {', '.join(i['planted_problems']) or 'none'} | "
                         f"{', '.join(i['contaminated_clusters']) or 'none'} |")  # fmt: skip
        lines += ["", agents["note"]]
    return "\n".join(lines) + "\n"


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m backend.demo_v2.score")
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--pack", type=Path, required=True)
    parser.add_argument("--workflow", type=Path, help="a replayed workflow result (optional)")
    options = parser.parse_args(arguments)
    load_plan(PLAN_FILE)  # refuses a changed plan
    report, pack = _load(options.report), _load(options.pack)
    workflow = _load(options.workflow) if options.workflow else None
    score = score_run(report, pack, workflow)
    EVALUATION_DIR.mkdir(parents=True, exist_ok=True)
    stem = f"{report['label']}-score"
    (EVALUATION_DIR / f"{stem}.json").write_bytes((json.dumps(score, indent=2) + "\n").encode())
    (EVALUATION_DIR / f"{stem}.md").write_bytes(markdown(score).encode())
    print(markdown(score))
    return 0


if __name__ == "__main__":
    sys.exit(main())
