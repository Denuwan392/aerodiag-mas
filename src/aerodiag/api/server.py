"""FastAPI + WebSocket backend connecting live SPADE MAS replay to the AeroDiag workstation UI."""

from __future__ import annotations

import asyncio
import json
import time
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from aerodiag.agents.mas_runner import CooperativeMASRunner, EmbeddedXMPPContext
from aerodiag.diagnostics.baselines import (
    _build_conclusion,
    run_centralized_baseline,
    run_independent_local_baseline,
)
from aerodiag.diagnostics.knowledge_base import evaluate_hypotheses_from_evidence
from aerodiag.diagnostics.residuals import SensorFeatureState
from aerodiag.environment.loader import (
    apply_missing_data_mask,
    list_scenarios,
    load_ground_truth,
    load_observation_stream,
)
from aerodiag.evaluation.metrics import evaluate_conclusion
from aerodiag.messaging.impairment import ImpairmentConfig
from aerodiag.models.ontology import (
    AgentSnapshot,
    AgentState,
    DiagnosticConclusion,
    HealthStatus,
    MessageLogEntry,
    ObservationFrame,
)
from aerodiag.models.topology import (
    AGENT_SCOPES,
    COMPONENTS,
    SENSORS,
    UNMODELLED_AIRCRAFT_SYSTEMS,
)

ROOT = Path(__file__).resolve().parents[3]
FRONTEND_DIR = ROOT / "frontend"
RESULTS_DIR = ROOT / "results"


class ReplayStartRequest(BaseModel):
    scenario_id: str
    strategy: Literal["cooperative_mas", "centralized", "independent_local"] = "cooperative_mas"
    speed: float = Field(default=20.0, ge=0.5, le=200.0)
    message_drop_prob: float = Field(default=0.0, ge=0.0, le=1.0)
    message_delay_ms: float = Field(default=0.0, ge=0.0, le=2000.0)
    disabled_agents: list[str] = Field(default_factory=list)
    disable_sensor_integrity: bool = False
    disable_cross_queries: bool = False
    drop_sensors: list[str] = Field(default_factory=list)
    drop_rate: float = Field(default=0.0, ge=0.0, le=0.95)
    seed: int = 42


class SpeedRequest(BaseModel):
    speed: float = Field(ge=0.5, le=200.0)


