#!/usr/bin/env python3
"""Validate NASA DXC'10 DPI ADAPT-Lite raw benchmark files and emit data manifest, dictionary, and report."""

from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import re
import statistics
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RAW_DXC10 = ROOT / "data" / "raw" / "dxc10"
EXTRACTED_DPI = RAW_DXC10 / "extracted" / "dpi_sample"
EXTRACTED_SYS = RAW_DXC10 / "extracted" / "systems"
EVIDENCE_DIR = ROOT / "docs" / "evidence"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_adapt_lite_xml(xml_path: Path) -> tuple[list[dict[str, Any]], list[tuple[str, str]], dict[str, dict[str, Any]]]:
    tree = ET.parse(xml_path)
    root = tree.getroot()
    ns = {"dxc": "urn:org:dx-competition:system", "xsi": "http://www.w3.org/2001/XMLSchema-instance"}

    type_catalog: dict[str, dict[str, Any]] = {}
    for ct in root.findall(".//dxc:componentTypeCatalog/dxc:componentType", ns):
        name = ct.findtext("dxc:name", default="", namespaces=ns)
        desc = ct.findtext("dxc:description", default="", namespaces=ns)
        eng_units = ct.findtext("dxc:engUnits", default="", namespaces=ns)
        sample_rate = ct.findtext("dxc:sampleRate", default="", namespaces=ns)
        rating = ct.findtext("dxc:rating", default="", namespaces=ns)
        nom_res = ct.findtext("dxc:nominalResistance", default="", namespaces=ns)
        nom_watt = ct.findtext("dxc:nominalWattage", default="", namespaces=ns)
        sv = ct.find("dxc:sensorValue", ns)
        dtype = sv.findtext("dxc:dataType", default="", namespaces=ns) if sv is not None else ""
        rmin = sv.findtext("dxc:rangeMin", default="", namespaces=ns) if sv is not None else ""
        rmax = sv.findtext("dxc:rangeMax", default="", namespaces=ns) if sv is not None else ""
        modes_refs = [m.text for m in ct.findall("dxc:modesRef", ns) if m.text]
        type_catalog[name] = {
            "description": desc,
            "eng_units": eng_units,
            "sample_rate_hz": float(sample_rate) if sample_rate else None,
            "data_type": dtype,
            "range_min": float(rmin) if rmin != "" else None,
            "range_max": float(rmax) if rmax != "" else None,
            "rating": float(rating) if rating else None,
            "nominal_resistance_ohm": float(nom_res) if nom_res else None,
            "nominal_wattage_w": float(nom_watt) if nom_watt else None,
            "modes_ref": modes_refs,
        }

    components: list[dict[str, Any]] = []
    for comp in root.findall(".//dxc:systems/dxc:system/dxc:components/dxc:component", ns):
        cname = comp.findtext("dxc:name", default="", namespaces=ns)
        ctype = comp.findtext("dxc:componentType", default="", namespaces=ns)
        cmd_el = comp.find("dxc:command", ns)
        cmd_name = cmd_el.findtext("dxc:name", default="", namespaces=ns) if cmd_el is not None else None
        components.append({"name": cname, "component_type": ctype, "command": cmd_name, **type_catalog.get(ctype, {})})

    connections: list[tuple[str, str]] = []
    for conn in root.findall(".//dxc:systems/dxc:system/dxc:connections/dxc:connection", ns):
        c1 = conn.findtext("dxc:c1", default="", namespaces=ns)
        c2 = conn.findtext("dxc:c2", default="", namespaces=ns)
        connections.append((c1, c2))

    return components, connections, type_catalog


def parse_timestamp_utc(ts_str: str) -> float:
    # Example: 2010-03-08 10:21:01.613 GMT-08:00
    m = re.match(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d+)\s+GMT([+-]\d{2}):(\d{2})$", ts_str.strip())
    if not m:
        raise ValueError(f"Unrecognized timestamp format: {ts_str}")
    dt = datetime.strptime(f"{m.group(1)} {m.group(2)}{m.group(3)}", "%Y-%m-%d %H:%M:%S.%f %z")
    return dt.timestamp()


