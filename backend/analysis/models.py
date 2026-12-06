"""The evidence pack's shape. Strict: no field outside these models can appear in a pack."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

Scalar = str | int | float | bool | None
ViewName = Literal["all_observed", "without_direct_symptoms", "valid_only"]
Status = Literal["observed", "not_observed", "unknown"]


class PackModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Distribution(PackModel):
    n: int
    median: float
    p25: float
    p75: float
    minimum: float
    maximum: float


class Metric(PackModel):
    metric_id: str
    category: Literal["navigation", "interaction", "search", "forms", "technical", "outcomes"]
    definition: str
    population: str
    status: Status
    count: int  # qualifying events or sessions behind this metric
    numerator: int | None = None
    denominator: int | None = None
    value: float | None = None  # null unless status is "observed" and a rate applies
    distribution: Distribution | None = None
    breakdown: dict[str, int] | None = None
    eligible_sessions: int
    excluded_sessions: dict[str, int]
    unknown_sessions: int = 0  # sessions whose answer cannot be known from the data
    lower_bound: bool  # counts may be higher: some counted sessions have possible losses
    small_sample: bool  # fewer than 20 sessions behind the value
    direct_symptom: bool = False
    evidence_ids: list[str]


class Hit(PackModel):
    rule_id: str
    status: Literal["hit", "not_assessable"]
    session_id: str
    page_id: str
    pages: list[str] | None = None
    component: str  # only from an approved event field; otherwise "unknown"
    element_ids: list[str]
    detail: dict[str, Scalar]
    reason: str | None = None  # why it is not assessable
    evidence_ids: list[str]


class Cluster(PackModel):
    cluster_id: str
    page_id: str
    component: str
    rule_id: str
    direct_symptom: bool
    hit_count: int
    not_assessable_count: int
    session_count: int  # sessions with at least one hit
    element_ids: dict[str, int]
    sessions_by_severity: dict[str, int]
    hits: list[Hit]


class SessionSeverity(PackModel):
    session_id: str
    signal_types: list[str]
    severity: Literal["none", "low", "medium", "high"]
    severity_status: Literal["complete", "partial"]
    unassessed: list[str]


class Rule(PackModel):
    rule_id: str
    name: str
    source_text: str
    implementation: str
    assumptions: list[str]
    needs_absence: Literal["no", "bounded", "until_end"]
    direct_symptom: bool


class View(PackModel):
    view: ViewName
    description: str
    session_ids: list[str]
    excluded_event_types: list[str]
    metrics: list[Metric]
    clusters: list[Cluster]
    severities: list[SessionSeverity]


class SessionQualityRow(PackModel):
    session_id: str
    device: str
    quality: Literal["valid", "incomplete", "invalid"]
    event_count: int
    highest_sequence: int
    has_start: bool
    has_end: bool
    end_reason: str  # from session_end, or "unknown" when there is none
    missing_ranges: list[list[int]]
    dropped_count: int
    duplicate_count: int
    rejected_count: int
    rejected_reasons: dict[str, int]
    invalid_sequence_count: int
    sequence_conflicts: list[int]
    event_id_conflict_count: int
    out_of_order_count: int
    late_count: int
    clock_backward_sequences: list[int]
    after_end_sequences: list[int]
    duplicate_start_sequences: list[int]
    timed_out: bool


class Quality(PackModel):
    valid: int
    incomplete: int
    invalid: int
    no_events: int  # issued sessions that never stored an event: outcome unknown
    no_event_session_ids: list[str]
    sessions_with_gaps: int
    dropped_events: int
    duplicate_events: int
    rejected_events: dict[str, int]  # the whole run, including sessions never stored
    timed_out_sessions: int
    sessions: list[SessionQualityRow]


class RunSummary(PackModel):
    run_id: str
    data_class: str
    created_at: str
    issued_sessions: int
    stored_sessions: int
    issued_no_events: int
    stored_not_issued: int
    events: int
    devices: dict[str, int]


class Evidence(PackModel):
    evidence_id: str
    event_id: str
    session_id: str
    seq: int
    type: str
    mono_ms: float
    page_id: str
    page_load_id: str
    element_id: str | None
    properties: dict[str, Scalar]


class EvidencePack(PackModel):
    schema_version: Literal["1.0"] = "1.0"
    pack_sha256: str  # of everything except generated_at and this field
    generated_at: str
    run: RunSummary
    limitations: list[str]
    rules: list[Rule]
    quality: Quality
    views: list[View]
    evidence: list[Evidence]
