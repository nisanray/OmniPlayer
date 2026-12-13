#!/usr/bin/env bash
# OmniPlayer launcher for macOS/Linux: creates .venv, installs deps, runs.
set -e
cd "$(dirname "$0")"

if ! command -v python3 >/dev/null 2>&1; then
    echo "Python 3.11+ was not found. Install it, then run this script again."
    exit 1
fi

if [ ! -x ".venv/bin/python" ]; then
    echo "Creating virtual environment..."
    python3 -m venv .venv
fi

echo "Installing / updating dependencies..."
.venv/bin/python -m pip install --upgrade pip >/dev/null
.venv/bin/python -m pip install -r requirements.txt

echo "Starting OmniPlayer..."
exec .venv/bin/python -m omniplayer "$@"
