<p align="center">
  <img src="https://img.shields.io/badge/License-Apache_2.0-blue.svg" alt="License: Apache 2.0">
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB.svg" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/ROCm-vLLM_on_MI300X-22d3ee.svg" alt="ROCm vLLM on MI300X">
  <img src="https://img.shields.io/badge/AMD-AI_Developer_Program-ED1C24.svg" alt="Built as part of the AMD AI Developer Program">
  <img src="https://img.shields.io/badge/Tests-119_passing-brightgreen.svg" alt="Tests: 119 passing">
  <img src="https://img.shields.io/badge/Platform-V1%2BV2-brightgreen.svg" alt="Platform V1 plus V2">
</p>

<p align="center">
  <img src="assets/orgpulse-hero.svg" alt="OrgPulse animated network banner" width="100%">
</p>

<p align="center">
  <strong>Salesforce architectural intelligence</strong> — deterministic parsing, a typed dependency graph, self-hosted AMD ROCm inference, and verbatim evidence verification for every claim.
</p>

Built as part of the AMD AI Developer Program, whose MI300X credits powered the recorded GPU evaluations in this repo. OrgPulse surfaces the failures single-silo scanners miss: two automations writing the same field at different save-order steps, a roll-up recalculation that resaves the parent into its triggers, a legacy Workflow Rule and a Flow fighting over the same field in one save. It runs on local SFDX files with no org credentials required, and every AI risk claim must cite a verbatim quote that exists in the cited file.

## Quickstart

```bash
python3 -m venv .venv
.venv/bin/pip install -e .        # cross-platform install from pyproject.toml
.venv/bin/python -m orgpulse scan fixtures/synthetic_sfdx
.venv/bin/streamlit run app.py    # dashboard at http://127.0.0.1:8501
.venv/bin/pytest -v               # 119 tests
```

The frozen `requirements.txt` from the original development venv is kept for exact reproduction on that platform; `pyproject.toml` is the supported install path on any platform (Python 3.11 or newer, tested on 3.12 in CI).

### Connect a Salesforce org (optional)

No sign in is needed to check local project folders. To check a live org from the dashboard sidebar:

1. Install the Salesforce CLI (`sf`) on your computer.
2. Open **Connect a live Salesforce org**, choose a short org name (for example Pathway), pick Production, Sandbox, or paste your My Domain address, then choose **Open Salesforce sign in**.
3. Sign in on Salesforce's own web page in your browser. OrgPulse never sees or stores your password or token; `sf` keeps the signed in session on your computer.
4. Enter the object API names to copy, choose **Copy selected objects to this computer**, then pick the org by name in **Org to check** at the top. Copied files stay in the gitignored `local_orgs/` folder on your computer, and the panel forgets the signed in org after 10 minutes without activity.

Unified CLI commands: `scan`, `health`, `field-impact`, `cicd-check`, and `ui`. Example:

```bash
.venv/bin/python -m orgpulse field-impact fixtures/v2_expanded_sfdx/main/default --field "Field:Discount_Tier__c.Tier_Percent__c"
.venv/bin/python -m orgpulse cicd-check fixtures/v2_expanded_sfdx/main/default --files classes/LeadTriggerHandler.cls
```

## What it does

