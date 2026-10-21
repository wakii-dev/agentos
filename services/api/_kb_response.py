"""The ONE response-shaping point for every KB JSON body (kb-v2-port R-21, TD-0710).

R-21: no ``tenant_id`` in KB response bodies. The stores return whole rows
(``SELECT … tenant_id …``) and ~20 routes hand them straight back, so stripping the
key per route would be a growing list that the next route forgets. Instead every KB
``APIRouter`` declares ``default_response_class=KbJSONResponse`` and the projection
runs once, at render time, for every JSON body those routers emit:

* every ``tenant_id`` key, at any depth, is removed;
* the one fact the screens need from it — "is this a SHARED row?" (``tenant_id IS
  NULL``, or ``""`` where a producer flattens NULL to a string: a platform seed every
  tenant reads, read-only through the tenant's API) — is kept as ``shared: bool``. A
  row that already carries ``shared`` keeps its own value.

Ownership is never needed on the wire: a caller only ever sees its own tenant's rows
plus shared/parent rows, and writes are always scoped by ``tenant_of(principal)``.

Streams (``/kb/chat`` SSE), file downloads (``/kb/unanswered/export``) and error
bodies (exception handlers) do not pass through ``render`` and carry no row data.
``test_kb_openapi_route_coverage`` pins that every KB route uses this class and that
no ``Kb*`` contract schema declares ``tenant_id``.
"""
from __future__ import annotations

from typing import Any

from fastapi.responses import JSONResponse

#: The key R-21 keeps off the wire, and the boolean that replaces it.
TENANT_KEY = "tenant_id"
SHARED_KEY = "shared"


def project_tenant(value: Any) -> Any:
    """Return ``value`` with every ``tenant_id`` key replaced by ``shared`` (recursive).

    Pure; builds new containers, never mutates the caller's objects (the same dict may
    still be referenced by a cache or a later audit write).
    """
    if isinstance(value, dict):
        out = {k: project_tenant(v) for k, v in value.items() if k != TENANT_KEY}
        if TENANT_KEY in value and SHARED_KEY not in value:
            out[SHARED_KEY] = value[TENANT_KEY] in (None, "")
        return out
    if isinstance(value, (list, tuple)):
        return [project_tenant(v) for v in value]
    return value


class KbJSONResponse(JSONResponse):
    """``JSONResponse`` that renders KB bodies through :func:`project_tenant`."""

    def render(self, content: Any) -> bytes:
        return super().render(project_tenant(content))


__all__ = ["KbJSONResponse", "SHARED_KEY", "TENANT_KEY", "project_tenant"]
