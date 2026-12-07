# AeroDiag-MAS: A Cooperative Multi-Agent System for Fault Detection and Isolation in Aerospace Electrical Power Systems

**Module:** CM3630 — Multi-Agent Systems  
**Subtitle:** An Evidence-Driven Diagnostic Modelling System Using NASA ADAPT-Lite Benchmarks  
**Classification:** Offline Educational Maintenance Decision-Support Prototype  

---

## 1. Executive Summary

**AeroDiag-MAS** investigates how autonomous diagnostic software agents holding strictly partial, subsystem-local telemetry cooperate through structured FIPA-ACL evidence exchange to detect, isolate, identify, and explain electrical power system (EPS) faults. Grounded strictly in the published **NASA ADAPT-Lite (`DXC'10 Diagnostic Problem I`)** physical testbed benchmark (`39` chronological runs: `5` nominal, `34` single-fault), the system distributes responsibility across five genuine **SPADE (`spade==4.2.1`)** agents communicating over an embedded **PyJabber (`pyjabber==0.5.2`)** XMPP server (`source_agent`, `distribution_agent`, `load_agent`, `sensor_agent`, and `reporting_agent`).

Across all `39` real NASA testbed scenarios, **Independent Local** diagnosis without communication achieves only **`79.4%` (`27/34`)** component isolation because sensor biases and cross-bus continuity losses look identical from one side of an electrical bus (`E3`). Adding structured inter-agent XMPP exchange lifts **Cooperative MAS** accuracy to **`100.0%` (`34/34`) component isolation**, **`97.1%` (`33/34`) fault mode identification**, **`0.0%` (`0/5`) nominal false-positive rate**, and minimal **DXC'10 diagnostic cost (`140.0` vs `220.0`)**—matching the centralized global-telemetry upper bound while preserving subsystem modularity. Controlled Category 4 ablations confirm that disabling cross-agent boundary queries drops isolation by **40 percentage points (`100.0% -> 60.0%`)**, proving that inter-agent evidence exchange drives the diagnostic gain.

---

## 2. Problem Motivation & Research Question

Modern aerospace maintenance relies on fault isolation across interconnected power generation, routing relays, inverters, circuit protection, and heterogeneous AC/DC loads. When telemetry ownership is decentralized across subsystem controllers, local agents face three fundamental failure modes:

1. **Sensor-vs-Component Ambiguity:** A current offset on an AC branch sensor (`IT267.Offset`) appears locally indistinguishable to a load agent from a physical load resistance shift (`AC483.ResistanceOffset`).
2. **Propagation Cascades:** An upstream relay stuck open (`EY244.StuckOpen`) collapses downstream bus voltages and currents across distribution and load subsystems simultaneously, burying the primary root cause under downstream symptom alarms.
3. **Partial Observability & Impairment:** Dropped packets, sensor masking, or agent unavailability can tempt naive rule systems into treating missing evidence as "normal."

**Central Modelling Question:** *How can autonomous diagnostic agents with partial local knowledge cooperate through FIPA-ACL evidence exchange over XMPP to isolate aerospace EPS faults accurately, distinguish root causes from downstream symptoms, and quantify diagnostic uncertainty?*

---

## 3. Scope Boundaries & Aerospace Safety Framing

AeroDiag-MAS is strictly an **offline educational maintenance decision-support prototype**. It never connects to, controls, or issues maintenance instructions for any operational aircraft. Following disciplined aerospace systems engineering boundaries, only the **14 physical components and 11 sensors documented in NASA ADAPT-Lite (`DXC'10 DPI`)** are modelled. Unmodelled aircraft systems (`Propulsion / Engines`, `Hydraulic Systems`, `Flight Control & Avionics Bus`, `Fuel Management System`) are explicitly displayed as `NOT MODELLED` in topology APIs and the operator interface so unsupported systems are never falsely implied to be healthy.

