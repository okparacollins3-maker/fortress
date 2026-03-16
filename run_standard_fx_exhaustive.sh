#!/bin/zsh
set -euo pipefail

ROOT="/Users/dxxb/trap-machine/fortress"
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
