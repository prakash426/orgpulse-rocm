"""Concurrent corpus audit runner for the MI300X batch session.

Builds one combined slice per SObject per repo and audits them through a
thread pool (sync OpenAI client per call), so continuous batching on the
GPU stays saturated. The audit callable is injectable for offline tests.
Example: .venv/bin/python scripts/run_corpus_audit.py --workers 16
"""

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from orgpulse.graph import build_dependency_graph  # noqa: E402
from orgpulse.llm import (  # noqa: E402
    build_combined_context,
    run_structured_audit,
    vllm_config,
    warmup_vllm,
)
from orgpulse.parser import parse_sfdx_directory, run_static_rules  # noqa: E402
from orgpulse.verifier import verify_audit_response  # noqa: E402


def _audit_one(job, audit_fn):
    repo, packed, components, graph = job
    response, metrics = audit_fn(packed)
    verified = verify_audit_response(response, components, graph)
    return {
        "repo": repo,
        "target_sobject": packed.target_sobject,
        "approx_tokens": packed.approx_tokens,
        "findings": [f.model_dump() for f in response.findings],
        "verdict_counts": _counts(verified),
        "metrics": metrics.model_dump(),
    }


def _counts(verified):
    counts = {}
    for item in verified:
        counts[item.verdict] = counts.get(item.verdict, 0) + 1
    return counts


def run_corpus_audit(repo_specs, audit_fn, workers=16, warmup=None, limit_per_repo=None):
    jobs = []
    contexts = {}
    for repo, root in repo_specs:
        components = parse_sfdx_directory(Path(root))
        findings = run_static_rules(components)
        graph = build_dependency_graph(components, findings)
        targets = sorted({c.sobject for c in components if c.sobject})
        if limit_per_repo:
            targets = targets[:limit_per_repo]
        for target in targets:
            packed = build_combined_context(target, components, findings, graph)
            jobs.append((repo, packed, components, graph))
            contexts[(repo, target)] = packed
    if warmup is not None:
        warmup()
    started = time.perf_counter()
    results = []
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = [pool.submit(_audit_one, job, audit_fn) for job in jobs]
        for future in as_completed(futures):
            results.append(future.result())
    wall = time.perf_counter() - started
    results.sort(key=lambda r: (r["repo"], r["target_sobject"]))
    completion_tokens = sum(r["metrics"]["completion_tokens"] for r in results)
    prompt_tokens = sum(r["metrics"]["prompt_tokens"] for r in results)
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "workers": workers,
        "slice_count": len(results),
        "wall_time_s": round(wall, 2),
        "prompt_tokens_total": prompt_tokens,
        "completion_tokens_total": completion_tokens,
        "aggregate_completion_tok_per_s": round(completion_tokens / wall, 1) if wall > 0 else None,
        "aggregate_total_tok_per_s": round((prompt_tokens + completion_tokens) / wall, 1) if wall > 0 else None,
        "results": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Concurrent corpus audit")
    parser.add_argument("--workers", type=int, default=16)
    parser.add_argument("--limit-per-repo", type=int, default=None)
    parser.add_argument("--corpus-root", default="/tmp/orgpulse-corpus")
    parser.add_argument("--output", default=str(REPO_ROOT / "benchmarks" / "results" / "corpus_audit.json"))
    parser.add_argument("--skip-fixture", action="store_true")
    args = parser.parse_args(argv)

    specs = []
    for repo in ("dreamhouse-lwc", "ebikes-lwc", "lwc-recipes"):
        root = Path(args.corpus_root) / repo
        if root.exists():
            specs.append((repo, root))
    if not args.skip_fixture:
        specs.append(("synthetic_sfdx", REPO_ROOT / "fixtures" / "synthetic_sfdx"))
    if not specs:
        print("no corpus repos found")
        return 1

    import openai

    config = vllm_config()
    client = openai.OpenAI(base_url=config["base_url"], api_key=config["api_key"])

    def audit_fn(packed):
        return run_structured_audit(packed, client=client, model=config["model"])

    result = run_corpus_audit(
        specs,
        audit_fn,
        workers=args.workers,
        warmup=lambda: warmup_vllm(client, config["model"]),
        limit_per_repo=args.limit_per_repo,
    )
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2))
    print(
        f"slices={result['slice_count']} wall={result['wall_time_s']}s "
        f"aggregate_completion={result['aggregate_completion_tok_per_s']} tok/s "
        f"aggregate_total={result['aggregate_total_tok_per_s']} tok/s workers={result['workers']}"
    )
    print(f"wrote {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
