"""Typed NetworkX dependency graph over parsed SFDX components (P3-02).

Nodes are one hub per SObject (``SObject:<Name>``) plus one node per
``ParsedComponent`` keyed by its ``component_id``. Every edge carries
``rel``, ``confidence`` (``STATIC_VERIFIED`` or ``INFERRED``) and a short
``evidence`` string naming the XML tag, trigger declaration, or heuristic
match behind the link. Pure and deterministic: no execution, no network.
"""

import re
from collections import Counter
from itertools import combinations

import networkx as nx

from orgpulse.parser.models import ParsedComponent, StaticFinding

STATIC_VERIFIED = "STATIC_VERIFIED"
INFERRED = "INFERRED"

_SEVERITY_RANK = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "INFO": 4}
_NO_STEP = 10**9
# Apex generic/primitive type names the parser's typed-object scan can
# capture (Set<Id>, List<String>, ...); never SObject API names.
_NON_SOBJECT_TYPES = {
    "Id", "String", "Integer", "Long", "Double", "Decimal", "Boolean",
    "Date", "Datetime", "Time", "Blob", "Object", "List", "Map", "Set", "Void",
}


def _hub(sobject: str) -> str:
    return f"SObject:{sobject}"


def _apex_name(component_id: str) -> str:
    return component_id.split(":", 1)[-1]


def _field_key(component: ParsedComponent) -> tuple[str, str] | None:
    """(sobject, field) for Field: mapped components, else None."""
    if not component.component_id.startswith("Field:"):
        return None
    body = component.component_id.split(":", 1)[-1]
    if "." not in body:
        return None
    sobject, field = body.split(".", 1)
    return sobject, field


def _node_id(component: ParsedComponent) -> str:
    """Graph node id for a component.

    Roll-up summaries use their kind prefix (for example
    ``RollUpSummary:Opportunity.Total_Discounted_Lines__c``) even though the
    parser component_id is ``Field:...``; every other kind keeps its
    parser component_id verbatim.
    """
    if component.kind == "RollUpSummary":
        key = _field_key(component)
        if key is not None:
            return f"RollUpSummary:{key[0]}.{key[1]}"
        body = component.component_id.split(":", 1)[-1]
        return f"RollUpSummary:{body}"
    return component.component_id


def _bare_fields(component: ParsedComponent) -> set[str]:
    """Field names a component references, normalized to the bare API name."""
    names: set[str] = set()
    for value in component.references.get("fields") or []:
        names.add(value.rsplit(".", 1)[-1])
    return names


class _EdgeWriter:
    """DiGraph edge writer: one edge per ordered pair, deterministic wins.

    STATIC_VERIFIED beats INFERRED; among INFERRED edges DYNAMIC_APEX_REF
    beats INFERRED_DML_OR_QUERY. First writer wins otherwise, so callers
    add edges in precedence order (static, dynamic, inferred, interaction).
    """

    def __init__(self, graph: nx.DiGraph) -> None:
        self.graph = graph

    def __call__(self, source: str, target: str, rel: str,
                 confidence: str, evidence: str) -> None:
        if source == target:
            return
        self.graph.add_node(source)
        self.graph.add_node(target)
        existing = self.graph.get_edge_data(source, target)
        if existing is None:
            self.graph.add_edge(source, target, rel=rel,
                                confidence=confidence, evidence=evidence)
            return
        old_conf = existing.get("confidence")
        if old_conf == STATIC_VERIFIED and confidence == INFERRED:
            return
        if old_conf == INFERRED and confidence == STATIC_VERIFIED:
            self.graph.add_edge(source, target, rel=rel,
                                confidence=confidence, evidence=evidence)
            return
        if (
            old_conf == INFERRED
            and confidence == INFERRED
            and existing.get("rel") == "INFERRED_DML_OR_QUERY"
            and rel == "DYNAMIC_APEX_REF"
        ):
            self.graph.add_edge(source, target, rel=rel,
                                confidence=confidence, evidence=evidence)


def _finding_summary(findings: list[StaticFinding]) -> dict[str, tuple[int, str | None]]:
    counts: Counter[str] = Counter(f.component_id for f in findings)
    worst: dict[str, str] = {}
    for finding in findings:
        current = worst.get(finding.component_id)
        if current is None or _SEVERITY_RANK.get(finding.severity, 99) < _SEVERITY_RANK.get(current, 99):
            worst[finding.component_id] = finding.severity
    return {cid: (counts[cid], worst.get(cid)) for cid in counts}


