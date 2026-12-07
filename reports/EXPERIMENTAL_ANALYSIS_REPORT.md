# Experimental Evaluation & Analysis Report — AeroDiag-MAS

## 1. Experimental Protocol & Dataset Provenance

All primary benchmark experiments (`E1`–`E4`, `E8`) evaluate genuine **Category 1 physical testbed recordings** from the **NASA DXC'10 ADAPT-Lite (`Diagnostic Problem I`)** dataset (`39` chronological runs: `5` nominal runs at varying battery states of charge and `34` single-fault runs spanning sensors, switches/relays, circuit breakers, inverter, battery cabinet, AC load, DC load, and cooling fan).

Stress tests (`E5`–`E7`) evaluate reproducible **Category 4 controlled perturbations** applied strictly at runtime over a stratified 12-scenario subset (`STRATIFIED_12`: `2` nominal + `10` single-fault runs covering power source, distribution, loads, and boundary-ambiguous sensor faults). Multi-fault scenarios (`E9`) were not evaluated because NASA DXC'10 DPI contains single-fault scenarios exclusively (`Table 1` of `DXC10_IndustrialTrackDescription.pdf`).

Ground-truth labels (`FaultType`, `FaultMode`, `FaultLocation`, `FaultInject`, `AntagonistCommand`) were stripped prior to inference across all strategies (`independent_local`, `centralized`, `cooperative_mas`).

---

## 2. E1–E4: Architecture Comparison Across All 39 NASA ADAPT-Lite Runs

| Strategy | Fault Det. Rate | Nominal FPR | Exact Component Isolation | Exact Fault Mode ID | Mean Detection Delay (s) | Mean Isolation Delay (s) | Mean XMPP Messages | Mean Wall Time (ms) | Total DXC'10 Cost |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Independent Local (Baseline 1)** | `100.0%` (`34/34`) | `0.0%` (`0/5`) | `79.4%` (`27/34`) | `76.5%` (`26/34`) | `12.123 s` | `17.164 s` | `0.0` | `903.1 ms` | `220.0` |
| **Centralized Model-Based (Baseline 2)** | `100.0%` (`34/34`) | `0.0%` (`0/5`) | **`100.0%` (`34/34`)** | **`97.1%` (`33/34`)** | `12.123 s` | `14.299 s` | `0.0` | `862.7 ms` | `140.0` |
| **Cooperative SPADE MAS (AeroDiag)** | `100.0%` (`34/34`) | `0.0%` (`0/5`) | **`100.0%` (`34/34`)** | **`97.1%` (`33/34`)** | `12.123 s` | `14.299 s` | `309.1` | `1678.4 ms` | `140.0` |

