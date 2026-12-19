import importlib.util
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

_spec = importlib.util.spec_from_file_location(
    "harvest_corpus", REPO_ROOT / "scripts" / "harvest_corpus.py"
)
harvest = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(harvest)


def test_license_gate_allows_permissive_only():
    for allowed in ("MIT", "Apache-2.0", "BSD-3-Clause", "BSD-2-Clause", "CC0-1.0", "Unlicense"):
        assert harvest.license_allowed(allowed)
    for rejected in ("GPL-3.0", "AGPL-3.0", "NOASSERTION", None, "", "LicenseRef-Proprietary"):
        assert not harvest.license_allowed(rejected)


def test_rank_candidates_dedupes_forks_and_sorts_stars():
    repos = [
        {"full_name": "a/low", "stargazers_count": 3, "fork": False},
        {"full_name": "a/high", "stargazers_count": 100, "fork": False},
        {"full_name": "a/high", "stargazers_count": 90, "fork": False},
        {"full_name": "a/fork", "stargazers_count": 999, "fork": True},
        {"full_name": "a/mid", "stargazers_count": 50, "fork": False},
    ]
    ranked = harvest.rank_candidates(repos)
    assert [r["full_name"] for r in ranked] == ["a/high", "a/mid", "a/low"]


def test_count_inventory_categories():
    paths = [
        "force-app/main/default/classes/Foo.cls",
        "force-app/main/default/classes/Foo.cls-meta.xml",
        "force-app/main/default/triggers/Bar.trigger",
        "force-app/main/default/flows/Flow.flow-meta.xml",
        "force-app/main/default/objects/Account/fields/Name.field-meta.xml",
        "force-app/main/default/objects/Account/validationRules/R.validationRule-meta.xml",
        "force-app/main/default/objects/Account/Account.object-meta.xml",
        "force-app/main/default/sharingRules/Account.sharingRules-meta.xml",
        "force-app/main/default/lwc/widget/widget.js",
        "force-app/main/default/aura/widget/widget.cmp",
        "force-app/main/default/pages/Page.page",
        "README.md",
    ]
    counts = harvest.count_inventory(paths)
    assert counts["apex_class"] == 1
    assert counts["trigger"] == 1
    assert counts["flow"] == 1
    assert counts["field"] == 1
    assert counts["validation_rule"] == 1
    assert counts["object_meta"] == 1
    assert counts["sharing_rules"] == 1
    assert counts["lwc_files"] == 1
    assert counts["aura_files"] == 1
    assert counts["visualforce_page"] == 1
    assert counts["parser_files"] == 5


def test_qualify_requires_license_and_parser_files():
    good = {"license": {"spdx_id": "MIT"}}
    assert harvest.qualify(good, {"parser_files": 3}, 3)
    assert not harvest.qualify(good, {"parser_files": 2}, 3)
    gpl = {"license": {"spdx_id": "GPL-3.0"}}
    assert not harvest.qualify(gpl, {"parser_files": 99}, 3)
    assert not harvest.qualify({"license": None}, {"parser_files": 99}, 3)
