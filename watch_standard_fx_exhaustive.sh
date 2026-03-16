#!/bin/zsh
set -euo pipefail

ROOT="/Users/dxxb/trap-machine/fortress"
LOG_DIR="$ROOT/runtime/waves"
WATCH_LOG="$LOG_DIR/standard_fx_watchdog.log"
RUNNER_PATTERN="waves_stress_runner.py --skip-static --auto-open"

mkdir -p "$LOG_DIR"

timestamp() {
  date -u +"%Y-%m-%dT%H:%M:%SZ"
}

log() {
  printf '[%s] %s\n' "$(timestamp)" "$*" | tee -a "$WATCH_LOG"
}

session_locked() {
  python3.11 - <<'PY'
import Quartz
info = Quartz.CGSessionCopyCurrentDictionary() or {}
print("1" if bool(info.get("CGSSessionScreenIsLocked")) else "0")
PY
}

runner_pid() {
  pgrep -f "$RUNNER_PATTERN" | head -1 || true
}

ensure_caffeinate() {
  local pid
  pid="$(pgrep -f 'caffeinate -dimsu' | head -1 || true)"
  if [[ -n "$pid" ]]; then
    return
  fi
  nohup caffeinate -dimsu >/tmp/fortress_caffeinate.log 2>&1 &
  disown || true
  sleep 1
  pid="$(pgrep -f 'caffeinate -dimsu' | head -1 || true)"
  if [[ -n "$pid" ]]; then
    log "started caffeinate pid=$pid"
  else
    log "warning: failed to confirm caffeinate startup"
  fi
}

cd "$ROOT"
ensure_caffeinate
log "watchdog started"

while true; do
  pid="$(runner_pid)"
  if [[ -n "$pid" ]]; then
    sleep 20
    continue
  fi

  if [[ "$(session_locked)" == "1" ]]; then
    log "session locked; waiting"
    sleep 20
    continue
  fi

  log "session unlocked; launching exhaustive runner"
  nohup ./run_standard_fx_exhaustive.sh >>"$WATCH_LOG" 2>&1 &
  disown || true
  sleep 5
done
