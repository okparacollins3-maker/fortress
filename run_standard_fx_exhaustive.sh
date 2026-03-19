#!/bin/zsh
set -euo pipefail

resolve_root() {
  if [[ -n "${FORTRESS_ROOT:-}" && -d "${FORTRESS_ROOT}" ]]; then
    printf '%s\n' "${FORTRESS_ROOT}"
    return 0
  fi

  SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
  if [[ -f "$SCRIPT_DIR/waves_stress_runner.py" ]]; then
    printf '%s\n' "$SCRIPT_DIR"
    return 0
  fi

  for candidate in "$HOME/trap-machine/fortress" "$HOME/fortress"; do
    if [[ -f "$candidate/waves_stress_runner.py" ]]; then
      printf '%s\n' "$candidate"
      return 0
    fi
  done

  return 1
}

ROOT="$(resolve_root)" || {
  echo "Could not locate Fortress repo. Set FORTRESS_ROOT first."
  exit 1
}
cd "$ROOT"

LIST_FILE="runtime/waves/standard_fx_passed_225.json"
PROGRESS_FILE="runtime/waves/standard_fx_exhaustive.progress.jsonl"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
LOG_FILE="runtime/waves/standard_fx_exhaustive_${STAMP}.log"

CMD=(
  python3.11
  waves_stress_runner.py
  --skip-static
  --auto-open
  --max-auto-open-attempts 9999
  --allow-window-fallback
  --plugin-list-file "$LIST_FILE"
  --progress-jsonl "$PROGRESS_FILE"
  --resume-completed-from "$PROGRESS_FILE"
)

echo "log=$LOG_FILE"
echo "progress=$PROGRESS_FILE"
printf 'cmd='
printf '%q ' "${CMD[@]}"
printf '\n'

"${CMD[@]}" "$@" 2>&1 | tee "$LOG_FILE"
