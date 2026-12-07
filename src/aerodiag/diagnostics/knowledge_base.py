"""Documented fault-signature matrix and consistency reasoning for ADAPT-Lite."""

from __future__ import annotations

from dataclasses import dataclass

from aerodiag.diagnostics.residuals import SensorFeatureState, compute_cross_sensor_invariants
from aerodiag.models.ontology import DiagnosticHypothesis
from aerodiag.models.topology import ABORT_RULES, SENSORS


@dataclass(frozen=True)
class FaultSignatureSpec:
    """Formal qualitative + residual fault signature for a supported component fault."""

    component_id: str
    fault_mode: str
    fault_class: str  # physical_component | sensor
    required_sensors: tuple[str, ...]
    description: str
    source_knowledge: str


FAULT_SIGNATURES: list[FaultSignatureSpec] = [
    FaultSignatureSpec("CB236", "FailedOpen", "physical_component", ("ISH236", "E240", "IT240"), "Main breaker opens: ISH236=0, E240->0, IT240->0", "ADAPT-Lite.xml & DXC10 Table 4"),
    FaultSignatureSpec("EY244", "StuckOpen", "physical_component", ("ESH244A", "E240", "E242", "IT240"), "Main routing relay stuck open: ESH244A=0, E240 high, E242->0, IT240->0", "ADAPT-Lite.xml & DXC10 Fig.4"),
    FaultSignatureSpec("EY260", "StuckOpen", "physical_component", ("E242", "E265", "E281", "IT240"), "Load bank 2 input relay open: E242 nominal, E281->0, E265->0, IT240->0", "ADAPT-Lite.xml & DXC10 Fig.4"),
    FaultSignatureSpec("INV2", "FailedOff", "physical_component", ("E242", "E265", "IT267", "ST516", "IT240", "IT281"), "Inverter 2 stops: E242 & DC branch nominal, E265->0VAC, IT267->0, ST516->0", "ADAPT-Lite.xml & DXC10 Fig.4"),
    FaultSignatureSpec("CB262", "FailedOpen", "physical_component", ("E242", "E265", "IT267", "ST516", "IT240", "IT281"), "AC feeder breaker CB262 opens: DC branch nominal, IT240 drops ~13A (IT240-IT281 ~1.2A), IT267 erratic/0, ST516->0, E265~121.5V", "DXC10 Exp_1174 & ADAPT-Lite.xml"),
    FaultSignatureSpec("CB266", "FailedOpen", "physical_component", ("E265", "IT267", "ST516", "IT240"), "AC load breaker opens: E265>=120V, both AC loads drop (IT267->0, ST516->0)", "ADAPT-Lite.xml & DXC10 Fig.4"),
    FaultSignatureSpec("AC483", "FailedOff", "physical_component", ("E265", "IT267", "ST516", "IT240"), "AC resistor open/off: E265 nominal, ST516~900RPM, IT267 drops ~1.45A (nonzero), IT240 tracks", "ADAPT-Lite.xml & DXC10 Exp_1171"),
    FaultSignatureSpec("AC483", "ResistanceFault", "physical_component", ("E265", "IT267", "ST516", "IT240"), "AC483 resistance offset/drift/intermittent: E265 & ST516 nominal, IT267 shifts and IT240 tracks power balance", "ADAPT-Lite.xml & DXC10 Exp_1147-1156,1183-1184"),
    FaultSignatureSpec("FAN416", "FailedOff", "physical_component", ("E265", "IT267", "ST516", "IT240"), "Fan stops: E265 nominal, ST516->0RPM, IT267 drops ~0.9A (stays ~1.45A), IT240 tracks", "ADAPT-Lite.xml & DXC10 Exp_1176"),
    FaultSignatureSpec("FAN416", "OverSpeed", "physical_component", ("E265", "IT267", "ST516", "IT240"), "Fan overspeed: ST516 > 965RPM, IT267 & IT240 increase proportionally", "DXC10 Table 4 & Exp_1177"),
    FaultSignatureSpec("FAN416", "UnderSpeed", "physical_component", ("E265", "IT267", "ST516", "IT240"), "Fan underspeed: ST516 in [400, 820]RPM, IT267 & IT240 decrease proportionally", "DXC10 Table 4 & Exp_1178"),
    FaultSignatureSpec("DC485", "FailedOff", "physical_component", ("E281", "IT281", "IT240", "E265"), "DC load off: E281 nominal, IT281->0A, IT240 drops ~2.35A, AC branch nominal", "ADAPT-Lite.xml & DXC10 Exp_1175"),
    FaultSignatureSpec("DC485", "ResistanceFault", "physical_component", ("E281", "IT281", "IT240"), "DC485 resistance offset/drift/intermittent: E281 nominal, IT281 shifts, R_dc485 deviates, IT240 tracks", "ADAPT-Lite.xml & DXC10 Exp_1081,1139,1140,1157,1172,1185-1186"),
    FaultSignatureSpec("BAT2", "AbruptParasiticLoad", "physical_component", ("E240", "E242", "E281", "IT240"), "Battery parasitic step drop: E240/E242/E281 drop together (~0.08-0.30V step) without IT240 drop", "ADAPT-Lite.xml & DXC10 Exp_1180"),
]