![Architecture Comparison](file:///Users/denuwanwijesinghe/Documents/BSc.%20Artficial%20Intellligence/L3S1/CM3630%20-%20MAS/AeroDiag/figures/fig_architecture_comparison.png)

### Key Scientific Findings (`E1`–`E4`)

1. **Zero Nominal False Alarms (`E1`):** Every strategy maintained **`0/5` (`0.0%` FPR)** across all five nominal runs (`Exp_1127_002`, `014`, `020`, `029`, `041`), validating per-scenario 15 s healthy baseline normalization across battery discharge voltages (`24.1 V -> 21.2 V`).
2. **Cooperative Disambiguation Closes the Decentralized Gap (`E2`–`E4`):** Independent local agents without inter-agent communication achieved only **`79.4%` (`27/34`)** component isolation, misdiagnosing **all 7 cross-boundary ambiguity scenarios** summarized below (`E3`). Cooperative evidence exchange over SPADE XMPP matched the **centralized upper bound (`100.0%` component isolation, `97.1%` exact mode ID)** without sharing raw centralized telemetry streams at ingestion.
3. **Mode Identification Error Analysis (`33/34 = 97.1%`):** Only one run (`Exp_1127_008f_pb_ADAPT-Lite`, true fault `E242.Drift`) had a mode mismatch (`E242.Offset`). Because the drift rate crossed threshold `94.77 s` after injection with shallow post-onset slope, the faulted component (`E242`) was still isolated accurately (`Case I`, cost `0.0`) while the mode label defaulted to `Offset`.
4. **DXC'10 Cost Analysis:** Both Centralized and Cooperative MAS eliminated every Case III diagnostic penalty (`total_dxc10_cost = 140.0` vs `220.0` for Independent Local), consisting exclusively of 14 `Case II (10.0)` abort-threshold border cases (`Conditional` vs `Abort`/`None`) rather than component misclassifications.

---

## 3. E3: Focused Cross-Boundary Disambiguation Cases

| Scenario ID | Ground Truth | Independent Local Prediction | Cooperative MAS (SPADE XMPP) | XMPP Messages | Mechanism Behind MAS Resolution |
|---|---|---|---|---:|---|
| `Exp_1127_011f` | `E265.Stuck` | `INV2.FailedOff` (Wrong) | **`E265.Stuck`** (Correct) | `76` | Agent B queries Agent C; `IT267` & `ST516` remain nominal -> `E265` stuck confirmed. |
| `Exp_1127_023f` | `IT267.Offset` | `AC483.ResistanceOffset` (Wrong) | **`IT267.Offset`** (Correct) | `154` | Agent C + D check `IT240` & `E265`; source current unchanged -> `CONFIRM IT267`. |
| `Exp_1127_026f` | `IT267.Drift` | `AC483.ResistanceDrift` (Wrong) | **`IT267.Drift`** (Correct) | `156` | `IT240` fails to track AC power conservation `inv_power_balance`. |
| `Exp_1127_029f` | `IT267.IntermittentOffset` | `AC483.Intermittent...` (Wrong) | **`IT267.IntermittentOffset`** (Correct) | `326` | Intermittent bursts on `IT267` absent from `IT240`. |
| `Exp_1127_032f` | `IT281.Offset` | `DC485.ResistanceOffset` (Wrong) | **`IT281.Offset`** (Correct) | `102` | Agent C + D verify `IT240` does not track `IT281` offset. |
| `Exp_1127_035f` | `IT281.IntermittentOffset` | `DC485.Intermittent...` (Wrong) | **`IT281.IntermittentOffset`** (Correct) | `739` | Cross-boundary check disconfirms `DC485`. |
| `Exp_1174` | `CB262.FailedOpen` | `E240.Offset` (Wrong) | **`CB262.FailedOpen`** (Correct) | `403` | Agent A & B correlate `-13 A` `IT240` drop + AC loss + healthy `DC485`. |
| `Exp_1179` | `INV2.FailedOff` | `INV2.FailedOff` (Correct) | **`INV2.FailedOff`** (Correct) | `274` | `E265 -> 0 VAC` corroborated with nominal `E242` and healthy `DC485`. |

![Per-Component Isolation Gain](file:///Users/denuwanwijesinghe/Documents/BSc.%20Artficial%20Intellligence/L3S1/CM3630%20-%20MAS/AeroDiag/figures/fig_per_component_isolation.png)

---

## 4. E5–E7: Controlled Stress Tests & Cooperation Ablations

Executed across `264` controlled runs over `STRATIFIED_12` (`2` nominal + `10` faulty):

| Exp | Stress / Ablation Condition | Total Runs | Fault Det. Rate | FPR | Component Acc | Mode Acc | Unresolved Rate | Ambiguous Rate | Mean Msgs | Mean Wall Time (ms) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `E5` | Nominal baseline (`0%` masking) | `12` | `100.0%` | `0.0%` | `100.0%` | `100.0%` | `0.0%` | `0.0%` | `187.6` | `1589.7` |
| `E5` | Missing `E265` (AC voltage masked) | `12` | `90.0%` | `0.0%` | `90.0%` | `90.0%` | `0.0%` | `0.0%` | `180.8` | `1555.5` |
| `E5` | Missing `IT240` (Source current masked) | `12` | `100.0%` | `0.0%` | `80.0%` | `80.0%` | `0.0%` | `16.7%` | `166.6` | `1369.8` |
| `E5` | Random `25%` sensor dropout (`3` seeds) | `36` | `100.0%` | `100.0%` | `90.0%` | `80.0%` | `16.7%` | `25.0%` | `240.0` | `1311.6` |
| `E5` | Random `50%` sensor dropout (`3` seeds) | `36` | `100.0%` | `83.3%` | `90.0%` | `80.0%` | `13.9%` | `22.2%` | `245.7` | `993.8` |
| `E6` | XMPP message drop `10%` (`3` seeds) | `36` | `100.0%` | `0.0%` | `96.7%` | `96.7%` | `0.0%` | `0.0%` | `170.3` | `6492.9` |
| `E6` | XMPP message drop `30%` (`3` seeds) | `36` | `100.0%` | `0.0%` | `100.0%` | `96.7%` | `0.0%` | `0.0%` | `141.8` | `7495.9` |
| `E6` | XMPP message drop `60%` (`3` seeds) | `36` | `76.7%` | `0.0%` | `76.7%` | `73.3%` | `0.0%` | `0.0%` | `105.3` | `7649.0` |
| `E6` | XMPP transit delay `25 ms` | `12` | `100.0%` | `0.0%` | `100.0%` | `100.0%` | `0.0%` | `0.0%` | `186.8` | `4129.7` |
| `E6` | Agent B (`distribution_agent`) unavailable | `12` | `90.0%` | `0.0%` | `70.0%` | `70.0%` | `0.0%` | `8.3%` | `113.6` | `5750.9` |
| `E7` | Ablation: Disable Agent D (`Sensor Integrity`) | `12` | `100.0%` | `0.0%` | `100.0%` | `100.0%` | `0.0%` | `0.0%` | `107.3` | `7294.7` |
| `E7` | Ablation: Disable cross-agent boundary queries | `12` | `100.0%` | `0.0%` | **`60.0%`** | **`60.0%`** | `0.0%` | `33.3%` | `19.5` | `1384.8` |

![Stress Tests & Ablations](file:///Users/denuwanwijesinghe/Documents/BSc.%20Artficial%20Intellligence/L3S1/CM3630%20-%20MAS/AeroDiag/figures/fig_stress_tests_e5_e6_e7.png)

### Key Insights (`E5`–`E7`)

- **Critical Sensors (`E5`):** Masking `IT240` drops isolation from `100.0%` to `80.0%` and raises ambiguity (`16.7%`) because Agents C and D lose the upstream source-current conservation reference needed to separate `IT267`/`IT281` sensor offsets from `AC483`/`DC485` load faults. Under `25%`/`50%` random frame dropouts, the system refuses false certainty (`16.7%`/`13.9%` `DIAGNOSIS_UNRESOLVED`), while persistent dropout artifacts in nominal runs also induce false alarms (`FPR 83.3–100%`)—a concrete limitation of sustained missing-sample handling documented for future Kalman/imputation upgrades.
- **Communication Resilience & Threshold (`E6`):** Multi-checkpoint stabilization retries (`+4 s`, `+14 s`, `20 s`) absorb `10%–30%` XMPP packet loss (`96.7%–100.0%` accuracy) and `25 ms` transit latency (`100.0%`), whereas severe `60%` packet drop degrades accuracy to `76.7%` and Agent B failure degrades isolation to `70.0%`.
- **Cooperation Ablation (`E7`):** Disabling cross-agent `QUERY_REF` exchange slashes component isolation by **40 percentage points** (`100.0% -> 60.0%`) and elevates ambiguity (`33.3%`), proving mathematically that **inter-agent boundary evidence exchange is causally responsible for diagnostic gain**. Interestingly, disabling Agent D alone leaves `STRATIFIED_12` at `100.0%` while cutting message load (`187.6 -> 107.3`), because subsystem agents still run analytical redundancy locally once peers supply boundary evidence via `QUERY_REF`/`INFORM`.

---

## 5. E8: Communication & Execution Overhead

![Latency & Message Volume](file:///Users/denuwanwijesinghe/Documents/BSc.%20Artficial%20Intellligence/L3S1/CM3630%20-%20MAS/AeroDiag/figures/fig_latency_and_messages.png)

- **Event-Driven Restraint:** Nominal runs emit **`0` XMPP messages** (pure silent `MONITORING` across all 5 nominal scenarios), while single-fault runs average `~360` messages (`mean = 309.13` across all 39 runs, `593.2 KB` JSON payload average) triggered solely upon residual onset, kind transition, and stabilization checkpoints.
- **Replay vs Wall-Clock Latency:** Mean detection delay across the 34 faulty scenarios is `12.123 s` (dominated by gradual/late ramp onset in drift scenarios such as `Exp_1139` `98.99 s` and `Exp_1127_008f` `94.77 s`, whereas abrupt faults trigger within `1.6–2.7 s`), and wall-clock execution averages `1.68 s` per 240-second run (`~140x` faster than real time over embedded XMPP).
