"""Strict contracts for the M4c orchestrator: requests, limits, fixed codes, agent tasks and
outputs, cost reporting and the final result.

Every model refuses unknown fields, is strictly typed and is frozen. Error messages never
repeat the input (hide_input_in_errors), so a rejected agent reply is never echoed.

These are shape checks only. Rules that compare an output with its task or with served
evidence (coverage, references, numbers) belong to the validators in a later phase.
"""

from decimal import Decimal
from typing import Annotated, Literal, Self, get_args

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from backend.analysis.access import PAGES, ClusterId, MetricId
from backend.analysis.models import ViewName
from backend.tracking.schemas import RunId, SessionId


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, hide_input_in_errors=True)


# --- Identifiers and text ---

Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
EvidenceId = Annotated[str, StringConstraints(pattern=r"^EV:SES-[A-Z0-9]{6,32}:[0-9]{6,9}$")]
IssueId = Annotated[str, StringConstraints(pattern=r"^ISS-[0-9]{3}$")]
JourneyId = Annotated[str, StringConstraints(pattern=r"^JRN-[0-9]{3}$")]
HypothesisId = Annotated[str, StringConstraints(pattern=r"^HYP-[0-9]{3}$")]
RecommendationId = Annotated[str, StringConstraints(pattern=r"^REC-[0-9]{3}$")]
ClaimId = Annotated[str, StringConstraints(pattern=r"^C[0-9]{1,3}$")]
PageLabel = Literal[PAGES]  # type: ignore[valid-type]  # the tracker's pages, plus "multiple" (S06)
ComponentLabel = Annotated[str, StringConstraints(min_length=1, max_length=80)]

Title = Annotated[str, StringConstraints(min_length=1, max_length=200)]
Text = Annotated[str, StringConstraints(min_length=1, max_length=500)]
Money = Annotated[Decimal, Field(ge=0)]

Role = Literal["detection", "journey", "root_cause", "recommendation"]
ROLES: tuple[Role, ...] = get_args(Role)
Severity = Literal["none", "low", "medium", "high"]
SeverityStatus = Literal["complete", "partial"]
Certainty = Literal["low", "medium", "high"]

# The component label for an issue whose clusters hold different stored components. It exists
# only in orchestrator output: the evidence pack has no such value (it only ever stores
# "unknown"), and its schema is not changed. The page label "multiple" is the pack's own.
MULTIPLE_COMPONENTS = "multiple_components"


# --- Fixed codes ---

FailureCode = Literal[
    "invalid_request", "wrong_run", "pack_mismatch",
    "invalid_output", "reply_too_large", "unserved_reference", "unknown_identifier", "coverage_error",
    "number_mismatch", "unsupported_number_format", "too_many_numbers", "number_outside_claim",
    "forbidden_status", "forbidden_content",
    "timeout", "agent_unresponsive", "agent_error", "transient_error", "refusal", "tool_limit",
    "call_budget_exhausted", "cost_budget_exhausted", "cost_unknown", "cost_ceiling_exceeded",
    "run_deadline", "upstream_failed",
    "integrity_error",  # stored output, task or evidence does not match what the run serves
]  # fmt: skip

GapCode = Literal[
    "no_valid_struggling_sessions", "agent_failed", "upstream_failed", "call_budget_exhausted",
    "cost_budget_exhausted", "cost_unknown", "run_deadline", "workflow_stopped",
    "output_pending", "upstream_pending", "integrity_failure",
]  # fmt: skip

LimitationCode = Literal[
    "missing_tool_get_similar_sessions", "missing_tool_get_exposure_comparison",
    "missing_tool_get_component_observations", "missing_tool_get_validated_finding",
    "partial_timeline", "incomplete_supplementary", "unmatched_contrasts", "uncalibrated_scores",
    "unverified_agent_output", "precomputed_outputs",
]  # fmt: skip

