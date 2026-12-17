<p align="center">
  <img src="https://img.shields.io/badge/License-Apache_2.0-blue.svg" alt="License: Apache 2.0">
  <img src="https://img.shields.io/badge/Python-3.15.2-3776AB.svg" alt="Python 3.15.2">
  <img src="https://img.shields.io/badge/ROCm-vLLM_on_MI300X-22d3ee.svg" alt="ROCm vLLM on MI300X">
  <img src="https://img.shields.io/badge/Tests-8_passing-brightgreen.svg" alt="Tests: 8 passing">
  <img src="https://img.shields.io/badge/Build-P3_01_DONE-brightgreen.svg" alt="Build status: P3-01 done">
</p>

<p align="center">
  <img src="assets/orgpulse-hero.svg" alt="OrgPulse animated network banner" width="100%">
</p>

<p align="center">
  <strong>Salesforce architectural intelligence</strong> — deterministic parsing, a typed dependency graph, self-hosted AMD ROCm inference, and verbatim evidence verification for every claim.
</p>

<p align="center">
  <img src="assets/orgpulse-typing.svg" alt="Terminal typing animation: parse synthetic fixture, run static rules, verify quotes" width="85%">
</p>

OrgPulse surfaces the failures single-silo scanners miss: two automations writing the same field at different save-order steps, a roll-up recalculation that resaves the parent into its triggers, a legacy Workflow Rule and a Flow fighting over the same field in one save. It does this on local SFDX files, with no org credentials, and every risk claim must cite a verbatim quote that exists in the source.

## The problem

