from __future__ import annotations

from pathlib import Path

from src.logic.waves_catalog import catalog_summary, scan_waves_plugins, write_catalog_json


def main() -> None:
    catalog = scan_waves_plugins()
    summary = catalog_summary(catalog)
    output = write_catalog_json(
        catalog,
        Path("runtime") / "waves" / "waves_catalog.json",
    )
    print("Waves Catalog")
    for key, value in summary.items():
        print(f"- {key}: {value}")
    print(f"- output: {output.resolve()}")


if __name__ == "__main__":
    main()

