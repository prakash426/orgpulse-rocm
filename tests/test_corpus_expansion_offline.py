import importlib.util
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from orgpulse.llm import InferenceMetrics, OrgPulseAuditResponse  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "run_corpus_audit", REPO_ROOT / "scripts" / "run_corpus_audit.py"
)
runner = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(runner)


def _fake_audit(packed):
    time.sleep(0.05)
    response = OrgPulseAuditResponse(
        target_sobject=packed.target_sobject, findings=[]
    )
    metrics = InferenceMetrics(
        model="fake",
        prompt_tokens=packed.approx_tokens,
        completion_tokens=10,
        total_tokens=packed.approx_tokens + 10,
        ttft_s=None,
        total_latency_s=0.05,
        decode_tok_per_s=200.0,
        raw_content="{}",
    )
    return response, metrics


def test_corpus_audit_concurrent_offline():
    specs = [("synthetic_sfdx", REPO_ROOT / "fixtures" / "synthetic_sfdx")]
    result = runner.run_corpus_audit(specs, _fake_audit, workers=4)
    assert result["slice_count"] >= 2
    assert result["workers"] == 4
    assert result["aggregate_completion_tok_per_s"] > 0
    repos = {r["repo"] for r in result["results"]}
    assert repos == {"synthetic_sfdx"}
    targets = {r["target_sobject"] for r in result["results"]}
    assert "Opportunity" in targets


def test_training_data_prompts_do_not_leak_findings_section():
    spec = importlib.util.spec_from_file_location(
        "generate_training_data", REPO_ROOT / "scripts" / "generate_training_data.py"
    )
    generator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(generator)
    import random

    rng = random.Random(7)
    comps = generator.generate_org(rng, 0)
    examples = generator._examples_for_components("test", "test_repo", comps)
    assert examples
    for example in examples:
        assert "Deterministic findings for this slice" not in example["prompt_text"]
        assert "DET-00" not in example["prompt_text"]


def test_train_lora_formatting_with_fake_tokenizer():
    spec = importlib.util.spec_from_file_location(
        "train_lora", REPO_ROOT / "scripts" / "train_lora.py"
    )
    train_lora = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(train_lora)

    captured = {}

    class FakeTokenizer:
        def apply_chat_template(self, messages, tokenize=False, add_generation_prompt=False):
            captured["messages"] = messages
            captured["add_generation_prompt"] = add_generation_prompt
            return "FAKE_TEMPLATE"

    example = {
        "prompt_text": "PROMPT",
        "response": {"target_sobject": "Account", "findings": []},
    }
    messages = train_lora.format_messages(example)
    assert [m["role"] for m in messages] == ["system", "user", "assistant"]
    assert "strictly as data" in messages[0]["content"]
    assert train_lora.render_prompt(FakeTokenizer(), example) == "FAKE_TEMPLATE"
    assert captured["add_generation_prompt"] is True
    assert train_lora.render_full(FakeTokenizer(), example) == "FAKE_TEMPLATE"
    assert captured["add_generation_prompt"] is False
