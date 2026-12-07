#!/usr/bin/env python3
"""
AeroDiag-MAS Benchmark Evaluation Suite (Experiments E1 - E8).

Executes:
- E1: Nominal validation (5 nominal NASA ADAPT-Lite runs)
- E2: Known single-fault isolation (34 single-fault NASA ADAPT-Lite runs)
- E3: Diagnostic ambiguity cases (boundary-dependent sensor vs physical faults)
- E4: Architecture comparison (Independent Local vs Centralized vs Cooperative MAS over SPADE XMPP)
- E5: Missing observation stress tests (Category 4 masked copies, fixed seeds)
- E6: Agent communication impairment (XMPP drop probability, transit delay, agent unavailability)
- E7: Agent cooperation ablation (disable Agent D / disable boundary queries)
- E8: Execution time & communication overhead profiling
"""

from __future__ import annotations

import asyncio
import csv
import json
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from aerodiag.agents.mas_runner import CooperativeMASRunner, EmbeddedXMPPContext
from aerodiag.diagnostics.baselines import run_centralized_baseline, run_independent_local_baseline
from aerodiag.environment.loader import (
    apply_missing_data_mask,
    list_scenarios,
    load_ground_truth,
    load_observation_stream,
)
from aerodiag.evaluation.metrics import ScenarioEvaluation, aggregate_metrics, evaluate_conclusion
from aerodiag.messaging.impairment import ImpairmentConfig

ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = ROOT / "results"
FIGURES_DIR = ROOT / "figures"

STRATIFIED_12 = [
    "Exp_1127_002_pb_ADAPT-Lite",   # Nominal
    "Exp_1127_041_pb_ADAPT-Lite",   # Nominal
    "Exp_1180_pb_ADAPT-Lite",       # BAT2.AbruptParasiticLoad
    "Exp_1187_pb_ADAPT-Lite",       # EY244.StuckOpen
    "Exp_1174_pb_ADAPT-Lite",       # CB262.FailedOpen
    "Exp_1179_pb_ADAPT-Lite",       # INV2.FailedOff
    "Exp_1171_pb_ADAPT-Lite",       # AC483.FailedOff
    "Exp_1176_pb_ADAPT-Lite",       # FAN416.FailedOff
    "Exp_1175_pb_ADAPT-Lite",       # DC485.FailedOff
    "Exp_1127_023f_pb_ADAPT-Lite",  # IT267.Offset (Sensor vs AC483)
    "Exp_1127_032f_pb_ADAPT-Lite",  # IT281.Offset (Sensor vs DC485)
    "Exp_1127_011f_pb_ADAPT-Lite",  # E265.Stuck (Sensor vs INV2)
]

E3_AMBIGUITY_CASES = [
    "Exp_1127_011f_pb_ADAPT-Lite",
    "Exp_1127_023f_pb_ADAPT-Lite",
    "Exp_1127_026f_pb_ADAPT-Lite",
    "Exp_1127_029f_pb_ADAPT-Lite",
    "Exp_1127_032f_pb_ADAPT-Lite",
    "Exp_1127_035f_pb_ADAPT-Lite",
    "Exp_1174_pb_ADAPT-Lite",
    "Exp_1179_pb_ADAPT-Lite",
]


async def run_mas_batch(
    runner: CooperativeMASRunner,
    scenario_id: str,
    frames: list[Any],
    impairment: ImpairmentConfig | None = None,
) -> tuple[Any, list[Any]]:
    runner.reset_for_scenario(scenario_id, impairment=impairment)
    t0 = time.perf_counter()
    for frame in frames:
        await runner.step_frame(frame)
    last_t = frames[-1].sim_time_s if frames else 0.0
    res = await runner.finalize(last_t, t0)
    return res.conclusion, res.message_log


