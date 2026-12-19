"""Size-guarded, XXE-safe parser for the five locked SFDX metadata types.

Every file is size-checked before parsing. XML is parsed strictly with
defusedxml (XXE / XML bomb safe); Apex source is read as text and scanned
with deterministic regular expressions. No code is ever executed.
"""

import re
from pathlib import Path

import defusedxml.ElementTree as ET

from .models import ParsedComponent

MAX_FILE_BYTES = 2 * 1024 * 1024

_XML_NOISE = {"locationX", "locationY", "connector"}
_DML_OPS = ("INSERT", "UPDATE", "DELETE", "UPSERT", "MERGE")


def _local(tag: object) -> str:
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1]


def _child(element, name: str):
    for child in element:
        if _local(child.tag) == name:
            return child
    return None


def _child_text(element, name: str) -> str | None:
    if element is None:
        return None
    child = _child(element, name)
    if child is None:
        return None
    text = (child.text or "").strip()
    return text or None


def _children(element, name: str) -> list:
    return [child for child in element if _local(child.tag) == name]


def _uniq(values) -> list[str]:
    out: list[str] = []
    for value in values:
        if value and value not in out:
            out.append(value)
    return out


def _rel_path(path: Path, root: Path) -> str:
    try:
        return str(path.resolve().relative_to(Path.cwd().resolve()))
    except ValueError:
        pass
    try:
        return str(path.relative_to(root))
    except ValueError:
        return path.name


def _object_from_path(path: Path) -> str | None:
    parts = path.parts
    if "objects" in parts:
        idx = parts.index("objects")
        if idx + 1 < len(parts):
            return parts[idx + 1]
    return None


def _xml_summary(root) -> str:
    """Logic-preserving text form with layout/UI noise stripped."""
    lines: list[str] = []

    def walk(element, path: str) -> None:
        name = _local(element.tag)
        if name in _XML_NOISE:
            return
        current = f"{path}.{name}" if path else name
        text = (element.text or "").strip()
        if text:
            lines.append(f"{current}={text}")
        for child in element:
            walk(child, current)

    walk(root, "")
    return "\n".join(lines)


def _classify(path: Path) -> str | None:
    name = path.name
    if name.endswith(".field-meta.xml"):
        return "field"
    if name.endswith(".validationRule-meta.xml"):
        return "validation"
    if name.endswith(".workflow-meta.xml"):
        return "workflow"
    if name.endswith(".flow-meta.xml"):
        return "flow"
    if name.endswith(".trigger"):
        return "trigger"
    if name.endswith(".cls"):
        return "class"
    return None


def _stem(path: Path, suffix: str) -> str:
    return path.name[: -len(suffix)] if path.name.endswith(suffix) else path.stem


def _fallback_component(path: Path, rel: str, category: str, status) -> ParsedComponent:
    sobject = _object_from_path(path)
    if category == "field":
        field_name = _stem(path, ".field-meta.xml")
        cid = f"Field:{sobject}.{field_name}" if sobject else f"Field:{field_name}"
        return ParsedComponent(
            component_id=cid, kind="ObjectField", sobject=sobject,
            file_path=rel, parse_status=status,
        )
    if category == "validation":
        rule = _stem(path, ".validationRule-meta.xml")
        cid = f"ValidationRule:{sobject}.{rule}" if sobject else f"ValidationRule:{rule}"
        return ParsedComponent(
            component_id=cid, kind="ValidationRule", sobject=sobject,
            file_path=rel, save_order_steps=[5], parse_status=status,
        )
    if category == "flow":
        name = _stem(path, ".flow-meta.xml")
        return ParsedComponent(
            component_id=f"Flow:{name}", kind="Flow", file_path=rel,
            parse_status=status,
        )
    if category == "workflow":
        return ParsedComponent(
            component_id=f"WorkflowRule:{sobject or _stem(path, '.workflow-meta.xml')}",
            kind="WorkflowRule", sobject=sobject, file_path=rel,
            save_order_steps=[10], parse_status=status,
        )
    if category == "trigger":
        return ParsedComponent(
            component_id=f"Trigger:{path.stem}", kind="Trigger", sobject=sobject,
            file_path=rel, parse_status=status,
        )
    return ParsedComponent(
        component_id=f"Apex:{path.stem}", kind="ApexClass", sobject=sobject,
        file_path=rel, parse_status=status,
    )


