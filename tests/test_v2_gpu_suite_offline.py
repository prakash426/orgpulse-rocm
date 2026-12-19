import importlib.util
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace

from defusedxml import ElementTree as DefusedET

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

_spec = importlib.util.spec_from_file_location(
    "run_v2_gpu_suite", REPO_ROOT / "scripts" / "run_v2_gpu_suite.py"
)
suite = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(suite)

FIXTURE_ROOT = REPO_ROOT / "fixtures" / "v2_expanded_sfdx" / "main" / "default"
EXPECTED_USE_CASES = {
    "multi_object_audits",
    "change_impact_simulation",
    "nl_org_qa",
    "auto_technical_docs",
    "regression_test_plan",
    "cicd_pr_diff_risk",
    "legacy_migration_blueprint",
    "apex_remediation_advisor",
    "security_escalation_audit",
}
HANDLER_QUOTE = "public without sharing class LeadTriggerHandler"


def test_all_v2_xml_files_small_and_parse_cleanly():
    xml_files = sorted(FIXTURE_ROOT.rglob("*.xml"))
    assert len(xml_files) >= 18
    for path in xml_files:
        raw = path.read_bytes()
        assert len(raw) <= 2 * 1024 * 1024, path
        DefusedET.fromstring(raw)  # raises unless well-formed and XXE-safe


def test_v2_fixture_loads_all_targets_and_preview_types():
    org = suite.load_org(FIXTURE_ROOT)
    sobjects = {c.sobject for c in org["components"] if c.sobject}
    assert set(suite.TARGET_SOBJECTS) <= sobjects
    handler = org["sources"]["Apex:LeadTriggerHandler"]["text"]
    assert "without sharing" in handler
    assert "for (Lead lead" in handler
    assert org["sources"]["PermissionSet:Sales_Ops_Elevated"]["xml_well_formed"] is True
    assert org["sources"]["FlexiPage:Case_Record_Page"]["xml_well_formed"] is True
    lwc_text = org["sources"]["LWC:discountCalculator"]["text"]
    assert "class DiscountCalculator" in lwc_text
    assert "@salesforce/apex/LeadTriggerHandler.getTierPercent" in lwc_text
    assert "Discount_Tier__c.Tier_Percent__c" in lwc_text
    assert any(
        f.rule_id == "DET-001" and f.component_id == "Apex:LeadTriggerHandler"
        for f in org["findings"]
    )


def test_verify_citations_exact_cross_file_and_unknown():
    org = suite.load_org(FIXTURE_ROOT)
    payload = {
        "items": [
            {
                "source_component": "Apex:LeadTriggerHandler",
                "exact_quote": "without sharing class",
                "explanation": "valid quote in cited source",
            },
            {
                "source_component": "Flow:Lead_Auto_Route",
                "exact_quote": "without sharing class",
                "explanation": "same quote cited against the wrong file",
            },
            {
                "source_component": "Nope:Missing",
                "exact_quote": "0123456789",
                "explanation": "fabricated component",
            },
            {
                "source_component": "Apex:LeadTriggerHandler",
                "exact_quote": "short",
                "explanation": "too short to trust",
            },
        ]
    }
    result = suite.verify_citations(payload, org["sources"])
    counts = result["counts"]
    assert counts["items"] == 4
    assert counts["verified"] == 1
    assert counts["exact"] == 1
    assert counts["not_found"] == 1
    assert counts["unknown_source"] == 1
    assert counts["too_short"] == 1
    assert len(result["verified_items"]) == 1


def test_skip_llm_executes_all_nine_use_cases(tmp_path):
    out = tmp_path / "results.json"
    sft = tmp_path / "sft.jsonl"
    assert suite.main(["--skip-llm", "--out", str(out), "--sft-out", str(sft)]) == 0
    results = json.loads(out.read_text())
    assert set(results["use_cases"]) == EXPECTED_USE_CASES
    for record in results["use_cases"].values():
        assert record["calls"]
        for entry in record["calls"]:
            assert entry["skipped"] is True
            assert entry["approx_tokens"] > 0
            assert entry["error"] is None
    placeholder = json.loads(sft.read_text().splitlines()[0])
    assert placeholder["placeholder"] is True
    assert placeholder["verified_examples"] == 0
    assert placeholder["planned_use_cases"] == 9


