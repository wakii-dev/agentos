"""Attribute registry: the controlled vocabulary for ``kb_fact.attribute_key``
(spec ``kb-entity-layer`` R-3, T-3; harness component **Context** — ground the
free-text ``kb_fact.attribute`` in a checked vocab instead of model-named columns).

Two things live here, both DETERMINISTIC (no LLM — an LLM naming attributes is the
very defect this closes, spec Context):

* **the registry** — ``kb_attribute_registry`` rows (``key`` + label + value_type +
  unit hint), seeded from the tracked fixture ``attribute_registry.fixture.json`` so
  a fresh DB carries the proven vocab. ``seed_registry`` is idempotent and shared by
  the migration (seed-on-boot) and the normalize backfill;
* **the synonym map** — ``fold(free_attribute) -> key``. Built from the fixture's
  ``synonyms`` PLUS ``fold(key) -> key`` for every registry key, so an attribute that
  is already a canonical key maps to itself. Folding reuses the ONE authority
  :func:`services.runtime.ai.kb_scope.fold` (lower + strip diacritics + đ→d + collapse
  whitespace), the same fold the DB generated column ``kb_entity.name_folded`` mirrors
  — so DB and Python never disagree on identity.

:func:`map_attribute` is the single mapping entry point; it NEVER invents a key —
an unknown attribute returns ``None`` and the caller leaves the fact unmapped (and
therefore unserved), rather than guessing.
"""
from __future__ import annotations

import functools
import json
import logging
import pathlib
from typing import Any

from services.runtime.ai.kb_scope import fold

logger = logging.getLogger(__name__)

#: Tracked fixture — the single source for both the DB seed and the code fallback,
#: mirroring the guard ``default_policy.json`` pattern.
FIXTURE_PATH = pathlib.Path(__file__).with_name("attribute_registry.fixture.json")

#: ``kb_attribute_registry.status`` vocabulary.
REGISTRY_STATUSES = ("active", "deprecated")


@functools.lru_cache(maxsize=1)
def load_registry_fixture() -> dict[str, Any]:
    """Parse the tracked fixture once. Fail-loud on a broken fixture (a silently
    empty registry would quarantine every fact)."""
    data = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    registry = data.get("registry")
    synonyms = data.get("synonyms")
    if not isinstance(registry, list) or not registry:
        raise ValueError(f"attribute registry fixture {FIXTURE_PATH} has no 'registry' list")
    if not isinstance(synonyms, dict):
        raise ValueError(f"attribute registry fixture {FIXTURE_PATH} has no 'synonyms' object")
    keys = {str(r["key"]) for r in registry}
    bad = sorted(v for v in synonyms.values() if v not in keys)
    if bad:
        raise ValueError(
            f"attribute registry fixture {FIXTURE_PATH}: synonyms point at non-registry "
            f"keys {bad} — every synonym target must be a registry key")
    return {"registry": registry, "synonyms": synonyms}


def registry_rows() -> list[dict[str, Any]]:
    """The curated registry entries (key, label, value_type, unit_hint)."""
    return list(load_registry_fixture()["registry"])


@functools.lru_cache(maxsize=1)
def synonym_map() -> dict[str, str]:
    """``folded free-attribute -> registry key``.

    Seeded with ``fold(key) -> key`` for every registry key (so a canonical
    attribute maps to itself) then overlaid with the fixture's explicit synonyms.
    All keys are folded, so :func:`map_attribute` is a pure dictionary lookup.
    """
    fixture = load_registry_fixture()
    out: dict[str, str] = {}
    for row in fixture["registry"]:
        key = str(row["key"])
        out[fold(key)] = key
    for raw, key in fixture["synonyms"].items():
        out[fold(raw)] = str(key)
    return out


def map_attribute(attribute: str) -> str | None:
    """Deterministically map a free-text ``kb_fact.attribute`` to a registry key.

    Returns the key, or ``None`` when the attribute is not in the vocab (the caller
    must leave such a fact unmapped — never guess a key). Folded, so diacritics /
    case / whitespace variants of a known attribute still resolve.
    """
    if not attribute:
        return None
    return synonym_map().get(fold(attribute))


def seed_registry(conn: Any) -> int:
    """Upsert the fixture rows into ``kb_attribute_registry`` (idempotent).

    Shared by the ``kb_entity_layer`` migration (seed-on-boot) and the normalize
    backfill. ``ON CONFLICT (key) DO UPDATE`` refreshes label/value_type/unit_hint
    from the tracked fixture (git is the edit surface), never clobbering ``status``
    (an admin may deprecate a key). Caller commits. Returns rows seeded.
    """
    rows = registry_rows()
    with conn.cursor() as cur:
        for row in rows:
            cur.execute(
                "INSERT INTO kb_attribute_registry (key, label, value_type, unit_hint, status) "
                "VALUES (%(key)s, %(label)s, %(vtype)s, %(unit)s, 'active') "
                "ON CONFLICT (key) DO UPDATE SET label = EXCLUDED.label, "
                "    value_type = EXCLUDED.value_type, unit_hint = EXCLUDED.unit_hint",
                {"key": str(row["key"]), "label": str(row.get("label") or ""),
                 "vtype": str(row.get("value_type") or "text"),
                 "unit": str(row.get("unit_hint") or "")},
            )
    return len(rows)


__all__ = [
    "FIXTURE_PATH", "REGISTRY_STATUSES", "load_registry_fixture", "map_attribute",
    "registry_rows", "seed_registry", "synonym_map",
]
