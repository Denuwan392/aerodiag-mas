"""Concrete autonomous SPADE diagnostic agents (A: Source, B: Distribution, C: Load, D: Sensor, E: Reporting)."""

from __future__ import annotations

import asyncio
import statistics
from typing import Any
from uuid import uuid4

from aerodiag.agents.base import AeroDiagAgent
from aerodiag.diagnostics.knowledge_base import (
    decide_abort_recommendation,
    evaluate_hypotheses_from_evidence,
)
from aerodiag.diagnostics.residuals import SensorFeatureState, compute_cross_sensor_invariants
from aerodiag.messaging.impairment import CommunicationBusMonitor
from aerodiag.models.ontology import (
    ACLPayload,
    AgentState,
    DiagnosticConclusion,
    DiagnosticHypothesis,
    ObservationFrame,
    Performative,
)
from aerodiag.models.topology import AGENT_SCOPES, SENSORS


def _serialize_feature(feat: SensorFeatureState) -> dict[str, Any]:
    return {
        "sensor_id": feat.sensor_id,
        "last_non_null": feat.last_non_null,
        "last_non_null_time_s": feat.last_non_null_time_s,
        "baseline_mean": feat.baseline_mean,
        "anomaly_active": feat.anomaly_active,
        "anomaly_onset_s": feat.anomaly_onset_s,
        "anomaly_kind": feat.anomaly_kind,
        "residual": feat.residual,
        "smoothed_residual": feat.smoothed_residual,
        "normalized_residual": feat.normalized_residual,
        "slope_per_s": feat.slope_per_s,
        "post_onset_slope_per_s": feat.post_onset_slope_per_s,
        "step_drop_3s": feat.step_drop_3s,
        "peak_step_drop_3s": feat.peak_step_drop_3s,
        "peak_step_drop_time_s": feat.peak_step_drop_time_s,
        "peak_abs_residual": feat.peak_abs_residual,
        "missing_duration_s": feat.missing_duration_s,
    }


def _deserialize_feature(data: dict[str, Any]) -> SensorFeatureState:
    f = SensorFeatureState(data["sensor_id"])
    for k, v in data.items():
        if hasattr(f, k):
            setattr(f, k, v)
    return f


