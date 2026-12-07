"""Deliberative state-machine SPADE Agent base class with FIPA-ACL validation and timeout handling."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from typing import Any

from spade.agent import Agent
from spade.behaviour import CyclicBehaviour
from spade.message import Message

from aerodiag.diagnostics.residuals import SensorFeatureState
from aerodiag.messaging.impairment import CommunicationBusMonitor
from aerodiag.models.ontology import (
    ACLPayload,
    AgentSnapshot,
    AgentState,
    DiagnosticHypothesis,
    Performative,
)


class AeroDiagAgent(Agent):
    """Base autonomous diagnostic SPADE agent with explicit deliberative state machine."""

    def __init__(
        self,
        jid: str,
        password: str,
        agent_id: str,
        role: str,
        scope_components: list[str],
        scope_sensors: list[str],
        bus_monitor: CommunicationBusMonitor,
        scenario_id: str = "",
        disabled: bool = False,
    ) -> None:
        super().__init__(jid, password)
        self.agent_id = agent_id
        self.role = role
        self.scope_components = list(scope_components)
        self.scope_sensors = list(scope_sensors)
        self.bus_monitor = bus_monitor
        self.scenario_id = scenario_id
        self.disabled = disabled

        self.state: AgentState = AgentState.DEGRADED if disabled else AgentState.INITIALIZING
        self.state_history: list[dict[str, Any]] = [
            {"state": self.state.value, "sim_time_s": 0.0, "reason": "initialized"}
        ]
        self.sim_time_s: float = 0.0
        self.local_features: dict[str, SensorFeatureState] = {
            sid: SensorFeatureState(sid) for sid in scope_sensors
        }
        # Evidence shared by peers via FIPA-ACL INFORM / CONFIRM / DISCONFIRM
        self.peer_evidence_features: dict[str, SensorFeatureState] = {}
        self.peer_readings: dict[str, float | None] = {}
        self.peer_anomalies: dict[str, str] = {}
        self.peer_step_drops: dict[str, float] = {}
        self.sensor_integrity_verdicts: dict[str, dict[str, Any]] = {}

        self.active_hypotheses: list[DiagnosticHypothesis] = []
        self.pending_requests: dict[str, dict[str, Any]] = {}  # conv_id -> metadata
        self.seen_message_ids: set[str] = set()
        self.messages_sent: int = 0
        self.messages_received: int = 0
        self.first_detection_s: float | None = None
        self._last_proposed_key: tuple[str, str, str] | None = None
        self._query_sent_for_sensors: set[str] = set()
        self._last_reproposal_time_s: float = -100.0
        self.reasoning_lock = asyncio.Lock()

    def transition_state(self, new_state: AgentState, sim_time_s: float, reason: str) -> None:
        if self.state == new_state:
            return
        self.state = new_state
        self.state_history.append({
            "state": new_state.value,
            "sim_time_s": round(sim_time_s, 3),
            "reason": reason,
        })

    def reset_state(self, scenario_id: str, disabled: bool = False) -> None:
        """Reset all per-scenario beliefs, features, and logs while keeping XMPP connection alive."""
        self.scenario_id = scenario_id
        self.disabled = disabled
        self.state = AgentState.DEGRADED if disabled else AgentState.MONITORING
        self.state_history = [{"state": self.state.value, "sim_time_s": 0.0, "reason": "scenario_reset"}]
        self.sim_time_s = 0.0
        self.local_features = {sid: SensorFeatureState(sid) for sid in self.scope_sensors}
        self.peer_evidence_features.clear()
        self.peer_readings.clear()
        self.peer_anomalies.clear()
        self.peer_step_drops.clear()
        self.sensor_integrity_verdicts.clear()
        self.active_hypotheses.clear()
        self.pending_requests.clear()
        self.seen_message_ids.clear()
        self.messages_sent = 0
        self.messages_received = 0
        self.first_detection_s = None
        self._last_proposed_key = None
        self._query_sent_for_sensors.clear()
        self._last_reproposal_time_s = -100.0

    async def send_acl(self, payload: ACLPayload) -> bool:
        """Send a validated FIPA-ACL JSON message over XMPP, honouring impairment settings."""
        if self.disabled:
            return False
        raw_json = payload.model_dump_json()
        drop_reason = self.bus_monitor.should_drop(self.agent_id, payload.recipient)
        if drop_reason is not None:
            outcome = "dropped" if drop_reason == "dropped" else "timed_out"
            self.bus_monitor.record(payload, outcome=outcome, raw_size_bytes=len(raw_json))
            return False

        delayed = await self.bus_monitor.apply_delay()
        msg = Message(to=f"{payload.recipient}@localhost")
        msg.set_metadata("performative", payload.performative.value)
        msg.set_metadata("conversation-id", payload.conversation_id)
        msg.set_metadata("ontology", "aerodiag-eps-v1")
        msg.set_metadata("language", "json")
        msg.body = raw_json

        # Execute real XMPP send via active SPADE behaviour
        behav = getattr(self, "_dispatcher_behaviour", None)
        if behav is not None:
            await behav.send(msg)
        self.messages_sent += 1
        self.bus_monitor.record(
            payload,
            outcome="delayed" if delayed else "delivered",
            raw_size_bytes=len(raw_json),
        )
        return True

    def expire_timed_out_requests(self, current_sim_time_s: float) -> list[str]:
        """Check for unanswered QUERY requests past TTL; never assume missing replies are normal."""
        expired: list[str] = []
        for conv_id, req in list(self.pending_requests.items()):
            if (current_sim_time_s - req["sent_sim_time_s"]) >= req["ttl_s"]:
                expired.append(conv_id)
                del self.pending_requests[conv_id]
        if expired and self.state == AgentState.REQUESTING_EVIDENCE:
            self.transition_state(
                AgentState.EVALUATING_HYPOTHESES,
                current_sim_time_s,
                f"request_timeout:{expired}",
            )
        return expired

    def snapshot(self) -> AgentSnapshot:
        latest_obs = {
            sid: feat.last_non_null
            for sid, feat in self.local_features.items()
        }
        active_anoms = [
            sid for sid, feat in self.local_features.items() if feat.anomaly_active
        ]
        return AgentSnapshot(
            agent_id=self.agent_id,
            jid=str(self.jid),
            role=self.role,
            state=self.state,
            available=not self.disabled,
            local_scope_components=self.scope_components,
            local_scope_sensors=self.scope_sensors,
            latest_observations=latest_obs,
            active_anomalies=active_anoms,
            active_hypotheses=list(self.active_hypotheses),
            pending_requests=list(self.pending_requests.keys()),
            messages_sent=self.messages_sent,
            messages_received=self.messages_received,
            state_history=list(self.state_history[-25:]),
        )

    class MessageDispatcherBehaviour(CyclicBehaviour):
        """Receives XMPP messages, validates ACL schema, deduplicates, and dispatches to handler."""

        async def on_start(self) -> None:
            self.agent._dispatcher_behaviour = self
            if not self.agent.disabled:
                self.agent.transition_state(AgentState.MONITORING, 0.0, "xmpp_connected")

        async def run(self) -> None:
            msg = await self.receive(timeout=0.2)
            if msg is None:
                return
            if self.agent.disabled:
                return
            try:
                data = json.loads(msg.body)
                payload = ACLPayload.model_validate(data)
            except Exception:
                return

            # Duplicate message check
            if payload.message_id in self.agent.seen_message_ids:
                self.agent.bus_monitor.record(payload, outcome="duplicate_ignored", raw_size_bytes=len(msg.body))
                return
            self.agent.seen_message_ids.add(payload.message_id)

            # Stale message check
            if (self.agent.sim_time_s - payload.observation_timestamp_s) > (payload.ttl_seconds + 20.0):
                self.agent.bus_monitor.record(payload, outcome="timed_out", raw_size_bytes=len(msg.body))
                return

            self.agent.messages_received += 1
            await self.agent.handle_acl(payload)

    async def handle_acl(self, payload: ACLPayload) -> None:
        """Override in subclasses to implement protocol handlers."""
        raise NotImplementedError

    async def setup(self) -> None:
        self.add_behaviour(self.MessageDispatcherBehaviour())
