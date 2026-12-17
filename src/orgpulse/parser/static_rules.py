"""Clean-room deterministic static rules (DET-001 to DET-005).

Every finding carries an exact_quote taken from a single source line, so
it is always a verbatim substring of the component raw_text. Rules are
pure functions of the parsed components: no execution, no network.
"""

import re

from .models import ParsedComponent, StaticFinding

_SOQL_IN_TEXT = re.compile(r"\[\s*SELECT\b", re.IGNORECASE)
_DML_IN_TEXT = re.compile(r"\b(INSERT|UPDATE|DELETE|UPSERT|MERGE)\b")
_GUARD_IN_TEXT = re.compile(r"\bstatic\s+Boolean\b")


def _line_quote(raw_text: str, pattern: str, flags: int = 0):
    """Return (line_number, stripped_line) for the first matching line."""
    regex = re.compile(pattern, flags)
    for number, line in enumerate(raw_text.splitlines(), start=1):
        if regex.search(line):
            quote = line.strip()
            if quote and quote in raw_text:
                return number, quote
    return None, None


def _has_guard(component: ParsedComponent) -> bool:
    refs = component.references.get("recursion_guard") or []
    return bool(refs) or bool(_GUARD_IN_TEXT.search(component.raw_text))


def _performs_query_or_dml(component: ParsedComponent) -> bool:
    refs = component.references
    if refs.get("soql_ops") or refs.get("dml_ops"):
        return True
    return bool(
        _SOQL_IN_TEXT.search(component.raw_text)
        or _DML_IN_TEXT.search(component.raw_text)
    )


def _matching_brace(raw_text: str, open_index: int) -> int | None:
    depth = 0
    in_line_comment = False
    in_block_comment = False
    in_string = False
    escaped = False
    i = open_index
    while i < len(raw_text):
        char = raw_text[i]
        nxt = raw_text[i + 1] if i + 1 < len(raw_text) else ""
        if in_line_comment:
            if char == "\n":
                in_line_comment = False
        elif in_block_comment:
            if char == "*" and nxt == "/":
                in_block_comment = False
                i += 1
        elif in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == "'":
                in_string = False
        elif char == "/" and nxt == "/":
            in_line_comment = True
            i += 1
        elif char == "/" and nxt == "*":
            in_block_comment = True
            i += 1
        elif char == "'":
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return None


def _loop_bodies(raw_text: str) -> list[tuple[int, int]]:
    """Return (body_start, body_end) spans for braced for/while loops."""
    spans: list[tuple[int, int]] = []
    for match in re.finditer(r"\b(for|while)\s*\(", raw_text):
        paren_open = raw_text.index("(", match.start())
        depth = 0
        paren_close = None
        for i in range(paren_open, len(raw_text)):
            if raw_text[i] == "(":
                depth += 1
            elif raw_text[i] == ")":
                depth -= 1
                if depth == 0:
                    paren_close = i
                    break
        if paren_close is None:
            continue
        brace_open = raw_text.find("{", paren_close)
        semicolon = raw_text.find(";", paren_close)
        if brace_open == -1 or (semicolon != -1 and semicolon < brace_open):
            if semicolon != -1:
                spans.append((paren_close + 1, semicolon))
            continue
        brace_close = _matching_brace(raw_text, brace_open)
        if brace_close is not None:
            spans.append((brace_open + 1, brace_close))
    return spans


def _quote_in_span(raw_text: str, start: int, end: int, pattern: str, flags: int = 0):
    match = re.search(pattern, raw_text[start:end], flags)
    if not match:
        return None, None
    position = start + match.start()
    line_number = raw_text[:position].count("\n") + 1
    lines = raw_text.splitlines()
    if line_number > len(lines):
        return None, None
    quote = lines[line_number - 1].strip()
    if quote and quote in raw_text:
        return line_number, quote
    return None, None


