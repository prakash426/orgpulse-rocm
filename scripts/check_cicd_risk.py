"""CI/CD diff risk gate CLI (Milestone 2B).

Examples:
    .venv/bin/python scripts/check_cicd_risk.py \
        --fixture fixtures/v2_expanded_sfdx/main/default \
        --files main/default/classes/LeadTriggerHandler.cls

    .venv/bin/python scripts/check_cicd_risk.py --base origin/main

Changed files come from --files when given, otherwise from
``git diff --name-only <base>..HEAD`` (shell=False, 5-second timeout,
graceful empty list when git is unavailable). Prints the risk result
as JSON. Review-only: nothing is deployed or executed.
"""

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from orgpulse.analysis import assess_cicd_risk, diff_name_only  # noqa: E402
from orgpulse.graph import build_field_dependency_graph  # noqa: E402
from orgpulse.parser import parse_sfdx_directory, run_static_rules  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OrgPulse CI/CD diff risk gate")
    parser.add_argument(
        "--fixture",
        default="fixtures/v2_expanded_sfdx/main/default",
        help="SFDX source root to analyse",
    )
    parser.add_argument(
        "--base",
        default="HEAD~1",
        help="git base ref for diff mode (default HEAD~1)",
    )
    parser.add_argument("--repo", default=".", help="git repository root")
    parser.add_argument(
        "--files",
        nargs="*",
        default=None,
        help="explicit changed file paths (overrides git diff)",
    )
    args = parser.parse_args(argv)

    changed = list(args.files) if args.files else diff_name_only(args.base, args.repo)
    root = Path(args.fixture)
    components = parse_sfdx_directory(root)
    findings = run_static_rules(components)
    graph = build_field_dependency_graph(components, findings, ui_root=root)
    result = assess_cicd_risk(changed, components, findings, graph)
    print(json.dumps(result.model_dump(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
