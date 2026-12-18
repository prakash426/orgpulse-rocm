import importlib.util
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

_spec = importlib.util.spec_from_file_location(
    "score_eval", REPO_ROOT / "scripts" / "score_eval.py"
)
score_eval = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(score_eval)

FIXTURE_ROOT = REPO_ROOT / "fixtures" / "synthetic_sfdx"
RESULTS_DIR = REPO_ROOT / "benchmarks" / "results"
OSS_ROOT = REPO_ROOT / "fixtures" / "oss_dreamhouse"


def test_scorer_parses_p5_eval_cleanly():
    summary = score_eval.build_summary(FIXTURE_ROOT, RESULTS_DIR)
    assert summary["eval_generated_at"]
    assert set(summary["modes"]) == {
        "deterministic",
        "llm_only",
        "combined",
        "combined_verified",
    }
    for mode, block in summary["modes"].items():
        assert set(block["scenarios"]) == {"S1", "S2", "S3", "S4", "S5"}, mode
    combined = summary["modes"]["combined"]["citation"]
    assert combined["VERIFIED"] == combined["total"] == 15
    assert summary["modes"]["llm_only"]["citation"]["total"] == 12
    assert summary["rocm_performance"]["combined"]["calls"] == 5
    assert summary["gpu"]["prefix_cache_hit_rate_max_pct"] == 75.5


def test_scorer_enforces_deterministic_s5_zero_findings():
    summary = score_eval.build_summary(FIXTURE_ROOT, RESULTS_DIR)
    deterministic = summary["modes"]["deterministic"]
    assert deterministic["s5_false_positives"] == 0
    assert deterministic["scenarios"]["S5"]["finding_count"] == 0
    assert summary["modes"]["llm_only"]["s5_false_positives"] == 2
    assert summary["modes"]["combined"]["s5_false_positives"] == 2


def test_scorer_write_outputs_and_dreamhouse_baseline(tmp_path):
    summary = score_eval.build_summary(FIXTURE_ROOT, RESULTS_DIR)
    baseline = score_eval.build_dreamhouse_baseline(OSS_ROOT)
    score_eval.write_outputs(summary, baseline, tmp_path)
    parsed = json.loads((tmp_path / "p5_summary.json").read_text())
    assert parsed["modes"]["deterministic"]["s5_false_positives"] == 0
    scorecard = (tmp_path / "p5_scorecard.md").read_text()
    assert "deterministic | 3/4" in scorecard
    assert "S1 to S4 share target_sobject=Opportunity" in scorecard
    written_baseline = json.loads((tmp_path / "dreamhouse_baseline.json").read_text())
    assert written_baseline["component_count"] == 42
    assert written_baseline["graph_stats"]["static_verified"] == 55
    assert written_baseline["graph_stats"]["inferred"] == 17
    assert written_baseline["graph"]["nodes"]
