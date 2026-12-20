"""OrgPulse dashboard data helpers (tested without a browser)."""

import html as html_lib
import json
import time
from functools import lru_cache
from pathlib import Path

import networkx as nx

import streamlit as st

from orgpulse.analysis import (
    assess_cicd_risk,
    compute_org_health,
    detect_potentially_unused,
    inspect_cpq_hooks,
    get_file_history,
)
from orgpulse.graph import (
    build_dependency_graph,
    build_field_dependency_graph,
    export_graph_json,
    extract_field_impact,
    extract_sobject_subgraph,
    graph_stats,
)
from orgpulse.ingest import list_authenticated_orgs, login_org, retrieve_selected_objects
from orgpulse.llm.context_packer import ComponentIndex
from orgpulse.llm.v2_workflows import (
    load_org,
    load_replay_power,
    load_replay_results,
    run_suite,
    verify_citations,
)
from orgpulse.parser import list_objects_and_fields, parse_sfdx_directory, run_static_rules
from orgpulse.parser.models import ParsedComponent, StaticFinding
from orgpulse.parser.security_parser import parse_security_files
from orgpulse.parser.ui_parser import parse_ui_sources

KIND_COLORS = {
    "SObject": "#334155",
    "Flow": "#0f766e",
    "Trigger": "#c2410c",
    "ApexClass": "#b45309",
    "ValidationRule": "#b91c1c",
    "WorkflowRule": "#9d174d",
    "RollUpSummary": "#15803d",
    "ObjectField": "#64748b",
}
SEVERITY_COLORS = {
    "CRITICAL": "#b91c1c",
    "HIGH": "#c2410c",
    "MEDIUM": "#b45309",
    "LOW": "#64748b",
    "INFO": "#475569",
}
VERDICT_COLORS = {
    "VERIFIED": "#15803d",
    "PARTIAL_UNSUPPORTED_PATH": "#b45309",
    "UNVERIFIED_REJECTED": "#b91c1c",
}

REPO_ROOT = Path(__file__).resolve().parents[3]
PRESETS = {
    "Test org": REPO_ROOT / "fixtures" / "synthetic_sfdx",
    "Dreamhouse app": REPO_ROOT / "fixtures" / "oss_dreamhouse",
    "Dreamhouse app (full LWC version)": Path("/tmp/orgpulse-corpus/dreamhouse-lwc"),
    "eBikes app (LWC version)": Path("/tmp/orgpulse-corpus/ebikes-lwc"),
    "Test org, larger sample": REPO_ROOT / "fixtures" / "v2_expanded_sfdx",
}
DEFAULT_PRESET = "Test org"
CUSTOM_PRESET_LABEL = "A folder on this computer…"


def preset_options(local_orgs_root: Path | None = None) -> dict[str, Path]:
    """Org picker choices: the owner's own copied orgs first, by folder name.

    An org copied down through the signed-in org panel lands in
    ``local_orgs/<name>/`` and shows under that name (for example Pathway).
    Built in samples follow, and any sample whose folder is not on this
    computer is left out instead of showing a choice that cannot open.
    """
    options: dict[str, Path] = {}
    root = local_orgs_root if local_orgs_root is not None else REPO_ROOT / "local_orgs"
    if root.exists():
        for child in sorted(p for p in root.iterdir() if p.is_dir()):
            options[child.name] = child
    for name, path in PRESETS.items():
        if path.exists() and name not in options:
            options[name] = path
    if not options:
        options[DEFAULT_PRESET] = PRESETS[DEFAULT_PRESET]
    return options
AI_MODE_LABEL = "AI check (GPU model)"
# Plain-language names for the built-in check rules (DET codes stay as the
# stable reference small-print next to the friendly title).
RULE_TITLES = {
    "DET-001": "Query or save inside a loop",
    "DET-002": "May run itself again (no safety guard)",
    "DET-003": "Old workflow rule still active",
    "DET-004": "Hidden connection decided at runtime",
    "DET-005": "Missing safety net, or formula hard to read",
}
# Visual symbols per rule category for the Problems list (shapes, not emoji).
RULE_SYMBOLS = {
    "DET-001": "↻",
    "DET-002": "⟳",
    "DET-003": "◷",
    "DET-004": "⧉",
    "DET-005": "ƒx",
}
RULE_CATEGORY_LABELS = {
    "DET-001": "Loop",
    "DET-002": "Runs itself again",
    "DET-003": "Old-style workflow",
    "DET-004": "Hidden link",
    "DET-005": "Safety net / formula",
}
SEVERITY_SHAPES = {"CRITICAL": "▲", "HIGH": "●", "MEDIUM": "■", "LOW": "◆", "INFO": "○"}
# Full Salesforce save order in OrgPulse step numbering. Steps owned by the
# parser (3, 4, 5, 8, 10, 14, 16) have plain names; the in-between steps are
# Salesforce's own system work, shown so the numbering stops looking gapped.
SAVE_ORDER_EXPLAINER = [
    (1, "Salesforce loads the record and its related records.", False),
    (2, "Salesforce loads the old values and prepares formula fields.", False),
    (3, "Before-save flows run (flows that fire when a record is saved).", True),
    (4, "Before-save Apex triggers run.", True),
    (5, "Validation rules check the record.", True),
    (6, "Salesforce checks further limits and duplicate rules.", False),
    (7, "Salesforce prepares the final record values to save.", False),
    (8, "After-save Apex triggers run.", True),
    (9, "Salesforce finishes system work before workflows.", False),
    (10, "Workflow rules and approval processes run.", True),
    (11, "Salesforce applies workflow field updates.", False),
    (12, "Salesforce prepares the remaining post-save work.", False),
    (13, "Salesforce finalises the saved record.", False),
    (14, "After-save flows run.", True),
    (15, "Salesforce runs remaining after-save system work.", False),
    (16, "Roll-up totals recalculate, which can save the parent record again.", True),
]
DML_STEP_INCLUSION = {
    "Created": {3, 4, 5, 8, 10, 14, 16},
    "Updated": {3, 4, 5, 8, 10, 14, 16},
    "Deleted": {4, 8},
}


def save_order_rows(components_by_step: dict, dml_action: str) -> list[dict]:
    """All 16 save-order steps with the user's files at each step."""
    included = DML_STEP_INCLUSION.get(dml_action, set())
    rows = []
    for step, what, from_files in SAVE_ORDER_EXPLAINER:
        here = sorted(components_by_step.get(step, []))
        rows.append(
            {
                "Step": step,
                "What happens": what,
                "In your files": ", ".join(here) if here else ("Runs for this action" if step in included and from_files else "Nothing in your files runs here"),
                "Runs when a record is " + dml_action.lower(): "Yes" if step in included else "No",
            }
        )
    return rows


VERDICT_TITLES = {
    "VERIFIED": "Quote checked",
    "PARTIAL_UNSUPPORTED_PATH": "Partly checked",
    "UNVERIFIED_REJECTED": "Quote not found",
}
SEVERITY_TITLES = {
    "CRITICAL": "Fix first",
    "HIGH": "High",
    "MEDIUM": "Medium",
    "LOW": "Low",
    "INFO": "Info",
}
# Live vLLM selector is restricted to the verified base model on purpose:
# orgpulse-lora crashes vLLM 0.27.1 fused-MoE loading (F7/R-06). The adapter
# comparison stays visible in the Evaluation tab as an offline result.
LIVE_MODEL_OPTIONS = ["orgpulse-coder"]

BUBBLES_HTML = (
    '<div class="orgpulse-bubbles"><span class="b1"></span><span class="b2"></span>'
    '<span class="b3"></span><span class="b4"></span></div>'
)

