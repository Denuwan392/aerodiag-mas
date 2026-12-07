"""SPADE + PyJabber embedded XMPP orchestrator for Cooperative MAS scenario replay."""

from __future__ import annotations

import asyncio
import os
import socket
import time
from contextlib import suppress
from dataclasses import dataclass, field
from typing import Any, Callable

import loguru
from pyjabber.server import Server, get_queue
from pyjabber.server_parameters import Parameters
from spade.container import Container

from aerodiag.agents.subsystem_agents import (
    ReportingCoordinatorAgent,
    SensorIntegrityAgent,
    SubsystemDiagnosticAgent,
)
from aerodiag.messaging.impairment import CommunicationBusMonitor, ImpairmentConfig
from aerodiag.models.ontology import (
    AgentSnapshot,
    DiagnosticConclusion,
    MessageLogEntry,
    ObservationFrame,
)


def _find_free_port(start: int = 5222) -> int:
    for port in range(start, start + 100):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    return start


@dataclass
class MASReplayResult:
    conclusion: DiagnosticConclusion
    message_log: list[MessageLogEntry]
    agent_snapshots: list[AgentSnapshot]
    wall_time_ms: float


class EmbeddedXMPPContext:
    """Manages an embedded PyJabber XMPP server cleanly on an existing asyncio loop."""

    def __init__(self, client_port: int | None = None, server_port: int | None = None) -> None:
        self.client_port = client_port or _find_free_port(5222)
        self.server_port = server_port or _find_free_port(5269)
        self.cert_dir = "/tmp/aerodiag_pyjabber_certs"
        os.makedirs(self.cert_dir, exist_ok=True)
        self._server: Server | None = None
        self._task: asyncio.Task[Any] | None = None

    async def start(self) -> None:
        loguru.logger.remove()
        # Bind SPADE singleton Container to the currently active asyncio loop (critical across test/client lifespans)
        Container()._setup(asyncio.get_running_loop())
        params = Parameters(
            host="localhost",
            client_port=self.client_port,
            server_port=self.server_port,
            cert_path=self.cert_dir,
            bind_addresses=["127.0.0.1"],
            database_in_memory=True,
        )
        self._server = Server(params)
        self._task = asyncio.create_task(self._server.start())
        await self._server.ready.wait()

    async def stop(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            with suppress(asyncio.CancelledError, SystemExit):
                await self._task
        with suppress(Exception):
            Container().reset()
            get_queue.__self__._queues.clear()


class CooperativeMASRunner:
    """Runs the 5 SPADE agents on real XMPP for a scenario, supporting live replay controls."""

    def __init__(
        self,
        scenario_id: str,
        impairment: ImpairmentConfig | None = None,
        on_message: Callable[[MessageLogEntry], Any] | None = None,
        xmpp_port: int = 5222,
    ) -> None:
        self.scenario_id = scenario_id
        self.impairment = impairment or ImpairmentConfig()
        self.bus_monitor = CommunicationBusMonitor(impairment=self.impairment, on_message=on_message)
        self.xmpp_port = xmpp_port
        disabled = self.impairment.disabled_agents

        self.source_agent = SubsystemDiagnosticAgent(
            "source_agent@localhost", "aerodiag", "source_agent",
            self.bus_monitor, scenario_id, disabled=("source_agent" in disabled),
        )
        self.distribution_agent = SubsystemDiagnosticAgent(
            "distribution_agent@localhost", "aerodiag", "distribution_agent",
            self.bus_monitor, scenario_id, disabled=("distribution_agent" in disabled),
        )
        self.load_agent = SubsystemDiagnosticAgent(
            "load_agent@localhost", "aerodiag", "load_agent",
            self.bus_monitor, scenario_id, disabled=("load_agent" in disabled),
        )
        self.sensor_agent = SensorIntegrityAgent(
            "sensor_agent@localhost", "aerodiag",
            self.bus_monitor, scenario_id,
            disabled=("sensor_agent" in disabled or self.impairment.disable_sensor_integrity),
        )
        self.reporting_agent = ReportingCoordinatorAgent(
            "reporting_agent@localhost", "aerodiag",
            self.bus_monitor, scenario_id, disabled=("reporting_agent" in disabled),
        )
        self.agents = [
            self.source_agent,
            self.distribution_agent,
            self.load_agent,
            self.sensor_agent,
            self.reporting_agent,
        ]
        for ag in self.agents:
            ag.xmpp_port = self.xmpp_port

    def reset_for_scenario(self, scenario_id: str, impairment: ImpairmentConfig | None = None) -> None:
        """Reset runner and all 5 XMPP agents cleanly for the next benchmark run."""
        self.scenario_id = scenario_id
        self.impairment = impairment or ImpairmentConfig()
        self.bus_monitor = CommunicationBusMonitor(impairment=self.impairment)
        disabled = self.impairment.disabled_agents
        for ag in self.agents:
            ag.bus_monitor = self.bus_monitor
            is_dis = ag.agent_id in disabled or (
                ag.agent_id == "sensor_agent" and self.impairment.disable_sensor_integrity
            )
            ag.reset_state(scenario_id, disabled=is_dis)

    async def start_agents(self) -> None:
        await asyncio.gather(*(ag.start(auto_register=True) for ag in self.agents))
        await asyncio.sleep(0.15)

    async def stop_agents(self) -> None:
        await asyncio.gather(*(ag.stop() for ag in self.agents), return_exceptions=True)

    async def step_frame(self, frame: ObservationFrame) -> None:
        """Deliver one chronological observation frame to subsystem perception buffers."""
        await asyncio.gather(
            self.source_agent.perceive_frame(frame),
            self.distribution_agent.perceive_frame(frame),
            self.load_agent.perceive_frame(frame),
        )
        # Allow XMPP message exchanges to settle whenever queries were initiated
        has_pending = any(ag.pending_requests for ag in (self.source_agent, self.distribution_agent, self.load_agent, self.sensor_agent))
        if has_pending:
            await asyncio.sleep(0.01)
            await self.sensor_agent.flush_expired_queries(frame.sim_time_s)
            for ag in (self.source_agent, self.distribution_agent, self.load_agent):
                expired = ag.expire_timed_out_requests(frame.sim_time_s)
                if expired:
                    await ag.evaluate_and_propose(frame.sim_time_s)

    async def finalize(self, last_sim_time_s: float, wall_start: float) -> MASReplayResult:
        # Final convergence sweep for any active anomalies or pending requests
        for ag in (self.source_agent, self.distribution_agent, self.load_agent):
            if not ag.disabled and ag.first_detection_s is not None and not ag.active_hypotheses:
                await ag.evaluate_and_propose(last_sim_time_s)
        await asyncio.sleep(0.15)
        await self.sensor_agent.flush_expired_queries(last_sim_time_s + 10.0)
        for ag in (self.source_agent, self.distribution_agent, self.load_agent):
            if ag.expire_timed_out_requests(last_sim_time_s + 10.0):
                await ag.evaluate_and_propose(last_sim_time_s)
        await asyncio.sleep(0.15)

        wall_ms = (time.perf_counter() - wall_start) * 1000.0
        if self.reporting_agent.disabled:
            # Reporting agent unavailable -> explicitly degraded unresolved outcome
            conclusion = DiagnosticConclusion(
                strategy="cooperative_mas",
                scenario_id=self.scenario_id,
                sim_time_s=last_sim_time_s,
                fault_detected=any(ag.first_detection_s is not None for ag in (self.source_agent, self.distribution_agent, self.load_agent)),
                status="DIAGNOSIS_UNRESOLVED",
                abort_recommendation="Uncertain",
                uncertainty_reason="Agent E (reporting_agent) was disabled/unavailable during evaluation.",
                explanation="Coordinator unavailable; subsystem hypotheses could not be reconciled.",
                wall_time_ms=round(wall_ms, 3),
                total_messages=len(self.bus_monitor.entries),
                communication_bytes=self.bus_monitor.total_bytes,
            )
        else:
            conclusion = self.reporting_agent.build_conclusion(last_sim_time_s)
            conclusion.wall_time_ms = round(wall_ms, 3)

        snapshots = [ag.snapshot() for ag in self.agents]
        return MASReplayResult(
            conclusion=conclusion,
            message_log=list(self.bus_monitor.entries),
            agent_snapshots=snapshots,
            wall_time_ms=wall_ms,
        )


async def run_mas_scenario(
    scenario_id: str,
    frames: list[ObservationFrame],
    impairment: ImpairmentConfig | None = None,
    shared_xmpp_port: int | None = None,
) -> MASReplayResult:
    """Run a complete scenario through live SPADE XMPP agents."""
    own_server: EmbeddedXMPPContext | None = None
    port = shared_xmpp_port
    if port is None:
        own_server = EmbeddedXMPPContext()
        await own_server.start()
        port = own_server.client_port

    runner = CooperativeMASRunner(scenario_id, impairment=impairment, xmpp_port=port)
    wall_start = time.perf_counter()
    try:
        await runner.start_agents()
        for frame in frames:
            await runner.step_frame(frame)
        last_t = frames[-1].sim_time_s if frames else 0.0
        return await runner.finalize(last_t, wall_start)
    finally:
        await runner.stop_agents()
        if own_server is not None:
            await own_server.stop()
