"""Baseline 1 (Independent Local) and Baseline 2 (Centralized Model-Based) diagnostic reasoners."""

from __future__ import annotations

import time
from typing import Any

from aerodiag.diagnostics.knowledge_base import (
    decide_abort_recommendation,
    evaluate_hypotheses_from_evidence,
)
from aerodiag.diagnostics.residuals import SensorFeatureState
from aerodiag.models.ontology import DiagnosticConclusion, DiagnosticHypothesis, ObservationFrame
from aerodiag.models.topology import AGENT_SCOPES, SENSORS


def run_centralized_baseline(
    scenario_id: str,
    frames: list[ObservationFrame],
) -> DiagnosticConclusion:
    """
    Baseline 2: Credible centralized model-based reasoner receiving all visible observations
    and applying the identical residual + fault-signature knowledge base.
    """
    t_wall0 = time.perf_counter()
    features: dict[str, SensorFeatureState] = {s: SensorFeatureState(s) for s in SENSORS}
    first_detection_s: float | None = None
    first_isolation_s: float | None = None
    last_frame: ObservationFrame | None = None

    for frame in frames:
        last_frame = frame
        for sid, val in frame.readings.items():
            if sid in features:
                features[sid].update(frame.sim_time_s, val)
        if first_detection_s is None and frame.sim_time_s > 15.0:
            if any(f.anomaly_active for f in features.values()) or (
                features["E240"].peak_step_drop_3s < -0.070
            ):
                first_detection_s = frame.sim_time_s

    readings = last_frame.readings if last_frame else {}
    sim_time_s = last_frame.sim_time_s if last_frame else 0.0

    hyps, active_anoms, downstream = evaluate_hypotheses_from_evidence(
        features, readings, sim_time_s, allowed_sensors=None
    )

    if first_detection_s is not None and hyps:
        # Estimate isolation stabilization using final top hypothesis presence
        first_isolation_s = hyps[0].estimated_onset_s or first_detection_s

    wall_ms = (time.perf_counter() - t_wall0) * 1000.0
    return _build_conclusion("centralized", scenario_id, sim_time_s, hyps, active_anoms, downstream, first_detection_s, first_isolation_s, wall_ms, 0, 0)


def run_independent_local_baseline(
    scenario_id: str,
    frames: list[ObservationFrame],
) -> DiagnosticConclusion:
    """
    Baseline 1: Independent local diagnosis WITHOUT any inter-agent evidence exchange.
    Each subsystem agent (source, distribution, load) evaluates ONLY its own local sensors.
    """
    t_wall0 = time.perf_counter()
    features: dict[str, SensorFeatureState] = {s: SensorFeatureState(s) for s in SENSORS}
    first_detection_s: float | None = None
    last_frame: ObservationFrame | None = None

    for frame in frames:
        last_frame = frame
        for sid, val in frame.readings.items():
            if sid in features:
                features[sid].update(frame.sim_time_s, val)
        if first_detection_s is None and frame.sim_time_s > 15.0:
            if any(f.anomaly_active for f in features.values()) or (
                features["E240"].peak_step_drop_3s < -0.070
            ):
                first_detection_s = frame.sim_time_s

    readings = last_frame.readings if last_frame else {}
    sim_time_s = last_frame.sim_time_s if last_frame else 0.0

    # Each local agent runs strictly on its local sensor partition
    local_hyps: list[DiagnosticHypothesis] = []
    all_anoms: list[str] = []
    all_downstream: list[str] = []

    for aid in ("source_agent", "distribution_agent", "load_agent"):
        scope_sensors = set(AGENT_SCOPES[aid]["sensors"])
        hyps_i, anoms_i, down_i = evaluate_hypotheses_from_evidence(
            features, readings, sim_time_s, allowed_sensors=scope_sensors
        )
        for h in hyps_i:
            h.proposed_by = aid
            local_hyps.append(h)
        all_anoms.extend(anoms_i)
        all_downstream.extend(down_i)

    local_hyps.sort(
        key=lambda h: (h.support_score, len(h.supporting_evidence), -len(h.contradictory_evidence)),
        reverse=True,
    )
    first_isolation_s = local_hyps[0].estimated_onset_s if local_hyps else None
    wall_ms = (time.perf_counter() - t_wall0) * 1000.0
    return _build_conclusion(
        "independent_local",
        scenario_id,
        sim_time_s,
        local_hyps,
        sorted(set(all_anoms)),
        sorted(set(all_downstream)),
        first_detection_s,
        first_isolation_s,
        wall_ms,
        0,
        0,
    )


