# Data Validation Report — NASA DXC'10 ADAPT-Lite Benchmark

**Generated:** 2026-12-07  
**Validation Script:** [`scripts/validate_data.py`](../../scripts/validate_data.py)  
**Manifest:** [`data/DATA_MANIFEST.json`](../../data/DATA_MANIFEST.json)  
**Data Dictionary:** [`data/DATA_DICTIONARY.csv`](../../data/DATA_DICTIONARY.csv)

---

## 1. Archive & Provenance Verification

| Artifact | Size (bytes) | SHA-256 | Source |
|---|---:|---|---|
| `data/raw/dxc10/DXC10_ADAPTsystems.zip` | 812,672 | `7a7ecca2acbd9e9a1cadaebecd43f82ec711ae6601643bc6159b7f852b46eed8` | NASA Dashlink 249 (Wayback `20210514174059id_`) |
| `data/raw/dxc10/DXC10_DPI-SampleData.zip` | 2,767,222 | `2ddd1a11cbbc65ea7f591de2e93cdbd6828a727116f1181ebd3be75fc53cc03b` | NASA Dashlink 249 (Wayback `20210514030304id_`) |
| `docs/evidence/DXC10_IndustrialTrackDescription.pdf` | 660,170 | `d8ba1e89996dcf42d82a8f31b9d64eb9c8322b5ebe47da3b037a757430e97f02` | NASA Dashlink 249 (Wayback `20210515045952id_`) |
| `docs/evidence/BNandADAPTv18.pdf` | 744,723 | `674bb30c47f641c0e9e6e8eb322f1fedfccd5ece9cfdb85cdc5b88e650341d1a` | NASA Dashlink 143 (Wayback `20210322012037id_`) |

---

## 2. Structural & Schema Validation

- **System Topology (`ADAPT-Lite.xml`):** 36 components (including wires, relays, breakers, battery, inverter, loads, sensors) and 35 topological connections verified against `DXC10_IndustrialTrackDescription.pdf` Figure 4.
- **Scenario Coverage:** **39** real ADAPT-Lite runs (`Exp_1081` through `Exp_1187`):
  - **5 Nominal runs:** `Exp_1127_002`, `Exp_1127_014`, `Exp_1127_020`, `Exp_1127_029`, `Exp_1127_041` (2,400 samples each at ~10 Hz, 240.0 s duration).
  - **34 Single-fault runs:** Covering battery parasitic load (`BAT2`), relay stuck open (`EY244`), circuit breaker failed open (`CB262`), inverter failed off (`INV2`), AC/DC resistive load faults (`AC483`, `DC485`), fan load faults (`FAN416` OverSpeed, UnderSpeed, FailedOff), and sensor faults (`E240`, `E242`, `E265`, `E281`, `IT240`, `IT267`, `IT281`, `ST516`).
- **Timestamp Integrity:** All 39 runs have strictly monotonically increasing timestamps (`all_timestamps_monotonic = true`, 0 violations). Mean sampling interval $\Delta t \approx 0.100\text{ s}$ (10 Hz base frame).
- **Multi-Rate Channel Cadence:** Confirmed against Table 3 of `DXC10_IndustrialTrackDescription.pdf`:
  - **10 Hz** (2,400 samples/run): `E240`, `E242`, `ESH244A`, `ISH236`, `IT240`
  - **2 Hz** (480 samples/run; `NaN` on intermediate 10 Hz ticks): `E265`, `E281`, `IT267`, `IT281`, `ST516`
  - **1 Hz** (240 samples/run; `NaN` on intermediate ticks): `TE228`

---

## 3. Nominal Baseline Statistics (Computed Exclusively from the 5 Nominal Runs)

| Sensor | Units | Rate (Hz) | Nominal Samples ($n$) | Mean | Std | Median | MAD | Range `[Min, Max]` | XML Allowed Range |
|---|---|---:|---:|---:|---:|---:|---:|---|---|
| `E240` | VDC | 10 | 12,000 | 22.958 | 0.941 | 23.224 | 0.601 | `[21.099, 24.161]` | `[0, 60]` |
| `E242` | VDC | 10 | 12,000 | 22.887 | 0.940 | 23.150 | 0.586 | `[21.025, 24.088]` | `[0, 60]` |
| `E265` | VAC | 2 | 2,400 | 120.431 | 0.028 | 120.439 | 0.000 | `[120.366, 120.513]` | `[0, 150]` |
| `E281` | VDC | 2 | 2,400 | 22.403 | 0.940 | 22.682 | 0.602 | `[20.513, 23.648]` | `[0, 60]` |
| `IT240` | Amps | 10 | 12,000 | 17.362 | 0.519 | 17.210 | 0.297 | `[16.694, 18.399]` | `[0, 50]` |
| `IT267` | Amps | 2 | 2,400 | 2.356 | 0.011 | 2.355 | 0.008 | `[2.327, 2.394]` | `[0, 12.5]` |
| `IT281` | Amps | 2 | 2,400 | 2.311 | 0.095 | 2.339 | 0.059 | `[2.097, 3.137]` | `[0, 12.5]` |
| `TE228` | DegF | 1 | 1,200 | 74.659 | 0.338 | 74.629 | 0.115 | `[74.110, 75.321]` | `[-320, 500]` |
| `ST516` | RPM | 2 | 2,400 | 893.050 | 19.745 | 900.000 | 0.000 | `[840.000, 960.000]` | `[0, 600000]` |
| `ESH244A` | bool | 10 | 12,000 | 1.000 | 0.000 | 1.000 | 0.000 | `[1.0, 1.0]` | `{0, 1}` |
| `ISH236` | bool | 10 | 12,000 | 1.000 | 0.000 | 1.000 | 0.000 | `[1.0, 1.0]` | `{0, 1}` |

**Nominal Range Violations:** `0`.

---

## 4. Critical Anti-Leakage Findings & Mitigations

Inspection of the raw `.txt` and `.scn` files revealed two potential data-leakage vectors that our replay parser explicitly neutralizes:
1. **Header & Inline Fault Annotations in `.txt`:**
   - Scenarios `Exp_1174` through `Exp_1187` include `FaultType`, `FaultMode`, and `FaultLocation` on line 1 (`ExperimentControl`).
   - All 34 faulty `.txt` files contain an inline `FaultInject\t...` marker row at the exact fault injection instant.
   - `Exp_1187` (`EY244 = StuckOpen`) also contains an `AntagonistCommand\t...\tEY244_CL\t0.0` row used by the physical testbed to open the relay.
2. **Mitigation Enforced by Design:**
   - The replay parser (`aerodiag.environment.loader`) reads **only** `AntagonistData` rows and strips all `FaultType`/`FaultMode`/`FaultLocation`, `FaultInject`, and `AntagonistCommand` lines before constructing the observation stream.
   - Ground-truth records from `.scn` `faultInjection` are loaded exclusively by the isolated `aerodiag.evaluation` module after inference concludes.
   - Notice also that `Exp_1127` nominal DC bus voltages drift gently downward during discharge (`~24.0 V -> ~21.1 V` over 240 s), while `Exp_1081`/`Exp_1139`–`Exp_1187` start near `23.4–24.1 V` (`BAT2` state of charge differs across test days). Therefore, **pairwise cross-sensor consistency residuals** (e.g., `E240 - E242`, `E242 - E281`, `V/I` Ohm's-law estimates `R_dc = E281 / IT281`, `I_inv_est` power balance) and **initial-window local baselines** ($t \in [0, 15\text{ s}]$ per scenario, or cross-run nominal bounds) must be used carefully so normal battery discharge over 240 s is never misclassified as a fault!
