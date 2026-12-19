#!/usr/bin/env python3
"""Pre-commit secret guard for tracked and staged files.

Scans git tracked/staged (plus untracked, non-ignored) text files for
private keys, Salesforce session/token material, and cloud private IPv4
prefixes. Exits 1 on any match, 0 with a checked-file count when clean.
"""
import re
import subprocess
import sys
from pathlib import Path

# Plain literals are split so this file does not flag its own definitions.
PATTERNS = [
    ("private-key", re.compile(r"-----BEGIN (OPENSSH|RSA|EC|DSA|PRIVATE) KEY-----")),
    ("salesforce-session-or-token", re.compile(r"00D[a-zA-Z0-9]{12,15}![a-zA-Z0-9_.]{30,}")),
    ("salesforce-auth-url", re.compile("sfdx" r"AuthUrl")),
    ("salesforce-platform-cli-url", re.compile("force://" r"PlatformCLI::")),
    ("cloud-private-ipv4", re.compile(r"\b(?:129\.212\.|10\.50\.|10\.128\.)\d{1,3}\.\d{1,3}\b")),
    ("hardcoded-home-path", re.compile("/" "Users" "/")),
    ("github-token-classic", re.compile(r"gh" r"p_[A-Za-z0-9]{20,}")),
    ("github-token-fine-grained", re.compile(r"github" r"_pat_[A-Za-z0-9_]{20,}")),
    ("huggingface-token", re.compile(r"\bh" r"f_[A-Za-z0-9]{20,}")),
    ("aws-access-key-id", re.compile(r"\bAK" r"IA[A-Z0-9]{16}\b")),
]
SKIP_SUFFIXES = {".png", ".jpg", ".pyc"}


def candidate_files():
    result = subprocess.run(
        ["git", "ls-files", "-c", "-o", "--exclude-standard"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        print("secret_scan: git ls-files failed", file=sys.stderr)
        print(result.stderr.strip(), file=sys.stderr)
        raise SystemExit(2)
    seen = []
    for line in result.stdout.splitlines():
        path = line.strip()
        if path and path not in seen:
            seen.append(path)
    return seen


def main():
    checked = 0
    findings = []
    for name in candidate_files():
        path = Path(name)
        if path.suffix.lower() in SKIP_SUFFIXES or not path.is_file():
            continue
        checked += 1
        text = path.read_text(encoding="utf-8", errors="ignore")
        for lineno, line in enumerate(text.splitlines(), start=1):
            for label, pattern in PATTERNS:
                if pattern.search(line):
                    findings.append(f"{name}:{lineno}: {label}")
    if findings:
        print("secret_scan: FAILED, matches found:")
        for finding in findings:
            print(f"  {finding}")
        return 1
    print(f"secret_scan: clean, {checked} files checked")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