![NASA ADAPT-Lite Topology and Agent Boundaries](figures/diag_adapt_lite_topology.png)

---

## 4. Literature & Benchmark Evidence Synthesis

All domain assumptions, sampling parameters, and diagnostic rules were traced directly to primary documentation recorded in [docs/SOURCE_EVIDENCE_REGISTER.md](docs/SOURCE_EVIDENCE_REGISTER.md):

- **NASA DXC'10 Industrial Track (`DXC10_IndustrialTrackDescription.pdf`, `ADAPT-Lite.xml`, `ComponentList.html`):** Defines the 24 VDC battery source (`BAT2`), main breaker (`CB236`), routing relays (`EY244`, `EY260`, `EY272`, `EY275`, `EY284`), 24 VDC -> 120 VAC inverter (`INV2`), circuit breakers (`CB262`, `CB266`, `CB280`), loads (`AC483`, `FAN416`, `DC485`), 1/2/10 Hz multi-rate sensors, nominal all-closed configuration (`Table 2`), fault abort rules (`Table 4`), and diagnostic cost penalties (`Table 6`).
- **Mengshoel et al. (`BNandADAPTv18.pdf`, AAAI 2008):** Separates physical component health variables from sensor health variables via analytical redundancy across electrical buses.
- **NASA `VirtualADAPT` Repository:** Confirms canonical ADAPT fault taxonomies (`Abrupt`, `Incipient`/`Drift`, `Offset`, `Stuck`, `Intermittent`).
- **DFKI / OMAHA Aircraft Case-Based MAS Literature (Publications `7500`, `8119`, `9538`):** Validates multi-agent subsystem decomposition and human-in-the-loop maintenance decision support (with metadata verified via CEUR-WS/DBLP where DFKI web endpoints presented anti-bot gates).
- **SPADE Documentation:** Confirms Python `Agent`/`CyclicBehaviour` architecture and XMPP stanza metadata conventions.

---

## 5. Data Engineering, Provenance & Anti-Leakage Architecture

All benchmark datasets strictly enforce four-category separation (`data/README.md`, `data/DATA_MANIFEST.json`, `data/DATA_DICTIONARY.csv`, `docs/DATA_VALIDATION_REPORT.md`):

- **Category 1 (Primary Evaluation):** `39` raw physical testbed recordings in `data/raw/dxc10/extracted/dpi_sample/` (`5` nominal `Exp_1127_*`, `34` single-fault runs), verified by SHA-256 checksums, monotonic timestamps, and zero nominal range violations (`scripts/validate_data.py`).
- **Category 4 (Controlled Stress Perturbations):** Seeded runtime sensor masking (`drop_sensors`, `drop_rate`), XMPP drop/delay injection, and agent unavailability configured dynamically without modifying Category 1 files.
- **Anti-Leakage Boundary:** `src/aerodiag/environment/loader.py` strips line-1 `FaultType`/`FaultMode`/`FaultLocation` headers, inline `FaultInject` markers, and `AntagonistCommand` tokens (`Exp_1187`) before constructing chronological `ObservationFrame` streams. Ground truth is exposed exclusively to post-hoc evaluators.

![Data Replay and Anti-Leakage Pipeline](figures/diag_replay_and_eval_pipeline.png)

---

## 6. Architecture Decision Records Summary

Six formal ADRs documented in [docs/decisions/ADR_SUMMARY.md](docs/decisions/ADR_SUMMARY.md) justify core platform choices:

