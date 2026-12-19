"""OrgPulse dashboard data helpers (tested without a browser)."""

import json
from functools import lru_cache
from pathlib import Path

import networkx as nx

from orgpulse.graph import build_dependency_graph, export_graph_json, extract_sobject_subgraph, graph_stats
from orgpulse.llm.context_packer import ComponentIndex
from orgpulse.parser import parse_sfdx_directory, run_static_rules
from orgpulse.parser.models import ParsedComponent, StaticFinding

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
    "Practice problems (sample org)": REPO_ROOT / "fixtures" / "synthetic_sfdx",
    "Sample project (Dreamhouse)": REPO_ROOT / "fixtures" / "oss_dreamhouse",
    "Downloaded sample: Dreamhouse (LWC)": Path("/tmp/orgpulse-corpus/dreamhouse-lwc"),
    "Downloaded sample: eBikes (LWC)": Path("/tmp/orgpulse-corpus/ebikes-lwc"),
}
DEFAULT_PRESET = "Practice problems (sample org)"
CUSTOM_PRESET_LABEL = "A folder on this computer…"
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
    max_radius = min(width, height) / 2.0 - 84.0
    radius = 0.0
    for hop in sorted(rings):
        members = sorted(rings[hop])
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
function resetLayout() {
  document.querySelectorAll('.node').forEach(g => {
    const id = g.dataset.id;
    pos[id] = [...initial[id]];
    g.setAttribute('transform', 'translate(' + pos[id][0] + ',' + pos[id][1] + ')');
  });
  redraw();
}
document.getElementById('auto-align-btn')?.addEventListener('click', resetLayout);
let drag = null;
document.querySelectorAll('.node').forEach(g => {
  g.addEventListener('pointerdown', ev => {
    const r = svg.getBoundingClientRect();
    drag = {id: g.dataset.id, cx: ev.clientX, cy: ev.clientY, x: pos[g.dataset.id][0], y: pos[g.dataset.id][1], sx: parseFloat(svg.viewBox.baseVal.width) / r.width, sy: parseFloat(svg.viewBox.baseVal.height) / r.height};
    g.setPointerCapture(ev.pointerId);
    ev.preventDefault();
  });
  g.addEventListener('pointermove', ev => {
    if (!drag || drag.id !== g.dataset.id) return;
    pos[g.dataset.id] = [drag.x + (ev.clientX - drag.cx) * drag.sx, drag.y + (ev.clientY - drag.cy) * drag.sy];
    g.setAttribute('transform', 'translate(' + pos[g.dataset.id][0] + ',' + pos[g.dataset.id][1] + ')');
    redraw();
  });
  ['pointerup', 'pointercancel'].forEach(t => g.addEventListener(t, () => { drag = null; }));
});
</script>
"""


def build_graph_svg(graph: nx.DiGraph, target: str, max_hops: int = 2,
                    width: int = 1240, height: int = 860) -> str:
    """Fixed radial SVG graph (Schema-Builder style), no physics simulation.

    Hub card at center, hop rings at computed radii, curved edges whose
    labels live in hover titles only. Dragging moves only the grabbed
    node and its edges. Static layout is regenerated per render.
    """
    import html as html_lib

    subgraph = extract_sobject_subgraph(graph, [target], max_hops=max_hops)
    positions = _layout_positions(subgraph, target, max_hops, width, height)
    hub_id = f"SObject:{target}"
    cx, cy = positions.get(hub_id, (width / 2.0, height / 2.0))
    kind_codes = {
        "Flow": "FL", "Trigger": "TR", "ApexClass": "AX", "ValidationRule": "VR",
        "WorkflowRule": "WF", "RollUpSummary": "RU", "ObjectField": "FI", "SObject": "SO",
    }
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="100%" role="img" style="font-family:system-ui,sans-serif">',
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
        f'<rect width="{width}" height="{height}" fill="url(#bgGrad)"/>',
        f'<rect width="{width}" height="{height}" fill="url(#grid)"/>',
        f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="150" fill="url(#hubGlow)"/>',
    ]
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
            label_x, label_y = ux * (radius + 14), uy * (radius + 14) + 4
            anchor = "start" if ux > 0.35 else "end" if ux < -0.35 else "middle"
            parts.append(
                group_open
                + f'<circle r="{radius}" fill="{color}" stroke="#ffffff" stroke-width="2.5" filter="url(#soft)"/>'
                + f'<text class="code" y="3.5">{html_lib.escape(code)}</text>'
                + f'<text x="{label_x:.1f}" y="{label_y:.1f}" style="text-anchor:{anchor}">{label}</text></g>'
            )
    kind_labels = {
        "Flow": "Flow", "Trigger": "Trigger (runs on save)",
        "ApexClass": "Apex code class",
        "ValidationRule": "Validation rule", "WorkflowRule": "Workflow rule (old style)",
        "RollUpSummary": "Roll-up field (total from below)", "ObjectField": "Field",
    }
    kinds_present = [
        kind for kind in kind_labels
        if any(node.get("kind") == kind for node in subgraph["nodes"])
    ]
    leg_w = 262.0
    leg_row_h = 20.0
    leg_h = 34 + 28 + 20 + len(kinds_present) * leg_row_h + 30 + 3 * 17 + 18
    leg_x, leg_y = 16.0, height - 16.0 - leg_h
    legend = [
        f'<g class="legend" transform="translate({leg_x:.1f},{leg_y:.1f})">',
        f'<rect width="{leg_w:.1f}" height="{leg_h:.1f}" rx="10" fill="#ffffff" fill-opacity="0.94" stroke="#cbd5e1" filter="url(#soft)"/>',
        '<text x="14" y="21" font-weight="700" font-size="12.5" fill="#0f172a">How to read this map</text>',
        f'<line x1="14" y1="40" x2="40" y2="40" stroke="#334155" stroke-width="2.4"/><text x="48" y="44">Proven link (written in the file)</text>',
        f'<line x1="14" y1="60" x2="40" y2="60" stroke="#d97706" stroke-width="2.4" stroke-dasharray="6 4"/><text x="48" y="64">Likely link (matched by pattern)</text>',
        f'<rect x="14" y="76" width="26" height="13" rx="4" fill="#334155"/><text x="48" y="87">The object you picked</text>',
    ]
    row_y = 108.0
    for kind in kinds_present:
        legend.append(
            f'<circle cx="27" cy="{row_y - 4:.1f}" r="7" fill="{KIND_COLORS.get(kind, "#475569")}"/>'
            f'<text x="48" y="{row_y:.1f}">{html_lib.escape(kind_labels[kind])}</text>'
        )
        row_y += leg_row_h
    legend.append(f'<line x1="14" y1="{row_y + 4:.1f}" x2="{leg_w - 14:.1f}" y2="{row_y + 4:.1f}" stroke="#e2e8f0"/>')
    notes_top = row_y + 24
    for offset, note in enumerate([
        "Ring 1: directly connected",
        "Ring 2: two steps away",
        "Hover for details · drag a dot to move it",
    ]):
        legend.append(f'<text x="14" y="{notes_top + offset * 17:.1f}" fill="#64748b">{html_lib.escape(note)}</text>')
    legend.append("</g>")
    parts.append("".join(legend))

    btn_w, btn_h = 168.0, 38.0
    btn_x, btn_y = width - btn_w - 16.0, 16.0
    parts.append(
        f'<g id="auto-align-btn" class="align-btn" transform="translate({btn_x:.1f},{btn_y:.1f})">'
        "<title>Put every dot back into its tidy place</title>"
        f'<rect width="{btn_w:.1f}" height="{btn_h:.1f}" rx="9" fill="#1e293b" filter="url(#soft)"/>'
        f'<text x="{btn_w / 2:.1f}" y="{btn_h / 2 + 5:.1f}" text-anchor="middle">⟲ Auto-align</text></g>'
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


def load_scorecard_text() -> str:
    path = REPO_ROOT / "benchmarks" / "results" / "p5_scorecard.md"
    if path.exists():
        return path.read_text()
    return "No test results found yet. Run scripts/score_eval.py first."


def graph_export_dict(graph: nx.DiGraph) -> dict:
    return export_graph_json(graph)


def project_stats(graph: nx.DiGraph) -> dict:
    return graph_stats(graph)


def _badge(text: str, color: str) -> str:
    return (
        f'<span style="background:{color};color:#fff;padding:2px 8px;'
        f'border-radius:4px;font-size:12px;font-weight:600">{text}</span>'
    )


def main() -> None:
    import streamlit as st

    st.set_page_config(page_title="OrgPulse: Salesforce impact checker", layout="wide")
    st.markdown(DASHBOARD_CSS, unsafe_allow_html=True)
    st.title("OrgPulse")
    st.caption(
        "Before you change something in Salesforce, see what else it touches. "
        "OrgPulse checks your files right here on this computer; the optional "
        "AI check runs only when you press its button."
    )

    with st.sidebar:
        st.header("1. Choose a project")
        preset_name = st.selectbox(
            "Project to check", [*PRESETS.keys(), CUSTOM_PRESET_LABEL], index=0
        )
        custom_path = st.text_input("Folder path (your SFDX project folder)", value="")
        if preset_name == CUSTOM_PRESET_LABEL and custom_path.strip():
            project_path = Path(custom_path.strip())
        else:
            project_path = PRESETS.get(preset_name, PRESETS[DEFAULT_PRESET])
        st.header("2. Pick an object")
        max_hops = st.slider(
            "How far to look (1 = direct neighbours only)", min_value=1, max_value=3, value=2
        )
        st.header("3. How deep should we check?")
        mode = st.radio(
            "Check type",
            ["Quick check (built-in rules, no AI)", AI_MODE_LABEL],
            index=0,
        )
        model_choice = st.selectbox(
            "AI model", LIVE_MODEL_OPTIONS, index=0,
            disabled=mode != AI_MODE_LABEL,
            help="Only the verified GPU model is offered here. The trained "
            "adapter was tested offline; see Test results for why.",
        )
        with st.expander("AI server settings"):
            endpoint = st.text_input(
                "AI server address",
                value=__import__("os").environ.get(
                    "ORGPULSE_VLLM_BASE_URL", "http://127.0.0.1:8000/v1"
                ),
            )
            api_key = st.text_input(
                "Access key", type="password",
                value=__import__("os").environ.get("ORGPULSE_VLLM_API_KEY", "orgpulse-local"),
            )
            timeout_s = st.number_input(
                "Wait time (seconds)", min_value=10, max_value=600, value=180
            )

    if not project_path.exists():
        st.error(f"We could not find that folder: {project_path}")
        st.stop()

    try:
        components, findings, graph = load_project(str(project_path))
    except Exception as exc:  # noqa: BLE001 - show in UI
        st.error(f"We could not read this project. Details: {exc}")
        st.stop()

    targets = list_targets(components, graph)
    if not targets:
        st.warning("No Salesforce objects found in this project yet. Pick another project or folder.")
        st.stop()
    default_target = "Opportunity" if "Opportunity" in targets else targets[0]
    with st.sidebar:
        target = st.selectbox(
            "Object (for example Opportunity)", targets,
            index=targets.index(default_target),
        )

    stats = project_stats(graph)
    subgraph = extract_sobject_subgraph(graph, [target], max_hops=max_hops)
    parser_ids = slice_component_ids(subgraph, components)
    slice_findings = [f for f in findings if f.component_id in parser_ids]

    cols = st.columns(6)
    metrics = [
        ("Things checked", len(components)),
        ("Possible problems", len(findings)),
        ("Items in map", stats["node_count"]),
        ("Connections in map", stats["edge_count"]),
        ("Proven links", stats["static_verified"]),
        ("Likely links", stats["inferred"]),
    ]
    for col, (label, value) in zip(cols, metrics):
        col.metric(label, value)

    tab_graph, tab_findings, tab_llm, tab_eval = st.tabs(
        ["Impact map", "Problems found", "AI check", "Test results"]
    )
    with tab_graph:
        st.subheader(f"What touches {target}?")
        st.components.v1.html(build_graph_html(graph, target, max_hops), height=820)
        st.markdown(
            '<span style="color:#334155">━━ proven link (written in the file)</span> &nbsp; '
            '<span style="color:#d97706">╌╌ likely link (dashed)</span> &nbsp; '
            "Hover a dot or line for details. Drag a dot to move only it. "
            "Use Auto-align to tidy everything back.",
            unsafe_allow_html=True,
        )
        st.markdown("**Save order: what runs, in order, when a record is saved**")
        st.caption("Lower step number runs earlier. Steps follow Salesforce's official save order.")
        timeline_rows = [
            {
                "step": e["step"],
                "component_id": e["component_id"],
                "kind": e["kind"],
                "sobject": e["sobject"],
                "save_order_steps": ", ".join(str(s) for s in e["save_order_steps"]),
            }
            for e in subgraph["execution_timeline"]
        ]
        if timeline_rows:
            st.dataframe(timeline_rows, use_container_width=True)
        else:
            st.info("Nothing here runs automatically when this object is saved.")

    with tab_findings:
        st.subheader(f"Possible problems with {target}")
        if not slice_findings:
            st.info("Good news: the quick check found no problems for this object.")
        for finding in slice_findings:
            st.markdown(
                f"{_badge(SEVERITY_TITLES.get(finding.severity, finding.severity), severity_color(finding.severity))} "
                f"**{RULE_TITLES.get(finding.rule_id, finding.rule_id)}** ({finding.rule_id}) · `{finding.component_id}` · line {finding.line_number}",
                unsafe_allow_html=True,
            )
            st.markdown(f"> {finding.exact_quote}")
            st.write(finding.message)
            st.divider()

    with tab_llm:
        st.subheader("AI check")
        if mode != AI_MODE_LABEL:
            st.info("Choose AI check under “How deep should we check?” in the sidebar, then press the button here.")
        else:
            if st.button("Run AI check", type="primary"):
                import os

                os.environ["ORGPULSE_VLLM_BASE_URL"] = endpoint.strip()
                os.environ["ORGPULSE_VLLM_API_KEY"] = api_key.strip()
                try:
                    import openai

                    from orgpulse.llm import build_combined_context, run_structured_audit
                    from orgpulse.verifier import verify_audit_response

                    client = openai.OpenAI(base_url=endpoint.strip(), api_key=api_key.strip())
                    packed = build_combined_context(target, components, findings, graph, max_hops=max_hops)
                    response, metrics_llm = run_structured_audit(
                        packed, timeout=float(timeout_s), client=client, model=model_choice
                    )
                    verified = verify_audit_response(response, components, graph)
                    st.session_state["llm_verified"] = verified
                    st.session_state["llm_metrics"] = metrics_llm
                    st.success(
                        f"AI check finished: {len(verified)} possible problems, "
                        f"{metrics_llm.total_tokens} tokens, {metrics_llm.total_latency_s:.1f} seconds. "
                        "Each quote was checked against your files."
                    )
                except Exception as exc:  # noqa: BLE001 - surface friendly error
                    st.error(
                        "We could not reach the AI server. Check the address and "
                        "access key under AI server settings, make sure the GPU "
                        f"server is running, or use the quick check instead. Details: {exc}"
                    )
            verified = st.session_state.get("llm_verified")
            if verified:
                for item in verified:
                    finding = item.finding
                    color = VERDICT_COLORS.get(str(item.verdict), "#475569")
                    st.markdown(
                        f"{_badge(VERDICT_TITLES.get(str(item.verdict), str(item.verdict)), color)} {_badge(SEVERITY_TITLES.get(finding.severity, finding.severity), severity_color(finding.severity))} "
                        f"**{finding.finding_id}** · `{finding.cited_component_id}`",
                        unsafe_allow_html=True,
                    )
                    st.markdown(f"> {finding.exact_quote}")
                    st.write(finding.explanation)
                    st.write(f"**How it connects:** {' → '.join(finding.dependency_path) or '(no path given)'}")
                    st.write(f"**Suggested fix:** {finding.suggested_remediation}")
                    if item.missing_components:
                        st.warning("Names we could not find in your files: " + ", ".join(item.missing_components))
                    if item.missing_edges:
                        st.warning("Connections we could not confirm: " + "; ".join(item.missing_edges))
                    st.divider()
            elif mode == AI_MODE_LABEL:
                st.caption("You have not run the AI check in this visit yet.")

    with tab_eval:
        st.subheader("How well does OrgPulse work?")
        st.markdown(load_scorecard_text())
        compare_path = REPO_ROOT / "benchmarks" / "results" / "adapter_eval_compare.json"
        st.info(
            "The trained AI adapter comparison below comes from an offline test, "
            "not the live AI server: the live server cannot load the adapter yet "
            "(known issue). That is why the AI model list only offers the "
            "verified model."
        )
        if compare_path.exists():
            with st.expander("Trained AI comparison (technical details)"):
                st.json(json.loads(compare_path.read_text()))

    verified_now = st.session_state.get("llm_verified") if mode == AI_MODE_LABEL else None
    report_md = build_report_markdown(target, components, findings, subgraph, verified_now)
    c1, c2, c3 = st.columns(3)
    c1.download_button(
        "Download the report", data=report_md,
        file_name=f"orgpulse_{target}_report.md", mime="text/markdown",
    )
    c2.download_button(
        "Download the connection map (JSON)", data=json.dumps(graph_export_dict(graph), indent=2),
        file_name=f"orgpulse_{target}_graph.json", mime="application/json",
    )
    c3.download_button(
        "Download the problems list (JSON)",
        data=json.dumps([f.model_dump() for f in slice_findings], indent=2),
        file_name=f"orgpulse_{target}_findings.json", mime="application/json",
    )


if __name__ == "__main__":
    main()