async def main() -> None:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)

    scenarios = list_scenarios()
    scenario_ids = [s["scenario_id"] for s in scenarios]
    print(f"Loaded {len(scenario_ids)} NASA ADAPT-Lite scenarios. Starting embedded PyJabber XMPP server...")

    # Pre-load observation streams and ground truth (strictly kept separate)
    obs_cache = {sid: load_observation_stream(sid) for sid in scenario_ids}
    gt_cache = {sid: load_ground_truth(sid) for sid in scenario_ids}

    ctx = EmbeddedXMPPContext()
    await ctx.start()
    runner = CooperativeMASRunner(scenario_ids[0], xmpp_port=ctx.client_port)
    await runner.start_agents()

    try:
        # === E1, E2, E3, E4: Full 39-scenario Architecture Comparison ===
        evals_by_strategy: dict[str, list[ScenarioEvaluation]] = {
            "independent_local": [],
            "centralized": [],
            "cooperative_mas": [],
        }
        sample_logs: dict[str, list[dict[str, Any]]] = {}

        for idx, sid in enumerate(scenario_ids, start=1):
            frames = obs_cache[sid]
            gt = gt_cache[sid]

            c_local = run_independent_local_baseline(sid, frames)
            c_cent = run_centralized_baseline(sid, frames)
            c_mas, msg_log = await run_mas_batch(runner, sid, frames, ImpairmentConfig())

            evals_by_strategy["independent_local"].append(evaluate_conclusion(c_local, gt))
            evals_by_strategy["centralized"].append(evaluate_conclusion(c_cent, gt))
            evals_by_strategy["cooperative_mas"].append(evaluate_conclusion(c_mas, gt))

            if sid in ("Exp_1187_pb_ADAPT-Lite", "Exp_1127_023f_pb_ADAPT-Lite", "Exp_1180_pb_ADAPT-Lite"):
                sample_logs[sid] = [m.model_dump() for m in msg_log]

            if idx % 10 == 0 or idx == len(scenario_ids):
                print(f"  [E1-E4] Completed {idx}/{len(scenario_ids)} scenarios", flush=True)

        e4_summary = {k: aggregate_metrics(v) for k, v in evals_by_strategy.items()}
        for k, m in e4_summary.items():
            print(
                f"  Strategy={k:18s} | Det={m['fault_detection_rate']*100:5.1f}% | "
                f"FPR={m['false_positive_rate']*100:4.1f}% | Comp={m['exact_component_isolation_accuracy']*100:5.1f}% | "
                f"Mode={m['exact_mode_accuracy']*100:5.1f}% | Msgs={m['mean_messages']:5.1f} | "
                f"Wall={m['mean_wall_time_ms']:6.1f}ms | Cost={m['total_dxc10_cost']}"
            )

        # Save sample XMPP logs
        for sid, entries in sample_logs.items():
            short = sid.split("_pb_")[0].lower()
            (RESULTS_DIR / f"xmpp_log_{short}.json").write_text(json.dumps(entries, indent=2), encoding="utf-8")

        # E3 focused ambiguity comparison
        e3_rows = []
        for sid in E3_AMBIGUITY_CASES:
            ev_loc = next(e for e in evals_by_strategy["independent_local"] if e.scenario_id == sid)
            ev_mas = next(e for e in evals_by_strategy["cooperative_mas"] if e.scenario_id == sid)
            ev_cen = next(e for e in evals_by_strategy["centralized"] if e.scenario_id == sid)
            e3_rows.append({
                "scenario_id": sid,
                "ground_truth": f"{ev_mas.gt_component}.{ev_mas.gt_mode}",
                "local_pred": f"{ev_loc.pred_component}.{ev_loc.pred_mode}",
                "local_correct": ev_loc.component_isolated,
                "mas_pred": f"{ev_mas.pred_component}.{ev_mas.pred_mode}",
                "mas_correct": ev_mas.component_isolated,
                "centralized_pred": f"{ev_cen.pred_component}.{ev_cen.pred_mode}",
                "mas_messages": ev_mas.total_messages,
            })

        # === E5, E6, E7: Controlled Stress Tests & Ablations on Stratified 12 ===
        stress_results: list[dict[str, Any]] = []
        stress_configs: list[tuple[str, str, dict[str, Any], list[int]]] = [
            ("E5", "Nominal baseline (0% sensor masking)", {"drop_rate": 0.0}, [42]),
            ("E5", "Missing E265 (AC voltage sensor masked)", {"drop_sensors": ["E265"]}, [42]),
            ("E5", "Missing IT240 (Source current sensor masked)", {"drop_sensors": ["IT240"]}, [42]),
            ("E5", "Random 25% sensor dropout (3 seeds)", {"drop_rate": 0.25}, [42, 43, 44]),
            ("E5", "Random 50% sensor dropout (3 seeds)", {"drop_rate": 0.50}, [42, 43, 44]),
            ("E6", "XMPP message drop 10% (3 seeds)", {"drop_prob": 0.10}, [42, 43, 44]),
            ("E6", "XMPP message drop 30% (3 seeds)", {"drop_prob": 0.30}, [42, 43, 44]),
            ("E6", "XMPP message drop 60% (3 seeds)", {"drop_prob": 0.60}, [42, 43, 44]),
            ("E6", "XMPP transit delay 25 ms", {"delay_ms": 25.0}, [42]),
            ("E6", "Agent B (distribution_agent) unavailable", {"disabled_agents": {"distribution_agent"}}, [42]),
            ("E7", "Ablation: Disable Agent D (Sensor Integrity)", {"disable_sensor_integrity": True}, [42]),
            ("E7", "Ablation: Disable cross-agent boundary queries", {"disable_cross_queries": True}, [42]),
        ]

        for exp_id, label, cfg, seeds in stress_configs:
            all_ev: list[ScenarioEvaluation] = []
            for seed in seeds:
                for sid in STRATIFIED_12:
                    frames = obs_cache[sid]
                    if cfg.get("drop_sensors") or cfg.get("drop_rate", 0.0) > 0.0:
                        frames = apply_missing_data_mask(
                            frames,
                            drop_sensors=cfg.get("drop_sensors"),
                            drop_rate=cfg.get("drop_rate", 0.0),
                            seed=seed,
                        )
                    imp = ImpairmentConfig(
                        message_drop_prob=cfg.get("drop_prob", 0.0),
                        message_delay_ms=cfg.get("delay_ms", 0.0),
                        disabled_agents=set(cfg.get("disabled_agents", set())),
                        disable_sensor_integrity=cfg.get("disable_sensor_integrity", False),
                        disable_cross_queries=cfg.get("disable_cross_queries", False),
                        seed=seed,
                    )
                    conc, _ = await run_mas_batch(runner, sid, frames, imp)
                    all_ev.append(evaluate_conclusion(conc, gt_cache[sid]))
            agg = aggregate_metrics(all_ev)
            row = {
                "experiment": exp_id,
                "condition": label,
                "n_runs": len(all_ev),
                "detection_rate": agg["fault_detection_rate"],
                "fpr": agg["false_positive_rate"],
                "component_acc": agg["exact_component_isolation_accuracy"],
                "mode_acc": agg["exact_mode_accuracy"],
                "unresolved_rate": agg["unresolved_rate"],
                "ambiguous_rate": agg["ambiguous_rate"],
                "mean_messages": agg["mean_messages"],
                "mean_wall_time_ms": agg["mean_wall_time_ms"],
                "total_dxc10_cost": agg["total_dxc10_cost"],
            }
            stress_results.append(row)
            print(
                f"  [{exp_id}] {label:44s} | n={len(all_ev):2d} | Comp={row['component_acc']*100:5.1f}% | "
                f"Unres={row['unresolved_rate']*100:4.1f}% | Msgs={row['mean_messages']:5.1f}",
                flush=True,
            )

    finally:
        await runner.stop_agents()
        await ctx.stop()

    # Write CSV & JSON artifacts
    e1_e4_csv = RESULTS_DIR / "per_scenario_e1_e4.csv"
    with e1_e4_csv.open("w", newline="", encoding="utf-8") as fh:
        fields = list(asdict(evals_by_strategy["cooperative_mas"][0]).keys())
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for strat_evals in evals_by_strategy.values():
            for ev in strat_evals:
                writer.writerow(asdict(ev))

    stress_csv = RESULTS_DIR / "stress_tests_e5_e7.csv"
    with stress_csv.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(stress_results[0].keys()))
        writer.writeheader()
        writer.writerows(stress_results)

    summary_payload = {
        "e4_comparison": e4_summary,
        "e3_ambiguity_cases": e3_rows,
        "stress_tests": stress_results,
        "e9_note": "Multiple simultaneous faults not evaluated: NASA DXC'10 DPI (ADAPT-Lite) contains single-fault scenarios only (Table 1).",
    }
    (RESULTS_DIR / "experiment_summary.json").write_text(json.dumps(summary_payload, indent=2), encoding="utf-8")

    _generate_figures(e4_summary, evals_by_strategy, stress_results)
    print("All experiments and figures saved successfully.")


