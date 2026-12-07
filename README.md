# AeroDiag-MAS

**A Cooperative Multi-Agent System for Fault Detection and Isolation in Aerospace Electrical Power Systems using NASA ADAPT-Lite Benchmarks**

> **Module:** CM3630 — Multi-Agent Systems  
> **Scope & Safety Notice:** Offline educational maintenance decision-support prototype bounded strictly to the documented **NASA ADAPT-Lite (`DXC'10 Diagnostic Problem I`)** testbed architecture. Unmodelled aircraft systems (`Propulsion / Engines`, `Hydraulic Systems`, `Flight Control & Avionics Bus`, `Fuel Management System`) are explicitly displayed as `NOT MODELLED`. This software never connects to, controls, or issues instructions for any physical aircraft or live hardware.

---

## 1. Key Capabilities

- **True Cooperative MAS over SPADE + Embedded PyJabber XMPP (`src/aerodiag/agents/`)**:
  - **Agent A (`source_agent`)**: Power Source (`BAT2`, `CB236`; sensors `TE228`, `ISH236`, `E240`, `IT240`).
  - **Agent B (`distribution_agent`)**: Power Distribution (`EY244`, `EY260`, `CB262`, `INV2`, `CB266`, `CB280`, `EY272`, `EY275`, `EY284`; sensors `ESH244A`, `E242`, `E265`, `E281`).
  - **Agent C (`load_agent`)**: Electrical Loads (`AC483`, `FAN416`, `DC485`; sensors `IT267`, `IT281`, `ST516`).
  - **Agent D (`sensor_agent`)**: Sensor Integrity & Analytical Redundancy verifier (no raw sensor polling; validates cross-boundary invariants).
  - **Agent E (`reporting_agent`)**: Coordinator that reconciles `PROPOSE` candidates, suppresses downstream symptoms, tracks diagnostic ambiguity/uncertainty, and issues `ACCEPT_PROPOSAL` / `REJECT_PROPOSAL`.
