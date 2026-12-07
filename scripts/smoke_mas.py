#!/usr/bin/env python3
"""Smoke test running live SPADE XMPP agents over representative NASA ADAPT-Lite scenarios."""

import asyncio
from aerodiag.agents.mas_runner import EmbeddedXMPPContext, run_mas_scenario
from aerodiag.environment.loader import load_ground_truth, load_observation_stream


async def main() -> None:
    ctx = EmbeddedXMPPContext()
    await ctx.start()
    try:
        for sid in [
            "Exp_1127_002_pb_ADAPT-Lite",
            "Exp_1187_pb_ADAPT-Lite",
            "Exp_1127_023f_pb_ADAPT-Lite",
            "Exp_1180_pb_ADAPT-Lite",
        ]:
            frames = load_observation_stream(sid)
            gt = load_ground_truth(sid)
            res = await run_mas_scenario(sid, frames, shared_xmpp_port=ctx.client_port)
            c = res.conclusion
            p = (
                f"{c.primary_hypothesis.component_id}.{c.primary_hypothesis.fault_mode}({c.primary_hypothesis.support_score:.2f})"
                if c.primary_hypothesis
                else "NONE"
            )
            print(f"{sid:28s} | GT={gt.component}.{gt.mode} | MAS={p} | status={c.status} | msgs={c.total_messages} | wall={c.wall_time_ms:.0f}ms")
            for m in res.message_log[:10]:
                print(
                    f"   [{m.seq:02d}] {m.sender:18s} -> {m.recipient:18s} | "
                    f"{m.performative.value:15s} | {m.outcome:9s} | {m.evidence_summary[:70]}"
                )
    finally:
        await ctx.stop()


if __name__ == "__main__":
    asyncio.run(main())
