"""End-to-end API, replay control, ground-truth isolation, and export tests."""

from __future__ import annotations

import asyncio

import httpx
import pytest

from aerodiag.api.server import app


@pytest.mark.asyncio
async def test_api_topology_scenarios_replay_and_export() -> None:
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            r_health = await client.get("/api/health")
            assert r_health.status_code == 200
            assert r_health.json()["xmpp_ready"] is True

            r_topo = await client.get("/api/topology")
            assert r_topo.status_code == 200
            topo = r_topo.json()
            assert len(topo["unmodelled_systems"]) == 4

            r_scen = await client.get("/api/scenarios")
            assert r_scen.status_code == 200
            scens = r_scen.json()
            assert len(scens) == 39
            assert all("ground_truth" not in s and "fault" not in s for s in scens)

            # Centralized replay + playback controls + isolated GT evaluation + JSON export
            r_start = await client.post(
                "/api/replay/start",
                json={"scenario_id": "Exp_1180_pb_ADAPT-Lite", "strategy": "centralized", "speed": 180.0},
            )
            assert r_start.status_code == 200
            assert (await client.post("/api/replay/pause")).status_code == 200
            assert (await client.post("/api/replay/step")).status_code == 200
            assert (await client.post("/api/replay/resume")).status_code == 200

            st: dict = {}
            for _ in range(60):
                st = (await client.get("/api/replay/state")).json()
                if st["finished"]:
                    break
                await asyncio.sleep(0.1)
            assert st["finished"] is True
            assert st["conclusion"]["primary_hypothesis"]["component_id"] == "BAT2"

            r_eval = await client.post("/api/replay/evaluate")
            assert r_eval.status_code == 200
            assert r_eval.json()["metrics"]["component_isolated"] is True

            r_exp = await client.get("/api/replay/export")
            assert r_exp.status_code == 200
            assert r_exp.json()["scenario_id"] == "Exp_1180_pb_ADAPT-Lite"
