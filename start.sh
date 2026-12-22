#!/usr/bin/env bash
set -euo pipefail

PORT="8765"
BUILD=0
COMMAND="start"
while (($#)); do
  case "$1" in
    start|stop|status) COMMAND="$1" ;;
    -Stop|--stop) COMMAND="stop" ;;
    -Status|--status) COMMAND="status" ;;
    -Build|--build) BUILD=1 ;;
    -Port|--port) shift; PORT="${1:?port is required}" ;;
    *) echo "Usage: $0 [start|stop|status] [-Build] [-Port PORT]" >&2; exit 2 ;;
  esac
  shift
done

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PID_FILE="${XDG_RUNTIME_DIR:-/tmp}/researchbox-${PORT}.pid"

running_pid() {
  if [[ -f "$PID_FILE" ]]; then
    local pid
    pid="$(cat "$PID_FILE" 2>/dev/null || true)"
    if [[ "$pid" =~ ^[0-9]+$ ]] && kill -0 "$pid" 2>/dev/null; then
      printf '%s' "$pid"
      return 0
    fi
    rm -f "$PID_FILE"
  fi
  return 1
}

if [[ "$COMMAND" == "status" ]]; then
  if pid="$(running_pid)"; then
    echo "ResearchBox is running at http://127.0.0.1:${PORT} (PID ${pid})"
  else
    echo "ResearchBox is not running on port ${PORT}."
  fi
  exit 0
fi

if [[ "$COMMAND" == "stop" ]]; then
  if ! pid="$(running_pid)"; then
    echo "ResearchBox is not running on port ${PORT}."
    exit 0
  fi
  echo "Stopping ResearchBox (PID ${pid})..."
  kill -TERM "$pid" 2>/dev/null || true
  for _ in {1..30}; do
    kill -0 "$pid" 2>/dev/null || break
    sleep 0.1
  done
  if kill -0 "$pid" 2>/dev/null; then
    kill -KILL "$pid" 2>/dev/null || true
  fi
  rm -f "$PID_FILE"
  echo "ResearchBox stopped."
  exit 0
fi

cd "$ROOT"
PYTHON="$ROOT/.venv/bin/python"

if pid="$(running_pid)"; then
  echo "ResearchBox is already running at http://127.0.0.1:${PORT} (PID ${pid})"
  exit 0
fi

if [[ ! -x "$PYTHON" ]]; then
  python3 -m venv .venv
  BUILD=1
fi

if [[ "$BUILD" == 1 || ! -f web/out/index.html ]]; then
  "$PYTHON" -m pip install -r requirements.txt
  (cd web && npm ci --no-fund --no-audit && npm run build)
fi

echo "ResearchBox http://127.0.0.1:${PORT}"
"$PYTHON" -m uvicorn backend.main:app --host 127.0.0.1 --port "$PORT" &
PID=$!
printf '%s\n' "$PID" > "$PID_FILE"
cleanup() {
  rm -f "$PID_FILE"
}
trap cleanup EXIT
trap 'kill -TERM "$PID" 2>/dev/null || true' INT TERM
wait "$PID"
