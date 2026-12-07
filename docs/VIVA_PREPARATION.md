# Viva Preparation & Live Demonstration Guide — AeroDiag-MAS

## 1. Key Viva Questions & Evidence-Grounded Answers

1. **Why is AeroDiag-MAS a genuine Multi-Agent System rather than a centralized rule script?**
   - Subsystem agents (`source_agent`, `distribution_agent`, `load_agent`, `sensor_agent`, `reporting_agent`) are distinct `spade.agent.Agent` processes running `MessageDispatcherBehaviour` over an actual PyJabber XMPP broker (`127.0.0.1`). Each agent enforces strict local sensor ownership inside `perceive_frame()`: without XMPP `QUERY_REF`/`INFORM` exchanges (tested in `E7` ablation and Baseline 1), local accuracy drops from **`100.0%` (`34/34`)** to **`79.4%` (`27/34`)** across the 39 NASA runs and **`60.0%`** on the `STRATIFIED_12` boundary suite.

2. **How do your agents prevent ground-truth leakage during evaluation?**
   - Raw NASA DXC'10 files embed `FaultType`, `FaultMode`, `FaultLocation`, inline `FaultInject` markers, and `AntagonistCommand` in `Exp_1187`. `src/aerodiag/environment/loader.py` strips all metadata before emitting `ObservationFrame` streams, isolating labels in `load_ground_truth()`, which is invoked strictly post-hoc by `evaluation/metrics.py` and the opt-in UI "Check Ground Truth" action.

3. **How do agents distinguish a physical component fault (e.g., `AC483` load fault) from a sensor fault (`IT267.Offset`)?**
   - Using analytical redundancy (`compute_cross_sensor_invariants` in `src/aerodiag/diagnostics/residuals.py`): inverter power conservation `eff = (E265 * IT267) / (E242 * (IT240 - IT281)) ≈ 0.825` requires load current perturbations on `IT267` to reflect proportionally in upstream source current `IT240`. Agent C queries Agent A (`IT240`) and Agent D (`QUERY_IF`): if `IT240` remains nominal while `IT267` shifts (`Exp_1127_023f`), Agent D sends `CONFIRM IT267.Offset`.

4. **How does Agent E separate upstream root causes from downstream symptoms?**
   - In `Exp_1187` (`EY244.StuckOpen`), downstream sensors (`E242`, `E265`, `E281`, `IT267`, `IT281`, `ST516`) all collapse simultaneously, triggering multiple candidate alarms. `ReportingCoordinatorAgent.build_conclusion()` (`src/aerodiag/agents/subsystem_agents.py`) deduplicates `(component_id, fault_mode)` proposals without double-counting shared evidence and enforces topological upstream precedence (`CB236`, `EY244` > `EY260` > `CB262`, `INV2`, `CB266`), marking `INV2`, `AC483`, `FAN416`, `DC485` as `downstream_symptoms`.

5. **Why did you choose SPADE instead of NetLogo, JADE, or LLM agents?**
   - NetLogo targets spatial patch models rather than XMPP/FIPA-ACL multi-rate telemetry. JADE requires JVM/IPC bridging to the scientific Python stack (`NumPy`, `NetworkX`, `FastAPI`). LLM agents introduce nondeterminism, latency, and external dependencies unsuitable for offline safety-relevant diagnostics. Detailed rationales and limitations live in `docs/decisions/ADR_SUMMARY.md`.

6. **How do agents handle nominal battery voltage variation across test days?**
   - Nominal NASA ADAPT-Lite runs (`Exp_1127_002`, `014`, `020`, `029`, `041`) span initial battery terminal voltages from `24.1 V` down to `21.2 V`. Rather than triggering false under-voltage alarms on a fixed 24 V constant, `SensorFeatureState.update()` calibrates a 15 s healthy start median while preserving absolute sanity bounds and cross-sensor continuity invariants (`E240 - E242 ≈ 0.072 V`, `E242 - E281 ≈ 0.484 V`), achieving **`0/5` (`0.0%`) FPR** in `E1`.

