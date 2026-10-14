"""Training-dataset builder for fine-tuning pipeline.

Pulls historical run records from audit log, applies redaction,
deduplicates, splits train/val/test (80/10/10), writes JSONL.
Falls back to synthetic data generation when audit log is empty.
"""
from __future__ import annotations

import hashlib
import json
import logging
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from services.runtime.ai.redactor import Redactor, RedactionPolicy, PolicyRegistry

logger = logging.getLogger("agentops.finetuning.dataset_builder")

# Use case registry
USE_CASES = ("uc1_tax_invoice", "uc2_bank_categorization")


def _chain_slugs() -> list[str]:
    """Tenant chain slugs used to label synthetic samples — sourced from the tenant
    registry (DB SoT), fail-safe to the closed enum when the DB is unavailable (this
    builder also runs offline). Excludes the ``frt`` hub (not a transacting chain).
    Mirrors ``routes_admin_users._allowed_chains`` so the chain set never drifts from
    the registry — and uses the canonical slug ``long_chau`` (not the legacy alias)."""
    try:
        from services.runtime.tenant_registry import list_tenants
        slugs = [t["slug"] for t in list_tenants(active_only=True) if t["slug"] != "frt"]
        if slugs:
            return slugs
    except Exception:  # noqa: BLE001 — fail-safe to the known chain enum
        pass
    return ["fptshop", "long_chau"]


@dataclass
class DatasetConfig:
    use_case: str
    output_dir: Path = Path("data/finetuning")
    train_ratio: float = 0.8
    val_ratio: float = 0.1
    test_ratio: float = 0.1
    min_samples: int = 100
    seed: int = 42


@dataclass
class DatasetStats:
    total_raw: int = 0
    after_dedup: int = 0
    train_count: int = 0
    val_count: int = 0
    test_count: int = 0
    synthetic: bool = False


