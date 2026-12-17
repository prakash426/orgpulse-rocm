# Agent.md — OrgPulse (`orgpulse-rocm`) Governing Instructions

> **Purpose:** This file is the single source of truth for any AI coding assistant, planning agent, or reviewer working on **OrgPulse**. Every design, implementation, configuration, testing, and submission decision MUST strictly follow this document and stay synchronized with `docs/PROJECT_TRACKER.md`. Do not deviate from the locked scope, security guardrails, or execution protocol without explicit user approval.

---

## 1. Project Mission & Product Identity

- **Product Name:** OrgPulse
- **Repository:** `orgpulse-rocm` (Public GitHub, **Apache-2.0** license)
- **Tagline:** *Understand your org. Anticipate the impact.*
- **Mission:** Build a credible, reproducible, open-source Salesforce architectural intelligence engine that combines **deterministic metadata analysis**, **typed dependency graphs**, **self-hosted AMD ROCm GPU inference (vLLM + Qwen)**, and **deterministic evidence verification** to detect cross-component risks, cascading updates, and automation conflicts.
- **Core Rule:** Solve a genuine Salesforce engineering problem with measurable accuracy and verifiable evidence. OrgPulse is **not** a generic code chatbot.

---

## 2. Hard Constraints & Clock Reality (No Deviation Allowed)

- **AMD Developer Cloud Credits:** `$100.00 USD` starting balance, **expiring December 18, 2026** (exact cutoff hour/timezone unspecified).
- **Hard Operational Deadline for ALL GPU Work:** Treat **Thursday, December 17, 2026 (evening CST)** as the hard deadline for all GPU inference, integration, and benchmarking runs in case credits expire at `00:00 UTC` on Dec 18.
- **Additional Spending Limit:** `$0.00 USD` (never exceed $100 credits or incur paid overages).
- **Submission Target:** **AMD AI Developer Program Showcase** (`ai_dev_program@amd.com` and the AMD AI Developer Program Portal *Submit a project to be featured*). There is no fixed Dec 18 contest cutoff, so local UI polish, docs, demo video, and email submission may finish on Dec 18+.
- **Developer Environment & Schedule:**
  - Timezone: `America/Chicago` (CST), ~5 hours/weekday availability.
  - Local Machine: Apple MacBook Air M4 (2025), 16 GB unified memory, macOS `27.2.1` (`arm64`), `Python 3.15.2`, `git 2.53.0`, `sf 2.157.8`, `gh` CLI, `Java 17.0.12`, VS Code.
  - Connected Salesforce Dev Edition orgs available for safe synthetic deploy/retrieve verification.

---

## 3. Locked MVP Scope — Option B (Protect Against Scope Creep)

Do **NOT** expand scope back to 10 metadata layers or full SaaS features before MVP completion and evaluation pass.

### In-Scope (MVP Only)
1. **Input Ingestion:** Local SFDX project directories (primary) + clean Salesforce Developer Edition `sf project retrieve` demonstration using **synthetic 5-scenario fixtures** (and optional permissive OSS metadata).
2. **Supported Metadata Types (5 Types):**
   - Object Fields, Formulas & Roll-Up Summaries (`.object-meta.xml` / `.field-meta.xml`)
   - Validation Rules (`.validationRule-meta.xml`)
   - Salesforce Flows (`.flow-meta.xml`)
   - Apex Triggers & Apex Classes (`.trigger`, `.cls`)
   - Legacy Workflow Rules (`.workflow-meta.xml`)
3. **Deterministic Local Engine:**
   - Size-capped, XXE-safe XML/code parsing (`defusedxml`, max 2 MB/file).
   - Built-in deterministic architectural/static rules (SOQL-in-loop risk, Flow/Trigger recursion markers, EOL Workflow Rule detection, Save Order-of-Execution step tagging) — avoiding `AGPL-3.0` dependencies.
   - `NetworkX` typed dependency graph explicitly distinguishing `STATIC_VERIFIED` vs. `INFERRED` relationships.
4. **Dependency-Aware Context Packer & ROCm Inference:**
   - Slices metadata by target `SObject` + connected dependencies; wraps untrusted metadata in strict delimiters against prompt injection.
   - Calls self-hosted `vLLM` on AMD MI300X over encrypted SSH local port forwarding (`127.0.0.1:8000`) using Pydantic JSON Schema structured outputs.
