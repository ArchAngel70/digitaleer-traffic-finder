#!/usr/bin/env bash

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "Installing project dependencies..."
python3 -m pip install -e '.[dev]'

echo "Applying database migrations..."
alembic upgrade head

echo "Starting Traffic Finder..."
uvicorn app.main:app --reload --reload-dir app --reload-dir alembic --reload-dir tests