class ReplaySessionManager:
    """Manages an interactive replay session with play/pause/step/speed and WebSocket broadcast."""

    def __init__(self) -> None:
        self.xmpp: EmbeddedXMPPContext | None = None
        self.task: asyncio.Task[Any] | None = None
        self.clients: set[WebSocket] = set()
        self.paused: bool = False
        self.step_requested: bool = False
        self.stop_requested: bool = False
        self.running: bool = False
        self.finished: bool = False
        self.speed: float = 20.0
        self.scenario_id: str = "Exp_1187_pb_ADAPT-Lite"
        self.strategy: str = "cooperative_mas"
        self.data_category: str = "Category 1: Physical Testbed Benchmark (NASA ADAPT-Lite)"
        self.tick_index: int = 0
        self.total_ticks: int = 0
        self.sim_time_s: float = 0.0
        self.frames: list[ObservationFrame] = []
        self.latest_readings: dict[str, float | None] = {}
        self.sensor_residuals: dict[str, dict[str, Any]] = {}
        self.component_health: dict[str, str] = {c: HealthStatus.NORMAL.value for c in COMPONENTS}
        self.agent_snapshots: list[AgentSnapshot] = []
        self.message_log: list[MessageLogEntry] = []
        self.conclusion: DiagnosticConclusion | None = None
        self.config: ReplayStartRequest | None = None
        self.evaluation: dict[str, Any] | None = None

    async def start_xmpp(self) -> None:
        self.xmpp = EmbeddedXMPPContext()
        await self.xmpp.start()

    async def stop_xmpp(self) -> None:
        await self.stop_replay()
        if self.xmpp is not None:
            await self.xmpp.stop()

    async def stop_replay(self) -> None:
        self.stop_requested = True
        self.paused = False
        if self.task is not None and not self.task.done():
            self.task.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await self.task
        self.task = None
        self.running = False

    async def start_replay(self, req: ReplayStartRequest) -> dict[str, Any]:
        await self.stop_replay()
        self.stop_requested = False
        self.paused = False
        self.step_requested = False
        self.finished = False
        self.running = True
        self.evaluation = None
        self.config = req
        self.scenario_id = req.scenario_id
        self.strategy = req.strategy
        self.speed = req.speed

        raw_frames = load_observation_stream(req.scenario_id)
        if req.drop_sensors or req.drop_rate > 0.0:
            self.frames = apply_missing_data_mask(
                raw_frames, drop_sensors=req.drop_sensors, drop_rate=req.drop_rate, seed=req.seed
            )
            self.data_category = (
                f"Category 4: Modified NASA Benchmark (drop_sensors={req.drop_sensors}, drop_rate={req.drop_rate}, seed={req.seed})"
            )
        else:
            self.frames = raw_frames
            self.data_category = "Category 1: Physical Testbed Benchmark (NASA ADAPT-Lite)"

        self.tick_index = 0
        self.total_ticks = len(self.frames)
        self.sim_time_s = 0.0
        self.message_log = []
        self.conclusion = None
        self.component_health = {c: HealthStatus.NORMAL.value for c in COMPONENTS}
        self.sensor_residuals = {}
        self.latest_readings = {}

        self.task = asyncio.create_task(self._run_loop(req))
        return {"status": "started", "scenario_id": req.scenario_id, "total_ticks": self.total_ticks}

    async def _run_loop(self, req: ReplayStartRequest) -> None:
        runner: CooperativeMASRunner | None = None
        wall_start = time.perf_counter()
        # Local feature tracker for live sensor residual plots & centralized/local baselines
        features: dict[str, SensorFeatureState] = {s: SensorFeatureState(s) for s in SENSORS}
        first_det_s: float | None = None

        try:
            if req.strategy == "cooperative_mas":
                if self.xmpp is None:
                    await self.start_xmpp()
                assert self.xmpp is not None
                imp = ImpairmentConfig(
                    message_drop_prob=req.message_drop_prob,
                    message_delay_ms=req.message_delay_ms,
                    disabled_agents=set(req.disabled_agents),
                    disable_sensor_integrity=req.disable_sensor_integrity,
                    disable_cross_queries=req.disable_cross_queries,
                    seed=req.seed,
                )

                def on_msg(entry: MessageLogEntry) -> None:
                    self.message_log.append(entry)

                runner = CooperativeMASRunner(
                    req.scenario_id, impairment=imp, on_message=on_msg, xmpp_port=self.xmpp.client_port
                )
                await runner.start_agents()
                self.agent_snapshots = [ag.snapshot() for ag in runner.agents]
                await self.broadcast_state()

            for idx, frame in enumerate(self.frames):
                if self.stop_requested:
                    break
                while self.paused and not self.step_requested and not self.stop_requested:
                    await asyncio.sleep(0.05)
                if self.stop_requested:
                    break
                was_step = self.step_requested
                self.step_requested = False

                self.tick_index = idx + 1
                self.sim_time_s = frame.sim_time_s
                for sid, val in frame.readings.items():
                    if sid in features:
                        features[sid].update(frame.sim_time_s, val)
                    if val is not None:
                        self.latest_readings[sid] = val

                if first_det_s is None and frame.sim_time_s > 15.0:
                    if any(f.anomaly_active for f in features.values()) or features["E240"].peak_step_drop_3s < -0.070:
                        first_det_s = frame.sim_time_s

                if runner is not None:
                    await runner.step_frame(frame)

                # Broadcast UI state at 1Hz replay cadence or on step or at final frame
                if was_step or (idx % 10 == 0) or (idx == len(self.frames) - 1):
                    self._refresh_snapshots(req, features, runner, first_det_s, wall_start)
                    await self.broadcast_state()

                # Pace wall-clock sleep according to replay speed (10Hz tick = 0.1s / speed)
                if not was_step and self.speed < 180.0:
                    await asyncio.sleep(max(0.001, 0.1 / self.speed))

            last_t = self.frames[-1].sim_time_s if self.frames else 0.0
            if runner is not None:
                res = await runner.finalize(last_t, wall_start)
                self.conclusion = res.conclusion
                self.agent_snapshots = res.agent_snapshots
            else:
                self._refresh_snapshots(req, features, None, first_det_s, wall_start)

            self._update_component_health(req, features)
            self.running = False
            self.finished = True
            await self.broadcast_state()
        except Exception as exc:
            self.running = False
            self.finished = True
            self.evaluation = {"error": str(exc)}
            await self.broadcast_state()
        finally:
            if runner is not None:
                await runner.stop_agents()

    def _refresh_snapshots(
        self,
        req: ReplayStartRequest,
        features: dict[str, SensorFeatureState],
        runner: CooperativeMASRunner | None,
        first_det_s: float | None,
        wall_start: float,
    ) -> None:
        self.sensor_residuals = {
            sid: {
                "value": f.last_non_null,
                "baseline": round(f.baseline_mean, 4) if f.baseline_mean is not None else SENSORS[sid].nominal_mean,
                "residual": round(f.smoothed_residual, 4),
                "normalized_residual": round(f.normalized_residual, 3),
                "anomaly_active": f.anomaly_active,
                "anomaly_kind": f.anomaly_kind,
                "missing_duration_s": round(f.missing_duration_s, 2),
                "slope_per_s": round(f.post_onset_slope_per_s or f.slope_per_s, 5),
            }
            for sid, f in features.items()
        }

        if runner is not None:
            self.agent_snapshots = [ag.snapshot() for ag in runner.agents]
            if not runner.reporting_agent.disabled:
                c = runner.reporting_agent.build_conclusion(self.sim_time_s)
                c.wall_time_ms = round((time.perf_counter() - wall_start) * 1000.0, 2)
                self.conclusion = c
        elif req.strategy == "centralized":
            hyps, anoms, down = evaluate_hypotheses_from_evidence(
                features, self.latest_readings, self.sim_time_s, allowed_sensors=None
            )
            wall_ms = (time.perf_counter() - wall_start) * 1000.0
            iso_s = hyps[0].estimated_onset_s if hyps else None
            self.conclusion = _build_conclusion(
                "centralized", req.scenario_id, self.sim_time_s, hyps, anoms, down, first_det_s, iso_s, wall_ms, 0, 0
            )
            self.agent_snapshots = [
                AgentSnapshot(
                    agent_id="centralized_reasoner",
                    jid="centralized@local",
                    role="Centralized Model-Based Reasoner (Baseline 2)",
                    state=AgentState.DIAGNOSIS_SUPPORTED if hyps else AgentState.MONITORING,
                    local_scope_components=list(COMPONENTS.keys()),
                    local_scope_sensors=list(SENSORS.keys()),
                    latest_observations=self.latest_readings,
                    active_anomalies=anoms,
                    active_hypotheses=hyps[:5],
                )
            ]
        else:
            # Independent local baseline live preview
            local_hyps = []
            all_anoms: list[str] = []
            all_down: list[str] = []
            snaps: list[AgentSnapshot] = []
            for aid in ("source_agent", "distribution_agent", "load_agent"):
                sc_sensors = AGENT_SCOPES[aid]["sensors"]
                hyps_i, anoms_i, down_i = evaluate_hypotheses_from_evidence(
                    features, self.latest_readings, self.sim_time_s, allowed_sensors=set(sc_sensors)
                )
                for h in hyps_i:
                    h.proposed_by = aid
                    local_hyps.append(h)
                all_anoms.extend(anoms_i)
                all_down.extend(down_i)
                snaps.append(
                    AgentSnapshot(
                        agent_id=aid,
                        jid=f"{aid}@local",
                        role=f"{AGENT_SCOPES[aid]['name']} (Independent Local)",
                        state=AgentState.ANOMALY_DETECTED if anoms_i else AgentState.MONITORING,
                        local_scope_components=AGENT_SCOPES[aid]["components"],
                        local_scope_sensors=sc_sensors,
                        latest_observations={s: self.latest_readings.get(s) for s in sc_sensors},
                        active_anomalies=anoms_i,
                        active_hypotheses=hyps_i[:3],
                    )
                )
            local_hyps.sort(key=lambda h: h.support_score, reverse=True)
            wall_ms = (time.perf_counter() - wall_start) * 1000.0
            self.conclusion = _build_conclusion(
                "independent_local",
                req.scenario_id,
                self.sim_time_s,
                local_hyps,
                sorted(set(all_anoms)),
                sorted(set(all_down)),
                first_det_s,
                local_hyps[0].estimated_onset_s if local_hyps else None,
                wall_ms,
                0,
                0,
            )
            self.agent_snapshots = snaps

        self._update_component_health(req, features)

    def _update_component_health(self, req: ReplayStartRequest, features: dict[str, SensorFeatureState]) -> None:
        health: dict[str, str] = {c: HealthStatus.NORMAL.value for c in COMPONENTS}
        # Mark components whose owning agent is disabled
        for cid, spec in COMPONENTS.items():
            if spec.owner_agent in req.disabled_agents:
                health[cid] = HealthStatus.AGENT_UNAVAILABLE.value
            # Mark missing data if all attached sensors are missing > 5s
            if spec.sensors and all(
                features.get(s) is None or features[s].missing_duration_s > 5.0
                for s in spec.sensors
            ):
                health[cid] = HealthStatus.MISSING_DATA.value

        if self.conclusion and self.conclusion.primary_hypothesis:
            top = self.conclusion.primary_hypothesis
            if top.component_id in health:
                health[top.component_id] = (
                    HealthStatus.SUPPORTED_DIAGNOSIS.value
                    if self.conclusion.status == "DIAGNOSIS_SUPPORTED"
                    else HealthStatus.SUSPECTED_ROOT_CAUSE.value
                )
            for ds in self.conclusion.downstream_symptoms:
                if ds in health and health[ds] == HealthStatus.NORMAL.value:
                    health[ds] = HealthStatus.DOWNSTREAM_SYMPTOM.value
        self.component_health = health

    def state_payload(self) -> dict[str, Any]:
        return {
            "scenario_id": self.scenario_id,
            "strategy": self.strategy,
            "data_category": self.data_category,
            "running": self.running,
            "paused": self.paused,
            "finished": self.finished,
            "speed": self.speed,
            "tick_index": self.tick_index,
            "total_ticks": self.total_ticks,
            "sim_time_s": round(self.sim_time_s, 2),
            "component_health": self.component_health,
            "sensor_residuals": self.sensor_residuals,
            "agent_snapshots": [a.model_dump() for a in self.agent_snapshots],
            "message_log": [m.model_dump() for m in self.message_log[-120:]],
            "total_messages": len(self.message_log),
            "conclusion": self.conclusion.model_dump() if self.conclusion else None,
            "evaluation": self.evaluation,
        }

    async def broadcast_state(self) -> None:
        if not self.clients:
            return
        msg = json.dumps(self.state_payload())
        dead = []
        for ws in list(self.clients):
            try:
                await ws.send_text(msg)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)


