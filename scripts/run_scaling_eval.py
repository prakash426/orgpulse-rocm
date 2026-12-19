"""Scaling and held-out Dreamhouse eval prep for the final MI300X run.

Offline mode first (the default gate before any GPU provision):

    .venv/bin/python scripts/run_scaling_eval.py --skip-llm

Task A builds NetworkX dependency graphs for the real-org held-out repos
(jongpie/NebulaLogger and SalesforceFoundation/EDA, shallow-cloned into
/tmp only when missing, never into this repo) and records exact
STATIC_VERIFIED vs INFERRED counts, including DYNAMIC_APEX_REF edges,
into benchmarks/results/real_org_graph_stats.json. That closes the local
half of Q7 with real-org counts instead of fixture estimates.

Task B builds real metadata prompts at about 4K, 32K, 64K, and 100K
tokens from synthetic_sfdx, oss_dreamhouse, NebulaLogger, and EDA slices
and records their sizes in scaling_prompt_sizes.json.

Live mode (final MI300X session, endpoint reachable, streaming client):

    .venv/bin/python scripts/run_scaling_eval.py --model orgpulse-coder

Task B then calls run_structured_audit(stream=True) per payload for real
TTFT, latency, and decode rates at scale. Task C runs llm_only and
combined plus the evidence verifier on oss_dreamhouse primary SObjects
into dreamhouse_llm_eval.json (closing G4). Task D: passing
--model orgpulse-coder-80b also reruns the five-scenario p5 evaluation
against that served model name into p5_eval_80b.json.
"""

import argparse
import json
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from orgpulse.graph import build_dependency_graph, graph_stats  # noqa: E402
from orgpulse.llm import (  # noqa: E402
    PackedContext,
    build_combined_context,
    build_llm_only_context,
    run_structured_audit_streaming,
    vllm_config,
    warmup_vllm,
)
from orgpulse.parser import parse_sfdx_directory, run_static_rules  # noqa: E402
from orgpulse.verifier import verify_audit_response  # noqa: E402

REAL_ORG_REPOS = {
    "NebulaLogger": (
        "jongpie/NebulaLogger",
        "https://github.com/jongpie/NebulaLogger.git",
    ),
    "EDA": (
        "SalesforceFoundation/EDA",
        "https://github.com/SalesforceFoundation/EDA.git",
    ),
}
SYNTHETIC_ROOT = REPO_ROOT / "fixtures" / "synthetic_sfdx"
OSS_ROOT = REPO_ROOT / "fixtures" / "oss_dreamhouse"
SCALING_SIZES = (4096, 32768, 65536, 100000)
SIZE_LABELS = {4096: "4K", 32768: "32K", 65536: "64K", 100000: "100K"}
POOL_TARGETS_PER_DATASET = 8
MODEL_80B = "orgpulse-coder-80b"


def _repo_relative(path: Path) -> str:
    try:
        return str(Path(path).resolve().relative_to(REPO_ROOT))
    except ValueError:
        return str(path)


def ensure_repo(full_name: str, url: str, corpus_dir: Path) -> tuple[Path, str]:
    """Return the /tmp corpus checkout, shallow-cloning only when missing."""
    dest = corpus_dir / full_name.replace("/", "__")
    if dest.is_dir():
        return dest, "exists"
    corpus_dir.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        ["git", "clone", "--depth", "1", "--quiet", url, str(dest)],
        capture_output=True,
        text=True,
        timeout=600,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"clone failed for {full_name}: {proc.stderr.strip()[-300:]}"
        )
    return dest, "cloned"


def parse_dataset(root: Path):
    components = parse_sfdx_directory(root)
    findings = run_static_rules(components)
    graph = build_dependency_graph(components, findings)
    return components, findings, graph


def repo_graph_stats(name: str, full_name: str, root: Path, clone_status: str, parsed) -> dict:
    components, _findings, graph = parsed
    stats = graph_stats(graph)
    return {
        "name": name,
        "repo": full_name,
        "clone_path": str(root),
        "clone_status": clone_status,
        "component_count": len(components),
        "node_count": stats["node_count"],
        "edge_count": stats["edge_count"],
        "nodes_by_kind": stats["nodes_by_kind"],
        "edges_by_rel": stats["edges_by_rel"],
        "edges_by_confidence": stats["edges_by_confidence"],
        "static_verified": stats["static_verified"],
        "inferred": stats["inferred"],
        "dynamic_apex_ref_edges": int(
            stats["edges_by_rel"].get("DYNAMIC_APEX_REF", 0)
        ),
    }