class SubsystemDiagnosticAgent(AeroDiagAgent):
    """Autonomous diagnostic agent for Source (A), Distribution (B), or Load (C) subsystem."""

    def __init__(
        self,
        jid: str,
        password: str,
        agent_id: str,
        bus_monitor: CommunicationBusMonitor,
        scenario_id: str = "",
        disabled: bool = False,
    ) -> None:
        scope = AGENT_SCOPES[agent_id]
        super().__init__(
            jid=jid,
            password=password,
            agent_id=agent_id,
            role=scope["name"],
            scope_components=scope["components"],
            scope_sensors=scope["sensors"],
            bus_monitor=bus_monitor,
            scenario_id=scenario_id,
            disabled=disabled,
        )
        self._investigated = False
        self._settled_4s_done = False
        self._settled_14s_done = False
        self._last_query_time_s = -100.0
        self._last_proposed_sig: tuple[str, str, float] | None = None
        self._last_local_anom_sig: tuple[tuple[str, str], ...] = ()

    def reset_state(self, scenario_id: str, disabled: bool = False) -> None:
        super().reset_state(scenario_id, disabled=disabled)
        self._investigated = False
        self._settled_4s_done = False
        self._settled_14s_done = False
        self._last_query_time_s = -100.0
        self._last_proposed_sig = None
        self._last_local_anom_sig = ()

    async def perceive_frame(self, frame: ObservationFrame) -> None:
        """Update local observations ONLY for sensors owned by this agent."""
        self.sim_time_s = frame.sim_time_s
        if self.disabled:
            return

        for sid in self.scope_sensors:
            if sid in frame.readings:
                self.local_features[sid].update(frame.sim_time_s, frame.readings[sid])

        self.expire_timed_out_requests(frame.sim_time_s)

        if frame.sim_time_s <= 15.0:
            return

        local_anoms = [sid for sid, f in self.local_features.items() if f.anomaly_active and f.missing_duration_s <= 5.0]
        step_drop_trigger = (
            "E240" in self.local_features
            and self.local_features["E240"].peak_step_drop_3s < -0.070
            and not self.local_features["E240"].anomaly_active
        )

        if not local_anoms and not step_drop_trigger:
            return

        if self.first_detection_s is None:
            self.first_detection_s = frame.sim_time_s

        if self.state == AgentState.MONITORING:
            self.transition_state(
                AgentState.ANOMALY_DETECTED,
                frame.sim_time_s,
                f"local_anomalies={local_anoms or ['E240_step_drop']}",
            )

        # Trigger evidence request on initial detection, anomaly-kind change, stabilization checkpoints (+4s/+14s), or 20s periodic refresh
        anom_sig = tuple(sorted((sid, self.local_features[sid].anomaly_kind) for sid in local_anoms))
        dt_first = frame.sim_time_s - self.first_detection_s
        need_settle_4 = (not self._settled_4s_done) and dt_first >= 4.0
        need_settle_14 = (not self._settled_14s_done) and dt_first >= 14.0
        if need_settle_4:
            self._settled_4s_done = True
        if need_settle_14:
            self._settled_14s_done = True
        sig_changed = anom_sig != self._last_local_anom_sig and (frame.sim_time_s - self._last_query_time_s) >= 1.5
        if (not self._investigated) or sig_changed or need_settle_4 or need_settle_14 or ((frame.sim_time_s - self._last_query_time_s) >= 20.0):
            self._last_local_anom_sig = anom_sig
            await self.initiate_investigation(frame.sim_time_s)

    async def initiate_investigation(self, sim_time_s: float) -> None:
        self._investigated = True
        self._last_query_time_s = sim_time_s
        self.transition_state(AgentState.INVESTIGATING, sim_time_s, "evaluating_boundary_needs")

        if self.bus_monitor.impairment.disable_cross_queries:
            # E7 ablation: no boundary queries, evaluate locally immediately
            await self.evaluate_and_propose(sim_time_s)
            return

        self.transition_state(AgentState.REQUESTING_EVIDENCE, sim_time_s, "querying_peers_for_boundary_evidence")
        partners = [aid for aid in ("source_agent", "distribution_agent", "load_agent") if aid != self.agent_id]
        local_snapshot = {sid: _serialize_feature(f) for sid, f in self.local_features.items()}

        for partner in partners:
            conv_id = f"qref-{self.agent_id}-{partner}-{uuid4().hex[:6]}"
            requested = AGENT_SCOPES[partner]["sensors"]
            self.pending_requests[conv_id] = {
                "target": partner,
                "sent_sim_time_s": sim_time_s,
                "ttl_s": 5.0,
                "requested": requested,
            }
            await self.send_acl(
                ACLPayload(
                    conversation_id=conv_id,
                    sender=self.agent_id,
                    recipient=partner,
                    scenario_id=self.scenario_id,
                    observation_timestamp_s=sim_time_s,
                    performative=Performative.QUERY_REF,
                    component_id=self.scope_components[0] if self.scope_components else None,
                    evidence_ids=list(self.scope_sensors),
                    evidence_values=local_snapshot,
                    requested_info=requested,
                    explanation=f"{self.agent_id} requests boundary telemetry {requested} at t={sim_time_s:.1f}s",
                )
            )

        # Also query Agent D (Sensor Integrity) if not ablated
        anomalous_local = [sid for sid, f in self.local_features.items() if f.anomaly_active]
        if anomalous_local:
            conv_d = f"qif-{self.agent_id}-sensor-{uuid4().hex[:6]}"
            self.pending_requests[conv_d] = {
                "target": "sensor_agent",
                "sent_sim_time_s": sim_time_s,
                "ttl_s": 5.0,
                "requested": anomalous_local,
            }
            await self.send_acl(
                ACLPayload(
                    conversation_id=conv_d,
                    sender=self.agent_id,
                    recipient="sensor_agent",
                    scenario_id=self.scenario_id,
                    observation_timestamp_s=sim_time_s,
                    performative=Performative.QUERY_IF,
                    component_id=anomalous_local[0],
                    evidence_ids=anomalous_local,
                    evidence_values=local_snapshot,
                    requested_info=["sensor_integrity_check"],
                    explanation=f"{self.agent_id} queries sensor integrity for {anomalous_local}",
                )
            )

    async def evaluate_and_propose(self, sim_time_s: float) -> None:
        """Evaluate hypotheses using local + XMPP-received peer evidence, then PROPOSE to Agent E."""
        async with self.reasoning_lock:
            self.transition_state(AgentState.EVALUATING_HYPOTHESES, sim_time_s, "evaluating_with_available_evidence")
            combined_features: dict[str, SensorFeatureState] = dict(self.local_features)
            for sid, pfeat in self.peer_evidence_features.items():
                if sid not in combined_features:
                    combined_features[sid] = pfeat

            allowed = set(combined_features.keys())
            readings = {
                sid: (f.last_non_null if f.missing_duration_s <= 5.0 else None)
                for sid, f in combined_features.items()
            }
            hyps, active_anoms, _ = evaluate_hypotheses_from_evidence(
                combined_features, readings, sim_time_s, allowed_sensors=allowed
            )

            # Filter hypotheses to those relevant to this agent's observations or sensor verdicts
            self.active_hypotheses = hyps[:5]
            if not hyps:
                self.transition_state(AgentState.DIAGNOSIS_UNRESOLVED, sim_time_s, "no_supported_hypothesis")
                return

            top = hyps[0]
            if top.support_score >= 0.45:
                self.transition_state(
                    AgentState.DIAGNOSIS_SUPPORTED,
                    sim_time_s,
                    f"top={top.component_id}.{top.fault_mode}({top.support_score:.2f})",
                )
            else:
                self.transition_state(
                    AgentState.DIAGNOSIS_UNRESOLVED,
                    sim_time_s,
                    f"low_support={top.support_score:.2f} missing={top.unavailable_evidence}",
                )

            sig = (top.component_id, top.fault_mode, round(top.support_score, 2))
            if sig != self._last_proposed_sig or (sim_time_s - self._last_reproposal_time_s) >= 35.0:
                self._last_proposed_sig = sig
                self._last_reproposal_time_s = sim_time_s
                top_copy = top.model_copy(update={"proposed_by": self.agent_id})
                await self.send_acl(
                    ACLPayload(
                        conversation_id=f"prop-{self.agent_id}-{uuid4().hex[:6]}",
                        sender=self.agent_id,
                        recipient="reporting_agent",
                        scenario_id=self.scenario_id,
                        observation_timestamp_s=sim_time_s,
                        performative=Performative.PROPOSE,
                        component_id=top.component_id,
                        evidence_ids=top.supporting_evidence,
                        evidence_values={
                            "all_candidates": [h.model_copy(update={"proposed_by": self.agent_id}).model_dump() for h in hyps[:4]],
                            "first_detection_s": self.first_detection_s,
                            "active_anomalies": active_anoms,
                        },
                        diagnostic_hypothesis=top_copy,
                        quality_info={"unavailable_evidence": top.unavailable_evidence, "state": self.state.value},
                        explanation=top.explanation,
                    )
                )

    async def handle_acl(self, payload: ACLPayload) -> None:
        if payload.performative == Performative.QUERY_REF:
            # Peer requests our local telemetry features
            if not self.local_features:
                await self.send_acl(
                    ACLPayload(
                        conversation_id=payload.conversation_id,
                        sender=self.agent_id,
                        recipient=payload.sender,
                        scenario_id=self.scenario_id,
                        observation_timestamp_s=self.sim_time_s,
                        performative=Performative.FAILURE,
                        explanation=f"{self.agent_id} has no local sensor observations available.",
                    )
                )
                return

            # Also absorb any evidence values the requester shared in the query
            for sid, fdict in payload.evidence_values.items():
                if isinstance(fdict, dict) and "sensor_id" in fdict:
                    self.peer_evidence_features[sid] = _deserialize_feature(fdict)

            reply_vals = {
                sid: _serialize_feature(self.local_features[sid])
                for sid in (payload.requested_info or self.scope_sensors)
                if sid in self.local_features
            }
            await self.send_acl(
                ACLPayload(
                    conversation_id=payload.conversation_id,
                    sender=self.agent_id,
                    recipient=payload.sender,
                    scenario_id=self.scenario_id,
                    observation_timestamp_s=self.sim_time_s,
                    performative=Performative.INFORM,
                    evidence_ids=list(reply_vals.keys()),
                    evidence_values=reply_vals,
                    explanation=f"{self.agent_id} supplies {list(reply_vals.keys())} at t={self.sim_time_s:.1f}s",
                )
            )
            if (
                self.first_detection_s is not None
                and not self.pending_requests
                and (self.sim_time_s - self._last_reproposal_time_s) >= 2.0
            ):
                await self.evaluate_and_propose(self.sim_time_s)

        elif payload.performative in (Performative.INFORM, Performative.CONFIRM, Performative.DISCONFIRM, Performative.FAILURE):
            self.pending_requests.pop(payload.conversation_id, None)
            if payload.performative == Performative.INFORM:
                for sid, fdict in payload.evidence_values.items():
                    if isinstance(fdict, dict) and "sensor_id" in fdict:
                        self.peer_evidence_features[sid] = _deserialize_feature(fdict)
            elif payload.performative in (Performative.CONFIRM, Performative.DISCONFIRM):
                if payload.component_id:
                    self.sensor_integrity_verdicts[payload.component_id] = {
                        "verdict": payload.performative.value,
                        "details": payload.evidence_values,
                        "explanation": payload.explanation,
                    }

            if self.state in (AgentState.REQUESTING_EVIDENCE, AgentState.ANOMALY_DETECTED, AgentState.INVESTIGATING, AgentState.DIAGNOSIS_SUPPORTED, AgentState.DIAGNOSIS_UNRESOLVED):
                if not self.pending_requests:
                    await self.evaluate_and_propose(self.sim_time_s)

        elif payload.performative in (Performative.ACCEPT_PROPOSAL, Performative.REJECT_PROPOSAL):
            if payload.performative == Performative.REJECT_PROPOSAL and payload.explanation:
                self.state_history.append({
                    "state": self.state.value,
                    "sim_time_s": round(self.sim_time_s, 3),
                    "reason": f"proposal_rejected:{payload.explanation[:80]}",
                })


