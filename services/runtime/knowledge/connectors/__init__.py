"""KB source connectors (spec kb-policy-chatbot T-16, R-19; ADR-0055 §1).

``build_connector`` is the ONE place a stored ``kb_source`` row becomes a live
adapter, so every caller (the sync activity, a future webhook handler, a dry-run
from the admin screen) gets the same validation, the same operator limits and the
same vault wiring.

Only ``kind='connector'`` sources reach this package. ``upload`` sources have no
connector (the admin pushes bytes) and ``url`` sources are a one-shot fetch; both
already ingest through document-ingestion Part A.
"""
from __future__ import annotations

from typing import Any

from .base import Connector, ConnectorError, SourceRecord
from .config_schema import ConnectorConfigError, validate_connector_config

#: Adapter kinds this factory can build. A system that does not speak REST/JSON
#: gets a new entry here plus a module implementing :class:`Connector` — the sync
#: runner never changes (ADR-0055 §1 "adapter code chỉ khi … không theo REST/JSON").
CONNECTOR_KINDS = ("rest",)


def connector_kind_of(config: dict[str, Any]) -> str:
    """Which adapter a config asks for. Absent ⇒ ``rest`` (the declarative default,
    and the only kind the JSON Schema currently describes)."""
    kind = str((config or {}).get("adapter") or "rest").strip().lower()
    if kind not in CONNECTOR_KINDS:
        raise ConnectorConfigError(
            "adapter", f"adapter không hỗ trợ: {kind!r} (chỉ nhận {', '.join(CONNECTOR_KINDS)}).")
    return kind


def build_connector(
    config: dict[str, Any], *, tenant_id: str, source_id: int, vault: Any = None,
) -> Connector:
    """Validate ``config`` and return the live adapter for it.

    Re-validates on EVERY build (not only at create time): a config written before
    a schema change, or edited straight in the database, must fail loud here rather
    than reach the network half-understood.

    Operator limits (timeout / retries / page ceiling / byte caps / trusted hosts)
    are read from the single config home ``api.config_flags_extra`` — never from a
    scattered ``os.environ`` read in runtime code (code-health §4.1).
    """
    from services.api.config_flags_extra import (
        kb_connector_doc_max_bytes, kb_connector_list_max_bytes,
        kb_connector_max_pages, kb_connector_retry_attempts, kb_connector_timeout_s,
        kb_connector_trusted_hosts,
    )

    validate_connector_config(config)
    kind = connector_kind_of(config)
    if kind == "rest":
        from .rest import RestConnector

        return RestConnector(
            config, tenant_id=tenant_id, source_id=source_id, vault=vault,
            trusted_hosts=kb_connector_trusted_hosts(),
            timeout_s=kb_connector_timeout_s(),
            retry_attempts=kb_connector_retry_attempts(),
            max_pages=kb_connector_max_pages(),
            list_max_bytes=kb_connector_list_max_bytes(),
            doc_max_bytes=kb_connector_doc_max_bytes(),
        )
    raise ConnectorConfigError("adapter", f"adapter chưa được cài đặt: {kind!r}")


__all__ = [
    "CONNECTOR_KINDS", "Connector", "ConnectorConfigError", "ConnectorError",
    "SourceRecord", "build_connector", "connector_kind_of",
    "validate_connector_config",
]
