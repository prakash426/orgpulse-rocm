"""OrgPulse Streamlit dashboard (P6-01)."""

from .dashboard import (
    PRESETS,
    build_graph_html,
    build_graph_svg,
    build_report_markdown,
    list_targets,
    load_project,
    main,
    project_stats,
    severity_color,
)

__all__ = [
    "PRESETS",
    "build_graph_html",
    "build_graph_svg",
    "build_report_markdown",
    "list_targets",
    "load_project",
    "main",
    "project_stats",
    "severity_color",
]