def run_static_rules(components: list[ParsedComponent]) -> list[StaticFinding]:
    """Apply DET-001 to DET-005 over parsed components, deterministically."""
    findings: list[StaticFinding] = []
    counters: dict[tuple[str, str], int] = {}

    def add(component, rule_id, severity, line_number, quote, message):
        if not quote or quote not in component.raw_text:
            return
        key = (rule_id, component.component_id)
        counters[key] = counters.get(key, 0) + 1
        findings.append(
            StaticFinding(
                finding_id=f"{rule_id}:{component.component_id}:{counters[key]}",
                rule_id=rule_id,
                severity=severity,
                component_id=component.component_id,
                file_path=component.file_path,
                line_number=line_number,
                exact_quote=quote,
                message=message,
            )
        )

    classes_by_name = {
        c.component_id.split(":", 1)[-1]: c
        for c in components
        if c.kind == "ApexClass"
    }

    for component in components:
        refs = component.references
        raw = component.raw_text

        # DET-001: SOQL/DML inside a loop (Apex body scan, Flow loop node).
        if component.kind in {"Trigger", "ApexClass"}:
            for start, end in _loop_bodies(raw):
                line_no, quote = _quote_in_span(
                    raw, start, end, r"\[\s*SELECT\b", re.IGNORECASE
                )
                if quote:
                    add(component, "DET-001", "CRITICAL", line_no, quote,
                        "SOQL query inside a loop; bulkify the query outside the loop.")
                    continue
                line_no, quote = _quote_in_span(
                    raw, start, end, r"\b(INSERT|UPDATE|DELETE|UPSERT|MERGE)\b"
                )
                if quote:
                    add(component, "DET-001", "HIGH", line_no, quote,
                        "DML operation inside a loop; bulkify the DML outside the loop.")
        if component.kind == "Flow" and refs.get("loops"):
            if refs.get("dml_ops") or refs.get("soql_ops"):
                line_no, quote = _line_quote(raw, r"<loops>")
                if quote is None:
                    line_no, quote = _line_quote(raw, r"<recordUpdates>|<recordCreates>|<recordLookups>")
                add(component, "DET-001", "HIGH", line_no, quote,
                    "Flow loop references record lookups or DML; check bulkification and fault handling.")

        # DET-002: missing recursion guard on query/DML-performing Apex.
        if component.kind == "ApexClass":
            if _performs_query_or_dml(component) and not _has_guard(component):
                class_name = component.component_id.split(":", 1)[-1]
                line_no, quote = _line_quote(raw, rf"\bclass\s+{re.escape(class_name)}\b")
                add(component, "DET-002", "HIGH", line_no, quote,
                    "Query or DML performing Apex class has no static Boolean recursion guard.")
        if component.kind == "Trigger":
            direct_line, direct_quote = _quote_in_span(
                raw, 0, len(raw), r"\[\s*SELECT\b", re.IGNORECASE
            )
            if direct_quote is None:
                direct_line, direct_quote = _quote_in_span(
                    raw, 0, len(raw), r"\b(INSERT|UPDATE|DELETE|UPSERT|MERGE)\b"
                )
            if direct_quote:
                add(component, "DET-002", "HIGH", direct_line, direct_quote,
                    "Trigger contains direct SOQL or DML; move work to a guarded bulkified handler.")
            else:
                called = refs.get("classes") or []
                unguarded = [
                    name for name in called
                    if name in classes_by_name
                    and _performs_query_or_dml(classes_by_name[name])
                    and not _has_guard(classes_by_name[name])
                ]
                if unguarded:
                    line_no, quote = _line_quote(raw, r"\btrigger\s+\w+\s+on\b")
                    add(component, "DET-002", "HIGH", line_no, quote,
                        "Trigger delegates to a query or DML performing helper with no static Boolean recursion guard: "
                        + ", ".join(sorted(unguarded)) + ".")

        # DET-003: active legacy Workflow Rule (Workflow Rules are EOL).
        if component.kind == "WorkflowRule" and refs.get("active_rules"):
            reevaluate = [
                v.lower() for v in refs.get("reevaluate_on_change") or []
            ]
            if "true" in reevaluate:
                line_no, quote = _line_quote(
                    raw, r"<reevaluateOnChange>true</reevaluateOnChange>"
                )
                add(component, "DET-003", "HIGH", line_no, quote,
                    "Active legacy Workflow Rule with reevaluateOnChange true can refire triggers in the same save (double-fire hazard). Workflow Rules reached end of support on Dec 31, 2025.")
            else:
                line_no, quote = _line_quote(raw, r"<active>true</active>")
                add(component, "DET-003", "MEDIUM", line_no, quote,
                    "Active legacy Workflow Rule; Workflow Rules reached end of support on Dec 31, 2025. Plan migration to Flow or Apex.")

        # DET-004: dynamic SOQL, reflection, missing security enforcement.
        if component.kind in {"Trigger", "ApexClass"}:
            for line_no, line in enumerate(raw.splitlines(), start=1):
                quote = line.strip()
                if not quote or quote not in raw:
                    continue
                if "Database.query" in line:
                    add(component, "DET-004", "MEDIUM", line_no, quote,
                        "Dynamic SOQL via Database.query; dependency impact is an INFERRED boundary and needs runtime review.")
                if "Type.forName" in line:
                    add(component, "DET-004", "MEDIUM", line_no, quote,
                        "Reflection via Type.forName; dependency impact is an INFERRED boundary and needs runtime review.")
            if refs.get("dml_ops") and "WITH USER_MODE" not in raw and not refs.get("sharing"):
                line_no, quote = _line_quote(
                    raw, r"\b(INSERT|UPDATE|DELETE|UPSERT|MERGE)\b"
                )
                add(component, "DET-004", "MEDIUM", line_no, quote,
                    "DML performing Apex without WITH USER_MODE and without an explicit sharing declaration.")

        # DET-005: Flow DML fault handling, validation formula complexity.
        if component.kind == "Flow" and refs.get("dml_ops"):
            if "<faultConnector>" not in raw:
                line_no, quote = _line_quote(
                    raw, r"<recordCreates>|<recordUpdates>|<recordDeletes>"
                )
                add(component, "DET-005", "LOW", line_no, quote,
                    "Flow record DML has no faultConnector; failures in this node are unhandled.")
        if component.kind == "ValidationRule":
            formulas = refs.get("formulas") or []
            if formulas:
                formula = formulas[0]
                operators = len(re.findall(r"\b(AND|OR)\b", formula))
                calls = len(re.findall(r"[A-Z]+\(", formula))
                if len(formula) > 160 or operators >= 3 or calls >= 4:
                    line_no, quote = _line_quote(raw, r"errorConditionFormula")
                    add(component, "DET-005", "LOW", line_no, quote,
                        "Validation Rule formula is complex; consider splitting or documenting the combined conditions.")

    return findings


__all__ = ["run_static_rules"]