manager = ReplaySessionManager()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await manager.start_xmpp()
    yield
    await manager.stop_xmpp()


app = FastAPI(title="AeroDiag-MAS API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
async def get_health() -> dict[str, Any]:
    return {
        "status": "ok",
        "xmpp_ready": manager.xmpp is not None,
        "xmpp_port": manager.xmpp.client_port if manager.xmpp else None,
    }


@app.get("/api/topology")
async def get_topology() -> dict[str, Any]:
    return {
        "system_name": "ADAPT-Lite (NASA DXC'10 DPI)",
        "components": {
            cid: {
                "component_id": c.component_id,
                "component_type": c.component_type,
                "subsystem": c.subsystem,
                "owner_agent": c.owner_agent,
                "upstream": list(c.upstream),
                "downstream": list(c.downstream),
                "sensors": list(c.sensors),
                "fault_modes": list(c.fault_modes),
                "description": c.description,
            }
            for cid, c in COMPONENTS.items()
        },
        "sensors": {
            sid: {
                "sensor_id": s.sensor_id,
                "attached_to": s.attached_to,
                "units": s.units,
                "rate_hz": s.rate_hz,
                "nominal_mean": s.nominal_mean,
                "nominal_std": s.nominal_std,
                "owner_agent": s.owner_agent,
            }
            for sid, s in SENSORS.items()
        },
        "agent_scopes": AGENT_SCOPES,
        "unmodelled_systems": UNMODELLED_AIRCRAFT_SYSTEMS,
    }


@app.get("/api/scenarios")
async def get_scenarios() -> list[dict[str, Any]]:
    # Strictly strip ground_truth so inference UI / replay never sees fault labels pre-diagnosis
    items = list_scenarios()
    return [
        {
            "scenario_id": sc["scenario_id"],
            "category": sc.get("category", "physical_testbed_benchmark"),
            "n_samples": sc.get("n_samples", 2400),
            "duration_s": sc.get("duration_s", 240.0),
            "operation_code": sc.get("operation_code", "D1_B2_L2"),
        }
        for sc in items
    ]


@app.get("/api/scenarios/{scenario_id}/series")
async def get_scenario_series(scenario_id: str, stride: int = 5) -> dict[str, Any]:
    try:
        frames = load_observation_stream(scenario_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    features: dict[str, SensorFeatureState] = {s: SensorFeatureState(s) for s in SENSORS}
    series: dict[str, dict[str, list[Any]]] = {
        sid: {"t": [], "observed": [], "expected": [], "residual": []}
        for sid in SENSORS
    }
    for idx, frame in enumerate(frames):
        for sid, val in frame.readings.items():
            if sid in features:
                features[sid].update(frame.sim_time_s, val)
        if idx % max(1, stride) == 0 or idx == len(frames) - 1:
            for sid, feat in features.items():
                if feat.last_non_null is not None:
                    exp = feat.baseline_mean if feat.baseline_mean is not None else SENSORS[sid].nominal_mean
                    series[sid]["t"].append(round(frame.sim_time_s, 2))
                    series[sid]["observed"].append(round(feat.last_non_null, 4))
                    series[sid]["expected"].append(round(exp, 4))
                    series[sid]["residual"].append(round(feat.smoothed_residual, 4))

    return {"scenario_id": scenario_id, "series": series}


@app.post("/api/replay/start")
async def api_replay_start(req: ReplayStartRequest) -> dict[str, Any]:
    return await manager.start_replay(req)


@app.post("/api/replay/pause")
async def api_replay_pause() -> dict[str, Any]:
    manager.paused = True
    await manager.broadcast_state()
    return {"paused": True}


@app.post("/api/replay/resume")
async def api_replay_resume() -> dict[str, Any]:
    manager.paused = False
    await manager.broadcast_state()
    return {"paused": False}


@app.post("/api/replay/step")
async def api_replay_step() -> dict[str, Any]:
    manager.paused = True
    manager.step_requested = True
    return {"stepped": True}


@app.post("/api/replay/stop")
async def api_replay_stop() -> dict[str, Any]:
    await manager.stop_replay()
    await manager.broadcast_state()
    return {"stopped": True}


@app.post("/api/replay/speed")
async def api_replay_speed(req: SpeedRequest) -> dict[str, Any]:
    manager.speed = req.speed
    return {"speed": manager.speed}


@app.get("/api/replay/state")
async def api_replay_state() -> dict[str, Any]:
    return manager.state_payload()


@app.post("/api/replay/evaluate")
async def api_replay_evaluate() -> dict[str, Any]:
    """Post-inference evaluation against isolated ground truth (only after replay has run)."""
    if manager.conclusion is None:
        raise HTTPException(status_code=400, detail="No diagnostic conclusion recorded yet.")
    gt = load_ground_truth(manager.scenario_id)
    ev = evaluate_conclusion(manager.conclusion, gt)
    manager.evaluation = {
        "ground_truth": {
            "is_nominal": gt.is_nominal,
            "component": gt.component,
            "mode": gt.mode,
            "injection_time_s": gt.injection_time_s,
            "parameters": gt.parameters,
            "correct_recommendation": gt.correct_recommendation,
        },
        "metrics": ev.__dict__,
    }
    await manager.broadcast_state()
    return manager.evaluation


@app.get("/api/replay/export")
async def api_replay_export() -> JSONResponse:
    payload = manager.state_payload()
    return JSONResponse(
        content=payload,
        headers={"Content-Disposition": f'attachment; filename="aerodiag_{manager.scenario_id}_{manager.strategy}.json"'},
    )


@app.get("/api/experiments/summary")
async def api_experiments_summary() -> dict[str, Any]:
    summary_file = RESULTS_DIR / "experiment_summary.json"
    if not summary_file.exists():
        return {"available": False, "message": "Run scripts/run_experiments.py to generate benchmark results."}
    return {"available": True, **json.loads(summary_file.read_text(encoding="utf-8"))}


@app.websocket("/ws/replay")
async def ws_replay(websocket: WebSocket) -> None:
    await websocket.accept()
    manager.clients.add(websocket)
    try:
        await websocket.send_text(json.dumps(manager.state_payload()))
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.clients.discard(websocket)
    except Exception:
        manager.clients.discard(websocket)


if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
