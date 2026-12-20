"""UI beautify fixes: grouped graph layout, cap, zoom/pan, save-order explainer, symbols."""

import math
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from orgpulse.graph import build_dependency_graph  # noqa: E402
from orgpulse.parser import parse_sfdx_directory, run_static_rules  # noqa: E402
from orgpulse.ui.dashboard import (  # noqa: E402
    CUSTOM_PRESET_LABEL,
    DEFAULT_PRESET,
    PRESETS,
    RULE_CATEGORY_LABELS,
    RULE_SYMBOLS,
    SEVERITY_SHAPES,
    _badge,
    _cap_subgraph_nodes,
    _check_badge,
    _layout_positions,
    build_graph_svg,
    cross_object_lines,
    graph_legend_lines,
    group_unused_by_kind,
    idle_expired,
    preset_options,
    project_location_label,
    save_order_rows,
    unused_group_html,
)

SYNTH = REPO_ROOT / "fixtures" / "synthetic_sfdx"


def _fabricated_subgraph():
    nodes = [{"id": "SObject:Opportunity", "kind": "SObject"}]
    edges = []
    for i in range(3):
        vid = f"ValidationRule:Opportunity.V{i}"
        fid = f"Flow:F{i}"
        fld = f"Field:Opportunity.Field{i}"
        nodes += [
            {"id": vid, "kind": "ValidationRule"},
            {"id": fid, "kind": "Flow"},
            {"id": fld, "kind": "ObjectField"},
        ]
        for nid in (vid, fid, fld):
            edges.append({"source": "SObject:Opportunity", "target": nid})
    return {"nodes": nodes, "edges": edges, "execution_timeline": []}


def test_layout_groups_same_kinds_into_contiguous_arcs():
    sub = _fabricated_subgraph()
    positions = _layout_positions(sub, "Opportunity", 1)
    cx, cy = positions["SObject:Opportunity"]

    def angle(nid):
        x, y = positions[nid]
        return math.atan2(y - cy, x - cx)

    ordered = sorted(
        (n["id"] for n in sub["nodes"] if n["id"] != "SObject:Opportunity"),
        key=angle,
    )
    kinds = {
        n["id"]: n["kind"] for n in sub["nodes"]
    }
    runs = []
    for nid in ordered:
        if not runs or runs[-1] != kinds[nid]:
            runs.append(kinds[nid])
    # Each kind forms a single contiguous run (wrap-around allowed once).
    assert len(runs) <= len(set(runs)) + 1, f"kinds interleaved: {runs}"
    assert set(runs) == {"ValidationRule", "Flow", "ObjectField"}


def test_cap_keeps_hub_and_closest_nodes():
    nodes = [{"id": "SObject:Opportunity", "kind": "SObject"}]
    edges = []
    for i in range(300):
        nid = f"Field:Opportunity.F{i}"
        nodes.append({"id": nid, "kind": "ObjectField"})
        edges.append({"source": "SObject:Opportunity", "target": nid})
    sub = {"nodes": nodes, "edges": edges, "execution_timeline": []}
    capped, total = _cap_subgraph_nodes(sub, "Opportunity", max_nodes=220)
    assert total == 301
    assert len(capped["nodes"]) == 220
    assert "SObject:Opportunity" in {n["id"] for n in capped["nodes"]}


def test_svg_has_zoom_controls_and_no_cap_notice_when_small():
    components = parse_sfdx_directory(SYNTH)
    graph = build_dependency_graph(components, run_static_rules(components))
    svg = build_graph_svg(graph, "Opportunity", max_hops=2)
    assert 'id="zoom-in-btn"' in svg
    assert 'id="zoom-out-btn"' in svg
    assert 'id="zoom-reset-btn"' in svg
    assert "setView" in svg and "wheel" in svg
    assert "Showing the" not in svg
    # Determinism preserved with the grouped layout.
    assert svg == build_graph_svg(graph, "Opportunity", max_hops=2)


def test_save_order_rows_cover_all_16_steps_with_dml_filter():
    rows = save_order_rows({3: ["Flow:MyFlow"], 5: ["ValidationRule:Opportunity.X"]}, "Updated")
    assert [r["Step"] for r in rows] == list(range(1, 17))
    by_step = {r["Step"]: r for r in rows}
    assert "Before-save flows" in by_step[3]["What happens"]
    assert "Flow:MyFlow" in by_step[3]["In your files"]
    assert "Validation rules" in by_step[5]["What happens"]
    assert by_step[1]["In your files"] == "Nothing in your files runs here"
    assert by_step[16]["Runs when a record is updated"] == "Yes"
    deleted = {r["Step"]: r for r in save_order_rows({}, "Deleted")}
    assert deleted[14]["Runs when a record is deleted"] == "No"
    assert deleted[8]["Runs when a record is deleted"] == "Yes"


