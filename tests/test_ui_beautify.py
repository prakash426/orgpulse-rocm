"""UI beautify fixes: grouped graph layout, cap, zoom/pan, save-order explainer, symbols."""

import math
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from orgpulse.graph import build_dependency_graph  # noqa: E402
from orgpulse.parser import parse_sfdx_directory, run_static_rules  # noqa: E402
from orgpulse.ui.dashboard import (  # noqa: E402
    RULE_CATEGORY_LABELS,
    RULE_SYMBOLS,
    SEVERITY_SHAPES,
    _cap_subgraph_nodes,
    _layout_positions,
    build_graph_svg,
    save_order_rows,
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
    assert "__c" in (selects["Object"].help or "")
    assert "orgpulse-local" in (selects["AI check (GPU model)"].help or "") or "adapter" in (selects["AI check (GPU model)"].help or "")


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
