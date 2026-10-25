"""Per-person site READ grants — "my machine may read this website" (spec
``cowork-sheet-row-enrich`` H9, OQ-8 / OQ-11).

Harness component (rules §0): **Governance** (what a person's machine may act on) +
**Security** (deny-by-default: an origin outside the tenant catalog is reachable only
through a consent recorded here).

One row of ``device_site_grants`` = one consent, per person × origin — never per
tenant, never per device. The owner's live grants are what the policy pack of each of
their machines carries for **read-effect jobs only** (``enrolment.read_grant_origins``);
nothing here is a write authority.

Rules
-----
* ``origin`` is stored exactly as ``scheme://host[:port]`` — http/https only, host
  lowercased (IDNA for a non-ASCII host), the default port dropped, no user-info, no
  path / query / fragment. The browser's own origin serialisation, so the host's exact
  comparison and the partial unique index both see one spelling per site. Anything
  else is refused (fail-loud), never trimmed into a different site.
* :func:`grant` is idempotent: a live grant for the same origin is returned as is
  (``created: False``); there is at most one live row per (tenant, person, origin).
* :func:`revoke` is a soft delete (``revoked_at``); revoking twice is a no-op. Another
  person's grant is ``not_found`` — the same answer as one that does not exist.
"""
from __future__ import annotations

import logging
import re
import secrets
from typing import Any
from urllib.parse import urlsplit

logger = logging.getLogger("agentos.runtime.devices.site_grants")

#: ``'dsg_' + 16 hex`` — server-minted (``migrations/device_site_grants.py``).
GRANT_ID_RE = re.compile(r"^dsg_[0-9a-f]{16}$")

#: The only scope the vocabulary admits (``_status_vocab`` ``device_site_grants.scope``).
SCOPE_READ = "read"

#: Live grants one person may hold. The pack travels on every handshake and the host
#: compares each navigate URL against it; a person reads pages from a handful of
#: sites, so hundreds of grants means a client granting one URL at a time. Refused
#: (``conflict``), never silently capped. A constant (rules §13.1.6).
MAX_ACTIVE_GRANTS = 100

#: Longest origin text accepted on the way in (a URL pasted whole is fine; it must
#: still reduce to an origin with no path).
MAX_ORIGIN_INPUT = 2048

_DEFAULT_PORTS = {"http": 80, "https": 443}
_COLUMNS = "grant_id, tenant_id, user_sub, origin, scope, granted_at, revoked_at"


class SiteGrantError(RuntimeError):
    """A refused grant operation. ``reason`` ∈ {invalid, not_found, conflict} — the
    same bounded categories the ``/devices`` error map turns into 400/404/409."""

    def __init__(self, message: str, *, reason: str = "invalid") -> None:
        self.reason = reason
        super().__init__(message)


def _invalid(raw: str) -> SiteGrantError:
    return SiteGrantError(
        f"Địa chỉ trang không hợp lệ: {raw!r}. Chỉ nhận một trang web dạng "
        "https://ten-mien (hoặc http://), không kèm đường dẫn.")


def normalise_origin(raw: Any) -> str:
    """``scheme://host[:port]`` of a site, or :class:`SiteGrantError` (``invalid``).

    A trailing ``/`` is accepted (``https://a.vn/`` is the same site); any other path,
    a query, a fragment, user-info, a non-web scheme or a missing host is refused.
    """
    text = raw.strip() if isinstance(raw, str) else ""
    if not text or len(text) > MAX_ORIGIN_INPUT or any(c.isspace() for c in text):
        raise _invalid(str(raw)[:200])
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError as exc:  # bad port / bracket — not a URL we can name
        raise _invalid(text[:200]) from exc
    scheme = parts.scheme.lower()
    if (scheme not in _DEFAULT_PORTS or not parts.hostname or "@" in parts.netloc
            or parts.path not in ("", "/") or parts.query or parts.fragment
            or text.endswith(("?", "#"))):
        raise _invalid(text[:200])
    host = parts.hostname.lower().rstrip(".")
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise _invalid(text[:200]) from exc
    if not host:
        raise _invalid(text[:200])
    if ":" in host:  # IPv6 literal: keep the brackets the origin form requires
        host = f"[{host}]"
    suffix = "" if port is None or port == _DEFAULT_PORTS[scheme] else f":{port}"
    return f"{scheme}://{host}{suffix}"


def _mint_grant_id() -> str:
    return f"dsg_{secrets.token_hex(8)}"