- **Genuine NASA ADAPT-Lite Replay (`39` DXC'10 DPI runs: `5` nominal, `34` single-fault)** with strict anti-leakage (`FaultType`, `FaultMode`, `FaultLocation`, `FaultInject`, `AntagonistCommand` stripped from observation streams).
- **Comparative Evaluation & Stress Testing (`E1`–`E8`)**: Independent Local Baseline vs Centralized Model-Based Baseline vs Cooperative SPADE MAS under sensor masking (`E5`), XMPP drop/delay/agent unavailability (`E6`), and cooperation ablation (`E7`).
- **Interactive Dark Aerospace Dashboard**: FastAPI + WebSocket backend (`src/aerodiag/api/server.py`) with a compiled TypeScript frontend (`frontend/`) featuring live ADAPT-Lite EPS topology, telemetry charts, FIPA-ACL XMPP traffic log, explicit `NOT MODELLED` aircraft systems, opt-in ground-truth audit, and Category 4 impairment controls.

---

## 2. Environment & Installation (macOS / Linux, Python 3.12+)

All runtime Python dependencies are pinned in `pyproject.toml`:
`spade==4.2.1`, `pyjabber==0.5.2`, `slixmpp==1.17.0`, `fastapi==0.165.2`, `uvicorn==0.55.0`, `websockets==17.4`, `pydantic==2.14.4`, `numpy==2.5.5`, `networkx==3.7`, `matplotlib==3.11.2`, `httpx==0.29.0`, `pytest==9.2.0`, `pytest-asyncio==1.5.0`.

```bash
# 1. Create and populate virtual environment
python3.12 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -e ".[dev]"   # or install pinned packages from pyproject.toml

# 2. Build the TypeScript frontend (uses Node v25+ native stripTypeScriptTypes; zero external JS deps)
cd frontend && npm run build && cd ..

# 3. Acquire & verify NASA ADAPT-Lite DXC'10 benchmark data (excluded from git; verified by SHA-256)
PYTHONPATH=src .venv/bin/python scripts/download_data.py
```

> Note: Raw NASA Dashlink benchmark archives (`data/raw/`) and third-party publications (`docs/evidence/`) are excluded from version control to respect third-party redistribution terms and repository size; `scripts/download_data.py` restores and verifies the exact archives listed in [`data/DATA_MANIFEST.json`](data/DATA_MANIFEST.json).

---

## 3. Running the System

### Launch Interactive Web Dashboard + Embedded XMPP Server

```bash
./scripts/start_app.sh
```

Then open **`http://127.0.0.1:8000`** in a browser. The script builds `frontend/dist/app.js`, starts `uvicorn aerodiag.api.server:app`, boots the embedded PyJabber XMPP broker on `127.0.0.1:5222`, and registers all 5 SPADE diagnostic agents.

### Replay & Validate Data Integrity

```bash
PYTHONPATH=src .venv/bin/python scripts/validate_data.py
PYTHONPATH=src .venv/bin/python scripts/smoke_mas.py
```

### Execute Full Benchmark Suite (`E1`–`E8`)

```bash
PYTHONPATH=src .venv/bin/python -u scripts/run_experiments.py
```

Generates `results/experiment_summary.json`, `results/per_scenario_e1_e4.csv`, `results/stress_tests_e5_e7.csv`, sample XMPP ACL traces (`results/xmpp_log_*.json`), and evaluation charts in `figures/`.

### Run Automated Test Suite (`pytest`)

```bash
# Unit tests (no XMPP sockets required)
PYTHONPATH=src .venv/bin/pytest tests/unit -v

# Live SPADE XMPP integration & FastAPI E2E tests (requires localhost socket binding)
PYTHONPATH=src .venv/bin/pytest tests/integration tests/e2e -v
```

---

## 4. Repository Structure

```text
AeroDiag/
├── data/                         # Preserved NASA DXC'10 & VirtualADAPT raw data, manifest, dictionary
├── docs/
│   ├── SOURCE_EVIDENCE_REGISTER.md
│   ├── DATA_VALIDATION_REPORT.md
│   ├── VIVA_PREPARATION.md
│   ├── architecture/SYSTEM_AND_AGENT_ARCHITECTURE.md
│   └── decisions/ADR_SUMMARY.md
├── figures/                      # Generated scientific plots, architecture diagrams, UI screenshots
├── frontend/                     # TypeScript browser dashboard + build.mjs + dist/
├── reports/                      # Testing, Experimental Analysis, and Final Reports (.md, .docx, .pdf)
├── results/                      # Benchmark CSV/JSON outputs and XMPP interaction logs
├── scripts/                      # Data validation, experiment runner, diagram generator, startup script
├── src/aerodiag/
│   ├── agents/                   # SPADE base & subsystem diagnostic agents (A-E) + XMPP runner
│   ├── api/                      # FastAPI REST + WebSocket backend
│   ├── diagnostics/              # Residuals, invariants, fault signatures, centralized & local baselines
│   ├── environment/              # Category-segregated NASA DXC'10 replay & masking loader
│   ├── evaluation/               # DXC'10 cost scoring & aggregate evaluation metrics
│   ├── messaging/                # CommunicationBusMonitor & Category 4 impairment hooks
│   └── models/                   # ADAPT-Lite topology, sensor specs, FIPA-ACL Pydantic schemas
└── tests/                        # Unit, SPADE XMPP integration, and FastAPI E2E tests
```

---

## 5. Key Documentation

- [Source Evidence Register](docs/SOURCE_EVIDENCE_REGISTER.md)
- [Data Validation Report](docs/DATA_VALIDATION_REPORT.md) & [Data README](data/README.md)
- [Architecture Decision Records](docs/decisions/ADR_SUMMARY.md)
- [System & Agent Architecture](docs/architecture/SYSTEM_AND_AGENT_ARCHITECTURE.md)
- [Experimental Analysis Report](reports/EXPERIMENTAL_ANALYSIS_REPORT.md)
- [Testing Report](reports/TESTING_REPORT.md)
- [Final Technical Report](reports/AERODIAG_FINAL_REPORT.md) (`AERODIAG_FINAL_REPORT.docx` / `.pdf`)
- [Viva Preparation Guide](docs/VIVA_PREPARATION.md)
