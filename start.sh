#!/usr/bin/env bash
set -euo pipefail

PORT="8765"
BUILD=0
while (($#)); do
  case "$1" in
    -Build|--build) BUILD=1 ;;
    -Port|--port) shift; PORT="${1:?port is required}" ;;
    *) echo "Usage: $0 [-Build] [-Port PORT]" >&2; exit 2 ;;
  esac
  shift
done

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"
PYTHON="$ROOT/.venv/bin/python"

if [[ ! -x "$PYTHON" ]]; then
  python3 -m venv .venv
  BUILD=1
fi

if [[ "$BUILD" == 1 || ! -f web/out/index.html ]]; then
  "$PYTHON" -m pip install -r requirements.txt
  (cd web && npm ci --no-fund --no-audit && npm run build)
fi

echo "ResearchBox http://127.0.0.1:${PORT}"
exec "$PYTHON" -m uvicorn backend.main:app --host 127.0.0.1 --port "$PORT"
