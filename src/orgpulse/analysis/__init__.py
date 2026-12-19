"""Deterministic analysis layer: health scores and unused detection."""

from .health_score import (
    HealthDeduction,
    ObjectHealthScore,
    OrgHealthScore,
    compute_org_health,
)
from .unused_metadata import (
    UNUSED_CAVEAT,
    UNUSED_STATUS,
    UnusedCandidate,
    detect_potentially_unused,
)

__all__ = [
    "UNUSED_CAVEAT",
    "UNUSED_STATUS",
    "HealthDeduction",
    "ObjectHealthScore",
    "OrgHealthScore",
    "UnusedCandidate",
    "compute_org_health",
    "detect_potentially_unused",
]