DASHBOARD_CSS = """
<style>
.stApp {
    background: linear-gradient(135deg, #f6f9ff 0%, #eef6ff 45%, #fdf4ff 100%);
    color: #1e293b;
}
[data-testid="stHeader"] { background: transparent; }
[data-testid="stSidebar"] { color: #1e293b; }
[data-testid="stSidebar"] label, [data-testid="stSidebar"] p { color: #334155; }
[data-testid="stMetricLabel"] p { color: #475569; }
[data-testid="stMetricValue"] div { color: #0f172a; }
.stApp h2, .stApp h3 { color: #1e293b; }
[data-testid="stSidebar"] h1, [data-testid="stSidebar"] h2, [data-testid="stSidebar"] h3 { color: #1e293b !important; }
[data-testid="stMarkdown"] p, [data-testid="stCaption"] p { color: #334155; }
[data-testid="stSelectbox"] div, [data-testid="stTextInput"] input, [data-testid="stNumberInput"] input { color: #1e293b; }
[data-testid="stRadio"] label p { color: #1e293b; }
[data-testid="stSlider"] label p { color: #334155; }
.stApp h1 {
    background: linear-gradient(90deg, #4f46e5, #0891b2);
    -webkit-background-clip: text;
    background-clip: text;
    color: transparent !important;
}
[data-testid="stSidebar"] {
    background: linear-gradient(180deg, rgba(224, 231, 255, 0.85), rgba(255, 255, 255, 0.72));
    backdrop-filter: blur(12px);
    border-right: 1px solid rgba(148, 163, 184, 0.35);
}
[data-testid="stMetric"] {
    background: linear-gradient(145deg, rgba(255, 255, 255, 0.92), rgba(219, 234, 254, 0.55));
    border: 1px solid rgba(148, 163, 184, 0.40);
    border-radius: 18px;
    padding: 14px 16px;
    box-shadow: 0 10px 24px rgba(30, 41, 59, 0.10);
    backdrop-filter: blur(8px);
    transition: transform 0.18s ease, box-shadow 0.18s ease;
}
[data-testid="stMetric"]:hover { transform: translateY(-3px); box-shadow: 0 16px 32px rgba(30, 41, 59, 0.16); }
[data-testid="stTabs"] [role="tab"] {
    border-radius: 999px;
    font-weight: 700;
    padding: 0.45rem 1.1rem;
    margin-right: 0.4rem;
    color: #334155;
    background: rgba(255, 255, 255, 0.75);
    border: 1px solid rgba(148, 163, 184, 0.35);
    box-shadow: 0 4px 12px rgba(30, 41, 59, 0.08);
    transition: transform 0.18s ease, box-shadow 0.18s ease, background 0.18s ease;
}
[data-testid="stTabs"] [role="tab"]:hover { transform: translateY(-2px) scale(1.03); }
[data-testid="stTabs"] [role="tab"][aria-selected="true"] {
    background: linear-gradient(135deg, #6366f1, #06b6d4);
    color: #ffffff;
    border: none;
    box-shadow: 0 10px 22px rgba(79, 70, 229, 0.38), inset 0 1px 0 rgba(255, 255, 255, 0.45);
}
[data-testid="stButton"] > button, .stDownloadButton > button {
    background: linear-gradient(135deg, #6366f1, #06b6d4);
    color: #ffffff;
    border: none;
    border-radius: 999px;
    font-weight: 700;
    padding: 0.5rem 1.4rem;
    box-shadow: 0 10px 22px rgba(79, 70, 229, 0.35), inset 0 1px 0 rgba(255, 255, 255, 0.45);
    backdrop-filter: blur(6px);
    transition: transform 0.16s ease, box-shadow 0.16s ease;
}
[data-testid="stButton"] > button:hover, .stDownloadButton > button:hover {
    transform: translateY(-2px) scale(1.03);
    box-shadow: 0 16px 32px rgba(79, 70, 229, 0.45), inset 0 1px 0 rgba(255, 255, 255, 0.55);
}
[data-testid="stButton"] > button:active, .stDownloadButton > button:active { transform: scale(0.96); }
[data-testid="stSelectbox"] > div > div, [data-testid="stTextInput"] > div > div, [data-testid="stNumberInput"] > div > div {
    border-radius: 12px;
    background: rgba(255, 255, 255, 0.9);
}
input[type="radio"], input[type="checkbox"] { accent-color: #4f46e5; }
[data-testid="stExpander"] {
    background: rgba(255, 255, 255, 0.70);
    border: 1px solid rgba(148, 163, 184, 0.35);
    border-radius: 16px;
    backdrop-filter: blur(8px);
}
[data-testid="stExpander"] summary { font-weight: 700; color: #3730a3; }
[data-testid="stDataFrame"] { border-radius: 16px; overflow: hidden; box-shadow: 0 10px 24px rgba(30, 41, 59, 0.10); }
.orgpulse-bubbles { position: fixed; inset: 0; overflow: hidden; pointer-events: none; z-index: -1; }
.orgpulse-bubbles span {
    position: absolute;
    border-radius: 50%;
    background: radial-gradient(circle at 30% 30%, rgba(255, 255, 255, 0.95), rgba(99, 102, 241, 0.18) 60%, rgba(6, 182, 212, 0.12));
    box-shadow: inset 0 0 18px rgba(255, 255, 255, 0.6), 0 18px 40px rgba(99, 102, 241, 0.18);
    animation: orgpulse-float 9s ease-in-out infinite alternate;
}
.orgpulse-bubbles .b1 { width: 180px; height: 180px; left: 5%; top: 10%; }
.orgpulse-bubbles .b2 { width: 120px; height: 120px; right: 8%; top: 22%; animation-duration: 11s; }
.orgpulse-bubbles .b3 { width: 90px; height: 90px; left: 12%; bottom: 12%; animation-duration: 8s; }
.orgpulse-bubbles .b4 { width: 150px; height: 150px; right: 16%; bottom: 6%; animation-duration: 12s; }
@keyframes orgpulse-float { from { transform: translateY(0); } to { transform: translateY(-26px); } }
</style>
"""


@lru_cache(maxsize=8)
def load_project(path_str: str):
    """Parse one SFDX tree into (components, findings, graph). Cached."""
    components = parse_sfdx_directory(Path(path_str))
    findings = run_static_rules(components)
    graph = build_dependency_graph(components, findings)
    return components, findings, graph


def list_targets(components: list[ParsedComponent], graph: nx.DiGraph) -> list[str]:
    targets = {c.sobject for c in components if c.sobject}
    targets |= {n.split(":", 1)[-1] for n in graph.nodes if n.startswith("SObject:")}
    return sorted(targets)


def slice_component_ids(subgraph: dict, components: list[ParsedComponent]) -> set[str]:
    index = ComponentIndex(components)
    resolved = set()
    for node in subgraph["nodes"]:
        if node.get("kind") == "SObject":
            continue
        component = index.resolve(node["id"], node)
        if component is not None:
            resolved.add(component.component_id)
    return resolved


def severity_color(severity: str) -> str:
    return SEVERITY_COLORS.get(severity.upper(), SEVERITY_COLORS["INFO"])


def _short_label(node_id: str, target: str | None = None, limit: int = 26) -> str:
    body = node_id.split(":", 1)[-1]
    if target and body.startswith(f"{target}."):
        body = body[len(target) + 1:]
    return body if len(body) <= limit else body[: limit - 1] + "…"


def _layout_positions(subgraph: dict, target: str, max_hops: int,
                      width: int = 1240, height: int = 860) -> dict:
    """Deterministic radial layout: hub center, hop rings, no physics."""
    import math

    hub_id = f"SObject:{target}"
    undirected = nx.Graph()
    for node in subgraph["nodes"]:
        undirected.add_node(node["id"])
    for edge in subgraph["edges"]:
        undirected.add_edge(edge["source"], edge["target"])
    center = (width / 2.0, height / 2.0)
    positions = {hub_id: center}
    if hub_id not in undirected:
        return positions
    distances = nx.single_source_shortest_path_length(
        undirected, hub_id, cutoff=max_hops
    )
    rings: dict[int, list[str]] = {}
    for node_id, dist in distances.items():
        if node_id != hub_id:
            rings.setdefault(dist, []).append(node_id)
    kind_by_id = {node["id"]: str(node.get("kind", "Unknown")) for node in subgraph["nodes"]}
    _kind_order = ["ValidationRule", "WorkflowRule", "Trigger", "Flow", "ApexClass", "RollUpSummary", "ObjectField", "SObject"]
    def _group_key(node_id: str):
        kind = kind_by_id.get(node_id, "Unknown")
        return (_kind_order.index(kind) if kind in _kind_order else len(_kind_order), kind, node_id)
    max_radius = min(width, height) / 2.0 - 84.0
    radius = 0.0
    for hop in sorted(rings):
        members = sorted(rings[hop], key=_group_key)
        needed = len(members) * 84.0 / (2 * math.pi)
        step = 230.0 if hop == 1 else 150.0
        radius = min(max(radius + step, needed), max_radius)
        for index, node_id in enumerate(members):
            angle = -math.pi / 2 + 2 * math.pi * index / len(members)
            positions[node_id] = (
                center[0] + radius * math.cos(angle),
                center[1] + radius * math.sin(angle),
            )
    return positions


def _curve(ax: float, ay: float, bx: float, by: float, bend: float) -> str:
    mx, my = (ax + bx) / 2.0, (ay + by) / 2.0
    dx, dy = bx - ax, by - ay
    length = max((dx * dx + dy * dy) ** 0.5, 1.0)
    cx, cy = mx - dy / length * bend, my + dx / length * bend
    return f"M {ax:.1f} {ay:.1f} Q {cx:.1f} {cy:.1f} {bx:.1f} {by:.1f}"