1. **SPADE (`4.2.1`) + Embedded PyJabber (`0.5.2`):** Genuine asynchronous XMPP messaging and ACL metadata inside an offline Python `3.12` process without external daemon setup.
2. **Rejection of NetLogo:** Unsuitable for continuous multi-rate electrical signal regression, Ohm's-law analytical redundancy, and FIPA-ACL XMPP protocols.
3. **Rejection of JADE:** Requires brittle JVM-to-Python IPC bridging for scientific arrays (`NumPy`), topology graphs (`NetworkX`), and `FastAPI` streaming.
4. **Deterministic Model-Based Reasoning Over LLMs:** Guarantees zero hallucination, 100% deterministic replay repeatability, microsecond scoring, and explicit evidence accounting (`supporting`, `contradictory`, `unavailable`).
5. **NASA ADAPT-Lite Scope:** Provides complete real hardware ground truth without fabricating commercial aircraft subsystem specifications.
6. **Chronological Benchmark Replay:** Preserves authentic sensor noise, quantization (`ST516` at 2 Hz), and battery state-of-charge shifts (`24.1 V -> 21.2 V`).

---

## 7. Multi-Agent System Architecture & Agent Roles

![AeroDiag-MAS Architecture](figures/diag_mas_architecture.png)

Five autonomous `spade.agent.Agent` entities operate concurrently with strict local boundaries (`AGENT_SCOPES` in `src/aerodiag/models/topology.py`):

| Agent ID | Subsystem Role | Owned Components | Perceived Raw Telemetry |
|---|---|---|---|
| `source_agent` (Agent A) | Power Source Diagnostic Agent | `BAT2`, `CB236` | `TE228`, `ISH236`, `E240`, `IT240` |
| `distribution_agent` (Agent B) | Power Distribution Diagnostic Agent | `EY244`, `EY260`, `CB262`, `INV2`, `CB266`, `CB280`, `EY272`, `EY275`, `EY284` | `ESH244A`, `E242`, `E265`, `E281` |
| `load_agent` (Agent C) | Electrical Loads Diagnostic Agent | `AC483`, `FAN416`, `DC485` | `IT267`, `IT281`, `ST516` |
| `sensor_agent` (Agent D) | Sensor Integrity Verifier | Cross-boundary sensor health (`11` channels) | None directly (queries peers on `QUERY_IF`) |
| `reporting_agent` (Agent E) | Diagnostic Coordinator | None (`reconciles PROPOSE messages`) | None directly (no raw telemetry access) |

---

## 8. Deliberative State Machine & FIPA-ACL Protocol

Each agent executes a 10-state deliberative lifecycle (`AgentState` in `src/aerodiag/models/ontology.py`): `INITIALIZING -> MONITORING -> ANOMALY_DETECTED -> INVESTIGATING -> REQUESTING_EVIDENCE -> EVALUATING_HYPOTHESES -> {DIAGNOSIS_SUPPORTED | DIAGNOSIS_UNRESOLVED}`, alongside `DEGRADED` and `STOPPED`.

![Agent State Machine](figures/diag_agent_state_machine.png)

Inter-agent messages serialize validated `ACLPayload` JSON objects across FIPA-ACL performatives (`query-ref`, `query-if`, `inform`, `confirm`, `disconfirm`, `propose`, `accept-proposal`, `reject-proposal`, `failure`). Figure below reconstructs an actual PyJabber XMPP exchange trace (`results/xmpp_log_exp_1127_023f.json`) showing how Agent C (`load_agent`) resolves an ambiguous `IT267.Offset` sensor shift against `AC483` via cross-boundary `INFORM` and Agent D `CONFIRM`.

![Observed SPADE XMPP Sequence Trace](figures/diag_sequence_xmpp.png)

---

## 9. Diagnostic Physics, Analytical Redundancy & Root-Cause Reasoning

Because test runs span multiple battery discharge levels (`24.1 V -> 21.2 V`), each sensor computes rolling residuals relative to its initial 15 s healthy scenario baseline while evaluating **five cross-boundary conservation invariants** (`compute_cross_sensor_invariants` in `src/aerodiag/diagnostics/residuals.py`):

