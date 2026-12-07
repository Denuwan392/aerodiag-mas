"""Unit tests for residual math, fault signatures, and baseline reasoners."""

from __future__ import annotations

from aerodiag.diagnostics.baselines import run_centralized_baseline, run_independent_local_baseline
from aerodiag.diagnostics.knowledge_base import evaluate_hypotheses_from_evidence
from aerodiag.diagnostics.residuals import SensorFeatureState, compute_cross_sensor_invariants
from aerodiag.environment.loader import load_observation_stream


def test_residual_and_cross_sensor_invariants() -> None:
    feat = SensorFeatureState("E240")
    for i in range(200):
        # Include realistic tiny ADC jitter (real sensors fail 'stuck' if zero-variance!)
        feat.update(i * 0.1, 24.0 + ((i % 3) - 1) * 0.01)
    assert not feat.anomaly_active
    # Sustained excursion across >2s overcomes 4s median spike suppression
    for j in range(25):
        feat.update(20.0 + j * 0.1, 22.5 + ((j % 3) - 1) * 0.01)
    assert feat.anomaly_active
    assert feat.residual < -1.0

    inv = compute_cross_sensor_invariants({
        "E240": 24.0, "E242": 23.92, "E281": 23.44, "IT281": 2.417,
        "E265": 120.4, "IT267": 2.35, "IT240": 16.75, "ESH244A": 1.0, "ISH236": 1.0,
    })
    assert inv["dV_240_242"]["violated"] is False
    assert inv["R_dc485_ohm"]["violated"] is False
    assert inv["inv_power_balance"]["violated"] is False


def test_missing_evidence_not_treated_as_normal() -> None:
    features = {s: SensorFeatureState(s) for s in ("IT267", "E265", "IT240", "ST516")}
    for i in range(180):
        t = i * 0.1
        features["IT267"].update(t, 2.35)
        features["E265"].update(t, 120.4)
        features["IT240"].update(t, 17.0)
        features["ST516"].update(t, 900.0)
    # Inject IT267 shift while restricting allowed_sensors to load_agent only (missing E265, IT240)
    for i in range(180, 240):
        t = i * 0.1
        features["IT267"].update(t, 1.35)
        features["E265"].update(t, 120.4)
        features["IT240"].update(t, 17.0)
        features["ST516"].update(t, 900.0)

    hyps, _, _ = evaluate_hypotheses_from_evidence(
        features,
        {"IT267": 1.35, "ST516": 900.0},
        23.9,
        allowed_sensors={"IT267", "ST516"},
    )
    assert hyps
    assert "E265" in hyps[0].unavailable_evidence or "IT240" in hyps[0].unavailable_evidence
    assert hyps[0].support_score < 1.0


def test_nominal_and_fault_baselines_on_nasa_runs() -> None:
    nom_frames = load_observation_stream("Exp_1127_002_pb_ADAPT-Lite")
    res_nom = run_centralized_baseline("Exp_1127_002_pb_ADAPT-Lite", nom_frames)
    assert res_nom.fault_detected is False
    assert res_nom.status == "NOMINAL"

    # Sensor fault IT267.Offset requires cross-boundary evidence: Centralized succeeds, Local misses!
    flt_frames = load_observation_stream("Exp_1127_023f_pb_ADAPT-Lite")
    res_cent = run_centralized_baseline("Exp_1127_023f_pb_ADAPT-Lite", flt_frames)
    res_loc = run_independent_local_baseline("Exp_1127_023f_pb_ADAPT-Lite", flt_frames)
    assert res_cent.primary_hypothesis is not None
    assert res_cent.primary_hypothesis.component_id == "IT267"
    assert res_loc.primary_hypothesis is not None
    assert res_loc.primary_hypothesis.component_id == "AC483"
