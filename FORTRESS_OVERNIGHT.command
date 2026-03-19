#!/bin/bash
# FORTRESS Overnight Launcher
# Install:
#   cp FORTRESS_OVERNIGHT.command ~/Desktop/
#   chmod +x ~/Desktop/FORTRESS_OVERNIGHT.command

resolve_root() {
  if [ -n "$FORTRESS_ROOT" ] && [ -d "$FORTRESS_ROOT" ]; then
    printf "%s\n" "$FORTRESS_ROOT"
    return 0
  fi

  SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
  if [ -f "$SCRIPT_DIR/tools/overnight_runner.py" ]; then
    printf "%s\n" "$SCRIPT_DIR"
    return 0
  fi

  for candidate in "$HOME/trap-machine/fortress" "$HOME/fortress"; do
    if [ -f "$candidate/tools/overnight_runner.py" ]; then
      printf "%s\n" "$candidate"
      return 0
    fi
  done

  return 1
}

FORTRESS_ROOT="$(resolve_root)" || {
  echo "Could not locate Fortress repo. Set FORTRESS_ROOT first."
  exit 1
}

cd "$FORTRESS_ROOT" || exit 1
if [ -f venv311fixed/bin/activate ]; then
  source venv311fixed/bin/activate
elif [ -f venv/bin/activate ]; then
  source venv/bin/activate
fi
python3.11 tools/overnight_runner.py
open reports/overnight_report.md
