# Architecture Decision Records (ADRs) — AeroDiag-MAS

This document records the core architectural decisions for **AeroDiag-MAS** (Module CM3630 — Multi-Agent Systems), together with the technical rationale, rejected alternatives, and the engineering assumptions and limitations each choice introduces.

---

## ADR-01: Selection of SPADE (`spade==4.2.1`) with Embedded PyJabber XMPP Server

- **Status:** Accepted and Implemented
- **Context:** The system requires autonomous diagnostic software agents running concurrently with real asynchronous message transport (`XMPP`), explicit ACL performatives, conversation tracking, and local offline reproducibility on macOS (`Python 3.12`) without external server setup.
- **Decision:** Use **SPADE** (`spade==4.2.1` on `slixmpp==1.17.0`) paired with the embedded **`pyjabber==0.5.2`** XMPP broker (`EmbeddedXMPPContext`) running on `127.0.0.1` inside the FastAPI/runner asyncio event loop.
- **Rationale:**
  - Directly satisfies Python-native agent abstraction (`spade.agent.Agent`, `CyclicBehaviour`) paired with genuine FIPA-ACL metadata (`performative`, `conversation-id`, `ontology`, `language`) carried in XMPP stanzas.
  - Embeds a zero-config in-memory XMPP server (`database_in_memory=True`) inside the same Python process, guaranteeing local offline execution without Docker, ejabberd, or Prosody system daemons.
  - Integrates seamlessly with the scientific Python stack (`NumPy`, `NetworkX`, `FastAPI`, `Pydantic`, `pytest-asyncio`).
- **Alternatives Considered:** Custom in-memory `asyncio.Queue` actor bus (rejected as it lacks genuine XMPP protocol transport); standalone external Prosody/Openfire server (rejected due to fragile installation/service dependencies across marker machines).
- **Assumptions & Limitations:**
  - In-memory PyJabber assumes single-host loopback networking (`127.0.0.1`), which disables horizontal multi-host federation unless switched to an external XMPP domain.
  - `pyjabber`'s multiprocessing-safe startup requires launching via `.py` entrypoints rather than `<stdin>` heredocs.
  - High-volume burst traffic can exhibit asyncio scheduling sensitivity under high artificial transit delay (`delay_ms`), handled via explicit per-frame yields and 4.0–5.0 s simulation-time TTLs.

---

## ADR-02: Rejection of NetLogo as Primary Implementation Framework

- **Status:** Rejected for Primary System
- **Context:** NetLogo is widely used in undergraduate MAS teaching for spatial grid/patch simulations.
- **Decision:** Do not build AeroDiag-MAS in NetLogo; use SPADE + FastAPI + TypeScript instead.
- **Rationale:**
  - Aircraft electrical fault diagnosis is fundamentally a **discrete/continuous time-series signal-processing and graph-topology reasoning problem**, not a 2D spatial patch simulation.
  - NetLogo lacks native XMPP/FIPA-ACL messaging semantics, typed Pydantic JSON contracts, high-precision floating-point linear regression/smoothing over multi-rate telemetry (`1 Hz`, `2 Hz`, `10 Hz`), and modern HTTP/WebSocket dashboard integration.
- **Assumptions & Limitations:** Assumes markers and operators run a standard Python 3.12 virtual environment and Node/modern web browser rather than the NetLogo GUI.

---

## ADR-03: Consideration and Non-Selection of JADE

- **Status:** Rejected in Favor of SPADE
- **Context:** JADE (Java Agent DEvelopment Framework) is the canonical FIPA-compliant Java MAS platform.
- **Decision:** Document JADE as an industry/academic reference for FIPA-ACL semantics, while implementing the runtime in Python/SPADE.
- **Rationale:**
  - Integrating Java agents with Python scientific telemetry loaders, residual estimators, `NetworkX` topological reasoning, `FastAPI` WebSockets, and `Matplotlib` experiment plotting would require brittle IPC/JNI/REST bridging.
  - SPADE provides an analogous FIPA-ACL agent/behaviour abstraction natively in Python 3.12 with lower boilerplate and unified `pytest` async verification.
- **Assumptions & Limitations:** While JADE enforces OSGi/RMI container Yellow Pages (`DF`/`AMS`) out of the box, SPADE delegates peer discovery to pre-configured subsystem JIDs (`source_agent@localhost`, etc.) derived from physical electrical partitions.

