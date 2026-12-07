"""Benchmark evaluation metrics, confusion matrices, and DXC'10 cost scoring (strictly post-inference)."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from aerodiag.environment.loader import ScenarioGroundTruth
from aerodiag.models.ontology import DiagnosticConclusion


@dataclass
class ScenarioEvaluation:
    scenario_id: str
    strategy: str
    is_nominal: bool
    gt_component: str | None
    gt_mode: str | None
    gt_injection_s: float | None
    gt_recommendation: str
    pred_detected: bool
    pred_component: str | None
    pred_mode: str | None
    pred_status: str
    pred_recommendation: str
    detection_correct: bool
    component_isolated: bool
    mode_identified: bool
    top_k_isolated: bool
    false_positive: bool
    unresolved: bool
    ambiguous: bool
    detection_delay_s: float | None
    isolation_delay_s: float | None
    wall_time_ms: float
    total_messages: int
    communication_bytes: int
    dxc10_cost_case: str
    dxc10_cost: float


def evaluate_conclusion(
    conclusion: DiagnosticConclusion,
    gt: ScenarioGroundTruth,
    c_mission: float = 10.0,
    c_vehicle: float = 100.0,
) -> ScenarioEvaluation:
    """Evaluate a recorded DiagnosticConclusion against isolated ground truth."""
    pred_comp = conclusion.primary_hypothesis.component_id if conclusion.primary_hypothesis else None
    pred_mode = conclusion.primary_hypothesis.fault_mode if conclusion.primary_hypothesis else None

    if gt.is_nominal:
        fp = conclusion.fault_detected
        det_ok = not fp
        comp_ok = not fp
        mode_ok = not fp
        top_k_ok = not fp
        det_delay = None
        iso_delay = None
        actual_abort = False
    else:
        fp = False
        det_ok = conclusion.fault_detected
        comp_ok = conclusion.fault_detected and (pred_comp == gt.component)
        mode_ok = comp_ok and (pred_mode == gt.mode)
        top_k_comps = [h.component_id for h in conclusion.candidate_hypotheses[:3]]
        top_k_ok = conclusion.fault_detected and (gt.component in top_k_comps)
        det_delay = (
            round(max(0.0, conclusion.detection_time_s - gt.injection_time_s), 3)
            if conclusion.detection_time_s is not None and gt.injection_time_s is not None
            else None
        )
        iso_delay = (
            round(max(0.0, conclusion.isolation_time_s - gt.injection_time_s), 3)
            if conclusion.isolation_time_s is not None and gt.injection_time_s is not None and comp_ok
            else None
        )
        actual_abort = gt.correct_recommendation == "Abort"

    pred_abort = conclusion.abort_recommendation == "Abort"
    if actual_abort and pred_abort:
        case, cost = "Case I", 0.0
    elif (not actual_abort) and pred_abort:
        case, cost = "Case II", c_mission
    elif actual_abort and (not pred_abort):
        case, cost = "Case III", c_mission + c_vehicle
    else:
        case, cost = "Case IV", 0.0

    return ScenarioEvaluation(
        scenario_id=conclusion.scenario_id,
        strategy=conclusion.strategy,
        is_nominal=gt.is_nominal,
        gt_component=gt.component,
        gt_mode=gt.mode,
        gt_injection_s=gt.injection_time_s,
        gt_recommendation=gt.correct_recommendation,
        pred_detected=conclusion.fault_detected,
        pred_component=pred_comp,
        pred_mode=pred_mode,
        pred_status=conclusion.status,
        pred_recommendation=conclusion.abort_recommendation,
        detection_correct=det_ok,
        component_isolated=comp_ok,
        mode_identified=mode_ok,
        top_k_isolated=top_k_ok,
        false_positive=fp,
        unresolved=(conclusion.status == "DIAGNOSIS_UNRESOLVED"),
        ambiguous=(conclusion.status in ("DIAGNOSIS_AMBIGUOUS", "DIAGNOSIS_UNRESOLVED")),
        detection_delay_s=det_delay,
        isolation_delay_s=iso_delay,
        wall_time_ms=conclusion.wall_time_ms,
        total_messages=conclusion.total_messages,
        communication_bytes=conclusion.communication_bytes,
        dxc10_cost_case=case,
        dxc10_cost=cost,
    )


def aggregate_metrics(evals: list[ScenarioEvaluation]) -> dict[str, Any]:
    """Compute summary diagnostic & MAS communication metrics with explicit sample sizes."""
    n_total = len(evals)
    faulty = [e for e in evals if not e.is_nominal]
    nominal = [e for e in evals if e.is_nominal]

    tp = sum(1 for e in faulty if e.pred_detected)
    fn = sum(1 for e in faulty if not e.pred_detected)
    fp = sum(1 for e in nominal if e.false_positive)
    tn = sum(1 for e in nominal if not e.false_positive)

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    fpr = fp / len(nominal) if nominal else 0.0

    comp_acc = sum(1 for e in faulty if e.component_isolated) / len(faulty) if faulty else 0.0
    mode_acc = sum(1 for e in faulty if e.mode_identified) / len(faulty) if faulty else 0.0
    top_k_acc = sum(1 for e in faulty if e.top_k_isolated) / len(faulty) if faulty else 0.0
    unresolved_rate = sum(1 for e in evals if e.unresolved) / n_total if n_total else 0.0
    ambiguous_rate = sum(1 for e in evals if e.ambiguous) / n_total if n_total else 0.0

    det_delays = [e.detection_delay_s for e in faulty if e.detection_delay_s is not None]
    iso_delays = [e.isolation_delay_s for e in faulty if e.isolation_delay_s is not None]
    wall_times = [e.wall_time_ms for e in evals]
    msgs = [e.total_messages for e in evals]
    cbytes = [e.communication_bytes for e in evals]

    # Build component confusion counts
    confusion: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for e in evals:
        actual = e.gt_component or "NOMINAL"
        pred = e.pred_component or "NOMINAL"
        confusion[actual][pred] += 1

    return {
        "n_total": n_total,
        "n_nominal": len(nominal),
        "n_faulty": len(faulty),
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "fault_detection_rate": round(recall, 4),
        "false_positive_rate": round(fpr, 4),
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1_score": round(f1, 4),
        "exact_component_isolation_accuracy": round(comp_acc, 4),
        "exact_mode_accuracy": round(mode_acc, 4),
        "top_3_diagnostic_accuracy": round(top_k_acc, 4),
        "unresolved_rate": round(unresolved_rate, 4),
        "ambiguous_rate": round(ambiguous_rate, 4),
        "mean_detection_delay_s": round(sum(det_delays) / len(det_delays), 3) if det_delays else None,
        "mean_isolation_delay_s": round(sum(iso_delays) / len(iso_delays), 3) if iso_delays else None,
        "mean_wall_time_ms": round(sum(wall_times) / len(wall_times), 2) if wall_times else 0.0,
        "mean_messages": round(sum(msgs) / len(msgs), 2) if msgs else 0.0,
        "total_messages": sum(msgs),
        "mean_comm_bytes": round(sum(cbytes) / len(cbytes), 1) if cbytes else 0.0,
        "total_dxc10_cost": round(sum(e.dxc10_cost for e in evals), 2),
        "confusion_matrix": {k: dict(v) for k, v in confusion.items()},
    }