LIMITATION_TEXT: dict[str, str] = {
    "missing_tool_get_similar_sessions": "get_similar_sessions is not built: no sessions were matched on visible facts.",
    "missing_tool_get_exposure_comparison": "get_exposure_comparison is not built: no outcome comparison by exposure was performed.",
    "missing_tool_get_component_observations": "get_component_observations is not built: no component errors or delays were examined beyond stored events.",
    "missing_tool_get_validated_finding": "get_validated_finding is not built: no earlier checked findings were consulted.",
    "partial_timeline": "Session timelines hold selected evidence only, not complete session histories.",
    "incomplete_supplementary": "Some struggling sessions are incomplete; events may be missing, so they show only what was recorded.",
    "unmatched_contrasts": "Contrast sessions are not matched on page, device or task.",
    "uncalibrated_scores": "Impact and effort levels are uncalibrated agent judgement on a 1-5 scale; no scoring guide exists yet.",
    "unverified_agent_output": "Agent outputs are checked for structure and references only; their reasoning is unverified and needs human review.",
    "precomputed_outputs": "Agent outputs were generated earlier in interactive Claude Code sessions and replayed from stored files; they were not generated live in this run. That usage counted against a Claude subscription, which this program does not measure. Passing validation checks structure and references, not correctness.",
}  # fmt: skip

# Present in every workflow result.
ALWAYS_LIMITATIONS: tuple[LimitationCode, ...] = (
    "missing_tool_get_similar_sessions", "missing_tool_get_exposure_comparison",
    "missing_tool_get_component_observations", "missing_tool_get_validated_finding",
    "partial_timeline", "unverified_agent_output",
)  # fmt: skip


# --- Request and limits ---


class RunRequest(Contract):
    run_id: RunId
    pack_sha256: Sha256
    view: ViewName
    max_issues: int = Field(default=12, ge=1, le=12)


class Limits(Contract):
    """Application-level limits, enforced by this code. They are not provider cost or usage limits.

    Every bound may only be made stricter: counts and times lowered, the per-call cost estimate
    raised, the alert and ceiling lowered, the buffer raised.
    """

    max_issues: int = Field(default=12, ge=1, le=12)
    max_calls: int = Field(default=37, ge=1, le=37)  # every invocation: normal, correction, retry
    max_parallel: int = Field(default=2, ge=1, le=2)
    max_transient_retries: int = Field(default=2, ge=0, le=2)
    call_timeout_s: float = Field(default=180.0, gt=0, le=180.0)
    run_deadline_s: float = Field(default=2700.0, gt=0, le=2700.0)
    cancel_grace_s: float = Field(default=5.0, gt=0, le=5.0)
    max_tool_calls_per_call: int = Field(default=40, ge=1, le=40)
    max_reply_bytes: int = Field(default=65536, ge=1, le=65536)
    cost_reserve_usd: Decimal = Field(default=Decimal("0.50"), ge=Decimal("0.50"))  # an estimate, not a cap
    cost_alert_usd: Decimal = Field(default=Decimal("15"), gt=0, le=Decimal("15"))
    cost_ceiling_usd: Decimal = Field(default=Decimal("20"), gt=0, le=Decimal("20"))
    cost_buffer_usd: Decimal = Field(default=Decimal("1"), ge=Decimal("1"))

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if not self.cost_alert_usd <= self.cost_ceiling_usd - self.cost_buffer_usd:
            raise ValueError("the alert must not be above the ceiling minus the buffer")
        return self


# --- Claims and agent outputs (§8.3-8.7, with D5, O4 and O5 applied) ---


class Claim(Contract):
    claim_id: ClaimId
    text: Text
    evidence_ids: list[EvidenceId] = Field(default_factory=list, max_length=20)
    metric_refs: list[MetricId] = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def _cites_something(self) -> Self:
        if not self.evidence_ids and not self.metric_refs:
            raise ValueError("a claim must cite at least one evidence ID or metric")
        return self


ClaimIds = Annotated[list[ClaimId], Field(min_length=1, max_length=20)]


class OutputBase(Contract):
    schema_version: Literal["1.0"]
    run_id: RunId
    limitations: list[Text] = Field(default_factory=list, max_length=10)
    claims: list[Claim] = Field(min_length=1, max_length=50)


class DetectedIssue(Contract):
    """Agent 1's issue. No component and no severity: code derives both (D5)."""

    title: Title
    cluster_ids: list[ClusterId] = Field(min_length=1, max_length=50)
    page_id: PageLabel
    harmless_explanations: list[Text] = Field(default_factory=list, max_length=5)
    why_flagged: Text
    claim_ids: ClaimIds


class Dismissal(Contract):
    cluster_id: ClusterId
    reason: Text


