"""License-gated GitHub corpus harvester for Salesforce metadata.

Discovery ranks public repos by stars. A repo is cloned only when its
license allows utilization (MIT/Apache/BSD/CC0/Unlicense/ISC, no
copyleft, no unknown) and an API tree inventory shows relevant Salesforce
metadata. Clones are shallow into a /tmp corpus dir, never into this
repo; only the manifest JSON lands in benchmarks/results/.
"""

import argparse
import json
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from orgpulse.graph import build_dependency_graph, graph_stats  # noqa: E402
from orgpulse.parser import parse_sfdx_directory, run_static_rules  # noqa: E402

ALLOWED_LICENSES = {
    "MIT",
    "Apache-2.0",
    "BSD-3-Clause",
    "BSD-2-Clause",
    "CC0-1.0",
    "Unlicense",
    "ISC",
    "0BSD",
}
SEARCH_QUERIES = [
    "topic:salesforce-dx fork:false",
    "topic:sfdx fork:false",
    "topic:salesforce fork:false stars:>=20",
    "language:Apex fork:false stars:>=50",
    "salesforce-dx in:name,description fork:false",
]

PARSER_SUFFIXES = {
    "apex_class": ".cls",
    "trigger": ".trigger",
    "flow": ".flow-meta.xml",
    "validation_rule": ".validationRule-meta.xml",
    "workflow": ".workflow-meta.xml",
    "field": ".field-meta.xml",
}
OTHER_MARKERS = {
    "object_meta": ".object-meta.xml",
    "sharing_rules": ".sharingRules-meta.xml",
    "settings": ".settings-meta.xml",
    "named_credential": ".namedCredential-meta.xml",
    "connected_app": ".connectedApp-meta.xml",
    "visualforce_page": ".page",
    "visualforce_component": ".component",
}


def license_allowed(spdx) -> bool:
    return bool(spdx) and spdx in ALLOWED_LICENSES


def count_inventory(paths: list[str]) -> dict:
    counts = Counter()
    for path in paths:
        lowered = path.lower()
        for category, suffix in {**PARSER_SUFFIXES, **OTHER_MARKERS}.items():
            if lowered.endswith(suffix.lower()):
                counts[category] += 1
                break
        if "/lwc/" in lowered or lowered.startswith("lwc/"):
            counts["lwc_files"] += 1
        if "/aura/" in lowered or lowered.startswith("aura/"):
            counts["aura_files"] += 1
    counts["parser_files"] = sum(counts[c] for c in PARSER_SUFFIXES)
    counts["other_metadata_files"] = sum(counts[c] for c in OTHER_MARKERS)
    return dict(counts)


def rank_candidates(repos: list[dict]) -> list[dict]:
    """Dedupe by full_name, drop forks, sort by stars descending."""
    by_name = {}
    for repo in repos:
        name = repo.get("full_name")
        if not name or repo.get("fork"):
            continue
        existing = by_name.get(name)
        if existing is None or repo.get("stargazers_count", 0) > existing.get("stargazers_count", 0):
            by_name[name] = repo
    return sorted(by_name.values(), key=lambda r: r.get("stargazers_count", 0), reverse=True)


def _gh_api(path: str) -> dict:
    result = subprocess.run(
        ["gh", "api", path],
        capture_output=True, text=True, timeout=60, check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"gh api {path} failed: {result.stderr.strip()[:200]}")
    return json.loads(result.stdout)


def discover(pages_per_query: int = 3, per_page: int = 100) -> list[dict]:
    repos = []
    for query in SEARCH_QUERIES:
        for page in range(1, pages_per_query + 1):
            import urllib.parse

            encoded = urllib.parse.quote(query)
            data = _gh_api(
                f"search/repositories?q={encoded}&sort=stars&order=desc"
                f"&per_page={per_page}&page={page}"
            )
            items = data.get("items") or []
            repos.extend(items)
            if len(items) < per_page:
                break
            time.sleep(2)  # search API unauthenticated-equivalent burst guard
    return rank_candidates(repos)


def inventory(full_name: str) -> dict:
    data = _gh_api(f"repos/{full_name}/git/trees/HEAD?recursive=1")
    paths = [entry.get("path", "") for entry in data.get("tree") or []]
    counts = count_inventory(paths)
    counts["truncated"] = bool(data.get("truncated"))
    counts["tree_files"] = len(paths)
    return counts


def qualify(candidate: dict, inv: dict, min_parser_files: int) -> bool:
    spdx = (candidate.get("license") or {}).get("spdx_id")
    return license_allowed(spdx) and inv.get("parser_files", 0) >= min_parser_files


