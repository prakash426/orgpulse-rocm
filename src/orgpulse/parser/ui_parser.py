"""UI metadata parser: LWC bundles, FlexiPages, and layouts (2B).

Reads JavaScript Lightning Web Components plus FlexiPage and layout
XML under the same safety rules as the core parser (2 MB cap,
defusedxml for XML). ``wire_ui_graph`` turns the extracted references
into typed graph edges: imperative Apex imports and schema imports are
STATIC_VERIFIED (explicit in code), string field references are
INFERRED heuristics, FlexiPage flow bindings are STATIC_VERIFIED, and
layout field references are STATIC_VERIFIED. This is the G9 progression
path: UI pieces become real graph nodes instead of prompt-only text.
"""

import re
from pathlib import Path

from defusedxml import ElementTree as DefusedET
from pydantic import BaseModel, ConfigDict, Field

from orgpulse.parser.metadata_parser import MAX_FILE_BYTES

_APEX_IMPORT_RE = re.compile(r"@salesforce/apex/([A-Za-z][A-Za-z0-9_]*)(?:\.(\w+))?")
_SCHEMA_IMPORT_RE = re.compile(r"@salesforce/schema/([A-Za-z][A-Za-z0-9_]*)\.([A-Za-z][A-Za-z0-9_]*)")
_STRING_FIELD_RE = re.compile(r"""(['"])([A-Z][A-Za-z0-9_]*)\.([A-Za-z][A-Za-z0-9_]*)\1""")


class UiComponent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    component_id: str
    kind: str
    sobject: str | None = None
    file_path: str
    raw_text: str = ""
    references: dict[str, list[str]] = Field(default_factory=dict)


def _read_capped(path: Path) -> str | None:
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    if len(raw) > MAX_FILE_BYTES:
        return None
    return raw.decode("utf-8", errors="replace")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def parse_lwc_bundle(bundle_dir: Path) -> UiComponent | None:
    bundle_dir = Path(bundle_dir)
    js_files = sorted(p for p in bundle_dir.glob("*.js") if p.is_file())
    if not js_files:
        return None
    refs: dict[str, list[str]] = {
        "apex_imports": [],
        "schema_fields": [],
        "string_fields": [],
    }
    raw_parts: list[str] = []
    for js_path in js_files:
        text = _read_capped(js_path)
        if text is None:
            continue
        raw_parts.append(text)
        for cls, _method in _APEX_IMPORT_RE.findall(text):
            if cls not in refs["apex_imports"]:
                refs["apex_imports"].append(cls)
        for obj, field in _SCHEMA_IMPORT_RE.findall(text):
            qualified = f"{obj}.{field}"
            if qualified not in refs["schema_fields"]:
                refs["schema_fields"].append(qualified)
        for _quote, obj, field in _STRING_FIELD_RE.findall(text):
            qualified = f"{obj}.{field}"
            if qualified not in refs["string_fields"]:
                refs["string_fields"].append(qualified)
    if not raw_parts:
        return None
    return UiComponent(
        component_id=f"LWC:{bundle_dir.name}",
        kind="LWC",
        file_path=str(js_files[0]),
        raw_text="\n".join(raw_parts),
        references=refs,
    )


def parse_flexipage(path: Path) -> UiComponent | None:
    path = Path(path)
    text = _read_capped(path)
    if text is None:
        return None
    try:
        root_el = DefusedET.fromstring(text)
    except Exception:
        return None
    component_names: list[str] = []
    properties: dict[str, str] = {}
    for element in root_el.iter():
        name = _local(element.tag)
        if name == "componentName" and element.text:
            value = element.text.strip()
            if value and value not in component_names:
                component_names.append(value)
        if name == "properties":
            prop_name = ""
            prop_value = ""
            for child in element:
                if _local(child.tag) == "name":
                    prop_name = (child.text or "").strip()
                elif _local(child.tag) == "value":
                    prop_value = (child.text or "").strip()
            if prop_name and prop_value:
                properties[prop_name] = prop_value
    flow_refs = [v for k, v in properties.items() if k == "flowApiName"]
    return UiComponent(
        component_id=f"FlexiPage:{path.name.split('.')[0]}",
        kind="FlexiPage",
        file_path=str(path),
        raw_text=text,
        references={
            "component_names": component_names,
            "flow_refs": flow_refs,
            "properties": [f"{k}={v}" for k, v in sorted(properties.items())],
        },
    )


def _layout_sobject(path: Path) -> str | None:
    parts = path.parts
    for idx, part in enumerate(parts[:-1]):
        if part == "objects" and idx + 1 < len(parts):
            return parts[idx + 1]
    stem = path.name.split(".")[0]
    candidate = stem.split("-")[0]
    return candidate or None


