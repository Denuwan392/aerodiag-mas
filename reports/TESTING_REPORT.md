# Testing & Verification Report — AeroDiag-MAS

## 1. Test Environment & Verification Scope

- **Platform:** macOS (`darwin`), Python `3.12.0` inside `.venv`, `pytest 9.2.0`, `pytest-asyncio 1.5.0` (`asyncio_mode = "auto"`, session-scoped loop), `spade==4.2.1`, `pyjabber==0.5.2`, `fastapi==0.165.2`, `httpx==0.29.0`.
- **Verification Strategy:** All unit, live XMPP multi-agent integration, FastAPI E2E replay, benchmark parity, and live browser UI verification checks were executed directly against the final workspace codebase.

---

## 2. Automated Test Suite Results (`pytest`)

Command executed after final edits:

```bash
PYTHONPATH=src .venv/bin/pytest tests/unit tests/integration tests/e2e -v
```

**Observed Summary:** **`13 passed in 20.86s`** (`0 failed`, `0 skipped`, `0 blocked`).

| Layer | Test Module | Test Case | Status | Verified Behaviour |
|---|---|---|---|---|
| Unit | `tests/unit/test_data_and_topology.py` | `test_dataset_inventory_has_39_scenarios` | **PASSED** | Confirms 39 DXC'10 DPI runs (`5` nominal, `34` single-fault) and manifest SHA-256 integrity. |
| Unit | `tests/unit/test_data_and_topology.py` | `test_observation_stream_timestamps_monotonic_and_no_leakage` | **PASSED** | Confirms strictly monotonic `sim_time_s` and removal of `FaultType`, `FaultMode`, `FaultLocation`, `FaultInject`, `AntagonistCommand`. |
| Unit | `tests/unit/test_data_and_topology.py` | `test_ground_truth_isolated_loader` | **PASSED** | Confirms isolated ground truth parses expected fault labels & DXC'10 Table 4 abort ground truth. |
| Unit | `tests/unit/test_data_and_topology.py` | `test_topology_and_agent_partitions_consistent` | **PASSED** | Validates 14 ADAPT-Lite components, 11 sensors, `AGENT_SCOPES` partition boundaries, and 4 `UNMODELLED_AIRCRAFT_SYSTEMS`. |
| Unit | `tests/unit/test_data_and_topology.py` | `test_category4_missing_data_mask_reproducible_and_non_destructive` | **PASSED** | Verifies fixed-seed Category 4 sensor masking leaves Category 1 files unmodified and produces deterministic masks. |
| Unit | `tests/unit/test_diagnostics.py` | `test_residual_and_cross_sensor_invariants` | **PASSED** | Verifies rolling residual activation after >2 s sustained excursion and non-violation of nominal invariants (`dV_240_242`, `R_dc485_ohm`, `inv_power_balance`). |
| Unit | `tests/unit/test_diagnostics.py` | `test_missing_evidence_not_treated_as_normal` | **PASSED** | Confirms missing cross-boundary sensors appear in `unavailable_evidence` and strictly cap `support_score < 1.0`. |
| Unit | `tests/unit/test_diagnostics.py` | `test_nominal_and_fault_baselines_on_nasa_runs` | **PASSED** | Confirms `Exp_1127_002` is `NOMINAL` (`fault_detected=False`) and demonstrates `Exp_1127_023f` (`IT267.Offset` vs `AC483`) failure under local-only scope vs isolation under cross-boundary scope. |
| Unit | `tests/unit/test_ontology_and_impairment.py` | `test_acl_payload_validation` | **PASSED** | Validates Pydantic `ACLPayload` FIPA performatives and metadata fields. |
| Unit | `tests/unit/test_ontology_and_impairment.py` | `test_impairment_drop_and_disabled_agent` | **PASSED** | Confirms deterministic seeded message drops and agent disablement in `CommunicationBusMonitor`. |
| Integration | `tests/integration/test_spade_mas.py` | `test_spade_mas_nominal_and_fault_isolation` | **PASSED** | Live PyJabber XMPP + 5 SPADE agents: verifies `NOMINAL` on `Exp_1127_002`, `IT267.Offset` disambiguation (`query-ref`, `inform`, `query-if`, `confirm`, `propose`, `accept-proposal`) on `Exp_1127_023f`, and root-cause `EY244.StuckOpen` (`disconfirm`, downstream symptom `AC483`) on `Exp_1187`. |
| Integration | `tests/integration/test_spade_mas.py` | `test_spade_mas_agent_outage_and_message_loss` | **PASSED** | Verifies explicit `DIAGNOSIS_UNRESOLVED` and `AgentState.DEGRADED` when `reporting_agent` is disabled, and `dropped` XMPP audit logs under 100% drop + masked `E265`. |
| E2E | `tests/e2e/test_api_and_reproducibility.py` | `test_api_topology_scenarios_replay_and_export` | **PASSED** | Exercises FastAPI lifespan + PyJabber startup, `/api/health` (`xmpp_ready=True`), `/api/topology` (4 unmodelled systems), `/api/scenarios` (39 scenarios with zero ground-truth leakage), replay controls (`start`, `pause`, `step`, `resume`), `BAT2` isolation on `Exp_1180`, opt-in `/api/replay/evaluate`, and JSON export. |

