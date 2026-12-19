# OrgPulse ROCm — AMD AI Developer Program Submission

To: ai_dev_program@amd.com
Subject: OrgPulse ROCm: verified Salesforce impact analysis on MI300X (ROCm/vLLM)

## One-line summary

OrgPulse finds cross-component knock-on effects in Salesforce orgs before a change ships, by combining deterministic metadata analysis with a typed save-order dependency graph and quote-verified LLM audits served on AMD Instinct MI300X with ROCm and vLLM.

## Demo video

[INSERT DEMO VIDEO LINK]

## Repository

https://github.com/prakash426/orgpulse-rocm (Apache-2.0; see NOTICE for third-party attributions)

Quickstart: `pip install -e .`, then `streamlit run app.py` or `python -m orgpulse scan <folder>`. The deterministic pipeline runs fully offline at $0; GPU inference is optional and self-hosted.

## Why MI300X matters here (measured, not claimed)

The same audit workloads were measured on a 16 GB unified-memory laptop and on MI300X (192 GB HBM). Files in `benchmarks/results/` back every figure.

1. **Model size gate.** Qwen3-Coder-30B-A3B-Instruct (61 GB BF16 weights) and Qwen3-Coder-Next-FP8 (80.3 GB weights) cannot load at all on 16 GB. Both were served on MI300X via vLLM-ROCm. Source: `mac_16gb_baseline.json` records the local failure modes (1.09 tok/s decode for an 8B Q4 model, suspected truncation at 32K tokens: 32,788 sent, 2,050 reported).
2. **Context scaling.** Streaming TTFT grew 1.15 s (4K) to 12.04 s (100K) while decode held 190.0 to 123.7 tok/s post-TTFT, all schema-valid (`scaling_live_results_30b.json`). The 80B FP8 model showed the same shape at lower decode rates (58.4 down to 6.8 tok/s at the largest rungs).
3. **Batch throughput.** A 16-worker corpus audit produced 3,027.7 tok/s aggregate throughput (378.7 tok/s completion) in 21.0 s wall for 13 slices (`corpus_audit.json`), the regime where datacenter GPUs earn their keep over laptop inference.
4. **Power.** On-card sampling during the V2 suite recorded 538 W peak against about 179 W idle (`v2_gpu_power_samples.txt`), making the decode phase the measurable work period.
5. **Decode speed.** 30B combined audits decoded at 183.8 tok/s mean on MI300X versus 1.09 tok/s for the local 8B model on the comparable prompt (`p5_summary.json` vs `mac_16gb_baseline.json`).

## What the GPU runs proved

- V2 nine-use-case suite on the MI300X: 14/14 schema-valid structured responses, 48/54 citations verified verbatim inside the cited file (88.9 percent), decode 187 to 193 tok/s, peak 538 W. The 48 verified items form `v2_sft_corpus.jsonl`.
- Four-mode evaluation (deterministic, llm-only, combined, combined-verified) on a fault-injected synthetic org for both the 30B and 80B models, with offline-recomputed verifier verdicts (`p5_scorecard.md`, `p5_80b_scorecard.md`).
- Held-out Dreamhouse LLM evaluation with verifier verdicts, including caught fabricated quotes on the 80B run.
- A LoRA fine-tune (about 1B trainable parameters, 1,613 deterministic-teacher examples) evaluated offline. The vLLM fused-MoE stack used here cannot load PEFT experts live (documented honestly as F7 in the results register), so the adapter is presented as offline evidence with its failures included, never as a live model.

## Hardware and software used

- AMD Instinct MI300X (192 GB), AMD Developer Cloud, ROCm container image `vllm/vllm-openai-rocm@sha256:bb44b39aea26798cce43030a98bf48efd0322ca7147367db86e38b96bd80f0e7`, vLLM serving Qwen3-Coder models at 131,072 context with prefix caching, pinned ROCm runtime environment variables recorded in the results logs.
- Local control: Apple MacBook Air M4, 16 GB unified memory, Ollama llama3.1 8B Q4_K_M.

Total programme GPU spend: [INSERT FINAL CONSOLE TOTAL]

## Honest limitations (also in README)

Deterministic rules report 0 findings on the clean control org while LLM modes still raise 1 to 2; the verifier proves quotes and graph paths, not severity judgement. Unused-metadata detection is static-only. CPQ managed-package rules and organisation sharing state are outside metadata XML and are out of scope by design. These boundaries are documented in the tracker gaps G9, G11, G13 and in the README.