class DetectionOutput(OutputBase):
    issues: list[DetectedIssue] = Field(max_length=12)
    dismissed: list[Dismissal] = Field(default_factory=list, max_length=200)


class JourneyStep(Contract):
    evidence_ids: list[EvidenceId] = Field(min_length=1, max_length=20)
    label: Title


class Journey(Contract):
    session_id: SessionId
    sample: Literal["primary", "supplementary_incomplete", "contrast"]
    inferred_goal: Title
    goal_certainty: Certainty
    visible_outcome: Literal["goal_visible", "not_observed", "unknown"]  # what was recorded, never a true outcome
    steps: list[JourneyStep] = Field(default_factory=list, max_length=50)
    breakpoint_evidence_id: EvidenceId | None = None
    recovered: bool | None = None
    claim_ids: ClaimIds


class JourneyOutput(OutputBase):
    journeys: list[Journey] = Field(min_length=1, max_length=9)
    shared_pattern: Text
    counterexamples: list[SessionId] = Field(default_factory=list, max_length=3)
    claim_ids: ClaimIds


CauseCategory = Literal[
    "performance", "search_matching", "control_response", "layout_stability", "state_retention",
    "form_guidance", "screen_obstruction", "task_failure", "content_clarity", "unknown",
]  # fmt: skip
HypothesisStatus = Literal["hypothesis", "supported", "weakened", "inconclusive"]  # never verified or refuted


class Hypothesis(Contract):
    """Agent 3's hypothesis. No component: code derives it from the validated issue (O4)."""

    cause_category: CauseCategory
    statement: Text
    status: HypothesisStatus
    confidence: Certainty
    supporting_evidence: list[EvidenceId] = Field(default_factory=list, max_length=20)
    opposing_evidence: list[EvidenceId] = Field(default_factory=list, max_length=20)
    would_disprove: Text
    missing_evidence: list[Text] = Field(default_factory=list, max_length=10)
    claim_ids: ClaimIds


class CauseOutput(OutputBase):
    hypotheses: list[Hypothesis] = Field(min_length=1, max_length=4)
    why_no_alternatives: Text | None = None


class Recommendation(Contract):
    title: Title
    problem: Text
    change: Text
    depends_on_hypothesis: HypothesisId
    hypothesis_status: HypothesisStatus
    impact_level: int = Field(ge=1, le=5)  # uncalibrated agent judgement (O5)
    effort_level: int = Field(ge=1, le=5)  # uncalibrated agent judgement (O5)
    risks: list[Text] = Field(min_length=1, max_length=10)
    success_measure: Text
    test_plan: Text
    claim_ids: ClaimIds


class RecommendationOutput(OutputBase):
    recommendations: list[Recommendation] = Field(min_length=1, max_length=5)


# --- What the orchestrator derives and passes on ---


class DerivedIssue(Contract):
    """An issue after validation, with the values code derives from stored clusters (D5, O6)."""

    issue_id: IssueId
    title: Title
    cluster_ids: list[ClusterId] = Field(min_length=1, max_length=50)
    page_id: PageLabel
    component: ComponentLabel  # the shared stored component, or MULTIPLE_COMPONENTS
    components: list[ComponentLabel] = Field(min_length=1, max_length=50)  # the stored values, sorted
    severity: Severity
    severity_status: SeverityStatus
    harmless_explanations: list[Text] = Field(default_factory=list, max_length=5)
    why_flagged: Text

    @model_validator(mode="after")
    def _component_matches(self) -> Self:
        if self.components != sorted(set(self.components)):
            raise ValueError("components must be sorted and distinct")
        expected = self.components[0] if len(self.components) == 1 else MULTIPLE_COMPONENTS
        if self.component != expected:
            raise ValueError("component must be the shared stored component or the multiple-components label")
        return self


class ValidatedJourney(Contract):
    journey_id: JourneyId
    journey: Journey


class ValidatedHypothesis(Contract):
    hypothesis_id: HypothesisId
    component: ComponentLabel  # derived from the issue, never from the agent
    hypothesis: Hypothesis


# --- Agent tasks (inputs) ---


class DetectionTask(Contract):
    run_id: RunId
    cluster_ids: list[ClusterId] = Field(max_length=500)
    metric_ids: list[MetricId] = Field(max_length=200)
    max_issues: int = Field(ge=1, le=12)


