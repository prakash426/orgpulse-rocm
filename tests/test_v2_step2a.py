import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from orgpulse.analysis import compute_org_health, detect_potentially_unused  # noqa: E402
from orgpulse.graph import (  # noqa: E402
    build_dependency_graph,
    build_field_dependency_graph,
    extract_field_impact,
)
from orgpulse.parser import (  # noqa: E402
    list_objects_and_fields,
    parse_sfdx_directory,
    run_static_rules,
)

SYNTHETIC = REPO_ROOT / "fixtures" / "synthetic_sfdx"
V2 = REPO_ROOT / "fixtures" / "v2_expanded_sfdx" / "main" / "default"
DREAMHOUSE = REPO_ROOT / "fixtures" / "oss_dreamhouse"


def _load(root):
    components = parse_sfdx_directory(root)
    findings = run_static_rules(components)
    return components, findings


def test_dynamic_discovery_standard_and_custom_objects():
    synthetic_map = list_objects_and_fields(_load(SYNTHETIC)[0])
    assert "Discount_Approved__c" in synthetic_map["Opportunity"]
    assert synthetic_map["Opportunity"] == sorted(synthetic_map["Opportunity"])

    v2_map = list_objects_and_fields(_load(V2)[0])
    for obj in ("Lead", "Case", "Product2", "Discount_Tier__c", "SBQQ__Quote__c"):
        assert obj in v2_map, obj
    assert "Tier_Percent__c" in v2_map["Discount_Tier__c"]
    assert "Lead_Score__c" in v2_map["Lead"]

    dream_map = list_objects_and_fields(_load(DREAMHOUSE)[0])
    assert len(dream_map["Property__c"]) >= 10
    assert dream_map["Broker__c"]


def test_base_graph_default_behavior_preserved():
    components, findings = _load(SYNTHETIC)
    base = build_dependency_graph(components, findings)
    assert base.number_of_nodes() == 16
    assert base.number_of_edges() == 36
    field_graph = build_field_dependency_graph(components, findings)
    assert field_graph.number_of_edges() >= base.number_of_edges()
    assert "Field:Opportunity.Discount_Approved__c" in field_graph


def test_field_graph_typed_edges():
    components, findings = _load(SYNTHETIC)
    graph = build_field_dependency_graph(components, findings)
    field_id = "Field:Opportunity.Discount_Approved__c"
    assert graph.nodes[field_id]["kind"] == "ObjectField"
    hub_edge = graph.get_edge_data("SObject:Opportunity", field_id)
    assert hub_edge["rel"] == "HAS_FIELD"
    assert hub_edge["confidence"] == "STATIC_VERIFIED"
    validation = "ValidationRule:Opportunity.Require_Approval_Before_Close"
    assert graph.get_edge_data(validation, field_id)["rel"] == "VALIDATES_FIELD"
    summarize_edges = [
        (u, v)
        for u, v, d in graph.edges(data=True)
        if d.get("rel") == "SUMMARIZES_FIELD"
    ]
    assert summarize_edges


def test_field_impact_discount_approved_and_tier_percent():
    components, findings = _load(SYNTHETIC)
    graph = build_field_dependency_graph(components, findings)
    impact = extract_field_impact(graph, "Field:Opportunity.Discount_Approved__c")
    assert "Flow:Opp_Auto_Approve_AfterSave" in impact["impacted_components"]
    assert (
        "ValidationRule:Opportunity.Require_Approval_Before_Close"
        in impact["impacted_components"]
    )
    assert 5 in impact["save_order_steps"] and 14 in impact["save_order_steps"]
    assert "Opportunity" in impact["impacted_sobjects"]
    assert impact["static_verified_edges"] > 0

    v2_components, v2_findings = _load(V2)
    v2_graph = build_field_dependency_graph(v2_components, v2_findings)
    tier_impact = extract_field_impact(
        v2_graph, "Field:Discount_Tier__c.Tier_Percent__c"
    )
    assert "Discount_Tier__c" in tier_impact["impacted_sobjects"]
    assert "Apex:LeadTriggerHandler" in tier_impact["impacted_components"]
    assert tier_impact["inferred_edges"] >= 1


def test_extract_field_impact_unknown_field_empty():
    components, findings = _load(SYNTHETIC)
    graph = build_field_dependency_graph(components, findings)
    impact = extract_field_impact(graph, "Field:Nope.Missing__c")
    assert impact["impacted_components"] == []
    assert impact["static_verified_edges"] == 0


def test_health_scores_account_healthy_flawed_objects_lower():
    components, findings = _load(SYNTHETIC)
    graph = build_field_dependency_graph(components, findings)
    org = compute_org_health(components, findings, graph)
    by_obj = {o.sobject: o for o in org.objects}
    assert by_obj["Account"].score >= 85
    assert by_obj["Account"].band == "HEALTHY"
    assert by_obj["Account"].finding_count == 0
    assert by_obj["Opportunity"].score < 85
    assert by_obj["Opportunity"].deductions  # itemized breakdown present
    assert org.unattributed_findings == 0
    assert 0 <= org.score <= 100

    v2_components, v2_findings = _load(V2)
    v2_graph = build_field_dependency_graph(v2_components, v2_findings)
    v2_org = compute_org_health(v2_components, v2_findings, v2_graph)
    v2_by_obj = {o.sobject: o for o in v2_org.objects}
    assert v2_by_obj["Lead"].score < 85
    assert v2_by_obj["Case"].score < 85
    case_codes = {d.code for d in v2_by_obj["Case"].deductions}
    assert "eol_workflow_rule" in case_codes
    assert "workflow_reevaluate_on_change" in case_codes


def test_unused_detector_flags_dummy_not_active():
    components, findings = _load(SYNTHETIC)
    graph = build_field_dependency_graph(components, findings)
    unused_ids = {c.component_id for c in detect_potentially_unused(components, graph)}
    assert "Field:Account.Health_Status__c" in unused_ids
    assert "Field:Opportunity.Discount_Approved__c" not in unused_ids

    v2_components, v2_findings = _load(V2)
    v2_graph = build_field_dependency_graph(v2_components, v2_findings)
    v2_unused = {
        c.component_id: c
        for c in detect_potentially_unused(v2_components, v2_graph)
    }
    assert "Field:Discount_Tier__c.Auto_Apply__c" in v2_unused
    candidate = v2_unused["Field:Discount_Tier__c.Auto_Apply__c"]
    assert candidate.status == "POTENTIALLY_UNUSED_STATIC_ONLY"
    assert candidate.caveat.startswith("Static SFDX check only:")
    assert "Field:SBQQ__Quote__c.Discount_Override_Pct__c" not in v2_unused
