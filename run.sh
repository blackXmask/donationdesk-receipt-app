#!/usr/bin/env bash
# Start the Donation Receipt app locally.
# Usage: ./run.sh            (defaults to http://127.0.0.1:5000)
#        PORT=8080 ./run.sh
set -euo pipefail
cd "$(dirname "$0")"
export HOST="${HOST:-127.0.0.1}"
export PORT="${PORT:-5000}"
exec python3 app.py