def _flow_apex_invocations(raw_text: str) -> list[str]:
    """actionName values called with <actionType>apex</actionType> in a Flow."""
    names: list[str] = []
    for block in re.findall(r"<actionCalls>(.*?)</actionCalls>", raw_text, re.DOTALL):
        if not re.search(r"<actionType>\s*apex\s*</actionType>", block):
            continue
        match = re.search(r"<actionName>\s*([^<\s]+)\s*</actionName>", block)
        if match:
            names.append(match.group(1))
    return names


def _flow_update_fields(component: ParsedComponent) -> set[str]:
    """Fields a Flow writes: $Record assignments and record-node <field> tags."""
    writes = set(
        re.findall(r"<assignToReference>\s*\$Record\.([A-Za-z][A-Za-z0-9_]*)", component.raw_text)
    )
    writes |= set(re.findall(r"<field>\s*([A-Za-z][A-Za-z0-9_]*)\s*</field>", component.raw_text))
    return writes


def _dynamic_targets(component: ParsedComponent) -> tuple[list[str], list[str]]:
    """(sobject names from Database.query FROM, class names from Type.forName)."""
    raw = component.raw_text
    sobjects: list[str] = []
    for match in re.finditer(r"Database\.query\s*\(\s*(['\"])(.*?)\1", raw, re.DOTALL):
        literal = match.group(2)
        for obj in re.findall(r"\bFROM\s+([A-Za-z][A-Za-z0-9_]*)", literal, re.IGNORECASE):
            if obj not in sobjects:
                sobjects.append(obj)
    classes: list[str] = []
    for name in re.findall(r"Type\.forName\s*\(\s*(['\"])([^'\"]+)\1", raw):
        cls = name[1]
        if cls not in classes:
            classes.append(cls)
    for name in component.references.get("reflection") or []:
        if name not in classes:
            classes.append(name)
    return sobjects, classes


def _qualified_call_names(component: ParsedComponent) -> list[str]:
    """Class names of direct Class.method( calls (parser apex_calls preferred)."""
    names: list[str] = []
    for call in component.references.get("apex_calls") or []:
        cls = call.split(".", 1)[0]
        if cls and cls not in names:
            names.append(cls)
    if names:
        return names
    for cls, _meth in re.findall(r"\b([A-Z][A-Za-z0-9_]*)\.(\w+)\s*\(", component.raw_text):
        if cls not in {"System", "Trigger", "List", "Map", "Set", "String"} and cls not in names:
            names.append(cls)
    return names


def _ensure_hub(graph: nx.DiGraph, sobject: str) -> None:
    if sobject and _hub(sobject) not in graph:
        graph.add_node(_hub(sobject), kind="SObject", sobject=sobject)


