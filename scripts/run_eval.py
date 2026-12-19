"""Four-mode evaluation runner for the MI300X GPU session (P4 Part B / P5).

Modes per scenario: deterministic findings only, llm_only audit,
combined audit, and combined plus evidence verification. The audit
callable is injectable so the whole loop is testable offline with a fake
audit function and zero network calls. Run from the repo root, for
example: .venv/bin/python scripts/run_eval.py --output benchmarks/results/p5_eval.json
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from orgpulse.graph import build_dependency_graph  # noqa: E402
from orgpulse.llm import (  # noqa: E402
    build_combined_context,
    build_llm_only_context,
    run_structured_audit,
    vllm_config,
    warmup_vllm,
)
from orgpulse.parser import parse_sfdx_directory, run_static_rules  # noqa: E402
from orgpulse.verifier import verify_audit_response  # noqa: E402


def _path_matches(left: str, right: str) -> bool:
    return (
        left == right
        or left.endswith("/" + right)
        or right.endswith("/" + left)
        or Path(left).name == Path(right).name
    )


def _finding_for_scenario(finding, expected_files: list[str]) -> bool:
    return any(_path_matches(finding.file_path, path) for path in expected_files)


def _default_audit_fn(client, model):
    def audit(packed):
        return run_structured_audit(packed, client=client, model=model)

    return audit


def _repo_relative(path: Path) -> str:
    try:
        return str(Path(path).resolve().relative_to(REPO_ROOT))
    except ValueError:
        return str(path)


def run_evaluation(fixture_root: Path, audit_fn=None, warmup=None) -> dict:
    """Run all manifest scenarios. audit_fn None means deterministic only."""
    fixture_root = Path(fixture_root)
    manifest = json.loads((fixture_root / "expected_manifest.json").read_text())
    components = parse_sfdx_directory(fixture_root)
    findings = run_static_rules(components)
    graph = build_dependency_graph(components, findings)
    if warmup is not None:
        warmup()

    scenarios = []
    for scenario in manifest["scenarios"]:
        target = scenario["target_sobject"]
        expected_files = scenario.get("expected_components") or []
        det = [
            f.model_dump() for f in findings
            if _finding_for_scenario(f, expected_files)
        ]
        record = {
            "scenario_id": scenario["scenario_id"],
            "title": scenario.get("title"),
            "target_sobject": target,
            "expected_risk_category": scenario.get("expected_risk_category"),
            "expected_severity": scenario.get("expected_severity"),
            "modes": {"deterministic": {"findings": det}},
        }
        if audit_fn is not None:
            llm_packed = build_llm_only_context(target, components)
            llm_response, llm_metrics = audit_fn(llm_packed)
            record["modes"]["llm_only"] = {
                "approx_tokens": llm_packed.approx_tokens,
                "findings": [f.model_dump() for f in llm_response.findings],
                "metrics": llm_metrics.model_dump(),
            }
            combined_packed = build_combined_context(
                target, components, findings, graph
            )
            combined_response, combined_metrics = audit_fn(combined_packed)
            verified = verify_audit_response(combined_response, components, graph)
            verdict_counts: dict[str, int] = {}
            for item in verified:
                verdict_counts[item.verdict] = verdict_counts.get(item.verdict, 0) + 1
            record["modes"]["combined"] = {
                "approx_tokens": combined_packed.approx_tokens,
                "findings": [f.model_dump() for f in combined_response.findings],
                "metrics": combined_metrics.model_dump(),
            }
            record["modes"]["combined_verified"] = {
                "verdict_counts": verdict_counts,
                "verdicts": [
                    {
                        "finding_id": item.finding_id,
                        "verdict": item.verdict,
                        "quote_match": item.quote_match,
                        "missing_components": item.missing_components,
                        "missing_edges": item.missing_edges,
                    }
                    for item in verified
                ],
            }
        scenarios.append(record)
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "fixture_root": _repo_relative(fixture_root),
        "llm_enabled": audit_fn is not None,
        "scenarios": scenarios,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="OrgPulse four-mode evaluation")
    parser.add_argument("--fixture-root", default=str(REPO_ROOT / "fixtures" / "synthetic_sfdx"))
    parser.add_argument("--output", default=str(REPO_ROOT / "benchmarks" / "results" / "p5_eval.json"))
    parser.add_argument("--skip-llm", action="store_true", help="deterministic mode only, no endpoint calls")
    args = parser.parse_args(argv)

    audit_fn = None
    warmup = None
    if not args.skip_llm:
        import openai

        config = vllm_config()
        client = openai.OpenAI(base_url=config["base_url"], api_key=config["api_key"])
        warmup = lambda: warmup_vllm(client, config["model"])  # noqa: E731
        audit_fn = _default_audit_fn(client, config["model"])
    result = run_evaluation(Path(args.fixture_root), audit_fn=audit_fn, warmup=warmup)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2))
    for scenario in result["scenarios"]:
        modes = scenario["modes"]
        det_n = len(modes["deterministic"]["findings"])
        if result["llm_enabled"]:
            print(
                f"{scenario['scenario_id']} target={scenario['target_sobject']} "
                f"deterministic={det_n} "
                f"llm_only={len(modes['llm_only']['findings'])} "
                f"combined={len(modes['combined']['findings'])} "
                f"verified={modes['combined_verified']['verdict_counts']}"
            )
        else:
            print(f"{scenario['scenario_id']} target={scenario['target_sobject']} deterministic={det_n}")
    print(f"wrote {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
