# 8. Agent Specifications

## 8.1 Shared setup

There are exactly four model agents. The Main Orchestrator is ordinary Python, not a fifth agent.

These option names were checked in the installed `claude-agent-sdk` 0.2.189:

```python
ClaudeAgentOptions(
    model="claude-opus-5-5",
    effort="medium",                   # configurable per agent
    system_prompt=agent_prompt,
    tools=[],                          # no built-in tools
    mcp_servers={"eiq": read_only_server},
    strict_mcp_config=True,
    allowed_tools=tools_for_this_agent,
    permission_mode="dontAsk",         # deny anything not allowed
    setting_sources=[],                # ignore local Claude settings
    skills=[],
    cwd=empty_run_directory,
    max_turns=12,
    max_budget_usd=0.50,
    output_format={"type": "json_schema", "schema": schema},
)
```

Each call is a fresh session. Each agent gets its own tool server with only its tools. `allowed_tools` skips permission prompts; it does not hide other tools.

Four SDK details to handle:

- A result can say `success` yet have `is_error` or no `structured_output`. Treat both as failure.
- A one-shot query can return an error **and** raise an exception. Record one failure.
- The SDK checks JSON Schema draft-07. Test Pydantic's schemas against it.
- `StructuredOutput` is an internal SDK call. Do not list it as a tool chosen by an agent.

## 8.2 Read-only tools

| Tool | Returns | Agents |
|---|---|---|
| `get_signal_clusters` | Rule-made groups and counts | 1 |
| `get_metric` | Stored value, count, stored distribution summary (when available), evidence ID | 1–4 |
| `get_session_timeline` | Up to 100 **selected evidence** events per page: only events the pack's metrics or signals cite, never the complete session history. Always marked incomplete. | 1–3 |
| `get_similar_sessions` | Success and failure examples matched on visible facts | 2, 3 |
| `get_exposure_comparison` | Outcomes grouped by a visible fact, such as wait time | 3 |
| `get_component_observations` | Errors, delays, page responses | 3 |
| `get_validated_finding` | Earlier checked finding | 2–4 |

**Status:** only `get_signal_clusters`, `get_metric` and `get_session_timeline` exist, as a plain Python access layer (`backend/analysis/access.py`, see `evidence_access.md`). Agents receive them through the role-restricted `EvidenceTools` facade (`backend/orchestration/tools.py`, at most 40 calls per invocation); in this demo, the stored outputs used them through task bundles (`precomputed_agent_outputs.md`). They are plain Python, not an MCP server. The other four tools (`get_similar_sessions`, `get_exposure_comparison`, `get_component_observations`, `get_validated_finding`) are planned.

Every result has evidence IDs. No tool can write, run SQL, open files, or use the web. No tool returns seeds, pairs, friction codes, true outcomes, or another run's recommendations.

Agents also never receive the persona or scenario files, or anything taken from them: personas, goals, journey steps, scenario or run codes, which family a session belongs to, or roles. About a session itself, they get only its session ID, run ID and device. Everything else they know comes from events. See `simulation_plan.md` section 7.

Before Agent 1, code groups signals by page, component, and rule. These all come from events, not from the hidden plan. Agent 1 may merge or dismiss these groups.

## 8.3 Fields in every output

```json
{
  "schema_version": "1.0",
  "run_id": "RUN-MAIN-001",
  "limitations": ["Simulated sessions only"],
  "claims": [{
    "claim_id": "C1",
    "text": "Short claim",
    "evidence_ids": ["EV-000101"],
    "metric_refs": ["MET-00021"]
  }]
}
```

Each output below adds to these fields. All examples are illustrative. Event IDs are shortened for reading.

## 8.4 Agent 1: Behaviour Detection

**Job:** Decide which signal groups look like struggle, then group them into issues.

**Input:**

```json
{"run_id": "RUN-MAIN-001", "cluster_ids": ["CL-03", "CL-09"], "metric_ids": ["MET-00021"], "max_issues": 12}
```

**Output:**

```json
{
  "issues": [{
    "title": "Tabs often need another click",
    "cluster_ids": ["CL-03"],
    "page_id": "financials",
    "component": "financial_tabs",
    "severity": "high",
    "harmless_explanations": ["Expert users may switch quickly"],
    "why_flagged": "Repeated clicks lacked a page response",
    "claim_ids": ["C1"]
  }],
  "dismissed": [{"cluster_id": "CL-09", "reason": "Single weak signal"}]
}
```

**Must:** put each input group in exactly one issue or dismissal.
**Must not:** name a cause or change rule severity.

## 8.5 Agent 2: Customer Journey Analyst

**Job:** Explain what happened, in order, in struggling and contrasting visits.

**Input:**

```json
{"issue_id": "ISS-003", "struggling_session_ids": ["SES-000142"], "contrast_session_ids": ["SES-000188"]}
```

Code picks 3–6 struggling sessions, plus available contrasts, using a saved seed.

**Output:**

```json
{
  "journeys": [{
    "session_id": "SES-000142",
    "inferred_goal": "Open balance sheet",
    "goal_certainty": "medium",
    "visible_outcome": "unknown",
    "steps": [{"event_ids": ["E17", "E18"], "label": "Clicked tab twice"}],
    "breakpoint_event_id": "E18",
    "recovered": true
  }],
  "shared_pattern": "The second click often worked",
  "counterexamples": ["SES-000188"],
  "claim_ids": ["C1"]
}
```

**Must:** preserve event order and include known counterexamples.
**Must not:** present feelings or intentions as facts.

