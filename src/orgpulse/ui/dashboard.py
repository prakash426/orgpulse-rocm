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
    "synthetic_sfdx": REPO_ROOT / "fixtures" / "synthetic_sfdx",
    "oss_dreamhouse": REPO_ROOT / "fixtures" / "oss_dreamhouse",
    "dreamhouse-lwc (corpus)": Path("/tmp/orgpulse-corpus/dreamhouse-lwc"),
    "ebikes-lwc (corpus)": Path("/tmp/orgpulse-corpus/ebikes-lwc"),
}
# Live vLLM selector is restricted to the verified base model on purpose:
# orgpulse-lora crashes vLLM 0.27.1 fused-MoE loading (F7/R-06). The adapter
# comparison stays visible in the Evaluation tab as an offline result.
LIVE_MODEL_OPTIONS = ["orgpulse-coder"]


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
        "Flow": "Flow", "Trigger": "Trigger", "ApexClass": "Apex class",
        "ValidationRule": "Validation rule", "WorkflowRule": "Workflow rule",
        "RollUpSummary": "Roll-up summary", "ObjectField": "Field",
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
        '<text x="14" y="21" font-weight="700" font-size="12.5" fill="#0f172a">How to read this graph</text>',
        f'<line x1="14" y1="40" x2="40" y2="40" stroke="#334155" stroke-width="2.4"/><text x="48" y="44">Static edge (proven in XML)</text>',
        f'<line x1="14" y1="60" x2="40" y2="60" stroke="#d97706" stroke-width="2.4" stroke-dasharray="6 4"/><text x="48" y="64">Inferred edge (heuristic match)</text>',
        f'<rect x="14" y="76" width="26" height="13" rx="4" fill="#334155"/><text x="48" y="87">Selected SObject hub</text>',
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
        "Inner ring: direct connections",
        "Outer ring: two hops away",
        "Hover for details · drag one node to move it",
    ]):
        legend.append(f'<text x="14" y="{notes_top + offset * 17:.1f}" fill="#64748b">{html_lib.escape(note)}</text>')
    legend.append("</g>")
    parts.append("".join(legend))

    btn_w, btn_h = 168.0, 38.0
    btn_x, btn_y = width - btn_w - 16.0, 16.0
    parts.append(
        f'<g id="auto-align-btn" class="align-btn" transform="translate({btn_x:.1f},{btn_y:.1f})">'
        "<title>Reset all nodes to the computed clean layout</title>"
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
        f"# OrgPulse Audit: {target}",
        "",
        f"Slice components: {len(parser_ids)}",
        f"Static-verified edges: {sum(1 for e in subgraph['edges'] if e['confidence'] == 'STATIC_VERIFIED')}",
        f"Inferred edges: {sum(1 for e in subgraph['edges'] if e['confidence'] == 'INFERRED')}",
        "",
        "## Execution timeline",
        "",
    ]
    for entry in subgraph["execution_timeline"]:
        lines.append(
            f"- step {entry['step']}: `{entry['component_id']}` ({entry['kind']})"
        )
    if not subgraph["execution_timeline"]:
        lines.append("- (no save-ordered components in slice)")
    lines += ["", "## Deterministic findings", ""]
    for finding in slice_findings:
        lines += [
            f"### {finding.rule_id} · {finding.severity} · `{finding.component_id}`",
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
        lines += ["## LLM findings (verified)", ""]
        for item in verified:
            finding = item.finding
            lines += [
                f"### {finding.finding_id} · {finding.severity} · {item.verdict} · `{finding.cited_component_id}`",
                "",
                f"> {finding.exact_quote}",
                "",
                finding.explanation,
                "",
                f"Remediation: {finding.suggested_remediation}",
                "",
            ]
        if not verified:
            lines.append("- (no LLM findings)")
            lines.append("")
    return "\n".join(lines)


def load_scorecard_text() -> str:
    path = REPO_ROOT / "benchmarks" / "results" / "p5_scorecard.md"
    if path.exists():
        return path.read_text()
    return "No scorecard found. Run scripts/score_eval.py first."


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

    st.set_page_config(page_title="OrgPulse Dashboard", layout="wide")
    st.title("OrgPulse")
    st.caption(
        "Salesforce metadata blast-radius explorer. Metadata is analysed locally; "
        "LLM audits run only against the endpoint in Settings."
    )

    with st.sidebar:
        st.header("Project")
        preset_name = st.selectbox(
            "Dataset", [*PRESETS.keys(), "Custom path"], index=0
        )
        custom_path = st.text_input("Custom SFDX path", value="")
        if preset_name == "Custom path" and custom_path.strip():
            project_path = Path(custom_path.strip())
        else:
            project_path = PRESETS.get(preset_name, PRESETS["synthetic_sfdx"])
        st.header("Target")
        max_hops = st.slider("Graph hops", min_value=1, max_value=3, value=2)
        st.header("Mode")
        mode = st.radio(
            "Audit mode",
            ["Deterministic Only", "LLM Audit (vLLM)"],
            index=0,
        )
        model_choice = st.selectbox(
            "Model", LIVE_MODEL_OPTIONS, index=0,
            disabled=mode != "LLM Audit (vLLM)",
        )
        with st.expander("Settings"):
            endpoint = st.text_input(
                "vLLM base URL",
                value=__import__("os").environ.get(
                    "ORGPULSE_VLLM_BASE_URL", "http://127.0.0.1:8000/v1"
                ),
            )
            api_key = st.text_input(
                "API key", type="password",
                value=__import__("os").environ.get("ORGPULSE_VLLM_API_KEY", "orgpulse-local"),
            )
            timeout_s = st.number_input("Timeout (s)", min_value=10, max_value=600, value=180)

    if not project_path.exists():
        st.error(f"Project path not found: {project_path}")
        st.stop()

    try:
        components, findings, graph = load_project(str(project_path))
    except Exception as exc:  # noqa: BLE001 - show in UI
        st.error(f"Failed to parse project: {exc}")
        st.stop()

    targets = list_targets(components, graph)
    if not targets:
        st.warning("No SObject targets found in this project.")
        st.stop()
    default_target = "Opportunity" if "Opportunity" in targets else targets[0]
    with st.sidebar:
        target = st.selectbox("Target SObject", targets, index=targets.index(default_target))

    stats = project_stats(graph)
    subgraph = extract_sobject_subgraph(graph, [target], max_hops=max_hops)
    parser_ids = slice_component_ids(subgraph, components)
    slice_findings = [f for f in findings if f.component_id in parser_ids]

    cols = st.columns(6)
    metrics = [
        ("Components", len(components)),
        ("Findings", len(findings)),
        ("Graph nodes", stats["node_count"]),
        ("Graph edges", stats["edge_count"]),
        ("STATIC_VERIFIED", stats["static_verified"]),
        ("INFERRED", stats["inferred"]),
    ]
    for col, (label, value) in zip(cols, metrics):
        col.metric(label, value)

    tab_graph, tab_findings, tab_llm, tab_eval = st.tabs(
        ["Blast-radius graph", "Deterministic findings", "LLM audit", "Evaluation"]
    )
    with tab_graph:
        st.subheader(f"Blast radius: {target}")
        st.components.v1.html(build_graph_html(graph, target, max_hops), height=820)
        st.markdown(
            '<span style="color:#334155">━━ static XML-proven edge</span> &nbsp; '
            '<span style="color:#d97706">╌╌ inferred edge (dashed)</span> &nbsp; '
            "Hover any node or edge for details. Drag a node to move only it and its connectors.",
            unsafe_allow_html=True,
        )
        st.markdown("**Execution timeline (ascending save order)**")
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
            st.info("No save-ordered components in this slice.")

    with tab_findings:
        st.subheader("Deterministic findings in slice")
        if not slice_findings:
            st.info("No deterministic findings for this slice.")
        for finding in slice_findings:
            st.markdown(
                f"{_badge(finding.severity, severity_color(finding.severity))} "
                f"**{finding.rule_id}** · `{finding.component_id}` · line {finding.line_number}",
                unsafe_allow_html=True,
            )
            st.markdown(f"> {finding.exact_quote}")
            st.write(finding.message)
            st.divider()

    with tab_llm:
        st.subheader("LLM audit (vLLM)")
        if mode != "LLM Audit (vLLM)":
            st.info("Switch Audit mode in the sidebar to LLM Audit (vLLM) to enable model calls.")
        else:
            if st.button("Run LLM audit", type="primary"):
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
                        f"Audit complete: {len(verified)} findings, "
                        f"{metrics_llm.total_tokens} tokens, {metrics_llm.total_latency_s:.1f}s"
                    )
                except Exception as exc:  # noqa: BLE001 - surface friendly error
                    st.error(
                        "LLM endpoint unreachable or rejected the request. "
                        "Start vLLM (see Agent.md Section 4) or use Deterministic Only. "
                        f"Detail: {exc}"
                    )
            verified = st.session_state.get("llm_verified")
            if verified:
                for item in verified:
                    finding = item.finding
                    color = VERDICT_COLORS.get(item.verdict, "#475569")
                    st.markdown(
                        f"{_badge(item.verdict, color)} {_badge(finding.severity, severity_color(finding.severity))} "
                        f"**{finding.finding_id}** · `{finding.cited_component_id}`",
                        unsafe_allow_html=True,
                    )
                    st.markdown(f"> {finding.exact_quote}")
                    st.write(finding.explanation)
                    st.write(f"**Path:** {' → '.join(finding.dependency_path) or '(none)'}")
                    st.write(f"**Fix:** {finding.suggested_remediation}")
                    if item.missing_components:
                        st.warning("Missing components: " + ", ".join(item.missing_components))
                    if item.missing_edges:
                        st.warning("Missing edges: " + "; ".join(item.missing_edges))
                    st.divider()
            elif mode == "LLM Audit (vLLM)":
                st.caption("No LLM run yet in this session.")

    with tab_eval:
        st.subheader("Evaluation artifacts")
        st.markdown(load_scorecard_text())
        compare_path = REPO_ROOT / "benchmarks" / "results" / "adapter_eval_compare.json"
        st.info(
            "LoRA adapter comparison below was evaluated offline via Transformers "
            "generate, because vLLM 0.27.1 fused-MoE LoRA loading fails on PEFT "
            "expert weights (F7/R-06). The live Model selector is therefore "
            "restricted to orgpulse-coder."
        )
        if compare_path.exists():
            with st.expander("LoRA adapter comparison (JSON)"):
                st.json(json.loads(compare_path.read_text()))

    verified_now = st.session_state.get("llm_verified") if mode == "LLM Audit (vLLM)" else None
    report_md = build_report_markdown(target, components, findings, subgraph, verified_now)
    c1, c2, c3 = st.columns(3)
    c1.download_button(
        "Download report (Markdown)", data=report_md,
        file_name=f"orgpulse_{target}_report.md", mime="text/markdown",
    )
    c2.download_button(
        "Download graph (JSON)", data=json.dumps(graph_export_dict(graph), indent=2),
        file_name=f"orgpulse_{target}_graph.json", mime="application/json",
    )
    c3.download_button(
        "Download findings (JSON)",
        data=json.dumps([f.model_dump() for f in slice_findings], indent=2),
        file_name=f"orgpulse_{target}_findings.json", mime="application/json",
    )


if __name__ == "__main__":
    main()
