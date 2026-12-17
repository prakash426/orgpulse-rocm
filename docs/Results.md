# Results.md — OrgPulse Evidence Register, Gaps and Open Questions

Shared evidence register for OrgPulse (`orgpulse-rocm`). This file records what is verified, what is estimated, and what is still missing. It contains no project directives and no task assignments.

**How parallel contributors update this file**

- Add findings under the matching section and label every claim Observed, Estimate, Speculation, or Unknown.
- Cite a source URL, a repo file and line, or a pasted execution output for every Observed claim.
- Append one row to the Contribution Log at the end, with agent name, date, section touched, and a one line summary.
- If new evidence contradicts an older entry, keep both, mark the older entry Superseded with a date, and link the newer source.
- Never add IP addresses, org IDs, usernames, tokens, credentials, or confidential metadata. Loopback documentation references already present in the governing docs are the only network values allowed here.

**Provenance for the initial entry**

- Created: Dec 16, 2026 (CST), from hands on repo inspection, `P2-01` execution output, and three deep research passes on market uniqueness, real problem fit, and GPU usage.
- Governing sources: [Agent.md](Agent.md) and [PROJECT_TRACKER.md](PROJECT_TRACKER.md) in this folder.
- Public repo: [orgpulse-rocm](https://github.com/prakash426/orgpulse-rocm), commits [`b6f2eaf`](https://github.com/prakash426/orgpulse-rocm/commit/b6f2eaf6355eaf39ff67f7390d73dae0fe3fdc7a) (initial foundation), [`1b7d92f`](https://github.com/prakash426/orgpulse-rocm/commit/1b7d92f) (tracker completion sync), and [`0c55af5`](https://github.com/prakash426/orgpulse-rocm/commit/0c55af5) (`P2-02` fixtures, held-out slice, tests).

---

## 1. Verified Snapshot

Observed facts about the project as it exists today.

- **Product:** OrgPulse, Apache-2.0, tagline "Understand your org. Anticipate the impact." A Salesforce architectural intelligence engine combining deterministic metadata analysis, typed dependency graphs, self-hosted AMD ROCm GPU inference (vLLM + Qwen), and deterministic evidence verification. Explicitly not a generic code chatbot. Source: [Agent.md](Agent.md) Section 1.
- **Locked MVP scope:** Five metadata types only: Object Fields, Formulas and Roll-Up Summaries; Validation Rules; Flows; Apex Triggers and Classes; Legacy Workflow Rules. Deferred post-submission: LWC/FlexiPages, Permission Sets/FLS, Platform Events, Approval Processes, full Agentforce scoring, OAuth org picker, PR automation, microservices, external databases. Source: [Agent.md](Agent.md) Section 3.
- **Locked pipeline:** Size capped XXE safe parsing (`defusedxml`, 2 MB per file), built in deterministic rules, NetworkX graph separating `STATIC_VERIFIED` from `INFERRED`, dependency bounded context packer per target SObject, vLLM on MI300X over SSH tunnel with Pydantic structured outputs, separate `exact_quote` plus `explanation` verifier flagging fabrications `UNVERIFIED`, Streamlit dashboard with CLI/HTML fallback, five scenario four mode evaluation. Source: [Agent.md](Agent.md) Sections 3 to 5.
- **Verified GPU stack (`P1-01`):** MI300X 1 GPU, 192 GB VRAM, On-Demand at $1.99/hr in the governing doc. Image `vllm/vllm-openai-rocm@sha256:bb44b39aea26798cce43030a98bf48efd0322ca7147367db86e38b96bd80f0e7` (vLLM 0.27.1+rocm723, ROCm 7.14.0). Model `Qwen/Qwen3-Coder-30B-A3B-Instruct` BF16 served as `orgpulse-coder`, tested at 32768 context. Valid structured JSON in 1.0s post-warmup, about 0.4 GPU hours; owner-verified billed cost $0.68 USD (about 20 min at $1.99/hr, remaining balance $99.32 USD). Source: [Agent.md](Agent.md) Sections 4 and 7 and the Dec 16, 2026 console closure in Section 3, Gap G1. Owner-recorded `P1-01` token stats (recorded in the `P2-02` handoff, Dec 16, 2026): 32768 context, 55 prompt tokens, 69 completion tokens in 1.0s. Other corroborating telemetry files are not yet in the repo. See Gap G2.
- **Repo state after `P2-02`:** `P0-01`, `P1-01`, `P2-01`, and `P2-02` are DONE in [PROJECT_TRACKER.md](PROJECT_TRACKER.md). HEAD is commit `0c55af5` (85 files changed in that commit); `P3-01` parser package and tests are present locally, uncommitted at the `P3-01` Step 5 gate. Foundation files from `P2-01` plus `requirements.txt` (66 lines), root `sfdx-project.json` (API 62.0), synthetic SFDX fixture (21 files: 16 XML including object-meta parents, 2 triggers, 2 classes, manifest) for S1 to S5, held-out dreamhouse slice (58 files, 48 XML, Apache-2.0 LICENSE), and `tests/test_fixtures.py` are committed. Deploy and retrieve round trip verified on the approved Dev Edition org, pruned to authored components only (see Contribution Log). Parser and static rules now exist locally in `src/orgpulse/parser/` (uncommitted at the `P3-01` gate, see Contribution Log). No graph, packer, verifier, UI, or benchmark results exist yet. `benchmarks/results/` remains an empty local directory.
- **Local environment used for `P2-01`:** Python 3.15.2 `.venv`, pip 26.3.1. Binary only install passed for `defusedxml 0.7.1`, `networkx 3.7`, `openai 3.72.0`, `pydantic 2.14.4`, `pytest 9.2.0`, `streamlit 1.68.0`, and `pyvis 0.3.2`, including cp315 wheels for compiled dependencies. `requirements.txt` (66 lines) was frozen from this venv in `P2-02` and is committed with `P2-02` (`0c55af5`). Question Q11 dependency pinning is recorded there; the empty directory half of Q11 remains open for `src/orgpulse/` and `benchmarks/results/`.
- **Security controls in place:** Pre-commit secret guard installed and observed passing on every commit so far, most recently `secret_scan: clean, 91 files checked` on commit `0c55af5`. Synthetic or permissive OSS metadata only. SSH tunnelling is documented as encrypted cloud inference, never air-gapped. No auto-execution or auto-deployment of generated Apex. Sources: [SECURITY.md](../SECURITY.md), [secret_scan.py](../scripts/secret_scan.py).
- **Hard constraints:** $100 AMD credits expiring Dec 18, 2026. All GPU execution treated as due by Dec 17, 2026 evening CST. Zero overage allowed. Console evidence owner-verified Dec 16, 2026: droplet `gpu-mi300x1-192gb-devcloud` (`atl1`) removed with 0 active droplets, `P1-01` billed $0.68 USD, remaining balance $99.32 USD at the verified $1.99/hr price. Gap G1 and Question Q1 are closed. Source: [Agent.md](Agent.md) Section 2 and [PROJECT_TRACKER.md](PROJECT_TRACKER.md) Section 4.

---

## 2. Research Findings

### 2.1 Market and competitor landscape (Observed, with sources)

- [Elements.cloud](https://elements.cloud/use-cases/salesforce-impact-analysis/) sells a full org parsed metadata graph with order of execution views and MCP access for Claude Code, Cursor, ChatGPT, and Agentforce. Core list pricing found at $6,800 per year. This is the closest commercial rival for graph plus LLM impact explanation.
- `sf-intelligence` (https://sfi.auditforce.cloud/llms.txt) is free MIT, offline, read only, builds a local DuckDB dependency graph, stamps answers with provenance and declared/parsed/heuristic confidence tiers, and uses a deterministic 153 concept, 207 rule engine with no LLM. This overlaps the typed graph plus rules value, for free.
- [Salesforce Code Analyzer](https://developer.salesforce.com/docs/platform/salesforce-code-analyzer/guide/code-analyzer.html) is the free official scanner bundling PMD, Flow Scanner, Salesforce Graph Engine, and ApexGuru. Salesforce docs say over 500 built in rules; Trailhead material says 700 plus. Exact current count is unresolved. See Gap G6.
- Gearset ($215 to $320 per user per month) and Copado (free tier to $249 per user per month) sell deployment pipelines and governance with dependency analyzers, not standalone architectural reasoning.
- Lightning Flow Scanner covers Flow rules including DML in loop. Its licensing history is split in sources between AGPL-3.0 era packages and newer MIT reports. See Gap G6.
- Salesforce Inspector Reloaded offers a free live org Dependencies Explorer. It queries a connected org rather than analysing local files offline.
- General LLM review with Claude Code, Copilot, or ChatGPT is weak when fed raw metadata alone and stronger when fed a resolved graph from a tool such as Elements.cloud or `sf-intelligence`.

### 2.2 Real problems: where value is observed, plausible, or absent

Observed pain, from surveys and platform facts:

- Technical debt is the top stated pain: 56.3 percent of admins in the [SF Ben 2026 Admin Survey](https://www.salesforceben.com/the-biggest-challenges-for-salesforce-admins/) and 51 percent of developers in the [SF Ben 2026 Developer Survey](https://www.salesforceben.com/most-common-devops-struggles-across-the-salesforce-ecosystem/). Only 2 percent of admins describe their org as clean, and 58.6 percent say complexity is rising.
- Dependency complexity is the top deployment pain at 48 percent in the same developer survey. The average org holds about 24,000 metadata items.
- Governor limits are hard: 100 synchronous SOQL queries per transaction, trigger recursion depth 16. Workflow Rules support ended Dec 31, 2025 while existing rules still run, per [Salesforce Help](https://help.salesforce.com/s/articleView?id=platform.creating_workflow_rules_activate.htm&type=5).

Observed existing free coverage, where OrgPulse adds little:

- PMD `OperationWithLimitsInLoop` flags SOQL/SOSL/DML in loops inside Apex. Flow Scanner flags DML in loop, hardcoded IDs, and missing fault paths inside Flows. Both ship inside Code Analyzer.
- [ApexGuru](https://help.salesforce.com/s/articleView?id=xcloud.apexguru_antipatterns.htm&language=en_US&type=5) already classifies SOQL in loop across a class boundary as an antipattern.

Plausible value areas (Inference, not yet measured on real orgs):

- Two automations writing the same field at different save order steps, with nondeterministic order inside a category.
- "What breaks if this field changes" traversed across formulas, validations, flows, triggers, workflows, and roll-ups within about two hops.
- Workflow Rule plus Flow overlap on the same object during migration off unsupported rules.
- Validation stacking, where 10 to 20 independently authored rules jointly block saves.
- Roll-up chains where one child edit refires the full parent save pipeline.

Reasoning for the wedge: single silo scanners each see one metadata type, while these failures only appear when several XML files for one SObject are joined. Whether the locked five type, one SObject slice captures enough of that joining in real orgs is unproven. See Gaps G3, G4, and G7.

### 2.3 Quantified coverage (Estimate, with stated assumptions)

No public survey splits automation defects by these classes, so every share below is a reasoned planning estimate, not measured prevalence. Treat ranges as hypotheses awaiting ground truth evidence.

- Assumption A, slice defect mix for one heavily automated SObject: governor/loop performance 25 percent, recursion/cascade 15 percent, order/write conflicts 20 percent, validation blocking 10 percent, legacy overlap 10 percent, roll-up stale/performance 10 percent, out of scope other 10 percent.
- Assumption B, detector reach on that slice: most in scope classes surface, with dynamic Apex, async boundaries, and string built SOQL degrading to `INFERRED`. Assumed surfacing rate 70 to 90 percent of in scope classes.
- Resulting Estimate on the slice: practical catchable share 35 to 50 percent of slice automation defects after triage and uncertainty. Incremental share beyond free scanners estimated at 15 to 25 percent, because loop detection is already covered.
- Resulting Estimate org wide: surfaceable share 20 to 35 percent and incremental share 8 to 15 percent, once deferred LWC, permissions/FLS, events, approvals, async Apex, and managed packages are counted in the denominator.
- Cross checks with different denominators (Estimate): five types over roughly 995 metadata types equals 0.5 percent by count; pain weighted coverage estimated at 10 to 25 percent of pre deploy automation review pain in orgs heavily using the five types; 30 to 40 percent of the broader architectural intelligence workload. Different denominators explain the spread. None is a measurement.

### 2.4 Uniqueness assessment (Judgement, not measurement)

- Scores recorded during research are analyst judgement: about 1/10 for what existed at research time (design documents only), and 4/10 to 4.5/10 for a finished MVP built exactly as locked. Foundation and fixture files now exist and are deploy verified, but product capability is partial (parser and static rules exist locally, uncommitted at the `P3-01` gate; graph, packer, verifier, and evaluation do not), so the shipped capability score remains at the low end until the full pipeline and results exist. See Gap G3.
- Commodity components: deterministic rules, graph extraction, dashboard UI. Each has free or commercial equivalents listed in Section 2.1.
- Novel only as a combination (Estimate, about 35 to 40 percent differentiated surface): one local SObject slice joining all five types with save order step tags, `STATIC_VERIFIED` versus `INFERRED` edges, no org credentials required, plus verbatim evidence per claim.
- Most defensible single feature: the separated `exact_quote` contract with deterministic substring checking, paired with the four mode ablation that can measure whether verification helps. Source for the failure that motivated it: [Agent.md](Agent.md) Section 3, item 5.
- Known limitation (Observed pattern, Inference for OrgPulse): substring presence proves a quote exists in the source. It does not prove the quote is relevant, bound to the cited component/path, or that the explanation follows from it. Verbatim grounding is also a known general pattern outside Salesforce tooling, so novelty rests on packaging and measurement, not a new algorithm. See Gap G5.

### 2.5 OrgPulse GPU usage (Observed specs, arithmetic Estimates, utilisation Speculation)

- Observed: MI300X one GPU, 192 GB HBM3, 5.3 TB/s peak bandwidth. Model totals 30.5B parameters with 3.3B active per token (10.8 percent), 48 layers, 4 KV heads, head dimension 128. Sources: [AMD MI300X datasheet](https://www.amd.com/content/dam/amd/en/documents/instinct-tech-docs/data-sheets/amd-instinct-mi300x-data-sheet.pdf), [Qwen3-Coder-30B-A3B-Instruct config](https://huggingface.co/Qwen/Qwen3-Coder-30B-A3B-Instruct/raw/main/config.json).
- Estimate by arithmetic: BF16 weights 30.5B × 2 bytes = 61.0 GB, which is 31.8 percent of 192 GB. vLLM at `gpu-memory-utilization 0.90` reserves 172.8 GB, so VRAM occupancy will look high even when compute is idle.
- Estimate by arithmetic: KV cache per token = 2 × 48 layers × 4 KV heads × 128 head dim × 2 bytes = 96 KiB per token. One sequence costs 3.0 GiB at 32768 tokens (1.7 percent of card) and 12.0 GiB at 131072 tokens (6.7 percent). Weights plus 128k KV total about 73.9 GB. An 80 GB class card would fit the weights, making the MI300X roughly 2.6 times oversized for OrgPulse in BF16.
- Estimate from plan hours: `P1-01` actual 0.4 hrs plus `P4-01` 1.0 hr plus `P5-01` 1.0 hr plus buffer 1.0 hr equals 3.4 GPU hours, about $6.77 at $1.99/hr, under 7 percent of the $100 credit. Budgeted total 4.0 hrs equals $7.96. Console price is now owner-verified at $1.99/hr (remaining balance $99.32 after a $0.68 `P1-01` bill), so these figures stand; the earlier $0.99/hr observation is superseded. Gap G1 closed.
- Estimate: real inference is under 1 hour in total. Fifteen LLM touching calls exist in the evaluation design (five scenarios × three LLM modes); Deterministic Only uses zero GPU. Most billed time in a session is model download (about 61 GB), load/warmup, Mac side parsing and graph work, and idle waiting. Idle/load/wait share of billed wall time estimated at 80 to 95 percent.
- Speculation, conflicting across research passes and unmeasured until telemetry exists: peak compute utilisation during decode bursts estimated anywhere from 5 to 15 percent in one pass and 10 to 30 percent in another, near zero between calls. Decode throughput bounded estimate roughly 50 to 300 tokens per second single stream; TTFT at 32k roughly 1 to 5 seconds. The only measured point is the `P1-01` 1.0s post-warmup JSON call (55 prompt tokens, 69 completion tokens, 32768 context, owner-recorded). No TTFT, throughput, utilisation, or watt telemetry is recorded yet. See Gap G2.

---

## 3. The Gap

The central gap is the distance between a well specified design with foundation controls in place and product evidence. The design, security rules, verified GPU stack, repo, and local environment are documented and partly executed. The capability those controls exist to protect (parse, graph, pack, verify, evaluate, show) has fixture artifacts committed and deploy verified, but no product capability artifacts yet, and the numbers that would prove accuracy or GPU behaviour beyond token counts have not been recorded anywhere a reviewer can inspect. Every claim in Section 2 that goes beyond the `P1-01` smoke result inherits that gap.

- **G1 Console and billing truth (Closed Dec 16, 2026, owner-verified).** Droplet `gpu-mi300x1-192gb-devcloud` (`atl1`) confirmed removed with 0 active droplets. `P1-01` billed $0.68 USD (about 20 min at $1.99/hr). Remaining credit balance $99.32 USD. The $1.99/hr price is console verified; the earlier $0.99/hr tracker observation is superseded. No personal names or IP addresses recorded.
- **G2 GPU behaviour is unmeasured beyond one smoke call.** `P1-01` token counts are now recorded (55 prompt / 69 completion at 32768 context in 1.0s), but TTFT, tokens per second, VRAM high water mark, utilisation, watts, download time, and load time are still unrecorded, and 131072 context is untested. Utilisation ranges in Section 2.5 conflict and remain speculation.
- **G3 Product capability is unbuilt.** Fixtures (S1 to S5 manifest plus metadata), the dreamhouse held-out slice, and fixture tests are committed and deploy verified. Parser and static rules now exist locally (uncommitted at the `P3-01` gate). No graph engine, context packer, verifier, client, dashboard, or evaluation results exist yet. `benchmarks/results/` is still empty. Uniqueness and problem fit therefore describe a design plus fixtures and a local parser, not a shipped product.
- **G4 Evaluation validity is unestablished.** The five synthetic scenarios are now built locally with a ground truth manifest (committed with this file, deploy and retrieve verified, pruned to authored components only), and a held-out dreamhouse metadata slice is present locally as files, but no evaluation over either set exists yet, there is no independent ground truth review, and no accuracy or `INFERRED` share has been measured on real orgs. Accuracy, false positive rates, and the `INFERRED` share on realistic orgs (dynamic SOQL, reflection, async boundaries) are all unknown. The quantified shares in Section 2.3 are assumptions awaiting this evidence.
- **G5 Verifier semantics are incomplete.** Substring checking covers quote existence only. Entailment, quote relevance, and component/path binding have no specified or tested mechanism yet, and the fabricated citation trap exists as an acceptance criterion, not as a test with results.
- **G6 Competitor facts have unresolved edges.** Whether Elements.cloud or `sf-intelligence` internally run a verbatim substring verifier is unknown from public claims. Code Analyzer exact rule count splits between over 500 and 700 plus across sources. Flow Scanner current licensing splits between AGPL-3.0 history and newer MIT reports.
- **G7 Adoption evidence is absent.** No firsthand user evidence (consultancy interviews, feedback, waitlist) is recorded, no willingness to pay data exists, and maintenance load for a solo Apache-2.0 project against three Salesforce releases per year plus Flow XML churn is unquantified. The consultancy fit described in Section 2.2 is inference from pain surveys, not observed demand.

---

## 4. Missing Information Requests

Questions only. Answers belong in the matching gap section with a source or pasted output.

- **Q1 (G1):** Closed Dec 16, 2026 by owner console evidence: $1.99/hr On-Demand, remaining balance $99.32 USD, droplet `gpu-mi300x1-192gb-devcloud` (`atl1`) removed with 0 active droplets, `P1-01` billed $0.68 USD (about 20 min).
- **Q2 (closes G2, partially answered):** Token counts are now recorded (55 prompt / 69 completion at 32768 context in 1.0s). What remaining raw `P1-01` records exist: TTFT, tokens per second, `rocm-smi`/`amd-smi` VRAM and utilisation samples, power draw, model download duration, and one synthetic sample JSON response?
- **Q3 (closes G2):** Has 131072 context been loaded or called on the pinned image in any session beyond the recorded 32768 test? If yes, what output or error was observed?
- **Q4 (closes G4, partially answered):** Scenario definitions and expected findings now exist in committed `expected_manifest.json`. Who authored the expected outputs, and has anyone independent reviewed them?
- **Q5 (closes G4, partially answered):** One held-out source is now committed (dreamhouse slice, Apache-2.0 LICENSE included, no triggers in that source). Are there other licensed held-out org metadata sources identified, and is redistribution of the copied slice verified beyond its LICENSE file?
- **Q6 (closes G5):** Is there a written specification for verifier checks beyond substring presence, covering entailment, relevance, and cited component/path binding? Are fabricated citation trap cases defined anywhere?
- **Q7 (closes G4, G3):** Is there any sample count from a realistic org for connections that cannot be `STATIC_VERIFIED` (dynamic SOQL, reflection, async/queueable boundaries, runtime Flow decisions)? Even one object worth of counts would bound the `INFERRED` share.
- **Q8 (closes G6):** Is there public documentation, beyond marketing pages, stating whether Elements.cloud or `sf-intelligence` verify LLM quotes verbatim against raw source?
- **Q9 (closes G6):** Which primary source pins the current Code Analyzer v5 rule count, and which upstream file pins the current Lightning Flow Scanner licence?
- **Q10 (closes G7):** Is there any firsthand demand evidence: consultancy or admin interviews, feedback quotes, issue requests, or waitlist names? Negative evidence counts too.
- **Q11 (closes G3 hygiene, partially answered):** Dependency pinning is now recorded in committed `requirements.txt` (66 lines). Is the empty directory convention for `src/orgpulse/` and `benchmarks/results/` intended to stay local only, or gain placeholder files later?
- **Q12 (closes G3):** Do any draft artifacts exist outside the repo, such as sample risk cards, dashboard mockups, benchmark CSV templates, or demo recordings, that could be added as evidence with synthetic data only?

---

## 5. Contribution Log

- 2026-12-16, Muse Spark, initial register: Sections 1 to 5 created from [Agent.md](Agent.md), [PROJECT_TRACKER.md](PROJECT_TRACKER.md), `P2-01` execution outputs, and the market, problem fit, and GPU research passes summarised in Section 2. No task directives included, per owner instruction.
- 2026-12-16, Muse Spark, `P2-02` Observed entry (Sections 1, 3, 5): `requirements.txt` frozen (66 lines, Q11 recorded locally); root `sfdx-project.json` created (API 62.0, package `fixtures/synthetic_sfdx`); synthetic fixture built with 18 files total (13 XML across fields, validation rule, flows, trigger/class meta, workflow; 2 Apex triggers; 2 Apex classes; `expected_manifest.json` documenting S1 to S5 components, edges, risk categories, severities, forbidden false positives); held-out slice copied to `fixtures/oss_dreamhouse/` with 58 files (48 XML: objects 38, flows 1, classes 18 files, plus Apache-2.0 `LICENSE`; dreamhouse source has no triggers directory; LWC/data/OSM not copied; temporary clone removed); `tests/test_fixtures.py` added and `.venv/bin/pytest -v` observed `2 passed in 0.03s`; secret scan observed `clean, 88 files checked` exit 0. `P1-01` token stats recorded in Section 1 (32768 context, 55 prompt tokens, 69 completion tokens, 1.0s), partially closing G2 and Q2. All `P2-02` artifacts were uncommitted pending the Step 5 gate decision at that time (superseded by the Step 5 entry below). No parser/graph, vLLM/verifier, UI, or GPU work performed.
- 2026-12-16, Muse Spark, `P2-02` Step 5 Observed entry (Sections 1, 3, 5): Owner selected the Pathway Dev Edition org at the gate. Dry-run validation succeeded at 18/18 components, real deploy succeeded at 18/18, and retrieve round trip succeeded. Retrieve pulled 136 files under the package (full standard objects plus pre-existing org components merged into the Workflow file); 116 extra files were pruned and the authored Workflow and object-meta files were restored, leaving 21 authored synthetic files with no org residue (verified by grep). Final dry-run on the kept set succeeded at 18/18. Post-prune verification observed `2 passed` from pytest and secret scan `clean, 91 files checked`. `P2-02` marked DONE in the tracker. No org identifiers recorded here. No parser/graph, vLLM/verifier, UI, or GPU work performed.
- 2026-12-16, Muse Spark, Results refresh (Sections 1 to 5): Snapshot updated to the post-`P2-02` state at HEAD `0c55af5` (85 files in that commit, tree clean at refresh start). Stale uncommitted and pre-fixture wording in Sections 1, 2.4, 2.5, and 3 (G3) corrected to committed and deploy verified facts. Q2, Q4, Q5, and Q11 marked partially answered with remaining asks narrowed. No new experiments; facts are the `P2-02` Step 5 outputs already logged above. This refresh is committed separately.
- 2026-12-16, Muse Spark, `P3-01` Observed entry plus G1 closure (Sections 1, 2.4, 3, 4, 5): G1/Q1 closed from owner console evidence (droplet `gpu-mi300x1-192gb-devcloud`, `atl1`, removed with 0 active droplets; billed $0.68 USD at verified $1.99/hr; remaining $99.32 USD). Parser package implemented in `src/orgpulse/parser/` (`models.py` Pydantic v2 `ParsedComponent`/`StaticFinding`; `metadata_parser.py` with `MAX_FILE_BYTES` 2 MB gate before parsing and strict `defusedxml`; `static_rules.py` DET-001 to DET-005). Observed parse counts, synthetic 13 all OK: ObjectField 4, RollUpSummary 1, ValidationRule 1, Flow 2, Trigger 2, ApexClass 2, WorkflowRule 1, save steps present 4, 5, 8, 10, 14, 16 (step 3 RecordBeforeSave mapping covered by unit fixture). Observed parse counts, `oss_dreamhouse` 42 all OK with zero ERROR: ObjectField 32, Flow 1, ApexClass 9. Observed synthetic findings, 4 total: DET-001 CRITICAL `Apex:OpportunityTriggerHandler` line 13; DET-002 HIGH `Apex:OpportunityTriggerHandler` line 5; DET-002 HIGH `Trigger:OpportunityTrigger` line 4; DET-003 HIGH `WorkflowRule:Opportunity.Sync_On_Stage_Change` line 11. Zero findings on S5 clean control (`Trigger:AccountTrigger`, `Apex:AccountTriggerHandler`). Every finding exact_quote verified in component raw_text by test. Full pytest suite observed 8 passed. Artifacts uncommitted pending the `P3-01` Step 5 approval gate. No graph, vLLM/verifier, UI, or GPU work performed.
- Template for later entries: date, agent, sections touched, sources added, claims changed or superseded.
