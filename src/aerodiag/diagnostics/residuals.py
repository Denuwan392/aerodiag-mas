"""Interpretable residual computation, feature extraction, and analytical redundancy checks."""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from aerodiag.models.topology import NOMINAL_INVARIANTS, SENSORS


def _fast_mean(vals: list[float]) -> float:
    return sum(vals) / len(vals)


def _fast_median(vals: list[float]) -> float:
    s = sorted(vals)
    n = len(s)
    mid = n // 2
    if n & 1:
        return s[mid]
    return 0.5 * (s[mid - 1] + s[mid])


def _fast_pstdev(vals: list[float]) -> float:
    n = len(vals)
    if n <= 1:
        return 0.0
    m = sum(vals) / n
    var = sum((x - m) * (x - m) for x in vals) / n
    return math.sqrt(var) if var > 0.0 else 0.0


@dataclass
class SensorFeatureState:
    """Rolling statistical features for a single sensor channel."""

    sensor_id: str
    latest: float | None = None
    latest_time_s: float | None = None
    last_non_null: float | None = None
    last_non_null_time_s: float | None = None
    baseline_samples: list[float] = field(default_factory=list)
    baseline_mean: float | None = None
    baseline_std: float | None = None
    short_window: deque[tuple[float, float]] = field(default_factory=lambda: deque(maxlen=40))
    medium_window: deque[tuple[float, float]] = field(default_factory=lambda: deque(maxlen=200))
    long_window: deque[tuple[float, float]] = field(default_factory=lambda: deque(maxlen=1000))
    post_onset_samples: list[tuple[float, float]] = field(default_factory=list)
    step_events: list[float] = field(default_factory=list)
    anomaly_active: bool = False
    anomaly_onset_s: float | None = None
    anomaly_kind: str = "nominal"  # nominal | offset | drift | intermittent | stuck | drop_to_zero | boolean_open
    residual: float = 0.0
    smoothed_residual: float = 0.0
    normalized_residual: float = 0.0
    slope_per_s: float = 0.0
    post_onset_slope_per_s: float = 0.0
    step_jump_3s: float = 0.0
    step_drop_3s: float = 0.0
    peak_step_drop_3s: float = 0.0
    peak_step_drop_time_s: float | None = None
    peak_abs_residual: float = 0.0
    consecutive_exceed: int = 0
    missing_duration_s: float = 0.0

    def update(self, sim_time_s: float, value: float | None, baseline_window_s: float = 15.0) -> None:
        self.latest = value
        self.latest_time_s = sim_time_s

        if value is None or math.isnan(value):
            if self.last_non_null_time_s is not None:
                self.missing_duration_s = sim_time_s - self.last_non_null_time_s
            return

        self.last_non_null = value
        self.last_non_null_time_s = sim_time_s
        self.missing_duration_s = 0.0

        # Collect initial per-scenario healthy-start reference (first 15s) to isolate SOC differences
        # across test days while preserving absolute nominal sanity checks.
        if sim_time_s <= baseline_window_s:
            self.baseline_samples.append(value)
            if len(self.baseline_samples) >= 3:
                self.baseline_mean = _fast_median(self.baseline_samples)
                self.baseline_std = _fast_pstdev(self.baseline_samples)

        self.short_window.append((sim_time_s, value))
        self.medium_window.append((sim_time_s, value))
        self.long_window.append((sim_time_s, value))

        spec = SENSORS[self.sensor_id]
        ref_mean = self.baseline_mean if self.baseline_mean is not None else spec.nominal_mean
        noise_floor = max(
            self.baseline_std or 0.0,
            spec.nominal_std if self.sensor_id not in ("E240", "E242", "E281", "IT240", "IT281") else 0.08,
            1e-4,
        )

        # Robust short-window median suppresses 1-sample electrical spikes
        short_vals = [v for t, v in self.short_window if t >= sim_time_s - 4.0]
        if not short_vals:
            short_vals = [value]
        short_med = _fast_median(short_vals)

        # Longer smoothing window for heavily quantized 2Hz RPM sensor ST516
        if self.sensor_id == "ST516":
            med_vals = [v for t, v in self.medium_window if t >= sim_time_s - 15.0]
            smooth_val = _fast_mean(med_vals) if med_vals else short_med
        else:
            smooth_val = short_med

        self.residual = value - ref_mean
        self.smoothed_residual = smooth_val - ref_mean
        self.normalized_residual = self.smoothed_residual / (noise_floor + 1e-6)
        if sim_time_s > baseline_window_s and abs(self.smoothed_residual) > abs(self.peak_abs_residual):
            self.peak_abs_residual = self.smoothed_residual

        # Linear slope over long window (subsampled every 25 samples = ~2.5s for O(1)-amortized speed)
        lw_len = len(self.long_window)
        if lw_len >= 12 and (lw_len % 25 == 0):
            ts = [t for t, _ in self.long_window]
            if ts[-1] - ts[0] >= 10.0:
                self.slope_per_s = _ols_slope(ts, [v for _, v in self.long_window])

        # Abrupt 3s vs preceding 10s step change
        if len(self.medium_window) >= 12:
            t_cut3 = sim_time_s - 3.0
            t_cut13 = sim_time_s - 13.0
            r_sum = 0.0
            r_cnt = 0
            p_sum = 0.0
            p_cnt = 0
            for t, v in self.medium_window:
                if t >= t_cut3:
                    r_sum += v
                    r_cnt += 1
                elif t >= t_cut13:
                    p_sum += v
                    p_cnt += 1
            if r_cnt >= 3 and p_cnt >= 8:
                self.step_drop_3s = (r_sum / r_cnt) - (p_sum / p_cnt)
                if abs(self.step_drop_3s) > abs(self.step_jump_3s):
                    self.step_jump_3s = self.step_drop_3s
                if sim_time_s > 20.0 and self.step_drop_3s < self.peak_step_drop_3s:
                    self.peak_step_drop_3s = self.step_drop_3s
                    self.peak_step_drop_time_s = sim_time_s

        self._classify_anomaly(sim_time_s, value, smooth_val, ref_mean, spec)

    def _classify_anomaly(
        self,
        sim_time_s: float,
        value: float,
        smooth_val: float,
        ref_mean: float,
        spec: Any,
    ) -> None:
        if sim_time_s <= 15.0:
            return

        # 1. Boolean sensor check (require 2 consecutive open samples)
        if spec.is_boolean:
            if value < 0.5:
                self.consecutive_exceed += 1
                if self.consecutive_exceed >= 2:
                    self._mark_anomaly(sim_time_s, "boolean_open")
            else:
                self.consecutive_exceed = 0
            return

        # 2. Drop-to-zero check BEFORE stuck check (a stopped fan at 0 RPM or collapsed bus is drop_to_zero, not stuck sensor)
        if ref_mean > 1.0 and smooth_val < 0.28 * ref_mean and abs(smooth_val - ref_mean) > 0.5:
            self.consecutive_exceed += 1
            if self.consecutive_exceed >= 2:
                self._mark_anomaly(sim_time_s, "drop_to_zero")
                return

        # 3. Stuck / zero-variance check
        if len(self.medium_window) >= 24:
            med_vals = [v for _, v in list(self.medium_window)[-24:]]
            med_std = _fast_pstdev(med_vals)
            normally_varying = self.sensor_id in ("E240", "E242", "E281", "IT240", "IT267", "IT281", "TE228")
            if med_std < 1e-9 and (normally_varying or (abs(value - ref_mean) > 15.0 and value > 10.0)):
                self._mark_anomaly(sim_time_s, "stuck")
                return

        # 4. Calibrated per-sensor thresholds (excluding normal battery SOC discharge on E240/E242/E281)
        thresh_map = {
            "E240": 0.45,
            "E242": 0.45,
            "E281": 0.45,
            "E265": 0.50,
            "IT240": 0.25,
            "IT267": 0.12,
            "IT281": 0.12,
            "ST516": 52.0,
            "TE228": 1.2,
        }
        abs_thresh = thresh_map.get(self.sensor_id, 0.25)

        instant_dev = abs(value - ref_mean)
        smooth_dev = abs(smooth_val - ref_mean)

        # Record distinct excursion bursts on raw (or short-median) signal for intermittent detection
        short_med_vals = [v for t, v in self.short_window if t >= sim_time_s - 0.6]
        burst_val = _fast_median(short_med_vals) if short_med_vals else value
        if abs(burst_val - ref_mean) > abs_thresh:
            if not self.step_events or (sim_time_s - self.step_events[-1]) >= 2.0:
                self.step_events.append(sim_time_s)

        if smooth_dev > abs_thresh:
            self.consecutive_exceed += 1
            if self.consecutive_exceed >= 2:
                if not self.anomaly_active:
                    self._mark_anomaly(sim_time_s, "offset")
        else:
            # Self-clear single glitch if not persistent and fewer than 3 intermittent bursts
            if self.anomaly_active and len(self.step_events) < 3 and self.anomaly_kind not in ("stuck", "drop_to_zero"):
                self.consecutive_exceed = 0
                # If it was triggered previously and returned to nominal, keep monitoring for intermittent
            elif len(self.step_events) >= 3:
                self._mark_anomaly(self.step_events[0], "intermittent")
                return

        if not self.anomaly_active:
            return

        # Refine active anomaly kind: intermittent vs drift vs offset
        self.post_onset_samples.append((sim_time_s, value))
        if len(self.step_events) >= 3:
            # Check if signal genuinely returns near baseline between excursions (>= 25% of medium window within 0.5*thresh)
            mw_vals = [v for _, v in self.medium_window]
            near_ref = sum(1 for v in mw_vals if abs(v - ref_mean) < 0.45 * abs_thresh)
            if near_ref >= 0.25 * len(mw_vals) and abs(smooth_val - ref_mean) < 1.2 * abs_thresh:
                self.anomaly_kind = "intermittent"
                return

        # Distinguish step offset vs linear drift using post-onset slope & excursion growth
        if self.anomaly_onset_s is not None and (sim_time_s - self.anomaly_onset_s) >= 12.0 and (len(self.post_onset_samples) % 5 == 0):
            after_step = [(t, v) for t, v in self.post_onset_samples if t >= self.anomaly_onset_s + 3.0]
            if len(after_step) >= 10:
                self.post_onset_slope_per_s = _ols_slope([t for t, _ in after_step], [v for _, v in after_step])
                min_drift_slope = {
                    "E240": 0.0022,
                    "E242": 0.0022,
                    "E281": 0.0022,
                    "IT240": 0.0020,
                    "IT267": 0.0008,
                    "IT281": 0.0008,
                    "ST516": 0.8,
                    "TE228": 0.015,
                }.get(self.sensor_id, 0.0020)
                first_post = after_step[0][1] - ref_mean
                last_post = after_step[-1][1] - ref_mean
                post_growth = abs(last_post - first_post)
                if abs(self.post_onset_slope_per_s) >= min_drift_slope and post_growth >= 0.35 * max(abs(first_post), abs_thresh):
                    self.anomaly_kind = "drift"
                else:
                    self.anomaly_kind = "offset"

    def _mark_anomaly(self, sim_time_s: float, kind: str) -> None:
        if not self.anomaly_active:
            self.anomaly_active = True
            self.anomaly_onset_s = sim_time_s
        self.anomaly_kind = kind


