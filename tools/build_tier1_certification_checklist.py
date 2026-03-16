#!/usr/bin/env python3
from __future__ import annotations

import json
from pathlib import Path


ROOT = Path("/Users/dxxb/trap-machine/fortress")
EXPLICIT_PATH = ROOT / "data" / "waves_explicit_theory_map.json"
DOSSIERS_PATH = ROOT / "data" / "waves_manual_validated_dossiers.json"
CHECKLIST_PATH = ROOT / "reports" / "WAVES_DEEP_RESEARCH_CHECKLIST.json"
TRUSTED_PATH = ROOT / "data" / "waves_manual_brain_trusted.json"
STATUS_PATH = ROOT / "runtime" / "waves" / "waves_all_plugins_status.json"
PARAMS_PATH = ROOT / "data" / "waves_parameters.json"
CONTROL_PATH = ROOT / "data" / "waves_control_map.json"
LIVE_PROGRESS_PATH = ROOT / "runtime" / "waves" / "standard_fx_exhaustive.progress.jsonl"

JSON_OUTPUT = ROOT / "reports" / "TIER1_CERTIFICATION_CHECKLIST.json"
MD_OUTPUT = ROOT / "reports" / "TIER1_CERTIFICATION_CHECKLIST.md"
HTML_OUTPUT = ROOT / "reports" / "TIER1_CERTIFICATION_CHECKLIST.html"


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _symbol(value: bool) -> str:
    return "✓" if value else "·"


def _book_anchor_present(authoritative_sources: list[str], dossier: dict | None) -> bool:
    if dossier:
        sources = dossier.get("research_sources", [])
        return any("handbook" in str(item).lower() or "mixing" in str(item).lower() for item in sources)
    return any(
        not any(token in source.lower() for token in ["waves", "user guide", "manual", "logic pro", "sound on sound", "universal audio"])
        for source in authoritative_sources
    )


def _book_anchor_exact(authoritative_sources: list[str], dossier: dict | None) -> bool:
    sources = list(authoritative_sources)
    if dossier:
        sources.extend(str(item) for item in dossier.get("research_sources", []))
    return any(("page" in source.lower() or "pages" in source.lower()) for source in sources)


def _load_live_progress() -> dict[str, dict]:
    results: dict[str, dict] = {}
    if not LIVE_PROGRESS_PATH.exists():
        return results
    with LIVE_PROGRESS_PATH.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            payload = json.loads(line)
            plugin = payload.get("plugin")
            if plugin:
                results[plugin] = payload
    return results


def _live_flags(progress_entry: dict | None) -> tuple[bool, bool]:
    if not progress_entry:
        return False, False
    seen = True
    if progress_entry.get("status") != "complete":
        return seen, False
    if "plugin_control_failures" in progress_entry:
        return seen, int(progress_entry.get("plugin_control_failures", 0)) == 0
    return seen, int(progress_entry.get("control_failures", 0)) == 0