_DRAG_SCRIPT = """
<script>
const svg = document.querySelector('svg');
const pos = {};
document.querySelectorAll('.node').forEach(g => { pos[g.dataset.id] = [parseFloat(g.dataset.x), parseFloat(g.dataset.y)]; });
const initial = {};
Object.keys(pos).forEach(k => { initial[k] = [...pos[k]]; });
const edges = [...document.querySelectorAll('.edge')].map(p => ({el: p, s: p.dataset.s, t: p.dataset.t, bend: parseFloat(p.dataset.bend)}));
function curve(a, b, bend) {
  const mx = (a[0] + b[0]) / 2, my = (a[1] + b[1]) / 2;
  const dx = b[0] - a[0], dy = b[1] - a[1];
  const L = Math.hypot(dx, dy) || 1;
  return 'M ' + a[0] + ' ' + a[1] + ' Q ' + (mx - dy / L * bend) + ' ' + (my + dx / L * bend) + ' ' + b[0] + ' ' + b[1];
}
function redraw() { edges.forEach(e => e.el.setAttribute('d', curve(pos[e.s], pos[e.t], e.bend))); }
const FULLW = parseFloat(svg.viewBox.baseVal.width), FULLH = parseFloat(svg.viewBox.baseVal.height);
function setView(x, y, w) {
  w = Math.min(Math.max(w, 140), FULLW * 1.6);
  const h = w * FULLH / FULLW;
  const cx = Math.min(Math.max(x, -w * 0.35), FULLW - w * 0.65);
  const cy = Math.min(Math.max(y, -h * 0.35), FULLH - h * 0.65);
  svg.setAttribute('viewBox', cx + ' ' + cy + ' ' + w + ' ' + h);
}
function zoomAt(f, px, py) {
  const vb = svg.viewBox.baseVal, r = svg.getBoundingClientRect();
  const sx = (px == null) ? vb.x + vb.width / 2 : vb.x + (px - r.left) / r.width * vb.width;
  const sy = (py == null) ? vb.y + vb.height / 2 : vb.y + (py - r.top) / r.height * vb.height;
  setView(sx - (sx - vb.x) * f, sy - (sy - vb.y) * f, vb.width * f);
}
svg.addEventListener('wheel', ev => { ev.preventDefault(); zoomAt(ev.deltaY < 0 ? 0.85 : 1.18, ev.clientX, ev.clientY); }, {passive: false});
document.getElementById('zoom-in-btn')?.addEventListener('click', () => zoomAt(0.72, null, null));
document.getElementById('zoom-out-btn')?.addEventListener('click', () => zoomAt(1.38, null, null));
document.getElementById('zoom-reset-btn')?.addEventListener('click', () => setView(0, 0, FULLW));
function resetLayout() {
  document.querySelectorAll('.node').forEach(g => {
    const id = g.dataset.id;
    pos[id] = [...initial[id]];
    g.setAttribute('transform', 'translate(' + pos[id][0] + ',' + pos[id][1] + ')');
  });
  redraw();
  setView(0, 0, FULLW);
}
document.getElementById('auto-align-btn')?.addEventListener('click', resetLayout);
let drag = null;
document.querySelectorAll('.node').forEach(g => {
  g.addEventListener('pointerdown', ev => {
    const r = svg.getBoundingClientRect();
    drag = {id: g.dataset.id, cx: ev.clientX, cy: ev.clientY, x: pos[g.dataset.id][0], y: pos[g.dataset.id][1], sx: parseFloat(svg.viewBox.baseVal.width) / r.width, sy: parseFloat(svg.viewBox.baseVal.height) / r.height};
    g.setPointerCapture(ev.pointerId);
    ev.preventDefault();
    ev.stopPropagation();
  });
  g.addEventListener('pointermove', ev => {
    if (!drag || drag.id !== g.dataset.id) return;
    pos[g.dataset.id] = [drag.x + (ev.clientX - drag.cx) * drag.sx, drag.y + (ev.clientY - drag.cy) * drag.sy];
    g.setAttribute('transform', 'translate(' + pos[g.dataset.id][0] + ',' + pos[g.dataset.id][1] + ')');
    redraw();
  });
  ['pointerup', 'pointercancel'].forEach(t => g.addEventListener(t, () => { drag = null; }));
});
let pan = null;
document.querySelectorAll('.bg').forEach(bg => {
  bg.addEventListener('pointerdown', ev => {
    const r = svg.getBoundingClientRect(), vb = svg.viewBox.baseVal;
    pan = {cx: ev.clientX, cy: ev.clientY, x: vb.x, y: vb.y, sx: vb.width / r.width, sy: vb.height / r.height};
    svg.setPointerCapture(ev.pointerId);
    ev.preventDefault();
  });
});
svg.addEventListener('pointermove', ev => {
  if (!pan) return;
  setView(pan.x - (ev.clientX - pan.cx) * pan.sx, pan.y - (ev.clientY - pan.cy) * pan.sy, svg.viewBox.baseVal.width);
});
['pointerup', 'pointercancel'].forEach(tt => svg.addEventListener(tt, () => { pan = null; }));
</script>
"""


MAX_DISPLAY_NODES = 220
_KIND_GROUP_ORDER = ["ValidationRule", "WorkflowRule", "Trigger", "Flow", "ApexClass", "RollUpSummary", "ObjectField", "SObject"]


def _hop_distances(subgraph: dict, hub_id: str) -> dict:
    undirected = nx.Graph()
    for node in subgraph["nodes"]:
        undirected.add_node(node["id"])
    for edge in subgraph["edges"]:
        undirected.add_edge(edge["source"], edge["target"])
    if hub_id not in undirected:
        return {}
    return nx.single_source_shortest_path_length(undirected, hub_id)


def _cap_subgraph_nodes(subgraph: dict, target: str, max_nodes: int = MAX_DISPLAY_NODES):
    """Keep the closest items when a huge org would draw thousands of dots."""
    hub_id = f"SObject:{target}"
    total = len(subgraph["nodes"])
    if total <= max_nodes:
        return subgraph, total
    distances = _hop_distances(subgraph, hub_id)
    kind_by_id = {node["id"]: str(node.get("kind", "Unknown")) for node in subgraph["nodes"]}
    def _key(node):
        nid = node["id"]
        kind = kind_by_id.get(nid, "Unknown")
        group = _KIND_GROUP_ORDER.index(kind) if kind in _KIND_GROUP_ORDER else len(_KIND_GROUP_ORDER)
        return (0 if nid == hub_id else 1, distances.get(nid, 99), group, nid)
    kept = sorted(subgraph["nodes"], key=_key)[:max_nodes]
    kept_ids = {node["id"] for node in kept}
    kept_edges = [e for e in subgraph["edges"] if e["source"] in kept_ids and e["target"] in kept_ids]
    return {"nodes": kept, "edges": kept_edges, "execution_timeline": subgraph.get("execution_timeline", [])}, total


