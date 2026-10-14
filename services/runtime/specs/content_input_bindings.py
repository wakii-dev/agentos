"""Content-aware input helpers for the shared AgentSpec interpreter boundary."""
from __future__ import annotations

from typing import Any

from services.runtime.document_content import is_document
from services.runtime.operations.base import OperationError, accepted_content_kinds


def bind_declared_upload_inputs(
    spec: dict[str, Any], namespace: dict[str, Any], extra: dict[str, Any],
) -> None:
    """Expose declared upload inputs to fetch without overriding explicit fixtures."""
    uploads = dict(extra.get("uploads") or {})
    for input_spec in spec.get("inputs") or []:
        if not isinstance(input_spec, dict) or input_spec.get("source") != "upload":
            continue
        name = input_spec.get("name")
        if isinstance(name, str) and name in namespace:
            uploads.setdefault(name, namespace[name])
    if uploads:
        extra["uploads"] = uploads


def require_accepted_content(kind: str, data: Any, *, op_id: str) -> None:
    """Fail closed when an operation receives a content shape it did not declare."""
    from services.runtime.perf.table_transport import is_table_ref
    from services.runtime.specs.artifact_data import is_binary_ref

    content_kind = None
    if is_document(data):
        content_kind = "document"
    elif is_binary_ref(data):
        content_kind = "binary"
    elif is_table_ref(data) or hasattr(data, "columns"):
        content_kind = "table"
    elif isinstance(data, dict) and data.get("content_kind") == "structured_data":
        content_kind = "structured_data"
    if content_kind and content_kind not in accepted_content_kinds(kind):
        remediation = (
            "; add an explicit document extraction operation"
            if content_kind == "document" else ""
        )
        raise OperationError(
            f"operation {kind!r} does not accept {content_kind} content{remediation}",
            op_id=op_id, kind=kind,
        )
