"""Local 16 GB Mac baseline bench against Ollama (zero cloud GPU cost).

Runs ONLY two calls against a local Ollama OpenAI-compatible endpoint with
model llama3.1:latest:
1. The Opportunity combined prompt (about 4.5K tokens) with the strict
   OrgPulseAuditResponse json_schema, then the deterministic evidence
   verifier on whatever comes back.
2. One prompt sized to about 32K tokens with num_ctx requested at 32768,
   recording timeout, truncation, or slow-prefill behavior cleanly.

Also records, arithmetically, why the two Qwen3-Coder checkpoints used on
the MI300X cannot load inside 16 GB of unified memory. Core logic under
src/orgpulse is consumed read-only; nothing here alters it.

Example: .venv/bin/python scripts/bench_local_16gb.py
"""

import json
import os
import platform
import sys
import time
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import openai

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from orgpulse.graph import build_dependency_graph  # noqa: E402
from orgpulse.llm import (  # noqa: E402
    AUDIT_SYSTEM_INSTRUCTION,
    OrgPulseAuditResponse,
    build_combined_context,
)
from orgpulse.parser import parse_sfdx_directory, run_static_rules  # noqa: E402
from orgpulse.verifier import verify_audit_response  # noqa: E402

BASE_URL = "http://127.0.0.1:11434/v1"
API_KEY = "ollama"
MODEL = "llama3.1:latest"
TIMEOUT_S = 120.0
TARGET_SOBJECT = "Opportunity"
FIXTURE_DIR = REPO_ROOT / "fixtures" / "synthetic_sfdx"
OUTPUT_PATH = REPO_ROOT / "benchmarks" / "results" / "mac_16gb_baseline.json"
CTX32K_TARGET_TOKENS = 32768


def _total_ram_gb() -> float | None:
    try:
        pages = os.sysconf("SC_PHYS_PAGES")
        page_size = os.sysconf("SC_PAGE_SIZE")
        return round(pages * page_size / 1e9, 2)
    except (ValueError, OSError):
        return None


def _ollama_model_info() -> dict:
    try:
        with urllib.request.urlopen(
            "http://127.0.0.1:11434/api/tags", timeout=5
        ) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception as exc:  # recorded, never hidden
        return {"error": f"{type(exc).__name__}: {exc}"[:500]}
    for entry in payload.get("models", []):
        if entry.get("name") == MODEL:
            details = entry.get("details", {})
            return {
                "name": entry.get("name"),
                "size_bytes": entry.get("size"),
                "size_gb": round(entry.get("size", 0) / 1e9, 2),
                "parameter_size": details.get("parameter_size"),
                "quantization_level": details.get("quantization_level"),
                "context_length": details.get("context_length"),
                "family": details.get("family"),
            }
    return {"error": f"model {MODEL} not listed by /api/tags"}


def _usage_counts(completion) -> tuple[int, int, int]:
    usage = getattr(completion, "usage", None)
    prompt_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
    completion_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
    total_tokens = int(getattr(usage, "total_tokens", 0) or 0) or (
        prompt_tokens + completion_tokens
    )
    return prompt_tokens, completion_tokens, total_tokens


def _run_opportunity_combined(client, packed, components, graph) -> dict:
    result = {
        "target_sobject": TARGET_SOBJECT,
        "approx_prompt_tokens": packed.approx_tokens,
        "approx_prompt_chars": len(packed.prompt_text),
        "cold_start_included": True,
        "schema_valid": False,
        "schema_error": None,
        "finding_count": 0,
        "verdict_counts": {},
        "quote_match_counts": {},
        "error": None,
    }
    started = time.perf_counter()
    try:
        completion = client.chat.completions.create(
            model=MODEL,
            messages=[
                {"role": "system", "content": AUDIT_SYSTEM_INSTRUCTION},
                {"role": "user", "content": packed.prompt_text},
            ],
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": "OrgPulseAuditResponse",
                    "schema": OrgPulseAuditResponse.model_json_schema(),
                },
            },
            max_tokens=2048,
            timeout=TIMEOUT_S,
        )
    except Exception as exc:  # timeout, OOM, transport: recorded as data
        result["latency_s"] = round(time.perf_counter() - started, 3)
        result["error"] = f"{type(exc).__name__}: {exc}"[:500]
        return result
    latency = time.perf_counter() - started
    prompt_tokens, completion_tokens, total_tokens = _usage_counts(completion)
    raw_content = completion.choices[0].message.content or ""
    result.update(
        latency_s=round(latency, 3),
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        decode_tok_per_s=(
            round(completion_tokens / latency, 2)
            if latency > 0 and completion_tokens > 0
            else None
        ),
        raw_content_excerpt=raw_content[:1000],
    )
    try:
        response = OrgPulseAuditResponse.model_validate(json.loads(raw_content))
    except Exception as exc:
        result["schema_error"] = f"{type(exc).__name__}: {exc}"[:500]
        return result
    result["schema_valid"] = True
    verified = verify_audit_response(response, components, graph)
    result["finding_count"] = len(response.findings)
    result["verdict_counts"] = dict(Counter(str(v.verdict) for v in verified))
    result["quote_match_counts"] = dict(
        Counter(str(v.quote_match) for v in verified)
    )
    return result