def _classify_dynamic_mode(feat: SensorFeatureState, base_mode: str) -> str:
    kind = feat.anomaly_kind
    if base_mode == "ResistanceFault":
        if kind == "drift":
            return "ResistanceDrift"
        if kind == "intermittent":
            return "IntermittentResistanceOffset"
        return "ResistanceOffset"
    if base_mode == "SensorFault":
        if kind == "stuck":
            return "Stuck"
        if kind == "drift":
            return "Drift"
        if kind == "intermittent":
            return "IntermittentOffset"
        return "Offset"
    return base_mode


def _estimate_param(feat: SensorFeatureState, fault_mode: str) -> tuple[str | None, float | None]:
    if "Drift" in fault_mode:
        return "Slope", round(feat.post_onset_slope_per_s or feat.slope_per_s, 5)
    if "Stuck" in fault_mode:
        return "StuckAt", round(feat.last_non_null, 4) if feat.last_non_null is not None else None
    if "Intermittent" in fault_mode:
        return "MeanOffset", round(feat.peak_abs_residual, 4)
    if "Offset" in fault_mode:
        return "Offset", round(feat.smoothed_residual, 4)
    return None, None


def _it240_matches_ac_change(f_it240: SensorFeatureState, f_it267: SensorFeatureState, f_e265: SensorFeatureState | None, f_e242: SensorFeatureState | None) -> tuple[bool, bool]:
    """
    Physical conservation check between AC branch current (IT267) and source current (IT240).
    Returns (consistent_with_ac_fault, unavailable_or_small).
    """
    v_ac = f_e265.last_non_null if f_e265 and f_e265.last_non_null and f_e265.last_non_null > 50.0 else 120.4
    v_dc = f_e242.last_non_null if f_e242 and f_e242.last_non_null and f_e242.last_non_null > 10.0 else 23.2
    # Use peak_abs_residual for intermittent faults whose last sample may be nominal
    d_267 = f_it267.peak_abs_residual if f_it267.anomaly_kind == "intermittent" else f_it267.smoothed_residual
    d_240 = f_it240.peak_abs_residual if f_it240.anomaly_kind == "intermittent" else f_it240.smoothed_residual
    expected_d240 = (v_ac * d_267) / (0.825 * v_dc)
    if abs(expected_d240) < 0.25:
        return True, True
    # Must match sign and at least 45% of expected magnitude
    consistent = (d_240 * expected_d240 > 0) and (abs(d_240) >= 0.45 * abs(expected_d240)) and (abs(d_240) <= 1.8 * abs(expected_d240))
    return consistent, False


def _it240_matches_dc_change(f_it240: SensorFeatureState, f_it281: SensorFeatureState) -> bool:
    """Physical current conservation check between DC load current (IT281) and source current (IT240)."""
    d_281 = f_it281.peak_abs_residual if f_it281.anomaly_kind == "intermittent" else f_it281.smoothed_residual
    d_240 = f_it240.peak_abs_residual if f_it240.anomaly_kind == "intermittent" else f_it240.smoothed_residual
    if abs(d_281) < 0.15:
        return True
    return (d_240 * d_281 > 0) and (0.45 * abs(d_281) <= abs(d_240) <= 2.2 * abs(d_281))


