"""Unified OrgPulse CLI: ``python -m orgpulse <command>`` (Milestone 2D).

Commands: scan, health, field-impact, cicd-check, ui. Everything runs
locally against a folder path; no org data leaves the machine except
through the explicit sf retrieve flow in orgpulse.ingest.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

from orgpulse.analysis import assess_cicd_risk, compute_org_health, diff_name_only
from orgpulse.graph import (
    build_field_dependency_graph,
    extract_field_impact,
    graph_stats,
)
from orgpulse.parser import (
    list_objects_and_fields,
    parse_sfdx_directory,
    run_static_rules,
)


def _load(root: Path):
    components = parse_sfdx_directory(root)
    findings = run_static_rules(components)
    graph = build_field_dependency_graph(components, findings, ui_root=root)
    return components, findings, graph


def _cmd_scan(args) -> int:
    components, findings, graph = _load(Path(args.path))
    payload = {
        "path": str(args.path),
        "components": len(components),
        "findings": len(findings),
        "objects_and_fields": list_objects_and_fields(components),
        "graph_stats": graph_stats(graph),
    }
    print(json.dumps(payload, indent=2))
    return 0


def _cmd_health(args) -> int:
    components, findings, graph = _load(Path(args.path))
    print(compute_org_health(components, findings, graph).model_dump_json(indent=2))
    return 0


def _cmd_field_impact(args) -> int:
    components, findings, graph = _load(Path(args.path))
    print(json.dumps(extract_field_impact(graph, args.field), indent=2))
    return 0


def _cmd_cicd_check(args) -> int:
    components, findings, graph = _load(Path(args.path))
    changed = list(args.files) if args.files else diff_name_only(args.base, args.repo)
    result = assess_cicd_risk(changed, components, findings, graph)
    print(json.dumps(result.model_dump(), indent=2))
    return 0


def _cmd_ui(args) -> int:
    cmd = [
        sys.executable, "-m", "streamlit", "run", "app.py",
        "--server.port", str(args.port),
        "--server.headless", "true",
        "--browser.gatherUsageStats", "false",
    ]
    try:
        proc = subprocess.run(cmd, shell=False)
    except KeyboardInterrupt:
        return 0
    return int(proc.returncode)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="orgpulse", description="OrgPulse local Salesforce metadata analysis")
    sub = parser.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser("scan", help="summarize objects, fields, findings, graph")
    p_scan.add_argument("path", help="SFDX source root")
    p_scan.set_defaults(func=_cmd_scan)

    p_health = sub.add_parser("health", help="print 0-100 org/object health scores")
    p_health.add_argument("path", help="SFDX source root")
    p_health.set_defaults(func=_cmd_health)

    p_impact = sub.add_parser("field-impact", help="impact slice for one field")
    p_impact.add_argument("path", help="SFDX source root")
    p_impact.add_argument("--field", required=True, help="Field:<Obj>.<Field> id")
    p_impact.set_defaults(func=_cmd_field_impact)

    p_cicd = sub.add_parser("cicd-check", help="deployment risk for changed files")
    p_cicd.add_argument("path", help="SFDX source root")
    p_cicd.add_argument("--base", default="HEAD~1", help="git base ref for diff mode")
    p_cicd.add_argument("--repo", default=".", help="git repository root for diff mode")
    p_cicd.add_argument("--files", nargs="*", default=None, help="explicit changed files")
    p_cicd.set_defaults(func=_cmd_cicd_check)

    p_ui = sub.add_parser("ui", help="launch the Streamlit dashboard")
    p_ui.add_argument("--port", type=int, default=8501)
    p_ui.set_defaults(func=_cmd_ui)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
