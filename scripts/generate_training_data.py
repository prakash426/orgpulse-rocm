"""Generate LoRA training data with deterministic-rule teacher labels.

Two example sources: (1) real slices from permissively licensed public
SFDX corpora plus the synthetic fixture, and (2) programmatically
generated orgs with planted fault combinations. In both cases the target
OrgPulseAuditResponse is built from run_static_rules findings, so every
exact_quote is verbatim by construction and every label is mechanically
derived, never model-written. Prompts use the combined packer with the
findings section withheld so labels cannot leak into the prompt.
"""

import argparse
import json
import random
import sys
from collections import Counter
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from orgpulse.graph import build_dependency_graph  # noqa: E402
from orgpulse.llm.context_packer import ComponentIndex, build_combined_context  # noqa: E402
from orgpulse.parser import parse_sfdx_directory, run_static_rules  # noqa: E402
from orgpulse.parser.models import ParsedComponent  # noqa: E402

DET_CATEGORY = {
    "DET-001": "GOVERNOR_LIMIT",
    "DET-002": "RECURSION",
    "DET-003": "EOL_AUTOMATION",
    "DET-004": "OTHER",
    "DET-005": "OTHER",
}
DET_IMPACT = {
    "DET-001": "SOQL or DML inside a loop scales with record count and risks governor limit failures.",
    "DET-002": "A query or DML performing handler without a recursion guard can re-enter itself when a flow, workflow, or roll-up resaves the record.",
    "DET-003": "An active legacy Workflow Rule with reevaluateOnChange can refire triggers in the same save and double-fire automation.",
    "DET-004": "Dynamic SOQL or reflection hides dependencies from static analysis, so impact analysis can miss affected components.",
    "DET-005": "Unhandled Flow failures or overly complex validation formulas make save failures hard to diagnose.",
}
DET_REMEDIATION = {
    "DET-001": "Move the SOQL query or DML outside the loop and bulkify over the full record set.",
    "DET-002": "Add a private static Boolean recursion guard checked at handler entry.",
    "DET-003": "Migrate the Workflow Rule logic to a Flow or Apex trigger and retire the legacy rule.",
    "DET-004": "Replace dynamic SOQL or reflection with static queries where possible, or document the runtime targets.",
    "DET-005": "Add fault handling to the Flow node or split the validation formula into documented parts.",
}
LIMITATIONS = (
    "Training target derived from deterministic static rules over the "
    "supplied slice; runtime record volumes and org settings were not observed."
)


def _graph_node_id(component: ParsedComponent) -> str:
    if component.kind == "RollUpSummary":
        return "RollUpSummary:" + component.component_id.split(":", 1)[-1]
    return component.component_id


def teacher_response(target_sobject, slice_findings, by_id) -> dict:
    findings = []
    for index, finding in enumerate(slice_findings, start=1):
        cited = by_id.get(finding.component_id)
        cited_id = _graph_node_id(cited) if cited else finding.component_id
        findings.append(
            {
                "finding_id": f"{finding.rule_id}-{index}",
                "category": DET_CATEGORY.get(finding.rule_id, "OTHER"),
                "severity": finding.severity if finding.severity in {"CRITICAL", "HIGH", "MEDIUM", "LOW"} else "MEDIUM",
                "affected_components": [cited_id],
                "dependency_path": [cited_id],
                "potential_impact": DET_IMPACT.get(finding.rule_id, "Potential automation risk."),
                "cited_component_id": cited_id,
                "exact_quote": finding.exact_quote,
                "explanation": finding.message,
                "suggested_remediation": DET_REMEDIATION.get(finding.rule_id, "Review the cited component."),
                "known_limitations": LIMITATIONS,
            }
        )
    return {"target_sobject": target_sobject, "findings": findings}


def _examples_for_components(source, repo, components):
    findings = run_static_rules(components)
    graph = build_dependency_graph(components, findings)
    by_id = {c.component_id: c for c in components}
    index = ComponentIndex(components)
    targets = sorted({c.sobject for c in components if c.sobject})
    examples = []
    for target in targets:
        packed = build_combined_context(
            target, components, findings, graph, include_findings=False
        )
        slice_parser_ids = set()
        for node_id in packed.slice_component_ids:
            component = index.resolve(node_id)
            if component is not None:
                slice_parser_ids.add(component.component_id)
        slice_findings = [
            f for f in findings if f.component_id in slice_parser_ids
        ]
        examples.append(
            {
                "source": source,
                "repo": repo,
                "target_sobject": target,
                "prompt_text": packed.prompt_text,
                "response": teacher_response(target, slice_findings, by_id),
                "approx_tokens": packed.approx_tokens,
            }
        )
    return examples


