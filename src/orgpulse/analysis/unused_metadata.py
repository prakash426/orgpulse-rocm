"""Potentially-unused metadata detector (Milestone 2A).

Flags components with zero inbound STATIC_VERIFIED edges in the field
dependency graph, excluding the parent ``SObject -> HAS_FIELD`` hub edge
(declared-on-object is ownership, not usage). This is a static-only
heuristic: dynamic references are invisible to it, so every candidate
carries the fixed POTENTIALLY_UNUSED_STATIC_ONLY status and caveat.
Review-only: nothing is ever deleted or deployed from this detector.
"""

from typing import Literal

import networkx as nx
from pydantic import BaseModel, ConfigDict

from orgpulse.graph.dependency_graph import STATIC_VERIFIED, _node_id
from orgpulse.parser.models import ParsedComponent

UNUSED_STATUS = "POTENTIALLY_UNUSED_STATIC_ONLY"
UNUSED_CAVEAT = (
    "Static SFDX check only: dynamic SOQL, reports, list views, "
    "page layouts, LWCs, or managed packages may reference this item."
)


class UnusedCandidate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    component_id: str
    kind: str
    sobject: str | None = None
    field: str | None = None
    status: Literal["POTENTIALLY_UNUSED_STATIC_ONLY"] = UNUSED_STATUS
    caveat: str = UNUSED_CAVEAT


def detect_potentially_unused(
    components: list[ParsedComponent], field_graph: nx.DiGraph
) -> list[UnusedCandidate]:
    """Components with no inbound static usage edge (HAS_FIELD excluded)."""
    candidates: list[UnusedCandidate] = []
    for component in components:
        node = _node_id(component)
        if node not in field_graph:
            continue
        inbound_static = [
            data
            for _, _, data in field_graph.in_edges(node, data=True)
            if data.get("confidence") == STATIC_VERIFIED
            and data.get("rel") != "HAS_FIELD"
        ]
        if inbound_static:
            continue
        field: str | None = None
        if component.component_id.startswith("Field:"):
            body = component.component_id.split(":", 1)[-1]
            if "." in body:
                field = body.split(".", 1)[-1]
        candidates.append(
            UnusedCandidate(
                component_id=component.component_id,
                kind=str(component.kind),
                sobject=component.sobject,
                field=field,
            )
        )
    return sorted(candidates, key=lambda c: c.component_id)


__all__ = ["UNUSED_CAVEAT", "UNUSED_STATUS", "UnusedCandidate", "detect_potentially_unused"]
