"""Tenant rendering + synthetic file serving of the mock (split from ``__init__``).

Pure stdlib like the rest of the pure half; ``tools.mcp_mock`` re-exports every name.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any


def _error(message: str) -> Exception:
    from . import MockFixtureError

    return MockFixtureError(message)


#: Placeholder of the CALLER's tenant in a fixture ref (``minio://mock/tenants/{tenant}/mcp/
#: <server>/…``): the platform reads a ref only under the run's tenant prefix (S2b).
TENANT_PLACEHOLDER = "{tenant}"


def render_tenant(value: Any, tenant: str | None) -> Any:
    """``value`` with every ``{tenant}`` replaced by the caller's tenant (``X-AgentOS-Tenant``).

    No tenant ⇒ unchanged: the placeholder stays, so a platform read of that ref fails
    closed (never a guessed tenant)."""
    if (not isinstance(tenant, str) or not tenant or "/" in tenant or "\\" in tenant
            or tenant in {".", ".."}):
        return value
    if isinstance(value, str):
        return value.replace(TENANT_PLACEHOLDER, tenant)
    if isinstance(value, list):
        return [render_tenant(v, tenant) for v in value]
    if isinstance(value, dict):
        return {k: render_tenant(v, tenant) for k, v in value.items()}
    return value


#: Synthetic files behind the fixtures' ``minio://mock/tenants/{tenant}/mcp/<server>/…`` refs
#: (``files/<server>/<rest>``) — served by a ``serves_files`` tool (``download_file``).
FILES_DIR = Path(__file__).parent / "files"
MOCK_REF_PREFIX = "minio://mock/tenants/"
_CONTENT_TYPES = {".csv": "text/csv", ".pdf": "application/pdf", ".png": "image/png",
                  ".md": "text/markdown", ".eml": "message/rfc822", ".txt": "text/plain",
                  ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


def served_file(server_key: str, ref: str, tenant: str | None) -> dict[str, Any]:
    """``{content_base64, content_type, size_bytes}`` of one of THIS server's refs.

    Fail loud (:class:`MockFixtureError`) on a ref of another server/tenant, a traversal
    segment, or a file the mock does not have — never an empty answer."""
    import base64

    rest = ref[len(MOCK_REF_PREFIX):] if ref.startswith(MOCK_REF_PREFIX) else ""
    parts = rest.split("/")
    if (len(parts) < 4 or parts[1:3] != ["mcp", server_key]
            or (tenant and parts[0] != tenant)
            or any(p in ("", ".", "..") or "\\" in p for p in parts)):
        raise _error(f"{server_key}: no such file ref {ref!r}")
    path = FILES_DIR / server_key / "/".join(parts[3:])
    if not path.is_file():
        raise _error(f"{server_key}: no such file ref {ref!r}")
    body = path.read_bytes()
    return {"content_base64": base64.b64encode(body).decode("ascii"),
            "content_type": _CONTENT_TYPES.get(path.suffix.lower(), "application/octet-stream"),
            "size_bytes": len(body)}


__all__ = ["FILES_DIR", "MOCK_REF_PREFIX", "TENANT_PLACEHOLDER", "render_tenant", "served_file"]
