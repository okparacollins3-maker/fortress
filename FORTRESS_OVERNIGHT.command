#!/bin/bash
# FORTRESS Overnight Launcher
# Install:
#   cp FORTRESS_OVERNIGHT.command ~/Desktop/
#   chmod +x ~/Desktop/FORTRESS_OVERNIGHT.command

cd /Users/dxxb/trap-machine/fortress || exit 1
if [ -f venv311fixed/bin/activate ]; then
  source venv311fixed/bin/activate
elif [ -f venv/bin/activate ]; then
  source venv/bin/activate
fi
python3.11 tools/overnight_runner.py
open reports/overnight_report.md
