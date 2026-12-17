"""Pydantic v2 schemas for parsed SFDX components and static findings."""

from typing import Literal

from pydantic import BaseModel, Field as PydanticField

ComponentKind = Literal[
    "ObjectField",
    "RollUpSummary",
    "ValidationRule",
    "Flow",
    "Trigger",
    "ApexClass",
    "WorkflowRule",
]
ParseStatus = Literal["OK", "SKIPPED_SIZE", "ERROR"]
Severity = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"]


class ParsedComponent(BaseModel):
    """One parsed metadata component from an SFDX source tree."""

    component_id: str
    kind: ComponentKind
    sobject: str | None = None
    file_path: str
    save_order_steps: list[int] = PydanticField(default_factory=list)
    raw_text: str = ""
    normalized_summary: str = ""
    references: dict[str, list[str]] = PydanticField(default_factory=dict)
    parse_status: ParseStatus = "OK"


class StaticFinding(BaseModel):
    """One deterministic static rule finding with verbatim evidence."""

    finding_id: str
    rule_id: str
    severity: Severity
    component_id: str
    file_path: str
    line_number: int | None = None
    exact_quote: str
    message: str
    engine: str = "deterministic"