def build_rows() -> list[dict]:
    explicit = _load_json(EXPLICIT_PATH)
    dossiers = _load_json(DOSSIERS_PATH)
    checklist = _load_json(CHECKLIST_PATH)
    trusted = _load_json(TRUSTED_PATH)
    status = _load_json(STATUS_PATH)
    params = _load_json(PARAMS_PATH)
    control = _load_json(CONTROL_PATH)
    live_progress = _load_live_progress()

    tier1_names = [row["plugin"] for row in checklist["plugins"] if row["priority_tier"] == "tier_1_critical"]
    explicit_rows = {row["plugin"]: row for row in explicit["plugins"]}
    dossier_rows = {row["plugin"]: row for row in dossiers.get("plugins", [])}
    checklist_rows = {row["plugin"]: row for row in checklist["plugins"]}
    trusted_rows = {row["plugin"]: row for row in trusted["plugins"]}
    status_rows = {row["plugin"]: row for row in status["plugins"]}
    param_rows = params["plugins"]
    control_rows = control

    rows: list[dict] = []
    for plugin in tier1_names:
        explicit_row = explicit_rows[plugin]
        dossier_row = dossier_rows.get(plugin)
        checklist_row = checklist_rows[plugin]
        trusted_row = trusted_rows.get(plugin)
        status_row = status_rows.get(plugin, {})
        param_row = param_rows.get(plugin, {})
        control_row = control_rows.get(plugin, {})
        live_row = live_progress.get(plugin)
        live_seen, live_passed = _live_flags(live_row)

        research_ready = (
            checklist_row["manual_reviewed"]
            and checklist_row["gibson_3d_reviewed"]
            and checklist_row["owsinski_cross_checked"]
            and checklist_row["minimum_sources_met"]
        )
        row = {
            "plugin": plugin,
            "host_kind": checklist_row["host_kind"],
            "source": checklist_row["source"],
            "research_ready": research_ready,
            "book_anchor_present": _book_anchor_present(explicit_row.get("authoritative_sources", []), dossier_row),
            "book_anchor_exact": _book_anchor_exact(explicit_row.get("authoritative_sources", []), dossier_row),
            "manual_trusted": trusted_row is not None,
            "installed": status_row.get("installed") is True,
            "inventory_controllable": status_row.get("controllable") is True,
            "parameter_scan_success": param_row.get("scan_status") == "success",
            "control_map_match": (
                param_row.get("param_count") == control_row.get("total_params")
                if param_row and control_row
                else False
            ),
            "live_sweep_seen": live_seen,
            "live_sweep_passed_conservative": live_passed,
            "ear_verified": checklist_row["ear_verified"],
            "complete": checklist_row["complete"],
            "trusted_source_status": trusted_row.get("source_status") if trusted_row else None,
            "live_progress_status": live_row.get("status") if live_row else None,
            "live_progress_failures": (
                live_row.get("plugin_control_failures", live_row.get("control_failures")) if live_row else None
            ),
        }
        rows.append(row)
    rows.sort(key=lambda item: item["plugin"].lower())
    return rows


def build_summary(rows: list[dict]) -> dict:
    checks = [
        "research_ready",
        "book_anchor_present",
        "book_anchor_exact",
        "manual_trusted",
        "installed",
        "inventory_controllable",
        "parameter_scan_success",
        "control_map_match",
        "live_sweep_seen",
        "live_sweep_passed_conservative",
        "ear_verified",
        "complete",
    ]
    return {
        "total_plugins": len(rows),
        "check_totals": {check: sum(1 for row in rows if row[check]) for check in checks},
        "trust_gap_plugins": [row["plugin"] for row in rows if not row["manual_trusted"]],
        "live_gap_plugins": [row["plugin"] for row in rows if not row["live_sweep_passed_conservative"]],
        "ear_gap_plugins": [row["plugin"] for row in rows if not row["ear_verified"]],
    }