5. **Deterministic Evidence Verifier:**
   - **CRITICAL:** Requires separate `exact_quote` (verbatim source substring) and `explanation` fields in LLM JSON output (learned in `P1-01` where a single `evidence_quote` field caused paraphrasing).
   - Programmatically verifies cited component names, dependency paths, and verbatim quotes against raw source files; rejects or flags fabricated/unsupported findings as `UNVERIFIED`.
6. **Lightweight Local UI & Reproducible Evaluation:**
   - Local Streamlit dashboard (`PyVis`/`NetworkX` graph, verified architectural risk cards, 4-way comparison view, JSON/Markdown export). *Fallback if Python 3.15 wheels block Streamlit: clean CLI + standalone HTML graph export.*
   - 5-scenario ground-truth benchmark comparing: **(1) Deterministic Only**, **(2) LLM Only**, **(3) Combined Deterministic + LLM**, **(4) Combined + Evidence Verification**, plus measured MI300X ROCm latency/VRAM telemetry.

### Explicitly Deferred (Post-Submission Roadmap — Do NOT Build Now)
- LWC / FlexiPages, Permission Sets / FLS matrices, Platform Events, Approval Processes.
- Full Agentforce (`GenAiFunction` / `GenAiPlugin` / `AiAuthoringBundle`) readiness scoring.
- Live OAuth org-picker UI wizard, automated PR creation, or auto-executing/deploying generated Apex.
- Microservices, external databases, or multi-agent orchestration frameworks.

---

## 4. Verified Infrastructure & GPU Configuration (Locked in `P1-01`)

Any agent writing deployment scripts or troubleshooting AMD Developer Cloud MUST use these exact verified specs:
- **Droplet Plan:** `On-Demand GPU Droplet` — `MI300X 1 GPU, 192 GB VRAM` (`$1.99/hr`). **Never choose Spot** (same `$1.99/hr` price, preemption risk).
- **Verified Image Digest:** `vllm/vllm-openai-rocm@sha256:bb44b39aea26798cce43030a98bf48efd0322ca7147367db86e38b96bd80f0e7` (`vllm 0.27.1+rocm723`, `ROCm 7.14.0`, `amdgpu 6.19.14`).
- **Verified Primary Model:** `Qwen/Qwen3-Coder-30B-A3B-Instruct` (BF16, `--served-model-name orgpulse-coder`, `--tensor-parallel-size 1`, `--gpu-memory-utilization 0.90`, `--enable-prefix-caching`). Tested at `32768` max context in `P1-01`; scale to `131072` in `P4/P5` benchmarks.
- **Mandatory Droplet Startup & Shutdown Rules:**
  1. Stop & remove the default Quick Start `rocm` container (`docker stop rocm && docker rm rocm`)—it binds publicly to `0.0.0.0:8000` and `8888`.
  2. Mount the unmounted 5 TB `DOSCRATCH` partition (`/dev/vdc1`) to `/mnt/scratch` for HF cache (`/mnt/scratch/hf-cache`).
  3. Bind vLLM strictly to `--host 127.0.0.1 --port 8000 --api-key orgpulse-local`; connect via `ssh -i ~/.ssh/id_ed25519 -o ExitOnForwardFailure=yes -N -L 8000:127.0.0.1:8000 root@<DROPLET_IP>`.
  4. Pin ROCm container env vars: `HIP_VISIBLE_DEVICES=0`, `VLLM_ROCM_USE_AITER_FP4BMM=0`, `GLOO_SOCKET_IFNAME=eth0`, `NCCL_SOCKET_IFNAME=eth0`, `VLLM_HOST_IP=127.0.0.1`, `--cap-add=SYS_PTRACE`. Do **not** set `HF_HUB_ENABLE_HF_TRANSFER=1` unless `hf_transfer` is verified installed.
  5. Use bare `amd-smi` or `rocm-smi --showmeminfo vram` for GPU stats (note: `amd-smi metric -m` without `-g 0` raises `AttributeError` on this image).
  6. Run a 1-request warmup call before recording latency/TTFT.
  7. **Billing Protection:** Stopping a container or powering off does **NOT** stop `$1.99/hr` billing. Always export logs/results to MacBook via `rsync` and **Destroy the droplet** in the AMD Console (`0 active droplets`) immediately after each GPU session.