1. **Relay Continuity (`dV_240_242`):** `E240 - E242 ≈ 0.0717 V` (`threshold = 0.35 V`)
2. **Feeder Continuity (`dV_242_281`):** `E242 - E281 ≈ 0.4835 V` (`threshold = 0.90 V`)
3. **Ohm's Law (`R_dc485_ohm`):** `E281 / IT281 ≈ 9.696 Ω` (`threshold = 0.55 Ω`)
4. **Inverter Power Conservation (`inv_power_balance`):** `(E265 * IT267) / (E242 * (IT240 - IT281)) ≈ 0.825` (`threshold = 0.08`)
5. **Switch Position Consistency (`ey244_pos_vs_voltage`, `cb236_pos_vs_current`)**

Multi-rate telemetry (`10 Hz` source vs `2 Hz` load) introduces transient skew immediately after fault onset. To eliminate premature local false claims (initially observed when `10 Hz` `IT240` outpaced `2 Hz` `IT267`/`IT281` transitions), agents trigger synchronized stabilization refreshes (`+4 s`, `+14 s`, `20 s`), enforce 1 s peer-feature staleness expiry inside Agent D, and transmit explicit `DISCONFIRM` retractions to Agent E whenever refreshed cross-boundary evidence invalidates an early hypothesis.

---

## 10. Interactive Operator Dashboard & Software Engineering

Built cleanly with **FastAPI + WebSocket (`/ws/telemetry`)** (`src/aerodiag/api/server.py`) and a compiled **TypeScript** frontend (`frontend/src/app.ts` built via native Node `stripTypeScriptTypes` to `frontend/dist/app.js`), the UI provides live topology overlays, multi-channel sensor residual plots, agent state-machine inspection, searchable XMPP message logs, explicit opt-in ground-truth auditing, Category 4 impairment injection controls, and `NOT MODELLED` system guardrails.

![Live AeroDiag Overview During EY244.StuckOpen Replay](figures/app_overview_ey244.png)

![Live AeroDiag Evaluation Metrics Tab](figures/app_eval_dashboard.png)

---

## 11. Benchmark Evaluation Results (`E1`–`E8`)

### 11.1 Strategy Comparison (`E1`–`E4`, All 39 NASA ADAPT-Lite Scenarios)

| Strategy | Detection Rate | Nominal FPR | Component Acc | Mode Acc | Mean Det. Delay | Mean Iso. Delay | Mean Msgs | Mean Wall Time | DXC'10 Cost |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Independent Local** | `100.0%` | `0.0%` | `79.4%` (`27/34`) | `76.5%` (`26/34`) | `12.123 s` | `17.164 s` | `0.0` | `903.1 ms` | `220.0` |
| **Centralized Baseline** | `100.0%` | `0.0%` | **`100.0%` (`34/34`)** | **`97.1%` (`33/34`)** | `12.123 s` | `14.299 s` | `0.0` | `862.7 ms` | `140.0` |
| **Cooperative MAS (SPADE)** | `100.0%` | `0.0%` | **`100.0%` (`34/34`)** | **`97.1%` (`33/34`)** | `12.123 s` | `14.299 s` | `309.1` | `1678.4 ms` | `140.0` |

![E4 Architecture Comparison](figures/fig_architecture_comparison.png)

![Per-Component Isolation Gain](figures/fig_per_component_isolation.png)

- **Only Single Mode Miss (`Exp_1127_008f`):** `E242.Drift` isolated component `E242` cleanly (`Case I`, cost `0.0`), misclassifying slow drift as `E242.Offset` after crossing threshold late at `+94.77 s`.
- **Event-Driven Communication Efficiency (`E8`):** Nominal scenarios emit `0` XMPP messages; faulty runs execute ~140x faster than real time (`1.68 s` per 240 s scenario).

![Latency and Message Overhead](figures/fig_latency_and_messages.png)

### 11.2 Controlled Stress Tests & Cooperation Ablations (`E5`–`E7`, `264` Runs)

