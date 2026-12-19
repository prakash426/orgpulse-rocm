"""Deterministic SFDX metadata parser and static rules (P3-01)."""

from .metadata_parser import (
    MAX_FILE_BYTES,
    list_objects_and_fields,
    parse_file,
    parse_sfdx_directory,
)
from .models import ParsedComponent, StaticFinding
from .security_parser import parse_security_file, parse_security_files
from .static_rules import run_static_rules
from .ui_parser import parse_ui_sources, wire_ui_graph

__all__ = [
    "MAX_FILE_BYTES",
    "list_objects_and_fields",
    "ParsedComponent",
    "StaticFinding",
    "parse_file",
    "parse_sfdx_directory",
    "run_static_rules",
]