---

## 3. Additional Runtime & UI Verification Performed

| Verification Check | Method / Script | Observed Result |
|---|---|---|
| Raw NASA Archive Checksums & Sanity | `PYTHONPATH=src .venv/bin/python scripts/validate_data.py` | **PASSED** — Verified SHA-256 checksums, 39 runs, monotonic timestamps, 0 nominal range violations. |
| TypeScript Frontend Compilation | `cd frontend && npm run build` | **PASSED** — Native Node `stripTypeScriptTypes` produced clean `frontend/dist/app.js`. |
| Live SPADE MAS Smoke Test | `PYTHONPATH=src .venv/bin/python scripts/smoke_mas.py` | **PASSED** — Verified `Exp_1127_002` (`NOMINAL`), `Exp_1187` (`EY244.StuckOpen`), `Exp_1127_023f` (`IT267.Offset`), `Exp_1180` (`BAT2.AbruptParasiticLoad`). |
| Browser End-to-End Verification | Automated browser subagent on live `http://127.0.0.1:8000` | **PASSED** — `0` console errors, `0` failed network requests; verified `EY244.StuckOpen (1.00)`, explicit `Check Ground Truth` (`Case I (0)`), `4` `NOT MODELLED` system badges (`app_overview_ey244.png`), and complete E1–E7 `Evaluation Metrics` tables (`app_eval_dashboard.png`). |

---

## 4. Engineering Bug Fixes Discovered & Resolved During Testing

1. **Hot-Loop Residual Overhead (`src/aerodiag/diagnostics/residuals.py`):** Replaced Python stdlib `statistics.mean` / `median` / `pstdev` (which perform exact `Fraction` conversions per sample) with plain float helpers and subsampled `long_window` OLS slope (`every 25 samples`), reducing single-scenario baseline evaluation time from `~7.2 s` to `~0.86 s` while maintaining 100% classification parity.
2. **Multi-Rate Asynchronous Convergence (`src/aerodiag/agents/subsystem_agents.py`):** Early `10 Hz` source detections (`IT240`) previously triggered premature `IT240.Offset` claims before `2 Hz` load sensors (`IT267`, `IT281`, `ST516`) settled; stale `peer_evidence_features` were also cached indefinitely in Agent D. Adding `+4 s` / `+14 s` stabilization checkpoints, peer feature staleness invalidation (`> 1.0 s`), `QUERY_REF`-triggered peer re-evaluation, and Agent D `DISCONFIRM` retractions raised Cooperative MAS component isolation across all 39 NASA runs from `55.9%` to **`100.0%`**.
3. **PyJabber Thread/Event-Loop Lifecycle in Multi-Test Runs (`src/aerodiag/agents/mas_runner.py`, `pyproject.toml`, `tests/e2e/`):** PyJabber `Server.start()` calls `signal.signal(...)` (main-thread-only) and caches `asyncio.Queue` objects globally, while SPADE `Container()` caches its initial event loop. Setting session-scoped asyncio test loops, resetting `Container` and clearing PyJabber `_queues` on shutdown, and executing FastAPI E2E tests via `httpx.AsyncClient(ASGITransport(app=app))` eliminated all teardown hangs (`13 passed in 20.86s`).
