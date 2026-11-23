"""Web portals a worker pack declares (spec hr-07b-econtract-signing-reminder R-21, AD-16).

A portal is a resource of the pack, like ``mcp_servers``: the pack declares it at pack
level (``portals[]``), the installer writes it into the tenant's ``portal_catalog`` inside
the SAME transaction as the rest of the pack instance. Each entry::

    {"source_system": "<catalog slug>", "display_name": "…", "login_url": "https://…",
     "success_pattern": "<regex>", "entities": ["…"] (optional)}

Offline (:func:`check_portals`, run by ``pack_files._validate_document`` and the pack
finisher): exactly the allowed keys; a canonical slug (the shape ``POST /portal-catalog``
derives); an https ``login_url`` with a host; a non-empty ``success_pattern`` that
compiles (the ONE write-path validator, ``validate_success_pattern``); no slug and no host
twice in one pack.

Install (:func:`seed_portals`, per tenant): absent ⇒ inserted (``created_by='seed'``);
present with the SAME host (``canonical_portal_host``, the catalog's own rule) ⇒ the
pack's values replace the row's when they differ (``entities`` only when declared), else
nothing is written; present with ANOTHER host, or the host already owned by another slug
of the tenant ⇒ refused before any write, and the caller's transaction rolls the pack
instance back. A portal the pack does not declare is never read for writing nor touched.
Every row written gets one ``portal_catalog.upsert`` audit AFTER the commit
(:func:`audit_portal_writes`; ``store.audit`` writes on its own connection).
"""
from __future__ import annotations

import logging
import re
from urllib.parse import urlparse

from ..session_probe_policy import InvalidSessionPolicy, validate_success_pattern
from ..session_vault_catalog import SessionVaultCatalogMixin, canonical_portal_host

logger = logging.getLogger("agentos.runtime.workforce_seed.pack_portals")

PORTALS_KEY = "portals"
UPSERT_EVENT = "portal_catalog.upsert"
REQUIRED_KEYS = ("source_system", "display_name", "login_url", "success_pattern")
OPTIONAL_KEYS = ("entities",)
#: A catalog slug as ``routes_portal_catalog._derive_slug`` derives it (lowercase ASCII
#: runs joined by ``_``); mirrored by ``WorkerPackPortal.source_system`` in the contract.
SLUG_PATTERN = re.compile(r"^[a-z0-9]+(_[a-z0-9]+)*$")
_FIELDS = ("display_name", "login_url", "success_pattern")


def _entry(raw: object, where: str) -> dict:
    """One validated entry (stripped values + its canonical ``host``); raises ValueError."""
    if not isinstance(raw, dict):
        raise ValueError(f"{where}: must be an object")
    missing = [k for k in REQUIRED_KEYS if k not in raw]
    extra = sorted(set(raw) - set(REQUIRED_KEYS) - set(OPTIONAL_KEYS))
    if missing or extra:
        raise ValueError(f"{where}: missing {missing} / unknown {extra}; allowed "
                         f"{list(REQUIRED_KEYS + OPTIONAL_KEYS)}")
    slug = raw["source_system"]
    if not (isinstance(slug, str) and SLUG_PATTERN.fullmatch(slug)):
        raise ValueError(f"{where}.source_system: {slug!r} is not a catalog slug "
                         f"({SLUG_PATTERN.pattern})")
    name = raw["display_name"]
    if not (isinstance(name, str) and name.strip()):
        raise ValueError(f"{where}.display_name: must be non-empty text")
    url = raw["login_url"].strip() if isinstance(raw["login_url"], str) else ""
    host = canonical_portal_host(url)
    if urlparse(url).scheme != "https" or not host:
        raise ValueError(f"{where}.login_url: {raw['login_url']!r} is not an https URL "
                         "with a host")
    pattern = raw["success_pattern"]
    try:
        pattern = validate_success_pattern(pattern if isinstance(pattern, str) else None)
    except InvalidSessionPolicy as exc:
        raise ValueError(f"{where}.success_pattern: {exc}") from exc
    entities = raw.get("entities")
    if "entities" in raw and not (isinstance(entities, list) and all(
            isinstance(e, str) and e.strip() for e in entities)):
        raise ValueError(f"{where}.entities: must be a list of non-empty text")
    return {"source_system": slug, "display_name": name.strip(), "login_url": url,
            "success_pattern": pattern, "entities": entities, "host": host}


