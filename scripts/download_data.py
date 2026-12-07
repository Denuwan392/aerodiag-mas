#!/usr/bin/env python3
"""
Reproducible dataset & reference acquisition script for AeroDiag-MAS.

Fetches the NASA DXC'10 ADAPT-Lite benchmark archives and supporting evidence documents
listed in `data/DATA_MANIFEST.json`, verifies SHA-256 checksums, and unpacks the read-only
Directory layout under `data/raw/dxc10/extracted/` without modifying raw archives.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = ROOT / "data" / "DATA_MANIFEST.json"

# Official NASA URLs + Internet Archive Wayback Machine raw (`id_`) snapshots verified on 2026-12-07
ARCHIVE_SOURCES: dict[str, list[str]] = {
    "data/raw/dxc10/DXC10_ADAPTsystems.zip": [
        "https://c3.nasa.gov/dashlink/static/media/dataset/DXC10_ADAPTsystems.zip",
        "https://web.archive.org/web/20210414111652id_/https://c3.nasa.gov/dashlink/static/media/dataset/DXC10_ADAPTsystems.zip",
    ],
    "data/raw/dxc10/DXC10_DPI-SampleData.zip": [
        "https://c3.nasa.gov/dashlink/static/media/dataset/DXC10_DPI-SampleData.zip",
        "https://web.archive.org/web/20210514174059id_/https://c3.nasa.gov/dashlink/static/media/dataset/DXC10_DPI-SampleData.zip",
    ],
    "docs/evidence/DXC10_IndustrialTrackDescription.pdf": [
        "https://c3.nasa.gov/dashlink/static/media/dataset/DXC10_IndustrialTrackDescription.pdf",
        "https://web.archive.org/web/20210515045952id_/https://c3.nasa.gov/dashlink/static/media/dataset/DXC10_IndustrialTrackDescription.pdf",
    ],
    "docs/evidence/BNandADAPTv18.pdf": [
        "https://c3.nasa.gov/dashlink/static/media/publication/BNandADAPTv18.pdf",
        "https://web.archive.org/web/20210514030304id_/https://c3.nasa.gov/dashlink/static/media/publication/BNandADAPTv18.pdf",
    ],
}

EXTRACTION_TARGETS = {
    "data/raw/dxc10/DXC10_ADAPTsystems.zip": ROOT / "data" / "raw" / "dxc10" / "extracted" / "systems",
    "data/raw/dxc10/DXC10_DPI-SampleData.zip": ROOT / "data" / "raw" / "dxc10" / "extracted" / "dpi_sample",
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def download_with_fallback(dest: Path, urls: list[str], expected_sha256: str) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and sha256_file(dest) == expected_sha256:
        print(f"OK (cached): {dest.relative_to(ROOT)}")
        return

    last_err: Exception | None = None
    for url in urls:
        try:
            print(f"Downloading {dest.name} from {url} ...")
            req = urllib.request.Request(url, headers={"User-Agent": "AeroDiag-MAS-DataFetcher/1.0"})
            with urllib.request.urlopen(req, timeout=45) as resp, dest.open("wb") as out:
                out.write(resp.read())
            actual = sha256_file(dest)
            if actual != expected_sha256:
                raise ValueError(f"Checksum mismatch for {dest.name}: got {actual}, expected {expected_sha256}")
            print(f"Verified SHA-256: {dest.relative_to(ROOT)}")
            return
        except Exception as exc:
            last_err = exc
            print(f"  Mirror failed ({exc}); trying next source...")
    raise RuntimeError(f"Failed to acquire {dest.relative_to(ROOT)}: {last_err}")


def extract_archives() -> None:
    for rel_zip, out_dir in EXTRACTION_TARGETS.items():
        zip_path = ROOT / rel_zip
        if not zip_path.exists():
            raise FileNotFoundError(f"Missing archive {rel_zip}")
        out_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(out_dir)
        print(f"Extracted {rel_zip} -> {out_dir.relative_to(ROOT)}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch and verify NASA ADAPT-Lite DXC'10 benchmark data.")
    parser.add_argument("--verify-only", action="store_true", help="Verify local archives against DATA_MANIFEST.json without downloading.")
    parser.add_argument("--with-virtualadapt", action="store_true", help="Also clone https://github.com/nasa/VirtualADAPT.git into data/raw/VirtualADAPT.")
    args = parser.parse_args()

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    archives = {item["file"]: item for item in manifest["archives"]}

    if args.verify_only:
        for rel_path, meta in archives.items():
            target = ROOT / rel_path
            if not target.exists():
                raise FileNotFoundError(f"Missing required file: {rel_path}")
            actual = sha256_file(target)
            if actual != meta["sha256"]:
                raise ValueError(f"SHA-256 mismatch for {rel_path}: {actual} != {meta['sha256']}")
            print(f"VERIFIED: {rel_path} ({meta['sha256'][:12]}...)")
        return

    for rel_path, meta in archives.items():
        download_with_fallback(ROOT / rel_path, ARCHIVE_SOURCES[rel_path], meta["sha256"])

    extract_archives()

    if args.with_virtualadapt:
        va_dir = ROOT / "data" / "raw" / "VirtualADAPT"
        if not va_dir.exists():
            subprocess.run(["git", "clone", "--depth", "1", "https://github.com/nasa/VirtualADAPT.git", str(va_dir)], check=True)
        else:
            print("OK (cached): data/raw/VirtualADAPT")

    print("Dataset acquisition complete. Run `PYTHONPATH=src .venv/bin/python scripts/validate_data.py` to audit.")


if __name__ == "__main__":
    main()