def parse_scenario(txt_path: Path, scn_path: Path) -> dict[str, Any]:
    with txt_path.open("r", encoding="utf-8") as fh:
        ctrl_line = fh.readline().strip()
        hdr_line = fh.readline().strip()
        hdr_parts = hdr_line.split("\t")
        assert hdr_parts[0] == "SensorData" and hdr_parts[1] == "Time", f"Unexpected header in {txt_path}"
        sensors = hdr_parts[2:]

        timestamps: list[float] = []
        values: dict[str, list[float]] = {s: [] for s in sensors}
        txt_fault_events: list[str] = []
        txt_cmd_events: list[str] = []
        non_monotonic_count = 0

        for line in fh:
            if line.startswith("AntagonistData\t"):
                parts = line.rstrip("\n").split("\t")
                t = parse_timestamp_utc(parts[1])
                if timestamps and t < timestamps[-1]:
                    non_monotonic_count += 1
                timestamps.append(t)
                for idx, s in enumerate(sensors):
                    raw_v = parts[2 + idx]
                    values[s].append(float(raw_v) if raw_v != "NaN" else math.nan)
            elif line.startswith("FaultInject\t"):
                txt_fault_events.append(line.strip())
            elif line.startswith("AntagonistCommand\t"):
                txt_cmd_events.append(line.strip())

    # Parse .scn ground truth
    scn_fault = None
    scn_len_ms = None
    if scn_path.exists():
        with scn_path.open("r", encoding="utf-8") as sf:
            for line in sf:
                if line.startswith("scenarioInfo "):
                    m_len = re.search(r"scenarioLength\s*=\s*(\d+)", line)
                    if m_len:
                        scn_len_ms = int(m_len.group(1))
                elif line.startswith("faultInjection "):
                    m = re.search(
                        r"@(\d+).*fault\s*=\s*\{\s*(\w+)\s*=\s*(\w+)\s*\},\s*parameters\s*=\s*\{(.*?)\}",
                        line,
                    )
                    if m:
                        params: dict[str, float] = {}
                        for kv in m.group(4).split(","):
                            kv = kv.strip()
                            if "=" in kv:
                                k, v = kv.split("=", 1)
                                params[k.strip()] = float(v.strip().strip("'\" "))
                        scn_fault = {
                            "injection_time_ms": int(m.group(1)),
                            "injection_time_s": int(m.group(1)) / 1000.0,
                            "component": m.group(2),
                            "mode": m.group(3),
                            "parameters": params,
                        }

    dt_list = [timestamps[i] - timestamps[i - 1] for i in range(1, len(timestamps))]
    t_rel = [t - timestamps[0] for t in timestamps] if timestamps else []

    ctrl_fields: dict[str, str] = {}
    for tok in ctrl_line.split("\t")[2:]:
        if "=" in tok:
            k, v = tok.split("=", 1)
            ctrl_fields[k.strip()] = v.strip()

    return {
        "scenario_id": txt_path.stem,
        "txt_file": str(txt_path.relative_to(ROOT)),
        "scn_file": str(scn_path.relative_to(ROOT)) if scn_path.exists() else None,
        "txt_sha256": sha256_file(txt_path),
        "scn_sha256": sha256_file(scn_path) if scn_path.exists() else None,
        "category": "physical_testbed_benchmark",
        "operation_code": ctrl_fields.get("OperationCode"),
        "operation_mode": ctrl_fields.get("OperationMode"),
        "n_samples": len(timestamps),
        "duration_s": round(t_rel[-1], 3) if t_rel else 0.0,
        "scenario_length_ms": scn_len_ms,
        "mean_dt_s": round(statistics.mean(dt_list), 5) if dt_list else None,
        "min_dt_s": round(min(dt_list), 5) if dt_list else None,
        "max_dt_s": round(max(dt_list), 5) if dt_list else None,
        "non_monotonic_timestamps": non_monotonic_count,
        "sensors": sensors,
        "is_nominal": scn_fault is None,
        "ground_truth": scn_fault,
        "inline_fault_rows_stripped_count": len(txt_fault_events),
        "inline_cmd_rows_count": len(txt_cmd_events),
        "values": values,
    }


