"""V2 nine-use-case GPU suite CLI (Phase 1A/1B; logic in v2_workflows).

Offline dry run (no endpoint, $0):
    .venv/bin/python scripts/run_v2_gpu_suite.py --skip-llm

Live run against a tunneled MI300X vLLM server (Phase 1B):
    .venv/bin/python scripts/run_v2_gpu_suite.py --model orgpulse-coder

All workflow logic (schemas, prompts, streaming execution, citation
verification, SFT rows) lives in orgpulse.llm.v2_workflows since
Milestone 2C; this script only handles arguments and file output.
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from orgpulse.graph import graph_stats  # noqa: E402
from orgpulse.llm.v2_workflows import (  # noqa: E402
    DEFAULT_API_KEY,
    DEFAULT_BASE_URL,
    DEFAULT_MODEL,
    DEFAULT_OUT,
    DEFAULT_SFT_OUT,
    FIXTURE_ROOT,
    TARGET_SOBJECTS,
    USE_CASE_SCHEMAS,
    _repo_relative,
    load_org,
    run_suite,
    verify_citations,
)

__all__ = ["load_org", "main", "verify_citations"]


def main(argv: list[str] | None = None, *, client=None) -> int:
    parser = argparse.ArgumentParser(description="OrgPulse v2 nine-use-case GPU suite")
    parser.add_argument("--skip-llm", action="store_true", help="offline dry run, $0")
    parser.add_argument(
        "--base-url",
        default=os.environ.get("ORGPULSE_VLLM_BASE_URL") or DEFAULT_BASE_URL,
    )
    parser.add_argument(
        "--api-key",
        default=os.environ.get("ORGPULSE_VLLM_API_KEY") or DEFAULT_API_KEY,
    )
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--sft-out", default=str(DEFAULT_SFT_OUT))
    parser.add_argument("--timeout", type=float, default=300.0)
    args = parser.parse_args(argv)

    org = load_org()
    effective_client = client
    skip_llm = bool(args.skip_llm and client is None)
    if not skip_llm and effective_client is None:
        import openai

        effective_client = openai.OpenAI(
            base_url=args.base_url, api_key=args.api_key
        )
    use_cases, sft_rows, _responses = run_suite(
        org,
        client=effective_client,
        model=args.model,
        timeout=args.timeout,
        skip_llm=skip_llm,
    )

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    results = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "model": args.model,
        "skip_llm": skip_llm,
        "base_url": args.base_url,
        "fixture_root": _repo_relative(FIXTURE_ROOT),
        "component_count": len(org["components"]),
        "finding_count": len(org["findings"]),
        "graph_stats": graph_stats(org["graph"]),
        "sources_loaded": sorted(org["sources"]),
        "use_cases": use_cases,
        "sft_corpus": {
            "path": _repo_relative(Path(args.sft_out)),
            "verified_examples": 0 if skip_llm else len(sft_rows),
            "placeholder": skip_llm,
        },
    }
    out_path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")

    sft_path = Path(args.sft_out)
    sft_path.parent.mkdir(parents=True, exist_ok=True)
    if skip_llm:
        placeholder = {
            "placeholder": True,
            "verified_examples": 0,
            "planned_use_cases": len(USE_CASE_SCHEMAS),
            "note": "--skip-llm dry run; verified SFT rows are written only from live verified outputs.",
        }
        sft_path.write_text(json.dumps(placeholder) + "\n", encoding="utf-8")
    else:
        sft_path.write_text(
            "".join(json.dumps(row) + "\n" for row in sft_rows), encoding="utf-8"
        )

    for use_case, record in use_cases.items():
        for entry in record["calls"]:
            print(
                f"{use_case} {entry['label']}: approx={entry['approx_tokens']} "
                f"skipped={entry['skipped']} schema_valid={entry['schema_valid']} "
                f"citations={entry['citation_counts']} error={entry['error']}"
            )
    print(f"wrote {out_path}")
    print(f"wrote {sft_path} (verified_examples={0 if skip_llm else len(sft_rows)})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