def _live(store: Any, connection: Any, *, tenant_id: str, user_sub: str,
          origin: str) -> dict | None:
    row = store._fetchone(
        connection,
        f"SELECT {_COLUMNS} FROM device_site_grants "
        "WHERE tenant_id = ? AND user_sub = ? AND origin = ? AND revoked_at IS NULL",
        (tenant_id, user_sub, origin))
    return dict(row) if row is not None else None


def grant(store: Any, connection: Any, *, tenant_id: str, user_sub: str,
          origin: Any) -> dict:
    """Record (or find) this person's live read grant on ``origin``.

    Returns the row plus ``created`` — ``True`` only when this call wrote it, which is
    what tells the caller whether the machines' packs need re-signing.
    """
    if not tenant_id or not user_sub:
        raise SiteGrantError("Không xác định được người dùng hoặc đơn vị.")
    clean = normalise_origin(origin)
    existing = _live(store, connection, tenant_id=tenant_id, user_sub=user_sub,
                     origin=clean)
    if existing is not None:
        return {**existing, "created": False}
    count = dict(store._fetchone(
        connection,
        "SELECT COUNT(*) AS n FROM device_site_grants "
        "WHERE tenant_id = ? AND user_sub = ? AND revoked_at IS NULL",
        (tenant_id, user_sub)) or {})
    if int(count.get("n") or 0) >= MAX_ACTIVE_GRANTS:
        raise SiteGrantError(
            f"Anh chị đã cho phép đọc {MAX_ACTIVE_GRANTS} trang — hãy gỡ bớt trang không "
            "còn dùng rồi thử lại.", reason="conflict")
    # A concurrent grant of the same origin lands on the partial unique index; the
    # loser reads the winner's row instead of failing.
    store._exec(
        connection,
        "INSERT INTO device_site_grants (grant_id, tenant_id, user_sub, origin, scope) "
        "VALUES (?,?,?,?,?) "
        "ON CONFLICT (tenant_id, user_sub, origin) WHERE revoked_at IS NULL DO NOTHING",
        (_mint_grant_id(), tenant_id, user_sub, clean, SCOPE_READ))
    row = _live(store, connection, tenant_id=tenant_id, user_sub=user_sub, origin=clean)
    if row is None:  # pragma: no cover - the row was just written in this transaction
        raise SiteGrantError("Không ghi được quyền đọc trang.", reason="conflict")
    logger.info("site grant recorded grant=%s origin=%s", row["grant_id"], clean)
    return {**row, "created": True}


def revoke(store: Any, connection: Any, *, tenant_id: str, user_sub: str,
           grant_id: str) -> dict:
    """Soft-delete one of THIS person's grants. Returns the row plus ``changed``
    (``False`` when it was already revoked). Unknown or someone else's ⇒ ``not_found``.
    """
    if not GRANT_ID_RE.match(grant_id or ""):
        raise SiteGrantError("Không tìm thấy quyền đọc trang.", reason="not_found")
    updated = store._fetchone(
        connection,
        "UPDATE device_site_grants SET revoked_at = NOW() "
        "WHERE grant_id = ? AND tenant_id = ? AND user_sub = ? AND revoked_at IS NULL "
        f"RETURNING {_COLUMNS}",
        (grant_id, tenant_id, user_sub))
    if updated is not None:
        logger.info("site grant revoked grant=%s", grant_id)
        return {**dict(updated), "changed": True}
    row = store._fetchone(
        connection,
        f"SELECT {_COLUMNS} FROM device_site_grants "
        "WHERE grant_id = ? AND tenant_id = ? AND user_sub = ?",
        (grant_id, tenant_id, user_sub))
    if row is None:
        raise SiteGrantError("Không tìm thấy quyền đọc trang.", reason="not_found")
    return {**dict(row), "changed": False}


def list_active(store: Any, connection: Any, *, tenant_id: str,
                user_sub: str) -> list[dict]:
    """This person's live grants, oldest first (the order they were given)."""
    rows = store._fetchall(
        connection,
        f"SELECT {_COLUMNS} FROM device_site_grants "
        "WHERE tenant_id = ? AND user_sub = ? AND revoked_at IS NULL "
        "ORDER BY granted_at, grant_id",
        (tenant_id, user_sub))
    return [dict(r) for r in rows]


def read_origins_for(store: Any, connection: Any, *, tenant_id: str,
                     user_sub: str) -> list[str]:
    """The origins this person's machines may READ through a grant, sorted."""
    return sorted({r["origin"] for r in list_active(
        store, connection, tenant_id=tenant_id, user_sub=user_sub)})


__all__ = [
    "GRANT_ID_RE",
    "MAX_ACTIVE_GRANTS",
    "SCOPE_READ",
    "SiteGrantError",
    "grant",
    "list_active",
    "normalise_origin",
    "read_origins_for",
    "revoke",
]