def main() -> None:
    xml_path = EXTRACTED_SYS / "ADAPT-Lite.xml"
    components, connections, _ = parse_adapt_lite_xml(xml_path)
    comp_map = {c["name"]: c for c in components}

    txt_files = sorted(EXTRACTED_DPI.glob("*.txt"))
    parsed = [parse_scenario(p, p.with_suffix(".scn")) for p in txt_files]

    # Compute sensor statistics across the 5 nominal scenarios only
    sensor_names = parsed[0]["sensors"]
    nominal_runs = [s for s in parsed if s["is_nominal"]]
    faulty_runs = [s for s in parsed if not s["is_nominal"]]

    nom_stats: dict[str, dict[str, Any]] = {}
    out_of_range_violations = 0
    for sname in sensor_names:
        all_vals: list[float] = []
        per_run_non_nan = []
        for run in nominal_runs:
            vals = [v for v in run["values"][sname] if not math.isnan(v)]
            per_run_non_nan.append(len(vals))
            all_vals.extend(vals)
        cmeta = comp_map.get(sname, {})
        rmin, rmax = cmeta.get("range_min"), cmeta.get("range_max")
        if rmin is not None and rmax is not None:
            for v in all_vals:
                if v < rmin or v > rmax:
                    out_of_range_violations += 1
        med = statistics.median(all_vals)
        mad = statistics.median([abs(v - med) for v in all_vals])
        nom_stats[sname] = {
            "count": len(all_vals),
            "mean": round(statistics.mean(all_vals), 6),
            "std": round(statistics.stdev(all_vals), 6),
            "median": round(med, 6),
            "mad": round(mad, 6),
            "min": round(min(all_vals), 6),
            "max": round(max(all_vals), 6),
            "per_run_samples": per_run_non_nan,
        }

    # Check data dictionary
    dict_path = ROOT / "data" / "DATA_DICTIONARY.csv"
    with dict_path.open("w", newline="", encoding="utf-8") as cf:
        writer = csv.writer(cf)
        writer.writerow([
            "identifier", "kind", "component_type", "description", "engineering_units",
            "sample_rate_hz", "data_type", "range_min", "range_max", "nominal_mean", "nominal_std", "nominal_median"
        ])
        for sname in sensor_names:
            c = comp_map.get(sname, {})
            st = nom_stats[sname]
            writer.writerow([
                sname, "sensor", c.get("component_type", ""), c.get("description", ""),
                c.get("eng_units", "") or ("bool" if c.get("data_type") == "bool" else ""),
                c.get("sample_rate_hz", ""), c.get("data_type", ""),
                c.get("range_min", ""), c.get("range_max", ""),
                st["mean"], st["std"], st["median"],
            ])
        for c in components:
            if c["name"] not in sensor_names and c.get("component_type") != "Wire":
                writer.writerow([
                    c["name"], "component", c.get("component_type", ""), c.get("description", ""),
                    "", "", "", c.get("rating", ""), "", "", "", ""
                ])

    # Build manifest (strip raw values before saving JSON)
    archives = []
    for p in sorted(list(RAW_DXC10.glob("*.zip")) + list(EVIDENCE_DIR.glob("*.pdf"))):
        archives.append({
            "file": str(p.relative_to(ROOT)),
            "size_bytes": p.stat().st_size,
            "sha256": sha256_file(p),
        })

    manifest_scenarios = []
    for s in parsed:
        s_copy = {k: v for k, v in s.items() if k != "values"}
        manifest_scenarios.append(s_copy)

    manifest = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "provenance": {
            "primary_source": "NASA DXC'10 Industrial Track Diagnostic Problem I (ADAPT-Lite)",
            "original_urls": [
                "https://data.nasa.gov/dataset/dxc10-industrial-track-sample-data",
                "https://c3.nasa.gov/dashlink/resources/249/",
                "https://c3.nasa.gov/dashlink/static/media/dataset/DXC10_ADAPTsystems.zip",
                "https://c3.nasa.gov/dashlink/static/media/dataset/DXC10_DPI-SampleData.zip",
                "https://c3.nasa.gov/dashlink/static/media/dataset/DXC10_IndustrialTrackDescription.pdf",
                "https://github.com/nasa/VirtualADAPT",
            ],
            "retrieval_method": "Internet Archive Wayback Machine raw (id_) snapshots of NASA Dashlink (2021-04/2021-05) + official NASA GitHub VirtualADAPT",
            "retrieval_date": "2026-12-07",
            "data_category": "1 - Physical testbed measurements (NASA Ames ADAPT-Lite)",
            "license_note": "NASA Open Source / Public Domain research benchmark dataset; see VirtualADAPT/License.pdf (NOSA v1.3).",
        },
        "archives": archives,
        "topology_summary": {
            "system_name": "ADAPT-Lite",
            "total_components": len(components),
            "total_connections": len(connections),
            "sensor_channels": len(sensor_names),
        },
        "nominal_baseline_stats": nom_stats,
        "scenario_counts": {
            "total": len(parsed),
            "nominal": len(nominal_runs),
            "single_fault": len(faulty_runs),
        },
        "validation_checks": {
            "all_timestamps_monotonic": all(s["non_monotonic_timestamps"] == 0 for s in parsed),
            "nominal_range_violations": out_of_range_violations,
            "all_scenarios_have_11_sensors": all(len(s["sensors"]) == 11 for s in parsed),
        },
        "scenarios": manifest_scenarios,
    }

    manifest_path = ROOT / "data" / "DATA_MANIFEST.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    # Summary print
    print(f"Validated {len(parsed)} scenarios ({len(nominal_runs)} nominal, {len(faulty_runs)} faulty)")
    print(f"Monotonic timestamps: {manifest['validation_checks']['all_timestamps_monotonic']}")
    print(f"Nominal range violations: {out_of_range_violations}")
    print(f"Wrote {manifest_path.relative_to(ROOT)} and {dict_path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
