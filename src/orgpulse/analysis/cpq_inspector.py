"""CPQ boundary inspector (Milestone 2B, Gap G11).

Finds custom metadata hooks touching SBQQ__* objects (custom fields,
flows, validations, triggers on SBQQ__Quote__c / SBQQ__QuoteLine__c and
siblings) and ALWAYS attaches the explicit G11 boundary notice:
Salesforce CPQ price, product, and lookup rules live in database
records and managed-package Apex, never in metadata XML, so this
inspector can only ever report the custom hooks visible in source.
"""

from pydantic import BaseModel, ConfigDict, Field

from orgpulse.parser.models import ParsedComponent

CPQ_BOUNDARY_NOTICE = (
    "Custom SBQQ metadata hooks only; CPQ Price/Product/Lookup rules "
    "reside in database records and managed-package Apex not visible "
    "in metadata XML"
)


class CpqComponent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    component_id: str
    kind: str
    sobject: str | None = None


class CpqInspection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    boundary_notice: str = CPQ_BOUNDARY_NOTICE
    objects: list[str] = Field(default_factory=list)
    components: list[CpqComponent] = Field(default_factory=list)


def inspect_cpq_hooks(components: list[ParsedComponent]) -> CpqInspection:
    """List SBQQ__* custom hooks; the G11 notice is always attached."""
    matched: list[CpqComponent] = []
    objects: set[str] = set()
    for component in components:
        sobject = component.sobject or ""
        if not sobject.startswith("SBQQ__") and "SBQQ__" not in component.component_id:
            continue
        if sobject:
            objects.add(sobject)
        elif component.component_id.startswith("Field:"):
            body = component.component_id.split(":", 1)[-1]
            if "." in body:
                objects.add(body.split(".", 1)[0])
        matched.append(
            CpqComponent(
                component_id=component.component_id,
                kind=str(component.kind),
                sobject=sobject or None,
            )
        )
    return CpqInspection(
        objects=sorted(objects),
        components=sorted(matched, key=lambda c: c.component_id),
    )


__all__ = ["CPQ_BOUNDARY_NOTICE", "CpqComponent", "CpqInspection", "inspect_cpq_hooks"]
