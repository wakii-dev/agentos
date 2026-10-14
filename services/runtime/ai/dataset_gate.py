"""Dataset gate — M1 synthetic-only enforcement (D0.3 / D0.0 slice).

When AGENTOPS_AI_SYNTHETIC_ONLY=true (default for M1), every AI call must
operate on synthetic/demo data only. Production data is rejected.

The flag is read through ``config.ai_synthetic_only`` (config-sot P3) — the
single env owner — so it picks up a per-tenant ``tenant_config`` override
(``ai.synthetic_only``) when a ``tenant_id`` is in scope, then env, then the
default TRUE. No scattered ``os.environ`` read here.
"""
from __future__ import annotations


class DatasetGateError(Exception):
    """Raised when production data is passed under M1 synthetic-only mode."""


_ALLOWED_KINDS = {"synthetic", "demo"}


def verify_synthetic_dataset(metadata: dict | None, *, tenant_id: str | None = None) -> None:
    """Raise DatasetGateError if production data under M1 synthetic-only flag.

    M1: ai_synthetic_only()=True (default) requires
        metadata.dataset_kind in {'synthetic', 'demo'}.
    M2: flag off → no enforcement here.

    The flag is resolved via ``config.ai_synthetic_only`` (per-tenant override →
    env → default). ``tenant_id`` (when given) honours a tenant's override.
    """
    from services.api.config import ai_synthetic_only

    if not ai_synthetic_only(tenant_id=tenant_id):
        return  # M2 mode — no gate

    kind = (metadata or {}).get("dataset_kind")
    if kind not in _ALLOWED_KINDS:
        raise DatasetGateError(
            f"M1 synthetic-only mode: dataset_kind={kind!r} not in {_ALLOWED_KINDS}. "
            "Set metadata.dataset_kind='synthetic' or disable AGENTOPS_AI_SYNTHETIC_ONLY."
        )
