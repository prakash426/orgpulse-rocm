"""Adapter evaluation via plain Transformers generation.

vLLM 0.27.1 fused-MoE LoRA loading asserts on PEFT-saved expert weights
(set_lora expects a list), so this script evaluates the adapter with
Transformers generate() on the droplet instead. Two modes:

  --prepare   (Mac)  write prompts JSON from synthetic + held-out repos
  --generate  (GPU)  load base (+adapter) and generate one reply per prompt
"""

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))


def prepare_prompts(corpus2: Path) -> list[dict]:
    from orgpulse.graph import build_dependency_graph
    from orgpulse.llm.context_packer import build_combined_context, build_llm_only_context
    from orgpulse.parser import parse_sfdx_directory, run_static_rules

    prompts = []
    fixture = REPO_ROOT / "fixtures" / "synthetic_sfdx"
    manifest = json.loads((fixture / "expected_manifest.json").read_text())
    comps = parse_sfdx_directory(fixture)
    findings = run_static_rules(comps)
    graph = build_dependency_graph(comps, findings)
    for scenario in manifest["scenarios"]:
        target = scenario["target_sobject"]
        for mode, packed in (
            ("llm_only", build_llm_only_context(target, comps)),
            ("combined", build_combined_context(target, comps, findings, graph)),
        ):
            prompts.append({
                "id": f"{scenario['scenario_id']}_{mode}",
                "group": "synthetic",
                "target_sobject": target,
                "prompt_text": packed.prompt_text,
            })
    heldout = {
        "trailheadapps__apex-recipes": corpus2 / "trailheadapps__apex-recipes",
        "trailheadapps__automation-components": corpus2
        / "trailheadapps__automation-components",
        "SFDO-Community__declarative-lookup-rollup-summaries": corpus2
        / "SFDO-Community__declarative-lookup-rollup-summaries",
    }
    for repo, root in heldout.items():
        if not root.exists():
            continue
        repo_comps = parse_sfdx_directory(root)
        repo_findings = run_static_rules(repo_comps)
        repo_graph = build_dependency_graph(repo_comps, repo_findings)
        counts = Counter(c.sobject for c in repo_comps if c.sobject)
        ordered = [name for name, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]
        picked = 0
        for target in ordered:
            if picked >= 2:
                break
            packed = build_combined_context(target, repo_comps, repo_findings, repo_graph)
            if packed.approx_tokens > 12000:
                continue
            picked += 1
            prompts.append({
                "id": f"heldout_{repo}_{target}",
                "group": "heldout",
                "repo": repo,
                "target_sobject": target,
                "prompt_text": packed.prompt_text,
            })
    return prompts


def generate(args) -> int:
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    from orgpulse.llm.vllm_client import AUDIT_SYSTEM_INSTRUCTION

    prompts = json.loads(Path(args.prompts).read_text())
    tokenizer = AutoTokenizer.from_pretrained(args.base_model)
    model = AutoModelForCausalLM.from_pretrained(
        args.base_model, dtype=torch.bfloat16, attn_implementation="sdpa"
    ).cuda()
    if args.adapter:
        from peft import PeftModel

        model = PeftModel.from_pretrained(model, args.adapter)
        print(f"adapter loaded: {args.adapter}", flush=True)
    model.eval()
    results = []
    for item in prompts:
        messages = [
            {"role": "system", "content": AUDIT_SYSTEM_INSTRUCTION},
            {"role": "user", "content": item["prompt_text"]},
        ]
        text = tokenizer.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=True
        )
        inputs = tokenizer(text, return_tensors="pt").to("cuda")
        started = time.perf_counter()
        with torch.no_grad():
            output = model.generate(
                **inputs,
                max_new_tokens=args.max_new_tokens,
                do_sample=False,
                pad_token_id=tokenizer.eos_token_id,
            )
        latency = time.perf_counter() - started
        completion = output[0][inputs["input_ids"].shape[1]:]
        content = tokenizer.decode(completion, skip_special_tokens=True)
        results.append({
            **{k: item[k] for k in item if k != "prompt_text"},
            "raw_content": content,
            "latency_s": round(latency, 2),
            "completion_tokens": int(completion.shape[-1]),
            "adapter": bool(args.adapter),
        })
        print(f"{item['id']} tokens={results[-1]['completion_tokens']} latency={latency:.1f}s", flush=True)
    Path(args.output).write_text(json.dumps(results, indent=2))
    print(f"wrote {args.output} n={len(results)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="HF adapter evaluation")
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--prompts", default="/mnt/scratch/adapter_prompts.json")
    parser.add_argument("--output", default="/mnt/scratch/adapter_generations.json")
    parser.add_argument("--corpus2", default="/tmp/orgpulse-corpus2")
    parser.add_argument("--base-model", default="Qwen/Qwen3-Coder-30B-A3B-Instruct")
    parser.add_argument("--adapter", default=None)
    parser.add_argument("--max-new-tokens", type=int, default=2048)
    args = parser.parse_args(argv)
    if args.prepare:
        prompts = prepare_prompts(Path(args.corpus2))
        Path(args.prompts).write_text(json.dumps(prompts, indent=2))
        print(f"prepared {len(prompts)} prompts -> {args.prompts}")
        return 0
    return generate(args)


if __name__ == "__main__":
    raise SystemExit(main())
