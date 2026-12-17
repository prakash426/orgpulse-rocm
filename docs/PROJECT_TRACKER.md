**Security Notice:** This file is version-controlled for a public repository. NEVER record IP addresses, org IDs, usernames, tokens, credentials, or confidential metadata here.

## 1. Project Identity & Approved Baseline
- **Project Name:** OrgPulse (`orgpulse-rocm`)
- **Tagline:** Understand your org. Anticipate the impact.
- **License:** Apache-2.0
- **Local Dev Machine:** Apple MacBook Air M4 (16 GB unified memory, macOS)
- **GPU Environment:** AMD Developer Cloud — 1x MI300X (192 GB HBM3), ROCm + vLLM
- **Primary Verified Model:** `Qwen/Qwen3-Coder-30B-A3B-Instruct` (BF16, validated in `P1-01`)
- **MVP Scope (Option B):** 5 metadata types (`Fields/Roll-Ups`, `Validation Rules`, `Flows`, `Apex Triggers/Classes`, `Workflow Rules`), Python size-guarded parser + deterministic rules + NetworkX dependency graph + dependency-bounded prompt packer + SSH-tunneled MI300X vLLM + deterministic citation verifier + Streamlit dashboard + 5-scenario ground-truth evaluation.
- **Data Policy:** Synthetic/mock SFDX fixtures and permissive OSS metadata only. Zero PII, PHI, or proprietary org data.
- **Submission Target:** AMD AI Developer Program Showcase (`ai_dev_program@amd.com` & Developer Portal) — no fixed Dec 18 contest cutoff, **but $100 AMD GPU credits expire Dec 18, 2026** (treat **Dec 17, 5:30 PM CST** as hard deadline for all GPU execution).

---

## 2. Master Task Board (Notion Sync Table)

| Task ID | Phase | Title | Status | Priority | Est. Hrs | GPU Hrs | Env | Dependencies | Acceptance Criteria |
| :--- | :--- | :--- | :--- | :---: | :---: | :---: | :--- | :--- | :--- |
| **P0-01** | P0 | Local Env Check, Workspace & Tracker Init | DONE | P0 | 0.5 | 0.0 | Mac M4 | None | `git`, `python3`, `sf`, SSH key verified; On-Demand vs Spot verified; tracker created |
| **P1-01** | P1 | MI300X Provision, vLLM & Model Feasibility Gate | DONE | P0 | 1.5 | 1.0 | MI300X + Mac | P0-01 | SSH tunnel `127.0.0.1:8000` returns valid Pydantic JSON; droplet destroyed after test |
| **P2-01** | P2 | Public GitHub Repo, Security Controls & License | DONE | P0 | 0.75 | 0.0 | Mac M4 + GitHub | P0-01 | `LICENSE`, `SECURITY.md`, `.gitignore`, `.env.example`, secret-scan check pass locally; public push only after explicit approval |
| **P2-02** | P2 | 5-Scenario Synthetic SFDX Fixture & Dev Org Test | DONE | P0 | 1.75 | 0.0 | Mac M4 + Dev Org | P2-01 | 5 labeled fault scenarios built; `sf project deploy/retrieve` verified in clean Dev Org |
| **P3-01** | P3 | Size-Guarded XML/Apex Parser & Static Rules | DONE | P0 | 1.25 | 0.0 | Mac M4 | P2-02 | Safe XML parsing (`defusedxml` + size cap) + deterministic rule baseline passing `pytest` |
| **P3-02** | P3 | NetworkX Dependency Graph & Execution Tagging | DONE | P0 | 1.25 | 0.0 | Mac M4 | P3-01 | Typed graph separates `STATIC_VERIFIED` vs `INFERRED` edges; unit tests pass |
| **P4-01** | P4 | Context Packer, vLLM Client & Evidence Verifier | IN PROGRESS | P0 | 1.5 | 1.0 | MI300X + Mac | P1-01, P3-02 | All 5 scenarios run end-to-end; fabricated citation trap caught as `UNVERIFIED` |
| **P5-01** | P5 | 4-Way Eval, ROCm Benchmarks & Final GPU Cleanup | TODO | P0 | 1.0 | 1.0 | MI300X + Mac | P4-01 | Det vs LLM vs Combined vs Verified metrics + `rocm-smi` CSV saved; GPU destroyed |
| **P6-01** | P6 | Streamlit Dashboard (Graph + Cards + Export) | TODO | P1 | 2.0 | 0.0 | Mac M4 | P4-01 | Interactive dependency graph, verified risk cards, comparison view & JSON/MD export |
| **P6-02** | P6 | Demo Video, README, Security Review & AMD Submit | TODO | P0 | 1.5 | 0.0 | Mac M4 | P5-01, P6-01 | Reproducible docs, limitations, demo video & submission email to `ai_dev_program@amd.com` |
| **BUF-01** | Buffer | Contingency Reserve (~15–20% across Dec 16–18) | RESERVED | — | 2.0 | 1.0 | All | — | Absorbs ROCm image/model fallback, parser edge cases, or re-runs |

