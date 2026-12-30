#!/bin/sh
set -eu
cd "$(dirname "$0")"
for python in .venv/bin/python "$HOME/autocount-api/.venv/bin/python" python3; do
    if "$python" -c 'import fastapi, uvicorn' 2>/dev/null; then
        exec "$python" -B preview.py
    fi
done
echo "Install FastAPI and Uvicorn in a Python virtual environment first." >&2
exit 1
