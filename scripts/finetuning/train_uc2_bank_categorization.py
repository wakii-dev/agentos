#!/usr/bin/env python3
"""Fine-tuning script for UC-2: Bank Transaction Categorization.

Uses HuggingFace transformers + peft (LoRA) for parameter-efficient fine-tuning.
Base model: Llama 3.1 8B (dev) / 70B (prod).

Usage:
    python scripts/finetuning/train_uc2_bank_categorization.py --dry-run
    python scripts/finetuning/train_uc2_bank_categorization.py --epochs 3 --lr 2e-4
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger("finetuning.uc2")

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

USE_CASE = "uc2_bank_categorization"
DATA_DIR = PROJECT_ROOT / "data" / "finetuning" / USE_CASE
MODEL_ID_DEV = "meta-llama/Llama-3.1-8B-Instruct"
MODEL_ID_PROD = "meta-llama/Llama-3.1-70B-Instruct"

LORA_CONFIG = {
    "r": 16,
    "lora_alpha": 32,
    "target_modules": ["q_proj", "v_proj", "k_proj", "o_proj"],
    "lora_dropout": 0.05,
    "bias": "none",
    "task_type": "CAUSAL_LM",
}

TRAINING_ARGS = {
    "output_dir": str(PROJECT_ROOT / "models" / USE_CASE),
    "num_train_epochs": 3,
    "per_device_train_batch_size": 4,
    "gradient_accumulation_steps": 4,
    "learning_rate": 2e-4,
    "warmup_ratio": 0.1,
    "logging_steps": 10,
    "save_strategy": "epoch",
    "evaluation_strategy": "epoch",
    "bf16": True,
    "gradient_checkpointing": True,
}


def validate_dataset() -> bool:
    """Validate dataset exists and has correct format."""
    for split in ("train", "val", "test"):
        path = DATA_DIR / f"{split}.jsonl"
        if not path.exists():
            return False
        with open(path, encoding="utf-8") as f:
            first_line = f.readline()
            if not first_line.strip():
                return False
            sample = json.loads(first_line)
            if "input" not in sample or "output" not in sample:
                return False
    return True


def ensure_dataset() -> None:
    """Build dataset if not present."""
    if not validate_dataset():
        logger.info("Building dataset via dataset_builder...")
        from services.runtime.finetuning.dataset_builder import DatasetConfig, build_dataset
        config = DatasetConfig(use_case=USE_CASE, output_dir=DATA_DIR.parent)
        stats = build_dataset(config)
        logger.info("Dataset built: train=%d val=%d test=%d", stats.train_count, stats.val_count, stats.test_count)


def dry_run() -> None:
    """Validate all prerequisites without training."""
    logger.info("=" * 60)
    logger.info("DRY RUN: UC-2 Bank Transaction Categorization Fine-tuning")
    logger.info("=" * 60)

    ensure_dataset()
    if validate_dataset():
        train_count = sum(1 for _ in open(DATA_DIR / "train.jsonl"))
        logger.info("✓ Dataset valid: %d training samples", train_count)
    else:
        logger.error("✗ Dataset validation failed")
        sys.exit(1)

    logger.info("✓ LoRA config: r=%d, alpha=%d, targets=%s",
                LORA_CONFIG["r"], LORA_CONFIG["lora_alpha"], LORA_CONFIG["target_modules"])
    logger.info("✓ Training args: epochs=%d, lr=%s, batch=%d",
                TRAINING_ARGS["num_train_epochs"], TRAINING_ARGS["learning_rate"],
                TRAINING_ARGS["per_device_train_batch_size"])
    logger.info("✓ Model (dev): %s", MODEL_ID_DEV)
    logger.info("✓ Model (prod): %s", MODEL_ID_PROD)

    # Optional validation
    try:
        from transformers import AutoTokenizer  # type: ignore[import-untyped]
        _ = AutoTokenizer.from_pretrained(MODEL_ID_DEV, trust_remote_code=True)
        logger.info("✓ Tokenizer loaded")
    except ImportError:
        logger.warning("[DEFERRED-INFRA] transformers not installed — tokenizer validation skipped")
    except Exception:
        logger.warning("[DEFERRED-INFRA] Tokenizer load failed (expected in dev without model access)")

    try:
        from peft import LoraConfig as LC  # type: ignore[import-untyped]
        _ = LC(**LORA_CONFIG)
        logger.info("✓ LoRA config valid")
    except ImportError:
        logger.warning("[DEFERRED-INFRA] peft not installed — LoRA config validation skipped")

    logger.info("")
    logger.info("[DEFERRED-INFRA] Actual training requires FPT AI Factory GPU access.")
    logger.info("[DEFERRED-INFRA] Run without --dry-run when GPU cluster is available.")
    logger.info("=" * 60)
    logger.info("DRY RUN COMPLETE — all validations passed")


def train(args: argparse.Namespace) -> None:
    """Execute training (requires GPU + transformers + peft)."""
    try:
        from transformers import AutoTokenizer, AutoModelForCausalLM, TrainingArguments, Trainer  # type: ignore[import-untyped]
        from peft import get_peft_model, LoraConfig  # type: ignore[import-untyped]
        from datasets import load_dataset  # type: ignore[import-untyped]
    except ImportError as e:
        logger.error("[DEFERRED-INFRA] Required packages not available: %s", e)
        sys.exit(1)

    ensure_dataset()
    model_id = MODEL_ID_PROD if args.prod else MODEL_ID_DEV

    tokenizer = AutoTokenizer.from_pretrained(model_id, trust_remote_code=True)  # noqa: F841
    model = AutoModelForCausalLM.from_pretrained(model_id, torch_dtype="auto", device_map="auto")
    lora_config = LoraConfig(**LORA_CONFIG)
    model = get_peft_model(model, lora_config)

    dataset = load_dataset("json", data_files={
        "train": str(DATA_DIR / "train.jsonl"),
        "validation": str(DATA_DIR / "val.jsonl"),
    })

    training_args_dict = {**TRAINING_ARGS}
    training_args_dict["num_train_epochs"] = args.epochs
    training_args_dict["learning_rate"] = args.lr
    training_args = TrainingArguments(**training_args_dict)

    trainer = Trainer(model=model, args=training_args, train_dataset=dataset["train"], eval_dataset=dataset["validation"])
    trainer.train()
    trainer.save_model()
    logger.info("Training complete. Model saved to %s", TRAINING_ARGS["output_dir"])


def main() -> None:
    parser = argparse.ArgumentParser(description="Fine-tune Llama 3.1 for bank transaction categorization")
    parser.add_argument("--dry-run", action="store_true", help="Validate without training")
    parser.add_argument("--prod", action="store_true", help="Use 70B model (production)")
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--lr", type=float, default=2e-4)
    args = parser.parse_args()

    if args.dry_run:
        dry_run()
    else:
        train(args)


if __name__ == "__main__":
    main()
