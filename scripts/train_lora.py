"""LoRA fine-tune Qwen3-Coder on deterministic-teacher audit examples.

Runs on the ROCm training stack (torch, transformers, peft, accelerate)
inside the droplet; heavy imports are lazy so the formatting helpers stay
importable and testable on a Mac without torch. Completion-only loss:
the prompt half of every example is masked with -100.

Example on the droplet:
  python scripts/train_lora.py --data /mnt/scratch/training_data.jsonl \
      --output-dir /mnt/scratch/orgpulse-lora-adapter --epochs 2
"""

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from orgpulse.llm.vllm_client import AUDIT_SYSTEM_INSTRUCTION  # noqa: E402


def format_messages(example: dict) -> list[dict]:
    """Chat messages matching the inference-time audit call exactly."""
    return [
        {"role": "system", "content": AUDIT_SYSTEM_INSTRUCTION},
        {"role": "user", "content": example["prompt_text"]},
        {"role": "assistant", "content": json.dumps(example["response"])},
    ]


def render_prompt(tokenizer, example: dict) -> str:
    """Tokenized prompt prefix (system + user + assistant header)."""
    messages = format_messages(example)[:-1]
    return tokenizer.apply_chat_template(
        messages, tokenize=False, add_generation_prompt=True
    )


def render_full(tokenizer, example: dict) -> str:
    return tokenizer.apply_chat_template(
        format_messages(example), tokenize=False, add_generation_prompt=False
    )


def load_examples(path: Path, max_examples: int | None = None) -> list[dict]:
    examples = [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]
    if max_examples:
        examples = examples[:max_examples]
    return examples


def train(args) -> Path:
    import torch
    from peft import LoraConfig, get_peft_model
    from transformers import (
        AutoModelForCausalLM,
        AutoTokenizer,
        Trainer,
        TrainingArguments,
    )

    examples = load_examples(Path(args.data), args.max_examples)
    tokenizer = AutoTokenizer.from_pretrained(args.base_model)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    def tokenize(example):
        prompt_ids = tokenizer(
            render_prompt(tokenizer, example), add_special_tokens=False
        )["input_ids"]
        full_ids = tokenizer(
            render_full(tokenizer, example), add_special_tokens=False
        )["input_ids"][: args.max_len]
        labels = [-100] * min(len(prompt_ids), len(full_ids)) + full_ids[len(prompt_ids):]
        return {"input_ids": full_ids, "labels": labels[: len(full_ids)]}

    tokenized = [tokenize(e) for e in examples]
    model = AutoModelForCausalLM.from_pretrained(
        args.base_model,
        torch_dtype=torch.bfloat16,
        attn_implementation="sdpa",
    )
    model.config.use_cache = False
    model.gradient_checkpointing_enable()
    lora_config = LoraConfig(
        r=args.lora_r,
        lora_alpha=args.lora_r * 2,
        lora_dropout=0.0,  # MoE ParamWrapper experts reject dropout != 0
        bias="none",
        task_type="CAUSAL_LM",
        target_modules=[
            "q_proj", "k_proj", "v_proj", "o_proj",
            "gate_proj", "up_proj", "down_proj",
        ],
    )
    model = get_peft_model(model, lora_config)
    model.print_trainable_parameters()

    def collate(batch):
        max_len = max(len(item["input_ids"]) for item in batch)
        input_ids, labels, attention = [], [], []
        for item in batch:
            pad = max_len - len(item["input_ids"])
            input_ids.append(item["input_ids"] + [tokenizer.pad_token_id] * pad)
            labels.append(item["labels"] + [-100] * pad)
            attention.append([1] * len(item["input_ids"]) + [0] * pad)
        return {
            "input_ids": torch.tensor(input_ids),
            "labels": torch.tensor(labels),
            "attention_mask": torch.tensor(attention),
        }

    training_args = TrainingArguments(
        output_dir=args.output_dir,
        num_train_epochs=args.epochs,
        per_device_train_batch_size=1,
        gradient_accumulation_steps=args.grad_accum,
        learning_rate=args.lr,
        lr_scheduler_type="cosine",
        logging_steps=10,
        save_strategy="epoch",
        bf16=True,
        optim="adamw_torch",
        report_to=[],
        seed=args.seed,
    )
    trainer = Trainer(
        model=model,
        args=training_args,
        train_dataset=tokenized,
        data_collator=collate,
    )
    trainer.train()
    output_dir = Path(args.output_dir)
    trainer.save_model(str(output_dir))
    tokenizer.save_pretrained(str(output_dir))
    return output_dir


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="LoRA fine-tune OrgPulse audit model")
    parser.add_argument("--data", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--base-model", default="Qwen/Qwen3-Coder-30B-A3B-Instruct")
    parser.add_argument("--epochs", type=float, default=2.0)
    parser.add_argument("--lr", type=float, default=1e-4)
    parser.add_argument("--lora-r", type=int, default=16)
    parser.add_argument("--grad-accum", type=int, default=8)
    parser.add_argument("--max-len", type=int, default=16384)
    parser.add_argument("--max-examples", type=int, default=None)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--smoke", action="store_true", help="tiny pipeline validation run")
    args = parser.parse_args(argv)
    if args.smoke:
        args.max_examples = 16
        args.epochs = 1.0
    output_dir = train(args)
    print(f"adapter saved to {output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
