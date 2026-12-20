"""Live Salesforce org retrieve via the sf CLI (Milestone 2D).

Safety contract: every subprocess call uses shell=False with an
argument list and a timeout; org aliases and SObject API names are
validated by regex before use; retrieved files land only under
``local_orgs/<alias>/`` (gitignored); org IDs and tokens from sf output
are never copied into return values, logs, or files. A missing ``sf``
binary degrades to a graceful available=False result everywhere.
"""

import json
import re
import shutil
import subprocess
import urllib.parse
from pathlib import Path

ALIAS_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
SOBJECT_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(__c|__e|__mdt)?$")
LIST_TIMEOUT_S = 15
RETRIEVE_TIMEOUT_S = 300
LOGIN_TIMEOUT_S = 600
DEFAULT_INSTANCE_URL = "https://login.salesforce.com"


def _default_runner(cmd: list[str], timeout: float):
    return subprocess.run(
        cmd, shell=False, capture_output=True, text=True, timeout=timeout
    )


def _sf_available() -> bool:
    return shutil.which("sf") is not None


def validate_alias(alias: str) -> str:
    if not alias or ".." in alias or "/" in alias or "\\" in alias:
        raise ValueError(f"invalid org alias: {alias!r}")
    if not ALIAS_RE.match(alias):
        raise ValueError(f"invalid org alias: {alias!r}")
    return alias


def validate_sobjects(sobjects: list[str]) -> list[str]:
    validated = []
    for name in sobjects:
        if not SOBJECT_RE.match(name or ""):
            raise ValueError(f"invalid SObject API name: {name!r}")
        validated.append(name)
    return validated


def validate_instance_url(instance_url: str) -> str:
    """Salesforce instance URL for web login; https Salesforce hosts only.

    Empty means the default production endpoint. Paths, queries, embedded
    credentials and ports are rejected so a pasted link cannot smuggle
    extra parameters into the sign in command.
    """
    raw = (instance_url or "").strip()
    if not raw:
        return DEFAULT_INSTANCE_URL
    parsed = urllib.parse.urlparse(raw)
    host = (parsed.hostname or "").lower()
    allowed = (
        host in {"login.salesforce.com", "test.salesforce.com"}
        or host.endswith(".my.salesforce.com")
        or host.endswith(".force.com")
    )
    if (
        parsed.scheme != "https"
        or not allowed
        or parsed.username
        or parsed.password
        or parsed.port
        or parsed.query
        or parsed.fragment
        or parsed.path not in ("", "/")
    ):
        raise ValueError(f"invalid Salesforce instance URL: {instance_url!r}")
    return f"https://{host}"


def login_org(
    alias: str,
    instance_url: str = "",
    *,
    timeout: float = LOGIN_TIMEOUT_S,
    runner=None,
) -> dict:
    """Sign in through Salesforce's own web page via the sf CLI.

    The username and password are entered on Salesforce's page, never in
    OrgPulse. The sf CLI keeps the resulting session in its own protected
    store on this computer; OrgPulse stores no password and no token, and
    raw sf output (which can carry org URLs) is never returned. Raises
    ValueError for invalid alias or instance URL before anything runs.
    """
    alias = validate_alias(alias)
    url = validate_instance_url(instance_url)
    result = {
        "logged_in": False,
        "alias": alias,
        "instance_url": url,
        "message": "",
    }
    if runner is None and not _sf_available():
        result["message"] = (
            "Salesforce CLI (sf) not found on PATH. Install sf on this "
            "computer first, then sign in here."
        )
        return result
    cmd = [
        "sf", "org", "login", "web",
        "--alias", alias,
        "--instance-url", url,
    ]
    run = runner or _default_runner
    try:
        proc = run(cmd, timeout)
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        result["message"] = (
            "Sign in did not finish. No browser sign in completed within "
            "10 minutes, or sf could not be run."
        )
        return result
    if proc.returncode != 0:
        result["message"] = (
            "Salesforce sign in failed or was cancelled. Check the org "
            "address and try again."
        )
        return result
    result["logged_in"] = True
    result["message"] = (
        f"Signed in as {alias}. Salesforce saved the session on this "
        "computer through the sf CLI. OrgPulse keeps no password or token. "
        "Copy objects below and the org will appear in Org to check."
    )
    return result


