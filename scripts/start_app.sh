#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
(cd frontend && npm run build >/dev/null 2>&1)
PYTHONPATH=src exec .venv/bin/uvicorn aerodiag.api.server:app --host "${AERODIAG_HOST:-127.0.0.1}" --port "${AERODIAG_PORT:-8000}"