---

## ADR-04: Deterministic Physical-Consistency & Residual Reasoning Over LLM-Based Reasoning

- **Status:** Accepted and Implemented
- **Context:** Modern AI prototypes often delegate anomaly explanation or hypothesis selection to cloud or local Large Language Models.
- **Decision:** Implement all detection, analytical redundancy checks, belief scoring, causal precedence, and explanations deterministically using quantitative residuals, conservation equations (`Ohm's law`, `Kirchhoff voltage continuity`, `inverter power balance`), and explicit fault-signature rules; allow zero LLM or cloud API calls.
- **Rationale:**
  - Safety-relevant aerospace diagnostics require **100% repeatability, bounded latency, formal traceability to equations/thresholds, and offline determinism** — LLMs introduce stochasticity, hallucinations, uncalibrated confidence scores, and external runtime dependencies.
  - Every hypothesis carries auditable `supporting_evidence`, `contradictory_evidence`, `unavailable_evidence`, and physical units matching `NASA DXC'10` engineering specifications.
- **Assumptions & Limitations:** Deterministic threshold and conservation models can only diagnose fault families represented in `FAULT_SIGNATURES` and `NOMINAL_INVARIANTS`; novel unmodelled physical degradation modes outside ADAPT-Lite cannot be hypothesized beyond `DIAGNOSIS_UNRESOLVED`.

---

## ADR-05: Scoping to NASA ADAPT-Lite (`DXC'10 DPI`) Over a Full Commercial Aircraft

- **Status:** Accepted and Implemented
- **Context:** Commercial aircraft (e.g., A320/A350) contain thousands of sensors across engines, hydraulics, bleed air, fuel, flight controls, and multi-generator AC/DC buses, none of which have open public labeled fault benchmarks at full scale.
- **Decision:** Bound the electrical architecture strictly to the **14 physical components and 11 sensors** of **NASA ADAPT-Lite** (`DXC'10 Diagnostic Problem I`), and visibly label unmodelled aircraft systems (`Propulsion / Engines`, `Hydraulic Systems`, `Flight Control & Avionics Bus`, `Fuel Management System`) as `NOT MODELLED` in the topology and UI.
- **Rationale:**
  - Provides complete, verifiable ground truth across 39 real hardware testbed runs (`5` nominal, `34` single-fault) without fabricating aircraft parameters or topologies.
  - Preserves unambiguous subsystem partitioning (Battery Source vs Distribution/Inverter vs AC/DC Loads) where boundary-dependent sensor vs physical ambiguities naturally occur (e.g., `IT267.Offset` vs `AC483`, `E265.Stuck` vs `INV2`, `CB262.FailedOpen` vs `INV2.FailedOff`).
- **Assumptions & Limitations:** Covers single-fault DC/AC battery-to-load topology only; multiple simultaneous faults (`E9`) and generator-bus synchronization are explicitly excluded and documented as out of scope.

---

## ADR-06: Chronological Benchmark Data Replay for Primary Evaluation

- **Status:** Accepted and Implemented
- **Context:** An educational MAS prototype cannot safely connect to physical aerospace hardware or closed closed-loop simulators with proprietary control laws.
- **Decision:** Evaluate the system using **chronological step-by-step replay** of published NASA ADAPT-Lite Category 1 physical testbed recordings (`loader.py`), strictly stripping ground-truth headers (`FaultType`, `FaultMode`, `FaultLocation`, `FaultInject`, `AntagonistCommand`) from observation streams (`ObservationFrame`), and segregating Category 4 synthetic/masked stress copies.
- **Rationale:**
  - Ensures realistic measurement noise, non-linear battery state-of-charge discharge (`24.1 V -> 21.2 V` across test days), sensor quantization (`ST516` at `2 Hz`), and mixed sampling rates (`1 Hz`, `2 Hz`, `10 Hz`).
  - Eliminates any possibility of look-ahead bias or ground-truth leakage to agents while allowing repeatable deterministic replay and browser scrubbing.
- **Assumptions & Limitations:** Agents passively observe prerecorded actuator schedules rather than issuing active probing commands (active testbed control is explicitly excluded for safety and dataset fidelity).
