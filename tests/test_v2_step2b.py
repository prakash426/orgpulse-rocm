import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from orgpulse.analysis import (  # noqa: E402
    assess_cicd_risk,
    get_file_history,
    inspect_cpq_hooks,
)
from orgpulse.graph import build_field_dependency_graph  # noqa: E402
from orgpulse.parser import parse_sfdx_directory, run_static_rules  # noqa: E402
from orgpulse.parser.security_parser import parse_security_files  # noqa: E402
from orgpulse.parser.ui_parser import parse_ui_sources  # noqa: E402

V2 = REPO_ROOT / "fixtures" / "v2_expanded_sfdx" / "main" / "default"
PERMSET_QUOTE = "Sales_Ops_Elevated"


def _load():
    components = parse_sfdx_directory(V2)
    findings = run_static_rules(components)
    return components, findings


def test_permset_crud_and_fls_extraction():
    results = parse_security_files(V2)
    assert len(results) == 1
    result = results[0]
    assert result.component_id == "PermissionSet:Sales_Ops_Elevated"
    assert result.modify_all_records is True
    assert result.view_all_records is True
    assert "G13" in result.limitation
    tier = next(p for p in result.object_permissions if p.object == "Discount_Tier__c")
    assert tier.allow_create is True
    assert tier.allow_read is True
    assert tier.allow_edit is True
    assert tier.allow_delete is False
    assert tier.modify_all_records is True
    fls = {f.field: f for f in result.field_permissions}
    assert fls["Discount_Tier__c.Tier_Percent__c"].editable is True
    assert fls["Discount_Tier__c.Tier_Percent__c"].readable is True
    assert fls["Lead.Lead_Score__c"].readable is True


def test_lwc_flexipage_layout_parsing_and_wiring():
    ui = {c.component_id: c for c in parse_ui_sources(V2)}
    assert "LWC:discountCalculator" in ui
    assert "FlexiPage:Case_Record_Page" in ui
    assert any(cid.startswith("Layout:") for cid in ui)

    components, findings = _load()
    graph = build_field_dependency_graph(components, findings, ui_root=V2)
    assert "LWC:discountCalculator" in graph
    apex_edge = graph.get_edge_data(
        "LWC:discountCalculator", "Apex:LeadTriggerHandler"
    )
    assert apex_edge is not None
    assert apex_edge["rel"] == "CALLS_APEX"
    assert apex_edge["confidence"] == "STATIC_VERIFIED"
    assert "@salesforce/apex" in apex_edge["evidence"]
    tier_edge = graph.get_edge_data(
        "LWC:discountCalculator", "Field:Discount_Tier__c.Tier_Percent__c"
    )
    assert tier_edge is not None
    assert tier_edge["rel"] == "READS_FIELD"

    assert "FlexiPage:Case_Record_Page" in graph
    flow_edge = graph.get_edge_data(
        "FlexiPage:Case_Record_Page", "Flow:Case_Escalation_Flow"
    )
    assert flow_edge is not None
    assert flow_edge["rel"] == "REFERENCES_FLOW"
    assert flow_edge["confidence"] == "STATIC_VERIFIED"

    layout_ids = [cid for cid in ui if cid.startswith("Layout:")]
    assert layout_ids
    layout = layout_ids[0]
    assert graph.get_edge_data(layout, "Field:Case.SLA_Tier__c") is not None


def test_cpq_inspector_g11_boundary_always_present():
    components, _findings = _load()
    inspection = inspect_cpq_hooks(components)
    assert (
        inspection.boundary_notice
        == "Custom SBQQ metadata hooks only; CPQ Price/Product/Lookup rules "
        "reside in database records and managed-package Apex not visible "
        "in metadata XML"
    )
    assert inspection.objects == ["SBQQ__Quote__c"]
    ids = {c.component_id for c in inspection.components}
    assert "Field:SBQQ__Quote__c.Discount_Override_Pct__c" in ids
    assert any(cid.startswith("Flow:SBQQ_Quote_Sync") for cid in ids)


def test_git_history_graceful_fallback_and_repo_file():
    assert get_file_history("/tmp") == []
    assert get_file_history("/tmp/definitely-not-here-12345.cls") == []
    history = get_file_history(REPO_ROOT / "scripts" / "secret_scan.py", max_count=2)
    assert history
    assert len(history[0].hash) >= 7
    assert history[0].date  # YYYY-MM-DD from --date=short


def test_cicd_risk_on_synthetic_lead_handler_change():
    components, findings = _load()
    graph = build_field_dependency_graph(components, findings, ui_root=V2)
    result = assess_cicd_risk(
        ["main/default/classes/LeadTriggerHandler.cls"],
        components,
        findings,
        graph,
    )
    assert "Lead" in result.affected_sobjects
    assert "Trigger:LeadTrigger" in result.blast_radius_components
    assert result.findings_in_blast_radius
    assert result.risk_rating in {"HIGH", "CRITICAL"}
    assert result.regression_checklist
    assert result.review_only_notice.startswith("Review-only recommendation:")
    assert "Lead" in result.health_scores
