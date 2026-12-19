import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from orgpulse.llm import v2_workflows as wf  # noqa: E402


def _load_offline_suite_module():
    spec = importlib.util.spec_from_file_location(
        "test_v2_gpu_suite_offline",
        REPO_ROOT / "tests" / "test_v2_gpu_suite_offline.py",
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_replay_loader_reads_real_mi300x_outputs_at_zero_cost():
    replay = wf.load_replay_results()
    assert replay["totals"]["calls"] == 14
    assert replay["totals"]["schema_valid_calls"] == 14
    assert replay["totals"]["citations_total"] == 54
    assert replay["totals"]["citations_verified"] == 48
    assert replay["model"] == "orgpulse-coder"
    assert replay["skip_llm"] is False
    use_cases = {c["use_case"] for c in replay["calls"]}
    assert len(use_cases) == 9
    power = wf.load_replay_power()
    assert power["peak_w"] == 538.0
    assert power["samples"] >= 25


def test_custom_nl_question_reaches_prompt():
    org = wf.load_org()
    calls = wf.build_calls(
        org, custom_questions=["What breaks if Tier_Percent__c doubles?"]
    )
    prompt = calls["nl_org_qa"][0]["prompt_text"]
    assert "What breaks if Tier_Percent__c doubles?" in prompt
    assert "How do the Case SLA tier" not in prompt


def test_review_only_notice_defaults_on_recommendation_schemas():
    notice = "Review-only recommendation: never auto-executed or auto-deployed."
    assert wf.RegressionResponse().review_only_notice == notice
    assert wf.RemediationResponse().review_only_notice == notice
    assert wf.CicdResponse(risk_rating="LOW").review_only_notice == notice
    assert wf.MigrationResponse().review_only_notice == notice


def test_live_mocked_run_suite_returns_responses_and_sft():
    offline = _load_offline_suite_module()
    org = wf.load_org()
    completions = offline._FakeStreamingCompletions()
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    use_cases, sft_rows, responses = wf.run_suite(
        org, client=client, model="orgpulse-coder", timeout=30.0
    )
    assert set(use_cases) == set(wf.USE_CASE_SCHEMAS)
    assert all(
        entry["schema_valid"]
        for record in use_cases.values()
        for entry in record["calls"]
    )
    assert sft_rows
    assert all(row["verified"] is True for row in sft_rows)
    regression = responses["regression_test_plan:test_plan"]
    assert regression["review_only_notice"].startswith("Review-only")
    security = responses["security_escalation_audit:cross_layer_security"]
    assert security["findings"]


def test_script_module_reexports_workflow_entrypoints():
    spec = importlib.util.spec_from_file_location(
        "run_v2_gpu_suite", REPO_ROOT / "scripts" / "run_v2_gpu_suite.py"
    )
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    assert script.load_org is wf.load_org
    assert script.verify_citations is wf.verify_citations
    assert callable(script.main)
