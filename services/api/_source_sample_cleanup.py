"""Best-effort source artifact cleanup after a team session is deleted."""
from __future__ import annotations

from typing import Any

from ._source_sample_manifest import normalize_source_samples
from ._source_sample_storage import delete_source_sample_objects


def _cleanup(tenant_id: str, session_id: str, sess: dict[str, Any]) -> None:
    spec = sess.get("intake_spec")
    for source_name, entry in normalize_source_samples(spec).items():
        files = entry.get("files") if isinstance(entry.get("files"), list) else []
        if files:
            delete_source_sample_objects(tenant_id, session_id, source_name, files)


def delete_draft_with_sample_cleanup(
    store: Any, tenant_id: str, session_id: str, sess: dict[str, Any],
) -> bool:
    deleted = store.delete(session_id)
    if deleted:
        _cleanup(tenant_id, session_id, sess)
    return deleted


def delete_deactivated_with_sample_cleanup(
    store: Any, tenant_id: str, session_id: str, sess: dict[str, Any],
) -> bool:
    deleted = store.delete_if_deactivated(session_id, tenant_id)
    if deleted:
        _cleanup(tenant_id, session_id, sess)
    return deleted


__all__ = ["delete_draft_with_sample_cleanup", "delete_deactivated_with_sample_cleanup"]
