"""Continuous learning loop — quarterly retrain orchestration.

Implements the schedule-check + dataset-refresh + spawn-training-job pattern.
Uses Temporal-style task pattern. Actual cluster execution is
`[DEFERRED-INFRA]` — requires FPT AI Factory.
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from services.runtime.finetuning.dataset_builder import DatasetConfig, build_dataset

logger = logging.getLogger("agentops.finetuning.continuous_learning")


class RetrainStatus(str, Enum):
    PENDING = "pending"
    DATASET_READY = "dataset_ready"
    TRAINING = "training"
    EVALUATING = "evaluating"
    DEPLOYED = "deployed"
    FAILED = "failed"
    DEFERRED = "deferred"


@dataclass
class RetrainJob:
    job_id: str
    use_case: str
    status: RetrainStatus = RetrainStatus.PENDING
    triggered_at: float = 0.0
    dataset_stats: dict[str, Any] = field(default_factory=dict)
    eval_results: dict[str, Any] = field(default_factory=dict)
    error: str = ""


# Quarterly = ~90 days
RETRAIN_INTERVAL_DAYS = 90


def should_retrain(last_retrain_timestamp: float, now: float | None = None) -> bool:
    """Check if quarterly retrain is due."""
    now = now or time.time()
    elapsed_days = (now - last_retrain_timestamp) / 86400
    return elapsed_days >= RETRAIN_INTERVAL_DAYS


def refresh_dataset(use_case: str, output_dir: str = "data/finetuning") -> dict[str, Any]:
    """Refresh training dataset from latest audit records."""
    from pathlib import Path

    config = DatasetConfig(use_case=use_case, output_dir=Path(output_dir))
    stats = build_dataset(config)
    return {
        "total_raw": stats.total_raw,
        "after_dedup": stats.after_dedup,
        "train_count": stats.train_count,
        "val_count": stats.val_count,
        "test_count": stats.test_count,
        "synthetic": stats.synthetic,
    }


def spawn_training_job(use_case: str, dataset_dir: str) -> RetrainJob:
    """Spawn a training job on the compute cluster.

    [DEFERRED-INFRA] — In production, this submits to FPT AI Factory
    via their job submission API. In dev, returns DEFERRED status.
    """
    job = RetrainJob(
        job_id=f"retrain-{use_case}-{int(time.time())}",
        use_case=use_case,
        status=RetrainStatus.DEFERRED,
        triggered_at=time.time(),
    )
    logger.warning(
        "[DEFERRED-INFRA] Training job %s created but cannot execute — "
        "FPT AI Factory access required. Job marked as DEFERRED.",
        job.job_id,
    )
    return job


def run_retrain_cycle(
    use_case: str,
    last_retrain_timestamp: float = 0.0,
    force: bool = False,
) -> RetrainJob | None:
    """Execute one retrain cycle if due.

    Steps:
    1. Check schedule (quarterly)
    2. Refresh dataset
    3. Spawn training job
    """
    if not force and not should_retrain(last_retrain_timestamp):
        logger.info("Retrain not due for %s (last: %.0f)", use_case, last_retrain_timestamp)
        return None

    logger.info("Starting retrain cycle for %s", use_case)

    # Step 1: Refresh dataset
    dataset_stats = refresh_dataset(use_case)

    # Step 2: Spawn training
    job = spawn_training_job(use_case, f"data/finetuning/{use_case}")
    job.status = RetrainStatus.DATASET_READY
    job.dataset_stats = dataset_stats

    # Step 3: In production, would transition to TRAINING then EVALUATING
    # For now, mark as DEFERRED since no GPU available
    job.status = RetrainStatus.DEFERRED
    job.error = "[DEFERRED-INFRA] FPT AI Factory access required for training execution"

    return job
