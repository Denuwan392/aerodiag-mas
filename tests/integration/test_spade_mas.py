"""Integration tests using actual SPADE agents communicating over the embedded PyJabber XMPP server."""

from __future__ import annotations

import pytest

from aerodiag.agents.mas_runner import EmbeddedXMPPContext, run_mas_scenario
from aerodiag.environment.loader import apply_missing_data_mask, load_observation_stream
from aerodiag.messaging.impairment import ImpairmentConfig
from aerodiag.models.ontology import AgentState, Performative


@pytest.mark.asyncio
async def test_spade_mas_nominal_and_fault_isolation() -> None:
    ctx = EmbeddedXMPPContext(client_port=5232, server_port=5279)
    await ctx.start()
    try:
        # 1. Nominal scenario: zero false alarms
        nom_frames = load_observation_stream("Exp_1127_002_pb_ADAPT-Lite")
        res_nom = await run_mas_scenario("Exp_1127_002_pb_ADAPT-Lite", nom_frames, shared_xmpp_port=ctx.client_port)
        assert res_nom.conclusion.fault_detected is False
        assert res_nom.conclusion.status == "NOMINAL"

        # 2. Sensor vs Load disambiguation (IT267.Offset) via real XMPP QUERY-REF / QUERY-IF / CONFIRM / PROPOSE
        flt_frames = load_observation_stream("Exp_1127_023f_pb_ADAPT-Lite")
        res_flt = await run_mas_scenario("Exp_1127_023f_pb_ADAPT-Lite", flt_frames, shared_xmpp_port=ctx.client_port)
        assert res_flt.conclusion.fault_detected is True
        assert res_flt.conclusion.primary_hypothesis is not None
        assert res_flt.conclusion.primary_hypothesis.component_id == "IT267"
        assert res_flt.conclusion.primary_hypothesis.fault_mode == "Offset"
        perfs = {m.performative for m in res_flt.message_log}
        assert Performative.QUERY_REF in perfs
        assert Performative.INFORM in perfs
        assert Performative.QUERY_IF in perfs
        assert Performative.CONFIRM in perfs
        assert Performative.PROPOSE in perfs
        assert Performative.ACCEPT_PROPOSAL in perfs

        # 3. Root-cause vs symptom suppression (EY244.StuckOpen)
        ey_frames = load_observation_stream("Exp_1187_pb_ADAPT-Lite")
        res_ey = await run_mas_scenario("Exp_1187_pb_ADAPT-Lite", ey_frames, shared_xmpp_port=ctx.client_port)
        assert res_ey.conclusion.primary_hypothesis is not None
        assert res_ey.conclusion.primary_hypothesis.component_id == "EY244"
        assert "AC483" in res_ey.conclusion.downstream_symptoms
        assert Performative.DISCONFIRM in {m.performative for m in res_ey.message_log}
    finally:
        await ctx.stop()


@pytest.mark.asyncio
async def test_spade_mas_agent_outage_and_message_loss() -> None:
    ctx = EmbeddedXMPPContext(client_port=5233, server_port=5280)
    await ctx.start()
    try:
        frames = load_observation_stream("Exp_1127_023f_pb_ADAPT-Lite")
        # Disable reporting_agent -> explicitly degraded DIAGNOSIS_UNRESOLVED
        imp_rep = ImpairmentConfig(disabled_agents={"reporting_agent"})
        res_rep = await run_mas_scenario("Exp_1127_023f_pb_ADAPT-Lite", frames, impairment=imp_rep, shared_xmpp_port=ctx.client_port)
        assert res_rep.conclusion.status == "DIAGNOSIS_UNRESOLVED"
        rep_snap = next(a for a in res_rep.agent_snapshots if a.agent_id == "reporting_agent")
        assert rep_snap.state == AgentState.DEGRADED
        assert rep_snap.available is False

        # 100% message drop + masked E265 -> missing boundary evidence reduces support / creates uncertainty
        masked = apply_missing_data_mask(frames, drop_sensors=["E265"], seed=42)
        imp_drop = ImpairmentConfig(message_drop_prob=1.0, seed=42)
        res_drop = await run_mas_scenario("Exp_1127_023f_pb_ADAPT-Lite", masked, impairment=imp_drop, shared_xmpp_port=ctx.client_port)
        assert any(m.outcome == "dropped" for m in res_drop.message_log)
    finally:
        await ctx.stop()
