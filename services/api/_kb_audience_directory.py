"""The audience directory as the KB write doors and ``GET /kb/audience-options`` read it
(spec kb-audience-directory-picker R-1, R-4, R-5).

ONE check for every door that stores a document's audience (``POST /kb/documents``,
``POST /kb/documents/link``, ``PATCH /kb/documents/{id}``): :func:`assert_audience_known`.
The set it checks against is the runtime's :func:`kb_audience_directory.options` — the same
function ``GET /kb/audience-options`` and the ``audience_unmatched`` warning read — so there
is no second directory query to drift.

The directory client is SYNC I/O (#1547), so it runs in the threadpool. A directory that
cannot answer is the canonical 503 ``KEYCLOAK_UNAVAILABLE`` and only matters when the
audience names a group or role: ``all`` never calls it (R-4 d).
"""
from __future__ import annotations

import logging
from typing import Any

from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool

from .errors import workflow_problem

logger = logging.getLogger("agentos.api._kb_audience_directory")

_PHASE = dict(scope="kb_audience", phase="audience", phase_label="Quyền xem văn bản",
              phase_label_en="Document view access")
BAD_ROW = "Mỗi dòng quyền xem phải chọn một nhóm hoặc một vai trò."
_LABEL = {"group": "Nhóm", "role": "Vai trò"}


def unavailable(exc: Exception) -> Exception:
    logger.warning("kb audience directory unavailable: %s", type(exc).__name__)
    return workflow_problem(
        "KEYCLOAK_UNAVAILABLE",
        detail="Dịch vụ danh bạ người dùng không phản hồi nên chưa kiểm được nhóm / vai trò "
               "của quyền xem.",
        detail_en="The identity service did not respond, so the view-access groups and "
                  "roles could not be checked.",
        resolution="Thử lại sau ít phút. Nếu cần, chọn \"Tất cả trong tenant\" cho quyền xem.",
        resolution_en="Try again shortly, or choose \"Everyone in the tenant\" for now.",
        step_name="Tải danh bạ", step_name_en="Load directory", field="audience", **_PHASE)


def _invalid(message: str) -> HTTPException:
    return HTTPException(422, {"error": "VALIDATION_ERROR",
                               "fields": {"audience": message}, "detail": message})


async def audience_options(tenant_id: str) -> dict[str, Any]:
    """``{"groups": [{value, label}], "roles": [{value, label}]}`` for ``tenant_id``."""
    from services.runtime.knowledge import kb_audience_directory as directory

    try:
        found = await run_in_threadpool(directory.options, tenant_id)
    except RuntimeError as exc:  # DirectoryUnavailableError ⊂ RuntimeError
        raise unavailable(exc) from exc
    return found.as_dict()


async def assert_audience_known(audience: Any, tenant_id: str) -> list[tuple[str, str]]:
    """``audience`` as ``(kind, value)`` pairs, once every group / role in it is in the
    directory. Malformed rows ⇒ 422 ``fields.audience`` (a sentence for the user); an
    unknown group / role ⇒ 422 naming it; the directory cannot answer ⇒ 503. Only ``all``
    ⇒ returned without touching the directory."""
    from services.runtime.knowledge import kb_audience_directory as directory
    from services.runtime.knowledge.doc_ingest import normalize_audience

    try:
        pairs = normalize_audience(audience)
    except ValueError as exc:
        raise _invalid(BAD_ROW) from exc
    if not any(kind in _LABEL for kind, _ in pairs):
        return pairs
    try:
        known = (await run_in_threadpool(directory.options, tenant_id)).known_pairs()
    except RuntimeError as exc:
        raise unavailable(exc) from exc
    missing = directory.unmatched(pairs, known)
    if missing:
        raise _invalid("; ".join(f"{_LABEL[m['kind']]} «{m['value']}» không có trong danh bạ"
                                 for m in missing))
    return pairs


async def known_entries(audience: list[dict] | None, tenant_id: str) -> list[dict] | None:
    """PATCH: ``None`` (audience not sent) passes through; else the checked entries as
    ``[{"kind", "value"}]`` for ``kbdb.update_document``."""
    if audience is None:
        return None
    return [{"kind": k, "value": v} for k, v in await assert_audience_known(audience, tenant_id)]


__all__ = ["assert_audience_known", "audience_options", "known_entries", "unavailable"]
