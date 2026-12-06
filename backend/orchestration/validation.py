"""Validators for the four agents' outputs (M4c revision 5).

Each validator takes the raw reply, the call's task and a CallContext (what that one call was
served, plus trusted stored facts the orchestrator looked up), and either returns the parsed
output or raises OutputRejected with fixed codes. A rejection never holds the reply's text.

Order (the first stage that fails stops validation; codes within a stage are collected):
1. size  2. schema  3. run ID  4. references: only IDs served to this call or in its task
5. claim structure  6. numbers  7. the agent's own rules, then word lists.

These checks prove that cited sources exist and were served, not that they support every word.
Word lists can be worded around: human review remains the real check.
"""

import json
import re
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, TypeVar

from pydantic import ValidationError

from backend.analysis.models import Cluster, Metric
from backend.orchestration.contracts import (
    CauseOutput,
    CauseTask,
    Claim,
    DetectionOutput,
    DetectionTask,
    JourneyOutput,
    JourneyTask,
    OutputBase,
    RecommendationOutput,
    RecommendationTask,
)
from backend.orchestration.numbers import Masker, check_claim_text, check_free_text
from backend.orchestration.tools import Served

EVIDENCE_ID = r"EV:(SES-[A-Z0-9]{6,32}):([0-9]{6,9})"

# --- Word lists (heuristics, case-insensitive, whole words) ---

CAUSE_WORDS = (  # Agent 1 detects; it must not name a cause
    r"performance", r"search[\s_]+matching", r"control[\s_]+response", r"layout[\s_]+stability",
    r"state[\s_]+retention", r"form[\s_]+guidance", r"screen[\s_]+obstruction", r"task[\s_]+failure",
    r"content[\s_]+clarity", r"caused\s+by", r"because\s+of", r"due\s+to", r"root\s+cause",
)  # fmt: skip
PROOF_WORDS = (r"proves?", r"proved", r"proven", r"proof", r"verified", r"confirms?", r"confirmed", r"definitely",
               r"certainly", r"conclusively")  # fmt: skip
COMPARISON_WORDS = (r"matched", r"control\s+group", r"a/b", r"statistically\s+significant", r"compared\s+with",
                    r"compared\s+to")  # fmt: skip
REVENUE_WORDS = (r"revenue", r"profits?", r"sales", r"income", r"roi", r"earnings")
CODE_MARKS = ("`", "<", ">", "{", "}", "=>", "();")
CURRENCY_MARKS = ("$", "€", "£", "¥")

T = TypeVar("T", bound=OutputBase)


class OutputRejected(Exception):
    """A rejected agent reply. Holds fixed codes only."""

    def __init__(self, codes: Iterable[str]) -> None:
        self.codes: tuple[str, ...] = tuple(sorted(set(codes)))
        if not self.codes:
            raise ValueError("a rejection needs at least one code")
        super().__init__(", ".join(self.codes))


@dataclass(frozen=True)
class CallContext:
    """Facts for validating one call. Built by trusted orchestrator code, never by an agent.

    metrics: the stored metrics for (at least) the metric IDs this call was served.
    clusters: the stored clusters for Agent 1's task clusters (for the page rule).
    evidence_types: the stored event type for evidence IDs (for Agent 3's "supported" rule).
    """

    run_id: str
    served: Served
    metrics: Mapping[str, Metric] = field(default_factory=dict)
    clusters: Mapping[str, Cluster] = field(default_factory=dict)
    evidence_types: Mapping[str, str] = field(default_factory=dict)
    max_reply_bytes: int = 65536

    def __post_init__(self) -> None:
        if not isinstance(self.served, Served):
            raise TypeError("served must be a ledger snapshot")
        if isinstance(self.max_reply_bytes, bool) or not 1 <= self.max_reply_bytes <= 65536:
            raise ValueError("max_reply_bytes must be 1 to 65536")
        for name in ("metrics", "clusters", "evidence_types"):  # private read-only copies
            object.__setattr__(self, name, MappingProxyType(dict(getattr(self, name))))