def build_dependency_graph(
    components: list[ParsedComponent],
    findings: list[StaticFinding],
) -> nx.DiGraph:
    """Build the typed SObject dependency graph from parsed components.

    Edge ``rel`` values: TRIGGERS_FLOW, REFERENCES_OBJECT, TRIGGERS_APEX,
    VALIDATES, WORKFLOW_ON, HAS_FIELD, SUMMARIZES_CHILD,
    CASCADES_PARENT_SAVE, LOOKUP_TO (all STATIC_VERIFIED); CALLS_APEX,
    INVOKES_APEX, READS_FIELD, UPDATES_FIELD (STATIC_VERIFIED);
    DYNAMIC_APEX_REF, INFERRED_DML_OR_QUERY (INFERRED);
    SAVE_ORDER_INTERACTION (STATIC_VERIFIED on a shared field, else INFERRED).
    """
    graph: nx.DiGraph = nx.DiGraph()
    add = _EdgeWriter(graph)
    ordered = sorted(components, key=lambda c: c.component_id)
    summary = _finding_summary(findings)

    apex_by_name = {
        _apex_name(c.component_id): c.component_id
        for c in ordered
        if c.kind == "ApexClass"
    }
    # Inner/DTO types declared in Apex sources (public class Coordinates ...)
    # are captured by the parser's typed-object scan but are not SObjects.
    declared_types = {
        name
        for component in ordered
        if component.kind in {"ApexClass", "Trigger"}
        for name in re.findall(r"\b(?:class|enum|interface)\s+(\w+)", component.raw_text)
    }
    node_id_by_component = {c.component_id: _node_id(c) for c in ordered}
    field_node_by_key: dict[tuple[str, str], str] = {}
    for component in ordered:
        key = _field_key(component)
        if key is not None:
            field_node_by_key[key] = node_id_by_component[component.component_id]

    for component in ordered:
        count, worst = summary.get(component.component_id, (0, None))
        graph.add_node(
            node_id_by_component[component.component_id],
            kind=component.kind,
            sobject=component.sobject,
            file_path=component.file_path,
            save_order_steps=list(component.save_order_steps),
            finding_count=count,
            max_severity=worst,
        )
    for component in ordered:
        _ensure_hub(graph, component.sobject or "")
        for ref in component.references.get("sobjects") or []:
            if ref not in apex_by_name and ref not in _NON_SOBJECT_TYPES and ref not in declared_types:
                _ensure_hub(graph, ref)

    # STATIC_VERIFIED hub edges: SObject -> component.
    for component in ordered:
        cid = node_id_by_component[component.component_id]
        refs = component.references
        if component.kind == "Flow":
            targets = list(refs.get("sobjects") or [])
            if component.sobject and component.sobject not in targets:
                targets.insert(0, component.sobject)
            for obj in dict.fromkeys(targets):
                if obj in apex_by_name or obj in _NON_SOBJECT_TYPES or obj in declared_types:
                    continue
                if component.save_order_steps and obj == component.sobject:
                    rel = "TRIGGERS_FLOW"
                    evidence = f"Flow <start><object>{obj}</object> record-triggered"
                else:
                    rel = "REFERENCES_OBJECT"
                    evidence = f"Flow references {obj} in record node <object>"
                add(_hub(obj), cid, rel, STATIC_VERIFIED, evidence)
        elif component.kind == "Trigger" and component.sobject:
            add(_hub(component.sobject), cid, "TRIGGERS_APEX", STATIC_VERIFIED,
                f"trigger declaration on {component.sobject}")
        elif component.kind == "ValidationRule" and component.sobject:
            add(_hub(component.sobject), cid, "VALIDATES", STATIC_VERIFIED,
                f"validation rule for {component.sobject} (<fullName>)")
        elif component.kind == "WorkflowRule" and component.sobject:
            add(_hub(component.sobject), cid, "WORKFLOW_ON", STATIC_VERIFIED,
                f"workflow rules for {component.sobject} (<Workflow>)")
        elif component.kind in {"ObjectField", "RollUpSummary"} and component.sobject:
            add(_hub(component.sobject), cid, "HAS_FIELD", STATIC_VERIFIED,
                f"field {cid.split(':', 1)[-1]} declared on {component.sobject}")

    # STATIC_VERIFIED roll-up and lookup edges.
    for component in ordered:
        cid = node_id_by_component[component.component_id]
        refs = component.references
        if component.kind == "RollUpSummary":
            summarized = (refs.get("fields") or [None])[0]
            child = None
            if summarized and "." in summarized:
                child = summarized.split(".", 1)[0]
            elif refs.get("sobjects"):
                child = refs["sobjects"][0]
            if child:
                _ensure_hub(graph, child)
                add(cid, _hub(child), "SUMMARIZES_CHILD", STATIC_VERIFIED,
                    f"<summarizedField>{summarized}</summarizedField>")
            if component.sobject:
                add(cid, _hub(component.sobject), "CASCADES_PARENT_SAVE",
                    STATIC_VERIFIED,
                    f"roll-up recalculation resaves {component.sobject} at step 16")
        if component.kind == "ObjectField":
            for target in refs.get("lookups") or []:
                _ensure_hub(graph, target)
                add(cid, _hub(target), "LOOKUP_TO", STATIC_VERIFIED,
                    f"<referenceTo>{target}</referenceTo>")

    # STATIC_VERIFIED Apex call edges.
    for component in ordered:
        cid = node_id_by_component[component.component_id]
        if component.kind in {"Trigger", "ApexClass"}:
            for cls in _qualified_call_names(component):
                target = apex_by_name.get(cls)
                if target and target != cid:
                    add(cid, target, "CALLS_APEX", STATIC_VERIFIED,
                        f"direct call {cls}.(...) in {component.kind} source")
        if component.kind == "Flow":
            for cls in _flow_apex_invocations(component.raw_text):
                target = apex_by_name.get(cls)
                if target:
                    add(cid, target, "INVOKES_APEX", STATIC_VERIFIED,
                        f"<actionType>apex</actionType><actionName>{cls}</actionName>")

    # STATIC_VERIFIED field read/write edges to parsed Field nodes.
    for component in ordered:
        if component.kind not in {"Flow", "WorkflowRule", "ValidationRule"}:
            continue
        cid = node_id_by_component[component.component_id]
        candidates = [component.sobject] if component.sobject else []
        for ref in component.references.get("sobjects") or []:
            if ref not in candidates and ref not in apex_by_name:
                candidates.append(ref)
        writes = _flow_update_fields(component) if component.kind == "Flow" else set()
        for raw_field in component.references.get("fields") or []:
            bare = raw_field.rsplit(".", 1)[-1]
            target_node = None
            for obj in candidates:
                target_node = field_node_by_key.get((obj, bare))
                if target_node:
                    break
            if not target_node or target_node == cid:
                continue
            if component.kind == "WorkflowRule":
                rel = "UPDATES_FIELD"
                evidence = f"<fieldUpdates><field>{bare}</field>"
            elif component.kind == "ValidationRule":
                rel = "READS_FIELD"
                evidence = f"formula identifier {bare} in <errorConditionFormula>"
            elif bare in writes:
                rel = "UPDATES_FIELD"
                evidence = f"write to $Record.{bare} / <field>{bare}</field>"
            else:
                rel = "READS_FIELD"
                evidence = f"$Record.{bare} reference"
            add(cid, target_node, rel, STATIC_VERIFIED, evidence)

    # INFERRED dynamic Apex edges (Database.query / Type.forName in ApexClass).
    for component in ordered:
        if component.kind != "ApexClass":
            continue
        cid = node_id_by_component[component.component_id]
        dyn_sobjects, dyn_classes = _dynamic_targets(component)
        for obj in dyn_sobjects:
            if obj in apex_by_name or obj in _NON_SOBJECT_TYPES or obj in declared_types:
                continue
            _ensure_hub(graph, obj)
            add(cid, _hub(obj), "DYNAMIC_APEX_REF", INFERRED,
                f"Database.query dynamic SOQL FROM {obj}")
        for cls in dyn_classes:
            target = apex_by_name.get(cls)
            if target and target != cid:
                add(cid, target, "DYNAMIC_APEX_REF", INFERRED,
                    f"Type.forName('{cls}') reflection")

    # INFERRED Apex/Trigger -> SObject edges from SOQL/DML context mentions.
    for component in ordered:
        if component.kind not in {"ApexClass", "Trigger"}:
            continue
        cid = node_id_by_component[component.component_id]
        targets = list(component.references.get("sobjects") or [])
        for obj in re.findall(r"\bFROM\s+([A-Za-z][A-Za-z0-9_]*)", component.raw_text):
            if obj not in targets:
                targets.append(obj)
        for obj in targets:
            if not obj or obj in apex_by_name or obj in _NON_SOBJECT_TYPES or obj in declared_types or obj == component.sobject:
                continue
            _ensure_hub(graph, obj)
            add(cid, _hub(obj), "INFERRED_DML_OR_QUERY", INFERRED,
                f"Apex SOQL/DML context references {obj}; no explicit XML link")

    # Save-order interaction edges between same-SObject stepped components.
    stepped: dict[str, list[ParsedComponent]] = {}
    for component in ordered:
        if component.sobject and component.save_order_steps:
            stepped.setdefault(component.sobject, []).append(component)
    for sobject, group in stepped.items():
        for first, second in combinations(sorted(group, key=lambda c: c.component_id), 2):
            if list(first.save_order_steps) == list(second.save_order_steps):
                continue
            earlier, later = sorted(
                (first, second),
                key=lambda c: (min(c.save_order_steps), c.component_id),
            )
            shared = sorted(_bare_fields(earlier) & _bare_fields(later))
            if shared:
                confidence = STATIC_VERIFIED
                evidence = (
                    f"shared field {shared[0]} on {sobject} across save steps "
                    f"{earlier.save_order_steps} and {later.save_order_steps}"
                )
            else:
                confidence = INFERRED
                evidence = (
                    f"same-object pipeline coupling on {sobject} across save "
                    f"steps {earlier.save_order_steps} and {later.save_order_steps}"
                )
            add(node_id_by_component[earlier.component_id],
                node_id_by_component[later.component_id],
                "SAVE_ORDER_INTERACTION", confidence, evidence)

    return graph