def check_portals(portals: object, where: str,
                  error: type[Exception] = ValueError) -> list[dict]:
    """The validated entries of a pack's ``portals`` (absent ⇒ ``[]``); raises ``error``."""
    if portals is None:
        return []
    try:
        if not isinstance(portals, list):
            raise ValueError(f"{where}: must be a list")
        entries = [_entry(p, f"{where}[{i}]") for i, p in enumerate(portals)]
        for key in ("source_system", "host"):
            seen = [e[key] for e in entries]
            dup = sorted({v for v in seen if seen.count(v) > 1})
            if dup:
                raise ValueError(f"{where}: {key} {dup} declared more than once")
    except ValueError as exc:
        if error is ValueError:
            raise
        raise error(str(exc)) from exc
    return entries


def _catalog(store, conn, tenant_id: str) -> list[dict]:
    rows = store._fetchall(
        conn, "SELECT source_system, display_name, login_url, success_pattern, entities "
              "FROM portal_catalog WHERE tenant_id = ?", (tenant_id,))
    return [SessionVaultCatalogMixin._portal_row(dict(r)) for r in rows]


def _differs(row: dict, entry: dict) -> bool:
    if any((row.get(f) or "") != entry[f] for f in _FIELDS):
        return True
    return entry["entities"] is not None and row["entities"] != entry["entities"]


def seed_portals(store, conn, pack: dict, tenant_id: str,
                 error: type[Exception] = ValueError) -> tuple[int, list[dict]]:
    """Write the pack's portals for ``tenant_id`` on ``conn`` (no commit; module doc).
    Returns ``(declared count, rows written)``; a refusal raises ``error``."""
    pack_id = str(pack.get("pack_id") or "")
    entries = check_portals(pack.get(PORTALS_KEY), f"pack {pack_id!r} portals", error)
    if not entries:
        return 0, []
    rows = _catalog(store, conn, tenant_id)
    by_slug = {r["source_system"]: r for r in rows}
    written = []
    for e in entries:
        slug, where = e["source_system"], f"pack {pack_id!r} portal {e['source_system']!r}"
        owner = next((r["source_system"] for r in rows if r["source_system"] != slug
                      and canonical_portal_host(r.get("login_url") or "") == e["host"]), None)
        if owner is not None:
            raise error(f"{where}: host {e['host']!r} already belongs to portal {owner!r} "
                        f"of tenant {tenant_id!r}")
        row = by_slug.get(slug)
        if row is not None and canonical_portal_host(row.get("login_url") or "") != e["host"]:
            raise error(f"{where}: tenant {tenant_id!r} already has it at another host "
                        f"({row.get('login_url')!r}); the pack only updates a portal on "
                        "the same host — fix the pack or the catalog row")
        if row is None:
            store._exec(
                conn,
                "INSERT INTO portal_catalog (source_system, tenant_id, display_name, "
                " login_url, success_pattern, created_by, entities, updated_at) "
                "VALUES (?,?,?,?,?,'seed',?::jsonb,NOW())",
                (slug, tenant_id, e["display_name"], e["login_url"], e["success_pattern"],
                 store._json(e["entities"] or [])))
        elif _differs(row, e):
            store._exec(
                conn,
                "UPDATE portal_catalog SET display_name = ?, login_url = ?, "
                " success_pattern = ?, entities = COALESCE(?::jsonb, entities), "
                " updated_at = NOW() WHERE tenant_id = ? AND source_system = ?",
                (e["display_name"], e["login_url"], e["success_pattern"],
                 store._json(e["entities"]) if e["entities"] is not None else None,
                 tenant_id, slug))
        else:
            continue
        written.append({"source_system": slug, "login_url": e["login_url"],
                        "pack_id": pack_id})
    return len(entries), written


def audit_portal_writes(store, tenant_id: str, written: list[dict]) -> None:
    """After the install COMMITTED: one ``portal_catalog.upsert`` audit per row written."""
    for payload in written:
        logger.info("pack %s wrote portal %s (tenant %s)", payload["pack_id"],
                    payload["source_system"], tenant_id)
        store.audit(event_type=UPSERT_EVENT, actor="seed", tenant_id=tenant_id,
                    payload=dict(payload))


__all__ = ["PORTALS_KEY", "SLUG_PATTERN", "UPSERT_EVENT", "audit_portal_writes",
           "check_portals", "seed_portals"]