def _ols_slope(ts: list[float], vs: list[float]) -> float:
    n = len(ts)
    if n < 2:
        return 0.0
    t_m = sum(ts) / n
    v_m = sum(vs) / n
    num = 0.0
    den = 0.0
    for t, v in zip(ts, vs):
        dt = t - t_m
        num += dt * (v - v_m)
        den += dt * dt
    return num / den if den > 1e-9 else 0.0


def compute_cross_sensor_invariants(readings: dict[str, float | None]) -> dict[str, dict[str, Any]]:
    """
    Evaluate physical conservation and Ohm's law consistency across subsystem boundaries.
    Each invariant explicitly tracks whether its required observations are present or unavailable.
    """
    invariants: dict[str, dict[str, Any]] = {}

    e240 = readings.get("E240")
    e242 = readings.get("E242")
    e281 = readings.get("E281")
    e265 = readings.get("E265")
    it240 = readings.get("IT240")
    it267 = readings.get("IT267")
    it281 = readings.get("IT281")
    ish236 = readings.get("ISH236")
    esh244a = readings.get("ESH244A")

    # 1. Source-to-distribution relay voltage continuity: dV = E240 - E242
    if e240 is not None and e242 is not None:
        dv = e240 - e242
        exp = NOMINAL_INVARIANTS["dV_240_242"]["mean"]
        thr = NOMINAL_INVARIANTS["dV_240_242"]["threshold"]
        invariants["dV_240_242"] = {
            "available": True,
            "value": round(dv, 4),
            "expected": exp,
            "residual": round(dv - exp, 4),
            "violated": abs(dv - exp) > thr,
        }
    else:
        invariants["dV_240_242"] = {"available": False, "violated": False}

    # 2. Distribution-to-DC-load-bus voltage continuity: dV = E242 - E281
    if e242 is not None and e281 is not None:
        dv = e242 - e281
        exp = NOMINAL_INVARIANTS["dV_242_281"]["mean"]
        thr = NOMINAL_INVARIANTS["dV_242_281"]["threshold"]
        invariants["dV_242_281"] = {
            "available": True,
            "value": round(dv, 4),
            "expected": exp,
            "residual": round(dv - exp, 4),
            "violated": abs(dv - exp) > thr,
        }
    else:
        invariants["dV_242_281"] = {"available": False, "violated": False}

    # 3. DC485 Ohm's Law consistency: R_dc = E281 / IT281 (nominal ~ 9.70 Ohm)
    if e281 is not None and it281 is not None:
        if abs(it281) > 0.15:
            r_dc = e281 / it281
            exp = NOMINAL_INVARIANTS["R_dc485_ohm"]["mean"]
            thr = NOMINAL_INVARIANTS["R_dc485_ohm"]["threshold"]
            invariants["R_dc485_ohm"] = {
                "available": True,
                "value": round(r_dc, 4),
                "expected": exp,
                "residual": round(r_dc - exp, 4),
                "violated": abs(r_dc - exp) > thr,
            }
        else:
            invariants["R_dc485_ohm"] = {
                "available": True,
                "value": math.inf if e281 > 5.0 else 0.0,
                "expected": NOMINAL_INVARIANTS["R_dc485_ohm"]["mean"],
                "residual": math.inf,
                "violated": e281 > 5.0,
            }
    else:
        invariants["R_dc485_ohm"] = {"available": False, "violated": False}

    # 4. Inverter power conservation: eff = (E265 * IT267) / (E242 * (IT240 - IT281))
    if all(v is not None for v in (e242, e265, it240, it267, it281)):
        i_inv_dc = it240 - it281
        p_dc = e242 * i_inv_dc
        p_ac = e265 * it267
        if p_dc > 20.0 and e265 > 50.0:
            eff = p_ac / p_dc
            exp = NOMINAL_INVARIANTS["inv_eff"]["mean"]
            thr = NOMINAL_INVARIANTS["inv_eff"]["threshold"]
            invariants["inv_power_balance"] = {
                "available": True,
                "value": round(eff, 4),
                "expected": exp,
                "residual": round(eff - exp, 4),
                "violated": abs(eff - exp) > thr,
            }
        else:
            invariants["inv_power_balance"] = {
                "available": True,
                "value": 0.0,
                "expected": NOMINAL_INVARIANTS["inv_eff"]["mean"],
                "residual": -NOMINAL_INVARIANTS["inv_eff"]["mean"],
                "violated": abs(p_ac - 0.825 * p_dc) > 40.0,
            }
    else:
        invariants["inv_power_balance"] = {"available": False, "violated": False}

    # 5. Position sensor vs electrical continuity consistency
    if esh244a is not None and e242 is not None and e240 is not None:
        contradiction = (esh244a < 0.5 and e242 > 15.0) or (esh244a > 0.5 and e240 > 15.0 and e242 < 5.0)
        invariants["ey244_pos_vs_voltage"] = {
            "available": True,
            "esh244a": esh244a,
            "e240": e240,
            "e242": e242,
            "violated": contradiction,
        }
    else:
        invariants["ey244_pos_vs_voltage"] = {"available": False, "violated": False}

    if ish236 is not None and it240 is not None and e240 is not None:
        contradiction = (ish236 < 0.5 and it240 > 1.0) or (ish236 > 0.5 and e240 < 5.0)
        invariants["cb236_pos_vs_current"] = {
            "available": True,
            "ish236": ish236,
            "it240": it240,
            "violated": contradiction,
        }
    else:
        invariants["cb236_pos_vs_current"] = {"available": False, "violated": False}

    return invariants