def _step_key(steps) -> int:
    return min(steps) if steps else _NO_STEP


def extract_sobject_subgraph(
    graph: nx.DiGraph,
    target_sobjects: list[str],
    max_hops: int = 2,
) -> dict:
    """Undirected BFS slice around target SObject hubs.

    Returns ``nodes`` (dicts with ``id`` plus node attrs, sorted by first
    save-order step then id), ``edges`` (source/target/rel/confidence/
    evidence, sorted), and ``execution_timeline`` (stepped component dicts
    with component_id/kind/sobject/save_order_steps/step, ascending step).
    """
    undirected = graph.to_undirected()
    seeds = [_hub(name) for name in target_sobjects if _hub(name) in graph]
    reached: set[str] = set(seeds)
    frontier = set(seeds)
    for _ in range(max(0, max_hops)):
        nxt: set[str] = set()
        for node in frontier:
            nxt.update(undirected.neighbors(node))
        nxt -= reached
        reached |= nxt
        frontier = nxt
        if not frontier:
            break

    nodes = []
    for node_id in reached:
        attrs = dict(graph.nodes[node_id])
        attrs["save_order_steps"] = list(attrs.get("save_order_steps") or [])
        nodes.append({"id": node_id, **attrs})
    nodes.sort(key=lambda n: (_step_key(n.get("save_order_steps")), n["id"]))

    edges = []
    for source, target, data in graph.edges(data=True):
        if source in reached and target in reached:
            edges.append({
                "source": source,
                "target": target,
                "rel": data.get("rel"),
                "confidence": data.get("confidence"),
                "evidence": data.get("evidence"),
            })
    edges.sort(key=lambda e: (e["source"], e["target"], e["rel"] or ""))

    timeline = []
    for node in reached:
        attrs = graph.nodes[node]
        steps = list(attrs.get("save_order_steps") or [])
        if attrs.get("kind") == "SObject" or not steps:
            continue
        timeline.append({
            "component_id": node,
            "kind": attrs.get("kind"),
            "sobject": attrs.get("sobject"),
            "save_order_steps": steps,
            "step": min(steps),
        })
    timeline.sort(key=lambda e: (e["step"], e["component_id"]))
    return {"nodes": nodes, "edges": edges, "execution_timeline": timeline}


