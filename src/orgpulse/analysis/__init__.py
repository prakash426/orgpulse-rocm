"""Deterministic analysis layer: health, unused, CPQ, git, CI/CD risk."""

from .cicd_risk import (
    REVIEW_ONLY_NOTICE,
    CicdRiskResult,
    assess_cicd_risk,
    diff_name_only,
)
from .cpq_inspector import CPQ_BOUNDARY_NOTICE, CpqInspection, inspect_cpq_hooks
from .git_history import GitCommit, get_file_history, get_recent_commits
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
    "CPQ_BOUNDARY_NOTICE",
    "REVIEW_ONLY_NOTICE",
    "UNUSED_CAVEAT",
    "UNUSED_STATUS",
    "CicdRiskResult",
    "CpqInspection",
    "GitCommit",
    "HealthDeduction",
    "ObjectHealthScore",
    "OrgHealthScore",
    "UnusedCandidate",
    "assess_cicd_risk",
    "compute_org_health",
    "detect_potentially_unused",
    "diff_name_only",
    "get_file_history",
    "get_recent_commits",
    "inspect_cpq_hooks",
]