def _parse_field(path: Path, rel: str, raw_text: str) -> ParsedComponent:
    root = ET.parse(path).getroot()
    full_name = _child_text(root, "fullName") or _stem(path, ".field-meta.xml")
    sobject = _object_from_path(path)
    field_type = _child_text(root, "type") or ""
    cid = f"Field:{sobject}.{full_name}" if sobject else f"Field:{full_name}"
    references: dict[str, list[str]] = {}
    if field_type == "Summary":
        summarized = _child_text(root, "summarizedField")
        operation = _child_text(root, "summaryOperation")
        foreign_key = _child_text(root, "summaryForeignKey")
        references["fields"] = [summarized] if summarized else []
        if summarized and "." in summarized:
            references["sobjects"] = [summarized.split(".", 1)[0]]
        if operation:
            references["summary_operations"] = [operation]
        if foreign_key:
            references["summary_foreign_keys"] = [foreign_key]
        return ParsedComponent(
            component_id=cid, kind="RollUpSummary", sobject=sobject,
            file_path=rel, save_order_steps=[16], raw_text=raw_text,
            normalized_summary=_xml_summary(root), references=references,
        )
    references["fields"] = [full_name]
    targets = [sobject] if sobject else []
    formula = _child_text(root, "formula")
    if formula:
        references["formulas"] = [formula]
    reference_to = _child_text(root, "referenceTo")
    if reference_to:
        references["lookups"] = [reference_to]
        targets.append(reference_to)
    if targets:
        references["sobjects"] = _uniq(targets)
    return ParsedComponent(
        component_id=cid, kind="ObjectField", sobject=sobject, file_path=rel,
        raw_text=raw_text, normalized_summary=_xml_summary(root),
        references=references,
    )


def _parse_validation(path: Path, rel: str, raw_text: str) -> ParsedComponent:
    root = ET.parse(path).getroot()
    full_name = (
        _child_text(root, "fullName")
        or _stem(path, ".validationRule-meta.xml")
    )
    sobject = _object_from_path(path)
    formula = _child_text(root, "errorConditionFormula") or ""
    display_field = _child_text(root, "errorDisplayField")
    active = _child_text(root, "active")
    custom_fields = set(re.findall(r"\b[A-Za-z_][A-Za-z0-9_]*__c\b", formula))
    if display_field:
        custom_fields.add(display_field)
    if "StageName" in formula:
        custom_fields.add("StageName")
    ordered = _uniq(
        ([display_field] if display_field else []) + sorted(custom_fields)
    )
    references: dict[str, list[str]] = {"fields": ordered}
    if formula:
        references["formulas"] = [formula]
    if active:
        references["active"] = [active]
    if sobject:
        references["sobjects"] = [sobject]
    cid = (
        f"ValidationRule:{sobject}.{full_name}"
        if sobject
        else f"ValidationRule:{full_name}"
    )
    return ParsedComponent(
        component_id=cid, kind="ValidationRule", sobject=sobject,
        file_path=rel, save_order_steps=[5], raw_text=raw_text,
        normalized_summary=_xml_summary(root), references=references,
    )


def _flow_node_objects(root, node_name: str) -> list[str]:
    objects: list[str] = []
    for node in _children(root, node_name):
        obj = _child_text(node, "object")
        if obj:
            objects.append(obj)
    return objects


