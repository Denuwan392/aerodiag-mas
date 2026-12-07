# System & Multi-Agent Architecture — AeroDiag-MAS

## 1. Architectural Separation of Concerns

AeroDiag-MAS separates **environment replay**, **distributed multi-agent diagnostics**, **communication monitoring/impairment**, and **maintenance decision-support visualization** into four isolated layers:

1. **Data Replay & Anti-Leakage Layer (`src/aerodiag/environment/loader.py`)**
   - Reads raw DXC'10 DPI `.txt` files (`39` scenarios: `5` nominal, `34` single-fault).
   - Strips line-1 metadata headers (`FaultType`, `FaultMode`, `FaultLocation`), inline `FaultInject` markers, and `AntagonistCommand` tags (`Exp_1187`) before emitting chronological `ObservationFrame` objects containing only sensor values (`TE228`, `ISH236`, `E240`, `IT240`, `ESH244A`, `E242`, `E265`, `E281`, `IT267`, `IT281`, `ST516`).
   - Isolates ground truth into a dedicated `load_ground_truth()` path used exclusively by the post-hoc evaluator (`evaluation/metrics.py`) and explicit "Check Ground Truth" operator button.

2. **Subsystem Partitioning & Partial Local Knowledge (`src/aerodiag/models/topology.py`)**
   - Each subsystem agent perceives **only its assigned sensor subset** inside `perceive_frame(frame)`:
     - **Agent A (`source_agent@localhost`)** — Power Source (`BAT2`, `CB236`): perceives `["TE228", "ISH236", "E240", "IT240"]`.
     - **Agent B (`distribution_agent@localhost`)** — Power Distribution (`EY244`, `EY260`, `CB262`, `INV2`, `CB266`, `CB280`, `EY272`, `EY275`, `EY284`): perceives `["ESH244A", "E242", "E265", "E281"]`.
     - **Agent C (`load_agent@localhost`)** — Electrical Loads (`AC483`, `FAN416`, `DC485`): perceives `["IT267", "IT281", "ST516"]`.
     - **Agent D (`sensor_agent@localhost`)** — Sensor Integrity: owns **no raw primary telemetry polling** (`sensors: []`); reacts to `QUERY_IF` checks by gathering cross-boundary peer summaries and evaluating analytical redundancy.
     - **Agent E (`reporting_agent@localhost`)** — Diagnostic Coordinator: owns **no raw sensors**; reconciles `PROPOSE` messages from A–D, suppresses downstream symptoms in favor of upstream root causes, tracks ambiguity/uncertainty, and issues `ACCEPT_PROPOSAL` / `REJECT_PROPOSAL`.

3. **SPADE XMPP Transport & Impairment Bus (`src/aerodiag/agents/base.py`, `src/aerodiag/messaging/impairment.py`)**
   - Agents execute `AeroDiagAgent.MessageDispatcherBehaviour(CyclicBehaviour)` over a genuine embedded **PyJabber** (`127.0.0.1`) XMPP server.
   - `CommunicationBusMonitor` audits every ACL message with byte size, sequence number, conversation ID, and controlled Category 4 impairment (`message_drop_prob`, `message_delay_ms`, `disabled_agents`, ablations).

4. **Backend API & Browser UI (`src/aerodiag/api/server.py`, `frontend/`)**
   - FastAPI + WebSocket (`/ws/telemetry`) streams replay frames, topology node states, agent state histories, live FIPA-ACL logs, and diagnostic conclusions to a TypeScript dark aerospace dashboard.

---

## 2. Deliberative Agent State Machine

Every `AeroDiagAgent` implements the 10-state finite state machine defined in `AgentState` (`src/aerodiag/models/ontology.py`):

- `INITIALIZING` -> `MONITORING` (on XMPP `MessageDispatcherBehaviour.on_start`)
- `MONITORING` -> `ANOMALY_DETECTED` (local residual/step-drop/stuck/open trigger after 15 s calibration baseline)
- `ANOMALY_DETECTED` -> `INVESTIGATING` -> `REQUESTING_EVIDENCE` (sends FIPA-ACL `QUERY_REF` to peer subsystem agents and `QUERY_IF` to Agent D)
- `REQUESTING_EVIDENCE` -> `EVALUATING_HYPOTHESES` (once all non-expired peer replies arrive or `ttl_s = 5.0` triggers `expire_timed_out_requests`)
- `EVALUATING_HYPOTHESES` -> `DIAGNOSIS_SUPPORTED` (top hypothesis `support_score >= 0.45`, emitted via `PROPOSE` to Agent E) or `DIAGNOSIS_UNRESOLVED` (`support_score < 0.45` or insufficient evidence)
- Any active state -> `DEGRADED` (when disabled via agent-unavailability fault injection)
- `STOPPED` (on clean XMPP agent shutdown)