def build_candidate_rows(ranked, limit, min_parser_files):
    rows = []
    for repo in ranked[:limit]:
        spdx = (repo.get("license") or {}).get("spdx_id")
        row = {
            "repo": repo.get("full_name"),
            "stars": repo.get("stargazers_count", 0),
            "license": spdx,
            "description": repo.get("description"),
            "html_url": repo.get("html_url"),
            "license_allowed": license_allowed(spdx),
        }
        if row["license_allowed"]:
            try:
                inv = inventory(repo["full_name"])
            except Exception as exc:  # noqa: BLE001 - record and continue
                inv = {"error": str(exc)[:160]}
            row["inventory"] = inv
            row["qualified"] = qualify(repo, inv, min_parser_files)
        else:
            row["qualified"] = False
        rows.append(row)
        print(
            f"{row['repo']} stars={row['stars']} license={spdx} "
            f"allowed={row['license_allowed']} qualified={row.get('qualified')} "
            f"parser_files={(inv or {}).get('parser_files') if row['license_allowed'] else 'skip'}",
            flush=True,
        )
    return rows


def clone_repo(row: dict, corpus_dir: Path) -> dict:
    dest = corpus_dir / row["repo"].replace("/", "__")
    if dest.exists():
        return {"clone_status": "exists", "clone_path": str(dest)}
    corpus_dir.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run(
            ["git", "clone", "--depth", "1", "--quiet", row["html_url"], str(dest)],
            capture_output=True, text=True, timeout=180, check=True,
        )
        return {"clone_status": "cloned", "clone_path": str(dest)}
    except Exception as exc:  # noqa: BLE001 - record and continue
        return {"clone_status": f"failed: {str(exc)[:160]}", "clone_path": str(dest)}


def parse_stats(path: Path) -> dict:
    components = parse_sfdx_directory(path)
    findings = run_static_rules(components)
    graph = build_dependency_graph(components, findings)
    return {
        "component_count": len(components),
        "components_by_kind": dict(sorted(Counter(c.kind for c in components).items())),
        "finding_count": len(findings),
        "graph_stats": graph_stats(graph),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Harvest permissive Salesforce corpus")
    parser.add_argument("--discover-limit", type=int, default=60)
    parser.add_argument("--clone-top", type=int, default=0, help="clone top N qualified (0 = discover only)")
    parser.add_argument("--min-parser-files", type=int, default=3)
    parser.add_argument("--corpus-dir", default="/tmp/orgpulse-corpus2")
    parser.add_argument("--output", default=str(REPO_ROOT / "benchmarks" / "results" / "corpus_harvest_manifest.json"))
    parser.add_argument("--candidates-cache", default=str(REPO_ROOT / "benchmarks" / "results" / "harvest_candidates.json"))
    args = parser.parse_args(argv)

    cache = Path(args.candidates_cache)
    if cache.exists():
        cached = json.loads(cache.read_text())
        rows = cached.get("candidates", cached) if isinstance(cached, dict) else cached
        print(f"loaded {len(rows)} cached candidates from {cache}", flush=True)
    else:
        ranked = discover()
        print(f"discovered {len(ranked)} unique non-fork repos", flush=True)
        rows = build_candidate_rows(ranked, args.discover_limit, args.min_parser_files)
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(
            {"generated_at": datetime.now(timezone.utc).isoformat(), "candidates": rows}, indent=2
        ))

    qualified = [r for r in rows if r.get("qualified")]
    qualified.sort(key=lambda r: r.get("stars", 0), reverse=True)
    print(f"qualified={len(qualified)}", flush=True)

    manifest_rows = []
    to_clone = qualified[: args.clone_top] if args.clone_top else []
    for row in to_clone:
        clone_info = clone_repo(row, Path(args.corpus_dir))
        entry = {**row, **clone_info}
        if clone_info["clone_status"] in ("cloned", "exists") and Path(entry["clone_path"]).exists():
            try:
                entry["parse"] = parse_stats(Path(entry["clone_path"]))
            except Exception as exc:  # noqa: BLE001
                entry["parse_error"] = str(exc)[:200]
        manifest_rows.append(entry)
        print(f"MANIFEST {entry['repo']} stars={row['stars']} status={clone_info['clone_status']}", flush=True)

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(
        {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "discover_limit": args.discover_limit,
            "min_parser_files": args.min_parser_files,
            "qualified_count": len(qualified),
            "cloned_count": len(manifest_rows),
            "repos": manifest_rows,
        },
        indent=2,
    ))
    print(f"wrote {output} cloned={len(manifest_rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