def _build_32k_prompt(seed_text: str) -> str:
    filler_unit = (
        "Metadata context block for local context-length bench. "
        "Repeated filler text exists only to size this prompt. "
    )
    instruction = "\n\nReply with exactly OK and nothing else."
    body = seed_text + "\n\n" + filler_unit * 4
    while len(body) // 4 < CTX32K_TARGET_TOKENS:
        body += filler_unit
    return body + instruction


def _run_32k_test(client, seed_text: str) -> dict:
    prompt_text = _build_32k_prompt(seed_text)
    approx_tokens = len(prompt_text) // 4
    result = {
        "approx_prompt_tokens_sent": approx_tokens,
        "prompt_chars": len(prompt_text),
        "num_ctx_requested": CTX32K_TARGET_TOKENS,
        "truncated_suspected": False,
        "error": None,
    }
    started = time.perf_counter()
    try:
        completion = client.chat.completions.create(
            model=MODEL,
            messages=[{"role": "user", "content": prompt_text}],
            max_tokens=16,
            timeout=TIMEOUT_S,
            extra_body={"options": {"num_ctx": CTX32K_TARGET_TOKENS}},
        )
    except Exception as exc:  # timeout, OOM, transport: recorded as data
        result["latency_s"] = round(time.perf_counter() - started, 3)
        result["error"] = f"{type(exc).__name__}: {exc}"[:500]
        return result
    latency = time.perf_counter() - started
    prompt_tokens, completion_tokens, total_tokens = _usage_counts(completion)
    content = completion.choices[0].message.content or ""
    # Truncation suspicion: the endpoint reports far fewer prompt tokens
    # than were sent, which means the effective context window cut text.
    result["truncated_suspected"] = bool(
        prompt_tokens and prompt_tokens < approx_tokens * 0.9
    )
    result.update(
        latency_s=round(latency, 3),
        prompt_tokens_reported=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total_tokens,
        prefill_tok_per_s=(
            round(prompt_tokens / latency, 2) if latency > 0 and prompt_tokens else None
        ),
        decode_tok_per_s=(
            round(completion_tokens / latency, 2)
            if latency > 0 and completion_tokens > 0
            else None
        ),
        response_excerpt=content[:200],
    )
    return result


def _models_that_cannot_load() -> list[dict]:
    ram_gb = _total_ram_gb() or 16.0
    return [
        {
            "model": "Qwen/Qwen3-Coder-30B-A3B-Instruct (BF16)",
            "parameters_b": 30.5,
            "weights_gb": 61.0,
            "weights_multiple_of_local_ram": round(61.0 / ram_gb, 2),
            "fits_local_ram": False,
            "reason": (
                "BF16 weights alone (30.5B params x 2 bytes = 61.0 GB) are "
                f"{round(61.0 / ram_gb, 2)}x the {ram_gb} GB unified memory, "
                "before KV cache, activations, and runtime overhead. Unified "
                "memory is shared by CPU, GPU, and macOS, so usable room is "
                "smaller still. Load would fail or thrash to swap."
            ),
        },
        {
            "model": "Qwen3-Coder-Next (FP8 checkpoint)",
            "reported_checkpoint_gb": 80.3,
            "weights_multiple_of_local_ram": round(80.3 / ram_gb, 2),
            "fits_local_ram": False,
            "reason": (
                "The FP8 checkpoint artifact is reported at 80.3 GB, about "
                f"{round(80.3 / ram_gb, 2)}x the {ram_gb} GB unified memory, "
                "before KV cache and runtime overhead. Same unified-memory "
                "sharing constraint as BF16 applies. Load would fail or "
                "thrash to swap."
            ),
        },
    ]


def main() -> int:
    components = parse_sfdx_directory(FIXTURE_DIR)
    findings = run_static_rules(components)
    graph = build_dependency_graph(components, findings)
    packed = build_combined_context(
        TARGET_SOBJECT, components, findings, graph, max_hops=2
    )
    client = openai.OpenAI(
        base_url="http://127.0.0.1:11434/v1", api_key="ollama", timeout=120.0
    )
    print(f"Opportunity combined prompt: approx {packed.approx_tokens} tokens")
    opportunity = _run_opportunity_combined(client, packed, components, graph)
    print(f"Opportunity test done: {opportunity.get('error') or 'ok'}")
    print("Running 32K context test (may take up to the 120 s timeout)...")
    ctx32k = _run_32k_test(client, packed.prompt_text)
    print(f"32K test done: {ctx32k.get('error') or 'ok'}")
    results = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "scope": (
            "Local 16 GB Mac baseline at $0 cloud GPU cost. Step A script "
            "scripts/run_scaling_eval.py presence is recorded at runtime; "
            "this bench is independent of it and adds no core changes."
        ),
        "step_a_run_scaling_eval_present": (
            REPO_ROOT / "scripts" / "run_scaling_eval.py"
        ).exists(),
        "device": {
            "system": platform.system(),
            "machine": platform.machine(),
            "total_ram_gb": _total_ram_gb(),
            "note": "Apple MacBook Air M4, 16 GB unified memory (shared CPU/GPU).",
        },
        "endpoint": BASE_URL,
        "model": MODEL,
        "timeout_s": TIMEOUT_S,
        "ollama_model_info": _ollama_model_info(),
        "opportunity_combined": opportunity,
        "test_32k_context": ctx32k,
        "models_that_cannot_load_on_16gb": _models_that_cannot_load(),
    }
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