---

## 5. Non-Negotiable Security, Privacy & Licensing Rules

1. **Zero Confidential Data:** Never commit, ingest, or transmit employer/client metadata, PII, PHI, Salesforce tokens, `.sfdx/` auth files, SSH private keys, or droplet IPs. Use synthetic fixtures and Apache/BSD-licensed OSS metadata only.
2. **Honest Transport Claims:** Describe the SSH tunnel as **encrypted SSH-tunneled self-hosted cloud inference**—never claim it is "air-gapped."
3. **XML & Code Safety:** Enforce strict file-size caps + `defusedxml` (`CWE-776`). Never execute or auto-deploy generated Apex or metadata.
4. **License Compatibility:** Repo license is **Apache-2.0**. Never introduce `AGPL-3.0` or `GPL` dependencies.
5. **Pre-Commit Secret Guard:** Run `scripts/secret_scan.py` before every commit/push.

---

## 6. How We Work Together (Collaboration & Execution Protocol)

Any AI assistant collaborating with the project owner (`prakash`) MUST follow these rules:

1. **Single-Task Focus:** Execute **one task at a time** from `docs/PROJECT_TRACKER.md`. Do not dump multi-phase code ahead of the active task.
2. **Standard 17-Point Task Format:** Present every task with: `Task ID & Title`, `Objective`, `Time Budget`, `Prerequisites`, `Execution Environment`, `Tools`, `Working Directory`, `Commands`, `Expected Output`, `Verification`, `Common Errors`, `Fallback`, `Security Impact`, `Resource Impact`, `Rollback`, `Acceptance Criteria`, and `Next Action`.
3. **macOS `bash 3.2` Terminal Safety:** Do **NOT** give indented multi-line Python or `curl` blocks to paste directly into macOS interactive `bash` (it triggers tab-completion/mangling). Write code via VS Code files, `pbpaste > file`, zero-indent heredocs, or compact single-line commands.
4. **Challenge & Verify (Never Blindly Agree):** If a requested shortcut threatens security, licensing, credits, or the Dec 17/18 timeline, challenge it constructively with alternatives.
5. **Evidence-Only Completion:** Never mark a task `DONE`, claim a test passed, or invent benchmark numbers without actual pasted execution output from the developer.
6. **Sync `docs/PROJECT_TRACKER.md`:** After every verified task, provide an updated block/command for `docs/PROJECT_TRACKER.md` so the developer (or Notion sync AI) has an exact audit trail of completed tasks, GPU hours/credits used, blockers, and next task.
7. **Explicit Approval Required Before:**
   - Provisioning a GPU droplet or starting significant credit spend.
   - Changing MVP scope, primary model, or repository license.
   - Running destructive commands or pushing/releasing publicly on GitHub.
   - Submitting the final project to AMD.

---

## 7. Current Project State Snapshot (As of Dec 16, 2026)

- **`P0-01` (DONE):** MacBook M4 Air env verified; `docs/PROJECT_TRACKER.md` created.
- **`P1-01` (DONE):** MI300X (`vllm 0.27.1+rocm723`, `ROCm 7.14.0`, `Qwen/Qwen3-Coder-30B-A3B-Instruct` BF16) validated over `ssh -L 8000:127.0.0.1:8000` with valid structured JSON in `1.0s` post-warmup (~0.4 GPU hrs / ~$0.80 consumed).
- **Immediate Gate Before `P2-01`:** Verify in AMD Developer Cloud console that the `P1-01` droplet is **Destroyed** (`0 active droplets`) and note remaining credit balance.
- **Next Scheduled Task:** `P2-01` — Python `.venv` wheel check (on Python 3.15.2), `LICENSE`, `SECURITY.md`, `.gitignore`, `scripts/secret_scan.py`, and initial public `orgpulse-rocm` GitHub repo push (`$0/hr` local Mac work).

---

## 8. Final Release & Submission Readiness Checklist

