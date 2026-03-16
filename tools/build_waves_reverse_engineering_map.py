#!/usr/bin/env python3
from __future__ import annotations

from pathlib import Path
import sys


ROOT = Path("/Users/dxxb/trap-machine/fortress")
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.mix.waves_reverse_engineering import write_reverse_engineering_artifacts


def main() -> None:
    map_path, report_path = write_reverse_engineering_artifacts(ROOT)
    print(map_path)
    print(report_path)


if __name__ == "__main__":
    main()
