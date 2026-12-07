# Source Evidence Register

This register documents all authoritative engineering, multi-agent diagnosis, and framework sources investigated prior to designing and implementing **AeroDiag-MAS**. Every entry records the retrieved source details, verified engineering facts, architectural/modelling decisions grounded in those facts, and unresolved uncertainties or access constraints.

---

## 1. NASA ADAPT & DXC'10 Engineering Sources

### S1. NASA ADAPT Dataset (Dashlink Resource 143)
- **Source Title:** ADAPT Dataset — Advanced Diagnostics and Prognostics Testbed
- **Organization / Authors:** NASA Ames Research Center (Intelligent Systems Division — S. Poll, A. Patterson-Hine, et al.)
- **URL:** https://data.nasa.gov/dataset/adapt-dataset | https://c3.ndc.nasa.gov/dashlink/resources/143/ (archived snapshot retrieved via Internet Archive Wayback Machine `20210325202115` of `https://c3.nasa.gov/dashlink/resources/143/`)
- **Relevant Sections:** Resource page `dashlink_143.html` (`AdaptHTMLdiagrams.zip`, `BNandADAPTv18.pdf`, `dataset_text.zip`, `Experiment_Log.xls`) and `data.nasa.gov` CKAN API `adapt-dataset`.
- **Verified Engineering Information:**
  - ADAPT is a physical Electrical Power System (EPS) testbed at NASA Ames Research Center functionally representative of aerospace/spacecraft power generation, storage, and distribution.
  - Power storage uses sealed lead-acid 24 VDC battery modules (two 12 V batteries in series); power distribution includes electromechanical relays, circuit breakers, DC-to-AC inverters (Xantrex Prosine 1000), and AC/DC load banks.
  - Telemetry uses programmable automation controllers logging multi-rate sensor streams (voltage, current, relay position, temperature, speed, light, flow) and an Antagonist fault-injection layer.
- **Model Decisions Supported:**
  - Grounded physical scope in genuine NASA testbed telemetry rather than simulated aircraft systems.
  - Separated `AntagonistData` telemetry rows from `FaultInject` and `ExperimentControl` metadata during replay to avoid ground-truth leakage.
- **Assumptions & Uncertainties:**
  - Direct connections to `c3.nasa.gov` / `c3.ndc.nasa.gov` timed out during acquisition on 2026-12-07; verified Dashlink pages and archives were retrieved via `data.nasa.gov` CKAN API and Internet Archive Wayback Machine raw (`id_`) snapshots.