def build_prompt_pool(datasets) -> list[tuple[str, str]]:
    """Deterministic (label, combined prompt) pool across all datasets."""
    pool: list[tuple[str, str]] = []
    for label, (components, findings, graph) in datasets:
        targets = sorted({c.sobject for c in components if c.sobject})
        for target in targets[:POOL_TARGETS_PER_DATASET]:
            packed = build_combined_context(
                target, components, findings, graph, max_hops=2
            )
            pool.append((f"{label}:{target}", packed.prompt_text))
    return pool


def build_scaling_prompts(pool, sizes=SCALING_SIZES) -> list[dict]:
    """Accumulate pool prompts until each target token size is reached.

    Pure function over (label, prompt_text) pairs so the sizing logic is
    unit-testable offline. Token counts use the project estimator
    (chars // 4), the same convention as PackedContext.approx_tokens.
    """
    records = []
    for target_tokens in sizes:
        text = ""
        used: list[str] = []
        for label, prompt_text in pool:
            text = prompt_text if not used else text + "\n\n---\n\n" + prompt_text
            used.append(label)
            if len(text) // 4 >= target_tokens:
                break
        trimmed = len(text) // 4 > target_tokens
        if trimmed:
            # Whole slices overshoot (one real-org slice can be tens of K
            # tokens), which would collapse the 64K and 100K rungs into one
            # payload. Trim to the rung size so the ladder stays distinct.
            text = text[: target_tokens * 4]
        records.append(
            {
                "label": SIZE_LABELS.get(target_tokens, str(target_tokens)),
                "target_tokens": target_tokens,
                "approx_tokens": len(text) // 4,
                "prompt_chars": len(text),
                "slices_used": used,
                "exhausted_pool": len(text) // 4 < target_tokens,
                "trimmed_to_target": trimmed,
                "_prompt_text": text,
            }
        )
    return records


def public_scaling_record(record: dict) -> dict:
    return {k: v for k, v in record.items() if not k.startswith("_")}


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _metrics_record(metrics) -> dict:
    dumped = metrics.model_dump()
    dumped["raw_content_excerpt"] = (dumped.pop("raw_content", "") or "")[:500]
    return dumped


def run_scaling_live(records, client, model: str, timeout: float) -> list[dict]:
    results = []
    for record in records:
        label = record["label"]
        packed = PackedContext(
            target_sobject=f"Scaling:{label}",
            mode="combined",
            prompt_text=record["_prompt_text"],
            approx_tokens=record["approx_tokens"],
        )
        entry = {
            "label": label,
            "target_tokens": record["target_tokens"],
            "approx_tokens": record["approx_tokens"],
            "schema_valid": False,
            "error": None,
        }
        try:
            _response, metrics = run_structured_audit_streaming(
                packed, timeout=timeout, client=client, model=model
            )
            entry["schema_valid"] = True
            entry["metrics"] = _metrics_record(metrics)
        except Exception as exc:  # recorded per payload, never hidden
            entry["error"] = f"{type(exc).__name__}: {exc}"[:500]
        results.append(entry)
        print(f"scaling {label}: error={entry['error']}")
    return results


def run_dreamhouse_eval(client, model: str, timeout: float) -> dict:
    components, findings, graph = parse_dataset(OSS_ROOT)
    present = {c.sobject for c in components if c.sobject}
    preferred = [t for t in ("Property__c", "Broker__c") if t in present]
    targets = preferred or sorted(present)[:2]
    runs = []
    for target in targets:
        for mode, packed in (
            ("llm_only", build_llm_only_context(target, components)),
            (
                "combined",
                build_combined_context(target, components, findings, graph, max_hops=2),
            ),
        ):
            entry = {
                "target_sobject": target,
                "mode": mode,
                "approx_tokens": packed.approx_tokens,
                "finding_count": 0,
                "verdict_counts": {},
                "quote_match_counts": {},
                "error": None,
            }
            try:
                response, metrics = run_structured_audit_streaming(
                    packed, timeout=timeout, client=client, model=model
                )
                verified = verify_audit_response(response, components, graph)
                entry["finding_count"] = len(response.findings)
                entry["verdict_counts"] = dict(
                    Counter(str(v.verdict) for v in verified)
                )
                entry["quote_match_counts"] = dict(
                    Counter(str(v.quote_match) for v in verified)
                )
                entry["metrics"] = _metrics_record(metrics)
            except Exception as exc:  # recorded per call, never hidden
                entry["error"] = f"{type(exc).__name__}: {exc}"[:500]
            runs.append(entry)
            print(f"dreamhouse {target} {mode}: findings={entry['finding_count']} error={entry['error']}")
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "model": model,
        "fixture_root": _repo_relative(OSS_ROOT),
        "targets": targets,
        "runs": runs,
    }


