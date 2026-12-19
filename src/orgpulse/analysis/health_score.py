"""Deterministic per-object and org health scoring (Milestone 2A).

Every SObject starts at 100. Deductions are itemized and fixed:
CRITICAL finding -25, HIGH -15, MEDIUM -8, LOW -3 (INFO 0), each active
EOL WorkflowRule -10 plus an extra -5 when any of its field updates
re-evaluate on change, -5 when the object spans at least four distinct
save-order steps, and -5 when more than 40 percent of the edges touching
the object hub are INFERRED (heuristic) links. Scores clamp to [0, 100];
bands are HEALTHY >= 80, MODERATE 55-79, AT_RISK < 55. Findings on
ownerless components (for example Apex handlers) are attributed by
walking incoming graph edges up to three hops to the owning SObject hub,
so query targets do not deduct the wrong object.
"""

from typing import Literal

import networkx as nx
from pydantic import BaseModel, ConfigDict, Field

from orgpulse.graph.dependency_graph import INFERRED, _node_id
from orgpulse.parser.models import ParsedComponent, StaticFinding

HealthBand = Literal["HEALTHY", "MODERATE", "AT_RISK"]

SEVERITY_POINTS = {"CRITICAL": 25, "HIGH": 15, "MEDIUM": 8, "LOW": 3, "INFO": 0}
EOL_WORKFLOW_POINTS = 10
REEVALUATE_POINTS = 5
SAVE_ORDER_POINTS = 5
INFERRED_SHARE_POINTS = 5
INFERRED_SHARE_THRESHOLD = 0.40


class HealthDeduction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    label: str
    points: int
    source_component: str | None = None
    detail: str = ""


class ObjectHealthScore(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sobject: str
    score: int
    band: HealthBand
    deductions: list[HealthDeduction] = Field(default_factory=list)
    finding_count: int = 0


class OrgHealthScore(BaseModel):
    model_config = ConfigDict(extra="forbid")

    score: int
    band: HealthBand
    objects: list[ObjectHealthScore] = Field(default_factory=list)
    unattributed_findings: int = 0


def _band(score: int) -> HealthBand:
    if score >= 80:
        return "HEALTHY"
    if score >= 55:
        return "MODERATE"
    return "AT_RISK"


def _attribute_sobjects(
    component: ParsedComponent, graph: nx.DiGraph, known: set[str]
) -> list[str]:
    """Owning SObjects via incoming edges only (max 3 hops to a hub)."""
    if component.sobject:
        return [component.sobject] if component.sobject in known else []
    node = _node_id(component)
    if node not in graph:
        return []
    found: set[str] = set()
    frontier = {node}
    seen = {node}
    for _ in range(3):
        nxt: set[str] = set()
        for current in frontier:
            for predecessor in graph.predecessors(current):
                if predecessor in seen:
                    continue
                seen.add(predecessor)
                attrs = graph.nodes[predecessor]
                if attrs.get("kind") == "SObject" and attrs.get("sobject"):
                    found.add(str(attrs["sobject"]))
                else:
                    nxt.add(predecessor)
        frontier = nxt
        if not frontier:
            break
    return sorted(found & known)


def compute_org_health(
    components: list[ParsedComponent],
    findings: list[StaticFinding],
    graph: nx.DiGraph,
) -> OrgHealthScore:
    """Score every discovered SObject and roll an org score (mean)."""
    known = sorted({c.sobject for c in components if c.sobject})
    known_set = set(known)
    by_id = {c.component_id: c for c in components}
    deductions: dict[str, list[HealthDeduction]] = {obj: [] for obj in known}
    finding_counts: dict[str, int] = {obj: 0 for obj in known}
    unattributed = 0

    for finding in findings:
        component = by_id.get(finding.component_id)
        targets = (
            _attribute_sobjects(component, graph, known_set)
            if component is not None
            else []
        )
        if not targets:
            unattributed += 1
            continue
        points = SEVERITY_POINTS.get(finding.severity, 0)
        for obj in targets:
            finding_counts[obj] += 1
            if points:
                deductions[obj].append(
                    HealthDeduction(
                        code=f"finding:{finding.rule_id}",
                        label=f"{finding.rule_id} {finding.severity} finding",
                        points=-points,
                        source_component=finding.component_id,
                        detail=finding.message,
                    )
                )

    for component in components:
        if component.kind != "WorkflowRule" or not component.sobject:
            continue
        obj = component.sobject
        if obj not in deductions:
            continue
        deductions[obj].append(
            HealthDeduction(
                code="eol_workflow_rule",
                label="Active EOL workflow rule",
                points=-EOL_WORKFLOW_POINTS,
                source_component=component.component_id,
                detail="Workflow Rules reached end of support on Dec 31, 2025 but still run.",
            )
        )
        reevaluate = component.references.get("reevaluate_on_change") or []
        if any(str(v).strip().lower() == "true" for v in reevaluate):
            deductions[obj].append(
                HealthDeduction(
                    code="workflow_reevaluate_on_change",
                    label="Workflow field update re-evaluates on change",
                    points=-REEVALUATE_POINTS,
                    source_component=component.component_id,
                    detail="reevaluateOnChange=true can refire after-save automations in the same save.",
                )
            )

    for obj in known:
        steps = sorted(
            {
                step
                for c in components
                if c.sobject == obj
                for step in c.save_order_steps
            }
        )
        if len(steps) >= 4:
            deductions[obj].append(
                HealthDeduction(
                    code="save_order_complexity",
                    label="Automation spans many save-order steps",
                    points=-SAVE_ORDER_POINTS,
                    detail=f"sobject spans steps {steps}",
                )
            )
        hub = f"SObject:{obj}"
        if hub in graph:
            incident = [
                data
                for source, target, data in graph.edges(data=True)
                if source == hub or target == hub
            ]
            total = len(incident)
            inferred = sum(
                1 for d in incident if d.get("confidence") == INFERRED
            )
            if total and inferred / total > INFERRED_SHARE_THRESHOLD:
                deductions[obj].append(
                    HealthDeduction(
                        code="inferred_edge_share",
                        label="High share of inferred graph edges",
                        points=-INFERRED_SHARE_POINTS,
                        detail=f"{inferred} of {total} hub edges are INFERRED",
                    )
                )

    objects: list[ObjectHealthScore] = []
    for obj in known:
        total_deduction = sum(d.points for d in deductions[obj])
        score = max(0, min(100, 100 + total_deduction))
        objects.append(
            ObjectHealthScore(
                sobject=obj,
                score=score,
                band=_band(score),
                deductions=deductions[obj],
                finding_count=finding_counts[obj],
            )
        )
    if objects:
        org_score = round(sum(o.score for o in objects) / len(objects))
    else:
        org_score = 100
    return OrgHealthScore(
        score=org_score,
        band=_band(org_score),
        objects=objects,
        unattributed_findings=unattributed,
    )


__all__ = [
    "HealthBand",
    "HealthDeduction",
    "ObjectHealthScore",
    "OrgHealthScore",
    "compute_org_health",
]