def _parse_flow(path: Path, rel: str, raw_text: str) -> ParsedComponent:
    root = ET.parse(path).getroot()
    name = _stem(path, ".flow-meta.xml")
    start = _child(root, "start")
    flow_object = _child_text(start, "object") if start is not None else None
    record_trigger = (
        _child_text(start, "recordTriggerType") if start is not None else None
    )
    trigger_type = _child_text(start, "triggerType") if start is not None else None
    if trigger_type == "RecordBeforeSave":
        steps = [3]
    elif trigger_type == "RecordAfterSave":
        steps = [14]
    else:
        steps = []
    lookup_objects = _flow_node_objects(root, "recordLookups")
    update_objects = _flow_node_objects(root, "recordUpdates")
    create_objects = _flow_node_objects(root, "recordCreates")
    delete_objects = _flow_node_objects(root, "recordDeletes")
    loop_objects = _flow_node_objects(root, "loops")
    loop_names = [
        text
        for node in _children(root, "loops")
        if (text := _child_text(node, "name"))
    ]
    references: dict[str, list[str]] = {}
    apex_calls: list[str] = []
    for node in _children(root, "actionCalls"):
        action = _child_text(node, "actionName")
        if action:
            apex_calls.append(action)
    if apex_calls:
        references["apex_calls"] = _uniq(apex_calls)
    references["sobjects"] = _uniq(
        [flow_object, *lookup_objects, *update_objects, *create_objects,
         *delete_objects, *loop_objects]
    )
    field_refs = re.findall(r"\$Record\.([A-Za-z][A-Za-z0-9_]*)", raw_text)
    for node_name in ("recordLookups", "recordUpdates", "recordCreates",
                      "recordDeletes"):
        for node in _children(root, node_name):
            for element in node.iter():
                if _local(element.tag) == "field":
                    text = (element.text or "").strip()
                    if text:
                        field_refs.append(text)
    references["fields"] = _uniq(field_refs)
    dml_ops: list[str] = []
    if create_objects:
        dml_ops.append("CREATE")
    if update_objects:
        dml_ops.append("UPDATE")
    if delete_objects:
        dml_ops.append("DELETE")
    if dml_ops:
        references["dml_ops"] = dml_ops
    if lookup_objects:
        references["soql_ops"] = [
            f"recordLookup:{obj}" for obj in _uniq(lookup_objects)
        ]
    if loop_names:
        references["loops"] = loop_names
    process_type = _child_text(root, "processType")
    if process_type:
        references["process_types"] = [process_type]
    if record_trigger:
        references["record_trigger_types"] = [record_trigger]
    if trigger_type:
        references["trigger_types"] = [trigger_type]
    return ParsedComponent(
        component_id=f"Flow:{name}", kind="Flow", sobject=flow_object,
        file_path=rel, save_order_steps=steps, raw_text=raw_text,
        normalized_summary=_xml_summary(root), references=references,
    )


def _parse_workflow(path: Path, rel: str, raw_text: str) -> ParsedComponent:
    root = ET.parse(path).getroot()
    sobject = _stem(path, ".workflow-meta.xml")
    rules = _children(root, "rules")
    rule_names: list[str] = []
    active_rules: list[str] = []
    for rule in rules:
        name = _child_text(rule, "fullName")
        if name:
            rule_names.append(name)
            if (_child_text(rule, "active") or "").lower() == "true":
                active_rules.append(name)
    updates = _children(root, "fieldUpdates")
    update_names: list[str] = []
    update_fields: list[str] = []
    reevaluate_values: list[str] = []
    for update in updates:
        name = _child_text(update, "fullName")
        if name:
            update_names.append(name)
        field = _child_text(update, "field")
        if field:
            update_fields.append(field)
        reevaluate = _child_text(update, "reevaluateOnChange")
        if reevaluate:
            reevaluate_values.append(reevaluate)
    references: dict[str, list[str]] = {"sobjects": [sobject]}
    if rule_names:
        references["rules"] = rule_names
    if active_rules:
        references["active_rules"] = active_rules
    if update_names:
        references["field_updates"] = update_names
    if update_fields:
        references["fields"] = _uniq(update_fields)
    if reevaluate_values:
        references["reevaluate_on_change"] = reevaluate_values
    primary_rule = rule_names[0] if rule_names else sobject
    return ParsedComponent(
        component_id=f"WorkflowRule:{sobject}.{primary_rule}",
        kind="WorkflowRule", sobject=sobject, file_path=rel,
        save_order_steps=[10], raw_text=raw_text,
        normalized_summary=_xml_summary(root), references=references,
    )