def build_graph_svg(graph: nx.DiGraph, target: str, max_hops: int = 2,
                    width: int = 1240, height: int = 860) -> str:
    """Fixed radial SVG graph (Schema-Builder style), no physics simulation.

    Hub card at center, hop rings at computed radii, curved edges whose
    labels live in hover titles only. Dragging moves only the grabbed
    node and its edges. Static layout is regenerated per render.
    """
    import html as html_lib

    subgraph, total_nodes = _cap_subgraph_nodes(
        extract_sobject_subgraph(graph, [target], max_hops=max_hops), target
    )
    hub_id = f"SObject:{target}"
    _ring_sizes: dict[int, int] = {}
    for _dist in _hop_distances(subgraph, hub_id).values():
        if _dist > 0:
            _ring_sizes[_dist] = _ring_sizes.get(_dist, 0) + 1
    _max_ring = max(_ring_sizes.values(), default=0)
    if _max_ring > 26:
        # A crowded ring needs a bigger canvas or every label lands on its
        # neighbour (owner screenshot of Case in Dreamhouse).
        _scale = min(2.0, _max_ring / 26.0)
        width = int(width * _scale)
        height = int(height * _scale)
    elif len(subgraph["nodes"]) > 90:
        width = int(width * 1.8)
        height = int(height * 1.8)
    positions = _layout_positions(subgraph, target, max_hops, width, height)
    hub_id = f"SObject:{target}"
    cx, cy = positions.get(hub_id, (width / 2.0, height / 2.0))
    kind_codes = {
        "Flow": "FL", "Trigger": "TR", "ApexClass": "AX", "ValidationRule": "VR",
        "WorkflowRule": "WF", "RollUpSummary": "RU", "ObjectField": "FI", "SObject": "SO",
    }
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="100%" role="img" style="font-family:system-ui,sans-serif;touch-action:none">',
        "<style>"
        ".node{cursor:grab}.node:active{cursor:grabbing}"
        ".node text{font-size:12.5px;fill:#1e293b;text-anchor:middle;paint-order:stroke;stroke:#f4f7fb;stroke-width:3.5px;stroke-linejoin:round}"
        ".node .code{font-size:9px;font-weight:700;fill:#fff;stroke:none}"
        ".edge{fill:none}"
        ".legend{pointer-events:none}"
        ".legend text{font-size:11.5px;fill:#334155}"
        ".align-btn{cursor:pointer}"
        ".align-btn text{font-size:13px;font-weight:600;fill:#fff}"
        ".ring-label{font-size:10px;fill:#94a3b8;letter-spacing:1.5px}"
        "</style>",
        "<defs>"
        '<marker id="arr-s" markerWidth="8" markerHeight="8" refX="7" refY="3" orient="auto"><path d="M0,0 L7,3 L0,6 Z" fill="#334155"/></marker>'
        '<marker id="arr-i" markerWidth="8" markerHeight="8" refX="7" refY="3" orient="auto"><path d="M0,0 L7,3 L0,6 Z" fill="#d97706"/></marker>'
        '<pattern id="grid" width="28" height="28" patternUnits="userSpaceOnUse"><circle cx="1" cy="1" r="1" fill="#b6c2d4"/></pattern>'
        '<linearGradient id="bgGrad" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0%" stop-color="#e7edf5"/><stop offset="55%" stop-color="#f4f7fb"/>'
        '<stop offset="100%" stop-color="#eef3f8"/></linearGradient>'
        '<radialGradient id="hubGlow"><stop offset="0%" stop-color="#334155" stop-opacity="0.20"/>'
        '<stop offset="100%" stop-color="#334155" stop-opacity="0"/></radialGradient>'
        '<filter id="soft" x="-40%" y="-40%" width="180%" height="180%">'
        '<feDropShadow dx="0" dy="2" stdDeviation="3" flood-color="#0f172a" flood-opacity="0.18"/></filter>'
        "</defs>",
        f'<rect class="bg" width="{width}" height="{height}" fill="url(#bgGrad)"/>',
        f'<rect class="bg" width="{width}" height="{height}" fill="url(#grid)"/>',
        f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="150" fill="url(#hubGlow)"/>',
    ]
    if total_nodes > len(subgraph["nodes"]):
        _notice = f"Showing the {len(subgraph['nodes'])} closest of {total_nodes} items. Zoom in, or use fewer steps, to see a smaller map."
        parts.append(
            '<g class="legend"><rect x="16" y="14" width="560" height="30" rx="8" fill="#ffffff" fill-opacity="0.95" stroke="#cbd5e1"/>'
            f'<text x="28" y="34" font-size="12.5" fill="#334155">{html_lib.escape(_notice)}</text></g>'
        )
    ring_radii = sorted({
        round(((x - cx) ** 2 + (y - cy) ** 2) ** 0.5)
        for node_id, (x, y) in positions.items() if node_id != hub_id
    })
    for hop_index, ring_r in enumerate(ring_radii, start=1):
        parts.append(
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{ring_r}" fill="none" '
            f'stroke="#94a3b8" stroke-opacity="0.5" stroke-dasharray="3 7"/>'
            f'<text class="ring-label" x="{cx:.1f}" y="{cy - ring_r - 8:.1f}" text-anchor="middle">HOP {hop_index}</text>'
        )
    included = {node["id"] for node in subgraph["nodes"]}
    for index, edge in enumerate(subgraph["edges"]):
        source, dest = edge["source"], edge["target"]
        if source not in positions or dest not in positions:
            continue
        inferred = edge["confidence"] == "INFERRED"
        dash_attr = 'stroke-dasharray="6 4" ' if inferred else ""
        bend = ((index * 37) % 5 - 2) * 16.0
        ax, ay = positions[source]
        bx, by = positions[dest]
        title = html_lib.escape(f"{edge['rel']} [{edge['confidence']}] {edge['evidence']}")
        parts.append(
            f'<path class="edge" data-s="{html_lib.escape(source, quote=True)}" '
            f'data-t="{html_lib.escape(dest, quote=True)}" data-bend="{bend}" '
            f'd="{_curve(ax, ay, bx, by, bend)}" stroke="{"#d97706" if inferred else "#334155"}" '
            f'stroke-width="{"2" if inferred else "1.4"}" '
            f'{dash_attr}'
            f'marker-end="url(#arr-{"i" if inferred else "s"})"><title>{title}</title></path>'
        )
    _distances = _hop_distances(subgraph, hub_id)
    _crowded = len(subgraph["nodes"]) > 90
    _label_counter: dict[str, int] = {}
    for node in subgraph["nodes"]:
        node_id = node["id"]
        if node_id not in positions:
            continue
        x, y = positions[node_id]
        kind = node.get("kind", "Unknown")
        color = KIND_COLORS.get(kind, "#475569")
        full_title = html_lib.escape(
            f"{node_id}\nkind={kind}\nfile={node.get('file_path', 'n/a')}\n"
            f"save_steps={node.get('save_order_steps', [])}\n"
            f"findings={node.get('finding_count', 0)} max_severity={node.get('max_severity')}"
        )
        label = html_lib.escape(_short_label(node_id, target))
        group_open = (
            f'<g class="node" data-id="{html_lib.escape(node_id, quote=True)}" '
            f'data-x="{x:.1f}" data-y="{y:.1f}" transform="translate({x:.1f},{y:.1f})">'
            f"<title>{full_title}</title>"
        )
        if node_id == hub_id:
            card_w = max(132.0, len(_short_label(node_id, target)) * 8.5)
            parts.append(
                group_open
                + f'<rect x="{-card_w / 2:.1f}" y="-22" width="{card_w:.1f}" height="44" rx="10" fill="{color}" filter="url(#soft)"/>'
                + f'<text y="5" fill="#ffffff" font-weight="700" font-size="15" style="stroke:none;fill:#ffffff">{label}</text></g>'
            )
        else:
            radius = 24 if kind in ("Flow", "Trigger") else 19
            code = kind_codes.get(kind, "•")
            dist = max(((x - cx) ** 2 + (y - cy) ** 2) ** 0.5, 1.0)
            ux, uy = (x - cx) / dist, (y - cy) / dist
            # Stagger field labels on two heights so neighbours on a crowded
            # ring do not print on top of each other.
            _label_counter[kind] = _label_counter.get(kind, 0) + 1
            _stagger = 26.0 if kind == "ObjectField" and _label_counter[kind] % 2 == 0 else 0.0
            label_x, label_y = ux * (radius + 14 + _stagger), uy * (radius + 14 + _stagger) + 4
            anchor = "start" if ux > 0.35 else "end" if ux < -0.35 else "middle"
            _show_label = (not _crowded) or _distances.get(node_id) == 1
            _label_svg = (
                f'<text x="{label_x:.1f}" y="{label_y:.1f}" style="text-anchor:{anchor}">{label}</text>'
                if _show_label else ""
            )
            parts.append(
                group_open
                + f'<circle r="{radius}" fill="{color}" stroke="#ffffff" stroke-width="2.5" filter="url(#soft)"/>'
                + f'<text class="code" y="3.5">{html_lib.escape(code)}</text>'
                + _label_svg + "</g>"
            )

    btn_w, btn_h = 168.0, 38.0
    btn_x, btn_y = width - btn_w - 16.0, 16.0
    parts.append(
        f'<g id="auto-align-btn" class="align-btn" transform="translate({btn_x:.1f},{btn_y:.1f})">'
        "<title>Put every dot back into its tidy place</title>"
        f'<rect width="{btn_w:.1f}" height="{btn_h:.1f}" rx="9" fill="#1e293b" filter="url(#soft)"/>'
        f'<text x="{btn_w / 2:.1f}" y="{btn_h / 2 + 5:.1f}" text-anchor="middle">⟲ Auto-align</text></g>'
    )
    for _zi, (_zid, _zlabel) in enumerate([
        ("zoom-in-btn", "+ Zoom in"),
        ("zoom-out-btn", "− Zoom out"),
        ("zoom-reset-btn", "Reset view"),
    ]):
        _zy = btn_y + (btn_h + 8) * (_zi + 1)
        parts.append(
            f'<g id="{_zid}" class="align-btn" transform="translate({btn_x:.1f},{_zy:.1f})">'
            f'<rect width="{btn_w:.1f}" height="{btn_h:.1f}" rx="9" fill="#475569" filter="url(#soft)"/>'
            f'<text x="{btn_w / 2:.1f}" y="{btn_h / 2 + 5:.1f}" text-anchor="middle">{_zlabel}</text></g>'
        )
    parts.append(_DRAG_SCRIPT)
    parts.append("</svg>")
    return "".join(parts)


def build_graph_html(graph: nx.DiGraph, target: str, max_hops: int = 2, height: str = "620px") -> str:
    """Full HTML document wrapping the SVG graph (iframe-friendly)."""
    svg = build_graph_svg(graph, target, max_hops=max_hops)
    return (
        "<!DOCTYPE html><html><head><meta charset='utf-8'></head>"
        f"<body style='margin:0;background:#f8fafc'>{svg}</body></html>"
    )


GRAPH_KIND_LABELS = {
    "Flow": "Flow", "Trigger": "Trigger (runs on save)",
    "ApexClass": "Apex code class",
    "ValidationRule": "Validation rule", "WorkflowRule": "Workflow rule (old style)",
    "RollUpSummary": "Roll-up field (total from below)", "ObjectField": "Field",
}


def graph_legend_lines(kinds_present: list[str]) -> list[str]:
    """How to read the map, printed below the map instead of inside it.

    The legend used to sit inside the SVG at the bottom left and covered
    node labels on crowded maps (owner screenshot Dec 19).
    """
    lines = [
        "Solid line: Proven link (written in the file)",
        "Dashed orange line: Likely link (matched by pattern)",
        "Dark card in the middle: The object you picked",
    ]
    for kind in kinds_present:
        label = GRAPH_KIND_LABELS.get(kind)
        if label:
            lines.append(f"Dots: {label}")
    lines += [
        "Ring 1: directly connected. Ring 2: two steps away.",
        "Same kinds group together after Auto-align (puts every dot back in its tidy ring).",
        "Drag a dot to move it, drag the background to pan, scroll or use the + and − buttons to zoom, Reset view returns to the full map.",
    ]
    return lines


def cross_object_lines(edges, target: str) -> list[str]:
    """Other-object effects as plain sentences, with no internal keys.

    Link types and confidence codes stay in the graph data; the owner
    only sees who can affect whom, once, in everyday words.
    """
    def _name(value) -> str:
        text = str(value or "")
        return text.split(":", 1)[-1] if ":" in text else text

    lines: list[str] = []
    seen: set[tuple[str, str]] = set()
    for edge in edges:
        source, dest = _name(edge.get("source")), _name(edge.get("target"))
        if not source or not dest or source == dest:
            continue
        key = (source, dest)
        if key in seen:
            continue
        seen.add(key)
        if source == target:
            lines.append(f"When you save a `{target}` record, `{dest}` records can change too.")
        elif dest == target:
            lines.append(f"A change on `{source}` can reach this `{target}` record.")
        else:
            lines.append(f"`{source}` and `{dest}` are linked in the same map.")
    return lines


def project_location_label(project_path) -> str:
    """Where the checked project lives, without printing technical paths."""
    path = Path(project_path)
    if "fixtures" in path.parts:
        return "Built into OrgPulse"
    if "local_orgs" in path.parts:
        return f"Copied to this computer ({path.name})"
    return path.name or str(path)



def idle_expired(last_seen: float | None, now: float, limit_s: float = 600.0) -> bool:
    """True when a panel has been idle longer than the limit (10 minutes)."""
    if last_seen is None:
        return False
    return (now - last_seen) > limit_s


