"""Typed agent state (design: docs/architecture/agent-graph-v1.md §2.4).

One ``AgentState`` flows through the graph. Each node reads only its declared input fields and
writes only its declared output fields (checked by the runner in ``agent.graph``).

Deviations from the §2.4 sketch, all deliberate:
- ``PatientWeek.patient`` is the filtered ``PatientProfile`` (tool D-1), never the raw sandbox
  ``Patient`` with generator parameters (FR-6).
- ``ToolCallRecord`` is the record produced by the tool registry (``agent.tools.base``): it has
  ``args``/``duration_ms``/``result_items`` instead of the sketch's ``params``/``n_items``.
- ``PatientWeek.devices`` defaults to empty: tool D-7 is not in the prototype-1 restricted set.
- ``CrossDomainObservation`` replaces the sketch's placeholder name ``Observation_``.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from agent.tools.base import ToolCallRecord
from agent.tools.models import PatientProfile
from sandbox.models import (
    Coverage,
    DailySummary,
    Device,
    DoseEvent,
    Medication,
    Observation,
    SleepSession,
    WearPeriod,
)

Domain = Literal["heart_rate", "activity", "sleep", "stress_eda", "skin_temp", "medication"]
ALL_DOMAINS: tuple[str, ...] = ("heart_rate", "activity", "sleep", "stress_eda", "skin_temp",
                                "medication")
CORE_DOMAINS: frozenset[str] = frozenset({"heart_rate", "activity", "sleep"})
Severity = Literal["info", "review", "urgent-review"]

__all__ = [
    "ALL_DOMAINS", "CORE_DOMAINS", "AgentState", "Anomaly", "CrossDomainObservation",
    "DataQualityIssue", "DataQualityReport", "Domain", "DomainResult", "Evidence",
    "GuardrailIssue", "GuardrailResult", "Metric", "NotableEvent", "PatientWeek", "Question",
    "ReviewDecision", "RunConfig", "RunStatus", "Severity", "ToolCallRecord",
]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RunStatus(StrEnum):
    RUNNING = "running"
    AWAITING_REVIEW = "awaiting_review"
    REVIEWED = "reviewed"
    REJECTED = "rejected"
    FAILED = "failed"


class RunConfig(_Model):
    """Set once by the caller; read-only afterwards."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    run_id: str
    patient_id: str
    window_start: AwareDatetime
    window_end: AwareDatetime
    llm_enabled: bool = True  # False -> deterministic report only
    max_tool_calls: int = 4  # budget for investigate (M3)
    max_narrative_attempts: int = 3  # 1 + 2 retries (M2 loop)


class PatientWeek(_Model):
    """Output of load_patient_week: raw data, kept in memory only (excluded from checkpoints)."""

    patient: PatientProfile
    devices: list[Device] = Field(default_factory=list)
    observations: dict[str, list[Observation]]  # modality -> 1-min rows
    sleep: list[SleepSession]
    medications: list[Medication]
    doses: list[DoseEvent]
    coverage: list[Coverage]
    wear_periods: list[WearPeriod]
    daily: list[DailySummary]
    source_calls: dict[str, str]  # stream -> tool call id (evidence refs)


class DataQualityIssue(_Model):
    issue_id: str
    type: Literal["DATA_GAP", "DATA_QUALITY_ISSUE", "LOW_COVERAGE"]
    device: str
    modalities: list[str]
    start_utc: datetime
    end_utc: datetime
    coverage_pct: float | None
    impact: str
    evidence_refs: list[str]


class DataQualityReport(_Model):
    coverage: dict[str, dict[str, float]]  # day (ISO) -> modality -> %
    issues: list[DataQualityIssue]
    usable_domains: set[Domain]
    unusable_reasons: dict[Domain, str]


class Metric(_Model):
    name: str
    value: float | None
    unit: str
    scope: str
    evidence_ref: str


class DomainResult(_Model):
    domain: Domain
    status: Literal["no_findings", "findings", "insufficient_data", "not_available"]
    metrics: list[Metric]
    baselines: dict[str, float]  # personal, from this week only (FR-6)
    daily_features: dict[str, dict[str, float | None]]  # day -> feature -> value
    events: list[dict] = Field(default_factory=list)  # candidate windows, e.g. HR >= 130 runs


class Evidence(_Model):
    tool_call_id: str
    statement: str
    values: dict[str, float | str | None] = Field(default_factory=dict)


class Anomaly(_Model):
    anomaly_id: str
    type: str  # flag vocabulary (§1.3)
    severity: Severity
    start_utc: datetime
    end_utc: datetime
    description: str
    rule_id: str
    confidence: Literal["high", "medium", "low"]
    evidence: list[Evidence] = Field(min_length=1)  # FR-8: never without evidence
    data_quality_caveat: str | None = None