| Exp | Condition | Runs | Comp. Acc | Mode Acc | Unresolved | Ambiguous | Mean Msgs |
|---|---|---:|---:|---:|---:|---:|---:|
| `E5` | Baseline (`0%` masking) | `12` | `100.0%` | `100.0%` | `0.0%` | `0.0%` | `187.6` |
| `E5` | Missing `E265` | `12` | `90.0%` | `90.0%` | `0.0%` | `0.0%` | `180.8` |
| `E5` | Missing `IT240` | `12` | `80.0%` | `80.0%` | `0.0%` | `16.7%` | `166.6` |
| `E5` | Random `25%` dropout (`3` seeds) | `36` | `90.0%` | `80.0%` | `16.7%` | `25.0%` | `240.0` |
| `E5` | Random `50%` dropout (`3` seeds) | `36` | `90.0%` | `80.0%` | `13.9%` | `22.2%` | `245.7` |
| `E6` | XMPP drop `10%` (`3` seeds) | `36` | `96.7%` | `96.7%` | `0.0%` | `0.0%` | `170.3` |
| `E6` | XMPP drop `30%` (`3` seeds) | `36` | `100.0%` | `96.7%` | `0.0%` | `0.0%` | `141.8` |
| `E6` | XMPP drop `60%` (`3` seeds) | `36` | `76.7%` | `73.3%` | `0.0%` | `0.0%` | `105.3` |
| `E6` | XMPP delay `25 ms` | `12` | `100.0%` | `100.0%` | `0.0%` | `0.0%` | `186.8` |
| `E6` | Agent B (`distribution_agent`) disabled | `12` | `70.0%` | `70.0%` | `0.0%` | `8.3%` | `113.6` |
| `E7` | Ablation: Disable Agent D | `12` | `100.0%` | `100.0%` | `0.0%` | `0.0%` | `107.3` |
| `E7` | **Ablation: Disable boundary queries** | `12` | **`60.0%`** | **`60.0%`** | `0.0%` | `33.3%` | `19.5` |

![Stress Tests and Ablations](figures/fig_stress_tests_e5_e6_e7.png)

---

## 12. Verification Summary & Test Evidence

Full automated verification via `PYTHONPATH=src .venv/bin/pytest tests/unit tests/integration tests/e2e -v` achieved **`13 passed in 20.86s`** (`0` failed, `0` skipped), spanning unit data/residual checks, multi-agent XMPP fault isolation and message-loss scenarios, and live FastAPI ASGI replay + UI inspection. Complete execution tables are recorded in [reports/TESTING_REPORT.md](reports/TESTING_REPORT.md).

---

## 13. Limitations & Future Engineering Work

1. **Random Missing-Sample False Alarms (`E5`):** Under severe random `25%–50%` dropouts (`FPR 83.3%–100%`), nominal signals exhibit window discontinuities mistaken for excursions; Kalman/state-space imputation and missingness-aware hysteresis would curb dropout-induced false positives.
2. **Single-Fault Benchmark Ceiling (`E9`):** DXC'10 DPI contains only single-fault scenarios; evaluating simultaneous multi-fault superpositions would require validated DXC'10 DPII or VirtualADAPT simulated multi-fault suites cleanly labeled as Category 2.
3. **Passive Observational Replay:** Agents passively diagnose prerecorded testbed streams rather than executing active relay-probing actions (`EY236_OP`/`EY244_CL`).
4. **Shallow Drift Separation (`Exp_1127_008f`):** Extending post-onset linear slope evaluation over longer sliding windows would capture ultra-slow sensor drifts (`< 0.0022 V/s`).

---

## 14. Conclusion

AeroDiag-MAS demonstrates experimentally on real NASA ADAPT-Lite testbed recordings that autonomous subsystem agents with strictly partial local observability can equal centralized global diagnostic performance (**`100.0%` component isolation**, **`0.0%` nominal FPR**, **`97.1%` mode identification**) strictly through event-driven FIPA-ACL XMPP evidence exchange, analytical redundancy verification, causal upstream precedence, and transparent uncertainty accounting.