1. **Dynamic metadata discovery.** Any Standard or Custom object and field is found from the files themselves. There is no hardcoded object list.
2. **Deterministic rules (DET-001 to DET-005).** Loop queries and writes, recursion without a guard, active end-of-life Workflow Rules, runtime-only connections, and missing sharing or unreadable formulas. Every finding carries a verbatim line quote.
3. **Typed dependency graph.** SObject hubs plus one node per component. Edges are typed and labelled `STATIC_VERIFIED` (written in a file) or `INFERRED` (names line up, no file proves it), each with an evidence string.
4. **Field-level graph and impact explorer.** `Field:<Object>.<Field>` nodes with `HAS_FIELD`, `READS_FIELD`, `UPDATES_FIELD`, `VALIDATES_FIELD`, and `SUMMARIZES_FIELD` edges, including LWC, FlexiPage, Layout, PermissionSet, and Profile nodes when those files are present.
5. **Org and object health scores (0 to 100).** Deterministic deductions per object with a full itemised breakdown and plain-language bands (Healthy, Moderate, At Risk).
6. **Potentially unused metadata detector.** Flags items nothing else references statically, always with the caveat that dynamic SOQL, reports, list views, layouts, LWCs, or managed packages may still use them.
7. **Security parsing.** CRUD (`allowCreate/Read/Edit/Delete`, `modifyAllRecords`, `viewAllRecords`) and field-level security (`readable`, `editable`) from permission sets and profiles.
8. **CPQ boundary inspector.** Lists custom `SBQQ__*` metadata hooks and states plainly that CPQ price, product, and lookup rules live in database records and managed-package code that metadata XML cannot see.
9. **Git change history.** Recent commits per metadata file, degrading gracefully outside a Git repo.
10. **CI/CD deployment risk gate.** Changed files map to affected objects, a two-hop blast radius, in-radius findings, health impact, a LOW to CRITICAL rating, and a review-only regression checklist. It never deploys.
11. **Grounded AI workflows (nine).** Multi-object audits, change-impact simulation, natural-language org Q&A (including your own free-text question), auto technical docs, regression test plans, PR diff risk, legacy workflow migration blueprints, Apex remediation advice, and security escalation audits. Every output item must quote its source verbatim, and code or test recommendations are marked review-only.
12. **Evidence verifier.** Checks component existence, dependency paths against the graph, and that each quote exists word for word inside the cited component only. Verdicts: VERIFIED, PARTIAL_UNSUPPORTED_PATH, UNVERIFIED_REJECTED.
13. **Live org option.** Sign in through Salesforce's own web page via the Salesforce CLI from the dashboard sidebar (see Connect a Salesforce org above). Selected objects are retrieved into a gitignored local folder only, the org then appears by name in **Org to check**, and Org IDs and tokens are never stored or shown by OrgPulse.
14. **Dashboard.** Four plain-language tabs for admins through architects: Org Health & Overview, Impact Map (object and field levels, radial save-order map with legend below it and Auto-align, plus zoom and drag), Problems, Permissions & CI/CD, and AI Architect Copilot (a live model server on your computer, or saved answers at no cost). The sidebar AI model name is the name your model server must offer; only the verified name is listed.
15. **Saved GPU replay.** When no GPU is running, the dashboard replays the recorded MI300X answers with their quote-check badges, so the full evidence trail is inspectable offline.

## Measured results: 16 GB laptop vs MI300X (192 GB)

Every number below is computed from files in `benchmarks/results/`.

| Workload | 16 GB Mac (llama3.1 8B, local Ollama) | MI300X 192 GB (Qwen3-Coder 30B via vLLM/ROCm) |
| --- | --- | --- |
| Opportunity combined audit (about 4.3K tokens) | 20.18 s, 0 findings, 1.09 tok/s decode | 183.8 tok/s mean decode (combined mode) |
| 32K token context test | Suspected truncation: 32,788 tokens sent, 2,050 reported | Full ladder schema-valid at 4K/32K/64K/100K |
| Time to first token, 4K to 100K prompts | Not measurable the same way (truncation) | 1.15 s to 12.04 s, decode 190.0 to 123.7 tok/s |
| Batch corpus audit (16 workers, 13 slices) | Not runnable at this scale | 3,027.7 tok/s aggregate (378.7 completion tok/s) |
| 30B and 80B coder models | Cannot load: 61 GB and 80.3 GB weights exceed 16 GB unified memory | Both served and measured; 80B decode 60.6 to 69.4 tok/s mean |

Sources: `mac_16gb_baseline.json`, `p5_summary.json`, `p5_80b_summary.json`, `scaling_live_results_30b.json`, `scaling_live_results_80b.json`, `corpus_audit.json`.

## V2 nine use cases on MI300X (recorded run)

The expanded practice org (Lead, Case, Product2, Discount_Tier__c, and synthetic SBQQ__Quote__c hooks) was audited live on MI300X with streaming enabled:

- Schema valid: 14 of 14 calls (100 percent).
- Citations verified word for word inside the cited file: 48 of 54 (88.9 percent).
- Decode speed: 187 to 193 tok/s after first token on every call; first token in 0.12 to 3.81 s.
- Peak GPU power during the run: 538 W (idle about 179 W), sampled on the card.
- The 48 verified answers were saved as a fine-tuning corpus (`v2_sft_corpus.jsonl`), so future training uses only quote-checked examples.