def _generate_figures(
    e4_summary: dict[str, Any],
    evals_by_strategy: dict[str, list[ScenarioEvaluation]],
    stress_results: list[dict[str, Any]],
) -> None:
    plt.rcParams.update({"figure.dpi": 160, "axes.grid": True, "grid.alpha": 0.25})

    # Figure 1: E4 Architecture Comparison Bar Chart
    strategies = ["independent_local", "centralized", "cooperative_mas"]
    labels = ["Independent Local\n(Baseline 1)", "Centralized\n(Baseline 2)", "Cooperative MAS\n(SPADE XMPP)"]
    det = [e4_summary[s]["fault_detection_rate"] * 100 for s in strategies]
    comp = [e4_summary[s]["exact_component_isolation_accuracy"] * 100 for s in strategies]
    mode = [e4_summary[s]["exact_mode_accuracy"] * 100 for s in strategies]

    x = np.arange(len(strategies))
    w = 0.25
    fig, ax = plt.subplots(figsize=(8.2, 4.4))
    b1 = ax.bar(x - w, det, w, label="Fault Detection Rate (%)", color="#38bdf8")
    b2 = ax.bar(x, comp, w, label="Component Isolation Accuracy (%)", color="#22c55e")
    b3 = ax.bar(x + w, mode, w, label="Fault Mode Identification (%)", color="#a855f7")
    ax.set_xticks(x, labels)
    ax.set_ylim(0, 115)
    ax.set_ylabel("Percentage (%)")
    ax.set_title("E4: Diagnostic Performance Across 39 NASA ADAPT-Lite Benchmark Scenarios")
    ax.legend(loc="lower right")
    for bars in (b1, b2, b3):
        for bar in bars:
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 1.5, f"{bar.get_height():.1f}%", ha="center", va="bottom", fontsize=8)
    fig.tight_layout()
    fig.savefig(FIGURES_DIR / "fig_architecture_comparison.png")
    plt.close(fig)

    # Figure 2: E5, E6, E7 Stress Tests & Ablations
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.6, 4.8))
    e5_rows = [r for r in stress_results if r["experiment"] == "E5"]
    ax1.barh([r["condition"] for r in e5_rows], [r["component_acc"] * 100 for r in e5_rows], color="#38bdf8")
    ax1.set_xlim(0, 114)
    ax1.set_xlabel("Component Isolation Accuracy (%)")
    ax1.set_title("E5: Missing-Data Resilience (Category 4)", fontsize=10.5)
    ax1.invert_yaxis()
    for i, r in enumerate(e5_rows):
        ax1.text(r["component_acc"] * 100 + 1.5, i, f"{r['component_acc']*100:.1f}%", va="center", fontsize=8)

    e6_e7 = [r for r in stress_results if r["experiment"] in ("E6", "E7")]
    colors = ["#f59e0b" if r["experiment"] == "E6" else "#ef4444" for r in e6_e7]
    ax2.barh([r["condition"] for r in e6_e7], [r["component_acc"] * 100 for r in e6_e7], color=colors)
    ax2.set_xlim(0, 114)
    ax2.set_xlabel("Component Isolation Accuracy (%)")
    ax2.set_title("E6 (Impairment) & E7 (Ablation)", fontsize=10.5)
    ax2.invert_yaxis()
    for i, r in enumerate(e6_e7):
        ax2.text(r["component_acc"] * 100 + 1.5, i, f"{r['component_acc']*100:.1f}%", va="center", fontsize=8)

    fig.tight_layout(w_pad=2.5)
    fig.savefig(FIGURES_DIR / "fig_stress_tests_e5_e6_e7.png")
    plt.close(fig)

    # Figure 3: E8 Latency & Communication Overhead
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 4.2))
    mas_evals = evals_by_strategy["cooperative_mas"]
    nom_msgs = [e.total_messages for e in mas_evals if e.is_nominal]
    flt_msgs = [e.total_messages for e in mas_evals if not e.is_nominal]
    ax1.boxplot([nom_msgs, flt_msgs], tick_labels=["Nominal (n=5)", "Single Fault (n=34)"])
    ax1.set_ylabel("XMPP Messages per Scenario")
    ax1.set_title("E8: Event-Driven XMPP Message Volume")

    det_delays = [e.detection_delay_s for e in mas_evals if not e.is_nominal and e.detection_delay_s is not None]
    iso_delays = [e.isolation_delay_s for e in mas_evals if not e.is_nominal and e.isolation_delay_s is not None]
    ax2.boxplot([det_delays, iso_delays], tick_labels=["Detection Delay (s)", "Isolation Delay (s)"])
    ax2.set_ylabel("Replay-Time Latency from Fault Injection (s)")
    ax2.set_title("E2/E8: Replay-Time Diagnostic Latency")
    fig.tight_layout()
    fig.savefig(FIGURES_DIR / "fig_latency_and_messages.png")
    plt.close(fig)

    # Figure 4: Component Isolation Comparison (Local vs Cooperative MAS)
    comps = sorted({e.gt_component for e in mas_evals if e.gt_component})
    loc_acc = []
    mas_acc = []
    for c in comps:
        loc_sub = [e for e in evals_by_strategy["independent_local"] if e.gt_component == c]
        mas_sub = [e for e in mas_evals if e.gt_component == c]
        loc_acc.append(100 * sum(1 for e in loc_sub if e.component_isolated) / len(loc_sub))
        mas_acc.append(100 * sum(1 for e in mas_sub if e.component_isolated) / len(mas_sub))

    xc = np.arange(len(comps))
    fig, ax = plt.subplots(figsize=(11.0, 4.3))
    ax.bar(xc - 0.18, loc_acc, 0.36, label="Independent Local (Baseline 1)", color="#64748b")
    ax.bar(xc + 0.18, mas_acc, 0.36, label="Cooperative MAS (SPADE XMPP)", color="#22c55e")
    ax.set_xticks(xc, comps, rotation=30, ha="right")
    ax.set_ylim(0, 115)
    ax.set_ylabel("Component Isolation Accuracy (%)")
    ax.set_title("E2/E3: Per-Component Isolation Gain from Inter-Agent Evidence Exchange")
    ax.legend()
    fig.tight_layout()
    fig.savefig(FIGURES_DIR / "fig_per_component_isolation.png")
    plt.close(fig)


if __name__ == "__main__":
    asyncio.run(main())
