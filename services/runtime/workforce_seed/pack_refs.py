"""The library definitions a worker pack pins (``skill_ref``), for the pack sync's
dependency check (R-3) — per tenant instance (hr-12-fptshop-tenant R-2)."""
from __future__ import annotations

from typing import Any

from . import pack_v2


def skill_refs(document: dict) -> set[tuple[str, str]]:
    """Every ``skill_ref`` ``(skill_id, version)`` anywhere in a worker pack."""
    out: set[tuple[str, str]] = set()

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            ref = value.get("skill_ref")
            if isinstance(ref, dict) and ref.get("skill_id"):
                out.add((str(ref["skill_id"]), str(ref.get("version") or "")))
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(document)
    return out


def tenant_skill_refs(document: dict) -> dict[str, set[tuple[str, str]]]:
    """``tenant`` → its instance's ``skill_ref``s (``instance_view``: ``${tenant.*}`` bound —
    a raw one names no library row, hr-12-fptshop-tenant R-2)."""
    shared, tenants = pack_v2.is_shared(document), pack_v2.deployment_tenants(document, None)
    return {t: skill_refs(pack_v2.instance_view(document, t) if shared else document)
            for t in tenants}
