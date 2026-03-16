from __future__ import annotations

import argparse
import json

from logic_insert_robust import LogicInsertLoader


def _print(payload: dict[str, object]) -> None:
    print(json.dumps(payload, indent=2, sort_keys=True))


def main() -> None:
    parser = argparse.ArgumentParser(description="Create or reuse a software instrument host and load a Waves instrument.")
    parser.add_argument("plugin_name", help="Instrument plugin name, for example CODEX or Bass Fingers")
    parser.add_argument(
        "--track-index",
        type=int,
        default=None,
        help="Existing visible mixer strip index to reuse. If omitted, a new software instrument track is created.",
    )
    parser.add_argument("--probe", action="store_true", help="Only verify that the plugin is visible in the AU Instruments menu")
    parser.add_argument("--no-open", action="store_true", help="Do not request the instrument window after load")
    args = parser.parse_args()

    loader = LogicInsertLoader(open_window_after_load=not args.no_open)
    host: dict[str, object] | None = None
    track_index = args.track_index
    if track_index is None:
        host = loader.create_software_instrument_track()
        track = host.get("track", {})
        if not isinstance(track, dict) or "track_index" not in track:
            raise SystemExit("instrument_host_creation_failed")
        track_index = int(track["track_index"])

    if args.probe:
        result = loader.probe_plugin_visibility(
            args.plugin_name,
            track_index=track_index,
            slot_kind="instrument",
            root_menu_label="AU Instruments",
        )
        _print({"host": host, "probe": result, "track_index": track_index})
        raise SystemExit(0 if result.get("success") else 1)

    result = loader.load_plugin(
        args.plugin_name,
        track_index=track_index,
        slot_kind="instrument",
    )
    _print({"host": host, "result": result, "track_index": track_index})
    raise SystemExit(0 if result.get("success") else 1)


if __name__ == "__main__":
    main()
