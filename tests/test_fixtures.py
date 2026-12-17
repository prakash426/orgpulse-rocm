import json
from pathlib import Path

import defusedxml.ElementTree as ET

REPO_ROOT = Path(__file__).resolve().parents[1]
SYNTHETIC_ROOT = REPO_ROOT / "fixtures" / "synthetic_sfdx"
OSS_ROOT = REPO_ROOT / "fixtures" / "oss_dreamhouse"
MAX_XML_BYTES = 2 * 1024 * 1024


def test_all_fixture_xml_files_parse_and_within_size_limit():
    xml_files = sorted(
        [*SYNTHETIC_ROOT.rglob("*.xml"), *OSS_ROOT.rglob("*.xml")]
    )
    assert xml_files, "no fixture XML files found"
    for path in xml_files:
        assert path.stat().st_size <= MAX_XML_BYTES, (
            f"{path} exceeds the 2 MB limit"
        )
        ET.parse(path)


def test_expected_manifest_components_exist():
    manifest_path = SYNTHETIC_ROOT / "expected_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    scenarios = manifest["scenarios"]
    assert [s["scenario_id"] for s in scenarios] == ["S1", "S2", "S3", "S4", "S5"]
    for scenario in scenarios:
        assert scenario["expected_components"], scenario["scenario_id"]
        for component in scenario["expected_components"]:
            assert (REPO_ROOT / component).is_file(), (
                f"{scenario['scenario_id']} missing component: {component}"
            )
