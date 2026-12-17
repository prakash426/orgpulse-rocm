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
| **P2-01** | P2 | Public GitHub Repo, Security Controls & License | IN PROGRESS | P0 | 0.75 | 0.0 | Mac M4 + GitHub | P0-01 | `LICENSE`, `SECURITY.md`, `.gitignore`, `.env.example`, secret-scan check pass locally; public push only after explicit approval |
| **P2-02** | P2 | 5-Scenario Synthetic SFDX Fixture & Dev Org Test | TODO | P0 | 1.75 | 0.0 | Mac M4 + Dev Org | P2-01 | 5 labeled fault scenarios built; `sf project deploy/retrieve` verified in clean Dev Org |
| **P3-01** | P3 | Size-Guarded XML/Apex Parser & Static Rules | TODO | P0 | 1.25 | 0.0 | Mac M4 | P2-02 | Safe XML parsing (`defusedxml` + size cap) + deterministic rule baseline passing `pytest` |
| **P3-02** | P3 | NetworkX Dependency Graph & Execution Tagging | TODO | P0 | 1.25 | 0.0 | Mac M4 | P3-01 | Typed graph separates `STATIC_VERIFIED` vs `INFERRED` edges; unit tests pass |
| **P4-01** | P4 | Context Packer, vLLM Client & Evidence Verifier | TODO | P0 | 1.5 | 1.0 | MI300X + Mac | P1-01, P3-02 | All 5 scenarios run end-to-end; fabricated citation trap caught as `UNVERIFIED` |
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
- **Verified Pricing:** `$1.99/hr` On-Demand per `docs/Agent.md`; console recheck still pending (tracker previously noted a `$0.99/hr` observation)
- **Hard Target to Complete All GPU Runs:** Dec 17, 2026, 5:30 PM CST

| Session | Date (CST) | Instance | Active Hrs | Est. Cost | Cumulative Est. | Status | Cleanup Verified? |
| :--- | :--- | :--- | :---: | :---: | :---: | :--- | :--- |
| S1-P1 | Dec 16 | MI300X 1x192GB | 0.4 | ~$0.80 | ~$0.80 | Completed | Pending console confirm |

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
- **In Progress:** `P2-01` local steps complete, awaiting the public push approval gate. Step 1 DONE: `.venv` on Python 3.15.2 (pip 26.3.1), binary-only (`--only-binary=:all:`) install PASS for `defusedxml`, `networkx`, `openai`, `pydantic`, `pytest`, `streamlit`, `pyvis` including cp315 wheels; no Python 3.12 fallback or streamlit drop needed, no source builds. Step 2 DONE: `.gitignore`, `.env.example`, `LICENSE` (Apache-2.0 text verified), `SECURITY.md`. Step 3 DONE: `scripts/`, `src/orgpulse/`, `tests/`, `benchmarks/results/` created; `scripts/secret_scan.py` and executable `.git/hooks/pre-commit` installed. Step 4 local DONE: starter `README.md`, staged with no `.venv`/`.env`/`.sf`/`.sfdx`/keys, secret scan clean, local commit `chore: initial repo foundation, security controls and tracker` (hash reported at the approval gate). No GPU work, no Salesforce fixtures in this task.
- **Blockers / Gates:** Console confirmation still pending for `P1-01` droplet destroyed (`0 active droplets`) and remaining credit balance. Public GitHub repo creation/push requires explicit user approval; `P2-01` stays IN PROGRESS until the public repo exists and its URL is verified.
- **Next Action:** On user approval, create the public `orgpulse-rocm` repo and push, verify the repo URL, then mark `P2-01` DONE here. `P2-02` remains TODO and not started.
