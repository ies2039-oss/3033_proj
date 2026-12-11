#!/bin/bash
set -euo pipefail

host=/burst-host-usr
python=/share/apps/pyenv/py3.9
exec "$host/lib64/ld-linux-x86-64.so.2" \
  --library-path "$host/lib64:$python/lib" \
  "$python/bin/python3.9" -I -B /burst-analysis/bridge.py \
  --host-usr "$host" --data-dir /burst-analysis/input --project-csv-dir /burst-analysis/project \
  --python-env /burst-analysis/venv --tool "$1"
