"""NASA DXC'10 ADAPT-Lite benchmark scenario loader with strict anti-leakage boundary."""

from __future__ import annotations

import json
import math
import random
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from aerodiag.models.ontology import ObservationFrame
from aerodiag.models.topology import DPI_INITIAL_ACTUATORS

ROOT = Path(__file__).resolve().parents[3]
RAW_DPI_DIR = ROOT / "data" / "raw" / "dxc10" / "extracted" / "dpi_sample"
MANIFEST_PATH = ROOT / "data" / "DATA_MANIFEST.json"


@dataclass(frozen=True)
class ScenarioGroundTruth:
    """Ground truth kept strictly isolated from diagnostic inference agents."""

    scenario_id: str
    is_nominal: bool
    component: str | None
    mode: str | None
    injection_time_s: float | None
    parameters: dict[str, float]
    correct_recommendation: str  # None | Abort | Conditional


def _parse_timestamp_utc(ts_str: str) -> float:
    m = re.match(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d+)\s+GMT([+-]\d{2}):(\d{2})$", ts_str.strip())
    if not m:
        raise ValueError(f"Unrecognized timestamp format: {ts_str}")
    dt = datetime.strptime(f"{m.group(1)} {m.group(2)}{m.group(3)}", "%Y-%m-%d %H:%M:%S.%f %z")
    return dt.timestamp()


def list_scenarios() -> list[dict[str, Any]]:
    """Return scenario catalog metadata (excluding raw telemetry)."""
    if MANIFEST_PATH.exists():
        data = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        return data.get("scenarios", [])
    return [
        {"scenario_id": p.stem, "txt_file": str(p.relative_to(ROOT))}
        for p in sorted(RAW_DPI_DIR.glob("*.txt"))
    ]


def load_observation_stream(scenario_id: str) -> list[ObservationFrame]:
    """
    Load chronological sensor observations ONLY for diagnostic replay.

    Explicitly strips:
    - Line 1 ExperimentControl FaultType/FaultMode/FaultLocation metadata
    - Any inline FaultInject rows
    - Any inline AntagonistCommand fault-emulation rows
    """
    txt_path = RAW_DPI_DIR / f"{scenario_id}.txt"
    if not txt_path.exists():
        raise FileNotFoundError(f"Scenario not found: {txt_path}")

    frames: list[ObservationFrame] = []
    with txt_path.open("r", encoding="utf-8") as fh:
        _ctrl_line = fh.readline()  # Intentionally ignored to prevent ground-truth leakage
        hdr_line = fh.readline().strip()
        hdr_parts = hdr_line.split("\t")
        if len(hdr_parts) < 3 or hdr_parts[0] != "SensorData" or hdr_parts[1] != "Time":
            raise ValueError(f"Invalid SensorData header in {txt_path}")
        sensors = hdr_parts[2:]

        t0: float | None = None
        tick = 0
        for line in fh:
            if not line.startswith("AntagonistData\t"):
                # FaultInject and AntagonistCommand lines are NEVER passed to the inference stream
                continue
            parts = line.rstrip("\n").split("\t")
            ts_str = parts[1]
            t_epoch = _parse_timestamp_utc(ts_str)
            if t0 is None:
                t0 = t_epoch
            sim_time = round(t_epoch - t0, 4)

            readings: dict[str, float | None] = {}
            for idx, sname in enumerate(sensors):
                raw_val = parts[2 + idx]
                if raw_val == "NaN":
                    readings[sname] = None
                else:
                    val = float(raw_val)
                    readings[sname] = None if math.isnan(val) else val

            frames.append(
                ObservationFrame(
                    tick_index=tick,
                    scenario_id=scenario_id,
                    sim_time_s=sim_time,
                    source_timestamp=ts_str,
                    readings=readings,
                    commanded_actuators=dict(DPI_INITIAL_ACTUATORS),
                )
            )
            tick += 1

    return frames


def load_ground_truth(scenario_id: str) -> ScenarioGroundTruth:
    """Load ground-truth fault label ONLY for post-diagnosis evaluation."""
    scn_path = RAW_DPI_DIR / f"{scenario_id}.scn"
    if not scn_path.exists():
        raise FileNotFoundError(f"Scenario .scn file not found: {scn_path}")

    comp = None
    mode = None
    inj_s = None
    params: dict[str, float] = {}

    with scn_path.open("r", encoding="utf-8") as sf:
        for line in sf:
            if line.startswith("faultInjection "):
                m = re.search(
                    r"@(\d+).*fault\s*=\s*\{\s*(\w+)\s*=\s*(\w+)\s*\},\s*parameters\s*=\s*\{(.*?)\}",
                    line,
                )
                if m:
                    inj_s = int(m.group(1)) / 1000.0
                    comp = m.group(2)
                    mode = m.group(3)
                    for kv in m.group(4).split(","):
                        kv = kv.strip()
                        if "=" in kv:
                            k, v = kv.split("=", 1)
                            params[k.strip()] = float(v.strip().strip("'\" "))

    is_nom = comp is None
    from aerodiag.models.topology import ABORT_RULES

    if is_nom:
        rec = "None"
    else:
        rec = ABORT_RULES.get((comp, mode), "None")

    return ScenarioGroundTruth(
        scenario_id=scenario_id,
        is_nominal=is_nom,
        component=comp,
        mode=mode,
        injection_time_s=inj_s,
        parameters=params,
        correct_recommendation=rec,
    )


def apply_missing_data_mask(
    frames: list[ObservationFrame],
    drop_sensors: list[str] | None = None,
    drop_rate: float = 0.0,
    seed: int = 42,
) -> list[ObservationFrame]:
    """
    Create a Category-4 modified stress-test copy with simulated sensor dropouts.
    Never modifies the original raw benchmark files.
    """
    rng = random.Random(seed)
    drop_set = set(drop_sensors or [])
    masked: list[ObservationFrame] = []
    for frame in frames:
        new_readings = dict(frame.readings)
        for sname, val in new_readings.items():
            if val is None:
                continue
            if sname in drop_set or (drop_rate > 0.0 and rng.random() < drop_rate):
                new_readings[sname] = None
        masked.append(frame.model_copy(update={"readings": new_readings}))
    return masked