def _hash_sample(sample: dict[str, Any]) -> str:
    """Content-based dedup hash."""
    raw = json.dumps(sample, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def _deduplicate(samples: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Remove exact-content duplicates."""
    seen: set[str] = set()
    result: list[dict[str, Any]] = []
    for s in samples:
        h = _hash_sample(s)
        if h not in seen:
            seen.add(h)
            result.append(s)
    return result


def _split(
    samples: list[dict[str, Any]], config: DatasetConfig
) -> tuple[list[dict], list[dict], list[dict]]:
    """Deterministic train/val/test split."""
    rng = random.Random(config.seed)
    shuffled = list(samples)
    rng.shuffle(shuffled)
    n = len(shuffled)
    train_end = int(n * config.train_ratio)
    val_end = train_end + int(n * config.val_ratio)
    return shuffled[:train_end], shuffled[train_end:val_end], shuffled[val_end:]


def _redact_sample(sample: dict[str, Any], use_case: str) -> dict[str, Any]:
    """Apply appropriate redaction policy to a training sample."""
    redactor = Redactor()
    domain = "finance"
    feature = "r1_nl_to_dsl" if use_case == "uc1_tax_invoice" else "r4_anomaly"
    try:
        policy = PolicyRegistry.get_instance().get(domain, feature)
    except Exception:
        policy = RedactionPolicy(domain=domain, feature=feature, mask_identity=True)
    redacted, _ = redactor.redact(sample, policy)
    return redacted


def _generate_synthetic_uc1(count: int, seed: int = 42) -> list[dict[str, Any]]:
    """Generate synthetic tax invoice extraction samples."""
    rng = random.Random(seed)
    samples = []
    symbols = ["AA/23E", "BB/23E", "CC/24E", "DD/24E", "MDA", "MDB"]
    for i in range(count):
        day = rng.randint(1, 28)
        month = rng.randint(1, 12)
        pre_vat = rng.randint(100000, 50000000)
        vat = int(pre_vat * 0.08)
        mst = f"{rng.randint(1000000000, 9999999999)}"
        inv_num = f"{rng.randint(1, 9999):04d}"
        symbol = rng.choice(symbols)
        doc_text = (
            f"Hóa đơn GTGT\n"
            f"Ngày {day:02d}/{month:02d}/2024\n"
            f"Ký hiệu: {symbol}\n"
            f"Số: {inv_num}\n"
            f"MST người bán: {mst}\n"
            f"Tiền hàng: {pre_vat:,.0f}\n"
            f"Thuế GTGT: {vat:,.0f}\n"
        )
        sample = {
            "input": {"document_text": doc_text, "document_type": "e_invoice"},
            "output": {
                "ngay": f"{day:02d}/{month:02d}/2024",
                "so_hd": inv_num,
                "ky_hieu_hd": symbol,
                "tien_truoc_vat": pre_vat,
                "tien_vat": vat,
                "mst": mst,
            },
        }
        samples.append(sample)
    return samples


def _generate_synthetic_uc2(count: int, seed: int = 42) -> list[dict[str, Any]]:
    """Generate synthetic bank transaction categorization samples."""
    rng = random.Random(seed)
    categories = ["matched", "gap_cqt_only", "gap_bi_only", "logic_error", "unissued"]
    codes = ["511", "512", "515", "632", "641", "642"]
    chains = _chain_slugs()
    samples = []
    for i in range(count):
        cat = rng.choice(categories)
        amount = rng.randint(50000, 100000000)
        day = rng.randint(1, 28)
        month = rng.randint(1, 12)
        sample = {
            "input": {
                "transaction": {
                    "date": f"2024-{month:02d}-{day:02d}",
                    "amount": amount,
                    "description": f"Thanh toan don hang #{rng.randint(10000, 99999)}",
                    "counterparty": f"KH-{rng.randint(1000, 9999)}",
                    "reference": f"REF{rng.randint(100000, 999999)}",
                },
                "context": {"chain": rng.choice(chains), "bi_records": []},
            },
            "output": {
                "category": cat,
                "confidence": round(rng.uniform(0.7, 0.99), 2),
                "matched_bi_record": f"BI-{rng.randint(1000, 9999)}" if cat == "matched" else None,
                "accounting_code": rng.choice(codes),
                "reason": f"Auto-classified as {cat}",
            },
        }
        samples.append(sample)
    return samples


def pull_audit_records(use_case: str) -> list[dict[str, Any]]:
    """Pull historical run records from audit log.

    In production, queries the audit_log table for completed runs
    matching the use case template. In dev/test, returns empty list
    triggering synthetic fallback.
    """
    # [DEFERRED-INFRA] — requires production audit log with real run data
    logger.info("Attempting to pull audit records for %s (dev: empty)", use_case)
    return []


def build_dataset(config: DatasetConfig) -> DatasetStats:
    """Build training dataset for a use case.

    1. Pull audit records (or generate synthetic fallback)
    2. Apply redaction
    3. Deduplicate
    4. Split train/val/test
    5. Write JSONL files
    """
    if config.use_case not in USE_CASES:
        raise ValueError(f"Unknown use case: {config.use_case}. Must be one of {USE_CASES}")

    stats = DatasetStats()

    # Step 1: Pull or generate
    raw_samples = pull_audit_records(config.use_case)
    stats.total_raw = len(raw_samples)

    if len(raw_samples) < config.min_samples:
        logger.warning(
            "Audit log has %d samples (< %d minimum). Using synthetic fallback.",
            len(raw_samples), config.min_samples,
        )
        if config.use_case == "uc1_tax_invoice":
            raw_samples = _generate_synthetic_uc1(config.min_samples, config.seed)
        else:
            raw_samples = _generate_synthetic_uc2(config.min_samples, config.seed)
        stats.synthetic = True
        stats.total_raw = len(raw_samples)

    # Step 2: Redact
    redacted = [_redact_sample(s, config.use_case) for s in raw_samples]

    # Step 3: Deduplicate
    deduped = _deduplicate(redacted)
    stats.after_dedup = len(deduped)

    # Step 4: Split
    train, val, test = _split(deduped, config)
    stats.train_count = len(train)
    stats.val_count = len(val)
    stats.test_count = len(test)

    # Step 5: Write JSONL
    out_dir = config.output_dir / config.use_case
    out_dir.mkdir(parents=True, exist_ok=True)

    for split_name, split_data in [("train", train), ("val", val), ("test", test)]:
        path = out_dir / f"{split_name}.jsonl"
        with open(path, "w", encoding="utf-8") as f:
            for sample in split_data:
                f.write(json.dumps(sample, ensure_ascii=False) + "\n")

    logger.info(
        "Dataset built: %s — train=%d val=%d test=%d (synthetic=%s)",
        config.use_case, stats.train_count, stats.val_count, stats.test_count, stats.synthetic,
    )
    return stats