class SensorIntegrityAgent(AeroDiagAgent):
    """Agent D: Evaluates sensor faults vs physical component faults using cross-boundary evidence."""

    def __init__(
        self,
        jid: str,
        password: str,
        bus_monitor: CommunicationBusMonitor,
        scenario_id: str = "",
        disabled: bool = False,
    ) -> None:
        scope = AGENT_SCOPES["sensor_agent"]
        super().__init__(
            jid=jid,
            password=password,
            agent_id="sensor_agent",
            role=scope["name"],
            scope_components=scope["components"],
            scope_sensors=[],
            bus_monitor=bus_monitor,
            scenario_id=scenario_id,
            disabled=disabled,
        )
        self._pending_queries: dict[str, ACLPayload] = {}
        self._peer_fetch_time: dict[str, float] = {}
        self._reported_sensor_fault: str | None = None

    def reset_state(self, scenario_id: str, disabled: bool = False) -> None:
        super().reset_state(scenario_id, disabled=disabled)
        self._pending_queries.clear()
        self._peer_fetch_time.clear()
        self._reported_sensor_fault = None

    async def handle_acl(self, payload: ACLPayload) -> None:
        if payload.performative == Performative.QUERY_IF:
            self.sim_time_s = max(self.sim_time_s, payload.observation_timestamp_s)
            self._peer_fetch_time[payload.sender] = self.sim_time_s
            self.transition_state(AgentState.INVESTIGATING, self.sim_time_s, f"checking_sensor_integrity:{payload.evidence_ids}")
            for sid, fdict in payload.evidence_values.items():
                if isinstance(fdict, dict) and "sensor_id" in fdict:
                    self.peer_evidence_features[sid] = _deserialize_feature(fdict)

            # Request missing or stale (>1.0s old) cross-check sensors from peer agents
            missing_owners = [
                aid for aid in ("source_agent", "distribution_agent", "load_agent")
                if aid != payload.sender and (
                    any(s not in self.peer_evidence_features for s in AGENT_SCOPES[aid]["sensors"])
                    or (self.sim_time_s - self._peer_fetch_time.get(aid, -100.0)) > 1.0
                )
            ]
            if missing_owners and not self.bus_monitor.impairment.disable_cross_queries:
                self.transition_state(AgentState.REQUESTING_EVIDENCE, self.sim_time_s, f"querying_{missing_owners}")
                self._pending_queries[payload.conversation_id] = payload
                for owner in missing_owners:
                    sub_cid = f"dref-{owner}-{uuid4().hex[:6]}"
                    self.pending_requests[sub_cid] = {
                        "parent_conv": payload.conversation_id,
                        "target": owner,
                        "sent_sim_time_s": self.sim_time_s,
                        "ttl_s": 4.0,
                    }
                    await self.send_acl(
                        ACLPayload(
                            conversation_id=sub_cid,
                            sender=self.agent_id,
                            recipient=owner,
                            scenario_id=self.scenario_id,
                            observation_timestamp_s=self.sim_time_s,
                            performative=Performative.QUERY_REF,
                            requested_info=AGENT_SCOPES[owner]["sensors"],
                            explanation=f"Agent D requests {AGENT_SCOPES[owner]['sensors']} for analytical redundancy check.",
                        )
                    )
                return

            await self._resolve_integrity_query(payload)

        elif payload.performative in (Performative.INFORM, Performative.FAILURE):
            req = self.pending_requests.pop(payload.conversation_id, None)
            if payload.performative == Performative.INFORM:
                self._peer_fetch_time[payload.sender] = self.sim_time_s
                for sid, fdict in payload.evidence_values.items():
                    if isinstance(fdict, dict) and "sensor_id" in fdict:
                        self.peer_evidence_features[sid] = _deserialize_feature(fdict)
            if req:
                parent_cid = req["parent_conv"]
                still_waiting = any(r.get("parent_conv") == parent_cid for r in self.pending_requests.values())
                if not still_waiting and parent_cid in self._pending_queries:
                    orig = self._pending_queries.pop(parent_cid)
                    await self._resolve_integrity_query(orig)

    async def flush_expired_queries(self, sim_time_s: float) -> None:
        expired = self.expire_timed_out_requests(sim_time_s)
        if expired and self._pending_queries:
            for cid, orig in list(self._pending_queries.items()):
                self._pending_queries.pop(cid, None)
                await self._resolve_integrity_query(orig)

    async def _resolve_integrity_query(self, orig: ACLPayload) -> None:
        self.transition_state(AgentState.EVALUATING_HYPOTHESES, self.sim_time_s, "evaluating_analytical_redundancy")
        readings = {
            sid: (f.last_non_null if f.missing_duration_s <= 5.0 else None)
            for sid, f in self.peer_evidence_features.items()
        }
        if len(readings) < 2:
            self.transition_state(AgentState.DIAGNOSIS_UNRESOLVED, self.sim_time_s, "insufficient_cross_sensor_data")
            await self.send_acl(
                ACLPayload(
                    conversation_id=orig.conversation_id,
                    sender=self.agent_id,
                    recipient=orig.sender,
                    scenario_id=self.scenario_id,
                    observation_timestamp_s=self.sim_time_s,
                    performative=Performative.FAILURE,
                    component_id=orig.component_id,
                    explanation="Insufficient cross-boundary evidence to determine sensor integrity.",
                )
            )
            return

        hyps, _, _ = evaluate_hypotheses_from_evidence(
            self.peer_evidence_features,
            readings,
            self.sim_time_s,
            allowed_sensors=set(self.peer_evidence_features.keys()),
        )
        sensor_hyps = [h for h in hyps if h.fault_class == "sensor"]
        top_sensor = sensor_hyps[0] if sensor_hyps else None
        top_overall = hyps[0] if hyps else None

        is_sensor_fault = (
            top_sensor is not None
            and top_overall is not None
            and top_sensor.component_id == top_overall.component_id
            and top_sensor.support_score >= 0.50
        )

        if is_sensor_fault and top_sensor is not None:
            self._reported_sensor_fault = top_sensor.component_id
            self.active_hypotheses = [top_sensor.model_copy(update={"proposed_by": self.agent_id})]
            self.transition_state(AgentState.DIAGNOSIS_SUPPORTED, self.sim_time_s, f"confirmed_sensor_fault:{top_sensor.component_id}")
            await self.send_acl(
                ACLPayload(
                    conversation_id=orig.conversation_id,
                    sender=self.agent_id,
                    recipient=orig.sender,
                    scenario_id=self.scenario_id,
                    observation_timestamp_s=self.sim_time_s,
                    performative=Performative.CONFIRM,
                    component_id=top_sensor.component_id,
                    diagnostic_hypothesis=self.active_hypotheses[0],
                    evidence_ids=top_sensor.supporting_evidence,
                    explanation=top_sensor.explanation,
                )
            )
            await self.send_acl(
                ACLPayload(
                    conversation_id=f"dprop-{uuid4().hex[:6]}",
                    sender=self.agent_id,
                    recipient="reporting_agent",
                    scenario_id=self.scenario_id,
                    observation_timestamp_s=self.sim_time_s,
                    performative=Performative.PROPOSE,
                    component_id=top_sensor.component_id,
                    diagnostic_hypothesis=self.active_hypotheses[0],
                    evidence_ids=top_sensor.supporting_evidence,
                    explanation=top_sensor.explanation,
                )
            )
        else:
            if self._reported_sensor_fault is not None:
                prev_comp = self._reported_sensor_fault
                self._reported_sensor_fault = None
                self.active_hypotheses.clear()
                await self.send_acl(
                    ACLPayload(
                        conversation_id=f"dretr-{uuid4().hex[:6]}",
                        sender=self.agent_id,
                        recipient="reporting_agent",
                        scenario_id=self.scenario_id,
                        observation_timestamp_s=self.sim_time_s,
                        performative=Performative.DISCONFIRM,
                        component_id=prev_comp,
                        explanation=f"Retracting prior sensor fault claim on {prev_comp} after refreshed cross-boundary evidence.",
                    )
                )
            self.transition_state(AgentState.MONITORING, self.sim_time_s, "sensor_integrity_consistent_with_physical_fault")
            await self.send_acl(
                ACLPayload(
                    conversation_id=orig.conversation_id,
                    sender=self.agent_id,
                    recipient=orig.sender,
                    scenario_id=self.scenario_id,
                    observation_timestamp_s=self.sim_time_s,
                    performative=Performative.DISCONFIRM,
                    component_id=orig.component_id,
                    explanation=f"Sensor integrity checks DISCONFIRM isolated sensor fault on {orig.evidence_ids}.",
                )
            )


