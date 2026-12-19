# P5-01 Four-Mode Scorecard (synthetic_sfdx, MI300X run)

Generated: 2026-12-19T07:23:19.658423+00:00 from eval generated 2026-12-17T22:15:11.189567+00:00.

S1 to S4 share target_sobject=Opportunity, so Opportunity-level combined runs evaluate the unified Opportunity subgraph (identical per-target prompts across S1-S4). S5 is the Account clean control (0 findings expected).

| Mode | S1-S4 detected | Category recall | S5 false positives | Schema valid | VERIFIED | PARTIAL | REJECTED |
|---|---|---|---|---|---|---|---|
| deterministic | 3/4 (75.0%) | 50.0% | 0 | n/a | 100.0% (4/4) | n/a | n/a |
| llm_only | 3/4 (75.0%) | 50.0% | 2 | 100.0% | 66.7% (8/12) | 16.7% | 16.7% |
| combined | 3/4 (75.0%) | 25.0% | 2 | 100.0% | 100.0% (15/15) | 0.0% | 0.0% |
| combined_verified | 3/4 (75.0%) | 25.0% | 2 | 100.0% | 100.0% (15/15) | 0.0% | 0.0% |

Per-scenario detection (category / component):

| Scenario | deterministic | llm_only | combined | combined_verified |
|---|---|---|---|---|
| S1 | n/n (n=0) | n/n (n=1) | n/n (n=3) | n/n (n=3) |
| S2 | Y/Y (n=3) | Y/Y (n=4) | Y/Y (n=3) | Y/Y (n=3) |
| S3 | n/Y (n=1) | n/Y (n=1) | n/Y (n=4) | n/Y (n=4) |
| S4 | Y/Y (n=2) | Y/Y (n=4) | n/Y (n=3) | n/Y (n=3) |
| S5 | n/n (n=0) | n/Y (n=2) | n/n (n=2) | n/n (n=2) |

Deterministic S5 false positives = 0; llm_only and combined S5 findings are detailed in the summary JSON (s5_findings_detail).

ROCm performance (from p5_eval.json metrics):

- llm_only: calls=5 prompt_tokens=11340 completion_tokens=4585 latency_total=25.38s latency_max=9.33s decode_tok/s mean=175.9 range=131.7-191.2 ttft=n/a (non-streaming)
- combined: calls=5 prompt_tokens=19499 completion_tokens=4317 latency_total=23.39s latency_max=5.41s decode_tok/s mean=183.8 range=175.0-188.1 ttft=n/a (non-streaming)
- Prefix cache hit rate max=75.5% last=70.5%; generation throughput max=189.8 tok/s
- VRAM pre: amd-smi 173411/196288 MB, rocm-smi used=181.8 GB
- VRAM post: amd-smi 173644/196288 MB, rocm-smi used=182.1 GB

Notes:

- S1-S4 share target_sobject=Opportunity, so Opportunity-level combined runs evaluate the unified Opportunity subgraph; per-target prompts are identical across S1-S4.
- Detected means expected category hit (documented alias map) OR expected component file hit via affected/cited/dependency_path ids.
- Schema validity is conditioned on runner completion: run_structured_audit Pydantic-validates every response, so recorded calls are valid by construction (5/5 per LLM mode).
- Verifier verdicts for llm_only and combined are recomputed offline by this scorer; combined_verified verdicts in the eval file were cross-checked against recomputation.
- TTFT is unmeasured because the runner is non-streaming (ttft_s None by design).
