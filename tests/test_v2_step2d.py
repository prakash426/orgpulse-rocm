"""Milestone 2D tests: sf ingest safety, dashboard V2 loader, unified CLI."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from orgpulse.cli import main as cli_main  # noqa: E402
from orgpulse.ingest.sf_cli import (  # noqa: E402
    list_authenticated_orgs,
    login_org,
    retrieve_selected_objects,
    validate_alias,
    validate_instance_url,
    validate_sobjects,
)
from orgpulse.ui.dashboard import (  # noqa: E402
    LIVE_MODEL_OPTIONS,
    available_fields,
    available_objects,
    load_project_v2,
)

V2_ROOT = REPO_ROOT / "fixtures" / "v2_expanded_sfdx" / "main" / "default"
SYNTH_ROOT = REPO_ROOT / "fixtures" / "synthetic_sfdx"
DREAM_ROOT = REPO_ROOT / "fixtures" / "oss_dreamhouse"


class _Proc:
    def __init__(self, returncode=0, stdout=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = ""


# ---------------------------------------------------------------- ingest

def test_alias_and_sobject_validation():
    for bad in ["../escape", "a/b", "", "two words", "-leading"]:
        with pytest.raises(ValueError):
            validate_alias(bad)
    assert validate_alias("my-org_1") == "my-org_1"
    for bad in ["1Lead", "Lead;DROP", "Lead.Score", ""]:
        with pytest.raises(ValueError):
            validate_sobjects([bad])
    assert validate_sobjects(["Lead", "Discount_Tier__c", "SBQQ__Quote__c"]) == [
        "Lead",
        "Discount_Tier__c",
        "SBQQ__Quote__c",
    ]


def test_list_orgs_sanitizes_sensitive_fields():
    payload = {
        "result": {
            "orgs": [
                {
                    "alias": "devhub",
                    "username": "dev@example.com",
                    "isDefault": True,
                    "connectedStatus": "Connected",
                    "orgId": "00DSECRETORGID",
                    "accessToken": "SECRETTOKENVALUE",
                    "instanceUrl": "https://secret-instance.example.com",
                }
            ]
        }
    }

    def runner(cmd, timeout):
        assert cmd == ["sf", "org", "list", "--json"]
        assert timeout == 15
        return _Proc(0, json.dumps(payload))

    result = list_authenticated_orgs(runner=runner)
    assert result["available"] is True
    assert result["orgs"] == [
        {
            "alias": "devhub",
            "username": "dev@example.com",
            "is_default": True,
            "connected_status": "Connected",
        }
    ]
    blob = json.dumps(result)
    assert "00DSECRETORGID" not in blob
    assert "SECRETTOKENVALUE" not in blob
    assert "secret-instance" not in blob


def test_list_orgs_graceful_when_sf_fails_or_missing():
    def boom(cmd, timeout):
        raise FileNotFoundError("sf")

    result = list_authenticated_orgs(runner=boom)
    assert result["available"] is False
    assert result["orgs"] == []

    def failing(cmd, timeout):
        return _Proc(1, "raw sf stderr with secrets SECRETTOKENVALUE")

    result = list_authenticated_orgs(runner=failing)
    assert result["available"] is False
    assert "SECRETTOKENVALUE" not in json.dumps(result)


def test_retrieve_writes_under_local_orgs_and_never_leaks_output(tmp_path):
    captured = {}

    def runner(cmd, timeout):
        captured["cmd"] = cmd
        return _Proc(0, '{"orgId": "00DSECRETORGID"}')

    result = retrieve_selected_objects(
        "devhub", ["Lead", "Discount_Tier__c"], dest_root=tmp_path / "local_orgs", runner=runner
    )
    assert result["retrieved"] is True
    dest = tmp_path / "local_orgs" / "devhub"
    assert result["dest"] == str(dest)
    assert dest.is_dir()
    cmd = captured["cmd"]
    assert cmd[0] == "sf"
    assert "--target-org" in cmd and "devhub" in cmd
    assert "CustomObject:Lead" in cmd
    assert "CustomObject:Discount_Tier__c" in cmd
    assert "00DSECRETORGID" not in json.dumps(result)

    def failing(cmd, timeout):
        return _Proc(2, "SECRETTOKENVALUE in raw output")

    failed = retrieve_selected_objects(
        "devhub", ["Lead"], dest_root=tmp_path / "local_orgs", runner=failing
    )
    assert failed["retrieved"] is False
    assert "SECRETTOKENVALUE" not in json.dumps(failed)


def test_retrieve_rejects_bad_inputs_before_running(tmp_path):
    def runner(cmd, timeout):
        raise AssertionError("runner must not be called for invalid input")

    with pytest.raises(ValueError):
        retrieve_selected_objects("../escape", ["Lead"], dest_root=tmp_path, runner=runner)
    with pytest.raises(ValueError):
        retrieve_selected_objects("ok", ["Bad;Name"], dest_root=tmp_path, runner=runner)
    with pytest.raises(ValueError):
        retrieve_selected_objects("ok", [], dest_root=tmp_path, runner=runner)


def test_login_org_runs_web_login_with_validated_inputs():
    captured = {}

    def runner(cmd, timeout):
        captured["cmd"] = cmd
        captured["timeout"] = timeout
        return _Proc(0, "raw output with SECRETTOKENVALUE and orgId 00DSECRET")

    result = login_org("Pathway", "https://test.salesforce.com", runner=runner)
    assert result["logged_in"] is True
    assert result["alias"] == "Pathway"
    cmd = captured["cmd"]
    assert cmd[:4] == ["sf", "org", "login", "web"]
    assert "--alias" in cmd and "Pathway" in cmd
    assert "--instance-url" in cmd and "https://test.salesforce.com" in cmd
    assert captured["timeout"] == 600
    blob = json.dumps(result)
    assert "SECRETTOKENVALUE" not in blob
    assert "00DSECRET" not in blob


def test_login_org_rejects_bad_alias_and_url_before_running():
    def runner(cmd, timeout):
        raise AssertionError("runner must not be called for invalid input")

    with pytest.raises(ValueError):
        login_org("../escape", "", runner=runner)
    for bad_url in [
        "http://login.salesforce.com",
        "https://evil.example.com",
        "https://login.salesforce.com/path?x=1",
        "https://user:pw@login.salesforce.com",
        "not a url",
    ]:
        with pytest.raises(ValueError):
            validate_instance_url(bad_url)
    assert validate_instance_url("") == "https://login.salesforce.com"
    assert validate_instance_url("https://acme.my.salesforce.com/") == "https://acme.my.salesforce.com"


def test_login_org_graceful_when_sf_fails():
    def failing(cmd, timeout):
        return _Proc(1, "SECRETTOKENVALUE in raw output")

    result = login_org("Pathway", "", runner=failing)
    assert result["logged_in"] is False
    assert "SECRETTOKENVALUE" not in json.dumps(result)


# -------------------------------------------------------------- dashboard

def test_dashboard_v2_loader_zero_exceptions_all_fixtures():
    for root in [SYNTH_ROOT, V2_ROOT, DREAM_ROOT]:
        components, findings, graph, field_graph, security, ui_metadata = load_project_v2(str(root))
        assert components, f"no components parsed under {root}"
        assert graph.number_of_nodes() > 0
        assert field_graph.number_of_nodes() > 0


def test_dynamic_object_and_field_selectors():
    components, findings, graph, field_graph, security, ui_metadata = load_project_v2(str(V2_ROOT))
    objects = available_objects(components, graph)
    for expected in ["Lead", "Case", "Product2", "Discount_Tier__c", "SBQQ__Quote__c"]:
        assert expected in objects
    fields = available_fields(field_graph)
    assert "Field:Discount_Tier__c.Tier_Percent__c" in fields
    assert "Field:Lead.Lead_Score__c" in fields
    # Security + UI preview records load alongside the core parse (2B wiring).
    assert any(r.object_permissions for r in security)
    assert {u.kind for u in ui_metadata} >= {"LWC", "FlexiPage"}


def test_live_model_selector_still_blocks_lora():
    assert LIVE_MODEL_OPTIONS == ["orgpulse-coder"]
    assert "orgpulse-lora" not in LIVE_MODEL_OPTIONS


def test_streamlit_apptest_smoke():
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(REPO_ROOT / "app.py"), default_timeout=180)
    at.run()
    assert not at.exception, f"dashboard raised: {at.exception}"


# ------------------------------------------------------------------- CLI

def test_cli_scan_health_and_field_impact(capsys):
    assert cli_main(["scan", str(V2_ROOT)]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["components"] >= 15
    assert payload["objects_and_fields"]["Discount_Tier__c"] == ["Auto_Apply__c", "Tier_Percent__c"]
    assert payload["graph_stats"]["static_verified"] > 0

    assert cli_main(["health", str(V2_ROOT)]) == 0
    health = json.loads(capsys.readouterr().out)
    assert 0 <= health["score"] <= 100
    assert {o["sobject"] for o in health["objects"]} >= {"Lead", "Case"}

    assert (
        cli_main(
            [
                "field-impact",
                str(V2_ROOT),
                "--field",
                "Field:Discount_Tier__c.Tier_Percent__c",
            ]
        )
        == 0
    )
    impact = json.loads(capsys.readouterr().out)
    assert impact["field_id"] == "Field:Discount_Tier__c.Tier_Percent__c"
    assert "Discount_Tier__c" in impact["impacted_sobjects"]


def test_cli_cicd_check_explicit_files(capsys):
    assert (
        cli_main(
            [
                "cicd-check",
                str(V2_ROOT),
                "--files",
                "classes/LeadTriggerHandler.cls",
            ]
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["risk_rating"] in {"LOW", "MEDIUM", "HIGH", "CRITICAL"}
    assert payload["affected_sobjects"]
    assert payload["review_only_notice"].startswith("Review-only")
