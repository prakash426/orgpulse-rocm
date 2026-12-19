"""Safe git history lookups for metadata files (Milestone 2B).

Every git invocation uses an argument list with shell=False and a
5-second timeout. Missing git, non-repository paths, timeouts, and git
errors all degrade gracefully to empty results instead of raising, so
callers can render history panels only when the data exists.
"""

import subprocess
from pathlib import Path

from pydantic import BaseModel, ConfigDict

GIT_TIMEOUT_S = 5


class GitCommit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hash: str
    date: str
    message: str


def _run_git(args: list[str], cwd: str) -> str | None:
    try:
        proc = subprocess.run(
            ["git", *args],
            shell=False,
            capture_output=True,
            text=True,
            timeout=GIT_TIMEOUT_S,
            cwd=cwd,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout


def _parse_log(output: str) -> list[GitCommit]:
    commits: list[GitCommit] = []
    for line in output.splitlines():
        parts = line.split("|", 2)
        if len(parts) != 3:
            continue
        commits.append(
            GitCommit(hash=parts[0].strip(), date=parts[1].strip(), message=parts[2].strip())
        )
    return commits


def _repo_top(path: Path) -> Path | None:
    out = _run_git(
        ["-C", str(path if path.is_dir() else path.parent), "rev-parse", "--show-toplevel"],
        cwd=str(path.parent if path.is_file() else path),
    )
    if not out:
        return None
    return Path(out.strip().splitlines()[0])


def get_file_history(path, max_count: int = 5) -> list[GitCommit]:
    """Recent commits touching one file; [] outside a repo or no git."""
    target = Path(path)
    if not target.exists():
        return []
    top = _repo_top(target)
    if top is None:
        return []
    try:
        relative = target.resolve().relative_to(top.resolve())
    except ValueError:
        return []
    out = _run_git(
        [
            "-C", str(top),
            "log",
            f"--max-count={max(1, int(max_count))}",
            "--date=short",
            "--format=%H|%ad|%s",
            "--",
            str(relative),
        ],
        cwd=str(top),
    )
    if not out:
        return []
    return _parse_log(out)


def get_recent_commits(root, max_count: int = 5) -> list[GitCommit]:
    """Most recent commits in the repository containing root (or [])."""
    base = Path(root)
    if not base.exists():
        return []
    top = _repo_top(base)
    if top is None:
        return []
    out = _run_git(
        [
            "-C", str(top),
            "log",
            f"--max-count={max(1, int(max_count))}",
            "--date=short",
            "--format=%H|%ad|%s",
        ],
        cwd=str(top),
    )
    if not out:
        return []
    return _parse_log(out)


__all__ = ["GIT_TIMEOUT_S", "GitCommit", "get_file_history", "get_recent_commits"]