def evaluate_hypotheses_from_evidence(
    features: dict[str, SensorFeatureState],
    readings: dict[str, float | None],
    sim_time_s: float,
    allowed_sensors: set[str] | None = None,
) -> tuple[list[DiagnosticHypothesis], list[str], list[str]]:
    """
    Evaluate all plausible physical & sensor fault hypotheses given the visible evidence.
    Missing/unowned sensors are explicitly tracked in `unavailable_evidence`.
    """
    visible = set(SENSORS.keys()) if allowed_sensors is None else set(allowed_sensors)

    def get_feat(sid: str) -> SensorFeatureState | None:
        if sid not in visible:
            return None
        f = features.get(sid)
        if f is None or f.last_non_null is None or f.missing_duration_s > 5.0:
            return None
        return f

    active_anomalies = [
        sid for sid in sorted(visible)
        if (f := features.get(sid)) is not None and f.anomaly_active and f.missing_duration_s <= 5.0
    ]

    f_e240 = get_feat("E240")
    f_e242 = get_feat("E242")
    f_e281 = get_feat("E281")
    f_e265 = get_feat("E265")
    f_it240 = get_feat("IT240")
    f_it267 = get_feat("IT267")
    f_it281 = get_feat("IT281")
    f_st516 = get_feat("ST516")
    f_ish236 = get_feat("ISH236")
    f_esh244a = get_feat("ESH244A")
    f_te228 = get_feat("TE228")

    # Use latest non-null values for multi-rate (1Hz/2Hz/10Hz) cross-sensor invariants
    # so 2Hz/1Hz channels aren't treated as missing on intermediate 10Hz ticks,
    # EXCEPT if a sensor has gone stale/missing for > 5.0 seconds (e.g. masked in E5).
    vis_readings = {
        k: (f.last_non_null if (f := features.get(k)) is not None and f.missing_duration_s <= 5.0 else None)
        for k in visible
    }
    invariants = compute_cross_sensor_invariants(vis_readings)

    hypotheses: list[DiagnosticHypothesis] = []
    downstream_symptoms: list[str] = []

    def score_hypothesis(supp: list[str], contra: list[str], unavail: list[str]) -> float:
        s_w = float(len(supp))
        c_w = 1.6 * float(len(contra))
        u_w = 0.45 * float(len(unavail))
        denom = s_w + c_w + u_w
        if denom <= 0.0:
            return 0.0
        return round(max(0.0, min(1.0, (s_w - 0.6 * len(contra)) / denom)), 4)

    # --- 1. Physical Upstream & Distribution Faults ---
    # 1a. CB236.FailedOpen
    if (f_ish236 and f_ish236.anomaly_kind == "boolean_open") or (f_e240 and f_e240.anomaly_kind == "drop_to_zero"):
        supp, contra, unavail = [], [], []
        if f_ish236:
            (supp if f_ish236.last_non_null < 0.5 else contra).append("ISH236_open")
        else:
            unavail.append("ISH236")
        if f_e240:
            (supp if f_e240.last_non_null < 5.0 else contra).append("E240_zero")
        else:
            unavail.append("E240")
        if f_it240:
            (supp if f_it240.last_non_null < 1.0 else contra).append("IT240_zero")
        else:
            unavail.append("IT240")
        if supp:
            hypotheses.append(DiagnosticHypothesis(
                component_id="CB236", fault_mode="FailedOpen", fault_class="abrupt_persistent",
                support_score=score_hypothesis(supp, contra, unavail),
                supporting_evidence=supp, contradictory_evidence=contra, unavailable_evidence=unavail,
                estimated_onset_s=f_ish236.anomaly_onset_s if f_ish236 else (f_e240.anomaly_onset_s if f_e240 else None),
                explanation="Main breaker CB236 failed open cutting source voltage and current.",
            ))

    # 1b. EY244.StuckOpen
    if (f_esh244a and f_esh244a.anomaly_kind == "boolean_open") or (f_e242 and f_e242.anomaly_kind == "drop_to_zero"):
        supp, contra, unavail = [], [], []
        if f_esh244a:
            (supp if f_esh244a.last_non_null < 0.5 else contra).append("ESH244A_open")
        else:
            unavail.append("ESH244A")
        if f_e242:
            (supp if f_e242.last_non_null < 5.0 else contra).append("E242_zero")
        else:
            unavail.append("E242")
        if f_e240:
            (supp if f_e240.last_non_null > 18.0 else contra).append("E240_energized")
        else:
            unavail.append("E240")
        if f_it240:
            (supp if f_it240.last_non_null < 1.0 else contra).append("IT240_zero")
        else:
            unavail.append("IT240")
        if f_e265:
            (supp if f_e265.last_non_null < 10.0 else contra).append("E265_zero")
        else:
            unavail.append("E265")
        if f_e281:
            (supp if f_e281.last_non_null < 5.0 else contra).append("E281_zero")
        else:
            unavail.append("E281")
        if supp:
            hypotheses.append(DiagnosticHypothesis(
                component_id="EY244", fault_mode="StuckOpen", fault_class="abrupt_persistent",
                support_score=score_hypothesis(supp, contra, unavail),
                supporting_evidence=supp, contradictory_evidence=contra, unavailable_evidence=unavail,
                estimated_onset_s=f_esh244a.anomaly_onset_s if f_esh244a else (f_e242.anomaly_onset_s if f_e242 else None),
                explanation="Relay EY244 stuck open: upstream E240 energized while downstream buses dropped to zero.",
            ))

    # 1c. EY260.StuckOpen
    if (f_e281 and f_e281.anomaly_kind == "drop_to_zero") and (not f_e242 or f_e242.last_non_null > 18.0):
        supp, contra, unavail = ["E281_zero"], [], []
        if f_e242:
            (supp if f_e242.last_non_null > 18.0 else contra).append("E242_energized")
        else:
            unavail.append("E242")
        if f_e265:
            (supp if f_e265.last_non_null < 20.0 else contra).append("E265_zero")
        else:
            unavail.append("E265")
        if f_it240:
            (supp if f_it240.last_non_null < 1.0 else contra).append("IT240_zero")
        else:
            unavail.append("IT240")
        hypotheses.append(DiagnosticHypothesis(
            component_id="EY260", fault_mode="StuckOpen", fault_class="abrupt_persistent",
            support_score=score_hypothesis(supp, contra, unavail),
            supporting_evidence=supp, contradictory_evidence=contra, unavailable_evidence=unavail,
            estimated_onset_s=f_e281.anomaly_onset_s,
            explanation="Relay EY260 stuck open cutting power to both AC and DC branches.",
        ))

    # 1d. INV2.FailedOff vs CB262.FailedOpen (both AC loads lose power while DC branch stays energized!)
    ac_total_loss = (
        (f_e265 and f_e265.anomaly_kind == "drop_to_zero")
        or (f_st516 and f_st516.anomaly_kind == "drop_to_zero" and (not f_it267 or f_it267.smoothed_residual < -1.1))
        or (f_it240 and f_it240.smoothed_residual < -10.0)
    )
    if ac_total_loss and not (f_e242 and f_e242.anomaly_kind == "drop_to_zero"):
        # INV2.FailedOff
        supp_inv, contra_inv, unavail_inv = [], [], []
        if f_e265:
            (supp_inv if f_e265.last_non_null < 20.0 else contra_inv).append("E265_collapsed")
        else:
            unavail_inv.append("E265")
        if f_st516:
            (supp_inv if f_st516.last_non_null < 200.0 else contra_inv).append("ST516_coastdown")
        else:
            unavail_inv.append("ST516")
        if f_it267:
            (supp_inv if f_it267.smoothed_residual < -1.1 else contra_inv).append("IT267_loss")
        else:
            unavail_inv.append("IT267")
        if f_e242:
            (supp_inv if f_e242.last_non_null > 18.0 else contra_inv).append("E242_energized")
        else:
            unavail_inv.append("E242")
        if f_it281:
            (supp_inv if not f_it281.anomaly_active else contra_inv).append("DC_branch_nominal")
        else:
            unavail_inv.append("IT281")
        if f_it240 and f_it281:
            (supp_inv if abs(f_it240.last_non_null - f_it281.last_non_null) < 0.6 else contra_inv).append("IT240_equals_IT281")
        elif not f_it240:
            unavail_inv.append("IT240")
        if supp_inv:
            hypotheses.append(DiagnosticHypothesis(
                component_id="INV2", fault_mode="FailedOff", fault_class="abrupt_persistent",
                support_score=score_hypothesis(supp_inv, contra_inv, unavail_inv),
                supporting_evidence=supp_inv, contradictory_evidence=contra_inv, unavailable_evidence=unavail_inv,
                estimated_onset_s=f_e265.anomaly_onset_s if f_e265 and f_e265.anomaly_onset_s else (f_st516.anomaly_onset_s if f_st516 else None),
                explanation="Inverter INV2 failed off: AC output E265 collapsed to ~0 VAC while DC branch remained nominal.",
            ))

        # CB262.FailedOpen
        supp_cb, contra_cb, unavail_cb = [], [], []
        if f_e265:
            (supp_cb if f_e265.last_non_null > 115.0 else contra_cb).append("E265_live_unloaded")
        else:
            unavail_cb.append("E265")
        if f_st516:
            (supp_cb if f_st516.last_non_null < 200.0 else contra_cb).append("ST516_coastdown")
        else:
            unavail_cb.append("ST516")
        if f_it240 and f_it281:
            diff_dc = f_it240.last_non_null - f_it281.last_non_null
            (supp_cb if (f_it240.anomaly_active and 0.6 <= diff_dc <= 2.5) else contra_cb).append("IT240_standby_gap")
        elif f_it240:
            (supp_cb if f_it240.smoothed_residual < -10.0 else contra_cb).append("IT240_large_drop")
        else:
            unavail_cb.append("IT240")
        if f_it281:
            (supp_cb if not f_it281.anomaly_active else contra_cb).append("DC_branch_nominal")
        else:
            unavail_cb.append("IT281")
        if f_it267:
            (supp_cb if f_it267.smoothed_residual < -0.9 else contra_cb).append("IT267_dropped")
        else:
            unavail_cb.append("IT267")
        if supp_cb:
            hypotheses.append(DiagnosticHypothesis(
                component_id="CB262", fault_mode="FailedOpen", fault_class="abrupt_persistent",
                support_score=score_hypothesis(supp_cb, contra_cb, unavail_cb),
                supporting_evidence=supp_cb, contradictory_evidence=contra_cb, unavailable_evidence=unavail_cb,
                estimated_onset_s=f_it240.anomaly_onset_s if f_it240 and f_it240.anomaly_onset_s else (f_st516.anomaly_onset_s if f_st516 else None),
                explanation="Breaker CB262 failed open on inverter input: both AC loads lost while DC branch stayed energized.",
            ))

    # --- 2. Load Faults (FAN416, AC483, DC485) ---
    # 2a. FAN416 (FailedOff, OverSpeed, UnderSpeed)
    if f_st516 and f_st516.anomaly_active and f_st516.anomaly_kind != "stuck":
        st_val = f_st516.last_non_null
        if st_val < 200.0:
            fmode = "FailedOff"
            expect_dir = -1
        elif f_st516.smoothed_residual > 45.0:
            fmode = "OverSpeed"
            expect_dir = 1
        else:
            fmode = "UnderSpeed"
            expect_dir = -1

        supp, contra, unavail = [f"ST516_{fmode}"], [], []
        if f_e265:
            (supp if f_e265.last_non_null > 115.0 else contra).append("E265_nominal")
        else:
            unavail.append("E265")
        if f_it267:
            if fmode == "FailedOff":
                (supp if (-1.20 < f_it267.smoothed_residual < -0.55) else contra).append("IT267_partial_drop_AC483_on")
            elif fmode == "OverSpeed":
                (supp if f_it267.smoothed_residual > 0.08 else contra).append("IT267_increased")
            else:
                (supp if (-0.45 < f_it267.smoothed_residual < -0.08) else contra).append("IT267_decreased")
        else:
            unavail.append("IT267")
        if f_it240:
            (supp if (f_it240.smoothed_residual * expect_dir > 0.35) else contra).append("IT240_correlated")
        else:
            unavail.append("IT240")
        hypotheses.append(DiagnosticHypothesis(
            component_id="FAN416", fault_mode=fmode, fault_class="abrupt_persistent",
            support_score=score_hypothesis(supp, contra, unavail),
            supporting_evidence=supp, contradictory_evidence=contra, unavailable_evidence=unavail,
            estimated_onset_s=f_st516.anomaly_onset_s,
            explanation=f"FAN416 {fmode}: fan speed shifted {f_st516.smoothed_residual:+.1f} RPM with matching AC/source current shift.",
        ))

    # 2b. AC483 (FailedOff or ResistanceOffset / ResistanceDrift / IntermittentResistanceOffset)
    if f_it267 and f_it267.anomaly_active and not (f_e265 and f_e265.anomaly_kind == "drop_to_zero") and not (f_e242 and f_e242.anomaly_kind == "drop_to_zero"):
        supp, contra, unavail = ["IT267_anomaly"], [], []
        if f_e265:
            (supp if f_e265.last_non_null > 115.0 else contra).append("E265_energized")
        else:
            unavail.append("E265")
        if f_st516:
            (supp if not f_st516.anomaly_active else contra).append("ST516_nominal")
        else:
            unavail.append("ST516")
        if f_it240:
            consistent, _ = _it240_matches_ac_change(f_it240, f_it267, f_e265, f_e242)
            (supp if consistent else contra).append("IT240_power_balance_consistent")
        else:
            unavail.append("IT240")

        if f_it267.smoothed_residual < -1.1 and (-1.8 < f_it267.smoothed_residual):
            fmode = "FailedOff"
            fclass = "abrupt_persistent"
            pname, pval = None, None
        else:
            fmode = _classify_dynamic_mode(f_it267, "ResistanceFault")
            fclass = "drift" if "Drift" in fmode else ("intermittent" if "Intermittent" in fmode else "abrupt_persistent")
            i_ac483_nom = 120.4 / 80.0
            d_267 = f_it267.peak_abs_residual if "Intermittent" in fmode else f_it267.smoothed_residual
            i_ac483_obs = max(0.05, i_ac483_nom + d_267)
            dr = (120.4 / i_ac483_obs) - 80.0
            pname = "Slope" if "Drift" in fmode else ("MeanOffset" if "Intermittent" in fmode else "Offset")
            pval = round(dr, 3)

        hypotheses.append(DiagnosticHypothesis(
            component_id="AC483", fault_mode=fmode, fault_class=fclass,
            support_score=score_hypothesis(supp, contra, unavail),
            supporting_evidence=supp, contradictory_evidence=contra, unavailable_evidence=unavail,
            estimated_onset_s=f_it267.anomaly_onset_s,
            parameter_name=pname, estimated_parameter=pval,
            explanation=f"AC483 {fmode}: AC current shifted {f_it267.smoothed_residual:+.3f}A with E265 and FAN416 nominal.",
        ))

    # 2c. DC485 (FailedOff or ResistanceOffset / ResistanceDrift / IntermittentResistanceOffset)
    if f_it281 and f_it281.anomaly_active and not (f_e281 and f_e281.anomaly_kind == "drop_to_zero") and not (f_e242 and f_e242.anomaly_kind == "drop_to_zero"):
        supp, contra, unavail = ["IT281_anomaly"], [], []
        if f_e281:
            (supp if (not f_e281.anomaly_active or abs(f_e281.smoothed_residual) < 0.6) else contra).append("E281_nominal")
        else:
            unavail.append("E281")
        if f_it267:
            (supp if not f_it267.anomaly_active else contra).append("AC_branch_nominal")
        else:
            unavail.append("IT267")
        if f_it240:
            consistent = _it240_matches_dc_change(f_it240, f_it281)
            (supp if consistent else contra).append("IT240_tracks_IT281")
        else:
            unavail.append("IT240")

        if f_it281.anomaly_kind == "drop_to_zero" or f_it281.last_non_null < 0.2:
            fmode = "FailedOff"
            fclass = "abrupt_persistent"
            pname, pval = None, None
        else:
            fmode = _classify_dynamic_mode(f_it281, "ResistanceFault")
            fclass = "drift" if "Drift" in fmode else ("intermittent" if "Intermittent" in fmode else "abrupt_persistent")
            r_obs = (f_e281.last_non_null / max(0.05, f_it281.last_non_null)) if f_e281 else 9.7
            pname = "Slope" if "Drift" in fmode else ("MeanOffset" if "Intermittent" in fmode else "Offset")
            pval = round(r_obs - 9.7, 3)

        hypotheses.append(DiagnosticHypothesis(
            component_id="DC485", fault_mode=fmode, fault_class=fclass,
            support_score=score_hypothesis(supp, contra, unavail),
            supporting_evidence=supp, contradictory_evidence=contra, unavailable_evidence=unavail,
            estimated_onset_s=f_it281.anomaly_onset_s,
            parameter_name=pname, estimated_parameter=pval,
            explanation=f"DC485 {fmode}: DC current shifted {f_it281.smoothed_residual:+.3f}A while supply bus E281 stayed energized.",
        ))

    # --- 3. Battery AbruptParasiticLoad ---
    if sim_time_s > 20.0 and f_e240 and f_e240.peak_step_drop_3s < -0.070 and not f_e240.anomaly_active:
        supp, contra, unavail = ["E240_common_step_drop"], [], []
        if f_e242:
            (supp if f_e242.peak_step_drop_3s < -0.065 and not invariants["dV_240_242"]["violated"] else contra).append("E242_common_mode_drop")
        else:
            unavail.append("E242")
        if f_e281:
            (supp if f_e281.peak_step_drop_3s < -0.055 else contra).append("E281_common_mode_drop")
        else:
            unavail.append("E281")
        if f_it240:
            (supp if not f_it240.anomaly_active else contra).append("IT240_no_load_step")
        else:
            unavail.append("IT240")
        hypotheses.append(DiagnosticHypothesis(
            component_id="BAT2", fault_mode="AbruptParasiticLoad", fault_class="abrupt_persistent",
            support_score=score_hypothesis(supp, contra, unavail),
            supporting_evidence=supp, contradictory_evidence=contra, unavailable_evidence=unavail,
            estimated_onset_s=f_e240.peak_step_drop_time_s,
            explanation=f"BAT2 AbruptParasiticLoad: common-mode battery voltage step ({f_e240.peak_step_drop_3s:+.3f}V) without load current increase.",
        ))

    # --- 4. Sensor Integrity Hypotheses ---
    if f_e240 and f_e240.anomaly_active and f_e240.last_non_null > 5.0:
        supp, contra, unavail = ["E240_anomaly"], [], []
        if f_e242:
            (supp if (not f_e242.anomaly_active and invariants["dV_240_242"]["violated"]) else contra).append("E242_unchanged")
        else:
            unavail.append("E242")
        if f_e281:
            (supp if not f_e281.anomaly_active else contra).append("E281_nominal")
        else:
            unavail.append("E281")
        fmode = _classify_dynamic_mode(f_e240, "SensorFault")
        pn, pv = _estimate_param(f_e240, fmode)
        hypotheses.append(DiagnosticHypothesis(
            component_id="E240", fault_mode=fmode, fault_class="sensor",
            support_score=score_hypothesis(supp, contra, unavail),
            supporting_evidence=supp, contradictory_evidence=contra, unavailable_evidence=unavail,
            estimated_onset_s=f_e240.anomaly_onset_s, parameter_name=pn, estimated_parameter=pv,
            explanation=f"Sensor E240 {fmode}: E240 deviated while downstream E242/E281 stayed consistent.",
        ))

    if f_e242 and f_e242.anomaly_active and f_e242.last_non_null > 5.0:
        supp, contra, unavail = ["E242_anomaly"], [], []
        if f_e240:
            (supp if (not f_e240.anomaly_active and invariants["dV_240_242"]["violated"]) else contra).append("E240_consistent_upstream")
        else:
            unavail.append("E240")
        if f_e281:
            (supp if (not f_e281.anomaly_active and invariants["dV_242_281"]["violated"]) else contra).append("E281_consistent_downstream")
        else:
            unavail.append("E281")
        fmode = _classify_dynamic_mode(f_e242, "SensorFault")
        pn, pv = _estimate_param(f_e242, fmode)
        hypotheses.append(DiagnosticHypothesis(
            component_id="E242", fault_mode=fmode, fault_class="sensor",
            support_score=score_hypothesis(supp, contra, unavail),
            supporting_evidence=supp, contradictory_evidence=contra, unavailable_evidence=unavail,
            estimated_onset_s=f_e242.anomaly_onset_s, parameter_name=pn, estimated_parameter=pv,
            explanation=f"Sensor E242 {fmode}: E242 broke continuity with both E240 and E281.",
        ))

    if f_e265 and f_e265.anomaly_active:
        supp, contra, unavail = ["E265_anomaly"], [], []
        if f_st516:
            (supp if not f_st516.anomaly_active else contra).append("ST516_nominal")
        else:
            unavail.append("ST516")
        if f_it267:
            (supp if not f_it267.anomaly_active else contra).append("IT267_nominal")
        else:
            unavail.append("IT267")
        if f_it240:
            (supp if not f_it240.anomaly_active else contra).append("IT240_nominal")
        else:
            unavail.append("IT240")
        fmode = "Stuck" if (f_e265.anomaly_kind == "drop_to_zero" and f_st516 and not f_st516.anomaly_active) else _classify_dynamic_mode(f_e265, "SensorFault")
        pn, pv = _estimate_param(f_e265, fmode)
        hypotheses.append(DiagnosticHypothesis(
            component_id="E265", fault_mode=fmode, fault_class="sensor",
            support_score=score_hypothesis(supp, contra, unavail),
            supporting_evidence=supp, contradictory_evidence=contra, unavailable_evidence=unavail,
            estimated_onset_s=f_e265.anomaly_onset_s, parameter_name=pn, estimated_parameter=pv,
            explanation=f"Sensor E265 {fmode}: AC voltage reading failed while AC loads operated normally.",
        ))

    if f_e281 and f_e281.anomaly_active and f_e281.last_non_null > 5.0:
        supp, contra, unavail = ["E281_anomaly"], [], []
        if f_e242:
            (supp if (not f_e242.anomaly_active and invariants["dV_242_281"]["violated"]) else contra).append("E242_nominal")
        else:
            unavail.append("E242")
        if f_it281:
            (supp if not f_it281.anomaly_active else contra).append("IT281_unchanged")
        else:
            unavail.append("IT281")
        fmode = _classify_dynamic_mode(f_e281, "SensorFault")
        pn, pv = _estimate_param(f_e281, fmode)
        hypotheses.append(DiagnosticHypothesis(
            component_id="E281", fault_mode=fmode, fault_class="sensor",
            support_score=score_hypothesis(supp, contra, unavail),
            supporting_evidence=supp, contradictory_evidence=contra, unavailable_evidence=unavail,
            estimated_onset_s=f_e281.anomaly_onset_s, parameter_name=pn, estimated_parameter=pv,
            explanation=f"Sensor E281 {fmode}: E281 deviated without matching change in E242 or IT281.",
        ))

    if f_it240 and f_it240.anomaly_active and not (f_e242 and f_e242.anomaly_kind == "drop_to_zero") and not (f_e240 and f_e240.anomaly_kind == "drop_to_zero"):
        supp, contra, unavail = ["IT240_anomaly"], [], []
        if f_it267:
            (supp if not f_it267.anomaly_active else contra).append("IT267_nominal")
        else:
            unavail.append("IT267")
        if f_it281:
            (supp if not f_it281.anomaly_active else contra).append("IT281_nominal")
        else:
            unavail.append("IT281")
        if f_e265:
            (supp if not f_e265.anomaly_active else contra).append("E265_nominal")
        else:
            unavail.append("E265")
        fmode = _classify_dynamic_mode(f_it240, "SensorFault")
        pn, pv = _estimate_param(f_it240, fmode)
        hypotheses.append(DiagnosticHypothesis(
            component_id="IT240", fault_mode=fmode, fault_class="sensor",
            support_score=score_hypothesis(supp, contra, unavail),
            supporting_evidence=supp, contradictory_evidence=contra, unavailable_evidence=unavail,
            estimated_onset_s=f_it240.anomaly_onset_s, parameter_name=pn, estimated_parameter=pv,
            explanation=f"Sensor IT240 {fmode}: source current deviated without matching downstream load changes.",
        ))

    if f_it267 and f_it267.anomaly_active and not (f_e265 and f_e265.anomaly_kind == "drop_to_zero") and not (f_e242 and f_e242.anomaly_kind == "drop_to_zero"):
        supp, contra, unavail = ["IT267_anomaly"], [], []
        if f_it240:
            consistent, _ = _it240_matches_ac_change(f_it240, f_it267, f_e265, f_e242)
            (supp if not consistent else contra).append("IT240_power_balance_unchanged")
        else:
            unavail.append("IT240")
        if f_st516:
            (supp if not f_st516.anomaly_active else contra).append("ST516_nominal")
        else:
            unavail.append("ST516")
        if f_e265:
            (supp if not f_e265.anomaly_active else contra).append("E265_nominal")
        else:
            unavail.append("E265")
        fmode = _classify_dynamic_mode(f_it267, "SensorFault")
        pn, pv = _estimate_param(f_it267, fmode)
        hypotheses.append(DiagnosticHypothesis(
            component_id="IT267", fault_mode=fmode, fault_class="sensor",
            support_score=score_hypothesis(supp, contra, unavail),
            supporting_evidence=supp, contradictory_evidence=contra, unavailable_evidence=unavail,
            estimated_onset_s=f_it267.anomaly_onset_s, parameter_name=pn, estimated_parameter=pv,
            explanation=f"Sensor IT267 {fmode}: AC current sensor shifted without matching upstream IT240 change.",
        ))

    if f_it281 and f_it281.anomaly_active and not (f_e281 and f_e281.anomaly_kind == "drop_to_zero") and not (f_e242 and f_e242.anomaly_kind == "drop_to_zero"):
        supp, contra, unavail = ["IT281_anomaly"], [], []
        if f_it240:
            consistent = _it240_matches_dc_change(f_it240, f_it281)
            (supp if not consistent else contra).append("IT240_source_current_unchanged")
        else:
            unavail.append("IT240")
        if f_e281:
            (supp if not f_e281.anomaly_active else contra).append("E281_nominal")
        else:
            unavail.append("E281")
        fmode = _classify_dynamic_mode(f_it281, "SensorFault")
        pn, pv = _estimate_param(f_it281, fmode)
        hypotheses.append(DiagnosticHypothesis(
            component_id="IT281", fault_mode=fmode, fault_class="sensor",
            support_score=score_hypothesis(supp, contra, unavail),
            supporting_evidence=supp, contradictory_evidence=contra, unavailable_evidence=unavail,
            estimated_onset_s=f_it281.anomaly_onset_s, parameter_name=pn, estimated_parameter=pv,
            explanation=f"Sensor IT281 {fmode}: DC current sensor shifted while upstream IT240 stayed constant.",
        ))

    if f_st516 and f_st516.anomaly_active and f_st516.anomaly_kind == "stuck":
        supp, contra, unavail = ["ST516_zero_variance_stuck"], [], []
        if f_it267:
            (supp if not f_it267.anomaly_active else contra).append("IT267_nominal")
        else:
            unavail.append("IT267")
        if f_it240:
            (supp if not f_it240.anomaly_active else contra).append("IT240_nominal")
        else:
            unavail.append("IT240")
        pn, pv = _estimate_param(f_st516, "Stuck")
        hypotheses.append(DiagnosticHypothesis(
            component_id="ST516", fault_mode="Stuck", fault_class="sensor",
            support_score=score_hypothesis(supp, contra, unavail),
            supporting_evidence=supp, contradictory_evidence=contra, unavailable_evidence=unavail,
            estimated_onset_s=f_st516.anomaly_onset_s, parameter_name=pn, estimated_parameter=pv,
            explanation=f"Sensor ST516 Stuck at {pv} RPM: zero variance while fan power draw remained nominal.",
        ))

    if f_te228 and f_te228.anomaly_active:
        fmode = _classify_dynamic_mode(f_te228, "SensorFault")
        pn, pv = _estimate_param(f_te228, fmode)
        hypotheses.append(DiagnosticHypothesis(
            component_id="TE228", fault_mode=fmode, fault_class="sensor",
            support_score=0.85,
            supporting_evidence=["TE228_anomaly"], contradictory_evidence=[], unavailable_evidence=[],
            estimated_onset_s=f_te228.anomaly_onset_s, parameter_name=pn, estimated_parameter=pv,
            explanation=f"Temperature sensor TE228 {fmode}.",
        ))

    hypotheses.sort(
        key=lambda h: (h.support_score, len(h.supporting_evidence), -len(h.contradictory_evidence)),
        reverse=True,
    )

    if hypotheses:
        top = hypotheses[0]
        if top.component_id in ("CB236", "EY244", "EY260"):
            downstream_symptoms = ["INV2", "AC483", "FAN416", "DC485"]
        elif top.component_id in ("CB262", "INV2", "CB266"):
            downstream_symptoms = ["AC483", "FAN416"]

    return hypotheses, active_anomalies, downstream_symptoms


def decide_abort_recommendation(hypotheses: list[DiagnosticHypothesis], sim_time_s: float) -> str:
    """Apply DXC'10 Table 4 & Section 2 conditional abort thresholds."""
    if not hypotheses:
        return "None"
    top = hypotheses[0]
    rule = ABORT_RULES.get((top.component_id, top.fault_mode), "None")
    if rule != "Conditional":
        return rule
    if top.component_id in ("AC483", "DC485"):
        val = abs(top.estimated_parameter or 0.0)
        if "Drift" in top.fault_mode and top.estimated_onset_s is not None:
            progressed = val * max(0.0, sim_time_s - top.estimated_onset_s)
            return "Abort" if progressed > (15.0 if top.component_id == "AC483" else 2.5) else "None"
        return "Abort" if val > (12.0 if top.component_id == "AC483" else 2.0) else "None"
    if top.component_id in ("IT240", "IT267", "IT281", "ST516"):
        val = abs(top.estimated_parameter or 0.0)
        return "Abort" if val > 0.5 else "None"
    return "None"