---

## 3. FIPA-ACL Communication Ontology

All inter-agent messages serialize an `ACLPayload` Pydantic JSON model inside standard SPADE `Message` stanzas (`ontology="aerodiag-eps-v1"`, `language="json"`):

| Performative | Sender -> Recipient | Purpose in Diagnostic Protocol |
|---|---|---|
| `query-ref` | A/B/C -> peers, or D -> A/B/C | Request peer local feature summaries across subsystem boundaries |
| `query-if` | A/B/C -> Agent D | Ask whether local sensor excursion is an isolated sensor fault or a physical fault |
| `inform` | Peers -> requester | Supply serialized `SensorFeatureState` summaries (`baseline_mean`, `smoothed_residual`, `anomaly_kind`, `step_drop_3s`) |
| `confirm` / `disconfirm` | Agent D -> requester | Confirm isolated sensor fault (e.g., `IT267.Offset`) or disconfirm in favor of physical component fault (e.g., `EY244.StuckOpen`) |
| `propose` | A/B/C/D -> Agent E | Submit ranked candidate hypotheses + evidence lists (`supporting`, `contradictory`, `unavailable`) |
| `accept-proposal` / `reject-proposal` | Agent E -> proposer | Confirm winning root cause or reject superseded downstream symptom hypothesis |
| `failure` | Responder -> requester | Explicit inability to provide requested evidence (missing/no local observations) |

---

## 4. Analytical Redundancy & Root-Cause Reconciliation

Because NASA ADAPT-Lite runs start at different battery states of charge (`24.1 V` down to `21.2 V` across test runs), residual detection calibrates an initial per-scenario 15 s healthy baseline (`baseline_mean`, `baseline_std`) per sensor while enforcing **physical invariants** (`compute_cross_sensor_invariants` in `src/aerodiag/diagnostics/residuals.py`):

1. **Relay Continuity (`dV_240_242`):** `E240 - E242` nominal `0.0717 V` (`threshold = 0.35 V`). Isolates `EY244.StuckOpen` vs `E240`/`E242` sensor faults.
2. **Feeder Continuity (`dV_242_281`):** `E242 - E281` nominal `0.4835 V` (`threshold = 0.90 V`). Separates `EY260.StuckOpen` from upstream battery/relay loss.
3. **Ohm's Law on DC485 (`R_dc485_ohm`):** `E281 / IT281` nominal `9.696 Ω` (`threshold = 0.55 Ω`). Distinguishes `DC485` resistive faults (`Offset`/`Drift`/`Intermittent`) from `IT281` current sensor offsets when `IT240` fails to track `IT281`.
4. **Inverter Power Conservation (`inv_power_balance`):** `eff = (E265 * IT267) / (E242 * (IT240 - IT281))` nominal `0.825` (`threshold = 0.08`). Resolves three classic boundary ambiguities:
   - `IT267.Offset` vs `AC483` load fault (`IT240` stays constant -> sensor fault confirmed by Agent D).
   - `CB262.FailedOpen` (`E265` rises/holds near `121.5 V` transiently while `IT240` drops ~13 A and `DC485` stays healthy) vs `INV2.FailedOff` (`E265 -> 0 VAC` immediately).
   - `E265.Stuck` (frozen zero-variance `E265` with normal `IT267` and `ST516`).
5. **Switch Position Consistency:** Compares `ISH236` vs `E240`/`IT240` (`CB236`) and `ESH244A` vs `E240`/`E242` (`EY244`).

When **Agent E (`ReportingCoordinatorAgent`)** merges proposals in `build_conclusion()`:
- Duplicate `(component_id, fault_mode)` entries are merged without double-counting shared observations.
- Causal upstream precedence (`CB236`, `EY244` > `EY260` > `CB262`, `INV2`, `CB266`) ranks primary upstream causes ahead of downstream consequences (`INV2`, `AC483`, `FAN416`, `DC485` loss).
- Missing or timed-out cross-boundary evidence lowers `support_score` proportionally and populates `ambiguity_group` / `uncertainty_reason`, transitioning the diagnosis to `DIAGNOSIS_AMBIGUOUS` or `DIAGNOSIS_UNRESOLVED` rather than guessing.