def graph_stats(graph: nx.DiGraph) -> dict:
    """Node counts by kind, edge counts by rel, STATIC_VERIFIED vs INFERRED."""
    nodes_by_kind = Counter(
        str(graph.nodes[n].get("kind", "Unknown")) for n in graph.nodes
    )
    edges_by_rel = Counter(
        str(d.get("rel", "Unknown")) for _, _, d in graph.edges(data=True)
    )
    edges_by_confidence = Counter(
        str(d.get("confidence", "Unknown")) for _, _, d in graph.edges(data=True)
    )
    return {
        "node_count": graph.number_of_nodes(),
        "edge_count": graph.number_of_edges(),
        "nodes_by_kind": dict(sorted(nodes_by_kind.items())),
        "edges_by_rel": dict(sorted(edges_by_rel.items())),
        "edges_by_confidence": dict(sorted(edges_by_confidence.items())),
        "static_verified": int(edges_by_confidence.get(STATIC_VERIFIED, 0)),
        "inferred": int(edges_by_confidence.get(INFERRED, 0)),
    }


def _json_clean(value):
    if isinstance(value, dict):
        return {str(k): _json_clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_clean(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def export_graph_json(graph: nx.DiGraph) -> dict:
    """Clean JSON-serializable node-link data for the graph (``links`` key)."""
    data = nx.node_link_data(graph)
    if "links" not in data and "edges" in data:
        data["links"] = data.pop("edges")
    return _json_clean(data)


__all__ = [
    "INFERRED",
    "STATIC_VERIFIED",
    "build_dependency_graph",
    "export_graph_json",
    "extract_sobject_subgraph",
    "graph_stats",
]