def list_authenticated_orgs(runner=None) -> dict:
    """Org aliases visible to sf, sanitized (never org IDs or tokens)."""
    if runner is None and not _sf_available():
        return {
            "available": False,
            "orgs": [],
            "message": "Salesforce CLI (sf) not found on PATH. Use local project folders, or install sf to connect a live org.",
        }
    run = runner or _default_runner
    try:
        proc = run(["sf", "org", "list", "--json"], LIST_TIMEOUT_S)
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return {
            "available": False,
            "orgs": [],
            "message": "Salesforce CLI (sf) could not be run. Use local project folders.",
        }
    if proc.returncode != 0:
        return {
            "available": False,
            "orgs": [],
            "message": "sf org list failed. Check your sf login, or use local project folders.",
        }
    try:
        payload = json.loads(proc.stdout or "{}")
    except json.JSONDecodeError:
        return {"available": False, "orgs": [], "message": "sf returned unreadable output."}
    result = payload.get("result") if isinstance(payload, dict) else None
    if isinstance(result, dict):
        raw_orgs = result.get("orgs") or []
    elif isinstance(result, list):
        raw_orgs = result
    else:
        raw_orgs = []
    orgs = []
    for entry in raw_orgs:
        if not isinstance(entry, dict):
            continue
        orgs.append(
            {
                "alias": entry.get("alias") or "default",
                "username": entry.get("username", ""),
                "is_default": bool(entry.get("isDefault") or entry.get("is_default")),
                "connected_status": entry.get("connectedStatus", ""),
            }
        )
    return {"available": True, "orgs": orgs, "message": ""}


def _members_for_objects(sobjects: list[str], components) -> list[str]:
    members: list[str] = []
    for obj in sobjects:
        members.append(f"CustomObject:{obj}")
    if components:
        for component in components:
            if component.sobject not in sobjects:
                continue
            cid = component.component_id
            name = cid.split(":", 1)[-1]
            if component.kind == "Flow":
                members.append(f"Flow:{name}")
            elif component.kind == "ApexClass":
                members.append(f"ApexClass:{name}")
            elif component.kind == "Trigger":
                members.append(f"ApexTrigger:{name}")
            elif component.kind == "ValidationRule":
                members.append(f"ValidationRule:{name}")
            elif component.kind == "WorkflowRule":
                members.append(f"Workflow:{component.sobject}")
    # Deduplicate while preserving order.
    seen: set[str] = set()
    unique: list[str] = []
    for member in members:
        if member not in seen:
            seen.add(member)
            unique.append(member)
    return unique


def retrieve_selected_objects(
    alias: str,
    sobjects: list[str],
    dest_root: str | Path = "local_orgs",
    *,
    components=None,
    metadata_members: list[str] | None = None,
    timeout: float = RETRIEVE_TIMEOUT_S,
    runner=None,
) -> dict:
    """Retrieve selected objects into local_orgs/<alias>/ via sf.

    Raises ValueError for invalid alias or SObject names. Returns a
    graceful dict (never raw sf output, which can contain org URLs/IDs)
    when sf is missing or the retrieve command fails.
    """
    alias = validate_alias(alias)
    validated = validate_sobjects(list(sobjects))
    if not validated:
        raise ValueError("at least one SObject API name is required")
    root = Path(dest_root)
    dest = root / alias
    root_resolved = root.resolve()
    dest_resolved = dest.resolve()
    if dest_resolved.parent != root_resolved:
        raise ValueError("destination escapes the local_orgs root")

    members = metadata_members or _members_for_objects(validated, components)
    result = {
        "retrieved": False,
        "alias": alias,
        "dest": str(dest),
        "sobjects": validated,
        "metadata_members": members,
        "message": "",
    }
    if runner is None and not _sf_available():
        result["message"] = (
            "Salesforce CLI (sf) not found on PATH. Nothing was retrieved."
        )
        return result
    dest.mkdir(parents=True, exist_ok=True)
    cmd = [
        "sf", "project", "retrieve", "start",
        "--target-org", alias,
        "--output-dir", str(dest),
    ]
    for member in members:
        cmd += ["--metadata", member]
    run = runner or _default_runner
    try:
        proc = run(cmd, timeout)
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        result["message"] = "sf retrieve could not be run or timed out."
        return result
    if proc.returncode != 0:
        result["message"] = "sf retrieve failed. Check the alias login and object names, then retry."
        return result
    result["retrieved"] = True
    result["message"] = (
        f"Retrieved into {dest} (gitignored). Refresh the page and "
        f"{alias} will appear in Org to check at the top."
    )
    return result


__all__ = [
    "ALIAS_RE",
    "LOGIN_TIMEOUT_S",
    "SOBJECT_RE",
    "list_authenticated_orgs",
    "login_org",
    "retrieve_selected_objects",
    "validate_alias",
    "validate_instance_url",
    "validate_sobjects",
]