def _cited():
    return {
        "source_component": "Apex:LeadTriggerHandler",
        "exact_quote": HANDLER_QUOTE,
        "explanation": "offline fake citation",
    }


def _named_payload(name):
    cited = _cited()
    if name == "AuditResponse":
        return {
            "target_sobject": "Lead",
            "items": [{**cited, "risk": "SOQL in loop", "severity": "HIGH"}],
        }
    if name == "ImpactResponse":
        return {
            "changed_field": "Lead.Lead_Score__c",
            "breakage_step": "beforeInsert handler reads the score",
            "severity": "HIGH",
            "impacted": [cited],
        }
    if name == "QaResponse":
        return {
            "answers": [
                {**cited, "question": f"q{i}", "answer": f"a{i}"} for i in range(3)
            ]
        }
    if name == "DocsResponse":
        return {
            "summaries": [
                {
                    "sobject": "Lead",
                    "entry_points": ["LeadTrigger"],
                    "save_order_flow": ["validation then trigger"],
                    "cross_object_effects": [],
                    "risks": ["SOQL in loop"],
                    "citations": [cited],
                }
            ]
        }
    if name == "RegressionResponse":
        return {
            "scenarios": [
                {**cited, "kind": kind, "title": kind, "steps": ["save a lead"]}
                for kind in ("positive", "negative", "bulk_200")
            ]
        }
    if name == "CicdResponse":
        return {
            "risk_rating": "HIGH",
            "required_checks": ["Run trigger tests"],
            "items": [cited],
        }
    if name == "MigrationResponse":
        return {"steps": [{**cited, "step_number": 1, "action": "Recreate as flow"}]}
    if name == "RemediationResponse":
        return {"recommendations": [{**cited, "change": "Bulkify the query"}]}
    if name == "SecurityResponse":
        return {"findings": [{**cited, "issue": "without sharing", "severity": "HIGH"}]}
    raise AssertionError(f"unexpected schema {name}")


class _FakeStreamingCompletions:
    def __init__(self):
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        name = kwargs["response_format"]["json_schema"]["name"]
        text = json.dumps(_named_payload(name))

        def chunks():
            def delta_chunk(part):
                return SimpleNamespace(
                    choices=[SimpleNamespace(delta=SimpleNamespace(content=part))],
                    usage=None,
                )

            time.sleep(0.01)
            third = max(1, len(text) // 3)
            yield delta_chunk(text[:third])
            yield delta_chunk(text[third : 2 * third])
            yield delta_chunk(text[2 * third :])
            yield SimpleNamespace(
                choices=[],
                usage=SimpleNamespace(
                    prompt_tokens=100, completion_tokens=42, total_tokens=142
                ),
            )

        return chunks()


def test_mocked_client_executes_all_nine_and_verifies_quotes(tmp_path):
    out = tmp_path / "results.json"
    sft = tmp_path / "sft.jsonl"
    completions = _FakeStreamingCompletions()
    client = SimpleNamespace(chat=SimpleNamespace(completions=completions))
    rc = suite.main(["--out", str(out), "--sft-out", str(sft)], client=client)
    assert rc == 0
    results = json.loads(out.read_text())
    assert results["skip_llm"] is False
    assert set(results["use_cases"]) == EXPECTED_USE_CASES
    total_verified = 0
    for record in results["use_cases"].values():
        for entry in record["calls"]:
            assert entry["schema_valid"] is True, entry
            assert entry["error"] is None
            assert entry["metrics"]["ttft_s"] is not None
            assert entry["metrics"]["decode_tok_per_s"] is not None
            assert entry["metrics"]["prompt_tokens"] == 100
            assert entry["citation_counts"]["verified"] >= 1
            total_verified += entry["citation_counts"]["verified"]
    rows = [json.loads(line) for line in sft.read_text().splitlines() if line.strip()]
    assert len(rows) == total_verified
    assert all(row["verified"] is True for row in rows)
    assert len(completions.calls) >= 9
    assert all(call["stream"] is True for call in completions.calls)