def render_markdown(rows: list[dict], summary: dict) -> str:
    lines = [
        "# Tier-1 Certification Checklist",
        "",
        "This checklist tracks whether Tier-1 plugins are research-ready, book-anchored, trusted, controllable, live-sweep validated, ear-verified, and complete.",
        "",
        "## Summary",
        "",
        f"- Total plugins: `{summary['total_plugins']}`",
        f"- Research ready: `{summary['check_totals']['research_ready']}/{summary['total_plugins']}`",
        f"- Book anchor present: `{summary['check_totals']['book_anchor_present']}/{summary['total_plugins']}`",
        f"- Book anchor exact: `{summary['check_totals']['book_anchor_exact']}/{summary['total_plugins']}`",
        f"- Manual trusted: `{summary['check_totals']['manual_trusted']}/{summary['total_plugins']}`",
        f"- Installed: `{summary['check_totals']['installed']}/{summary['total_plugins']}`",
        f"- Inventory controllable: `{summary['check_totals']['inventory_controllable']}/{summary['total_plugins']}`",
        f"- Parameter scan success: `{summary['check_totals']['parameter_scan_success']}/{summary['total_plugins']}`",
        f"- Control map match: `{summary['check_totals']['control_map_match']}/{summary['total_plugins']}`",
        f"- Live sweep seen: `{summary['check_totals']['live_sweep_seen']}/{summary['total_plugins']}`",
        f"- Live sweep passed (conservative): `{summary['check_totals']['live_sweep_passed_conservative']}/{summary['total_plugins']}`",
        f"- Ear verified: `{summary['check_totals']['ear_verified']}/{summary['total_plugins']}`",
        f"- Complete: `{summary['check_totals']['complete']}/{summary['total_plugins']}`",
        "",
        "## Meanings",
        "",
        "- `research_ready`: manual + Gibson + Owsinski + source-count gates are satisfied.",
        "- `book_anchor_present`: the plugin entry includes a real book anchor, even if it is contextual.",
        "- `book_anchor_exact`: the plugin entry includes exact page-based book citation material.",
        "- `manual_trusted`: the plugin is present in the trusted-manual autonomy dataset.",
        "- `inventory_controllable`: the runtime inventory exposes a controllable component and parameter path.",
        "- `live_sweep_passed_conservative`: the historical live sweep shows a complete pass with no plugin-level failures under a conservative read of the artifact.",
        "- `ear_verified`: the plugin has been heard in Logic and matched against the theory.",
        "- `complete`: all required gates are closed, including ear verification.",
        "",
        "## Checklist",
        "",
        "| Plugin | Source | Research | Book | Book Exact | Trusted | Installed | Controllable | Param Scan | Control Match | Live Seen | Live Pass | Ear | Complete |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        lines.append(
            "| {plugin} | {source} | {research_ready} | {book_anchor_present} | {book_anchor_exact} | {manual_trusted} | {installed} | {inventory_controllable} | {parameter_scan_success} | {control_map_match} | {live_sweep_seen} | {live_sweep_passed_conservative} | {ear_verified} | {complete} |".format(
                plugin=row["plugin"],
                source=row["source"],
                research_ready=_symbol(row["research_ready"]),
                book_anchor_present=_symbol(row["book_anchor_present"]),
                book_anchor_exact=_symbol(row["book_anchor_exact"]),
                manual_trusted=_symbol(row["manual_trusted"]),
                installed=_symbol(row["installed"]),
                inventory_controllable=_symbol(row["inventory_controllable"]),
                parameter_scan_success=_symbol(row["parameter_scan_success"]),
                control_map_match=_symbol(row["control_map_match"]),
                live_sweep_seen=_symbol(row["live_sweep_seen"]),
                live_sweep_passed_conservative=_symbol(row["live_sweep_passed_conservative"]),
                ear_verified=_symbol(row["ear_verified"]),
                complete=_symbol(row["complete"]),
            )
        )

    lines.extend(
        [
            "",
            "## Gaps",
            "",
            "Trust gap plugins:",
            "",
        ]
    )
    lines.extend([f"- `{name}`" for name in summary["trust_gap_plugins"]])
    lines.extend(
        [
            "",
            "Live-sweep gap plugins:",
            "",
        ]
    )
    lines.extend([f"- `{name}`" for name in summary["live_gap_plugins"]])
    lines.extend(
        [
            "",
            "Ear-verification gap plugins:",
            "",
        ]
    )
    lines.extend([f"- `{name}`" for name in summary["ear_gap_plugins"]])
    lines.append("")
    return "\n".join(lines)