7. **What happens when messages are dropped, delayed, or an agent goes offline?**
   - Every `QUERY_REF`/`QUERY_IF` carries a simulation-time `ttl_s` (`4.0–5.0 s`). If an XMPP packet drops (`E6`) or an agent is disabled (`DEGRADED`), `expire_timed_out_requests` unlocks hypothesis scoring without treating unanswered requests as "normal"; missing boundary sensors populate `unavailable_evidence` and cap confidence (`support_score < 1.0`) or emit `DIAGNOSIS_UNRESOLVED`. Multi-checkpoint refreshes (`+4 s`, `+14 s`, `20 s`) recover up to `30%` message loss (`100.0%` component accuracy on `STRATIFIED_12`) before degrading at `60%` loss (`76.7%`) or Agent B outage (`70.0%`).

8. **What was the biggest synchronization challenge discovered during experiments, and how did you solve it?**
   - NASA ADAPT-Lite runs mix `10 Hz` source channels (`E240`, `IT240`, `E242`) with `2 Hz` load channels (`IT267`, `IT281`, `ST516`). Early source triggers caused Agent A to propose `IT240.Offset` before Agent C's 4 s median settled, and Agent D cached initial stale peer snapshots. Adding `+4 s`/`+14 s` stabilization checkpoints, 1 s peer-staleness invalidation, and `DISCONFIRM` retractions lifted MAS component accuracy from `55.9%` to **`100.0%` (`34/34`)**.

9. **What is the scope boundary regarding aircraft systems?**
   - AeroDiag-MAS models **strictly** the 14 physical components and 11 sensors of **NASA ADAPT-Lite (`DXC'10 DPI`)**. Propulsion/Engines, Hydraulic Systems, Flight Control/Avionics Bus, and Fuel Management are explicitly listed as `NOT MODELLED` in topology payloads and the UI.

10. **Why were multi-fault runs (`E9`) not benchmarked?**
    - NASA DXC'10 DPI contains exclusively nominal (`5`) and single-fault (`34`) scenarios (`Table 1` of `DXC10_IndustrialTrackDescription.pdf`); claiming multi-fault accuracy without ground-truth testbed recordings would fabricate evidence.

---

## 2. Five-Minute Live Viva Demonstration Script

1. **Launch & Architecture Walkthrough (`0:00–1:00`):** Run `./scripts/start_app.sh` and open `http://127.0.0.1:8000`. Show `XMPP / WS: Connected`, the 5 SPADE agents in `Agent Monitor`, and point out the `NOT MODELLED` aircraft scope banner on `System Overview`.
2. **Root-Cause vs Symptom Demo (`1:00–2:30`):** Select `Exp_1187_pb_ADAPT-Lite`, Strategy `Cooperative MAS (SPADE XMPP)`, `20x` speed, click **Run Replay**. Show `EY244.StuckOpen` isolated cleanly, inspect the FIPA-ACL trace (`query-ref`, `query-if`, `inform`, `disconfirm`, `propose`, `accept-proposal`) in **XMPP Communication**, and click **Check Ground Truth** (`Component Isolated: YES | DXC'10 Cost: Case I (0)`).
3. **Sensor vs Physical Fault Disambiguation (`2:30–3:45`):** Replay `Exp_1127_023f_pb_ADAPT-Lite` (`IT267.Offset`) under `Cooperative MAS`, highlighting Agent D's `CONFIRM IT267.Offset` check against `IT240`. Switch to `Independent Local` in **Experiment Lab** or describe `E3` to show why local-only fails (`AC483`).
4. **Impairment & Ablation Proof (`3:45–5:00`):** Switch to **Evaluation Metrics** tab showing the persisted `E1–E7` tables (`100.0%` MAS vs `79.4%` Local across 39 NASA runs; `60.0%` when boundary queries are ablated in `E7`; `90.0%` + `DIAGNOSIS_UNRESOLVED` flagging under Category 4 random dropout).