---

## 3. Architecture Decisions
- **ADR-001 (Scope & Schedule):** Option B locked (5 metadata types, local deterministic engine + SSH-tunneled MI300X inference + verifier). All GPU tasks (`P1-01`, `P4-01`, `P5-01`) compressed into Dec 16–17 ahead of the Dec 18 GPU credit expiry.
- **ADR-002 (License):** Apache-2.0 selected; avoids AGPL-3.0 third-party Flow scanners (`lightning-flow-scanner-app`) by writing clean local Python XML checks.
- **ADR-003 (Network & Security):** Inference runs over encrypted SSH local port forwarding (`-L 8000:127.0.0.1:8000`); never bound to `0.0.0.0`. Documented accurately as SSH-tunneled cloud inference (not air-gapped).

---

## 4. GPU Credit & Runtime Ledger
- **Starting Balance:** `$100.00 USD` (Expires: Dec 18, 2026)
- **Remaining Balance (owner-verified Dec 16, 2026):** `$99.32 USD`
- **Verified Pricing:** `$1.99/hr` On-Demand, owner-verified in AMD Console Dec 16, 2026 (droplet `gpu-mi300x1-192gb-devcloud`, region `atl1`, confirmed removed with `0 active droplets`). The earlier `$0.99/hr` tracker observation is superseded.
- **Hard Target to Complete All GPU Runs:** Dec 17, 2026, 5:30 PM CST

| Session | Date (CST) | Instance | Active Hrs | Est. Cost | Cumulative Est. | Status | Cleanup Verified? |
| :--- | :--- | :--- | :---: | :---: | :---: | :--- | :--- |
| S1-P1 | Dec 16 | MI300X 1x192GB | 0.4 | ~$0.68 | ~$0.68 | Completed | Destroyed/0 active confirmed |

---

## 5. Risks & Mitigations
- **R-01 (High):** Dec 18 GPU credit expiry compresses all GPU work into Dec 16–17. *Mitigation:* `P1-01` completed Dec 16; remaining GPU tasks (`P4-01`, `P5-01`) scheduled before the Dec 17 evening CST deadline.
- **R-02 (Medium):** AMD Developer Cloud MI300X capacity limits during peak demand. *Mitigation:* `P1-01` was run immediately after `P0-01`; keep later GPU sessions short and destroy droplets promptly.
- **R-03 (Medium):** Large model download/boot overhead or Spot preemption. *Mitigation:* Use On-Demand only; validated `Qwen/Qwen3-Coder-30B-A3B-Instruct` BF16 in `P1-01`.
- **R-04 (Medium):** Python 3.15.2 wheel availability for compiled dependencies. *Mitigation:* Binary-only install gate in `P2-01`; fallback to an available Python 3.12/3.13 interpreter, never source builds.

---

## 6. Deferred Post-Submission Roadmap
- LWC / FlexiPages, Permission Sets / FLS matrices, Platform Events, Approval Processes.
- Full Agentforce (`GenAiFunction` / `GenAiPlugin` / `AiAuthoringBundle`) readiness scoring.
- Live OAuth org-picker UI wizard and automated PR generation & Apex unit-test execution loops.
- Microservices, external databases, or multi-agent orchestration frameworks.

---

