"""Vertical detector — auto-detect industry context from workflow metadata.

Returns the NIST AI RMF profile vertical (finance, hr, cskh, general).
"""
from __future__ import annotations

from typing import Any

# In-code seed + authoritative fail-safe fallback (config-sot P1). This dict is
# BOTH the migration seed source AND the fallback the DB-backed read degrades to
# when the domain store is empty / unreachable — so detection behaviour is
# identical whether the read hits the DB or this constant.
_VERTICAL_KEYWORDS: dict[str, list[str]] = {
    "finance": ["tax", "bank", "reconciliation", "invoice", "payment", "loss_detection", "financial"],
    "hr": ["recruitment", "payroll", "performance_review", "onboarding", "employee", "hiring"],
    "cskh": ["complaint", "customer", "support", "inquiry", "satisfaction", "escalation", "cskh"],
}

# Cache namespace for the unified sot_cache layer. The keyword map rarely changes;
# the layer bounds staleness AND invalidates immediately on an admin domain edit
# (routes_domains._bust_caches → invalidate("verticals")) — no 30s wait.
_CACHE_NAMESPACE = "verticals"
_CACHE_KEY = "keyword_map"


def _load_keyword_map() -> dict[str, list[str]]:
    """Durable read of ``{vertical: [keywords...]}`` from the domain store (SoT).
    FAIL-SAFE: on any error / empty result, fall back to the in-code
    ``_VERTICAL_KEYWORDS`` seed so detection never silently loses a vertical
    (which would mis-route governance to 'general')."""
    result = dict(_VERTICAL_KEYWORDS)
    try:
        from ..domain_registry_store import get_keyword_map
        db_map = get_keyword_map(active_only=True)
        if db_map:
            # Merge over the seed so a DB that only declares a subset never drops
            # a built-in vertical (strict fail-safe: union, seed as floor).
            merged = dict(_VERTICAL_KEYWORDS)
            merged.update({k: list(v) for k, v in db_map.items() if v})
            result = merged
    except Exception:  # noqa: BLE001 - fail-safe: DB unreachable → in-code seed
        result = dict(_VERTICAL_KEYWORDS)
    return result


def _keyword_map() -> dict[str, list[str]]:
    """Return ``{vertical: [keywords...]}`` via the unified sot_cache (L1 in-proc →
    L2 Redis → DB), degrading to a direct DB read when the cache is unavailable."""
    from ..sot_cache import cached_get

    return cached_get(_CACHE_NAMESPACE, _CACHE_KEY, _load_keyword_map)


def reset_cache() -> None:
    """Drop the keyword-map cache (tests / after an admin edit). Delegates to the
    unified sot_cache invalidate so the change is visible immediately on every
    replica (event-based, not TTL-bound)."""
    from ..sot_cache import invalidate

    invalidate(_CACHE_NAMESPACE)


def detect_vertical(
    workflow_metadata: dict[str, Any] | None = None,
    tenant_config: dict[str, Any] | None = None,
    template_name: str = "",
) -> str:
    """Detect vertical from workflow metadata, tenant config, or template name.

    Priority: workflow_metadata.vertical > tenant_config.default_vertical > keyword match > 'general'.

    Reads the keyword/vertical map from the ``domains`` store (source of truth,
    config-sot P1) with a short-TTL cache, falling back to the in-code
    ``_VERTICAL_KEYWORDS`` seed on any DB error — behaviour is identical when the
    seed rows are present.
    """
    keyword_map = _keyword_map()

    # Explicit vertical in workflow metadata
    if workflow_metadata and workflow_metadata.get("vertical"):
        v = workflow_metadata["vertical"].lower()
        if v in keyword_map:
            return v

    # Tenant-level default
    if tenant_config and tenant_config.get("default_vertical"):
        v = tenant_config["default_vertical"].lower()
        if v in keyword_map:
            return v

    # Keyword-based detection from template name + workflow metadata fields
    search_text = template_name.lower()
    if workflow_metadata:
        search_text += " " + " ".join(str(v) for v in workflow_metadata.values() if isinstance(v, str)).lower()

    for vertical, keywords in keyword_map.items():
        if any(kw in search_text for kw in keywords):
            return vertical

    return "general"