def parse_layout(path: Path) -> UiComponent | None:
    path = Path(path)
    text = _read_capped(path)
    if text is None:
        return None
    try:
        root_el = DefusedET.fromstring(text)
    except Exception:
        return None
    fields: list[str] = []
    for element in root_el.iter():
        if _local(element.tag) == "field" and element.text:
            value = element.text.strip()
            if value and value not in fields:
                fields.append(value)
    sobject = _layout_sobject(path)
    stem = path.name.split(".")[0]
    return UiComponent(
        component_id=f"Layout:{stem}",
        kind="Layout",
        sobject=sobject,
        file_path=str(path),
        raw_text=text,
        references={"fields": fields},
    )


def parse_ui_sources(root: Path) -> list[UiComponent]:
    """All LWC bundles, FlexiPages, and layouts under an SFDX root."""
    root = Path(root)
    if not root.exists():
        return []
    found: list[UiComponent] = []
    lwc_root = root / "lwc"
    if lwc_root.is_dir():
        for bundle in sorted(p for p in lwc_root.iterdir() if p.is_dir()):
            parsed = parse_lwc_bundle(bundle)
            if parsed is not None:
                found.append(parsed)
    for path in sorted(root.rglob("*.flexipage-meta.xml")):
        parsed = parse_flexipage(path)
        if parsed is not None:
            found.append(parsed)
    for path in sorted(root.rglob("*.layout-meta.xml")):
        parsed = parse_layout(path)
        if parsed is not None:
            found.append(parsed)
    return sorted(found, key=lambda c: c.component_id)


def wire_ui_graph(graph, root: Path, components) -> list[UiComponent]:
    """Add UI nodes and typed edges into a field dependency graph."""
    from orgpulse.graph.dependency_graph import (
        INFERRED,
        STATIC_VERIFIED,
        _EdgeWriter,
        _ensure_hub,
        _hub,
    )

    add = _EdgeWriter(graph)
    ui_components = parse_ui_sources(Path(root))
    if not ui_components:
        return ui_components

    field_node_by_key: dict[tuple[str, str], str] = {}
    for node, attrs in graph.nodes(data=True):
        if attrs.get("kind") == "ObjectField" and node.startswith("Field:"):
            body = node.split(":", 1)[-1]
            if "." in body:
                obj, bare = body.split(".", 1)
                field_node_by_key[(obj, bare)] = node

    def ensure_field(obj: str, bare: str) -> str:
        key = (obj, bare)
        if key in field_node_by_key:
            return field_node_by_key[key]
        node = f"Field:{obj}.{bare}"
        if node not in graph:
            graph.add_node(
                node, kind="ObjectField", sobject=obj, file_path="",
                save_order_steps=[], finding_count=0, max_severity=None,
            )
        field_node_by_key[key] = node
        _ensure_hub(graph, obj)
        add(_hub(obj), node, "HAS_FIELD", INFERRED,
            f"referenced field {obj}.{bare} without field-meta in slice")
        return node

    for ui in ui_components:
        if ui.component_id not in graph:
            graph.add_node(
                ui.component_id, kind=ui.kind, sobject=ui.sobject,
                file_path=ui.file_path, save_order_steps=[],
                finding_count=0, max_severity=None,
            )
        refs = ui.references
        if ui.kind == "LWC":
            for cls in refs.get("apex_imports") or []:
                target = f"Apex:{cls}"
                if target in graph:
                    add(ui.component_id, target, "CALLS_APEX", STATIC_VERIFIED,
                        f"@salesforce/apex/{cls} import in {Path(ui.file_path).name}")
            for qualified in refs.get("schema_fields") or []:
                obj, bare = qualified.split(".", 1)
                node = ensure_field(obj, bare)
                add(ui.component_id, node, "READS_FIELD", STATIC_VERIFIED,
                    f"@salesforce/schema/{qualified} import")
            for qualified in refs.get("string_fields") or []:
                if qualified in (refs.get("schema_fields") or []):
                    continue
                obj, bare = qualified.split(".", 1)
                node = ensure_field(obj, bare)
                add(ui.component_id, node, "READS_FIELD", INFERRED,
                    f"string field reference {qualified} (heuristic)")
        elif ui.kind == "FlexiPage":
            for flow_name in refs.get("flow_refs") or []:
                target = f"Flow:{flow_name}"
                if target in graph:
                    add(ui.component_id, target, "REFERENCES_FLOW", STATIC_VERIFIED,
                        f"flexipage flowApiName {flow_name}")
            for comp_name in refs.get("component_names") or []:
                target = f"LWC:{comp_name}"
                if target in graph:
                    add(ui.component_id, target, "REFERENCES_COMPONENT", STATIC_VERIFIED,
                        f"flexipage componentName {comp_name}")
        elif ui.kind == "Layout" and ui.sobject:
            for bare in refs.get("fields") or []:
                node = ensure_field(ui.sobject, bare)
                add(ui.component_id, node, "READS_FIELD", STATIC_VERIFIED,
                    f"layout field {bare}")
    return ui_components


__all__ = [
    "UiComponent",
    "parse_flexipage",
    "parse_layout",
    "parse_lwc_bundle",
    "parse_ui_sources",
    "wire_ui_graph",
]
