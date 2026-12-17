"""Four-check deterministic evidence verifier (P4-01 Part A).

Every LLM finding is checked for (1) component existence in the graph or
parsed components, resolving the Field:/RollUpSummary: alias, (2) each
adjacent dependency_path pair against the graph in either direction,
(3) the exact_quote verbatim inside the cited component's own raw_text
only, and (4) a verdict: VERIFIED, PARTIAL_UNSUPPORTED_PATH, or
UNVERIFIED_REJECTED. A quote copied from a different file never passes
check 3, however accurate it looks in isolation.
"""

from typing import Literal

import networkx as nx
from pydantic import BaseModel, ConfigDict, Field

from orgpulse.llm.context_packer import ComponentIndex, alias_ids
from orgpulse.llm.vllm_client import AuditFinding, OrgPulseAuditResponse
from orgpulse.parser.models import ParsedComponent

MIN_QUOTE_CHARS = 8

Verdict = Literal["VERIFIED", "PARTIAL_UNSUPPORTED_PATH", "UNVERIFIED_REJECTED"]
QuoteMatch = Literal["EXACT", "WHITESPACE_NORMALIZED", "NOT_FOUND"]


class VerifiedFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    finding: AuditFinding
    finding_id: str
    verdict: Verdict
    quote_match: QuoteMatch
    cited_component_id: str
    missing_components: list[str] = Field(default_factory=list)
    missing_edges: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)


def _collapse(text: str) -> str:
    return " ".join(text.split())


class _ExistenceIndex:
    def __init__(self, components: list[ParsedComponent], graph: nx.DiGraph) -> None:
        self.graph_nodes = set(graph.nodes)
        self.component_index = ComponentIndex(components)
        self.component_ids = {c.component_id for c in components}
        self.by_id = self.component_index.by_id
        self.by_file = self.component_index.by_file

    def exists(self, component_id: str) -> bool:
        for candidate in alias_ids(component_id):
            if candidate in self.graph_nodes or candidate in self.component_ids:
                return True
            if candidate in self.by_id:
                return True
        return False

    def resolve_component(self, component_id: str) -> ParsedComponent | None:
        for candidate in alias_ids(component_id):
            component = self.by_id.get(candidate)
            if component is not None:
                return component
        if component_id in self.graph_nodes:
            attrs = dict(self.graph.nodes[component_id])
            return self.component_index.resolve(component_id, attrs)
        for candidate in alias_ids(component_id):
            if candidate in self.graph_nodes:
                attrs = dict(self.graph.nodes[candidate])
                resolved = self.component_index.resolve(candidate, attrs)
                if resolved is not None:
                    return resolved
        return None

    def graph_variants(self, component_id: str) -> list[str]:
        return [c for c in alias_ids(component_id) if c in self.graph_nodes]


def _edge_present(index: _ExistenceIndex, graph: nx.DiGraph,
                  source: str, target: str) -> bool:
    for left in index.graph_variants(source):
        for right in index.graph_variants(target):
            if graph.has_edge(left, right) or graph.has_edge(right, left):
                return True
    return False


def _check_quote(quote: str, cited: ParsedComponent | None) -> QuoteMatch:
    if not quote or len(quote) < MIN_QUOTE_CHARS or cited is None:
        return "NOT_FOUND"
    raw_text = cited.raw_text or ""
    if quote in raw_text:
        return "EXACT"
    if _collapse(quote) and _collapse(quote) in _collapse(raw_text):
        return "WHITESPACE_NORMALIZED"
    return "NOT_FOUND"


def verify_finding(
    finding: AuditFinding,
    index: _ExistenceIndex,
    graph: nx.DiGraph,
) -> VerifiedFinding:
    reasons: list[str] = []
    missing_components: list[str] = []
    for component_id in [*finding.affected_components, finding.cited_component_id]:
        if component_id and not index.exists(component_id):
            if component_id not in missing_components:
                missing_components.append(component_id)
    if missing_components:
        reasons.append(
            "missing or fabricated component(s): " + ", ".join(missing_components)
        )

    missing_edges: list[str] = []
    path = finding.dependency_path or []
    for source, target in zip(path, path[1:]):
        if not _edge_present(index, graph, source, target):
            missing_edges.append(f"{source} -> {target}")
    if missing_edges:
        reasons.append("unsupported dependency_path edge(s): " + ", ".join(missing_edges))

    cited = index.resolve_component(finding.cited_component_id)
    quote_match = _check_quote(finding.exact_quote, cited)
    if not finding.exact_quote or len(finding.exact_quote) < MIN_QUOTE_CHARS:
        reasons.append(
            f"exact_quote missing or shorter than {MIN_QUOTE_CHARS} characters"
        )
    elif quote_match == "NOT_FOUND":
        reasons.append(
            f"exact_quote not found verbatim in cited component "
            f"{finding.cited_component_id}"
        )
    else:
        reasons.append(f"exact_quote matched in cited component ({quote_match})")

    if missing_components or quote_match == "NOT_FOUND":
        verdict: Verdict = "UNVERIFIED_REJECTED"
    elif missing_edges:
        verdict = "PARTIAL_UNSUPPORTED_PATH"
    else:
        verdict = "VERIFIED"
    return VerifiedFinding(
        finding=finding,
        finding_id=finding.finding_id,
        verdict=verdict,
        quote_match=quote_match,
        cited_component_id=finding.cited_component_id,
        missing_components=missing_components,
        missing_edges=missing_edges,
        reasons=reasons,
    )


def verify_audit_response(
    response: OrgPulseAuditResponse,
    components: list[ParsedComponent],
    graph: nx.DiGraph,
) -> list[VerifiedFinding]:
    """Verify every finding in an audit response, preserving input order."""
    index = _ExistenceIndex(components, graph)
    return [verify_finding(finding, index, graph) for finding in response.findings]


__all__ = [
    "MIN_QUOTE_CHARS",
    "VerifiedFinding",
    "verify_audit_response",
    "verify_finding",
]
