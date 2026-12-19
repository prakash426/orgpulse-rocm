"""Milestone 2E tests: packaging, CI, NOTICE, secret scan, 80B scorecard, docs."""

import json
import sys
import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))


def test_pyproject_cross_platform_packaging():
    data = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = data["project"]
    assert project["requires-python"] == ">=3.11"
    deps = " ".join(project["dependencies"])
    for required in ["defusedxml", "networkx", "openai", "pydantic", "streamlit", "pyvis"]:
        assert required in deps
    assert project["scripts"]["orgpulse"] == "orgpulse.cli:main"
    dev = " ".join(project["optional-dependencies"]["dev"])
    assert "pytest" in dev


def test_ci_workflow_python312_pytest_secret_scan():
    ci = (REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "ubuntu-latest" in ci
    assert '"3.12"' in ci
    assert "pip install ." in ci
    assert "pytest -v" in ci
    assert "secret_scan.py" in ci


def test_notice_attributions_and_no_agpl_deps():
    notice = (REPO_ROOT / "NOTICE").read_text(encoding="utf-8")
    assert "Apache-2.0" in notice
    assert "Qwen3-Coder-30B" in notice
    assert "Qwen3-Coder-Next-FP8" in notice
    assert "dreamhouse" in notice.lower()
    assert "NebulaLogger" in notice
    assert "BSD" in notice
    assert "no agpl" in notice.lower()


def test_secret_scan_covers_new_pattern_classes():
    source = (REPO_ROOT / "scripts" / "secret_scan.py").read_text(encoding="utf-8")
    # Literals are split in the scanner itself; assert the split fragments exist.
    assert '"Users"' in source
    assert '"gh"' in source and '"p_[' in source
    assert '"github"' in source and '"_pat_[' in source
    assert 'AK"' in source and "IA[A-Z0-9]" in source
    assert '"f_[' in source


def test_80b_scorecard_outputs_parse_and_s5_deterministic_zero():
    summary = json.loads((REPO_ROOT / "benchmarks" / "results" / "p5_80b_summary.json").read_text())
    assert summary["eval_file"] == "p5_eval_80b.json"
    det = summary["modes"]["deterministic"]
    assert det["s5_false_positives"] == 0
    scorecard = (REPO_ROOT / "benchmarks" / "results" / "p5_80b_scorecard.md").read_text(encoding="utf-8")
    assert "p5_eval_80b.json" in scorecard
    assert "100.0%" in scorecard  # schema-valid row present


def test_readme_and_submission_docs_present():
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "pip install -e ." in readme
    assert "python -m orgpulse" in readme
    assert "538 W" in readme
    assert "88.9 percent" in readme
    assert "16 GB" in readme and "MI300X" in readme
    submission = (REPO_ROOT / "docs" / "AMD_SUBMISSION.md").read_text(encoding="utf-8")
    assert "[INSERT DEMO VIDEO LINK]" in submission
    assert "[INSERT FINAL CONSOLE TOTAL]" in submission
    assert "ai_dev_program@amd.com" in submission
