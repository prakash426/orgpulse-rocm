import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from orgpulse.ui.dashboard import (  # noqa: E402
    BUBBLES_HTML,
    DASHBOARD_CSS,
    LIVE_MODEL_OPTIONS,
    RULE_TITLES,
    SEVERITY_TITLES,
    VERDICT_TITLES,
    build_graph_html,
    build_graph_svg,
    graph_legend_lines,
    build_report_markdown,
    list_targets,
    load_project,
    project_stats,
    severity_color,
    slice_component_ids,
)
from orgpulse.graph import extract_sobject_subgraph  # noqa: E402

SYNTHETIC = str(REPO_ROOT / "fixtures" / "synthetic_sfdx")


def test_load_project_synthetic_counts():
    components, findings, graph = load_project(SYNTHETIC)
    assert len(components) == 13
    assert len(findings) == 4
    stats = project_stats(graph)
    assert stats["node_count"] == 16
    assert stats["edge_count"] == 36
    assert stats["static_verified"] == 21
    assert stats["inferred"] == 15


def test_list_targets_includes_opportunity():
    components, _findings, graph = load_project(SYNTHETIC)
    targets = list_targets(components, graph)
    assert "Opportunity" in targets
    assert "Account" in targets
    assert "OpportunityLineItem" in targets


def test_graph_html_contains_hub_and_edge_labels():
    _components, _findings, graph = load_project(SYNTHETIC)
    html = build_graph_html(graph, "Opportunity", max_hops=2)
    assert "SObject:Opportunity" in html
    assert "Flow:Opp_Auto_Approve_AfterSave" in html
    assert "TRIGGERS_FLOW" in html
    assert "RollUpSummary:Opportunity.Total_Discounted_Lines__c" in html


def test_graph_svg_is_fixed_layout_with_drag():
    _components, _findings, graph = load_project(SYNTHETIC)
    svg = build_graph_svg(graph, "Opportunity", max_hops=2)
    assert "<svg" in svg
    assert 'data-id="SObject:Opportunity"' in svg
    assert 'class="edge"' in svg
    assert "pointerdown" in svg
    # Deterministic: same input gives identical output, hub at exact center.
    assert svg == build_graph_svg(graph, "Opportunity", max_hops=2)
    assert "620.0" in svg and "430.0" in svg
    assert "auto-align-btn" in svg and "Auto-align" in svg
    assert "resetLayout" in svg
    # Legend moved below the map in the page (owner screenshot: it covered
    # node labels inside the map), so the wording now lives in the helper.
    assert "How to read this map" not in svg
    assert "Proven link (written in the file)" in "\n".join(graph_legend_lines(["Flow"]))
    assert "HOP 1" in svg
    assert "bgGrad" in svg


def test_report_markdown_has_timeline_and_finding():
    components, findings, graph = load_project(SYNTHETIC)
    subgraph = extract_sobject_subgraph(graph, ["Opportunity"], max_hops=2)
    report = build_report_markdown("Opportunity", components, findings, subgraph)
    assert "# OrgPulse check: Opportunity" in report
    assert "step 14" in report
    assert "DET-001" in report
    assert "Query or save inside a loop" in report
    assert "Save order (what runs when a record is saved)" in report
    assert slice_component_ids(subgraph, components)


def test_severity_colors_distinct():
    colors = {severity_color(s) for s in ("CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO")}
    assert len(colors) == 5


def test_live_model_selector_restricted_to_verified_vllm_model():
    # orgpulse-lora is excluded on purpose (F7/R-06): vLLM fused-MoE LoRA
    # loading crashes, so the adapter stays an offline Evaluation result.
    assert LIVE_MODEL_OPTIONS == ["orgpulse-coder"]


def test_plain_language_titles_cover_all_rules_verdicts_and_severities():
    assert set(RULE_TITLES) == {"DET-001", "DET-002", "DET-003", "DET-004", "DET-005"}
    assert RULE_TITLES["DET-001"] == "Query or save inside a loop"
    assert VERDICT_TITLES["VERIFIED"] == "Quote checked"
    assert VERDICT_TITLES["UNVERIFIED_REJECTED"] == "Quote not found"
    assert SEVERITY_TITLES["CRITICAL"] == "Fix first"
    assert all(titles for titles in RULE_TITLES.values())


def test_design_css_has_tabs_buttons_glass_and_bubbles():
    assert "stTabs" in DASHBOARD_CSS
    assert "stButton" in DASHBOARD_CSS
    assert "backdrop-filter" in DASHBOARD_CSS
    assert "orgpulse-bubbles" in DASHBOARD_CSS
    assert "orgpulse-bubbles" in BUBBLES_HTML
    assert "orgpulse-float" in DASHBOARD_CSS