Per use case: multi-object audits 5/5 schema with 10/12 quotes, change impact 2/2 with 5/5, NL Q&A 1/1 with 3/3, auto docs 1/1 with 11/14, regression plan 1/1 with 4/5, CI/CD diff risk 1/1 with 4/4, migration blueprint 1/1 with 3/3, remediation advisor 1/1 with 3/3, security escalation 1/1 with 5/5. Full detail: `benchmarks/results/v2_gpu_suite_results.json`.

## Evaluation scorecards (synthetic fault-injected org, S1 to S5)

Deterministic mode catches the planted loop, recursion, and legacy-workflow faults with zero false positives on the clean Account control (S5). LLM modes detect more scenarios but still raise findings on the clean control (2 per LLM mode on the 30B run, 1 to 2 on the 80B run); the verifier proves quotes and paths, not severity judgement, so a VERIFIED badge means "the quoted lines exist and the path is real", never "the severity is correct". See `p5_scorecard.md` and `p5_80b_scorecard.md` for the full four-mode tables. The 80B model detected 4/4 scenarios in llm-only mode yet decoded about three times slower than the 30B model.

## Honest boundaries

- **Unused detection is static only.** Dynamic SOQL, reports, list views, layouts, LWCs, or managed packages may reference an item flagged as potentially unused. Check before deleting anything.
- **CPQ boundary (G11).** Only custom `SBQQ__*` metadata hooks are visible. CPQ price, product, and lookup rules are database records inside the managed package and cannot be audited from metadata XML.
- **Sharing depth (G13).** Permission sets and profiles are parsed for CRUD and field-level security. Organisation-wide defaults, sharing rules, and record ownership are not evaluated, because they depend on live data.
- **Clean-control false positives.** On the S5 clean Account control the deterministic rules report 0 findings while LLM modes still raise 1 to 2. Treat LLM-only findings on quiet objects with scepticism and read the quoted lines.
- **Verifier scope.** The verifier checks existence, graph paths, and verbatim quotes inside the cited file. It does not check whether the explanation entails from the quote, and it does not grade severity correctness. That remains open work.
- **Trained adapter status (F7/F8).** A LoRA adapter (about 1B trainable parameters on the 30B base) was fine-tuned on deterministic-teacher examples and evaluated offline with Transformers: it parsed more prompts and its parsed findings were quote-verified, but it also invented a category on some synthetic prompts and still flagged the clean control. The GPU serving stack used here cannot load PEFT MoE experts live, so the adapter is evidence, not a selectable live model. Nothing in this project claims pretraining.
- **Preview metadata types.** LWC, FlexiPage, and Layout files are parsed and wired into the field graph when present. Other types (for example Aura bundles and Visualforce pages) appear in corpus counts but are not dashboard-wired yet.
- **Graph fidelity.** Some edges are inferred from shared names and field overlap. Inferred share on real library orgs (NebulaLogger, EDA) was 30.1 percent combined; dynamic Apex references were rare (7 of 2,718 edges). See `real_org_graph_stats.json`.

## Project layout

- `src/orgpulse/parser/` metadata parsing and deterministic rules
- `src/orgpulse/graph/` dependency and field-level graphs
- `src/orgpulse/analysis/` health scores, unused detection, CPQ hooks, Git history, CI/CD risk
- `src/orgpulse/ingest/` safe `sf` CLI retrieve into a gitignored local folder
- `src/orgpulse/llm/` context packer, streaming vLLM client, nine grounded workflows
- `src/orgpulse/verifier/` four-check evidence verifier
- `src/orgpulse/ui/` Streamlit dashboard (`app.py` at the root)
- `fixtures/` synthetic practice orgs and the held-out Dreamhouse slice
- `benchmarks/results/` every measured artifact behind the numbers above
- `docs/AMD_SUBMISSION.md` submission draft (maintainer build notes are kept locally by the maintainers and are not part of the distributed repo)

## Security posture

All XML parsing uses `defusedxml` with a 2 MB per-file cap. Org files carry their source in strict untrusted-data delimiters so planted instructions in metadata cannot steer the model; the verifier then checks every quote against the cited file only. All subprocess calls use argument lists, no shell, with timeouts and validated names. A secret scan runs in CI and before every commit. Live org data stays under the gitignored `local_orgs/` folder, and nothing here writes back to a Salesforce org.

## License

Apache-2.0 for this codebase. Model weights and third-party corpora keep their own licenses; see `NOTICE`. No AGPL or GPL dependencies are used.

