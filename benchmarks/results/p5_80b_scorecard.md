# P5-01 Four-Mode Scorecard (synthetic_sfdx, MI300X run)

Generated: 2026-12-19T07:23:19.675891+00:00 from eval generated 2026-12-19T04:08:50.682358+00:00.

S1 to S4 share target_sobject=Opportunity, so Opportunity-level combined runs evaluate the unified Opportunity subgraph (identical per-target prompts across S1-S4). S5 is the Account clean control (0 findings expected).

| Mode | S1-S4 detected | Category recall | S5 false positives | Schema valid | VERIFIED | PARTIAL | REJECTED |
|---|---|---|---|---|---|---|---|
| deterministic | 3/4 (75.0%) | 50.0% | 0 | n/a | 100.0% (4/4) | n/a | n/a |
| llm_only | 4/4 (100.0%) | 50.0% | 1 | 100.0% | 94.4% (17/18) | 0.0% | 5.6% |
| combined | 3/4 (75.0%) | 25.0% | 2 | 100.0% | 93.3% (14/15) | 6.7% | 0.0% |
| combined_verified | 3/4 (75.0%) | 25.0% | 2 | 100.0% | 93.3% (14/15) | 6.7% | 0.0% |

Per-scenario detection (category / component):

| Scenario | deterministic | llm_only | combined | combined_verified |
|---|---|---|---|---|
| S1 | n/n (n=0) | Y/Y (n=5) | n/n (n=3) | n/n (n=3) |
| S2 | Y/Y (n=3) | Y/Y (n=3) | Y/Y (n=3) | Y/Y (n=3) |
| S3 | n/Y (n=1) | n/Y (n=4) | n/Y (n=4) | n/Y (n=4) |
| S4 | Y/Y (n=2) | n/Y (n=5) | n/Y (n=3) | n/Y (n=3) |
| S5 | n/n (n=0) | n/n (n=1) | n/n (n=2) | n/n (n=2) |

Deterministic S5 false positives = 0; llm_only and combined S5 findings are detailed in the summary JSON (s5_findings_detail).

ROCm performance (from p5_eval_80b.json metrics):

- llm_only: calls=5 prompt_tokens=11340 completion_tokens=6457 latency_total=97.85s latency_max=28.52s decode_tok/s mean=69.4 range=64.7-84.5 ttft=n/a (non-streaming)
- combined: calls=5 prompt_tokens=19499 completion_tokens=4464 latency_total=76.69s latency_max=19.56s decode_tok/s mean=60.6 range=56.2-76.9 ttft=n/a (non-streaming)
- Prefix cache hit rate max=75.5% last=70.5%; generation throughput max=189.8 tok/s
- VRAM pre: amd-smi 173411/196288 MB, rocm-smi used=181.8 GB
- VRAM post: amd-smi 173644/196288 MB, rocm-smi used=182.1 GB

Notes:

- S1-S4 share target_sobject=Opportunity, so Opportunity-level combined runs evaluate the unified Opportunity subgraph; per-target prompts are identical across S1-S4.
- Detected means expected category hit (documented alias map) OR expected component file hit via affected/cited/dependency_path ids.
- Schema validity is conditioned on runner completion: run_structured_audit Pydantic-validates every response, so recorded calls are valid by construction (5/5 per LLM mode).
- Verifier verdicts for llm_only and combined are recomputed offline by this scorer; combined_verified verdicts in the eval file were cross-checked against recomputation.
- TTFT is unmeasured because the runner is non-streaming (ttft_s None by design).