### S2. DXC'10 Industrial Track Sample Data & System Catalogs (Dashlink Resource 249)
- **Source Title:** Second International Diagnostic Competition (DXC'10) Industrial Track Sample Data & Problem Descriptions
- **Organization / Authors:** NASA Ames Research Center & PARC (T. Kurtoglu, S. Poll, O. Mengshoel, M. Daigle, I. Roychoudhury, et al.)
- **URL:** https://data.nasa.gov/dataset/dxc10-industrial-track-sample-data | https://c3.nasa.gov/dashlink/resources/249/ (Wayback `20210414111652`, `20210514174059`, `20210515045952`, `20210514030304`)
- **Relevant Artifacts Inspected:**
  - `docs/evidence/DXC10_IndustrialTrackDescription.pdf` (35 pages, SHA-256 `d8ba1e89...`)
  - `data/raw/dxc10/DXC10_ADAPTsystems.zip` (SHA-256 `7a7ecca2...`), specifically `ADAPT-Lite.xml`, `AdaptLiteSystemDXC10.htm`, `ComponentList.html`
  - `data/raw/dxc10/DXC10_DPI-SampleData.zip` (SHA-256 `2ddd1a11...`), containing `DPI-SampleData.pdf`, `DPI-SampleData.xls`, and 39 scenario sets (`Exp_1081`..`Exp_1187`) in `.txt`, `.scn`, and `.mat`.
- **Verified Engineering Information:**
  - **Diagnostic Problem I (DPI)** uses **ADAPT-Lite**, a single-string Unmanned Aircraft System (UAS) EPS mission configuration:
    - Source: `BAT2` (2x12V 100Ah sealed lead-acid battery in series, nominal ~24 VDC) with temperature sensor `TE228` (DegF, 1 Hz) and wire `WI235`.
    - Primary Breaker & Output: `CB236` (70 A commandable breaker, `EY236_OP`, position sensor `ISH236` at 10 Hz), wire `WI240` with `E240` (VDC, 10 Hz) and `IT240` (50 A DC current transmitter, 10 Hz).
    - Source-to-Load-Bank Relays: `EY244` (with `EY244_CL` and `ESH244A` 10 Hz position sensor) -> `WI242` (`E242` VDC, 10 Hz) -> `EY260` (`EY260_CL`, no direct position sensor) -> `WI261`.
    - AC Branch: `CB262` (70 A) -> `WI262` -> `INV2` (Xantrex Prosine 1000 DC-to-AC inverter; switches off <~21 VDC, on >22 VDC) -> `WI265` (`E265`, VAC, 2 Hz, nominal ~120 VAC) -> `CB266` (10 A) -> `WI267` (`IT267`, 12 A AC current transmitter, 2 Hz).
    - AC Loads (Load Bank 2): `EY272` -> `WI272` -> `AC483` (80 Ohm nominal AC resistor, no direct resistance sensor); `EY275` -> `WI275` -> `FAN416` (120 W large fan, nominal ~900 RPM, speed sensor `ST516` in RPM at 2 Hz).
    - DC Branch: `CB280` (4 A) -> `WI281` (`E281` VDC at 2 Hz, `IT281` 12 A DC current at 2 Hz) -> `EY284` -> `WI284` -> `DC485` (9.5 Ohm nominal DC resistor).
  - **Initial Operating Configuration (Table 2):** All 6 actuators (`EY236_OP` closed, `EY244_CL`, `EY260_CL`, `EY272_CL`, `EY275_CL`, `EY284_CL`) are closed and power flows to `AC483`, `FAN416`, and `DC485` (`OperationCode = D1_B2_L2`, `OperationMode = 37`).
  - **Supported Fault Types:** Abrupt Persistent (`Offset`, `Stuck`, `FailedOff`, `FailedOpen`, `StuckOpen`, `OverSpeed`, `UnderSpeed`, `AbruptParasiticLoad`, `ResistanceOffset`), Drift/Incipient (`Drift`, `ResistanceDrift`), and Abrupt Intermittent (`IntermittentOffset`, `IntermittentResistanceOffset`).
  - **DPI Abort Rules & Cost Model (Tables 4 & 6):** Loss of power to any of the three active loads, `FAN416.OverSpeed`, stuck critical sensors (`IT240`, `IT267`, `IT281`, `ST516`), or conditional parameter exceedance results in `Abort`; mis-recommending Non-abort when Abort is required incurs $C_{mission} + C_{vehicle}$.
- **Model Decisions Supported:**
  - Selected **ADAPT-Lite (DPI)** as the primary system topology and **all 39 `DPI-SampleData` runs** (5 nominal + 34 single-fault) as the verified benchmark evaluation suite.
  - Mapped the 4 diagnostic agents strictly onto the verified physical boundaries of ADAPT-Lite (`BAT2`/upstream source, distribution relays/CBs/inverter, AC/DC loads, and multi-rate sensor integrity) plus a reporting coordinator.
  - Partitioned scenarios cleanly: the 5 nominal runs establish nominal baseline statistics (median & MAD/std per sensor) without ever peeking at the 34 faulty runs.
- **Assumptions & Uncertainties:**
  - `EY260` has no dedicated position sensor (`ESH260A` is absent in ADAPT-Lite), and `CB262`, `CB266`, `CB280` lack position sensors, creating genuine physical diagnostic ambiguity between `EY260.StuckOpen` vs downstream open breakers/inverter or `EY244.StuckOpen` vs `CB236.FailedOpen` when position sensors fail — directly motivating multi-agent evidence exchange.
  - Note: in `Exp_1187_pb_ADAPT-Lite.txt` (`EY244 = StuckOpen`), the physical testbed logged `AntagonistCommand EY244_CL 0.0` at injection time `131.6 s` to force the relay open (`ESH244A` drops 1.0->0.0), while the `.scn` file omits `AntagonistCommand` and treats `EY244` as commanded closed; our replay engine uses the `.scn`/Table 2 nominal commanded state (`EY244_CL = 1`) and strips `AntagonistCommand` / `FaultInject` lines to preserve realistic blind diagnosis.

### S3. Virtual ADAPT (NASA Software Catalog ARC-18001-1)
- **Source Title:** Virtual ADAPT — MATLAB/Simulink Electrical Power System Simulation Testbed
- **Organization / Authors:** NASA Ames Research Center
- **URL:** https://software.nasa.gov/software/ARC-18001-1 | https://github.com/nasa/VirtualADAPT (cloned locally into `data/raw/VirtualADAPT`)
- **Relevant Files Inspected:** `README.md`, `MATLAB/ADAPTComponents.m`, `MATLAB/Sensors and Actuators.txt`, `MATLAB/VirtualADAPTDataStructure.m`, `MATLAB/initBatteries.m`
- **Verified Engineering Information:**
  - Models the full two-battery (`Battery1`, `Battery2`), two-inverter (`Inverter1`, `Inverter2`), dual-load-bank ADAPT architecture with 73 sensors and 24 actuators.
  - Documents exact fault injection profiles: `Nominal`, `Incipient` ($N + M \cdot T$), `Abrupt` ($(N+1)\cdot M$), `Bias` ($N + M$), and `StuckAt` ($M$).
  - Confirms component hierarchy (`PowerStorage`, `PowerDistribution`, `ACLoadBank1/2`, `DCLoadBank1/2`) and electrical equations/equivalent circuits.
- **Model Decisions Supported:**
  - Cross-verified sensor naming conventions (`E*` voltage, `IT*` current, `ESH*`/`ISH*` position, `ST*` speed, `TE*` temperature, `EY*` relays/CBs) and confirmed ADAPT-Lite is the exact single-string `BAT2` + `INV2` + `LB2` subset of ADAPT.
- **Assumptions & Uncertainties:**
  - `.mdl` binary requires MATLAB/Simulink to execute; we use the verified physical testbed recordings from `DXC10_DPI-SampleData.zip` rather than running Simulink.

### S4. Probabilistic Model-Based Diagnosis for Electrical Power Systems & Diagnosing Faults in EPS of Spacecraft and Aircraft
- **Source Title:** *Diagnosing Faults in Electrical Power Systems of Spacecraft and Aircraft* (AAAI 2008) / *Probabilistic Model-Based Diagnosis for Electrical Power Systems* (IEEE TSMC-A)
- **Organization / Authors:** O. J. Mengshoel, A. Darwiche, K. Cascio, M. Chavira, S. Poll, S. Uckun (NASA Ames & UCLA)
- **URL:** https://data.nasa.gov/dataset/diagnosing-faults-in-electrical-power-systems-of-spacecraft-and-aircraft | https://data.nasa.gov/dataset/probabilistic-model-based-diagnosis-for-electrical-power-systems
- **Relevant Artifact Inspected:** `docs/evidence/BNandADAPTv18.pdf` (7 pages, SHA-256 `674bb30c...`)
- **Verified Engineering Information:**
  - Formalizes EPS diagnosis by separating component health $H_C$, sensor health $H_S$, command inputs $E_C$, sensor readings $E_S$, and structural state nodes $S$.
  - Explicitly demonstrates why sensor faults (`E261`, `LT500`, `ESH175`) must be distinguished from physical component faults (`EY260`, `CB262`, `BAT1`, `INV1`) using redundant upstream/downstream consistency checks.
- **Model Decisions Supported:**
  - Directly motivated **Agent D (Sensor-Integrity Diagnostic Agent)** as an explicit peer agent separating measurement faults (bias/offset, drift, stuck, intermittent) from physical power-path faults via physical conservation & Ohm's-law consistency ($V_{E281} / I_{T281} \approx R_{DC485}$, $E_{240}$ vs $E_{242}$, $E_{SH244A}$ vs downstream voltage/current).
- **Assumptions & Uncertainties:**
  - The AAAI paper uses compiled Bayesian Arithmetic Circuits (centralized probabilistic model), whereas AeroDiag-MAS implements distributed, interpretable residual + qualitative consistency + causal graph reasoning across SPADE agents so every diagnostic step is inspectable without opaque CPT tuning.

### S5. A Framework for Systematic Benchmarking of Monitoring and Diagnostic Systems
- **Source Title:** *A Framework for Systematic Benchmarking of Monitoring and Diagnostic Systems* (PHM 2008)
- **Organization / Authors:** T. Kurtoglu, O. J. Mengshoel, S. Poll (NASA Ames / CMU)
- **URL:** https://data.nasa.gov/dataset/a-framework-for-systematic-benchmarking-of-monitoring-and-diagnostic-systems
- **Verified Engineering Information:**
  - Defines standardized diagnostic benchmarking metrics: false positive rate, false negative rate, detection latency (replay-time delay from $t_{inj}$), isolation accuracy, ambiguity group size, and cost-based evaluation without leaking fault injection ground truth to DAs.
- **Model Decisions Supported:**
  - Adopted strict separation between replay engine (observations only) and evaluator (ground truth access only after run completion), and separated **replay-time latency** from **wall-clock execution latency**.

### S6. DXC'09 Industrial Track Sample Data
- **Source Title:** First International Diagnostic Competition (DXC'09) Industrial Track Sample Data
- **Organization / Authors:** NASA Ames Research Center & PARC
- **URL:** https://data.nasa.gov/dataset/dxc09-industrial-track-sample-data
- **Verified Engineering Information:**
  - Precursor benchmark on ADAPT introducing the `.scn` scenario format and DXC'09 isolation/ambiguity metrics referenced as tiebreakers in DXC'10 (`DXC10_IndustrialTrackDescription.pdf`, pp. 10, 19).
- **Model Decisions Supported:**
  - Used DXC'10 (which extends DXC'09 with drift and intermittent faults and defines ADAPT-Lite DPI) as the primary benchmark dataset, while adopting DXC'09 component-isolation accuracy alongside DXC'10 decision costs.

---

## 2. Multi-Agent Aircraft Diagnosis Research (DFKI / Airbus OMAHA)

### S7–S9. DFKI & Airbus OMAHA Multi-Agent Diagnosis Publications
- **Source Titles:**
  - *Case-Based Agents within the OMAHA Project* (2014, DFKI pub `7500`) — P. Reuss, A. Hundt, K.-D. Althoff, W. Henkel, M. Pfeiffer (ICCBR Workshop on Case-Based Agents)
  - *Multi-Agent Case-Based Diagnosis in the Aircraft Domain* (2015, DFKI pub `8119`) — P. Reuss, K.-D. Althoff, A. Hundt, W. Henkel, M. Pfeiffer (CEUR-WS Vol. 1468)
  - *Case-Based Decision Support on Diagnosis and Maintenance in the Aircraft Domain* (2016, DFKI pub `9538`) — P. Reuss, K.-D. Althoff, W. Henkel (LWDA, CEUR-WS Vol. 1670)
- **URLs:**
  - https://www.dfki.de/en/web/research/projects-and-publications/publication/8119
  - https://www.dfki.de/en/web/research/projects-and-publications/publication/7500
  - https://www.dfki.de/en/web/research/projects-and-publications/publication/9538
- **Verified Engineering Information:**
  - The German Federal Ministry-funded **OMAHA** project (*Overall Management Architecture for Health Analysis*, led by Airbus with DFKI and University of Hildesheim) investigates distributed multi-agent diagnostic decision support for aircraft Maintenance Control Centers (MCC).
  - Uses the **SEASALT** (*Sharing Experience using an Agent-based System Architecture LayouT*) multi-agent architecture where specialized subsystem knowledge agents collaborate with a coordination/explanation layer rather than centralizing all subsystem knowledge in a single monolithic expert system.
- **Model Decisions Supported:**
  - Informed the subsystem-partitioned agent topology (Source, Distribution, Load, Sensor-Integrity, Reporting Coordinator) and human-in-the-loop maintenance decision-support framing (explicitly distinguishing decision support from aircraft control).
- **Assumptions & Uncertainties:**
  - Direct HTTP requests to `www.dfki.de` returned a Cloudflare anti-bot challenge and were not bypassed; publication metadata and architectural context (OMAHA/SEASALT) were verified via academic search indices (CEUR-WS / DBLP).

---

## 3. Multi-Agent Framework Documentation

### S10–S12. SPADE (Smart Python Agent Development Environment)
- **Source Title:** SPADE Documentation — Core, Agent Model, and XMPP Server
- **Organization / Authors:** J. Palanca et al. (Universitat Politècnica de València)
- **URLs:**
  - https://spadeagents.eu/docs/spade/
  - https://spadeagents.eu/docs/spade/getting-started/agent-model/
  - https://spadeagents.eu/docs/spade/getting-started/xmpp-server/
- **Verified Engineering Information:**
  - Each SPADE `Agent` authenticates with a JID (`name@localhost`) and password over an XMPP stream, runs asynchronous `asyncio` `Behaviour` classes (`CyclicBehaviour`, `OneShotBehaviour`, `PeriodicBehaviour`, `FSMBehaviour`), and routes incoming messages using `Template` matching on FIPA-ACL metadata (`performative`, `conversation-id`, `ontology`).
  - SPADE >= 4.1.0 includes a built-in embedded XMPP server (`PyJabber`) invoked via `spade.run(main(), embedded_xmpp_server=True)` or `spade.container` / `spade run`, enabling fully offline local execution on macOS with Python 3.12.
- **Model Decisions Supported:**
  - Implemented genuine autonomous `spade.agent.Agent` subclasses communicating over the local embedded XMPP server using structured FIPA-ACL JSON payloads (`INFORM`, `REQUEST`, `QUERY-IF`, `QUERY-REF`, `PROPOSE`, `ACCEPT-PROPOSAL`, `REJECT-PROPOSAL`, `CONFIRM`, `DISCONFIRM`, `FAILURE`).
- **Assumptions & Uncertainties:**
  - Exact embedded XMPP server lifecycle behaviour under FastAPI `uvicorn` event loops will be verified empirically during Gate 3 integration testing.
