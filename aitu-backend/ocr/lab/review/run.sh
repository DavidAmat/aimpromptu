#!/usr/bin/env bash
# The review page, detached: run.sh start [--dataset [name=]folder:images ...] | stop | status | restart [...]
# With no --dataset, start serves the examples of Phase 2. Pid file and log: /mnt/ssd2/aimpromptu/ocr/runs/review/.
set -euo pipefail

BACKEND="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
RUNS=/mnt/ssd2/aimpromptu/ocr/runs/review
PID="$RUNS/server.pid"
LOG="$RUNS/server.log"
PORT="${REVIEW_PORT:-8100}"
DEFAULT=(--dataset "examples=ocr/dataset/examples:/mnt/ssd2/aimpromptu/ocr/crops/phase2-examples")

running() { [[ -f "$PID" ]] && kill -0 "$(cat "$PID")" 2>/dev/null; }

start() {
  if running; then echo "ya en marcha (pid $(cat "$PID")): http://192.168.0.112:$PORT/"; return 0; fi
  if ss -ltn "sport = :$PORT" | grep -q LISTEN; then echo "el puerto $PORT está ocupado" >&2; return 1; fi
  mkdir -p "$RUNS"
  local args=("$@")
  [[ ${#args[@]} -eq 0 ]] && args=("${DEFAULT[@]}")
  cd "$BACKEND"
  echo "--- $(date -Is) start ${args[*]}" >>"$LOG"
  CUDA_VISIBLE_DEVICES= PYTHONPATH=ocr:src OMP_NUM_THREADS=2 \
    setsid nohup taskset -c 16-31 .venv/bin/python -m lab.review "${args[@]}" --port "$PORT" \
    >>"$LOG" 2>&1 </dev/null &
  echo $! >"$PID"
  for _ in $(seq 50); do
    if curl -sf -o /dev/null "http://127.0.0.1:$PORT/"; then
      echo "en marcha (pid $(cat "$PID")): http://192.168.0.112:$PORT/"; return 0
    fi
    running || break
    sleep 0.2
  done
  echo "no arrancó; ver $LOG" >&2; tail -n 20 "$LOG" >&2; return 1
}

stop() {
  if running; then
    local pid; pid="$(cat "$PID")"
    kill -- "-$pid" 2>/dev/null || kill "$pid"
    for _ in $(seq 25); do kill -0 "$pid" 2>/dev/null || break; sleep 0.2; done
    echo "parado (pid $pid)"
  else
    echo "no estaba en marcha"
  fi
  rm -f "$PID"
}

case "${1:-}" in
  start) shift; start "$@" ;;
  stop) stop ;;
  restart) shift; stop; start "$@" ;;
  status) if running; then echo "en marcha (pid $(cat "$PID")): http://192.168.0.112:$PORT/"; else echo "parado"; exit 1; fi ;;
  *) echo "uso: $0 start [--dataset [name=]folder:images ...] | stop | status | restart [...]" >&2; exit 2 ;;
esac