def render_html(rows: list[dict], summary: dict) -> str:
    body = "\n".join(
        f"""
        <tr>
          <td>{row['plugin']}</td>
          <td>{row['source']}</td>
          <td class="{'yes' if row['research_ready'] else 'no'}">{_symbol(row['research_ready'])}</td>
          <td class="{'yes' if row['book_anchor_present'] else 'no'}">{_symbol(row['book_anchor_present'])}</td>
          <td class="{'yes' if row['book_anchor_exact'] else 'no'}">{_symbol(row['book_anchor_exact'])}</td>
          <td class="{'yes' if row['manual_trusted'] else 'no'}">{_symbol(row['manual_trusted'])}</td>
          <td class="{'yes' if row['installed'] else 'no'}">{_symbol(row['installed'])}</td>
          <td class="{'yes' if row['inventory_controllable'] else 'no'}">{_symbol(row['inventory_controllable'])}</td>
          <td class="{'yes' if row['parameter_scan_success'] else 'no'}">{_symbol(row['parameter_scan_success'])}</td>
          <td class="{'yes' if row['control_map_match'] else 'no'}">{_symbol(row['control_map_match'])}</td>
          <td class="{'yes' if row['live_sweep_seen'] else 'no'}">{_symbol(row['live_sweep_seen'])}</td>
          <td class="{'yes' if row['live_sweep_passed_conservative'] else 'no'}">{_symbol(row['live_sweep_passed_conservative'])}</td>
          <td class="{'yes' if row['ear_verified'] else 'no'}">{_symbol(row['ear_verified'])}</td>
          <td class="{'yes' if row['complete'] else 'no'}">{_symbol(row['complete'])}</td>
        </tr>
        """.strip()
        for row in rows
    )
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Tier-1 Certification Checklist</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, sans-serif; margin: 24px; background: #111; color: #eee; }}
    h1, h2 {{ color: #fff; }}
    .summary {{ display: grid; grid-template-columns: repeat(4, minmax(140px, 1fr)); gap: 12px; margin-bottom: 24px; }}
    .card {{ background: #1c1c1c; border: 1px solid #333; border-radius: 8px; padding: 12px; }}
    table {{ width: 100%; border-collapse: collapse; margin: 12px 0 28px; font-size: 13px; }}
    th, td {{ border-bottom: 1px solid #2e2e2e; padding: 8px 10px; text-align: left; }}
    th {{ position: sticky; top: 0; background: #1b1b1b; }}
    .yes {{ color: #7CFC8A; font-weight: 700; }}
    .no {{ color: #FF8B8B; font-weight: 700; }}
    code {{ background: #222; padding: 2px 6px; border-radius: 4px; }}
  </style>
</head>
<body>
  <h1>Tier-1 Certification Checklist</h1>
  <p>Research, books, trust, controllability, live sweep, and truth-loop status for the Tier-1 plugin set.</p>
  <div class="summary">
    <div class="card"><strong>Total</strong><br>{summary['total_plugins']}</div>
    <div class="card"><strong>Research Ready</strong><br>{summary['check_totals']['research_ready']}/{summary['total_plugins']}</div>
    <div class="card"><strong>Book Anchor</strong><br>{summary['check_totals']['book_anchor_present']}/{summary['total_plugins']}</div>
    <div class="card"><strong>Book Exact</strong><br>{summary['check_totals']['book_anchor_exact']}/{summary['total_plugins']}</div>
    <div class="card"><strong>Manual Trusted</strong><br>{summary['check_totals']['manual_trusted']}/{summary['total_plugins']}</div>
    <div class="card"><strong>Controllable</strong><br>{summary['check_totals']['inventory_controllable']}/{summary['total_plugins']}</div>
    <div class="card"><strong>Live Pass</strong><br>{summary['check_totals']['live_sweep_passed_conservative']}/{summary['total_plugins']}</div>
    <div class="card"><strong>Ear Verified</strong><br>{summary['check_totals']['ear_verified']}/{summary['total_plugins']}</div>
  </div>
  <table>
    <thead>
      <tr>
        <th>Plugin</th>
        <th>Source</th>
        <th>Research</th>
        <th>Book</th>
        <th>Book Exact</th>
        <th>Trusted</th>
        <th>Installed</th>
        <th>Controllable</th>
        <th>Param Scan</th>
        <th>Control Match</th>
        <th>Live Seen</th>
        <th>Live Pass</th>
        <th>Ear</th>
        <th>Complete</th>
      </tr>
    </thead>
    <tbody>
      {body}
    </tbody>
  </table>
</body>
</html>
"""


def main() -> None:
    rows = build_rows()
    summary = build_summary(rows)
    JSON_OUTPUT.write_text(json.dumps({"summary": summary, "plugins": rows}, indent=2), encoding="utf-8")
    MD_OUTPUT.write_text(render_markdown(rows, summary), encoding="utf-8")
    HTML_OUTPUT.write_text(render_html(rows, summary), encoding="utf-8")
    print(JSON_OUTPUT)
    print(MD_OUTPUT)
    print(HTML_OUTPUT)


if __name__ == "__main__":
    main()