def _build_conclusion(
    strategy: str,
    scenario_id: str,
    sim_time_s: float,
    hyps: list[DiagnosticHypothesis],
    active_anoms: list[str],
    downstream: list[str],
    detection_s: float | None,
    isolation_s: float | None,
    wall_ms: float,
    total_messages: int,
    comm_bytes: int,
) -> DiagnosticConclusion:
    if not hyps and not active_anoms:
        return DiagnosticConclusion(
            strategy=strategy,  # type: ignore[arg-type]
            scenario_id=scenario_id,
            sim_time_s=sim_time_s,
            fault_detected=False,
            status="NOMINAL",
            abort_recommendation="None",
            evidence_provenance=["nasa_dxc10_adapt_lite"],
            explanation="All monitored channels and cross-sensor invariants remained within nominal bounds.",
            wall_time_ms=round(wall_ms, 3),
            total_messages=total_messages,
            communication_bytes=comm_bytes,
        )

    if not hyps and active_anoms:
        return DiagnosticConclusion(
            strategy=strategy,  # type: ignore[arg-type]
            scenario_id=scenario_id,
            sim_time_s=sim_time_s,
            fault_detected=True,
            detection_time_s=detection_s,
            status="DIAGNOSIS_UNRESOLVED",
            abort_recommendation="Uncertain",
            uncertainty_reason=f"Anomalies detected on {active_anoms} but insufficient consistent evidence to isolate a fault.",
            evidence_provenance=["nasa_dxc10_adapt_lite"],
            explanation="Anomaly detected without a supported component hypothesis.",
            wall_time_ms=round(wall_ms, 3),
            total_messages=total_messages,
            communication_bytes=comm_bytes,
        )

    top = hyps[0]
    ambig = [
        f"{h.component_id}.{h.fault_mode}"
        for h in hyps
        if abs(h.support_score - top.support_score) <= 0.08
    ]
    # Deduplicate keeping order
    ambig_unique = list(dict.fromkeys(ambig))

    if top.support_score < 0.45 or len(ambig_unique) > 2:
        status = "DIAGNOSIS_UNRESOLVED" if top.support_score < 0.45 else "DIAGNOSIS_AMBIGUOUS"
        uncert = f"Ambiguous candidates within support margin: {ambig_unique}; unavailable evidence: {top.unavailable_evidence}."
    elif len(ambig_unique) > 1:
        status = "DIAGNOSIS_AMBIGUOUS"
        uncert = f"Near-tied candidates {ambig_unique}; unavailable evidence: {top.unavailable_evidence}."
    else:
        status = "DIAGNOSIS_SUPPORTED"
        uncert = (
            f"Missing evidence {top.unavailable_evidence} did not invalidate top hypothesis."
            if top.unavailable_evidence
            else ""
        )

    rec = decide_abort_recommendation(hyps, sim_time_s)
    return DiagnosticConclusion(
        strategy=strategy,  # type: ignore[arg-type]
        scenario_id=scenario_id,
        sim_time_s=sim_time_s,
        fault_detected=True,
        detection_time_s=detection_s,
        isolation_time_s=isolation_s,
        status=status,  # type: ignore[arg-type]
        primary_hypothesis=top,
        candidate_hypotheses=hyps[:5],
        ambiguity_group=ambig_unique,
        downstream_symptoms=downstream,
        abort_recommendation=rec,  # type: ignore[arg-type]
        uncertainty_reason=uncert,
        evidence_provenance=["nasa_dxc10_adapt_lite"],
        explanation=top.explanation,
        wall_time_ms=round(wall_ms, 3),
        total_messages=total_messages,
        communication_bytes=comm_bytes,
    )