class JourneyTask(Contract):
    issue: DerivedIssue
    primary_session_ids: list[SessionId] = Field(min_length=1, max_length=6)
    supplementary_incomplete_session_ids: list[SessionId] = Field(default_factory=list, max_length=2)
    contrast_session_ids: list[SessionId] = Field(default_factory=list, max_length=3)
    limitations: list[LimitationCode] = Field(default_factory=list, max_length=9)

    @model_validator(mode="after")
    def _samples(self) -> Self:
        everything = [*self.primary_session_ids, *self.supplementary_incomplete_session_ids, *self.contrast_session_ids]
        if len(everything) != len(set(everything)):
            raise ValueError("a session may appear in only one sample, once")
        supplementary = len(self.supplementary_incomplete_session_ids)
        if supplementary and (len(self.primary_session_ids) > 2 or len(self.primary_session_ids) + supplementary > 3):
            raise ValueError("incomplete sessions may only top up one or two primary sessions to three")
        return self

    @property
    def session_ids(self) -> frozenset[str]:
        return frozenset(
            [*self.primary_session_ids, *self.supplementary_incomplete_session_ids, *self.contrast_session_ids]
        )


class CauseTask(Contract):
    issue: DerivedIssue
    journeys: list[ValidatedJourney] = Field(min_length=1, max_length=9)
    metric_ids: list[MetricId] = Field(default_factory=list, max_length=50)
    component: ComponentLabel

    @model_validator(mode="after")
    def _component_from_issue(self) -> Self:
        if self.component != self.issue.component:
            raise ValueError("the component must be the issue's derived component")
        return self

    @property
    def session_ids(self) -> frozenset[str]:
        return frozenset(j.journey.session_id for j in self.journeys)


class RecommendationTask(Contract):
    """No scoring_guide_version: no scoring guide exists yet (O5)."""

    issue: DerivedIssue
    journeys: list[ValidatedJourney] = Field(min_length=1, max_length=9)
    hypotheses: list[ValidatedHypothesis] = Field(min_length=1, max_length=4)
    metric_ids: list[MetricId] = Field(default_factory=list, max_length=50)


AgentTask = DetectionTask | JourneyTask | CauseTask | RecommendationTask


# --- Failures, calls and cost ---


class Failure(Contract):
    """A fixed code only: never a prompt, never model output."""

    stage: Literal["binding", "detection", "journey", "root_cause", "recommendation", "workflow"]
    issue_id: IssueId | None = None
    code: FailureCode
    attempt: int = Field(default=1, ge=1, le=6)
    ref: Sha256 | None = None  # the task key an integrity failure concerns, when the agent gave one


class Gap(Contract):
    stage: Role
    code: GapCode


class CallRecord(Contract):
    """One agent invocation. cost_kind says whether cost_usd was reported or is the estimate.

    "not_metered": a run of stored, precomputed outputs. No cost exists in this program for
    such a call, so both amounts are null: never zero.
    """

    call_index: int = Field(ge=1, le=37)
    role: Role
    issue_id: IssueId | None = None
    attempt_kind: Literal["normal", "correction", "retry"]
    outcome: Literal["valid", "output_pending"] | FailureCode
    cost_kind: Literal["reported", "estimated", "not_metered"]
    cost_usd: Money | None
    reserve_usd: Money | None

    @model_validator(mode="after")
    def _amounts(self) -> Self:
        unmetered = self.cost_kind == "not_metered"
        if unmetered != (self.cost_usd is None) or unmetered != (self.reserve_usd is None):
            raise ValueError("amounts are null exactly when the call is not metered")
        return self


class PendingCall(Contract):
    """A stored output that does not exist yet. ref is the task key the agent computed."""

    role: Role
    issue_id: IssueId | None = None
    attempt_kind: Literal["normal", "correction", "retry"]
    ref: Sha256 | None = None


