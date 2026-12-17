import sys
from collections import Counter
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from orgpulse.parser import (  # noqa: E402
    MAX_FILE_BYTES,
    parse_sfdx_directory,
    run_static_rules,
)

SYNTHETIC_ROOT = REPO_ROOT / "fixtures" / "synthetic_sfdx"
OSS_ROOT = REPO_ROOT / "fixtures" / "oss_dreamhouse"


def test_size_limit_yields_skipped_size(tmp_path):
    payload = "<CustomField>" + ("x" * (MAX_FILE_BYTES + 16)) + "</CustomField>"
    (tmp_path / "Huge__c.field-meta.xml").write_text(payload, encoding="utf-8")
    components = parse_sfdx_directory(tmp_path)
    assert len(components) == 1
    assert components[0].parse_status == "SKIPPED_SIZE"


def test_xxe_and_entity_expansion_blocked_safely(tmp_path):
    xxe = """<?xml version="1.0"?>
<!DOCTYPE Flow [ <!ENTITY xxe SYSTEM "file:///etc/passwd"> ]>
<Flow xmlns="http://soap.sforce.com/2006/04/metadata">
    <description>&xxe;</description>
</Flow>
"""
    laughs = """<?xml version="1.0"?>
<!DOCTYPE CustomField [
  <!ENTITY a "burstburstburstburst">
  <!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">
  <!ENTITY c "&b;&b;&b;&b;&b;&b;&b;&b;&b;&b;">
]>
<CustomField xmlns="http://soap.sforce.com/2006/04/metadata">
    <fullName>Laughs__c</fullName>
    <description>&c;</description>
</CustomField>
"""
    (tmp_path / "Evil.flow-meta.xml").write_text(xxe, encoding="utf-8")
    (tmp_path / "Laughs__c.field-meta.xml").write_text(laughs, encoding="utf-8")
    components = parse_sfdx_directory(tmp_path)
    assert len(components) == 2
    assert all(c.parse_status == "ERROR" for c in components)
    combined = "\n".join(c.raw_text + c.normalized_summary for c in components)
    assert "root:" not in combined
    assert len(combined) < 10000


def test_before_save_flow_maps_to_step_3(tmp_path):
    flow = """<?xml version="1.0" encoding="UTF-8"?>
<Flow xmlns="http://soap.sforce.com/2006/04/metadata">
    <apiVersion>62.0</apiVersion>
    <description>Before save unit fixture.</description>
    <label>Before Save Fixture</label>
    <processType>AutoLaunchedFlow</processType>
    <start>
        <locationX>100</locationX>
        <locationY>0</locationY>
        <connector><targetReference>Only_Node</targetReference></connector>
        <object>Account</object>
        <recordTriggerType>Update</recordTriggerType>
        <triggerType>RecordBeforeSave</triggerType>
    </start>
</Flow>
"""
    (tmp_path / "Before_Save_Fixture.flow-meta.xml").write_text(
        flow, encoding="utf-8"
    )
    components = parse_sfdx_directory(tmp_path)
    assert len(components) == 1
    assert components[0].save_order_steps == [3]
    assert components[0].sobject == "Account"
    assert "locationX" not in components[0].normalized_summary
    assert "connector" not in components[0].normalized_summary


def test_synthetic_parses_all_types_with_expected_steps():
    components = parse_sfdx_directory(SYNTHETIC_ROOT)
    assert components
    assert all(c.parse_status == "OK" for c in components)
    kinds = {c.kind for c in components}
    assert kinds == {
        "ObjectField",
        "RollUpSummary",
        "ValidationRule",
        "Flow",
        "Trigger",
        "ApexClass",
        "WorkflowRule",
    }
    steps = {step for c in components for step in c.save_order_steps}
    assert {4, 5, 8, 10, 14, 16} <= steps
    by_id = {c.component_id: c for c in components}
    assert by_id["Trigger:OpportunityTrigger"].save_order_steps == [8]
    assert by_id["Trigger:AccountTrigger"].save_order_steps == [4]
    assert by_id["Flow:Opp_Auto_Approve_AfterSave"].save_order_steps == [14]
    assert by_id["Flow:Opportunity_Sync_Flow"].save_order_steps == [14]
    rollup = by_id["Field:Opportunity.Total_Discounted_Lines__c"]
    assert rollup.kind == "RollUpSummary"
    assert rollup.save_order_steps == [16]
    assert rollup.references["summary_operations"] == ["sum"]
    validation = by_id["ValidationRule:Opportunity.Require_Approval_Before_Close"]
    assert validation.save_order_steps == [5]
    workflow = by_id["WorkflowRule:Opportunity.Sync_On_Stage_Change"]
    assert workflow.save_order_steps == [10]
    assert workflow.references["reevaluate_on_change"] == ["true"]


def test_static_rules_on_synthetic_fixture():
    components = parse_sfdx_directory(SYNTHETIC_ROOT)
    findings = run_static_rules(components)
    by_id = {c.component_id: c for c in components}
    for finding in findings:
        assert finding.exact_quote in by_id[finding.component_id].raw_text
    det001 = [f for f in findings if f.rule_id == "DET-001"]
    assert any(
        f.component_id == "Apex:OpportunityTriggerHandler" for f in det001
    )
    det002_ids = {
        f.component_id for f in findings if f.rule_id == "DET-002"
    }
    assert "Apex:OpportunityTriggerHandler" in det002_ids
    assert "Trigger:OpportunityTrigger" in det002_ids
    det003 = [f for f in findings if f.rule_id == "DET-003"]
    assert det003 and all(f.severity == "HIGH" for f in det003)
    assert all(
        f.component_id.startswith("WorkflowRule:Opportunity") for f in det003
    )
    clean_ids = {"Trigger:AccountTrigger", "Apex:AccountTriggerHandler"}
    clean_findings = [f for f in findings if f.component_id in clean_ids]
    assert not [
        f for f in clean_findings if f.severity in {"CRITICAL", "HIGH"}
    ]
    assert clean_findings == []


def test_oss_dreamhouse_smoke_parses_without_errors():
    components = parse_sfdx_directory(OSS_ROOT)
    counts = Counter(c.kind for c in components)
    print(
        f"oss_dreamhouse components={len(components)} by_kind={dict(counts)}"
    )
    assert components
    assert all(c.parse_status != "ERROR" for c in components)
    assert counts["ObjectField"] > 0
    assert counts["ApexClass"] > 0
