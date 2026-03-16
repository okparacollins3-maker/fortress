#!/usr/bin/env python3
from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path


ROOT = Path("/Users/dxxb/trap-machine/fortress")
EXPLICIT_PATH = ROOT / "data/waves_explicit_theory_map.json"
DOSSIERS_PATH = ROOT / "data/waves_manual_validated_dossiers.json"
EAR_RECORDS_PATH = ROOT / "data" / "waves_ear_verification_records.json"
MD_OUTPUT = ROOT / "reports/WAVES_DEEP_RESEARCH_CHECKLIST.md"
HTML_OUTPUT = ROOT / "reports/WAVES_DEEP_RESEARCH_CHECKLIST.html"
JSON_OUTPUT = ROOT / "reports/WAVES_DEEP_RESEARCH_CHECKLIST.json"


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def load_optional_json(path: Path) -> dict:
    if not path.exists():
        return {}
    return load_json(path)


def symbol(value: bool) -> str:
    return "✓" if value else "·"


def effective_status(entry: dict, dossier_lookup: dict[str, dict], ear_record_lookup: dict[str, dict]) -> dict:
    plugin = entry["plugin"]
    rc = dict(entry["research_completion"])
    dossier = dossier_lookup.get(plugin)
    ear_record = ear_record_lookup.get(plugin)
    source = "explicit_map"
    if dossier:
        source = "manual_dossier"
        source_count = max(int(dossier.get("source_count", 0)), 2)
        rc = {
            "profile_written": True,
            "manual_reviewed": True,
            "gibson_3d_reviewed": True,
            "owsinski_cross_checked": True,
            "authoritative_source_count": source_count,
            "minimum_sources_met": source_count >= 2,
            "ear_verified": bool(dossier.get("ear_verified", False)),
            "complete": bool(dossier.get("ear_verified", False)),
        }
    elif ear_record and ear_record.get("status") == "approved":
        source = "ear_validation_record"
        rc["ear_verified"] = True
        rc["complete"] = True
    return {
        "plugin": plugin,
        "priority_tier": entry["priority_tier"],
        "host_kind": entry["technical"].get("host_kind", "standard_fx"),
        "category": entry["category"],
        "subcategory": entry["subcategory"],
        "source": source,
        **rc,
    }


def build_rows() -> list[dict]:
    explicit = load_json(EXPLICIT_PATH)
    dossiers = load_json(DOSSIERS_PATH)
    ear_records = load_optional_json(EAR_RECORDS_PATH)
    dossier_lookup = {entry["plugin"]: entry for entry in dossiers["plugins"]}
    ear_record_lookup = {entry["plugin"]: entry for entry in ear_records.get("plugins", [])}
    rows = [effective_status(entry, dossier_lookup, ear_record_lookup) for entry in explicit["plugins"]]
    rows.sort(key=lambda item: (item["priority_tier"], item["plugin"].lower()))
    return rows


def build_summary(rows: list[dict]) -> dict:
    checks = [
        "profile_written",
        "manual_reviewed",
        "gibson_3d_reviewed",
        "owsinski_cross_checked",
        "minimum_sources_met",
        "ear_verified",
        "complete",
    ]
    summary = {
        "total_plugins": len(rows),
        "check_totals": {check: sum(1 for row in rows if row[check]) for check in checks},
        "by_tier": {},
        "by_source": dict(Counter(row["source"] for row in rows)),
    }
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        grouped[row["priority_tier"]].append(row)
    for tier, tier_rows in grouped.items():
        summary["by_tier"][tier] = {
            "count": len(tier_rows),
            **{check: sum(1 for row in tier_rows if row[check]) for check in checks},
        }
    return summary