## 8.6 Agent 3: Root Cause Investigation

**Job:** Propose competing causes and look for evidence against each.

**Input:**

```json
{"issue_id": "ISS-003", "journey_ids": ["JRN-007"], "metric_ids": ["MET-00021"], "component": "financial_tabs"}
```

**Output:**

```json
{
  "hypotheses": [{
    "cause_category": "control_response",
    "component": "financial_tabs",
    "statement": "The first click may be ignored",
    "status": "supported",
    "confidence": "medium",
    "supporting_evidence": ["EV-000101", "EV-000102"],
    "opposing_evidence": ["EV-000119"],
    "would_disprove": "First clicks respond normally in matched visits",
    "missing_evidence": ["Controlled comparison"],
    "claim_ids": ["C2"]
  }],
  "why_no_alternatives": "Required here because this short example shows only one"
}
```

**Must:** give 2–4 alternatives, or explain why it cannot.
**Must not:** use `verified` or say that a pattern alone proves a cause.

Allowed causes: `performance`, `search_matching`, `control_response`, `layout_stability`, `state_retention`, `form_guidance`, `screen_obstruction`, `task_failure`, `content_clarity`, `unknown`.

## 8.7 Agent 4: UX Strategy and Recommendation

**Job:** Turn checked findings into choices that can be tested.

**Input:**

```json
{"issue_id": "ISS-003", "journey_ids": ["JRN-007"], "hypothesis_ids": ["HYP-006"], "metric_ids": ["MET-00021"], "scoring_guide_version": "1.0"}
```

**Output:**

```json
{
  "recommendations": [{
    "title": "Respond clearly to the first tab click",
    "problem": "Some visits needed repeated clicks",
    "change": "Make the first click visibly change the tab",
    "depends_on_hypothesis": "HYP-006",
    "hypothesis_status": "supported",
    "impact_level": 4,
    "effort_level": 2,
    "risks": ["May not help if slow loading is the real cause"],
    "success_measure": "Fewer repeated clicks in matched tests",
    "test_plan": "Compare old and revised controls",
    "claim_ids": ["C3"]
  }]
}
```

**Must:** include uncertainty, risk, and a test.
**Must not:** write code or predict revenue.

## 8.8 How a cause earns its status

| Status | Set by | Minimum |
|---|---|---|
| `hypothesis` | Agent 3 | One relevant evidence item |
| `supported` | Agent 3 + validator | Two independent evidence kinds; opposing evidence considered |
| `weakened` | Agent 3 or comparison service | Evidence goes against it |
| `inconclusive` | Agent 3 or comparison service | Evidence cannot decide |
| `refuted` | Comparison service + approver | 30+ valid pairs, 90% of planned pairs valid, and the whole interval within the preset "no meaningful effect" range |
| `verified` | Comparison service + approver | All five checks below |

Independent evidence comes from different sources, such as event timing **and** a component error. Two summaries of one event do not count.

For `verified`, require:

1. A plan fixed before the comparison.
2. At least 30 valid new pairs, and 90% of planned pairs valid.
3. A change in the expected direction.
4. A 95% interval entirely beyond the preset smallest meaningful change.
5. Confirmation by an approver.

The label always reads **Verified in simulation**. After freeze, status changes become new linked records. Agent 3's saved output never changes.

## 8.9 Output checks

1. JSON matches the schema.
2. Every ID exists and belongs to this run.
3. Events are in order.
4. Cited content matches its saved hash.
5. Metric references match exactly.
6. Numbers in claims match a cited metric or approved ID; written-out numbers are banned.
7. Status is allowed.
8. Every required input is accounted for.

These checks prove that a source exists, **not** that it supports every word. A person reviews at least 30 claims, or all if fewer. Each is marked full, partial, or no support.

## 8.10 Failures and cost

| Problem | Action |
|---|---|
| Rate limit or temporary error | Retry up to 2 times, with waits |
| Invalid output | Retry once with error codes |
| Refusal or repeated failure | Stop that issue and show the gap |
| Agent 1 fails | Stop AI work; keep rule results visible |
| Agent 2 fails | Skip Agents 3 and 4 for that issue |
| Agent 3 fails | Make no recommendation for that issue |
| Agent 4 fails | Show findings without a recommendation |
| Cost limit near | Start no call whose reserved cost could exceed US$20 |

**Estimate, not a quote:** 37 calls × (30,000 input + 3,000 output tokens) = about **US$6.66**. This uses US$4 per million input tokens and US$20 per million output tokens. Extra turns and retries raise cost; caching can lower it. Recheck prices before live use.

Each call reserves US$0.50. It may finish slightly over its own limit. Reconcile actual cost after each call, alert at US$15, and leave a US$1 buffer below the US$20 ceiling.

## 8.11 What gets saved

Save the prompt and hash, model, SDK and CLI versions, tools, inputs, output, checks, retries, usage, and cost. Do not request or save hidden reasoning. Save short reasons and evidence instead.

## 8.12 Precomputed outputs in this demo (M4d)

No agent is called live, and the Agent SDK set-up in 8.1 is not used. Each agent's output is
written beforehand in an interactive Claude Code session from a bundle: role instructions
(`backend/precomputed/instructions/`, drafted from this chapter), the task, facade-served
evidence and the output schema. Outputs are stored write-once and replayed through the same
validators (8.9). The bounds in 8.10 still apply to every run: 37 invocations, one correction,
40 evidence calls per invocation. Cost is not metered: the sessions use the operator's Claude
subscription, which this program does not measure. See `precomputed_agent_outputs.md`.
