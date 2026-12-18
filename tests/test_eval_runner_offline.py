import importlib.util
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from orgpulse.llm import AuditFinding, InferenceMetrics, OrgPulseAuditResponse  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "run_eval", REPO_ROOT / "scripts" / "run_eval.py"
)
run_eval = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(run_eval)


def _fake_audit(packed):
    finding = AuditFinding(
        finding_id="F-FAKE",
        category="GOVERNOR_LIMIT",
        severity="CRITICAL",
        affected_components=["Apex:OpportunityTriggerHandler"],
        dependency_path=[],
        potential_impact="Loop SOQL risk.",
        cited_component_id="Apex:OpportunityTriggerHandler",
        exact_quote="List<Account> relatedAccounts = [",
        explanation="Query inside loop in the handler.",
        suggested_remediation="Bulkify outside the loop.",
        known_limitations="Offline fake response.",
    )
    response = OrgPulseAuditResponse(
        target_sobject=packed.target_sobject, findings=[finding]
    )
    metrics = InferenceMetrics(
        model="fake",
        prompt_tokens=10,
        completion_tokens=5,
        total_tokens=15,
        ttft_s=None,
        total_latency_s=0.01,
        decode_tok_per_s=500.0,
        raw_content="{}",
    )
    return response, metrics


def test_run_evaluation_offline_with_fake_audit():
    result = run_eval.run_evaluation(
        REPO_ROOT / "fixtures" / "synthetic_sfdx", audit_fn=_fake_audit
    )
    assert result["llm_enabled"] is True
    assert [s["scenario_id"] for s in result["scenarios"]] == [
        "S1", "S2", "S3", "S4", "S5",
    ]
    by_id = {s["scenario_id"]: s for s in result["scenarios"]}
    assert by_id["S2"]["modes"]["deterministic"]["findings"]
    assert by_id["S5"]["modes"]["deterministic"]["findings"] == []
    assert by_id["S1"]["modes"]["combined_verified"]["verdict_counts"] == {
        "VERIFIED": 1
    }
    assert by_id["S1"]["modes"]["llm_only"]["metrics"]["total_tokens"] == 15


def test_run_evaluation_skip_llm_deterministic_only():
    result = run_eval.run_evaluation(REPO_ROOT / "fixtures" / "synthetic_sfdx")
    assert result["llm_enabled"] is False
    for scenario in result["scenarios"]:
        assert set(scenario["modes"]) == {"deterministic"}
