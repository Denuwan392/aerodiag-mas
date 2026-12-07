"""Unit tests for NASA DXC'10 ADAPT-Lite data parsing, anti-leakage, and topology integrity."""

from __future__ import annotations

import pytest

from aerodiag.environment.loader import (
    apply_missing_data_mask,
    list_scenarios,
    load_ground_truth,
    load_observation_stream,
)
from aerodiag.models.topology import AGENT_SCOPES, COMPONENTS, SENSORS, UNMODELLED_AIRCRAFT_SYSTEMS


def test_dataset_inventory_has_39_scenarios() -> None:
    scenarios = list_scenarios()
    assert len(scenarios) == 39


def test_observation_stream_timestamps_monotonic_and_no_leakage() -> None:
    frames = load_observation_stream("Exp_1187_pb_ADAPT-Lite")
    assert len(frames) >= 2380
    for i in range(1, len(frames)):
        assert frames[i].sim_time_s >= frames[i - 1].sim_time_s
    # Ensure ground-truth fields do not exist on ObservationFrame
    dumped = frames[0].model_dump()
    assert "fault" not in dumped
    assert "ground_truth" not in dumped
    assert set(dumped["readings"].keys()) == set(SENSORS.keys())


def test_ground_truth_isolated_loader() -> None:
    gt_nom = load_ground_truth("Exp_1127_002_pb_ADAPT-Lite")
    assert gt_nom.is_nominal is True
    assert gt_nom.component is None

    gt_flt = load_ground_truth("Exp_1187_pb_ADAPT-Lite")
    assert gt_flt.is_nominal is False
    assert gt_flt.component == "EY244"
    assert gt_flt.mode == "StuckOpen"
    assert gt_flt.injection_time_s == pytest.approx(131.6, abs=0.1)


def test_topology_and_agent_partitions_consistent() -> None:
    assert len(COMPONENTS) == 14
    assert len(SENSORS) == 11
    owned_sensors = (
        AGENT_SCOPES["source_agent"]["sensors"]
        + AGENT_SCOPES["distribution_agent"]["sensors"]
        + AGENT_SCOPES["load_agent"]["sensors"]
    )
    assert len(owned_sensors) == len(set(owned_sensors)) == 11
    assert all(u["status"] == "not_modelled" for u in UNMODELLED_AIRCRAFT_SYSTEMS)


def test_category4_missing_data_mask_reproducible_and_non_destructive() -> None:
    frames = load_observation_stream("Exp_1127_002_pb_ADAPT-Lite")
    m1 = apply_missing_data_mask(frames[:100], drop_sensors=["E265"], drop_rate=0.25, seed=42)
    m2 = apply_missing_data_mask(frames[:100], drop_sensors=["E265"], drop_rate=0.25, seed=42)
    assert all(f.readings["E265"] is None for f in m1)
    assert [f.readings for f in m1] == [f.readings for f in m2]
    # Original frames unaffected
    assert any(f.readings["E265"] is not None for f in frames[:100])
