# AeroDiag-MAS Benchmark Data Directory

## Provenance Categories
Following strict data-provenance separation, AeroDiag-MAS distinguishes four data categories:

1. **Category 1 — Physical Testbed Benchmark (`data/raw/dxc10/`):**
   Genuine NASA Ames Research Center **ADAPT-Lite** Electrical Power System (EPS) measurements from the **DXC'10 Industrial Track Diagnostic Problem I (DPI) Sample Data** (`DXC10_DPI-SampleData.zip`) and official system catalog (`DXC10_ADAPTsystems.zip`), plus official simulation model documentation (`data/raw/VirtualADAPT/`).
   - **Original URLs:**
     - `https://data.nasa.gov/dataset/dxc10-industrial-track-sample-data`
     - `https://c3.nasa.gov/dashlink/resources/249/`
     - `https://c3.nasa.gov/dashlink/static/media/dataset/DXC10_ADAPTsystems.zip`
     - `https://c3.nasa.gov/dashlink/static/media/dataset/DXC10_DPI-SampleData.zip`
     - `https://github.com/nasa/VirtualADAPT`
   - **Acquisition Date:** `2026-12-07` (Dashlink archives retrieved via Internet Archive Wayback Machine `id_` raw snapshots; VirtualADAPT cloned directly from NASA's official GitHub repository).
   - **Raw Integrity:** Raw `.zip` archives are preserved unmodified. SHA-256 checksums are recorded in [`DATA_MANIFEST.json`](DATA_MANIFEST.json).

2. **Category 2 — Published Simulated Benchmark:**
   `data/raw/VirtualADAPT/` contains NASA's Simulink model (`VirtualADAPT.mdl`, NOSA v1.3 license) used for cross-referencing component equations and sensor naming conventions; not executed directly due to MATLAB/Simulink runtime requirement.

3. **Category 3 — Synthetic Unit-Test Fixtures:**
   Created strictly in memory or inside `tests/` for deterministic unit testing of residual math, parser error handling, and schema validation. Never mixed with Category 1 benchmark metrics.

4. **Category 4 — Modified Benchmark Stress-Test Copies (E5 / E6):**
   Generated dynamically at experiment runtime (never overwriting `data/raw/`) by applying reproducible seeded sensor dropout (`NaN` masking) or agent communication impairment to Category 1 scenarios.

## Files in This Directory
- `README.md` — This provenance & usage guide.
- `DATA_DICTIONARY.csv` — Verified sensor identifiers, engineering units, sampling rates, physical ranges, and nominal baseline statistics across the 5 nominal runs.
- `DATA_MANIFEST.json` — Complete SHA-256 manifest, topology counts, validation checks, and per-scenario metadata for all 39 ADAPT-Lite scenarios.
- `raw/dxc10/` — Original downloaded archives (`DXC10_ADAPTsystems.zip`, `DXC10_DPI-SampleData.zip`) and extracted read-only copies.
- `raw/VirtualADAPT/` — Cloned official NASA `VirtualADAPT` repository.