UNUSED_KIND_LABELS = {
    "ApexClass": "Apex classes",
    "Trigger": "Triggers",
    "Flow": "Flows",
    "ValidationRule": "Validation rules",
    "WorkflowRule": "Workflow rules",
    "RollUpSummary": "Roll-up fields",
    "ObjectField": "Fields",
    "Field": "Fields",
    "SObject": "Objects",
}
UNUSED_KIND_ORDER = [
    "ApexClass", "Trigger", "Flow", "ValidationRule", "WorkflowRule",
    "RollUpSummary", "ObjectField", "Field", "SObject",
]


def group_unused_by_kind(unused) -> dict[str, list]:
    """Unused candidates grouped by plain type name, in reading order."""
    grouped: dict[str, list] = {}
    for item in unused:
        label = UNUSED_KIND_LABELS.get(str(item.kind), str(item.kind))
        grouped.setdefault(label, []).append(item)
    ordered: dict[str, list] = {}
    for kind in UNUSED_KIND_ORDER:
        label = UNUSED_KIND_LABELS[kind]
        if label in grouped and label not in ordered:
            ordered[label] = sorted(grouped[label], key=lambda i: i.component_id)
    for label in sorted(grouped):
        if label not in ordered:
            ordered[label] = sorted(grouped[label], key=lambda i: i.component_id)
    return ordered


def _check_badge() -> str:
    """Check before deleting tag: dark text on light amber, readable."""
    return (
        '<span style="background:#fef3c7;color:#92400e;border:1px solid #d97706;'
        'padding:2px 8px;border-radius:4px;font-size:12px;font-weight:700;'
        'white-space:nowrap">Check before deleting</span>'
    )


def unused_group_html(items) -> str:
    """One unused group as a table with the readable check badge per row."""
    rows = "".join(
        f"<tr><td>{html_lib.escape(str(i.component_id))}</td>"
        f"<td>{html_lib.escape(str(i.sobject or 'n/a'))}</td>"
        f"<td>{_check_badge()} No file in this folder points to it.</td></tr>"
        for i in items
    )
    return (
        '<table class="orgpulse-unused-table"><thead><tr>'
        "<th>Component</th><th>Object</th><th>Why it is listed</th>"
        f"</tr></thead><tbody>{rows}</tbody></table>"
    )


def build_report_markdown(target, components, findings, subgraph, verified=None) -> str:
    parser_ids = slice_component_ids(subgraph, components)
    slice_findings = [f for f in findings if f.component_id in parser_ids]
    lines = [
        f"# OrgPulse check: {target}",
        "",
        f"Things checked in this view: {len(parser_ids)}",
        f"Proven links (written in the files): {sum(1 for e in subgraph['edges'] if e['confidence'] == 'STATIC_VERIFIED')}",
        f"Likely links (matched by pattern): {sum(1 for e in subgraph['edges'] if e['confidence'] == 'INFERRED')}",
        "",
        "## Save order (what runs when a record is saved)",
        "",
    ]
    for entry in subgraph["execution_timeline"]:
        lines.append(
            f"- step {entry['step']}: `{entry['component_id']}` ({entry['kind']})"
        )
    if not subgraph["execution_timeline"]:
        lines.append("- (nothing runs automatically in this view)")
    lines += ["", "## Problems found by the quick check", ""]
    for finding in slice_findings:
        lines += [
            f"### {RULE_TITLES.get(finding.rule_id, finding.rule_id)} ({finding.rule_id}) · {finding.severity} · `{finding.component_id}`",
            "",
            f"> {finding.exact_quote}",
            "",
            finding.message,
            "",
        ]
    if not slice_findings:
        lines.append("- (none)")
        lines.append("")
    if verified is not None:
        lines += ["## AI check findings (quotes checked against your files)", ""]
        for item in verified:
            finding = item.finding
            lines += [
                f"### {finding.finding_id} · {finding.severity} · {VERDICT_TITLES.get(str(item.verdict), str(item.verdict))} ({item.verdict}) · `{finding.cited_component_id}`",
                "",
                f"> {finding.exact_quote}",
                "",
                finding.explanation,
                "",
                f"Suggested fix: {finding.suggested_remediation}",
                "",
            ]
        if not verified:
            lines.append("- (the AI check found no problems)")
            lines.append("")
    return "\n".join(lines)


def graph_export_dict(graph: nx.DiGraph) -> dict:
    return export_graph_json(graph)


def project_stats(graph: nx.DiGraph) -> dict:
    return graph_stats(graph)


def _badge(text: str, color: str) -> str:
    # !important on the text color: the page stylesheet colors spans dark,
    # which left white badge text unreadable on dark grounds.
    return (
        f'<span style="background:{color};color:#fff !important;padding:2px 8px;'
        f'border-radius:4px;font-size:12px;font-weight:600">{text}</span>'
    )



@st.cache_data(ttl=300, show_spinner=False)
def load_project_v2(path_str: str):
    """Cached field-level project load (components, findings, graphs, security, ui)."""
    root = Path(path_str)
    components = parse_sfdx_directory(root)
    findings = run_static_rules(components)
    graph = build_dependency_graph(components, findings)
    field_graph = build_field_dependency_graph(components, findings, ui_root=root)
    security = parse_security_files(root)
    ui_metadata = parse_ui_sources(root)
    return components, findings, graph, field_graph, security, ui_metadata


def available_objects(components: list[ParsedComponent], graph: nx.DiGraph) -> list[str]:
    """Every SObject with components or a hub node: dynamic, never hardcoded."""
    known = {c.sobject for c in components if c.sobject}
    for node, data in graph.nodes(data=True):
        if data.get("kind") == "SObject" and data.get("sobject"):
            known.add(str(data["sobject"]))
    return sorted(known)


def available_fields(field_graph: nx.DiGraph) -> list[str]:
    return sorted(
        node_id
        for node_id, data in field_graph.nodes(data=True)
        if data.get("kind") in {"Field", "ObjectField"}
    )


def _risk_color(risk: str) -> str:
    return {"LOW": "#15803d", "MEDIUM": "#b45309", "HIGH": "#c2410c", "CRITICAL": "#b91c1c"}.get(risk, "#475569")


def _quote_badge(quote_verified):
    if quote_verified is True:
        return _badge("Quote checked: found word for word", VERDICT_COLORS["VERIFIED"])
    if quote_verified is False:
        return _badge("Quote not found", VERDICT_COLORS["UNVERIFIED_REJECTED"])
    return _badge("Quote not checked", "#64748b")