def test_rule_symbols_cover_all_det_codes():
    for code in ["DET-001", "DET-002", "DET-003", "DET-004", "DET-005"]:
        assert code in RULE_SYMBOLS and RULE_SYMBOLS[code]
        assert code in RULE_CATEGORY_LABELS and RULE_CATEGORY_LABELS[code]
    for sev in ["CRITICAL", "HIGH", "MEDIUM", "LOW"]:
        assert SEVERITY_SHAPES[sev]


def test_apptest_help_texts_and_hops_range():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=180)
    at.run()
    assert not at.exception, f"dashboard raised: {at.exception}"
    sliders = {s.label: s for s in at.slider}
    hops = sliders["How far to look (steps from the object)"]
    assert hops.max == 5
    assert "directly connected" in (hops.help or "")
    selects = {s.label: s for s in at.selectbox}
    org_picker = selects["Org to check"]
    assert "Test org" in org_picker.options
    assert "Dreamhouse app" in org_picker.options
    assert not any("Practice problems" in o or "synthetic" in o for o in org_picker.options)
    assert "__c" in (selects["Object"].help or "")
    assert "nothing to choose" in (selects["AI check (GPU model)"].help or "")


def test_theme_config_is_explicit_light_and_no_raw_badge_html_visible():
    config = (REPO_ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8")
    assert 'base = "light"' in config
    assert "textColor" in config
    # Every markdown call that carries a badge must opt into HTML rendering,
    # otherwise Streamlit prints the span markup as literal text (owner bug).
    source = (REPO_ROOT / "src" / "orgpulse" / "ui" / "dashboard.py").read_text(encoding="utf-8")
    lines = source.splitlines()
    checked = 0
    for idx, line in enumerate(lines):
        if "st.markdown(" in line:
            window = "\n".join(lines[idx: idx + 7])
            if "_badge" in window or "_quote_badge" in window:
                assert "unsafe_allow_html=True" in window, f"badge markdown without HTML flag near line {idx + 1}"
                checked += 1
    assert checked >= 5, f"expected several badge markdown calls, found {checked}"


def test_enter_hint_hidden_and_no_placeholders():
    source = (REPO_ROOT / "src" / "orgpulse" / "ui" / "dashboard.py").read_text(encoding="utf-8")
    # Streamlit's right-side Press Enter hint element is hidden entirely.
    assert 'div[data-testid="InputInstructions"] { display: none' in source
    # Padding workaround from the previous fix must be gone.
    assert "padding-right: 10rem" not in source
    # Salesforce-style help icons instead of placeholders, everywhere.
    assert "placeholder=" not in source


def test_element_animations_disabled_no_fade_replay():
    # Streamlit replays fade-in animations on changed elements each rerun;
    # tabs 2-5 looked washed out in screenshots. Animations stay off.
    source = (REPO_ROOT / "src" / "orgpulse" / "ui" / "dashboard.py").read_text(encoding="utf-8")
    assert ".stApp *, .stApp *::before, .stApp *::after { animation: none !important; transition: none !important; }" in source


def test_org_names_are_specific_app_names():
    # Owner call: pick by the app or org name, never by folder jargon.
    assert DEFAULT_PRESET == "Test org"
    assert PRESETS["Test org"].name == "synthetic_sfdx"
    assert PRESETS["Dreamhouse app"].name == "oss_dreamhouse"
    picker_names = " ".join(PRESETS)
    assert "Practice problems" not in picker_names
    assert "synthetic" not in picker_names.lower()


def test_preset_options_show_own_orgs_and_skip_missing_folders(tmp_path):
    pathway = tmp_path / "Pathway"
    pathway.mkdir()
    options = preset_options(local_orgs_root=tmp_path)
    # An org the owner copied to this computer shows under its own name.
    assert options["Pathway"] == pathway
    assert list(options)[0] == "Pathway"
    # Built in samples on disk are offered; missing downloads are skipped.
    assert "Test org" in options
    assert "Dreamhouse app" in options
    assert not any("Downloaded sample" in name for name in options)


def test_buttons_have_visible_press_effect_despite_global_animation_off():
    source = (REPO_ROOT / "src" / "orgpulse" / "ui" / "dashboard.py").read_text(encoding="utf-8")
    # Pressed state: the button sinks with a collapsed shadow (bubble press).
    assert 'div[data-testid="stButton"] > button:active' in source
    assert 'div[data-testid="stDownloadButton"] > button:active' in source
    # Standard Salesforce pressed state (see SLDS test below): sinks 1px with
    # an inset shadow instead of the earlier bubble pop.
    assert "translateY(1px)" in source
    assert "inset 0 2px 4px rgba(27,27,27,.16)" in source
    # The global animation kill switch comes first, then a narrow exemption
    # restores transitions for buttons only, so the press feels smooth.
    kill = source.index("transition: none !important; }")
    exempt = source.index('div[data-testid="stDownloadButton"] > button { transition: transform .12s ease')
    assert kill < exempt
    # Reduced motion visitors get no movement and no transition.
    assert "@media (prefers-reduced-motion: reduce)" in source


def test_custom_folder_label_restored_to_plain_words():
    assert CUSTOM_PRESET_LABEL == "A folder on this computer…"


def test_scorecard_details_title_and_note_card():
    source = (REPO_ROOT / "src" / "orgpulse" / "ui" / "dashboard.py").read_text(encoding="utf-8")
    assert 'st.expander("Scorecard details")' in source
    assert "Why each score dropped" not in source
    # Rephrased static note rendered as a readable note card, not a caption.
    assert ".orgpulse-note {" in source
    assert "font-size:15.5px" in source
    assert "File check only" in source
    assert "Static SFDX check only:" not in source


def test_unused_grouped_by_kind_with_readable_badge():
    from types import SimpleNamespace

    items = [
        SimpleNamespace(component_id="ApexClass:Foo", kind="ApexClass", sobject="Account"),
        SimpleNamespace(component_id="Field:Account.Old__c", kind="ObjectField", sobject="Account"),
        SimpleNamespace(component_id="Flow:OldFlow", kind="Flow", sobject="Opportunity"),
        SimpleNamespace(component_id="Field:Lead.Junk__c", kind="ObjectField", sobject="Lead"),
    ]
    groups = group_unused_by_kind(items)
    assert list(groups) == ["Apex classes", "Flows", "Fields"]
    assert [i.component_id for i in groups["Fields"]] == [
        "Field:Account.Old__c",
        "Field:Lead.Junk__c",
    ]
    badge = _check_badge()
    # Dark text on a light amber ground, readable at a glance.
    assert "background:#fef3c7" in badge
    assert "color:#92400e" in badge
    assert "Check before deleting" in badge
    html = unused_group_html(groups["Fields"])
    assert "Field:Account.Old__c" in html
    assert "orgpulse-unused-table" in html


def test_graph_rendered_in_frame_and_legend_below_graph():
    source = (REPO_ROOT / "src" / "orgpulse" / "ui" / "dashboard.py").read_text(encoding="utf-8")
    # Browser code inside plain markdown gets stripped, so the map must be
    # rendered in its own frame for drag, zoom and auto-align to work.
    assert "st.components.v1.html(" in source
    assert "build_graph_html(graph, _target" in source
    assert "st.markdown(build_graph_svg(graph, _target" not in source
    lines = graph_legend_lines(["Flow", "ObjectField"])
    joined = "\n".join(lines)
    assert "Proven link (written in the file)" in joined
    assert "Likely link (matched by pattern)" in joined
    assert "Flow" in joined and "Field" in joined


def test_crowded_dreamhouse_case_graph_gets_bigger_canvas():
    import re

    from orgpulse.ui.dashboard import load_project

    _components, _findings, graph = load_project(REPO_ROOT / "fixtures" / "oss_dreamhouse")
    # Owner screenshot: Case at 3+ steps out puts 35 fields on one ring.
    svg = build_graph_svg(graph, "Case", max_hops=5)
    assert "How to read this map" not in svg
    match = re.search(r'viewBox="0 0 (\d+) (\d+)"', svg)
    assert match is not None
    assert int(match.group(1)) > 1240


def test_loading_spinner_centered_large_and_spinning():
    source = (REPO_ROOT / "src" / "orgpulse" / "ui" / "dashboard.py").read_text(encoding="utf-8")
    assert '[data-testid="stLoadingSpinner"]' in source
    assert "orgpulse-spin" in source
    assert "Loading…" in source
    # The spinner survives the global animation kill switch (exemption rule).
    kill = source.index(".stApp *, .stApp *::before, .stApp *::after { animation: none")
    spin = source.index('[data-testid="stLoadingSpinner"] svg')
    assert kill < spin


def test_idle_expired_after_ten_minutes():
    assert idle_expired(None, now=1000.0) is False
    assert idle_expired(1000.0, now=1599.0) is False
    assert idle_expired(1000.0, now=1601.0) is True


def test_badges_force_readable_text_color():
    # Page CSS colors spans dark, which made white badge text invisible on
    # dark grounds (owner screenshot). Inline color must win with !important.
    html = _badge("HIGH", "#c2410c")
    assert "color:#fff !important" in html
    assert "background:#c2410c" in html


def test_buttons_use_standard_salesforce_style():
    source = (REPO_ROOT / "src" / "orgpulse" / "ui" / "dashboard.py").read_text(encoding="utf-8")
    # SLDS neutral button: white fill, gray border, 4px radius, dark gray text.
    assert "border: 1px solid #C9C9C9" in source
    assert "border-radius: 4px" in source
    assert '[data-testid="stButton"] > button[kind="primary"]' in source
    assert "#0176D3" in source
    # The old pale gradient button skin is gone from the live button rule.
    button_block = source[source.index('div[data-testid="stButton"] > button, div[data-testid="stDownloadButton"] > button {'):]
    assert "linear-gradient(180deg, rgba(255,255,255,.95)" not in button_block[:600]


def test_cross_object_lines_are_plain_sentences_without_keys():
    edges = [
        {"source": "SObject:Case", "target": "SObject:Property__c", "rel": "INFERRED_DML_OR_QUERY", "confidence": "INFERRED"},
        {"source": "SObject:Case", "target": "SObject:Property__c", "rel": "INFERRED_DML_OR_QUERY", "confidence": "INFERRED"},
        {"source": "SObject:Broker__c", "target": "SObject:Case", "rel": "LOOKUP", "confidence": "STATIC_VERIFIED"},
    ]
    lines = cross_object_lines(edges, "Case")
    joined = "\n".join(lines)
    assert "INFERRED" not in joined
    assert "STATIC_VERIFIED" not in joined
    assert "SObject:" not in joined
    assert "Property__c" in joined and "Broker__c" in joined
    assert len(lines) == 2
    source = (REPO_ROOT / "src" / "orgpulse" / "ui" / "dashboard.py").read_text(encoding="utf-8")
    assert "Cross-object knock-on effects" not in source
    assert "Also affects other objects" in source


def test_project_location_label_hides_technical_paths():
    built_in = project_location_label(REPO_ROOT / "fixtures" / "synthetic_sfdx")
    assert "synthetic_sfdx" not in built_in
    assert "Built into OrgPulse" in built_in
    custom = project_location_label(Path("somewhere/deep/path/Pathway"))
    assert custom == "Pathway"
    copied = project_location_label(REPO_ROOT / "local_orgs" / "Pathway")
    assert "Pathway" in copied
    assert "local_orgs" not in copied


def test_no_benchmarks_tab_in_final_dashboard():
    # Owner call: the evidence tab was for our own model checks and does
    # not belong in the final dashboard. Saved files stay in the repo.
    source = (REPO_ROOT / "src" / "orgpulse" / "ui" / "dashboard.py").read_text(encoding="utf-8")
    assert "Benchmarks & Evidence" not in source
    assert "tab_bench" not in source
    assert "BENCH_TITLES" not in source
    assert "plain_scorecard_text" not in source


def test_hero_banner_has_amd_program_pill_and_readme_has_no_red_badge():
    # Owner call Dec 20: program credit as a pill label at the top right of
    # the hero banner (CancerLens style), not a badge in the top badge row.
    import xml.etree.ElementTree as ET

    svg_text = (REPO_ROOT / "assets" / "orgpulse-hero.svg").read_text(encoding="utf-8")
    ET.fromstring(svg_text)
    assert "AMD AI DEVELOPER PROGRAM" in svg_text
    assert "#2dd4bf" in svg_text.lower()
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "badge/AMD-AI_Developer_Program" not in readme