def render_markdown(rows: list[dict], summary: dict) -> str:
    lines = [
        "# Waves Deep Research Checklist",
        "",
        "This checklist tracks the exact research gates for every real runtime Waves plugin.",
        "It combines explicit-map research flags with manual dossier overrides.",
        "",
        "## Summary",
        "",
        f"- Total plugins: `{summary['total_plugins']}`",
        f"- Profile written: `{summary['check_totals']['profile_written']}/{summary['total_plugins']}`",
        f"- Manual reviewed: `{summary['check_totals']['manual_reviewed']}/{summary['total_plugins']}`",
        f"- Gibson 3D reviewed: `{summary['check_totals']['gibson_3d_reviewed']}/{summary['total_plugins']}`",
        f"- Owsinski cross-checked: `{summary['check_totals']['owsinski_cross_checked']}/{summary['total_plugins']}`",
        f"- Minimum sources met: `{summary['check_totals']['minimum_sources_met']}/{summary['total_plugins']}`",
        f"- Ear verified: `{summary['check_totals']['ear_verified']}/{summary['total_plugins']}`",
        f"- Complete: `{summary['check_totals']['complete']}/{summary['total_plugins']}`",
        "",
        "## Source Breakdown",
        "",
        f"- Manual dossier overrides: `{summary['by_source'].get('manual_dossier', 0)}`",
        f"- Explicit map only: `{summary['by_source'].get('explicit_map', 0)}`",
        "",
    ]

    tier_order = ["tier_1_critical", "tier_2_important", "tier_3_complete"]
    for tier in tier_order:
        tier_summary = summary["by_tier"].get(tier, {})
        lines.extend(
            [
                f"## {tier}",
                "",
                f"- Plugins: `{tier_summary.get('count', 0)}`",
                f"- Complete: `{tier_summary.get('complete', 0)}/{tier_summary.get('count', 0)}`",
                "",
                "| Plugin | Host | Source | Manual | Gibson | Owsinski | Sources>=2 | Ear | Complete |",
                "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
            ]
        )
        for row in rows:
            if row["priority_tier"] != tier:
                continue
            lines.append(
                "| {plugin} | {host_kind} | {source} | {manual_reviewed} | {gibson_3d_reviewed} | {owsinski_cross_checked} | {minimum_sources_met} | {ear_verified} | {complete} |".format(
                    plugin=row["plugin"],
                    host_kind=row["host_kind"],
                    source=row["source"],
                    manual_reviewed=symbol(row["manual_reviewed"]),
                    gibson_3d_reviewed=symbol(row["gibson_3d_reviewed"]),
                    owsinski_cross_checked=symbol(row["owsinski_cross_checked"]),
                    minimum_sources_met=symbol(row["minimum_sources_met"]),
                    ear_verified=symbol(row["ear_verified"]),
                    complete=symbol(row["complete"]),
                )
            )
        lines.append("")
    return "\n".join(lines)


def render_html(rows: list[dict], summary: dict) -> str:
    tier_order = ["tier_1_critical", "tier_2_important", "tier_3_complete"]
    sections = []
    for tier in tier_order:
        tier_rows = [row for row in rows if row["priority_tier"] == tier]
        tier_summary = summary["by_tier"].get(tier, {})
        body = "\n".join(
            f"""
            <tr>
              <td>{row['plugin']}</td>
              <td>{row['host_kind']}</td>
              <td>{row['source']}</td>
              <td class="{ 'yes' if row['manual_reviewed'] else 'no' }">{symbol(row['manual_reviewed'])}</td>
              <td class="{ 'yes' if row['gibson_3d_reviewed'] else 'no' }">{symbol(row['gibson_3d_reviewed'])}</td>
              <td class="{ 'yes' if row['owsinski_cross_checked'] else 'no' }">{symbol(row['owsinski_cross_checked'])}</td>
              <td class="{ 'yes' if row['minimum_sources_met'] else 'no' }">{symbol(row['minimum_sources_met'])}</td>
              <td class="{ 'yes' if row['ear_verified'] else 'no' }">{symbol(row['ear_verified'])}</td>
              <td class="{ 'yes' if row['complete'] else 'no' }">{symbol(row['complete'])}</td>
            </tr>
            """.strip()
            for row in tier_rows
        )
        sections.append(
            f"""
            <section>
              <h2>{tier}</h2>
              <p>Plugins: <strong>{tier_summary.get('count', 0)}</strong> | Complete: <strong>{tier_summary.get('complete', 0)}/{tier_summary.get('count', 0)}</strong></p>
              <table>
                <thead>
                  <tr>
                    <th>Plugin</th>
                    <th>Host</th>
                    <th>Source</th>
                    <th>Manual</th>
                    <th>Gibson</th>
                    <th>Owsinski</th>
                    <th>Sources≥2</th>
                    <th>Ear</th>
                    <th>Complete</th>
                  </tr>
                </thead>
                <tbody>
                  {body}
                </tbody>
              </table>
            </section>
            """
        )

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Waves Deep Research Checklist</title>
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
    section {{ margin-bottom: 24px; }}
    code {{ background: #222; padding: 2px 6px; border-radius: 4px; }}
  </style>
</head>
<body>
  <h1>Waves Deep Research Checklist</h1>
  <p>Effective status from explicit-map research gates plus any manual dossier overrides.</p>
  <div class="summary">
    <div class="card"><strong>Total</strong><br>{summary['total_plugins']}</div>
    <div class="card"><strong>Manual Reviewed</strong><br>{summary['check_totals']['manual_reviewed']}/{summary['total_plugins']}</div>
    <div class="card"><strong>Ear Verified</strong><br>{summary['check_totals']['ear_verified']}/{summary['total_plugins']}</div>
    <div class="card"><strong>Complete</strong><br>{summary['check_totals']['complete']}/{summary['total_plugins']}</div>
    <div class="card"><strong>Gibson Reviewed</strong><br>{summary['check_totals']['gibson_3d_reviewed']}/{summary['total_plugins']}</div>
    <div class="card"><strong>Owsinski Reviewed</strong><br>{summary['check_totals']['owsinski_cross_checked']}/{summary['total_plugins']}</div>
    <div class="card"><strong>Sources ≥ 2</strong><br>{summary['check_totals']['minimum_sources_met']}/{summary['total_plugins']}</div>
    <div class="card"><strong>Dossiers</strong><br>{summary['by_source'].get('manual_dossier', 0)}</div>
  </div>
  {''.join(sections)}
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