def main() -> None:
    st.set_page_config(page_title="OrgPulse", page_icon="⚡", layout="wide")
    st.markdown(
        """
        <style>
        .stApp { background: linear-gradient(160deg, #f7fbff 0%, #eef4ff 45%, #fdf7ec 100%); color: #1e293b !important; }
        .stApp p, .stApp li, .stApp span, .stApp label { color: #243b53 !important; }
        .stApp h1, .stApp h2, .stApp h3, .stApp h4 { color: #12283f !important; }
        .block-container { padding-top: 1.2rem; }
        h1 { color: #0f2a4a; }
        div[data-testid="stButton"] > button, div[data-testid="stDownloadButton"] > button {
            background: #ffffff; color: #444444 !important;
            border: 1px solid #C9C9C9; border-radius: 4px;
            padding: 0.375rem 1rem; font-size: 13px; font-weight: 400;
            box-shadow: none;
        }
        div[data-testid="stButton"] > button:hover, div[data-testid="stDownloadButton"] > button:hover {
            background: #F3F3F3; border-color: #5C5C5C; color: #1B1B1B !important;
        }
        div[data-testid="stButton"] > button:active, div[data-testid="stDownloadButton"] > button:active {
            background: #ECEBEA; border-color: #1B1B1B;
            transform: translateY(1px);
            box-shadow: inset 0 2px 4px rgba(27,27,27,.16);
        }
        div[data-testid="stButton"] > button:focus-visible, div[data-testid="stDownloadButton"] > button:focus-visible {
            outline: 2px solid #0176D3; outline-offset: 1px;
        }
        div[data-testid="stButton"] > button[kind="primary"] {
            background: #0176D3; border: 1px solid #0176D3; color: #ffffff !important; font-weight: 700;
        }
        div[data-testid="stButton"] > button[kind="primary"]:hover {
            background: #014486; border-color: #014486; color: #ffffff !important;
        }
        div[data-testid="stButton"] > button[kind="primary"]:active {
            background: #014486; border-color: #014486;
            box-shadow: inset 0 2px 4px rgba(27,27,27,.25);
        }
        div[data-testid="stTabs"] button[role="tab"] { font-weight: 700; }
        section[data-testid="stSidebar"] { background: linear-gradient(180deg, #e8eff7, #f2f6fa); }
        div[data-testid="stWidgetLabel"] p { color: #1e3a52 !important; font-weight: 600 !important; }
        div[data-testid="stExpander"] summary, div[data-testid="stExpander"] summary p { color: #1e3a52 !important; font-weight: 700 !important; }
        div[data-testid="stExpander"] { background: rgba(255,255,255,.65); border-radius: 10px; }
        [data-testid="stSelectbox"] div, [data-testid="stTextInput"] input, [data-testid="stNumberInput"] input { color: #16324f !important; }
        [data-testid="stSidebar"] label, [data-testid="stSidebar"] p { color: #243b53 !important; }
        div[data-testid="InputInstructions"] { display: none !important; }
        .orgpulse-note {
            background: #fffbeb; border: 1.5px solid #d97706; border-radius: 12px;
            padding: 14px 18px; margin: 10px 0 16px 0; color: #7c2d12;
            font-size:15.5px; line-height: 1.55; box-shadow: 0 4px 14px rgba(124,45,18,.12);
        }
        .orgpulse-note strong { color: #7c2d12; font-size: 16.5px; }
        .orgpulse-unused-table { width: 100%; border-collapse: collapse; font-size: 14.5px; margin: 8px 0 14px 0; }
        .orgpulse-unused-table th { text-align: left; background: #e8eff7; color: #12283f; padding: 8px 10px; border: 1px solid #cbd5e1; }
        .orgpulse-unused-table td { padding: 8px 10px; border: 1px solid #dbe4ef; color: #243b53; vertical-align: top; }
        .stApp *, .stApp *::before, .stApp *::after { animation: none !important; transition: none !important; }
        div[data-testid="stButton"] > button, div[data-testid="stDownloadButton"] > button { transition: transform .12s ease, box-shadow .12s ease !important; }
        [data-testid="stLoadingSpinner"] {
            position: fixed !important; top: 50% !important; left: 50% !important;
            transform: translate(-50%,-50%) !important; z-index: 1000000 !important;
            width: 120px !important; height: 120px !important; pointer-events: none !important;
        }
        [data-testid="stLoadingSpinner"]::before {
            content: ""; position: fixed; inset: 0; background: rgba(248,250,252,.74);
        }
        [data-testid="stLoadingSpinner"]::after {
            content: "Loading…"; position: absolute; top: 118px; left: 50%; transform: translateX(-50%);
            font-size: 19px; font-weight: 700; color: #1e3a52; white-space: nowrap;
        }
        [data-testid="stLoadingSpinner"] svg { display: block; margin: 0 auto; animation: orgpulse-spin 1.1s linear infinite !important; width: 112px !important; height: 112px !important; }
        @keyframes orgpulse-spin { to { transform: rotate(360deg); } }
        @media (prefers-reduced-motion: reduce) {
            div[data-testid="stButton"] > button, div[data-testid="stDownloadButton"] > button { transition: none !important; }
            div[data-testid="stButton"] > button:active, div[data-testid="stDownloadButton"] > button:active { transform: none; }
            [data-testid="stLoadingSpinner"] svg { animation: none !important; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
    st.title("OrgPulse")
    st.caption(
        "Finds the hidden knock-on effects in a Salesforce org before you change anything. "
        "Runs on this computer. Nothing is changed in your org."
    )

    with st.sidebar:
        st.header("What to check")
        _org_options = preset_options()
        preset_name = st.selectbox(
            "Org to check", [*_org_options.keys(), CUSTOM_PRESET_LABEL], index=0,
            help="Pick by name. Orgs you copied to this computer come first under their own names, "
                 "then the built-in samples: Test org has ready-made problems to explore and "
                 "Dreamhouse app is a sample selling app. Choose the last option to point at a "
                 "folder on this computer that holds Salesforce metadata files.",
        )
        if preset_name == CUSTOM_PRESET_LABEL:
            project_path = Path(
                st.text_input(
                    "Folder path with Salesforce metadata",
                    value=str(_org_options.get(DEFAULT_PRESET, PRESETS[DEFAULT_PRESET])),
                    help="The folder that contains your SFDX metadata (for example a force-app/main/default folder). Press Enter to use the folder. OrgPulse only reads files; it never changes them.",
                ).strip()
            )
        else:
            project_path = _org_options.get(preset_name, PRESETS[DEFAULT_PRESET])
        st.caption(f"Where it lives: {project_location_label(project_path)}")
        if not project_path.exists():
            st.warning(
                "That folder is not here yet. It may be a downloaded sample that was "
                "cleaned up. Pick a built-in project above, or paste the folder path."
            )
        model_name = st.selectbox(
            AI_MODE_LABEL, LIVE_MODEL_OPTIONS, index=0,
            help="This is only the name your model server on this computer must offer. "
                 "Only the verified model name (orgpulse-coder) is listed today, so there is nothing to choose between yet. "
                 "Connecting a different model server does not add options here by itself; a new name can only be listed after it has been verified. "
                 "The trained adapter is shown as saved answers in the AI check tab.",
        )
        _live = {"available": False, "message": ""}
        with st.expander("Connect a live Salesforce org (optional)"):
            st.warning(
                "Privacy warning: files retrieved from a live org stay on this "
                "computer (local_orgs folder). Do not send confidential org data "
                "to any external or remote model without your organisation's approval."
            )
            st.caption(
                "Sign in opens on Salesforce's own web page in your browser. Your username and password "
                "are entered there, never in OrgPulse. The Salesforce CLI (sf) on this computer keeps the "
                "signed in session in its own protected store; OrgPulse keeps no password and no token. "
                "This panel forgets the signed in org after 10 minutes without activity. To remove the sf "
                "sign in itself, run sf org logout in a terminal."
            )
            _now = time.time()
            if idle_expired(st.session_state.get("sf_panel_seen_at"), _now):
                st.session_state.pop("sf_alias_sel", None)
                st.info(
                    "This panel timed out after 10 minutes without activity, so the signed in org was "
                    "forgotten here. Open the panel again to use it. The sf sign in on this computer is unchanged."
                )
            st.session_state["sf_panel_seen_at"] = _now
            _alias_input = st.text_input(
                "Org name to save it under", value="my-org",
                help="A short name for this sign in, for example Pathway. After you copy objects down below, "
                     "this name appears in Org to check at the top of the sidebar.",
            )
            _instance_kind = st.selectbox(
                "Org address type", ["Production org", "Sandbox org", "My Domain address"],
                help="Choose where this org lives. My Domain is the address you see in your browser after login, "
                     "for example https://acme.my.salesforce.com.",
            )
            if _instance_kind == "Sandbox org":
                _instance_raw = "https://test.salesforce.com"
            elif _instance_kind == "My Domain address":
                _instance_raw = st.text_input(
                    "My Domain address", value="https://",
                    help="Paste the full address from your browser, for example https://acme.my.salesforce.com. "
                         "Only https Salesforce addresses are accepted.",
                )
            else:
                _instance_raw = "https://login.salesforce.com"
            if st.button("Open Salesforce sign in", type="primary"):
                with st.spinner("Waiting for Salesforce sign in in your browser. This can take up to 10 minutes..."):
                    try:
                        _login = login_org(_alias_input.strip(), _instance_raw)
                    except ValueError as exc:
                        st.error(str(exc))
                        _login = None
                if _login is not None:
                    if _login["logged_in"]:
                        st.success(_login["message"])
                        st.session_state["sf_panel_seen_at"] = time.time()
                    else:
                        st.error(_login["message"])
            _live = list_authenticated_orgs()
            if not _live["available"]:
                st.info(_live["message"])
            elif not _live["orgs"]:
                st.info("No signed in orgs yet. Use Open Salesforce sign in above.")
            else:
                _aliases = [o["alias"] for o in _live["orgs"]]
                _alias = st.selectbox("Signed-in org", _aliases, key="sf_alias_sel")
                _org_adm = next(o for o in _live["orgs"] if o["alias"] == _alias)
                st.caption(
                    f"Signed in as {_org_adm.get('username', '')} "
                    f"(status: {_org_adm.get('connected_status', 'unknown')})"
                )
                _wanted = st.text_input(
                    "Objects to copy down (comma separated)",
                    value="",
                    help="API names separated by commas, for example Account, Opportunity, or a custom object ending in __c.",
                )
                if st.button("Copy selected objects to this computer", type="primary"):
                    _names = [n.strip() for n in _wanted.split(",") if n.strip()]
                    try:
                        _res = retrieve_selected_objects(_alias, _names)
                        if _res["retrieved"]:
                            st.success(_res["message"])
                            st.session_state["sf_panel_seen_at"] = time.time()
                        else:
                            st.error(_res["message"])
                    except ValueError as exc:
                        st.error(str(exc))
        st.caption(
            "AI checks are optional. The rule-based checks and the impact map "
            "work with no GPU and no sign-in."
        )

    if not project_path.exists():
        st.stop()
    components, findings, graph, field_graph, security_records, ui_metadata = load_project_v2(
        str(project_path)
    )
    if not components:
        st.warning("No Salesforce metadata files found in that folder.")
    targets = available_objects(components, graph)
    if not targets:
        st.warning("No objects found in that folder yet.")
    fields_map = list_objects_and_fields(components)
    health = compute_org_health(components, findings, field_graph)
    unused = detect_potentially_unused(components, field_graph)
    cpq_inspection = inspect_cpq_hooks(components)

    tab_health, tab_map, tab_problems, tab_copilot = st.tabs(
        [
            "🏥 Org Health & Overview",
            "🗺️ Impact Map",
            "🛡️ Problems, Permissions & CI/CD",
            "🤖 AI Architect Copilot",
        ]
    )

    with tab_health:
        st.subheader("How healthy is this org?")
        _band_color = {"HEALTHY": "#15803d", "MODERATE": "#b45309", "AT_RISK": "#b91c1c"}
        st.markdown(
            f"**Overall org health: {_badge(str(health.score), _band_color.get(health.band, '#475569'))}** "
            f"&nbsp; Band: **{health.band}** (80+ healthy, 55-79 needs attention, below 55 at risk).",
            unsafe_allow_html=True,
        )
        st.caption(
            "Scores start at 100 per object and drop for each problem found: "
            "very serious -25, serious -15, medium -8, minor -3, old workflow rules -10, "
            "plus small drops when too many automations share one save or too many "
            "connections had to be guessed."
        )
        _rows = [
            {
                "Object": s.sobject,
                "Health score": s.score,
                "Band": s.band,
                "Problems found on it": s.finding_count,
                "Score deductions": len(s.deductions),
            }
            for s in health.objects
        ]
        if _rows:
            st.dataframe(_rows, use_container_width=True, hide_index=True)
        else:
            st.info("No objects with components found in this project.")
        with st.expander("Scorecard details"):
            for s in health.objects:
                st.markdown(f"**{s.sobject} — {s.score} ({s.band})**")
                if s.deductions:
                    for item in s.deductions:
                        st.markdown(f"- {item.label} ({item.points} points): {item.detail}")
                else:
                    st.markdown("- No deductions. Clean start at 100.")
        st.markdown("### Might not be used anywhere")
        st.markdown(
            '<div class="orgpulse-note"><strong>File check only, please read this before deleting anything.</strong><br>'
            "OrgPulse only sees names written inside the metadata files held in this folder. "
            "That is what static means here: the name is literally written in a file, for example a field named in Apex code or a flow calling a class. "
            "Nothing is run and no live org is asked. "
            "Uses that cannot be seen in files stay invisible, such as a query built at run time, or a report, list view, page layout, Lightning component, or managed package that mentions the item. "
            "So each item below is a candidate to investigate, never proof that deleting it is safe."
            "</div>",
            unsafe_allow_html=True,
        )
        if unused:
            _unused_groups = group_unused_by_kind(unused)
            st.caption(
                f"{len(unused)} items across {len(_unused_groups)} types. "
                "Pick a component type to narrow the list, then open a group to see its items in a table."
            )
            _unused_filter = st.selectbox("Component type", ["All types", *_unused_groups.keys()])
            for _group_label, _group_items in _unused_groups.items():
                if _unused_filter != "All types" and _unused_filter != _group_label:
                    continue
                with st.expander(f"{_group_label} ({len(_group_items)})"):
                    st.markdown(unused_group_html(_group_items), unsafe_allow_html=True)
        else:
            st.success("Nothing looks unused from a file scan. Every automation here is referenced somewhere.")
        if cpq_inspection.components:
            st.markdown("### Salesforce CPQ note")
            st.warning(cpq_inspection.boundary_notice)
            for rec in cpq_inspection.components:
                st.markdown(f"- `{rec.component_id}` ({rec.kind})")
        st.markdown("### Recent changes in Git")
        _history_paths = list({c.file_path for c in components if c.kind in {"ApexClass", "Flow", "Trigger"}})[:8]
        _any_history = False
        for _path in _history_paths:
            _candidate = Path(_path) if Path(_path).is_absolute() else project_path / _path
            _entries = get_file_history(_candidate) if _candidate.exists() else []
            if _entries:
                _any_history = True
                st.markdown(f"**{Path(_path).name}**")
                for _e in _entries[:3]:
                    st.markdown(f"- `{_e['hash'][:8]}` {_e['date']}: {_e['message']}")
        if not _any_history:
            st.caption("No Git history available for this folder (not a Git repo, or Git is not installed).")
        st.markdown("### Everything found in this project")
        _col1, _col2, _col3, _col4 = st.columns(4)
        _col1.metric("Components read", len(components))
        _col2.metric("Warnings from built-in rules", len(findings))
        _stats = graph_stats(graph)
        _col3.metric("Connections proven from files", _stats.get("static_verified", 0))
        _col4.metric("Connections guessed from related names", _stats.get("inferred", 0))
        st.caption(
            "Proven means the link is written in a metadata file. Guessed means the "
            "names line up but no file proves it. The AI checks honour that difference."
        )

    with tab_map:
        st.subheader("What touches what, when you save a record")
        _mode = st.radio("Map level", ["Object", "Field"], horizontal=True)
        if _mode == "Object":
            if targets:
                _target = st.selectbox(
                    "Object", targets,
                    index=targets.index("Opportunity") if "Opportunity" in targets else 0,
                    help="Any standard or custom object found in the files, including custom objects ending in __c.",
                )
                _hops = st.slider(
                    "How far to look (steps from the object)", 1, 5, 2,
                    help="One step means directly connected to the object. Two steps means connected through one thing in between. "
                         "More steps show more knock-on effects, but the map gets crowded. This counts connections in the map, "
                         "not SOQL relationship depth.",
                )
                _sub = extract_sobject_subgraph(graph, [_target], max_hops=int(_hops))
                st.caption("Read the story top to bottom, in the order a Salesforce save runs. Any order you save, the real run order stays: 3 → 4 → 5 → 8 → 10 → 14 → 16.")
                # The map runs in its own frame: browser code inside plain
                # page markdown gets stripped, which left drag, zoom and
                # auto-align rendered but dead (owner screenshot Dec 19).
                st.components.v1.html(
                    build_graph_html(graph, _target, max_hops=int(_hops)),
                    height=800, scrolling=False,
                )
                _kinds_present = [
                    _kind for _kind in GRAPH_KIND_LABELS
                    if any(_n.get("kind") == _kind for _n in _sub["nodes"])
                ]
                st.markdown(
                    "**How to read this map**\n\n"
                    + "\n".join(f"- {_line}" for _line in graph_legend_lines(_kinds_present))
                )
                st.markdown("#### The save story, step by step")
                st.caption(
                    "Salesforce always saves in the same fixed order, steps 1 to 16. "
                    "Steps with nothing from your files still happen; they are Salesforce's own work."
                )
                _dml = st.selectbox(
                    "When a record is…", ["Created", "Updated", "Deleted"], index=1,
                    help="Like the Flow Trigger Explorer: pick what happens to the record, "
                         "then the table shows which steps run for that action, in order.",
                )
                _by_step: dict[int, list[str]] = {}
                for _node in _sub["nodes"]:
                    for _s in (_node.get("save_order_steps") or []):
                        _by_step.setdefault(int(_s), []).append(str(_node["id"]))
                st.dataframe(
                    save_order_rows(_by_step, _dml),
                    use_container_width=True, hide_index=True,
                )
                _unstepped = sorted(n["id"] for n in _sub["nodes"] if not n.get("save_order_steps"))
                if _unstepped:
                    st.caption(
                        "These have no fixed save step (they run when used, not on save): "
                        + ", ".join(_unstepped[:12]) + ("…" if len(_unstepped) > 12 else "")
                    )
                _cross = [e for e in _sub["edges"] if (e.get("source", "").startswith("SObject:") and e.get("target", "").startswith("SObject:")) or (e.get("target", "").startswith("SObject:") and str(e.get("source", "")) != f"SObject:{_target}")]
                if _cross:
                    st.markdown("#### Also affects other objects")
                    st.caption(
                        "Guessed links are explained once here: they are the orange dashed lines on the map above, "
                        "where names line up but no file proves the link. Solid lines are proven in a file."
                    )
                    for _line in cross_object_lines(_cross, _target):
                        st.markdown(f"- {_line}")
                st.download_button("Download the map data (JSON)", data=json.dumps(export_graph_json(graph), indent=2), file_name="orgpulse_graph.json", mime="application/json")
            else:
                st.info("Pick a project with objects to see its impact map.")
        else:
            _fields = available_fields(field_graph)
            if _fields:
                _default_idx = _fields.index("Field:Discount_Tier__c.Tier_Percent__c") if "Field:Discount_Tier__c.Tier_Percent__c" in _fields else 0
                _field = st.selectbox(
                    "Field", _fields, index=_default_idx,
                    help="Every field found in the files. Choosing one shows everything that reads, writes, validates, or summarises it.",
                )
                _impact = extract_field_impact(field_graph, _field, max_hops=3)
                st.markdown(f"**Field:** `{_field}` at save step {_impact.get('save_order_steps') or 'n/a'}")
                st.markdown(f"**{len(_impact['impacted_components'])}** things touch this field. **{_impact['STATIC_VERIFIED_count']}** links are proven from files, **{_impact['INFERRED_count']}** are guessed from related names.")
                if _impact["impacted_components"]:
                    for _cid in _impact["impacted_components"]:
                        st.markdown(f"- `{_cid}`")
                if _impact["impacted_sobjects"]:
                    st.caption("Objects involved: " + ", ".join(_impact["impacted_sobjects"]))
                st.caption("Includes screen components, page layouts, permission sets and profiles when those files are in the folder.")
            else:
                st.info("No fields found in this project yet.")

    with tab_problems:
        st.subheader("Problems the built-in rules found")
        st.caption("These checks never call an AI model. They read your files and apply fixed Salesforce rules.")
        if findings:
            _sev_counts = {}
            for _f in findings:
                _k = str(getattr(_f.severity, "value", _f.severity))
                _sev_counts[_k] = _sev_counts.get(_k, 0) + 1
            st.markdown(
                " ".join(
                    _badge(f"{SEVERITY_SHAPES.get(k, '○')} {k} × {v}", SEVERITY_COLORS.get(k, "#475569"))
                    for k, v in sorted(_sev_counts.items())
                ),
                unsafe_allow_html=True,
            )
            _obj_by_id = {c.component_id: c.sobject for c in components}
            _order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
            for _f in sorted(findings, key=lambda x: (_order.get(str(getattr(x.severity, "value", x.severity)), 9), x.component_id)):
                _sev = str(getattr(_f.severity, "value", _f.severity))
                _badge_html = _badge(f"{SEVERITY_SHAPES.get(_sev, '○')} {_sev}", SEVERITY_COLORS.get(_sev, "#475569"))
                _symbol = RULE_SYMBOLS.get(_f.rule_id, "•")
                _cat = RULE_CATEGORY_LABELS.get(_f.rule_id, "")
                _title = RULE_TITLES.get(_f.rule_id, _f.rule_id)
                _where_obj = _obj_by_id.get(_f.component_id, "")
                st.markdown(f"{_badge_html} {_badge(_symbol + ' ' + _cat if _cat else _symbol, '#334155')} **{_title}** ({_f.rule_id})" + (f" — affects {_where_obj}" if _where_obj else ""), unsafe_allow_html=True)
                st.markdown(f"- **What:** {_f.message}")
                st.markdown(f"- **Where:** `{_f.component_id}` (line {_f.line_number})")
                st.markdown(f"- **Exact evidence from the file:** `{_f.exact_quote}`")
        else:
            st.success("No problems found by the built-in rules. Clean org, at least on everything the files can prove.")
        st.subheader("Who can see and edit what")
        st.caption("From permission sets and profiles in this folder: object access and field-level security.")
        _obj_rows = [
            {
                "Permission set or profile": result.component_id,
                "Object": perm.object,
                "Create": perm.allow_create,
                "Read": perm.allow_read,
                "Edit": perm.allow_edit,
                "Delete": perm.allow_delete,
                "Can edit all records": perm.modify_all_records,
                "Can view all records": perm.view_all_records,
            }
            for result in security_records
            for perm in result.object_permissions
        ]
        _fld_rows = [
            {
                "Permission set or profile": result.component_id,
                "Field": perm.field,
                "Can see": perm.readable,
                "Can edit": perm.editable,
            }
            for result in security_records
            for perm in result.field_permissions
        ]
        if _obj_rows:
            st.markdown("**Object access**")
            st.dataframe(_obj_rows, use_container_width=True, hide_index=True)
        if _fld_rows:
            st.markdown("**Field-level security (who can see or edit each field)**")
            st.dataframe(_fld_rows, use_container_width=True, hide_index=True)
        if not _obj_rows and not _fld_rows:
            st.info("No permission set or profile files in this folder.")
        st.caption("Sharing rules, organisation-wide defaults and who owns records are not checked here yet (record access depends on live data, not just files).")
        st.subheader("Deployment risk for changed files (CI/CD gate)")
        st.caption("Paste the files changed in a pull request (one per line). OrgPulse maps them to objects and checks what else could break before anything is deployed.")
        _changed_text = st.text_area(
            "Changed files", value="", height=80,
            help="One changed file path per line, for example classes/LeadTriggerHandler.cls. "
                 "In your pull request, open the Files changed view and copy the paths.",
        )
        if st.button("Check deployment risk", type="primary"):
            _changed = [ln.strip() for ln in _changed_text.splitlines() if ln.strip()]
            if not _changed:
                st.info("Add at least one changed file path.")
            else:
                _risk = assess_cicd_risk(_changed, components, findings, field_graph)
                st.markdown(_badge(f"Deployment risk: {_risk.risk_rating}", _risk_color(_risk.risk_rating)), unsafe_allow_html=True)
                st.markdown(f"**{len(_risk.affected_sobjects)}** objects affected: {', '.join(_risk.affected_sobjects) or 'none'}")
                st.markdown(f"**{len(_risk.blast_radius_components)}** things could feel the change:")
                for _cid in _risk.blast_radius_components[:25]:
                    st.markdown(f"- `{_cid}`")
                st.caption("Health scores for affected objects: " + ", ".join(f"{k}={v}" for k, v in sorted(_risk.health_scores.items())) if _risk.health_scores else "Health impact: no scored objects affected.")
                st.markdown("**Before deploying, check:**")
                for _item in _risk.regression_checklist:
                    st.markdown(f"- {_item}")
                st.caption("Review only: this check never deploys anything for you.")

    with tab_copilot:
        st.subheader("Ask questions, get a written answer you can check")
        st.caption(
            "Every answer must quote the exact file lines it relies on. OrgPulse "
            "re-checks each quote inside that file only. Quotes that pass show "
            "'Quote checked: found word for word'. Quotes that fail are marked "
            "'Quote not found' and should not be trusted."
        )
        _ai_mode = st.radio(
            "Where should answers come from?",
            ["Saved GPU answers (no GPU needed)", "Ask the GPU model live"],
            horizontal=True,
        )
        if _ai_mode.startswith("Saved"):
            try:
                _replay = load_replay_results()
                _totals = _replay["totals"]
                st.success(
                    f"Saved answers from a real GPU run: {_totals['schema_valid_calls']} of "
                    f"{_totals['calls']} answers passed the format check, and "
                    f"{_totals['citations_verified']} of {_totals['citations_total']} quotes matched "
                    "their files word for word."
                )
                _use_cases = sorted({c["use_case"] for c in _replay["calls"]})
                _pick = st.selectbox("Answer set", _use_cases)
                _rows = [
                    {
                        "Question set": c["label"],
                        "Format OK": "Yes" if c.get("schema_valid") else "No",
                        "Quotes matched": f"{(c.get('citation_counts') or {}).get('verified', 0)} of {(c.get('citation_counts') or {}).get('items', 0)}",
                        "First answer in (sec)": (c.get("metrics") or {}).get("ttft_s"),
                        "Speed (words/sec)": (c.get("metrics") or {}).get("decode_tok_per_s"),
                    }
                    for c in _replay["calls"]
                    if c["use_case"] == _pick
                ]
                st.dataframe(_rows, use_container_width=True, hide_index=True)
                with st.expander("Quote check details for this answer set"):
                    for c in _replay["calls"]:
                        if c["use_case"] != _pick:
                            continue
                        for verdict in c.get("citation_verdicts") or []:
                            _ok = verdict.get("verdict") in {"EXACT", "WHITESPACE_NORMALIZED"}
                            st.markdown(f"- `{verdict.get('source_component')}` {_quote_badge(_ok)}", unsafe_allow_html=True)
                try:
                    _power = load_replay_power()
                    st.caption(
                        f"GPU power during that run: peak {_power.get('peak_watts')} watts "
                        f"(idle about {_power.get('idle_watts')} watts), 192 GB GPU memory card."
                    )
                except Exception:
                    pass
            except FileNotFoundError:
                st.info("No saved GPU answers found in this copy of the project yet.")
            except Exception as exc:
                st.error(f"Saved answers could not be read: {exc}")
        else:
            st.caption(
                "Live answers need the GPU model running at http://127.0.0.1:8000/v1 "
                "with model orgpulse-coder. This runs all nine question sets and can "
                "take a few minutes. Everything stays as a review suggestion: never "
                "auto-executed or auto-deployed."
            )
            import os as _os

            _base_input = st.text_input(
                "AI server address",
                value=_os.environ.get("ORGPULSE_VLLM_BASE_URL", "http://127.0.0.1:8000/v1"),
                help="Where the GPU model listens. On this computer it is http://127.0.0.1:8000/v1. "
                     "Only change this if you started the model somewhere else.",
            )
            _key_input = st.text_input(
                "Access key",
                value=_os.environ.get("ORGPULSE_VLLM_API_KEY", "orgpulse-local"),
                type="password",
                help="The key the model server expects. For OrgPulse's own GPU setup this is orgpulse-local. "
                     "It is sent only to the server address above.",
            )
            _timeout_input = st.number_input(
                "Wait time (seconds)", value=180, min_value=30, max_value=1200,
                help="How long to wait for one answer before giving up. Bigger orgs need more time.",
            )
            _question = st.text_input(
                "Your own question (optional, for the Q&A set)",
                value="",
                help="Optional. Example: What breaks first if Lead scoring changes?",
            )
            if st.button("Ask the GPU model", type="primary"):
                try:
                    from openai import OpenAI

                    _client = OpenAI(
                        base_url=_base_input.strip(),
                        api_key=_key_input.strip() or "orgpulse-local",
                        timeout=float(_timeout_input),
                    )
                    _org = load_org(project_path)
                    _custom = [_question.strip()] if _question.strip() else None
                    with st.spinner("Asking the GPU model. This can take a few minutes..."):
                        _use_cases_live, _sft_rows, _responses = run_suite(
                            _org, client=_client, model=model_name, custom_questions=_custom
                        )
                    _valid = sum(
                        1
                        for record in _use_cases_live.values()
                        for entry in record["calls"]
                        if entry.get("schema_valid")
                    )
                    _total_calls = sum(len(r["calls"]) for r in _use_cases_live.values())
                    st.success(f"Format check passed: {_valid} of {_total_calls} answers.")
                    for _key, _payload in _responses.items():
                        st.markdown(f"#### {_key}")
                        _check = verify_citations(_payload, _org["sources"])
                        for _verdict in _check["verdicts"]:
                            _ok = _verdict.get("verdict") in {"EXACT", "WHITESPACE_NORMALIZED"}
                            st.markdown(f"- `{_verdict.get('source_component')}` {_quote_badge(_ok)}", unsafe_allow_html=True)
                        with st.expander("Full answer"):
                            st.json(_payload)
                    st.caption(
                        "Review-only recommendation: never auto-executed or auto-deployed. "
                        "Treat any answer whose quotes are not all matched as untrusted."
                    )
                except Exception as exc:
                    _base_url = _base_input.strip()
                    st.error(
                        f"No GPU model answered at {_base_url}. That is expected when no GPU server "
                        "is running on this computer, and nothing is wrong with your files. "
                        "Use Saved GPU answers above (works offline), or start the GPU model "
                        f"(orgpulse-coder) and try again. ({type(exc).__name__})"
                    )
        _report_target = "Opportunity" if "Opportunity" in targets else (targets[0] if targets else "Opportunity")
        _report_sub = extract_sobject_subgraph(graph, [_report_target], max_hops=2)
        st.download_button(
            "Download a written report (Markdown)",
            data=build_report_markdown(_report_target, components, findings, _report_sub),
            file_name=f"orgpulse_report_{_report_target}.md",
            mime="text/markdown",
        )