Before declaring OrgPulse ready to submit to **`ai_dev_program@amd.com`** and the **AMD AI Developer Program Portal**:
- [ ] All `P0` tasks (`P0-01` through `P6-02`) marked `DONE` in `docs/PROJECT_TRACKER.md` with verification evidence.
- [ ] All 4 evaluation modes measured on the 5-scenario ground-truth suite (`Deterministic`, `LLM Only`, `Combined`, `Combined + Verified`) with real CSV/JSON outputs in `benchmarks/results/`.
- [ ] Real MI300X ROCm telemetry (container digest, TTFT, tok/s, VRAM usage) documented cleanly without fabricated claims.
- [ ] Known limitations, deferred roadmap items, and SSH-cloud security boundaries transparently documented in `README.md` and `SECURITY.md`.
- [ ] `scripts/secret_scan.py` passes across full repo; zero secrets, real org IDs, or private IPs in Git history.
- [ ] Fresh setup instructions reproducible end-to-end; 2–3 minute demo video recorded.
- [ ] AMD Developer Cloud console shows **`0 active droplets`** and no dangling paid snapshots.

---

## Appendix A. Implementation Techniques Log

- **2026-12-16 (`P2-01`) Binary-only wheel gate on Python 3.15.2:** Create the venv, upgrade pip, then install with `--only-binary=:all:` first so compiled dependencies (`pydantic-core`, `pyarrow`, `jiter`, `numpy`, `pandas`) never fall back to slow/failing C/Rust source builds. Verified Dec 16: cp315 macOS arm64 wheels exist and all seven locked packages (`defusedxml networkx openai pydantic pytest streamlit pyvis`) install cleanly on Python 3.15.2, so no interpreter fallback or Streamlit drop was needed. Keep the gate for fresh environments; if it ever fails, use an already-available Python 3.12/3.13 interpreter (a framework Python 3.12 was observed on this Mac) and recreate the venv instead of building from source.
- **2026-12-16 (`P2-01`) Secret scanner self-match avoidance:** `scripts/secret_scan.py` scans `git ls-files -c -o --exclude-standard` (tracked + staged + untracked non-ignored), skips `.png`/`.jpg`/`.pyc`, and reports only `file:line:label` with no matched content. Plain-literal patterns are split in the scanner source so the scanner never flags its own definitions.
- **2026-12-16 (`P2-01`) Corrupted tracker repair:** When `docs/PROJECT_TRACKER.md` sections degrade into duplicated fragments, reconstruct them cleanly from this governing `Agent.md` plus verified session evidence, keep statuses evidence-only (`DONE` only with pasted/observed proof), and leave `P2-01` IN PROGRESS until the public push is approved and verified.
- **2026-12-16 (`P2-02`) Source format schema lessons (verified by dry-run then real deploy, 18/18 components):** Field files use a `CustomField` root element (not `Field`) and standard-object fields need a parent `<Object>.object-meta.xml`. Record-triggered Flow start uses `object` (not `objectType`), `recordTriggerType` with Create/Update values, and `triggerType` RecordAfterSave inside `start`; every flow node including `start` and assignments needs `locationX`/`locationY`. Workflow files have no root `description` and rules have no `formulaDefined`; `WorkflowFieldUpdate` requires `notifyAssignee` and `operation` with value `Literal` when `literalValue` is used.
- **2026-12-16 (`P2-02`) Retrieve pruning discipline:** `sf project retrieve start` with a source dir on standard objects pulls the full objects plus any pre-existing org components, merged into shared files such as Workflow metadata. After a successful retrieve round trip, prune to an explicit authored-component allowlist, restore authored versions of merged files (Workflow, object-meta), grep for org residue, and re-run a dry-run on the exact kept set before committing. Never commit retrieved org metadata beyond authored synthetic components.
- **2026-12-16 Standing rule (owner instruction) Results auto-update:** After every successful task completion, even partial completion such as one of five steps, update `docs/Results.md` without being asked. Record finished steps as Observed with evidence and name what remains open. Partial progress stays partial.
- **2026-12-16 README motion technique:** GitHub README motion comes from committed SVG assets referenced with relative image paths. Declarative SMIL animation (pulsing nodes, flowing dashes, moving packets, scan line) survives SVG image rendering with a complete static fallback in base attributes, so the page reads correctly even where animation does not run. Keep text exact in SVG (no rasterised text) and avoid external widget services.