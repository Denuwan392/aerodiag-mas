"""Verified NASA ADAPT-Lite electrical power system topology, sensor specs, and agent boundaries."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class SensorSpec:
    sensor_id: str
    component_type: str
    attached_to: str
    units: str
    rate_hz: float
    range_min: float
    range_max: float
    nominal_mean: float
    nominal_std: float
    nominal_median: float
    nominal_mad: float
    owner_agent: str
    is_boolean: bool = False


@dataclass(frozen=True)
class ComponentSpec:
    component_id: str
    component_type: str
    subsystem: str  # source | distribution | ac_load | dc_load | sensor
    owner_agent: str
    upstream: tuple[str, ...] = ()
    downstream: tuple[str, ...] = ()
    sensors: tuple[str, ...] = ()
    command_name: str | None = None
    nominal_state: str = "Nominal"
    fault_modes: tuple[str, ...] = ()
    description: str = ""


# Nominal statistics verified across the 5 NASA DXC'10 ADAPT-Lite nominal runs
# (Exp_1127_002, Exp_1127_014, Exp_1127_020, Exp_1127_029, Exp_1127_041) via scripts/validate_data.py
SENSORS: dict[str, SensorSpec] = {
    "TE228": SensorSpec("TE228", "TemperatureSensor", "BAT2", "DegF", 1.0, -320.0, 500.0, 74.658752, 0.338401, 74.628975, 0.115356, "source_agent"),
    "ISH236": SensorSpec("ISH236", "PositionSensor", "CB236", "bool", 10.0, 0.0, 1.0, 1.0, 0.0, 1.0, 0.0, "source_agent", is_boolean=True),
    "E240": SensorSpec("E240", "DCVoltageSensor10Hz", "WI240", "VDC", 10.0, 0.0, 60.0, 22.958166, 0.940585, 23.223621, 0.600595, "source_agent"),
    "IT240": SensorSpec("IT240", "DCCurrentTransmitter50", "WI240", "Amps", 10.0, 0.0, 50.0, 17.362316, 0.518937, 17.210008, 0.297168, "source_agent"),
    "ESH244A": SensorSpec("ESH244A", "PositionSensor", "EY244", "bool", 10.0, 0.0, 1.0, 1.0, 0.0, 1.0, 0.0, "distribution_agent", is_boolean=True),
    "E242": SensorSpec("E242", "DCVoltageSensor10Hz", "WI242", "VDC", 10.0, 0.0, 60.0, 22.886513, 0.940342, 23.150377, 0.585945, "distribution_agent"),
    "E265": SensorSpec("E265", "ACVoltageSensor", "WI265", "VAC", 2.0, 0.0, 150.0, 120.431031, 0.027987, 120.439453, 0.0, "distribution_agent"),
    "E281": SensorSpec("E281", "DCVoltageSensor2Hz", "WI281", "VDC", 2.0, 0.0, 60.0, 22.403039, 0.939909, 22.68162, 0.601509, "distribution_agent"),
    "IT267": SensorSpec("IT267", "ACCurrentTransmitter12", "WI267", "Amps", 2.0, 0.0, 12.5, 2.355752, 0.010678, 2.354771, 0.00782, "load_agent"),
    "IT281": SensorSpec("IT281", "DCCurrentTransmitter12", "WI281", "Amps", 2.0, 0.0, 12.5, 2.310545, 0.09529, 2.339131, 0.058652, "load_agent"),
    "ST516": SensorSpec("ST516", "SpeedTransmitter", "FAN416", "RPM", 2.0, 0.0, 600000.0, 893.05, 19.744871, 900.0, 0.0, "load_agent"),
}

# Verified physical invariants computed from the 5 nominal scenarios
NOMINAL_INVARIANTS: dict[str, dict[str, float]] = {
    "dV_240_242": {"mean": 0.071653, "std": 0.0376, "threshold": 0.35},
    "dV_242_281": {"mean": 0.4835, "std": 0.107, "threshold": 0.90},
    "R_dc485_ohm": {"mean": 9.696, "std": 0.088, "threshold": 0.55},
    "inv_eff": {"mean": 0.825, "std": 0.005, "threshold": 0.08},
    "E265_vac": {"mean": 120.431, "std": 0.028, "threshold": 0.60},
    "IT267_amps": {"mean": 2.3558, "std": 0.0107, "threshold": 0.09},
    "ST516_rpm": {"mean": 893.05, "std": 19.745, "threshold": 70.0},
}

# Initial actuator configuration for DXC'10 DPI (Table 2, DXC10_IndustrialTrackDescription.pdf)
DPI_INITIAL_ACTUATORS: dict[str, bool] = {
    "EY236_OP": True,  # True = breaker closed (ISH236 = 1.0)
    "EY244_CL": True,  # True = relay closed (ESH244A = 1.0)
    "EY260_CL": True,
    "EY272_CL": True,
    "EY275_CL": True,
    "EY284_CL": True,
}

# Physical components from ADAPT-Lite.xml & Figure 4 of DXC10_IndustrialTrackDescription.pdf
COMPONENTS: dict[str, ComponentSpec] = {
    "BAT2": ComponentSpec(
        "BAT2", "Battery2x12V100AH", "source", "source_agent",
        upstream=(), downstream=("CB236",), sensors=("TE228", "E240"),
        fault_modes=("AbruptParasiticLoad",),
        description="Two 12V 100Ah Powersonic PS-121000U sealed lead-acid batteries in series (24V nominal)",
    ),
    "CB236": ComponentSpec(
        "CB236", "CircuitBreaker70AmpCmd", "source", "source_agent",
        upstream=("BAT2",), downstream=("EY244",), sensors=("ISH236", "E240", "IT240"),
        command_name="EY236_OP", fault_modes=("FailedOpen", "StuckClosed"),
        description="70A commandable main battery cabinet circuit breaker",
    ),
    "EY244": ComponentSpec(
        "EY244", "Relay", "distribution", "distribution_agent",
        upstream=("CB236",), downstream=("EY260",), sensors=("ESH244A", "E242"),
        command_name="EY244_CL", fault_modes=("StuckOpen", "StuckClosed"),
        description="Primary power routing relay from Battery 2 to Load Bank 2 feeder",
    ),
    "EY260": ComponentSpec(
        "EY260", "Relay", "distribution", "distribution_agent",
        upstream=("EY244",), downstream=("CB262", "CB280"), sensors=("E242",),
        command_name="EY260_CL", fault_modes=("StuckOpen", "StuckClosed"),
        description="Load Bank 2 main bus input relay (no direct position sensor)",
    ),
    "CB262": ComponentSpec(
        "CB262", "CircuitBreaker70Amp", "distribution", "distribution_agent",
        upstream=("EY260",), downstream=("INV2",), sensors=(),
        fault_modes=("FailedOpen",),
        description="70A DC circuit breaker feeding Inverter 2",
    ),
    "INV2": ComponentSpec(
        "INV2", "Inverter", "distribution", "distribution_agent",
        upstream=("CB262",), downstream=("CB266",), sensors=("E265",),
        fault_modes=("FailedOff",),
        description="Xantrex Prosine 1000 DC-to-AC inverter (24VDC -> 120VAC)",
    ),
    "CB266": ComponentSpec(
        "CB266", "CircuitBreaker10Amp", "distribution", "distribution_agent",
        upstream=("INV2",), downstream=("EY272", "EY275"), sensors=("IT267",),
        fault_modes=("FailedOpen",),
        description="10A AC circuit breaker protecting AC Load Bank 2",
    ),
    "EY272": ComponentSpec(
        "EY272", "Relay", "distribution", "distribution_agent",
        upstream=("CB266",), downstream=("AC483",), sensors=(),
        command_name="EY272_CL", fault_modes=("StuckOpen", "StuckClosed"),
        description="AC load branch relay L2C supplying AC483",
    ),
    "EY275": ComponentSpec(
        "EY275", "Relay", "distribution", "distribution_agent",
        upstream=("CB266",), downstream=("FAN416",), sensors=(),
        command_name="EY275_CL", fault_modes=("StuckOpen", "StuckClosed"),
        description="AC load branch relay L2F supplying FAN416",
    ),
    "CB280": ComponentSpec(
        "CB280", "CircuitBreaker4Amp", "distribution", "distribution_agent",
        upstream=("EY260",), downstream=("EY284",), sensors=("E281", "IT281"),
        fault_modes=("FailedOpen",),
        description="4A DC circuit breaker protecting DC Load Bank 2",
    ),
    "EY284": ComponentSpec(
        "EY284", "Relay", "distribution", "distribution_agent",
        upstream=("CB280",), downstream=("DC485",), sensors=(),
        command_name="EY284_CL", fault_modes=("StuckOpen", "StuckClosed"),
        description="DC load branch relay L2H supplying DC485",
    ),
    "AC483": ComponentSpec(
        "AC483", "ACResistor", "ac_load", "load_agent",
        upstream=("EY272",), downstream=(), sensors=("IT267",),
        fault_modes=("FailedOff", "ResistanceOffset", "ResistanceDrift", "IntermittentResistanceOffset"),
        description="80 Ohm nominal AC resistive payload on L2C",
    ),
    "FAN416": ComponentSpec(
        "FAN416", "LargeFan", "ac_load", "load_agent",
        upstream=("EY275",), downstream=(), sensors=("IT267", "ST516"),
        fault_modes=("FailedOff", "OverSpeed", "UnderSpeed"),
        description="120W AC cooling fan on L2F (~900 RPM nominal)",
    ),
    "DC485": ComponentSpec(
        "DC485", "DCResistor", "dc_load", "load_agent",
        upstream=("EY284",), downstream=(), sensors=("E281", "IT281"),
        fault_modes=("FailedOff", "ResistanceOffset", "ResistanceDrift", "IntermittentResistanceOffset"),
        description="9.5 Ohm nominal DC resistive payload on L2H",
    ),
}

# Agent partition definitions (strictly derived from physical subsystem boundaries)
AGENT_SCOPES: dict[str, dict[str, Any]] = {
    "source_agent": {
        "name": "Agent A — Power Source",
        "components": ["BAT2", "CB236"],
        "sensors": ["TE228", "ISH236", "E240", "IT240"],
        "responsibilities": "Monitors battery cabinet voltage, temperature, main breaker state, and total source current.",
    },
    "distribution_agent": {
        "name": "Agent B — Power Distribution",
        "components": ["EY244", "EY260", "CB262", "INV2", "CB266", "CB280", "EY272", "EY275", "EY284"],
        "sensors": ["ESH244A", "E242", "E265", "E281"],
        "responsibilities": "Monitors routing relays, inverter AC output, and AC/DC distribution bus voltages.",
    },
    "load_agent": {
        "name": "Agent C — Electrical Loads",
        "components": ["AC483", "FAN416", "DC485"],
        "sensors": ["IT267", "IT281", "ST516"],
        "responsibilities": "Monitors AC/DC branch load currents and fan speed; separates local load faults from upstream power loss.",
    },
    "sensor_agent": {
        "name": "Agent D — Sensor Integrity",
        "components": list(SENSORS.keys()),
        "sensors": [],  # Does not own raw primary telemetry polling; verifies cross-sensor analytical redundancy on request or anomaly
        "responsibilities": "Evaluates sensor health (stuck, offset, drift, intermittent) via cross-boundary physical invariants.",
    },
    "reporting_agent": {
        "name": "Agent E — Diagnostic Coordinator",
        "components": [],
        "sensors": [],
        "responsibilities": "Collects subsystem proposals, resolves root-cause vs symptom conflicts, tracks uncertainty, and emits reports.",
    },
}

# Non-modelled aircraft systems (explicitly surfaced in UI so unsupported systems are never shown as healthy)
UNMODELLED_AIRCRAFT_SYSTEMS: list[dict[str, str]] = [
    {"id": "ENG", "name": "Propulsion / Engines", "status": "not_modelled", "note": "Outside ADAPT-Lite EPS scope"},
    {"id": "HYD", "name": "Hydraulic Systems", "status": "not_modelled", "note": "Outside ADAPT-Lite EPS scope"},
    {"id": "AVIONICS", "name": "Flight Control & Avionics Bus", "status": "not_modelled", "note": "Outside ADAPT-Lite EPS scope"},
    {"id": "FUEL", "name": "Fuel Management System", "status": "not_modelled", "note": "Outside ADAPT-Lite EPS scope"},
]

# DXC'10 Table 4 static abort recommendations (conditional modes evaluated by estimated magnitude)
ABORT_RULES: dict[tuple[str, str], str] = {
    ("AC483", "FailedOff"): "Abort",
    ("AC483", "ResistanceOffset"): "Conditional",
    ("AC483", "ResistanceDrift"): "Conditional",
    ("AC483", "IntermittentResistanceOffset"): "Conditional",
    ("BAT2", "AbruptParasiticLoad"): "None",
    ("CB236", "FailedOpen"): "Abort",
    ("CB236", "StuckClosed"): "None",
    ("CB262", "FailedOpen"): "Abort",
    ("CB266", "FailedOpen"): "Abort",
    ("CB280", "FailedOpen"): "Abort",
    ("DC485", "FailedOff"): "Abort",
    ("DC485", "ResistanceOffset"): "Conditional",
    ("DC485", "ResistanceDrift"): "Conditional",
    ("DC485", "IntermittentResistanceOffset"): "Conditional",
    ("E240", "Offset"): "None",
    ("E240", "Stuck"): "None",
    ("E240", "Drift"): "None",
    ("E240", "IntermittentOffset"): "None",
    ("E242", "Offset"): "None",
    ("E242", "Stuck"): "None",
    ("E242", "Drift"): "None",
    ("E242", "IntermittentOffset"): "None",
    ("E265", "Offset"): "None",
    ("E265", "Stuck"): "None",
    ("E265", "Drift"): "None",
    ("E265", "IntermittentOffset"): "None",
    ("E281", "Offset"): "None",
    ("E281", "Stuck"): "None",
    ("E281", "Drift"): "None",
    ("E281", "IntermittentOffset"): "None",
    ("ESH244A", "Stuck"): "None",
    ("EY244", "StuckOpen"): "Abort",
    ("EY244", "StuckClosed"): "None",
    ("EY260", "StuckOpen"): "Abort",
    ("EY260", "StuckClosed"): "None",
    ("EY272", "StuckOpen"): "Abort",
    ("EY272", "StuckClosed"): "None",
    ("EY275", "StuckOpen"): "Abort",
    ("EY275", "StuckClosed"): "None",
    ("EY284", "StuckOpen"): "Abort",
    ("EY284", "StuckClosed"): "None",
    ("FAN416", "OverSpeed"): "Abort",
    ("FAN416", "UnderSpeed"): "None",
    ("FAN416", "FailedOff"): "Abort",
    ("INV2", "FailedOff"): "Abort",
    ("ISH236", "Stuck"): "None",
    ("IT240", "Offset"): "Conditional",
    ("IT240", "Stuck"): "Abort",
    ("IT240", "Drift"): "Conditional",
    ("IT240", "IntermittentOffset"): "Conditional",
    ("IT267", "Offset"): "Conditional",
    ("IT267", "Stuck"): "Abort",
    ("IT267", "Drift"): "Conditional",
    ("IT267", "IntermittentOffset"): "Conditional",
    ("IT281", "Offset"): "Conditional",
    ("IT281", "Stuck"): "Abort",
    ("IT281", "Drift"): "Conditional",
    ("IT281", "IntermittentOffset"): "Conditional",
    ("ST516", "Offset"): "Conditional",
    ("ST516", "Stuck"): "Abort",
    ("ST516", "Drift"): "Conditional",
    ("ST516", "IntermittentOffset"): "Conditional",
    ("TE228", "Offset"): "None",
    ("TE228", "Stuck"): "None",
    ("TE228", "Drift"): "None",
    ("TE228", "IntermittentOffset"): "None",
}