class NotableEvent(_Model):
    """Looked unusual, but the rules say no (explainability, e.g. exercise)."""

    event_id: str
    domain: Domain
    start_utc: datetime
    end_utc: datetime
    why_not_flagged: str
    evidence: list[Evidence]


class CrossDomainObservation(_Model):
    """Output of investigate: no causal claims; cites existing ids only."""

    text: str
    cites: list[str]
    tool_call_ids: list[str]


class Question(_Model):
    question: str
    related_ids: list[str]


class GuardrailIssue(_Model):
    check: Literal["schema", "numbers", "omission", "forbidden_terms", "citations",
                   "questions", "disclaimer", "attention_level",
                   "kb_citations", "uncited_claim", "kb_numbers"]  # last three: P2 (ADR 0021)
    kind: Literal["narrative", "structural"]  # narrative -> retry writer; structural -> fail
    location: str
    message: str
    fix_hint: str | None = None


class Relation(_Model):
    """P2 relate_findings: two findings in different domains that co-occur (computed by code;
    no causal claim). ``facts`` is a code-written description of the co-occurrence."""

    relation_id: str                      # R1, R2, ...
    ids: list[str]                        # anomaly / data-quality ids, e.g. ["A1", "DQ1"]
    kind: Literal["overlap", "same_day"]
    facts: str


class KnowledgeRef(_Model):
    """A retrieved shared-collection passage (search_guidelines)."""

    ref_id: str                           # kb:<collection>/<doc_id>@<version>#<n>
    collection: str
    title: str
    source: str
    section: str
    doc_version: int
    score: float
    text: str


class HistoryRef(_Model):
    """A retrieved record of this patient's earlier accepted weeks (get_patient_history)."""

    ref_id: str                           # hist:<patient_id>/<week>/<record>
    week: str
    record_type: str
    review_source: str
    score: float
    text: str


class KnowledgeContext(_Model):
    """P2 retrieve_context output: what was retrieved, for which report item (by id)."""

    status: Literal["ok", "unavailable"]
    reason: str | None = None
    references: list[KnowledgeRef] = Field(default_factory=list)
    history: list[HistoryRef] = Field(default_factory=list)
    targets: dict[str, list[str]] = Field(default_factory=dict)   # A1 / DQ1 / R1 -> ref ids
    corpus_versions: dict[str, str] = Field(default_factory=dict)


class GuardrailResult(_Model):
    passed: bool
    issues: list[GuardrailIssue]


class ReviewDecision(_Model):
    reviewed_by: str = Field(min_length=1)
    reviewed_at_utc: datetime
    decision: Literal["accepted", "accepted_with_edits", "rejected"]
    edited_narrative: dict[str, str] | None = None
    comments: str | None = None


class AgentState(_Model):
    config: RunConfig
    status: RunStatus = RunStatus.RUNNING
    week: PatientWeek | None = None  # load_patient_week
    data_quality: DataQualityReport | None = None  # assess_data_quality
    domain_results: dict[Domain, DomainResult] = Field(default_factory=dict)  # analyzers
    anomalies: list[Anomaly] = Field(default_factory=list)  # detect_anomalies
    notable_events: list[NotableEvent] = Field(default_factory=list)  # detect_anomalies
    attention_level: Literal["routine", "review", "urgent-review"] | None = None
    observations: list[CrossDomainObservation] = Field(default_factory=list)  # investigate
    candidate_questions: list[Question] = Field(default_factory=list)  # investigate
    relations: list[Relation] = Field(default_factory=list)  # relate_findings (P2)
    knowledge: KnowledgeContext | None = None  # retrieve_context (P2)
    report: dict | None = None  # assemble_report (validates against the JSON Schema)
    narrative_attempts: int = 0  # write_narrative
    narrative_source: Literal["llm", "fallback", "reviewer"] | None = None
    guardrail: GuardrailResult | None = None  # guardrail_check
    review: ReviewDecision | None = None  # submit_review
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)  # all nodes (audit)
    llm_models_used: list[str] = Field(default_factory=list)  # all LLM nodes (audit)
    errors: list[str] = Field(default_factory=list)  # all nodes

    @model_validator(mode="after")
    def _window(self):
        if self.config.window_end <= self.config.window_start:
            raise ValueError("window_end must be after window_start")
        return self

    def to_checkpoint(self) -> str:
        """JSON for human_review: everything except the raw week (privacy, size)."""
        return self.model_dump_json(exclude={"week"}, indent=2)

    @classmethod
    def from_checkpoint(cls, payload: str) -> AgentState:
        return cls.model_validate_json(payload)