class CostReport(Contract):
    """Three separate figures (O3). Only reported_usd is a bound: the lower bound of real spend.

    reported_plus_estimated_usd is an estimate: neither a lower bound nor a verified cost.
    cost_source says where the reported figures came from:
    - "synthetic": fake agents report made-up costs; no provider usage or cost is measured.
    - "not_metered": stored outputs, generated earlier outside this program (interactive
      Claude Code on a subscription). Nothing is measured, so every amount and every cost
      flag is null. Never zero: zero would claim a measurement.
    """

    reported_usd: Money | None
    estimated_unreported_usd: Money | None
    reported_plus_estimated_usd: Money | None
    total_is_complete: bool | None
    cost_uncertain: bool | None
    alert_reached: bool | None
    ceiling_exceeded: bool | None
    calls_over_reserve: int | None = Field(ge=0, le=37)
    cost_source: Literal["synthetic", "not_metered"]

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        values = (self.reported_usd, self.estimated_unreported_usd, self.reported_plus_estimated_usd,
                  self.total_is_complete, self.cost_uncertain, self.alert_reached, self.ceiling_exceeded,
                  self.calls_over_reserve)  # fmt: skip
        if self.cost_source == "not_metered":
            if any(v is not None for v in values):
                raise ValueError("a not-metered report holds no amounts and no cost flags")
            return self
        if any(v is None for v in values):
            raise ValueError("a synthetic report holds every amount and flag")
        assert self.reported_usd is not None and self.estimated_unreported_usd is not None  # for type checkers
        if self.reported_plus_estimated_usd != self.reported_usd + self.estimated_unreported_usd:
            raise ValueError("reported_plus_estimated_usd must be the sum of the other two figures")
        if self.total_is_complete != (self.estimated_unreported_usd == 0):
            raise ValueError("the total is complete only when no cost was estimated")
        if self.cost_uncertain != (not self.total_is_complete):
            raise ValueError("cost_uncertain must flag an incomplete total")
        return self


# --- Results ---


class ProposedRecommendation(Contract):
    recommendation_id: RecommendationId
    status: Literal["proposed"] = "proposed"  # nothing in M4c can approve
    recommendation: Recommendation


class IssueResult(Contract):
    issue: DerivedIssue
    status: Literal["complete", "partial", "not_run"]
    journeys: list[ValidatedJourney] = Field(default_factory=list, max_length=9)
    hypotheses: list[ValidatedHypothesis] = Field(default_factory=list, max_length=4)
    recommendations: list[ProposedRecommendation] = Field(default_factory=list, max_length=5)
    gaps: list[Gap] = Field(default_factory=list, max_length=10)


class WorkflowResult(Contract):
    """Always for human review. Approval happens elsewhere (a later milestone), never here."""

    status: Literal["awaiting_review", "incomplete", "failed"]
    review_required: Literal[True] = True
    run_id: RunId
    pack_sha256: Sha256
    view: ViewName
    issues: list[IssueResult] = Field(default_factory=list, max_length=12)
    dismissed: list[Dismissal] = Field(default_factory=list, max_length=200)
    left_out: list[DerivedIssue] = Field(default_factory=list, max_length=12)
    failures: list[Failure] = Field(default_factory=list, max_length=100)
    calls: list[CallRecord] = Field(default_factory=list, max_length=37)
    pending: list[PendingCall] = Field(default_factory=list, max_length=37)
    cost: CostReport
    limitations: list[LimitationCode] = Field(max_length=10)
    unterminated_tasks: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def _invariants(self) -> Self:
        if not set(ALWAYS_LIMITATIONS) <= set(self.limitations):
            raise ValueError("every result must state the fixed limitations")
        if self.cost.ceiling_exceeded and self.status != "failed":
            raise ValueError("a reported total above the ceiling fails the workflow")
        if self.unterminated_tasks and self.status != "failed":
            raise ValueError("a workflow with unterminated tasks has failed")
        if any(f.code == "integrity_error" for f in self.failures) and self.status != "failed":
            raise ValueError("an integrity failure fails the workflow")
        if self.status == "incomplete" and not self.pending:
            raise ValueError("an incomplete result names its pending outputs")
        if self.pending and self.status == "awaiting_review":
            raise ValueError("a result with pending outputs is not ready for review")
        unmetered = self.cost.cost_source == "not_metered"
        if self.pending and not unmetered:
            raise ValueError("only a not-metered run of stored outputs can have pending outputs")
        if unmetered != ("precomputed_outputs" in self.limitations):
            raise ValueError("a not-metered run, and only such a run, states that its outputs were precomputed")
        if (not unmetered) and any(c.cost_kind == "not_metered" for c in self.calls):
            raise ValueError("a synthetic run has no not-metered calls")
        if unmetered and any(c.cost_kind != "not_metered" for c in self.calls):
            raise ValueError("a not-metered run has only not-metered calls")
        return self