class ReportingCoordinatorAgent(AeroDiagAgent):
    """
    Agent E: Diagnostic Reporting & Coordination Agent.
    Does NOT receive raw telemetry or execute residual thresholds itself;
    synthesizes proposals from A, B, C, D and enforces causal root-cause consistency.
    """

    def __init__(
        self,
        jid: str,
        password: str,
        bus_monitor: CommunicationBusMonitor,
        scenario_id: str = "",
        disabled: bool = False,
    ) -> None:
        scope = AGENT_SCOPES["reporting_agent"]
        super().__init__(
            jid=jid,
            password=password,
            agent_id="reporting_agent",
            role=scope["name"],
            scope_components=[],
            scope_sensors=[],
            bus_monitor=bus_monitor,
            scenario_id=scenario_id,
            disabled=disabled,
        )
        self.received_proposals: dict[str, list[DiagnosticHypothesis]] = {}
        self.agent_detections: dict[str, float] = {}
        self.sensor_verdicts: dict[str, DiagnosticHypothesis] = {}

    def reset_state(self, scenario_id: str, disabled: bool = False) -> None:
        super().reset_state(scenario_id, disabled=disabled)
        self.received_proposals.clear()
        self.agent_detections.clear()
        self.sensor_verdicts.clear()

    async def handle_acl(self, payload: ACLPayload) -> None:
        self.sim_time_s = max(self.sim_time_s, payload.observation_timestamp_s)
        if payload.performative == Performative.PROPOSE:
            self.transition_state(AgentState.EVALUATING_HYPOTHESES, self.sim_time_s, f"received_proposal_from:{payload.sender}")
            if payload.evidence_values.get("first_detection_s") is not None:
                self.agent_detections[payload.sender] = float(payload.evidence_values["first_detection_s"])
            if self.first_detection_s is None:
                self.first_detection_s = self.agent_detections.get(payload.sender, payload.observation_timestamp_s)

            candidates: list[DiagnosticHypothesis] = []
            raw_cands = payload.evidence_values.get("all_candidates")
            if isinstance(raw_cands, list) and raw_cands:
                for item in raw_cands:
                    candidates.append(DiagnosticHypothesis.model_validate(item))
            elif payload.diagnostic_hypothesis is not None:
                candidates.append(payload.diagnostic_hypothesis)

            if payload.sender == "sensor_agent" and payload.diagnostic_hypothesis is not None:
                self.sensor_verdicts[payload.diagnostic_hypothesis.component_id] = payload.diagnostic_hypothesis

            self.received_proposals[payload.sender] = candidates
            await self._reconcile_and_respond(payload)
        elif payload.performative == Performative.DISCONFIRM and payload.sender == "sensor_agent":
            self.received_proposals.pop("sensor_agent", None)
            if payload.component_id:
                self.sensor_verdicts.pop(payload.component_id, None)
            self.transition_state(AgentState.EVALUATING_HYPOTHESES, self.sim_time_s, f"sensor_verdict_retracted:{payload.component_id}")

    async def _reconcile_and_respond(self, latest_proposal: ACLPayload) -> None:
        conclusion = self.build_conclusion(self.sim_time_s)
        top = conclusion.primary_hypothesis
        if top is None:
            return

        prop_h = latest_proposal.diagnostic_hypothesis
        if prop_h is None:
            return

        if prop_h.component_id == top.component_id and prop_h.fault_mode == top.fault_mode:
            self.transition_state(
                AgentState.DIAGNOSIS_SUPPORTED if conclusion.status == "DIAGNOSIS_SUPPORTED" else AgentState.DIAGNOSIS_UNRESOLVED,
                self.sim_time_s,
                f"accepted={top.component_id}.{top.fault_mode}",
            )
            await self.send_acl(
                ACLPayload(
                    conversation_id=latest_proposal.conversation_id,
                    sender=self.agent_id,
                    recipient=latest_proposal.sender,
                    scenario_id=self.scenario_id,
                    observation_timestamp_s=self.sim_time_s,
                    performative=Performative.ACCEPT_PROPOSAL,
                    component_id=top.component_id,
                    diagnostic_hypothesis=top,
                    explanation=f"Accepted as primary diagnosis ({top.support_score:.2f}).",
                )
            )
        else:
            await self.send_acl(
                ACLPayload(
                    conversation_id=latest_proposal.conversation_id,
                    sender=self.agent_id,
                    recipient=latest_proposal.sender,
                    scenario_id=self.scenario_id,
                    observation_timestamp_s=self.sim_time_s,
                    performative=Performative.REJECT_PROPOSAL,
                    component_id=prop_h.component_id,
                    diagnostic_hypothesis=prop_h,
                    explanation=f"Superseded by higher-consistency root cause {top.component_id}.{top.fault_mode}.",
                )
            )

    def build_conclusion(self, sim_time_s: float) -> DiagnosticConclusion:
        all_hyps: list[DiagnosticHypothesis] = []
        for hlist in self.received_proposals.values():
            all_hyps.extend(hlist)

        if not all_hyps:
            return DiagnosticConclusion(
                strategy="cooperative_mas",
                scenario_id=self.scenario_id,
                sim_time_s=sim_time_s,
                fault_detected=False,
                status="NOMINAL",
                abort_recommendation="None",
                evidence_provenance=["nasa_dxc10_adapt_lite"],
                explanation="No diagnostic anomalies reported by any subsystem agent.",
                total_messages=len(self.bus_monitor.entries),
                communication_bytes=self.bus_monitor.total_bytes,
            )

        # Deduplicate by (component_id, fault_mode), keeping the version with strongest evidence accounting
        # (never double-counting the same observation across agents!)
        merged: dict[tuple[str, str], DiagnosticHypothesis] = {}
        for h in all_hyps:
            key = (h.component_id, h.fault_mode)
            prev = merged.get(key)
            if prev is None or (h.support_score, len(h.supporting_evidence)) > (
                prev.support_score, len(prev.supporting_evidence)
            ):
                merged[key] = h

        ranked = list(merged.values())
        # Causal precedence tie-breaker: upstream root causes & sensor integrity confirmations rank ahead of downstream symptoms
        upstream_rank = {"CB236": 4, "EY244": 4, "EY260": 3, "CB262": 2, "INV2": 2, "CB266": 2}
        ranked.sort(
            key=lambda h: (
                round(h.support_score, 3),
                1 if h.component_id in self.sensor_verdicts else 0,
                upstream_rank.get(h.component_id, 0),
                len(h.supporting_evidence),
                -len(h.contradictory_evidence),
            ),
            reverse=True,
        )

        self.active_hypotheses = ranked[:5]
        top = ranked[0]
        downstream: list[str] = []
        if top.component_id in ("CB236", "EY244", "EY260"):
            downstream = ["INV2", "AC483", "FAN416", "DC485"]
        elif top.component_id in ("CB262", "INV2", "CB266"):
            downstream = ["AC483", "FAN416"]

        ambig = list(dict.fromkeys(
            f"{h.component_id}.{h.fault_mode}"
            for h in ranked
            if abs(h.support_score - top.support_score) <= 0.08
            and h.component_id not in downstream
        ))

        if top.support_score < 0.45 or len(ambig) > 2:
            status = "DIAGNOSIS_UNRESOLVED" if top.support_score < 0.45 else "DIAGNOSIS_AMBIGUOUS"
            uncert = f"Ambiguous candidates {ambig}; unavailable evidence: {top.unavailable_evidence}."
        elif len(ambig) > 1:
            status = "DIAGNOSIS_AMBIGUOUS"
            uncert = f"Near-tied candidates {ambig}; unavailable evidence: {top.unavailable_evidence}."
        else:
            status = "DIAGNOSIS_SUPPORTED"
            uncert = (
                f"Missing evidence {top.unavailable_evidence} did not invalidate diagnosis."
                if top.unavailable_evidence
                else ""
            )

        det_s = min(self.agent_detections.values()) if self.agent_detections else self.first_detection_s
        iso_s = top.estimated_onset_s or det_s
        rec = decide_abort_recommendation(ranked, sim_time_s)

        return DiagnosticConclusion(
            strategy="cooperative_mas",
            scenario_id=self.scenario_id,
            sim_time_s=sim_time_s,
            fault_detected=True,
            detection_time_s=det_s,
            isolation_time_s=iso_s,
            status=status,  # type: ignore[arg-type]
            primary_hypothesis=top,
            candidate_hypotheses=ranked[:5],
            ambiguity_group=ambig,
            downstream_symptoms=downstream,
            abort_recommendation=rec,  # type: ignore[arg-type]
            uncertainty_reason=uncert,
            evidence_provenance=["nasa_dxc10_adapt_lite"],
            explanation=f"{top.explanation} (Proposed by {top.proposed_by or 'cooperative_mas'}, reconciled by Agent E.)",
            total_messages=len(self.bus_monitor.entries),
            communication_bytes=self.bus_monitor.total_bytes,
        )
