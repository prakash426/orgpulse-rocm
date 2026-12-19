"""CI/CD diff risk gate (Milestone 2B).

Maps changed files to parsed components, expands a two-hop undirected
blast radius in the field dependency graph, collects the deterministic
findings inside that radius, reads the affected objects' health scores,
and rates deployment risk deterministically:

- CRITICAL when any CRITICAL-severity finding sits in the blast radius
- HIGH when any HIGH finding is present or the radius holds 8+ components
- MEDIUM when any MEDIUM finding is present or the radius holds 4+ components
- LOW otherwise

The regression checklist is review-only guidance. Nothing here deploys,
executes tests, or mutates the org.
"""

import subprocess
from pathlib import Path
from typing import Literal

import networkx as nx
from pydantic import BaseModel, ConfigDict, Field

from orgpulse.analysis.health_score import compute_org_health
from orgpulse.graph.dependency_graph import _node_id
from orgpulse.parser.models import ParsedComponent, StaticFinding

REVIEW_ONLY_NOTICE = "Review-only recommendation: never auto-executed or auto-deployed."
_SEVERITY_RANK = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "INFO": 4}
_DIFF_TIMEOUT_S = 5


class CicdRiskResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    changed_files: list[str] = Field(default_factory=list)
    affected_sobjects: list[str] = Field(default_factory=list)
    blast_radius_components: list[str] = Field(default_factory=list)
    findings_in_blast_radius: list[str] = Field(default_factory=list)
    health_scores: dict[str, int] = Field(default_factory=dict)
    risk_rating: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"] = "LOW"
    regression_checklist: list[str] = Field(default_factory=list)
    review_only_notice: str = REVIEW_ONLY_NOTICE


def _norm(path: str) -> str:
    return Path(path).as_posix().lstrip("./")


def map_files_to_components(
    changed_files: list[str], components: list[ParsedComponent]
) -> list[ParsedComponent]:
    """Match changed paths to components by path suffix or basename."""
    matched: list[ParsedComponent] = []
    seen: set[str] = set()
    for changed in changed_files:
        norm = _norm(changed)
        base = Path(norm).name
        for component in components:
            comp_path = _norm(component.file_path)
            hit = (
                norm == comp_path
                or norm.endswith("/" + comp_path)
                or comp_path.endswith("/" + norm)
                or (base and Path(comp_path).name == base)
            )
            if hit and component.component_id not in seen:
                seen.add(component.component_id)
                matched.append(component)
    return matched


def diff_name_only(base: str, repo: str = ".") -> list[str]:
    """Changed files between base and HEAD via git; [] when unavailable."""
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo), "diff", "--name-only", f"{base}..HEAD"],
            shell=False,
            capture_output=True,
            text=True,
            timeout=_DIFF_TIMEOUT_S,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return []
    if proc.returncode != 0:
        return []
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def assess_cicd_risk(
    changed_files: list[str],
    components: list[ParsedComponent],
    findings: list[StaticFinding],
    graph: nx.DiGraph,
    max_hops: int = 2,
) -> CicdRiskResult:
    """Rate a change set from its graph blast radius and findings."""
    seeds = map_files_to_components(changed_files, components)
    seed_nodes = {_node_id(c) for c in seeds if _node_id(c) in graph}
    undirected = graph.to_undirected()
    reached: set[str] = set(seed_nodes)
    frontier = set(seed_nodes)
    for _ in range(max(0, max_hops)):
        nxt: set[str] = set()
        for node in frontier:
            nxt.update(undirected.neighbors(node))
        nxt -= reached
        reached |= nxt
        frontier = nxt
        if not frontier:
            break

    blast_components = sorted(
        node
        for node in reached
        if graph.nodes[node].get("kind") not in ("SObject", "ObjectField")
    )
    affected = sorted(
        {
            str(graph.nodes[node]["sobject"])
            for node in reached
            if graph.nodes[node].get("sobject")
        }
    )
    node_by_component = {
        c.component_id: _node_id(c) for c in components
    }
    blast_findings = [
        finding
        for finding in findings
        if node_by_component.get(finding.component_id) in reached
    ]
    severities = {f.severity for f in blast_findings}
    if "CRITICAL" in severities:
        rating: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"] = "CRITICAL"
    elif "HIGH" in severities or len(blast_components) >= 8:
        rating = "HIGH"
    elif "MEDIUM" in severities or len(blast_components) >= 4:
        rating = "MEDIUM"
    else:
        rating = "LOW"

    org_health = compute_org_health(components, findings, graph)
    health_scores = {
        item.sobject: item.score
        for item in org_health.objects
        if item.sobject in affected
    }

    blast_kinds = {
        str(graph.nodes[node].get("kind", "")) for node in blast_components
    }
    checklist: list[str] = []
    for obj in affected:
        checklist.append(
            f"Run save regression tests on {obj} covering its triggers, "
            f"flows, validation rules, and workflows in save order."
        )
    if "ApexClass" in blast_kinds or "Trigger" in blast_kinds:
        checklist.append(
            "Add a bulk test with 200 records hammering the changed "
            "Apex/trigger path (review-only; never auto-executed)."
        )
    if "WorkflowRule" in blast_kinds:
        checklist.append(
            "Check legacy workflow interactions and plan EOL migration "
            "for any workflow in the blast radius."
        )
    checklist.append(
        "Re-run the deterministic OrgPulse scan and compare findings "
        "before and after the change."
    )

    return CicdRiskResult(
        changed_files=list(changed_files),
        affected_sobjects=affected,
        blast_radius_components=blast_components,
        findings_in_blast_radius=sorted(f.finding_id for f in blast_findings),
        health_scores=health_scores,
        risk_rating=rating,
        regression_checklist=checklist,
    )


__all__ = [
    "REVIEW_ONLY_NOTICE",
    "CicdRiskResult",
    "assess_cicd_risk",
    "diff_name_only",
    "map_files_to_components",
]