def _comp(component_id, kind, sobject, file_path, raw, steps=None, refs=None):
    return ParsedComponent(
        component_id=component_id,
        kind=kind,
        sobject=sobject,
        file_path=file_path,
        save_order_steps=steps or [],
        raw_text=raw,
        references=refs or {},
    )


def generate_org(rng: random.Random, index: int) -> list[ParsedComponent]:
    """One generated org with randomized fault combination."""
    prefixes = ["Order", "Invoice", "Shipment", "Ticket", "Asset", "Contract", "Quote", "Booking", "Claim", "Project"]
    fields_pool = ["Status__c", "State__c", "Priority__c", "Stage__c"]
    prefix = rng.choice(prefixes)
    obj = f"{prefix}{index}__c"
    child = f"{obj}Line__c"
    status_field = rng.choice(fields_pool)
    amount_field = rng.choice(["Amount__c", "Value__c", "Total__c"])
    handler_name = f"{prefix}{index}TriggerHandler"
    trigger_name = f"{prefix}{index}Trigger"
    handler_variant = rng.choice(["loop_no_guard", "clean_guarded", "dynamic", "loop_guarded"])
    workflow_active = rng.random() < 0.55
    workflow_reevaluate = workflow_active and rng.random() < 0.7
    flow_object = obj
    comps = []
    comps.append(_comp(
        f"Field:{obj}.{status_field}", "ObjectField", obj,
        f"objects/{obj}/fields/{status_field}.field-meta.xml",
        f"<CustomField><fullName>{status_field}</fullName><label>{status_field}</label><type>Text</type></CustomField>",
        refs={"fields": [status_field], "sobjects": [obj]},
    ))
    comps.append(_comp(
        f"Field:{child}.{amount_field}", "ObjectField", child,
        f"objects/{child}/fields/{amount_field}.field-meta.xml",
        f"<CustomField><fullName>{amount_field}</fullName><label>{amount_field}</label><type>Currency</type></CustomField>",
        refs={"fields": [amount_field], "sobjects": [child]},
    ))
    comps.append(_comp(
        f"Field:{obj}.Rollup_Total__c", "RollUpSummary", obj,
        f"objects/{obj}/fields/Rollup_Total__c.field-meta.xml",
        f"<CustomField><fullName>Rollup_Total__c</fullName><type>Summary</type>"
        f"<summarizedField>{child}.{amount_field}</summarizedField>"
        f"<summaryForeignKey>{child}.ParentId</summaryForeignKey><summaryOperation>sum</summaryOperation></CustomField>",
        steps=[16],
        refs={"fields": [f"{child}.{amount_field}"], "sobjects": [child], "summary_operations": ["sum"]},
    ))
    comps.append(_comp(
        f"ValidationRule:{obj}.Require_{status_field}", "ValidationRule", obj,
        f"objects/{obj}/validationRules/Require_{status_field}.validationRule-meta.xml",
        f"<ValidationRule><fullName>Require_{status_field}</fullName><active>true</active>"
        f"<errorConditionFormula>NOT({status_field})</errorConditionFormula>"
        f"<errorDisplayField>{status_field}</errorDisplayField></ValidationRule>",
        steps=[5],
        refs={"fields": [status_field], "formulas": [f"NOT({status_field})"], "sobjects": [obj]},
    ))
    comps.append(_comp(
        f"Flow:{prefix}{index}_AfterSave", "Flow", flow_object,
        f"flows/{prefix}{index}_AfterSave.flow-meta.xml",
        f"<Flow><start><object>{obj}</object><recordTriggerType>Update</recordTriggerType>"
        f"<triggerType>RecordAfterSave</triggerType></start>"
        f"<assignments><name>Set_Status</name><assignmentItems>"
        f"<assignToReference>$Record.{status_field}</assignToReference></assignmentItems></assignments></Flow>",
        steps=[14],
        refs={"fields": [status_field], "sobjects": [obj]},
    ))
    trigger_raw = (
        f"trigger {trigger_name} on {obj} (after update) {{\n"
        f"    {handler_name}.onAfterUpdate(Trigger.new, Trigger.oldMap);\n}}"
    )
    comps.append(_comp(
        f"Trigger:{trigger_name}", "Trigger", obj,
        f"triggers/{trigger_name}.trigger", trigger_raw, steps=[8],
        refs={"apex_calls": [f"{handler_name}.onAfterUpdate"], "classes": [handler_name], "sobjects": [obj]},
    ))
    if handler_variant == "loop_no_guard":
        body = (
            f"for ({obj} rec : newList) {{\n"
            f"        List<Account> rows = [SELECT Id FROM Account WHERE Id = :rec.Id];\n"
            f"        System.debug(rows);\n    }}"
        )
        guard = ""
    elif handler_variant == "clean_guarded":
        body = (
            "List<Account> rows = [SELECT Id FROM Account WITH USER_MODE];\n"
            "        System.debug(rows);"
        )
        guard = "    private static Boolean hasRun = false;\n"
    elif handler_variant == "dynamic":
        body = (
            "String q = 'SELECT Id FROM Account';\n"
            "        List<Account> rows = Database.query(q);\n"
            "        System.debug(rows);"
        )
        guard = ""
    else:
        body = (
            f"for ({obj} rec : newList) {{\n"
            f"        List<Account> rows = [SELECT Id FROM Account WHERE Id = :rec.Id];\n"
            f"        System.debug(rows);\n    }}"
        )
        guard = "    private static Boolean hasRun = false;\n"
    handler_raw = (
        f"public with sharing class {handler_name} {{\n{guard}"
        f"    public static void onAfterUpdate(List<{obj}> newList, Map<Id, {obj}> oldMap) {{\n"
        f"        {body}\n    }}\n}}"
    )
    comps.append(_comp(
        f"Apex:{handler_name}", "ApexClass", None,
        f"classes/{handler_name}.cls", handler_raw,
        refs={"sobjects": [obj, "Account"], "classes": [handler_name], "fields": [status_field]},
    ))
    workflow_raw = (
        f"<Workflow><rules><fullName>Sync_On_{status_field}</fullName><active>{str(workflow_active).lower()}</active>"
        f"<formula>NOT(ISBLANK({status_field}))</formula></rules>"
        f"<fieldUpdates><fullName>Sync_{status_field}</fullName><field>{status_field}</field>"
        f"<operation>Literal</operation><literalValue>Synced</literalValue><notifyAssignee>false</notifyAssignee>"
        f"<reevaluateOnChange>{str(workflow_reevaluate).lower()}</reevaluateOnChange></fieldUpdates></Workflow>"
    )
    comps.append(_comp(
        f"WorkflowRule:{obj}.Sync_On_{status_field}", "WorkflowRule", obj,
        f"workflows/{obj}.workflow-meta.xml", workflow_raw, steps=[10],
        refs={
            "sobjects": [obj],
            "rules": [f"Sync_On_{status_field}"],
            "active_rules": [f"Sync_On_{status_field}"] if workflow_active else [],
            "fields": [status_field],
            "reevaluate_on_change": ["true" if workflow_reevaluate else "false"],
        },
    ))
    return comps


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate LoRA training data")
    parser.add_argument("--orgs", type=int, default=800)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output", default=str(REPO_ROOT / "benchmarks" / "results" / "training_data.jsonl"))
    parser.add_argument("--corpus-root", default="/tmp/orgpulse-corpus")
    args = parser.parse_args(argv)

    examples = []
    corpus_root = Path(args.corpus_root)
    for repo in ("dreamhouse-lwc", "ebikes-lwc", "lwc-recipes"):
        root = corpus_root / repo
        if root.exists():
            comps = parse_sfdx_directory(root)
            examples += _examples_for_components("corpus", repo, comps)
    fixture = REPO_ROOT / "fixtures" / "synthetic_sfdx"
    examples += _examples_for_components(
        "corpus", "synthetic_sfdx", parse_sfdx_directory(fixture)
    )
    rng = random.Random(args.seed)
    for index in range(args.orgs):
        examples += _examples_for_components(
            "synthetic_generated", f"generated_org_{index}", generate_org(rng, index)
        )

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8") as handle:
        for example in examples:
            handle.write(json.dumps(example) + "\n")
    findings_dist = Counter(len(e["response"]["findings"]) for e in examples)
    summary = {
        "examples": len(examples),
        "by_source": dict(Counter(e["source"] for e in examples)),
        "by_repo_top": dict(Counter(e["repo"] for e in examples).most_common(8)),
        "findings_per_example": {str(k): findings_dist[k] for k in sorted(findings_dist)},
        "clean_examples": findings_dist.get(0, 0),
        "approx_prompt_tokens_total": sum(e["approx_tokens"] for e in examples),
        "output": str(output),
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