def _dml_ops(raw_text: str) -> list[str]:
    return [
        op for op in _DML_OPS if re.search(rf"\b{op}\b", raw_text)
    ]


def _qualified_calls(raw_text: str) -> list[tuple[str, str]]:
    calls = re.findall(r"\b([A-Z][A-Za-z0-9_]*)\.(\w+)\s*\(", raw_text)
    return [
        (cls, meth) for cls, meth in calls
        if cls not in {"System", "Trigger", "List", "Map", "Set", "String"}
    ]


def _parse_trigger(
    path: Path, rel: str, raw_text: str
) -> ParsedComponent:
    match = re.search(
        r"trigger\s+(\w+)\s+on\s+(\w+)\s*\(([^)]*)\)",
        raw_text,
        re.IGNORECASE | re.DOTALL,
    )
    name = match.group(1) if match else path.stem
    sobject = match.group(2) if match else None
    events_text = match.group(3) if match else ""
    events = [e.strip() for e in events_text.split(",") if e.strip()]
    lowered = events_text.lower()
    steps: list[int] = []
    if "before" in lowered:
        steps.append(4)
    if "after" in lowered:
        steps.append(8)
    calls = _qualified_calls(raw_text)
    from_objects = re.findall(r"\bFROM\s+([A-Za-z][A-Za-z0-9_]*)", raw_text)
    references: dict[str, list[str]] = {}
    if calls:
        references["apex_calls"] = _uniq([f"{c}.{m}" for c, m in calls])
        references["classes"] = _uniq([c for c, _ in calls])
    references["sobjects"] = _uniq([sobject, *from_objects])
    references["fields"] = _uniq(re.findall(r"\.(\w+__c)\b", raw_text))
    dml_ops = _dml_ops(raw_text)
    if dml_ops:
        references["dml_ops"] = dml_ops
    if from_objects:
        references["soql_ops"] = _uniq(from_objects)
    if events:
        references["events"] = events
    if re.search(r"\bstatic\s+Boolean\b", raw_text):
        references["recursion_guard"] = ["static Boolean"]
    return ParsedComponent(
        component_id=f"Trigger:{name}", kind="Trigger", sobject=sobject,
        file_path=rel, save_order_steps=steps, raw_text=raw_text,
        normalized_summary=raw_text.strip(), references=references,
    )


def _parse_class(path: Path, rel: str, raw_text: str) -> ParsedComponent:
    match = re.search(r"\bclass\s+(\w+)", raw_text)
    name = match.group(1) if match else path.stem
    sharing_match = re.search(
        r"\b(with|without|inherited)\s+sharing\b", raw_text, re.IGNORECASE
    )
    calls = _qualified_calls(raw_text)
    from_objects = re.findall(r"\bFROM\s+([A-Za-z][A-Za-z0-9_]*)", raw_text)
    typed_objects = re.findall(
        r"\b(?:List|Set)\s*<\s*([A-Z][A-Za-z0-9_]*)", raw_text
    ) + re.findall(r"\bMap\s*<\s*Id\s*,\s*([A-Z][A-Za-z0-9_]*)", raw_text)
    references: dict[str, list[str]] = {}
    if calls:
        references["apex_calls"] = _uniq([f"{c}.{m}" for c, m in calls])
    class_refs = [c for c, _ in calls]
    class_refs += re.findall(r"\bnew\s+([A-Z][A-Za-z0-9_]*)\s*\(", raw_text)
    class_refs += re.findall(r"Type\.forName\s*\(\s*['\"]([^'\"]+)['\"]", raw_text)
    if class_refs:
        references["classes"] = _uniq(class_refs)
    references["sobjects"] = _uniq([*from_objects, *typed_objects])
    references["fields"] = _uniq(re.findall(r"\.(\w+__c)\b", raw_text))
    dml_ops = _dml_ops(raw_text)
    if dml_ops:
        references["dml_ops"] = dml_ops
    soql_ops: list[str] = []
    for query in re.findall(r"\[\s*(SELECT\b.*?)\]", raw_text, re.DOTALL):
        soql_ops.append(" ".join(query.split()))
    for arg in re.findall(r"Database\.query\s*\(([^)]*)\)", raw_text):
        soql_ops.append(f"Database.query({arg.strip()})")
    if soql_ops:
        references["soql_ops"] = soql_ops
    loops: list[str] = []
    if re.search(r"\bfor\s*\(", raw_text):
        loops.append("for")
    if re.search(r"\bwhile\s*\(", raw_text):
        loops.append("while")
    if loops:
        references["loops"] = loops
    if sharing_match:
        references["sharing"] = [sharing_match.group(1).lower()]
    security: list[str] = []
    if "WITH USER_MODE" in raw_text:
        security.append("WITH USER_MODE")
    if "WITH SECURITY_ENFORCED" in raw_text:
        security.append("WITH SECURITY_ENFORCED")
    if security:
        references["security"] = security
    if "Database.query" in raw_text:
        references["dynamic_soql"] = ["Database.query"]
    reflection = re.findall(
        r"Type\.forName\s*\(\s*['\"]([^'\"]+)['\"]", raw_text
    )
    if reflection:
        references["reflection"] = reflection
    if re.search(r"\bstatic\s+Boolean\b", raw_text):
        references["recursion_guard"] = ["static Boolean"]
    return ParsedComponent(
        component_id=f"Apex:{name}", kind="ApexClass", file_path=rel,
        raw_text=raw_text, normalized_summary=raw_text.strip(),
        references=references,
    )


