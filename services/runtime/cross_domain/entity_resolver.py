"""Entity resolution layer — resolves identities across domain records.

Supports deterministic matching (exact ID) and fuzzy fallback (name similarity).
Per-tenant scoping ensures isolation.
"""
from __future__ import annotations

from difflib import SequenceMatcher
from typing import Any

from services.runtime.cross_domain.contracts import EntityRef


class EntityResolver:
    """Resolves entities across domains with deterministic + fuzzy matching."""

    def __init__(self, *, fuzzy_threshold: float = 0.85) -> None:
        self._fuzzy_threshold = fuzzy_threshold
        # Index: (tenant_id, entity_type) -> list[EntityRef]
        self._index: dict[tuple[str, str], list[EntityRef]] = {}

    def register(self, ref: EntityRef) -> None:
        """Register an entity reference in the resolver index."""
        key = (ref.tenant_id, ref.entity_type)
        if key not in self._index:
            self._index[key] = []
        self._index[key].append(ref)

    def resolve_exact(
        self, entity_id: str, entity_type: str, *, tenant_id: str = ""
    ) -> list[EntityRef]:
        """Deterministic resolution — exact ID match across domains."""
        key = (tenant_id, entity_type)
        candidates = self._index.get(key, [])
        results = []
        for ref in candidates:
            if ref.entity_id == entity_id or entity_id in ref.aliases:
                results.append(ref)
        return results

    def resolve_fuzzy(
        self, search_value: str, entity_type: str, *, tenant_id: str = ""
    ) -> list[tuple[EntityRef, float]]:
        """Fuzzy resolution — name/value similarity matching.

        Returns list of (EntityRef, confidence_score) above threshold.
        """
        key = (tenant_id, entity_type)
        candidates = self._index.get(key, [])
        results: list[tuple[EntityRef, float]] = []
        for ref in candidates:
            # Compare against entity_id and aliases
            best_score = SequenceMatcher(None, search_value, ref.entity_id).ratio()
            for alias in ref.aliases:
                score = SequenceMatcher(None, search_value, alias).ratio()
                best_score = max(best_score, score)
            if best_score >= self._fuzzy_threshold:
                results.append((ref, best_score))
        results.sort(key=lambda x: x[1], reverse=True)
        return results

    def resolve(
        self, entity_id: str, entity_type: str, *, tenant_id: str = ""
    ) -> list[EntityRef]:
        """Resolve entity: try exact first, fall back to fuzzy."""
        exact = self.resolve_exact(entity_id, entity_type, tenant_id=tenant_id)
        if exact:
            return exact
        fuzzy = self.resolve_fuzzy(entity_id, entity_type, tenant_id=tenant_id)
        return [ref for ref, _ in fuzzy]

    def link_entities(self, refs: list[EntityRef]) -> dict[str, list[EntityRef]]:
        """Group entity refs by resolved identity across domains.

        Returns dict mapping canonical entity_id -> list of refs from different domains.
        """
        groups: dict[str, list[EntityRef]] = {}
        for ref in refs:
            # Use first entity_id as canonical key
            canonical = ref.entity_id
            # Check if this entity already exists under a different key
            found = False
            for key, group in groups.items():
                for existing in group:
                    if (
                        existing.entity_id == ref.entity_id
                        or ref.entity_id in existing.aliases
                        or existing.entity_id in ref.aliases
                    ):
                        group.append(ref)
                        found = True
                        break
                if found:
                    break
            if not found:
                groups[canonical] = [ref]
        return groups

    def stats(self) -> dict[str, Any]:
        """Return resolver statistics."""
        total = sum(len(v) for v in self._index.values())
        return {
            "total_entities": total,
            "entity_types": len(self._index),
            "tenants": len({k[0] for k in self._index}),
        }
