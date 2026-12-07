"""Structured FIPA-ACL message ontology, agent state machine models, and diagnostic schemas."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, Field


class Performative(str, Enum):
    """Supported FIPA-ACL performatives mapped to concrete MAS interaction roles."""

    INFORM = "inform"
    REQUEST = "request"
    QUERY_IF = "query-if"
    QUERY_REF = "query-ref"
    PROPOSE = "propose"
    ACCEPT_PROPOSAL = "accept-proposal"
    REJECT_PROPOSAL = "reject-proposal"
    FAILURE = "failure"
    CONFIRM = "confirm"
    DISCONFIRM = "disconfirm"


class AgentState(str, Enum):
    """Deliberative state machine states for diagnostic agents."""

    INITIALIZING = "INITIALIZING"
    MONITORING = "MONITORING"
    ANOMALY_DETECTED = "ANOMALY_DETECTED"
    INVESTIGATING = "INVESTIGATING"
    REQUESTING_EVIDENCE = "REQUESTING_EVIDENCE"
    EVALUATING_HYPOTHESES = "EVALUATING_HYPOTHESES"
    DIAGNOSIS_SUPPORTED = "DIAGNOSIS_SUPPORTED"
    DIAGNOSIS_UNRESOLVED = "DIAGNOSIS_UNRESOLVED"
    DEGRADED = "DEGRADED"
    STOPPED = "STOPPED"


class HealthStatus(str, Enum):
    """UI and system-level component health classifications."""

    NORMAL = "normal"
    ANOMALY_DETECTED = "anomaly_detected"
    SUSPECTED_ROOT_CAUSE = "suspected_root_cause"
    SUPPORTED_DIAGNOSIS = "supported_diagnosis"
    DOWNSTREAM_SYMPTOM = "downstream_symptom"
    MISSING_DATA = "missing_data"
    AGENT_UNAVAILABLE = "agent_unavailable"
    NOT_MODELLED = "not_modelled"


class DiagnosticHypothesis(BaseModel):
    """Candidate fault hypothesis with explicit evidence accounting."""

    hypothesis_id: str = Field(default_factory=lambda: uuid4().hex[:10])
    component_id: str
    fault_mode: str
    fault_class: str = "unknown"  # abrupt_persistent | drift | intermittent | sensor | nominal
    support_score: float = Field(ge=0.0, le=1.0)
    supporting_evidence: list[str] = Field(default_factory=list)
    contradictory_evidence: list[str] = Field(default_factory=list)
    unavailable_evidence: list[str] = Field(default_factory=list)
    estimated_onset_s: float | None = None
    estimated_parameter: float | None = None
    parameter_name: str | None = None
    is_root_cause: bool = True
    proposed_by: str = ""
    explanation: str = ""


class ACLPayload(BaseModel):
    """Validated inter-agent message body following FIPA-ACL ontology requirements."""

    message_id: str = Field(default_factory=lambda: uuid4().hex[:12])
    conversation_id: str
    sender: str
    recipient: str
    scenario_id: str
    timestamp_utc: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    observation_timestamp_s: float
    performative: Performative
    component_id: str | None = None
    evidence_ids: list[str] = Field(default_factory=list)
    evidence_values: dict[str, Any] = Field(default_factory=dict)
    diagnostic_hypothesis: DiagnosticHypothesis | None = None
    evidence_provenance: str = "nasa_dxc10_adapt_lite"
    quality_info: dict[str, Any] = Field(default_factory=dict)
    requested_info: list[str] = Field(default_factory=list)
    explanation: str = ""
    ttl_seconds: float = 5.0


class MessageLogEntry(BaseModel):
    """Recorded communication event for auditability, metrics, and UI display."""

    seq: int
    message_id: str
    conversation_id: str
    sender: str
    recipient: str
    performative: Performative
    observation_timestamp_s: float
    wall_timestamp_utc: str
    component_id: str | None = None
    evidence_summary: str
    outcome: Literal["delivered", "dropped", "delayed", "duplicate_ignored", "timed_out", "rejected"]
    payload: dict[str, Any]


class ObservationFrame(BaseModel):
    """Single chronological benchmark replay tick (strictly free of ground-truth fault labels)."""

    tick_index: int
    scenario_id: str
    sim_time_s: float
    source_timestamp: str
    readings: dict[str, float | None]
    commanded_actuators: dict[str, bool]


class AgentSnapshot(BaseModel):
    """Inspectable live state of an autonomous diagnostic agent."""

    agent_id: str
    jid: str
    role: str
    state: AgentState
    available: bool = True
    local_scope_components: list[str]
    local_scope_sensors: list[str]
    latest_observations: dict[str, float | None] = Field(default_factory=dict)
    active_anomalies: list[str] = Field(default_factory=list)
    active_hypotheses: list[DiagnosticHypothesis] = Field(default_factory=list)
    pending_requests: list[str] = Field(default_factory=list)
    messages_sent: int = 0
    messages_received: int = 0
    state_history: list[dict[str, Any]] = Field(default_factory=list)


class DiagnosticConclusion(BaseModel):
    """Final or current system-level diagnostic report emitted by Agent E / baselines."""

    strategy: Literal["independent_local", "centralized", "cooperative_mas"]
    scenario_id: str
    sim_time_s: float
    fault_detected: bool
    detection_time_s: float | None = None
    isolation_time_s: float | None = None
    status: Literal["NOMINAL", "DIAGNOSIS_SUPPORTED", "DIAGNOSIS_AMBIGUOUS", "DIAGNOSIS_UNRESOLVED"]
    primary_hypothesis: DiagnosticHypothesis | None = None
    candidate_hypotheses: list[DiagnosticHypothesis] = Field(default_factory=list)
    ambiguity_group: list[str] = Field(default_factory=list)
    downstream_symptoms: list[str] = Field(default_factory=list)
    abort_recommendation: Literal["None", "Abort", "Uncertain"] = "None"
    uncertainty_reason: str = ""
    evidence_provenance: list[str] = Field(default_factory=list)
    explanation: str = ""
    wall_time_ms: float = 0.0
    total_messages: int = 0
    communication_bytes: int = 0
