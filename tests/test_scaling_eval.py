import importlib.util
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

_spec = importlib.util.spec_from_file_location(
    "run_scaling_eval", REPO_ROOT / "scripts" / "run_scaling_eval.py"
)
scaling = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(scaling)


def test_build_scaling_prompts_reaches_each_target_size():
    pool = [("a", "x" * 20000), ("b", "y" * 200000), ("c", "z" * 300000)]
    records = scaling.build_scaling_prompts(pool)
    assert [r["label"] for r in records] == ["4K", "32K", "64K", "100K"]
    approx = [r["approx_tokens"] for r in records]
    for record in records:
        assert record["approx_tokens"] == record["target_tokens"]
        assert record["exhausted_pool"] is False
        assert record["_prompt_text"]
    assert approx == sorted(approx)


def test_build_scaling_prompts_flags_exhausted_pool():
    records = scaling.build_scaling_prompts([("only", "tiny")], sizes=(100000,))
    assert records[0]["exhausted_pool"] is True
    assert records[0]["approx_tokens"] < 100000


def test_public_record_strips_prompt_text():
    record = {"label": "4K", "_prompt_text": "secret payload", "approx_tokens": 5}
    assert scaling.public_scaling_record(record) == {
        "label": "4K",
        "approx_tokens": 5,
    }


def test_repo_graph_stats_on_synthetic_fixture():
    root = REPO_ROOT / "fixtures" / "synthetic_sfdx"
    parsed = scaling.parse_dataset(root)
    stats = scaling.repo_graph_stats(
        "synthetic", "local/synthetic", root, "exists", parsed
    )
    assert stats["component_count"] == 13
    assert stats["node_count"] == 16
    assert stats["edge_count"] == 36
    assert stats["static_verified"] == 21
    assert stats["inferred"] == 15
    assert stats["static_verified"] + stats["inferred"] == stats["edge_count"]
    assert stats["dynamic_apex_ref_edges"] >= 0


def test_ensure_repo_returns_existing_tmp_checkout(tmp_path):
    existing = tmp_path / "jongpie__NebulaLogger"
    existing.mkdir()
    root, status = scaling.ensure_repo(
        "jongpie/NebulaLogger", "https://example.invalid/x.git", tmp_path
    )
    assert root == existing
    assert status == "exists"