def run_p5_for_model(client, model: str, timeout: float) -> dict:
    """Task D: five-scenario p5 eval against a second served model name."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "run_eval", REPO_ROOT / "scripts" / "run_eval.py"
    )
    run_eval = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(run_eval)

    def audit(packed):
        return run_structured_audit_streaming(
            packed, timeout=timeout, client=client, model=model
        )

    return run_eval.run_evaluation(
        SYNTHETIC_ROOT,
        audit_fn=audit,
        warmup=lambda: warmup_vllm(client, model),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="OrgPulse scaling prep + held-out Dreamhouse eval"
    )
    parser.add_argument(
        "--skip-llm",
        action="store_true",
        help="offline dry run: Task A graph stats + Task B prompt sizes only, $0",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="served model name (default: ORGPULSE_MODEL env or orgpulse-coder); "
        f"{MODEL_80B} enables the Task D 80B stretch eval",
    )
    parser.add_argument("--corpus-dir", default="/tmp/orgpulse-corpus2")
    parser.add_argument(
        "--results-dir", default=str(REPO_ROOT / "benchmarks" / "results")
    )
    parser.add_argument("--timeout", type=float, default=300.0)
    args = parser.parse_args(argv)

    config = vllm_config()
    model = args.model or config["model"]
    results_dir = Path(args.results_dir)
    corpus_dir = Path(args.corpus_dir)

    # Task A: real-org graph stats (Q7), always computed locally.
    datasets = [
        ("synthetic_sfdx", parse_dataset(SYNTHETIC_ROOT)),
        ("oss_dreamhouse", parse_dataset(OSS_ROOT)),
    ]
    repo_stats = {}
    for name, (full_name, url) in REAL_ORG_REPOS.items():
        root, clone_status = ensure_repo(full_name, url, corpus_dir)
        parsed = parse_dataset(root)
        datasets.append((name, parsed))
        repo_stats[name] = repo_graph_stats(name, full_name, root, clone_status, parsed)
    combined = {
        key: sum(row[key] for row in repo_stats.values())
        for key in (
            "component_count",
            "node_count",
            "edge_count",
            "static_verified",
            "inferred",
            "dynamic_apex_ref_edges",
        )
    }
    task_a = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "repos": repo_stats,
        "combined": combined,
    }
    write_json(results_dir / "real_org_graph_stats.json", task_a)
    for name, row in repo_stats.items():
        print(
            f"TaskA {name}: components={row['component_count']} "
            f"nodes={row['node_count']} edges={row['edge_count']} "
            f"STATIC_VERIFIED={row['static_verified']} INFERRED={row['inferred']} "
            f"DYNAMIC_APEX_REF={row['dynamic_apex_ref_edges']} "
            f"clone={row['clone_status']}"
        )

    # Task B: scaling payload sizes (prompt text itself stays in memory).
    pool = build_prompt_pool(datasets)
    records = build_scaling_prompts(pool)
    write_json(
        results_dir / "scaling_prompt_sizes.json",
        {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "model": model,
            "skip_llm": args.skip_llm,
            "pool_slices": len(pool),
            "payloads": [public_scaling_record(r) for r in records],
        },
    )
    for record in records:
        print(
            f"TaskB {record['label']}: approx_tokens={record['approx_tokens']} "
            f"chars={record['prompt_chars']} slices={len(record['slices_used'])} "
            f"exhausted_pool={record['exhausted_pool']}"
        )

    if args.skip_llm:
        print("skip-llm dry run complete: no endpoint called, $0 GPU cost")
        return 0

    import openai

    client = openai.OpenAI(base_url=config["base_url"], api_key=config["api_key"])
    warmup_vllm(client, model)
    live_results = run_scaling_live(records, client, model, args.timeout)
    write_json(
        results_dir / "scaling_live_results.json",
        {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "model": model,
            "base_url": config["base_url"],
            "results": live_results,
        },
    )
    dreamhouse = run_dreamhouse_eval(client, model, args.timeout)
    write_json(results_dir / "dreamhouse_llm_eval.json", dreamhouse)
    if model == MODEL_80B:
        p5_80b = run_p5_for_model(client, model, args.timeout)
        write_json(results_dir / "p5_eval_80b.json", p5_80b)
        print(f"TaskD wrote p5_eval_80b.json for model {model}")
    print("live scaling + dreamhouse eval complete")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