# --- Stages shared by every agent ---


def _parse(model: type[T], output: Any, ctx: CallContext) -> T:
    if not isinstance(output, Mapping):
        raise OutputRejected(["invalid_output"])
    try:
        size = len(json.dumps(output, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8"))
    except (TypeError, ValueError):
        raise OutputRejected(["invalid_output"]) from None
    if size > ctx.max_reply_bytes:
        raise OutputRejected(["reply_too_large"])
    try:
        parsed = model.model_validate(dict(output))
    except ValidationError:
        raise OutputRejected(["invalid_output"]) from None
    if parsed.run_id != ctx.run_id:
        raise OutputRejected(["wrong_run"])
    return parsed


def _check_references(claims: list[Claim], ctx: CallContext, *, evidence: Iterable[str] = (),
                      clusters: Iterable[str] = (), sessions: Iterable[str] = (),
                      hypotheses: Iterable[str] = ()) -> None:  # fmt: skip
    s = ctx.served
    evidence = [*evidence, *(i for c in claims for i in c.evidence_ids)]
    metrics = [m for c in claims for m in c.metric_refs]
    unserved = (
        any(i not in s.evidence_ids for i in evidence)
        or any(m not in s.metric_ids or m not in ctx.metrics for m in metrics)
        or any(i not in s.cluster_ids for i in clusters)
        or any(i not in s.session_ids for i in sessions)
        or any(i not in s.hypothesis_ids for i in hypotheses)
    )
    if unserved:
        raise OutputRejected(["unserved_reference"])


def _check_claim_structure(claims: list[Claim], item_claim_ids: Iterable[list[str]]) -> None:
    ids = [c.claim_id for c in claims]
    used = [i for ids_ in item_claim_ids for i in ids_]
    if len(ids) != len(set(ids)) or not set(used) <= set(ids) or set(ids) - set(used):
        raise OutputRejected(["invalid_output"])


def _check_numbers(output: OutputBase, free_text: Iterable[str | None], ctx: CallContext) -> None:
    masker = Masker(ctx.served, ctx.run_id)
    codes: set[str] = set()
    for claim in output.claims:
        codes |= check_claim_text(claim.text, masker, [ctx.metrics[m] for m in claim.metric_refs])
    for text in [*output.limitations, *free_text]:
        if text is not None:
            codes |= check_free_text(text, masker)
    if codes:
        raise OutputRejected(codes)


def _has_words(texts: Iterable[str | None], words: Iterable[str]) -> bool:
    pattern = r"(?i)(?<![A-Za-z0-9])(?:" + "|".join(words) + r")(?![A-Za-z0-9])"
    return any(t is not None and re.search(pattern, t) for t in texts)


def _check_words(texts: list[str | None], *, causes: bool = False) -> None:
    present = [t for t in texts if t is not None]
    flagged = (
        _has_words(present, PROOF_WORDS)
        or _has_words(present, COMPARISON_WORDS)
        or _has_words(present, REVENUE_WORDS)
        or any(mark in t for t in present for mark in (*CODE_MARKS, *CURRENCY_MARKS))
        or (causes and _has_words(present, CAUSE_WORDS))
    )
    if flagged:
        raise OutputRejected(["forbidden_content"])


def _evidence_session_and_seq(evidence_id: str) -> tuple[str, int]:
    found = re.fullmatch(EVIDENCE_ID, evidence_id)
    if found is None:  # the schema already checked the format; kept as a guard
        raise OutputRejected(["invalid_output"])
    return found.group(1), int(found.group(2))


# --- Agent 1: Behaviour Detection ---


def _derived_page(clusters: list[Cluster]) -> str:
    pages = {c.page_id for c in clusters}
    return pages.pop() if len(pages) == 1 else "multiple"


def validate_detection(output: Any, task: DetectionTask, ctx: CallContext) -> DetectionOutput:
    if not isinstance(task, DetectionTask):
        raise TypeError("expected a DetectionTask")
    parsed = _parse(DetectionOutput, output, ctx)
    placed = [i for issue in parsed.issues for i in issue.cluster_ids] + [d.cluster_id for d in parsed.dismissed]
    _check_references(parsed.claims, ctx, clusters=placed)
    _check_claim_structure(parsed.claims, [issue.claim_ids for issue in parsed.issues])
    free = [t for issue in parsed.issues for t in (issue.title, issue.why_flagged, *issue.harmless_explanations)]
    free += [d.reason for d in parsed.dismissed]
    _check_numbers(parsed, free, ctx)

    # Every input cluster exactly once, in an issue or a dismissal; nothing else.
    if Counter(placed) != Counter(task.cluster_ids) or len(placed) != len(set(placed)):
        raise OutputRejected(["coverage_error"])
    if len(parsed.issues) > task.max_issues:
        raise OutputRejected(["invalid_output"])
    for issue in parsed.issues:  # R4: the page code derives from the stored clusters
        stored = [ctx.clusters.get(i) for i in issue.cluster_ids]
        if any(c is None for c in stored):
            raise OutputRejected(["coverage_error"])
        if issue.page_id != _derived_page([c for c in stored if c is not None]):
            raise OutputRejected(["invalid_output"])
    _check_words([*free, *(c.text for c in parsed.claims)], causes=True)
    return parsed


# --- Agent 2: Customer Journey Analyst ---


def validate_journey(output: Any, task: JourneyTask, ctx: CallContext) -> JourneyOutput:
    if not isinstance(task, JourneyTask):
        raise TypeError("expected a JourneyTask")
    parsed = _parse(JourneyOutput, output, ctx)
    step_evidence = [i for j in parsed.journeys for step in j.steps for i in step.evidence_ids]
    breakpoints = [j.breakpoint_evidence_id for j in parsed.journeys if j.breakpoint_evidence_id is not None]
    _check_references(parsed.claims, ctx, evidence=[*step_evidence, *breakpoints],
                      sessions=[*(j.session_id for j in parsed.journeys), *parsed.counterexamples])  # fmt: skip
    _check_claim_structure(parsed.claims, [*(j.claim_ids for j in parsed.journeys), parsed.claim_ids])
    free: list[str | None] = [parsed.shared_pattern]
    free += [t for j in parsed.journeys for t in (j.inferred_goal, *(s.label for s in j.steps))]
    _check_numbers(parsed, free, ctx)

    label = {s: "primary" for s in task.primary_session_ids}
    label |= {s: "supplementary_incomplete" for s in task.supplementary_incomplete_session_ids}
    label |= {s: "contrast" for s in task.contrast_session_ids}
    sessions = [j.session_id for j in parsed.journeys]
    if len(sessions) != len(set(sessions)) or any(s not in label for s in sessions):
        raise OutputRejected(["invalid_output"])
    if any(label[j.session_id] != j.sample for j in parsed.journeys):
        raise OutputRejected(["invalid_output"])
    # Every input accounted for (§8.9 check 8): each struggling session has a journey; each
    # contrast session appears as a journey or a counterexample.
    struggling = {*task.primary_session_ids, *task.supplementary_incomplete_session_ids}
    if not struggling <= set(sessions):
        raise OutputRejected(["coverage_error"])
    if not set(task.contrast_session_ids) <= set(sessions) | set(parsed.counterexamples):
        raise OutputRejected(["coverage_error"])
    if not set(parsed.counterexamples) <= set(task.contrast_session_ids) or len(parsed.counterexamples) != len(
        set(parsed.counterexamples)
    ):
        raise OutputRejected(["invalid_output"])  # never a struggling or supplementary session

    for j in parsed.journeys:  # steps: this session only, in sequence order
        seqs = []
        for evidence_id in (i for step in j.steps for i in step.evidence_ids):
            session, seq = _evidence_session_and_seq(evidence_id)
            if session != j.session_id:
                raise OutputRejected(["invalid_output"])
            seqs.append(seq)
        if any(b <= a for a, b in zip(seqs, seqs[1:], strict=False)):
            raise OutputRejected(["invalid_output"])
        if j.breakpoint_evidence_id is not None and j.breakpoint_evidence_id not in {
            i for step in j.steps for i in step.evidence_ids
        }:
            raise OutputRejected(["invalid_output"])
        if j.sample == "supplementary_incomplete" and (j.recovered is False or j.visible_outcome == "not_observed"):
            raise OutputRejected(["forbidden_status"])  # incomplete: no conclusion from absence

    # The shared pattern must rest on primary sessions: each claim behind it cites one.
    primary = set(task.primary_session_ids)
    claims = {c.claim_id: c for c in parsed.claims}
    for claim_id in parsed.claim_ids:
        if not any(_evidence_session_and_seq(i)[0] in primary for i in claims[claim_id].evidence_ids):
            raise OutputRejected(["invalid_output"])
    _check_words([*free, *(c.text for c in parsed.claims)])
    return parsed


# --- Agent 3: Root Cause Investigation ---


def validate_causes(output: Any, task: CauseTask, ctx: CallContext) -> CauseOutput:
    if not isinstance(task, CauseTask):
        raise TypeError("expected a CauseTask")
    parsed = _parse(CauseOutput, output, ctx)
    cited = [i for h in parsed.hypotheses for i in (*h.supporting_evidence, *h.opposing_evidence)]
    _check_references(parsed.claims, ctx, evidence=cited)
    _check_claim_structure(parsed.claims, [h.claim_ids for h in parsed.hypotheses])
    free: list[str | None] = [parsed.why_no_alternatives]
    free += [t for h in parsed.hypotheses for t in (h.statement, h.would_disprove, *h.missing_evidence)]
    _check_numbers(parsed, free, ctx)

    if len(parsed.hypotheses) < 2 and parsed.why_no_alternatives is None:
        raise OutputRejected(["invalid_output"])  # 2-4 alternatives, or say why not
    for h in parsed.hypotheses:  # §8.8 minimums; D6 for "supported"
        if h.status == "hypothesis" and not h.supporting_evidence:
            raise OutputRejected(["forbidden_status"])
        if h.status == "weakened" and not h.opposing_evidence:
            raise OutputRejected(["forbidden_status"])
        if h.status == "supported":
            records = set(h.supporting_evidence)
            types = {ctx.evidence_types.get(i) for i in records}
            if len(records) < 2 or None in types or len(types) < 2:
                raise OutputRejected(["forbidden_status"])
    _check_words([*free, *(c.text for c in parsed.claims)])
    return parsed


# --- Agent 4: UX Strategy and Recommendation ---


def validate_recommendations(output: Any, task: RecommendationTask, ctx: CallContext) -> RecommendationOutput:
    if not isinstance(task, RecommendationTask):
        raise TypeError("expected a RecommendationTask")
    parsed = _parse(RecommendationOutput, output, ctx)
    _check_references(parsed.claims, ctx, hypotheses=[r.depends_on_hypothesis for r in parsed.recommendations])
    _check_claim_structure(parsed.claims, [r.claim_ids for r in parsed.recommendations])
    free = [t for r in parsed.recommendations for t in (r.title, r.problem, r.change, *r.risks, r.success_measure,
                                                          r.test_plan)]  # fmt: skip
    _check_numbers(parsed, free, ctx)

    stored = {h.hypothesis_id: h.hypothesis.status for h in task.hypotheses}
    for r in parsed.recommendations:
        if r.depends_on_hypothesis not in stored:
            raise OutputRejected(["unserved_reference"])
        if r.hypothesis_status != stored[r.depends_on_hypothesis]:
            raise OutputRejected(["invalid_output"])
    _check_words([*free, *(c.text for c in parsed.claims)])
    return parsed
