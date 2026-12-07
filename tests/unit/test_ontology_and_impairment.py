"""Unit tests for FIPA-ACL message ontology validation, deduplication, and bus impairment."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from aerodiag.messaging.impairment import CommunicationBusMonitor, ImpairmentConfig
from aerodiag.models.ontology import ACLPayload, Performative


def test_acl_payload_validation() -> None:
    p = ACLPayload(
        conversation_id="conv-1",
        sender="load_agent",
        recipient="source_agent",
        scenario_id="Exp_1187",
        observation_timestamp_s=132.0,
        performative=Performative.QUERY_REF,
        requested_info=["IT240", "E240"],
    )
    assert p.performative == Performative.QUERY_REF

    with pytest.raises(ValidationError):
        ACLPayload(
            conversation_id="conv-1",
            sender="load_agent",
            recipient="source_agent",
            scenario_id="Exp_1187",
            observation_timestamp_s=132.0,
            performative="invalid-perf",  # type: ignore[arg-type]
        )


def test_impairment_drop_and_disabled_agent() -> None:
    cfg = ImpairmentConfig(message_drop_prob=1.0, disabled_agents={"sensor_agent"}, seed=42)
    mon = CommunicationBusMonitor(cfg)
    assert mon.should_drop("load_agent", "sensor_agent") == "recipient_unavailable"
    assert mon.should_drop("load_agent", "source_agent") == "dropped"

    cfg_ablate = ImpairmentConfig(disable_sensor_integrity=True)
    mon2 = CommunicationBusMonitor(cfg_ablate)
    assert mon2.should_drop("load_agent", "sensor_agent") == "ablation_sensor_agent_disabled"
