#!/usr/bin/env python3
"""
Generate publication-grade scientific architecture, topology, state-machine,
real XMPP sequence, and replay/evaluation pipeline diagrams for AeroDiag-MAS.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.patches as patches
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
FIGURES_DIR = ROOT / "figures"
RESULTS_DIR = ROOT / "results"


def _box(
    ax: plt.Axes,
    x: float,
    y: float,
    w: float,
    h: float,
    title: str,
    subtitle: str = "",
    fc: str = "#0f172a",
    ec: str = "#38bdf8",
    tc: str = "#f8fafc",
    sc: str = "#94a3b8",
    lw: float = 1.6,
    ls: str = "-",
    title_fs: float = 9.0,
    sub_fs: float = 7.5,
) -> tuple[float, float]:
    rect = patches.FancyBboxPatch(
        (x, y),
        w,
        h,
        boxstyle="round,pad=0.015,rounding_size=0.02",
        facecolor=fc,
        edgecolor=ec,
        linewidth=lw,
        linestyle=ls,
    )
    ax.add_patch(rect)
    cx = x + w / 2
    cy = y + h / 2
    if subtitle:
        ax.text(cx, cy + h * 0.16, title, ha="center", va="center", fontsize=title_fs, fontweight="bold", color=tc)
        ax.text(cx, cy - h * 0.18, subtitle, ha="center", va="center", fontsize=sub_fs, color=sc)
    else:
        ax.text(cx, cy, title, ha="center", va="center", fontsize=title_fs, fontweight="bold", color=tc)
    return cx, cy


def _arrow(
    ax: plt.Axes,
    p1: tuple[float, float],
    p2: tuple[float, float],
    label: str = "",
    color: str = "#38bdf8",
    lw: float = 1.5,
    ls: str = "-",
    rad: float = 0.0,
    label_offset: tuple[float, float] = (0.0, 0.02),
    fs: float = 7.5,
) -> None:
    ax.annotate(
        "",
        xy=p2,
        xytext=p1,
        arrowprops=dict(
            arrowstyle="-|>,head_length=0.5,head_width=0.28",
            color=color,
            lw=lw,
            linestyle=ls,
            connectionstyle=f"arc3,rad={rad}",
        ),
    )
    if label:
        mx = 0.5 * (p1[0] + p2[0]) + label_offset[0]
        my = 0.5 * (p1[1] + p2[1]) + label_offset[1]
        ax.text(mx, my, label, ha="center", va="center", fontsize=fs, color=color,
                bbox=dict(boxstyle="round,pad=0.18", facecolor="#020617", edgecolor="none", alpha=0.85))


def draw_topology_diagram() -> None:
    fig, ax = plt.subplots(figsize=(12.2, 6.2), facecolor="#020617")
    ax.set_facecolor("#020617")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    ax.text(0.5, 0.96, "NASA ADAPT-Lite Electrical Topology & Subsystem Agent Boundaries",
            ha="center", va="center", fontsize=13, fontweight="bold", color="#f8fafc")
    ax.text(0.5, 0.915, "Source Model: DXC'10 Industrial Track Fig. 4 & ADAPT-Lite.xml (14 Physical Components, 11 Telemetry Sensors)",
            ha="center", va="center", fontsize=8.8, color="#94a3b8")

    # Subsystem partition boxes
    for x, y, w, h, lbl, col in [
        (0.03, 0.25, 0.25, 0.61, "Agent A: Power Source\n(TE228, ISH236, E240, IT240)", "#38bdf8"),
        (0.31, 0.25, 0.42, 0.61, "Agent B: Power Distribution\n(ESH244A, E242, E265, E281)", "#a855f7"),
        (0.76, 0.25, 0.21, 0.61, "Agent C: Electrical Loads\n(IT267, IT281, ST516)", "#22c55e"),
    ]:
        zone = patches.FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.01,rounding_size=0.02",
                                      facecolor="#0b1220", edgecolor=col, linewidth=1.4, linestyle="--")
        ax.add_patch(zone)
        ax.text(x + w / 2, y + h - 0.04, lbl, ha="center", va="top", fontsize=8.8, fontweight="bold", color=col)

    # Components: Agent A
    _box(ax, 0.05, 0.56, 0.10, 0.14, "BAT2", "2x12V 100Ah\nTE228 | E240", ec="#38bdf8")
    _box(ax, 0.17, 0.56, 0.09, 0.14, "CB236", "70A Breaker\nISH236 | IT240", ec="#38bdf8")
    _arrow(ax, (0.15, 0.63), (0.17, 0.63), color="#38bdf8")

    # Components: Agent B (well-spaced columns & rows)
    _box(ax, 0.33, 0.56, 0.085, 0.13, "EY244", "Main Relay\nESH244A", ec="#a855f7", sub_fs=7.0)
    _box(ax, 0.435, 0.56, 0.085, 0.13, "EY260", "Bank 2 Relay\nE242 Bus", ec="#a855f7", sub_fs=7.0)

    # Upper AC path inside B
    _box(ax, 0.54, 0.65, 0.072, 0.10, "CB262", "70A", ec="#a855f7", title_fs=8.5, sub_fs=6.8)
    _box(ax, 0.54, 0.49, 0.072, 0.10, "INV2", "120VAC\nE265", ec="#a855f7", title_fs=8.5, sub_fs=6.8)
    _box(ax, 0.635, 0.57, 0.072, 0.095, "CB266", "10A AC", ec="#a855f7", title_fs=8.5, sub_fs=6.8)
    _box(ax, 0.635, 0.70, 0.072, 0.075, "EY272", "L2C", ec="#a855f7", title_fs=8.5, sub_fs=6.8)
    _box(ax, 0.635, 0.45, 0.072, 0.075, "EY275", "L2F", ec="#a855f7", title_fs=8.5, sub_fs=6.8)

    # Lower DC path inside B
    _box(ax, 0.50, 0.30, 0.082, 0.095, "CB280", "4A DC\nE281", ec="#a855f7", title_fs=8.5, sub_fs=6.8)
    _box(ax, 0.615, 0.30, 0.082, 0.095, "EY284", "L2H", ec="#a855f7", title_fs=8.5, sub_fs=6.8)

    # Wiring A->B and within B
    _arrow(ax, (0.26, 0.63), (0.33, 0.625), label="WI240", color="#f8fafc", fs=7.0, label_offset=(0.0, 0.025))
    _arrow(ax, (0.415, 0.625), (0.435, 0.625), color="#a855f7")
    _arrow(ax, (0.52, 0.65), (0.54, 0.69), color="#a855f7")
    _arrow(ax, (0.576, 0.65), (0.576, 0.59), color="#a855f7")
    _arrow(ax, (0.612, 0.55), (0.635, 0.61), color="#a855f7")
    _arrow(ax, (0.671, 0.665), (0.671, 0.70), color="#a855f7")
    _arrow(ax, (0.671, 0.57), (0.671, 0.525), color="#a855f7")
    _arrow(ax, (0.48, 0.56), (0.53, 0.395), color="#a855f7")
    _arrow(ax, (0.582, 0.348), (0.615, 0.348), color="#a855f7")

    # Components: Agent C
    _box(ax, 0.79, 0.64, 0.15, 0.105, "AC483", "80 Ohm AC Load\nIT267 (shared)", ec="#22c55e")
    _box(ax, 0.79, 0.47, 0.15, 0.105, "FAN416", "120W AC Fan\nST516 | IT267", ec="#22c55e")
    _box(ax, 0.79, 0.30, 0.15, 0.105, "DC485", "9.5 Ohm DC Load\nIT281", ec="#22c55e")

    # Wiring B->C
    _arrow(ax, (0.707, 0.735), (0.79, 0.71), label="WI265/267", color="#f8fafc", fs=6.8, label_offset=(0.0, 0.03))
    _arrow(ax, (0.707, 0.49), (0.79, 0.52), color="#22c55e")
    _arrow(ax, (0.697, 0.35), (0.79, 0.35), label="WI281", color="#f8fafc", fs=6.8, label_offset=(0.0, 0.025))

    # Cross-cutting Agents D & E + Out-of-scope banner
    _box(ax, 0.03, 0.05, 0.30, 0.14, "Agent D: Sensor Integrity",
         "No raw polling; verifies Ohm's law, dV & power balance on QUERY-IF", fc="#172554", ec="#60a5fa")
    _box(ax, 0.36, 0.05, 0.31, 0.14, "Agent E: Diagnostic Coordinator",
         "Reconciles PROPOSE messages; suppresses downstream symptoms", fc="#172554", ec="#f59e0b")
    _box(ax, 0.70, 0.05, 0.27, 0.14, "OUT OF SCOPE (NOT MODELLED)",
         "Engines | Hydraulics | Avionics | Fuel\nVisibly flagged in UI — never faked healthy",
         fc="#1f1215", ec="#ef4444", tc="#fca5a5", sc="#fda4af", ls="--")

    fig.tight_layout()
    fig.savefig(FIGURES_DIR / "diag_adapt_lite_topology.png", dpi=180, facecolor="#020617")
    plt.close(fig)


def draw_mas_architecture() -> None:
    fig, ax = plt.subplots(figsize=(12.0, 6.4), facecolor="#020617")
    ax.set_facecolor("#020617")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    ax.text(0.5, 0.96, "AeroDiag-MAS Conceptual Multi-Agent System Architecture",
            ha="center", va="center", fontsize=13, fontweight="bold", color="#f8fafc")
    ax.text(0.5, 0.918, "SPADE 4.2.1 Agents + Embedded PyJabber XMPP Server + Category 1/4 Isolated Replay + FastAPI UI",
            ha="center", va="center", fontsize=8.8, color="#94a3b8")

    # Left column: Environment & Data Replay
    _box(ax, 0.03, 0.67, 0.20, 0.17, "NASA DXC'10 Raw Files",
         "Category 1 Testbed (.txt)\n39 runs (5 nominal, 34 fault)", ec="#64748b")
    _box(ax, 0.03, 0.42, 0.20, 0.18, "Replay Loader (loader.py)",
         "Strips FaultType/FaultInject\nOptional Category 4 Masking", ec="#38bdf8")
    _box(ax, 0.03, 0.14, 0.20, 0.18, "Isolated Ground Truth",
         "Read ONLY by evaluator &\nopt-in UI 'Check Truth'", ec="#ef4444", ls="--")
    _arrow(ax, (0.13, 0.67), (0.13, 0.60), label="parse", color="#94a3b8")
    _arrow(ax, (0.13, 0.42), (0.13, 0.32), label="BLOCKED", color="#ef4444", ls="--")

    # Center: Subsystem Agents A, B, C + XMPP Bus + D, E
    _box(ax, 0.28, 0.72, 0.18, 0.13, "Agent A: source_agent", "BAT2, CB236\n[TE228,ISH236,E240,IT240]", ec="#38bdf8")
    _box(ax, 0.49, 0.72, 0.20, 0.13, "Agent B: distribution_agent", "EY244..INV2..EY284\n[ESH244A,E242,E265,E281]", ec="#a855f7")
    _box(ax, 0.72, 0.72, 0.18, 0.13, "Agent C: load_agent", "AC483, FAN416, DC485\n[IT267, IT281, ST516]", ec="#22c55e")

    _box(ax, 0.28, 0.45, 0.62, 0.16, "PyJabber Embedded XMPP Broker (127.0.0.1:5222) + CommunicationBusMonitor",
         "FIPA-ACL JSON Stanzas: query-ref | query-if | inform | confirm | disconfirm | propose | accept/reject-proposal | failure\n"
         "Category 4 Stress Hooks: XMPP Drop Prob | Transit Delay (ms) | Agent Unavailability | Ablations",
         fc="#111827", ec="#f59e0b", tc="#fde68a", sc="#e2e8f0")

    _box(ax, 0.30, 0.17, 0.26, 0.17, "Agent D: sensor_agent",
         "Analytical Redundancy Verifier\ndV, Ohm's law & INV2 efficiency", ec="#60a5fa")
    _box(ax, 0.62, 0.17, 0.26, 0.17, "Agent E: reporting_agent",
         "Root-Cause vs Symptom Coordinator\nUncertainty, Ambiguity & Abort Rec", ec="#f59e0b")

    # Arrows
    _arrow(ax, (0.23, 0.54), (0.28, 0.78), label="source slice", color="#38bdf8", rad=0.12, fs=7.0)
    _arrow(ax, (0.23, 0.52), (0.49, 0.73), label="dist slice", color="#a855f7", rad=-0.12, fs=7.0)
    _arrow(ax, (0.23, 0.50), (0.72, 0.73), label="load slice", color="#22c55e", rad=-0.18, fs=7.0)

    _arrow(ax, (0.37, 0.72), (0.37, 0.61), color="#38bdf8")
    _arrow(ax, (0.59, 0.72), (0.59, 0.61), color="#a855f7")
    _arrow(ax, (0.81, 0.72), (0.81, 0.61), color="#22c55e")

    _arrow(ax, (0.43, 0.45), (0.43, 0.34), color="#60a5fa")
    _arrow(ax, (0.75, 0.45), (0.75, 0.34), color="#f59e0b")

    # Right side output
    _box(ax, 0.91, 0.44, 0.08, 0.24, "FastAPI\n+ WS", "TypeScript\nDashboard\n&\nMetrics", ec="#38bdf8", title_fs=8.0, sub_fs=6.8)
    _arrow(ax, (0.88, 0.26), (0.95, 0.44), label="Conclusion", color="#f59e0b", fs=7.0, label_offset=(0.01, -0.02))
    _arrow(ax, (0.23, 0.16), (0.95, 0.44), label="Opt-in Check Truth (Evaluator only)", color="#ef4444", ls="--", rad=0.22, fs=7.0, label_offset=(0.0, -0.17))

    fig.tight_layout()
    fig.savefig(FIGURES_DIR / "diag_mas_architecture.png", dpi=180, facecolor="#020617")
    plt.close(fig)


def draw_state_machine() -> None:
    fig, ax = plt.subplots(figsize=(11.5, 5.8), facecolor="#020617")
    ax.set_facecolor("#020617")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    ax.text(0.5, 0.95, "Deliberative Agent State Machine (AeroDiagAgent)",
            ha="center", va="center", fontsize=13, fontweight="bold", color="#f8fafc")
    ax.text(0.5, 0.905, "Implemented in src/aerodiag/models/ontology.py (AgentState) & src/aerodiag/agents/base.py",
            ha="center", va="center", fontsize=8.8, color="#94a3b8")

    _box(ax, 0.04, 0.65, 0.16, 0.13, "INITIALIZING", "SPADE setup()", ec="#64748b")
    _box(ax, 0.27, 0.65, 0.17, 0.13, "MONITORING", "15s baseline + watch", ec="#22c55e")
    _box(ax, 0.51, 0.65, 0.19, 0.13, "ANOMALY_DETECTED", "Residual / step / stuck", ec="#f59e0b")
    _box(ax, 0.77, 0.65, 0.18, 0.13, "INVESTIGATING", "Check boundary needs", ec="#38bdf8")

    _box(ax, 0.69, 0.36, 0.23, 0.14, "REQUESTING_EVIDENCE", "Send QUERY-REF / QUERY-IF\nAwait replies (TTL = 5.0 s)", ec="#a855f7")
    _box(ax, 0.36, 0.36, 0.24, 0.14, "EVALUATING_HYPOTHESES", "Apply invariants + evidence\nscore, ambiguity tracking", ec="#38bdf8")

    _box(ax, 0.05, 0.10, 0.24, 0.14, "DIAGNOSIS_SUPPORTED", "support >= 0.45 -> PROPOSE\nto Agent E (reporting_agent)", ec="#22c55e")
    _box(ax, 0.36, 0.10, 0.25, 0.14, "DIAGNOSIS_UNRESOLVED", "Insufficient / missing / low\nsupport (< 0.45) or timeout", ec="#f59e0b")
    _box(ax, 0.68, 0.10, 0.13, 0.14, "DEGRADED", "Agent disabled /\nimpaired", ec="#ef4444")
    _box(ax, 0.84, 0.10, 0.12, 0.14, "STOPPED", "XMPP close /\nshutdown", ec="#64748b")

    _arrow(ax, (0.20, 0.715), (0.27, 0.715), label="on_start", color="#22c55e")
    _arrow(ax, (0.44, 0.715), (0.51, 0.715), label="t > 15s trigger", color="#f59e0b")
    _arrow(ax, (0.70, 0.715), (0.77, 0.715), label="assess", color="#38bdf8")
    _arrow(ax, (0.86, 0.65), (0.82, 0.50), label="need peers", color="#a855f7")
    _arrow(ax, (0.77, 0.65), (0.53, 0.50), label="ablation: skip query", color="#94a3b8", ls="--")
    _arrow(ax, (0.69, 0.43), (0.60, 0.43), label="INFORM / TTL expiry", color="#38bdf8")
    _arrow(ax, (0.42, 0.36), (0.22, 0.24), label="score >= 0.45", color="#22c55e")
    _arrow(ax, (0.48, 0.36), (0.48, 0.24), label="score < 0.45", color="#f59e0b")
    _arrow(ax, (0.80, 0.36), (0.75, 0.24), label="fault injection", color="#ef4444", ls="--")
    _arrow(ax, (0.88, 0.36), (0.90, 0.24), label="stop()", color="#64748b", ls="--")

    fig.tight_layout()
    fig.savefig(FIGURES_DIR / "diag_agent_state_machine.png", dpi=180, facecolor="#020617")
    plt.close(fig)


def draw_sequence_diagram() -> None:
    log_path = RESULTS_DIR / "xmpp_log_exp_1127_023f.json"
    entries: list[dict[str, Any]] = []
    if log_path.exists():
        entries = json.loads(log_path.read_text(encoding="utf-8"))[:11]

    fig, ax = plt.subplots(figsize=(11.8, 6.2), facecolor="#020617")
    ax.set_facecolor("#020617")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    ax.text(0.5, 0.955, "Observed SPADE XMPP Sequence Trace — Boundary Disambiguation (Exp_1127_023f: IT267.Offset)",
            ha="center", va="center", fontsize=12, fontweight="bold", color="#f8fafc")
    ax.text(0.5, 0.915, "Reconstructed directly from results/xmpp_log_exp_1127_023f.json (Real PyJabber XMPP Stanzas)",
            ha="center", va="center", fontsize=8.6, color="#94a3b8")

    actors = [
        ("load_agent", "Agent C (Loads)", 0.12, "#22c55e"),
        ("source_agent", "Agent A (Source)", 0.31, "#38bdf8"),
        ("distribution_agent", "Agent B (Dist)", 0.50, "#a855f7"),
        ("sensor_agent", "Agent D (Sensor)", 0.69, "#60a5fa"),
        ("reporting_agent", "Agent E (Coord)", 0.88, "#f59e0b"),
    ]
    xpos = {aid: x for aid, _, x, _ in actors}

    for aid, title, x, col in actors:
        _box(ax, x - 0.08, 0.81, 0.16, 0.07, title, aid, ec=col, title_fs=8.3, sub_fs=7.0)
        ax.plot([x, x], [0.06, 0.81], color=col, lw=1.2, ls=":", alpha=0.65)

    # Plot first 11 actual messages
    color_map = {
        "query-ref": "#38bdf8",
        "query-if": "#a855f7",
        "inform": "#22c55e",
        "confirm": "#60a5fa",
        "disconfirm": "#f97316",
        "propose": "#f59e0b",
        "accept-proposal": "#10b981",
        "reject-proposal": "#ef4444",
        "failure": "#ef4444",
    }

    if not entries:
        ax.text(0.5, 0.45, "No XMPP trace loaded.", ha="center", color="#ef4444")
    else:
        y0 = 0.75
        dy = 0.65 / max(len(entries), 1)
        for idx, e in enumerate(entries):
            y = y0 - idx * dy
            sx = xpos[e["sender"]]
            rx = xpos[e["recipient"]]
            perf = e["performative"]
            col = color_map.get(perf, "#e2e8f0")
            ax.annotate("", xy=(rx, y), xytext=(sx, y),
                        arrowprops=dict(arrowstyle="-|>,head_length=0.45,head_width=0.22", color=col, lw=1.5))
            summary = e["evidence_summary"][:48] + ("..." if len(e["evidence_summary"]) > 48 else "")
            lbl = f"#{e['seq']} {perf} (t={e['observation_timestamp_s']:.1f}s): {summary}"
            ax.text(0.5 * (sx + rx), y + 0.015, lbl, ha="center", va="bottom", fontsize=7.0, color=col,
                    bbox=dict(boxstyle="round,pad=0.12", facecolor="#020617", edgecolor="none", alpha=0.85))

    fig.tight_layout()
    fig.savefig(FIGURES_DIR / "diag_sequence_xmpp.png", dpi=180, facecolor="#020617")
    plt.close(fig)


def draw_pipeline_diagram() -> None:
    fig, ax = plt.subplots(figsize=(11.5, 4.8), facecolor="#020617")
    ax.set_facecolor("#020617")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    ax.text(0.5, 0.93, "Data Segregation, Anti-Leakage Replay & Offline Benchmark Evaluation Pipeline",
            ha="center", va="center", fontsize=12.5, fontweight="bold", color="#f8fafc")

    # Top: Inference path
    _box(ax, 0.03, 0.56, 0.17, 0.20, "Category 1 Data", "39 NASA DXC'10\nPhysical Runs (.txt)", ec="#38bdf8")
    _box(ax, 0.24, 0.56, 0.19, 0.20, "Observation Loader", "Drops FaultType,\nFaultInject, Antagonist", ec="#22c55e")
    _box(ax, 0.47, 0.56, 0.20, 0.20, "Optional Cat. 4 Mask", "Seeded Sensor Drop,\nXMPP Drop/Delay/Kill", ec="#f59e0b")
    _box(ax, 0.71, 0.56, 0.25, 0.20, "Inference Execution", "Local Baseline | Centralized |\nSPADE Cooperative MAS", ec="#a855f7")

    _arrow(ax, (0.20, 0.66), (0.24, 0.66), color="#38bdf8")
    _arrow(ax, (0.43, 0.66), (0.47, 0.66), color="#22c55e")
    _arrow(ax, (0.67, 0.66), (0.71, 0.66), color="#f59e0b")

    # Bottom: Post-hoc evaluation
    _box(ax, 0.24, 0.16, 0.22, 0.20, "Ground Truth Store", "Isolated DXC'10 Labels\n(Never visible to Agents)", ec="#ef4444", ls="--")
    _box(ax, 0.54, 0.16, 0.42, 0.20, "Post-Hoc Evaluation & Artifacts",
         "Detection, FPR, Component/Mode Acc, DXC'10 Cost Case I-III,\nLatency, Msg Overhead -> CSV, JSON, PNG Figures", ec="#60a5fa")

    _arrow(ax, (0.115, 0.56), (0.24, 0.26), label="GT headers only", color="#ef4444", ls="--", fs=7.2)
    _arrow(ax, (0.46, 0.26), (0.54, 0.26), color="#ef4444")
    _arrow(ax, (0.835, 0.56), (0.75, 0.36), label="DiagnosticConclusion", color="#a855f7", fs=7.5)

    fig.tight_layout()
    fig.savefig(FIGURES_DIR / "diag_replay_and_eval_pipeline.png", dpi=180, facecolor="#020617")
    plt.close(fig)


def main() -> None:
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    draw_topology_diagram()
    draw_mas_architecture()
    draw_state_machine()
    draw_sequence_diagram()
    draw_pipeline_diagram()
    print("Generated all architectural diagrams in figures/ cleanly.")


if __name__ == "__main__":
    main()