def parse_file(path: Path, root: Path) -> ParsedComponent | None:
    """Parse one classified metadata file, enforcing the size cap first."""
    path = Path(path)
    root = Path(root)
    category = _classify(path)
    if category is None:
        return None
    rel = _rel_path(path, root)
    try:
        size = path.stat().st_size
    except OSError:
        return _fallback_component(path, rel, category, "ERROR")
    if size > MAX_FILE_BYTES:
        return _fallback_component(path, rel, category, "SKIPPED_SIZE")
    try:
        raw_text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return _fallback_component(path, rel, category, "ERROR")
    try:
        if category == "field":
            return _parse_field(path, rel, raw_text)
        if category == "validation":
            return _parse_validation(path, rel, raw_text)
        if category == "flow":
            return _parse_flow(path, rel, raw_text)
        if category == "workflow":
            return _parse_workflow(path, rel, raw_text)
        if category == "trigger":
            return _parse_trigger(path, rel, raw_text)
        return _parse_class(path, rel, raw_text)
    except Exception:
        fallback = _fallback_component(path, rel, category, "ERROR")
        fallback.raw_text = raw_text
        return fallback


def list_objects_and_fields(components: list[ParsedComponent]) -> dict[str, list[str]]:
    """Map every discovered SObject to its sorted field API names.

    Discovery is fully dynamic (no hardcoded object list): declared
    ``Field:<Obj>.<Field>`` components contribute their field, and bare
    field references on any component contribute theirs against the
    referenced object when qualified (``Obj.Field``) or the component's
    own SObject otherwise. Standard and custom (``*__c``) objects are
    handled identically.
    """
    found: dict[str, set[str]] = {}
    for component in components:
        if component.component_id.startswith("Field:"):
            body = component.component_id.split(":", 1)[-1]
            if "." in body:
                sobject, field = body.split(".", 1)
                if sobject and field:
                    found.setdefault(sobject, set()).add(field)
        for ref in component.references.get("fields") or []:
            if "." in ref:
                sobject, field = ref.split(".", 1)
            else:
                sobject, field = component.sobject or "", ref
            field = field.rsplit(".", 1)[-1]
            if sobject and field:
                found.setdefault(sobject, set()).add(field)
    return {obj: sorted(fields) for obj, fields in sorted(found.items())}


def parse_sfdx_directory(root: Path) -> list[ParsedComponent]:
    """Parse every classified metadata file under an SFDX source root."""
    root = Path(root)
    if not root.exists():
        return []
    components: list[ParsedComponent] = []
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        component = parse_file(path, root)
        if component is not None:
            components.append(component)
    return components


__all__ = [
    "MAX_FILE_BYTES",
    "list_objects_and_fields",
    "parse_file",
    "parse_sfdx_directory",
]