- Technical debt is the top pain for Salesforce teams: 56.3 percent of admins and 51 percent of developers call it their biggest challenge, and only 2 percent describe their org as clean. Sources: the [SF Ben 2026 Admin Survey](https://www.salesforceben.com/the-biggest-challenges-for-salesforce-admins/) and the [SF Ben 2026 Developer Survey](https://www.salesforceben.com/most-common-devops-struggles-across-the-salesforce-ecosystem/).
- Dependency complexity is the top deployment pain at 48 percent, in orgs holding roughly 24,000 metadata items.
- Workflow Rules reached end of support on Dec 31, 2025, yet existing rules still run beside modern Flows, per [Salesforce Help](https://help.salesforce.com/s/articleView?id=platform.creating_workflow_rules_activate.htm&type=5).
- Free scanners already catch loop defects inside one silo (PMD in Apex, Flow Scanner in Flows, ApexGuru across classes). The open gap is cross-component impact: the same field, the same save, several metadata types at once.

## Pipeline

<p align="center">
  <img src="assets/orgpulse-pipeline.svg" alt="Animated pipeline: Metadata, Parse and Rules, Graph, Context Pack, ROCm vLLM, Verify, Dashboard" width="100%">
</p>

1. **Metadata** — synthetic SFDX fixtures plus a held-out OSS slice. Built.
2. **Parse + Rules** — size-guarded `defusedxml` parsing (2 MB cap before parsing) and deterministic rules DET-001 to DET-005. Built in `P3-01`.
3. **Graph** — NetworkX typed edges, `STATIC_VERIFIED` kept separate from `INFERRED`. Next task.
4. **Context Pack** — dependency-bounded slice per target SObject. Planned.
5. **ROCm vLLM** — Qwen on MI300X over an SSH loopback tunnel. Stack verified in `P1-01`; client planned.
6. **Verify** — every cited component, path, and quote checked deterministically; fabrications flagged `UNVERIFIED`. Planned.
7. **Dashboard** — Streamlit graph and risk cards with CLI/HTML fallback. Planned.

## See it run

```python
import sys
from pathlib import Path

sys.path.insert(0, "src")

from orgpulse.parser import parse_sfdx_directory, run_static_rules

components = parse_sfdx_directory(Path("fixtures/synthetic_sfdx"))
findings = run_static_rules(components)
print(len(components), len(findings))  # observed: 13 components, 4 findings
```

Every finding carries a single-line `exact_quote` copied from the source, enforced by test: the quote is always a verbatim substring of the component `raw_text`.

## Locked MVP scope

| Metadata type | Why it is in | Save-order handling |
| :--- | :--- | :--- |
| Object Fields, Formulas, Roll-Up Summaries | The fields every automation reads or writes | Roll-up recalculation tagged step 16 |
| Validation Rules | Block saves mid-pipeline | Step 5 |
| Flows | Before-save and after-save record flows | Steps 3 and 14 by trigger type |
| Apex Triggers and Classes | Before/after triggers and their helpers | Steps 4 and 8 by timing |
| Workflow Rules (legacy) | Still running, now end-of-support | Step 10, double-fire watch |

Deferred after the MVP: LWC/FlexiPages, Permission Sets/FLS, Platform Events, Approval Processes, full Agentforce scoring, OAuth org pickers, PR automation, and microservices.

## Ground-truth scenarios

| ID | Scenario | Risk category | Severity |
| :--- | :--- | :--- | :--- |
| S1 | Validation Rule blocks the save the after-save Flow tries to rescue | Order-of-execution conflict | High |
| S2 | Flow write refires the trigger; helper runs SOQL in a loop, unguarded | Recursion and unbulkified SOQL | Critical |
| S3 | Line-item edit rolls up, resaves the parent into trigger and validation | Roll-up cascade | High |
| S4 | Legacy Workflow field update (`reevaluateOnChange`) collides with the sync Flow | Legacy workflow collision | High |
| S5 | Clean bulkified Account control with recursion guard and `WITH USER_MODE` | Clean control | None |

The machine-readable ground truth lives in [expected_manifest.json](fixtures/synthetic_sfdx/expected_manifest.json). A held-out slice from the Apache-2.0 dreamhouse-lwc project sits in [fixtures/oss_dreamhouse](fixtures/oss_dreamhouse) for smoke parsing (42 components, zero `ERROR` observed).

## Deterministic rules

| Rule | Severity | Catches |
| :--- | :--- | :--- |
| DET-001 | Critical / High | SOQL or DML inside a `for`/`while` loop; Flow loops over record DML or lookups |
| DET-002 | High | Query/DML Apex with no static recursion guard, including triggers delegating to unguarded helpers |
| DET-003 | Medium / High | Active legacy Workflow Rule, elevated with `reevaluateOnChange` (double-fire hazard) |
| DET-004 | Medium | Dynamic SOQL (`Database.query`), reflection (`Type.forName`), DML Apex missing `WITH USER_MODE` and sharing mode |
| DET-005 | Low | Flow record DML without a `faultConnector`; complex validation formulas |

<details>
<summary>Observed findings on the synthetic fixture (4)</summary>

```text
DET-001 CRITICAL Apex:OpportunityTriggerHandler line 13: List<Account> relatedAccounts = [
DET-002 HIGH Apex:OpportunityTriggerHandler line 5: public with sharing class OpportunityTriggerHandler {
DET-002 HIGH Trigger:OpportunityTrigger line 4: trigger OpportunityTrigger on Opportunity (after update) {
DET-003 HIGH WorkflowRule:Opportunity.Sync_On_Stage_Change line 11: <reevaluateOnChange>true</reevaluateOnChange>
```

Zero findings on the S5 clean control.

</details>

## Build status

| Task | Scope | Status |
| :--- | :--- | :--- |
| P0-01 | Local environment and workspace | DONE |
| P1-01 | MI300X, vLLM, and model feasibility gate | DONE |
| P2-01 | Public repo, security controls, license | DONE |
| P2-02 | Five-scenario synthetic fixtures and Dev Org verification | DONE |
| P3-01 | Size-guarded parser and static rules | DONE |
| P3-02 | NetworkX dependency graph and execution tagging | TODO |
| P4-01 | Context packer, vLLM client, evidence verifier | TODO |
| P5-01 | Four-way evaluation and ROCm benchmarks | TODO |
| P6-01/P6-02 | Dashboard, demo, AMD submission | TODO |

Authoritative detail lives in [docs/PROJECT_TRACKER.md](docs/PROJECT_TRACKER.md).

## Quick start

```bash
git clone https://github.com/prakash426/orgpulse-rocm.git
cd orgpulse-rocm
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/pytest -v
.venv/bin/python scripts/secret_scan.py
```

The frozen [requirements.txt](requirements.txt) was verified with binary-only installs on Python 3.15.2 (cp315 wheels, no source builds). The parser package lives under `src/`; tests put `src/` on the path themselves.

## GPU and inference (verified in P1-01)

- Hardware: AMD MI300X, 1 GPU, 192 GB HBM3. Image `vllm/vllm-openai-rocm` pinned by digest in [docs/Agent.md](docs/Agent.md) (vLLM 0.27.1+rocm723, ROCm 7.14.0).
- Model: `Qwen/Qwen3-Coder-30B-A3B-Instruct` BF16, served as `orgpulse-coder`; valid structured JSON in 1.0s post-warmup (55 prompt tokens, 69 completion tokens at 32768 context).
- Transport: encrypted SSH loopback tunnel to port 8000 with a local API key. That is encrypted cloud inference, never air-gapped.
- Credits recorded so far: $0.68 billed for `P1-01`, $99.32 remaining of $100 (expiring Dec 18, 2026). OrgPulse inference is light by design; see [docs/Results.md](docs/Results.md) for the quantified GPU analysis.

## Security boundary

Synthetic fixtures and permissive OSS metadata only. Zero credentials, tokens, keys, real IPs, PII, PHI, or client metadata. XML parsing is size-capped and `defusedxml`-based. Generated Apex is never executed or auto-deployed. Full policy in [SECURITY.md](SECURITY.md); a pre-commit secret scan guards every commit ([scripts/secret_scan.py](scripts/secret_scan.py)).

## Results and evidence

[docs/Results.md](docs/Results.md) is the shared evidence register: verified facts, labelled estimates, gaps, and open questions, updated by contributors after every task. Standing rule: after each successful task completion, even a partial one (one of five steps), the finished part is logged there as Observed with its evidence, without anyone having to ask.

## License

Apache-2.0. See [LICENSE](LICENSE). Clean-room Python rules only; no AGPL/GPL dependencies.