## 7. Session Handoff Log (Latest Update First)
### Session 1 — Dec 16, 2026 (CST)
- **Completed:** `P0-01` DONE (local env verified, tracker created). `P1-01` DONE and verified: MI300X with `vllm 0.27.1+rocm723`, ROCm `7.14.0`, `Qwen/Qwen3-Coder-30B-A3B-Instruct` BF16, valid structured JSON in 1.0s post-warmup over the SSH tunnel (~0.4 GPU hrs / ~$0.80). `P2-01` Step 0 DONE: tracker synced cleanly (`P0-01`/`P1-01` DONE, `P2-01` IN PROGRESS, ledger row `S1-P1` recorded, corrupted duplicate fragments in Sections 3–7 repaired).
- **Completed:** `P2-01` DONE. Public repo https://github.com/prakash426/orgpulse-rocm created and pushed after explicit approval (initial commit `b6f2eaf`), URL verified. Step 1 DONE: `.venv` on Python 3.15.2 (pip 26.3.1), binary-only (`--only-binary=:all:`) install PASS for `defusedxml`, `networkx`, `openai`, `pydantic`, `pytest`, `streamlit`, `pyvis` including cp315 wheels; no Python 3.12 fallback or streamlit drop needed, no source builds. Step 2 DONE: `.gitignore`, `.env.example`, `LICENSE` (Apache-2.0 text verified), `SECURITY.md`. Step 3 DONE: `scripts/`, `src/orgpulse/`, `tests/`, `benchmarks/results/` created; `scripts/secret_scan.py` and executable `.git/hooks/pre-commit` installed. Step 4 local DONE: starter `README.md`, staged with no `.venv`/`.env`/`.sf`/`.sfdx`/keys, secret scan clean, local commit `chore: initial repo foundation, security controls and tracker` (hash reported at the approval gate). No GPU work, no Salesforce fixtures in this task.
- **Completed:** `P2-02` Steps 1 to 4 DONE locally (uncommitted, awaiting the Step 5 gate). Step 1: `requirements.txt` frozen (66 lines, closes `Results.md` Q11 locally) and root `sfdx-project.json` created (`fixtures/synthetic_sfdx`, API 62.0). Step 2: synthetic SFDX fixture built, 21 files (16 XML including 3 object-meta parents, 2 triggers, 2 classes, `expected_manifest.json`) covering all 5 MVP types across Account, Opportunity, and OpportunityLineItem for scenarios S1 to S5 with expected components, edges, risk categories, severities, and forbidden false positive components. Step 3: held-out dreamhouse-lwc slice copied to `fixtures/oss_dreamhouse/` (58 files, 48 XML: objects 38, flows 1, classes 18 files, plus Apache-2.0 `LICENSE`; no triggers directory exists in the dreamhouse source; LWC/data not copied; `/tmp` clone removed). Step 4: `tests/test_fixtures.py` added; `pytest -v` result 2 passed; secret scan clean, 91 files checked after Step 5 pruning (88 before deploy). Step 5 DONE on the owner-selected Dev Edition org: dry-run validation and real deploy both succeeded at 18/18 components, retrieve round trip succeeded, then 116 retrieved extra standard-object files were pruned and merged pre-existing workflow entries were removed by restoring the authored workflow and object-meta files, leaving only authored synthetic components; a final dry-run on the kept set succeeded at 18/18. No `P3`/`P4`/`P6` code written and no GPU or org deploy touched in `P2-02`.
- **Completed:** `P3-01` DONE locally (uncommitted, awaiting the Step 5 commit/push approval gate) plus Step 1 `G1` closure. Parser package created in `src/orgpulse/parser/` (`models.py`, `metadata_parser.py` with 2 MB gate before parsing and strict `defusedxml`, `static_rules.py` DET-001 to DET-005 with verbatim line quotes). Observed parse counts: synthetic 13 components all OK (ObjectField 4, RollUpSummary 1, ValidationRule 1, Flow 2, Trigger 2, ApexClass 2, WorkflowRule 1); `oss_dreamhouse` 42 components all OK with zero ERROR (ObjectField 32, Flow 1, ApexClass 9). Observed synthetic findings (4): `DET-001` CRITICAL on `Apex:OpportunityTriggerHandler`, `DET-002` HIGH on `Apex:OpportunityTriggerHandler` and on `Trigger:OpportunityTrigger`, `DET-003` HIGH on `WorkflowRule:Opportunity.Sync_On_Stage_Change`; zero findings on the S5 clean (`AccountTrigger`, `AccountTriggerHandler`). Tests: `tests/test_parser.py` added (size gate, XXE and entity expansion blocked, before-save step 3 mapping, synthetic types/steps, static rules with quote-in-raw assertions, OSS smoke); full suite observed 8 passed. No `P3-02` graph, `P4` vLLM/verifier, `P6` UI, or GPU work performed.
- **Completed:** `P3-02` DONE and pushed (commit `c47eb6a`) after owner approval. Dependency graph package in `src/orgpulse/graph/` (`dependency_graph.py` with `build_dependency_graph`, `extract_sobject_subgraph`, `graph_stats`, `export_graph_json`; typed `nx.DiGraph` with SObject hubs and `STATIC_VERIFIED` vs `INFERRED` edges carrying evidence strings). Observed synthetic graph: 16 nodes (13 components + 3 hubs), 36 edges (21 `STATIC_VERIFIED`, 15 `INFERRED`). Observed `oss_dreamhouse` graph: 52 nodes (42 components + 10 hubs), 72 edges (55 `STATIC_VERIFIED`, 17 `INFERRED`), closing `Q7` counts for these slices in `docs/Results.md`. Tests: `tests/test_graph.py` added (S1 to S4 paths, dynamic Apex `INFERRED` edges, subgraph save-order timeline, dreamhouse JSON round trip); full suite observed 16 passed; secret scan clean, 103 files checked. No `P4` packer/vLLM/verifier, `P6` UI, or GPU work performed.
- **Completed:** `P4-01` Part A IN PROGRESS locally (uncommitted, awaiting the Part A commit approval gate; Part B GPU run not started). Local implementation in `src/orgpulse/llm/` (`context_packer.py` with `PackedContext`, `build_llm_only_context`, `build_combined_context` consuming `extract_sobject_subgraph` at max_hops 2 with the component_id/file_path/RollUpSummary alias bridge and strict `UNTRUSTED_METADATA` delimiters; `vllm_client.py` with strict `AuditFinding`/`OrgPulseAuditResponse`/`InferenceMetrics` schemas, env config defaults, `warmup_vllm`, `run_structured_audit` via `openai.OpenAI` json_schema) and `src/orgpulse/verifier/` (`evidence_verifier.py` four-check verifier: existence, dependency path, component-bound verbatim quote with EXACT/WHITESPACE_NORMALIZED/NOT_FOUND, verdict). Offline tests in `tests/test_pipeline_offline.py`: combined Opportunity context includes `RollUpSummary:Opportunity.Total_Discounted_Lines__c` XML source, edge counts (slice STATIC_VERIFIED 17, INFERRED 14) and delimiters, approx_tokens 4274 (llm_only 2457); injection text stays inside delimiters; verifier trap suite passes (valid VERIFIED; fabricated component, paraphrased quote, and cross-file quote UNVERIFIED_REJECTED; unsupported path PARTIAL_UNSUPPORTED_PATH); fake-client structured audit passes with zero network calls. Full suite observed 26 passed; secret scan clean, 109 files checked. No GPU droplet provisioned, no remote endpoint called, no `P6` UI built.
- **Blockers / Gates:** `G1` console evidence owner-verified and closed Dec 16, 2026: droplet `gpu-mi300x1-192gb-devcloud` (`atl1`) removed with `0 active droplets`, `P1-01` billed $0.68 USD (about 20 min at $1.99/hr), remaining balance $99.32 USD. `P2-02` Step 5 gate completed on the owner-selected Dev Edition org (no org identifiers recorded here). `docs/Results.md` is committed together with `P2-02`.
- **Next Action:** Await approval to commit `P4-01` Part A and proceed to the combined `P4-01` Part B plus `P5-01` MI300X GPU run. No droplet provisioning, remote call, or `P6` work before that approval. Note: the `P3-02` task text listed Opportunity subgraph timeline steps `[4, 5, 8, 10, 14, 16]`; observed distinct steps are `[5, 8, 10, 14, 16]` because no step 4 component attaches to Opportunity (see the `P3-02` entry in `docs/Results.md`).
