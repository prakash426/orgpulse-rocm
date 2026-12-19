"""Permission set and profile parser (Milestone 2B).

Extracts structured CRUD (allowCreate/Read/Edit/Delete,
modifyAllRecords, viewAllRecords) and field-level security
(readable/editable) grants from ``*.permissionset-meta.xml`` and
``*.profile-meta.xml`` files. XML parsing is defusedxml-only and every
file is capped at 2 MB, matching the core parser rules.

Limitation (G13): this parser records grants exactly as written. It
does not evaluate organization-wide settings, OWD, sharing rules, or
role hierarchy, so effective access can differ from these grants.
"""

from pathlib import Path

from defusedxml import ElementTree as DefusedET
from pydantic import BaseModel, ConfigDict, Field

from orgpulse.parser.metadata_parser import MAX_FILE_BYTES

SECURITY_LIMITATION = (
    "G13: extracts granted CRUD/FLS only; does not evaluate OWD or Sharing Rules."
)


class ObjectPermission(BaseModel):
    model_config = ConfigDict(extra="forbid")

    object: str
    allow_create: bool = False
    allow_read: bool = False
    allow_edit: bool = False
    allow_delete: bool = False
    modify_all_records: bool = False
    view_all_records: bool = False


class FieldPermission(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: str
    readable: bool = False
    editable: bool = False


class SecurityParseResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    component_id: str
    kind: str
    source_path: str
    modify_all_records: bool = False
    view_all_records: bool = False
    object_permissions: list[ObjectPermission] = Field(default_factory=list)
    field_permissions: list[FieldPermission] = Field(default_factory=list)
    limitation: str = SECURITY_LIMITATION


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _text(element, name: str) -> str:
    for child in element:
        if _local(child.tag) == name:
            return (child.text or "").strip()
    return ""


def _bool(element, name: str) -> bool:
    return _text(element, name).lower() == "true"


def parse_security_file(path: Path) -> SecurityParseResult | None:
    """Parse one permission set or profile file; None when unusable."""
    path = Path(path)
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    if len(raw) > MAX_FILE_BYTES:
        return None
    try:
        root = DefusedET.fromstring(raw.decode("utf-8"))
    except Exception:
        return None
    root_name = _local(root.tag)
    kind = "Profile" if "profile" in path.name.lower() else "PermissionSet"
    stem = path.name.split(".")[0]
    result = SecurityParseResult(
        component_id=f"{kind}:{stem}",
        kind=kind,
        source_path=str(path),
        modify_all_records=_bool(root, "modifyAllRecords"),
        view_all_records=_bool(root, "viewAllRecords"),
    )
    for child in root:
        name = _local(child.tag)
        if name == "objectPermissions":
            obj = _text(child, "object")
            if not obj:
                continue
            result.object_permissions.append(
                ObjectPermission(
                    object=obj,
                    allow_create=_bool(child, "allowCreate"),
                    allow_read=_bool(child, "allowRead"),
                    allow_edit=_bool(child, "allowEdit"),
                    allow_delete=_bool(child, "allowDelete"),
                    modify_all_records=_bool(child, "modifyAllRecords"),
                    view_all_records=_bool(child, "viewAllRecords"),
                )
            )
        elif name == "fieldPermissions":
            field = _text(child, "field")
            if not field:
                continue
            result.field_permissions.append(
                FieldPermission(
                    field=field,
                    readable=_bool(child, "readable"),
                    editable=_bool(child, "editable"),
                )
            )
    return result


def parse_security_files(root: Path) -> list[SecurityParseResult]:
    """Parse every permission set and profile under an SFDX root."""
    root = Path(root)
    if not root.exists():
        return []
    paths = sorted(root.rglob("*.permissionset-meta.xml")) + sorted(
        root.rglob("*.profile-meta.xml")
    )
    results: list[SecurityParseResult] = []
    for path in paths:
        parsed = parse_security_file(path)
        if parsed is not None:
            results.append(parsed)
    return results


__all__ = [
    "SECURITY_LIMITATION",
    "FieldPermission",
    "ObjectPermission",
    "SecurityParseResult",
    "parse_security_file",
    "parse_security_files",
]
