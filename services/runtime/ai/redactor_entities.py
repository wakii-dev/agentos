"""Non-PII entity gazetteer for the redactor (Security component, W3-fix2 OQ-1).

Company/tenant brands ("FPT Shop", "Long Châu"), company programs and service names
("Reset Password Email") and Vietnamese provinces/cities ("Hà Nội", "Nghệ An") are
Title-Case multi-word spans, so the redactor's regex (and the English NER) take them for
person names. Masking them is not privacy — it removes the routing / retrieval key.

ONE data-driven allowlist, three sources, no names in code:

* ``redactor_non_pii_entities.json`` (next to this module, versioned, reviewed) —
  ``places`` (province-level units ⊇ ``entity_seed_admin_area.BOOTSTRAP_CATALOG``, test
  asserted) and ``programs_brands``;
* the **tenant registry** (``tenants.display_name`` + the ``·``-separated parts of
  ``sub_label``: "FRT · Long Châu" → "Long Châu"), cached in the SECURITY ``redaction``
  namespace of ``sot_cache``.

The rule is tight on purpose (a too-wide allowlist leaks real people):

1. the WHOLE recognised span must equal an entry — "Nguyễn Hà Nội" still masks;
2. entries have ≥ 2 words (``MIN_ENTITY_WORDS``; one-word brands/toponyms collide with
   given names: "Long", "An", "Bình");
3. a span WITH diacritics is compared accent-sensitively ("Bảo Hồng" ≠ "Báo Hồng",
   "Thu Đức" ≠ "Thủ Đức"); a span typed without diacritics is compared folded;
4. ONE optional leading administrative word (``unit_prefixes``: "Tỉnh Nghệ An").

Failure direction: an unreadable tenant registry yields NO tenant names (more masking,
the safe direction, with a warning). A missing or corrupt data file RAISES — it is a
deploy bug, and the redactor must not run believing an allowlist is active.
"""
from __future__ import annotations

import json
import logging
import unicodedata
from functools import lru_cache
from pathlib import Path

from ._vn_lexicon import _ANY_DIACRITIC, _fold

logger = logging.getLogger(__name__)

DATA_FILE = Path(__file__).with_name("redactor_non_pii_entities.json")
MIN_ENTITY_WORDS = 2
CACHE_NAMESPACE = "redaction"
_CACHE_KEY = "non_pii_tenant_names"


def _norm(text: str) -> str:
    """Accent-preserving key: NFC, lower case, single spaces."""
    return " ".join(unicodedata.normalize("NFC", text or "").lower().split())


def _keys(entries) -> tuple[frozenset[str], frozenset[str]]:
    """``(accented, folded)`` key sets of the ≥2-word entries."""
    kept = [e for e in entries if len(str(e).split()) >= MIN_ENTITY_WORDS]
    return frozenset(_norm(e) for e in kept), frozenset(_fold(e).strip() for e in kept)


@lru_cache(maxsize=1)
def _static() -> tuple[frozenset[str], frozenset[str], tuple[str, ...], str]:
    data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    entries = [*data["places"]["entries"], *data["programs_brands"]["entries"]]
    accented, folded = _keys(entries)
    prefixes = tuple(sorted({_norm(p) for p in data["unit_prefixes"]}, key=len, reverse=True))
    return accented, folded, prefixes, str(data["version"])


def data_version() -> str:
    return _static()[3]


def _tenant_entries() -> list[str]:
    from services.runtime.tenant_registry import list_tenants

    out: list[str] = []
    for t in list_tenants(active_only=False):
        out.append(str(t.get("display_name") or ""))
        out.extend(part.strip() for part in str(t.get("sub_label") or "").split("·"))
    return [e for e in out if e]


def tenant_names() -> list[str]:
    """Tenant brand names from the registry (cached); ``[]`` when unreadable (= more
    masking, the safe direction)."""
    try:
        from services.runtime.sot_cache import cached_get

        return list(cached_get(CACHE_NAMESPACE, _CACHE_KEY, _tenant_entries))
    except Exception:  # noqa: BLE001 - fail-closed: no tenant names ⇒ they stay masked
        logger.warning("tenant registry unreadable; tenant brand names stay masked")
        return []


def _candidates(span: str, prefixes: tuple[str, ...]) -> list[str]:
    s = _norm(span)
    out = [s]
    for p in prefixes:
        if s.startswith(p + " ") and len(s) > len(p) + 1:
            out.append(s[len(p) + 1:])
            break
    return out


def is_non_pii_entity(span: str) -> bool:
    """True iff the WHOLE ``span`` is a listed brand / program / place / tenant name."""
    if not span or len(span.split()) < MIN_ENTITY_WORDS:
        return False
    accented, folded, prefixes, _ = _static()
    t_acc, t_fold = _keys(tenant_names())
    accented, folded = accented | t_acc, folded | t_fold
    folded_prefixes = tuple(_fold(p) for p in prefixes)
    if _ANY_DIACRITIC.search(span):
        return any(c in accented for c in _candidates(span, prefixes)
                   if len(c.split()) >= MIN_ENTITY_WORDS)
    return any(c in folded for c in _candidates(_fold(span), folded_prefixes)
               if len(c.split()) >= MIN_ENTITY_WORDS)


__all__ = ["DATA_FILE", "MIN_ENTITY_WORDS", "data_version", "is_non_pii_entity",
           "tenant_names"]
