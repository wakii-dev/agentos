"""Tests for cross-domain entity resolver."""
from __future__ import annotations

from services.runtime.cross_domain.contracts import EntityRef
from services.runtime.cross_domain.entity_resolver import EntityResolver


class TestEntityResolver:
    def test_register_and_resolve_exact(self) -> None:
        resolver = EntityResolver()
        ref = EntityRef(
            entity_type="customer",
            entity_id="CUST-001",
            source_domain="tax",
            tenant_id="t1",
        )
        resolver.register(ref)
        results = resolver.resolve_exact("CUST-001", "customer", tenant_id="t1")
        assert len(results) == 1
        assert results[0].entity_id == "CUST-001"

    def test_resolve_exact_by_alias(self) -> None:
        resolver = EntityResolver()
        ref = EntityRef(
            entity_type="customer",
            entity_id="CUST-001",
            source_domain="tax",
            tenant_id="t1",
            aliases=["C001", "CUSTOMER_1"],
        )
        resolver.register(ref)
        results = resolver.resolve_exact("C001", "customer", tenant_id="t1")
        assert len(results) == 1

    def test_resolve_exact_not_found(self) -> None:
        resolver = EntityResolver()
        results = resolver.resolve_exact("NONEXIST", "customer", tenant_id="t1")
        assert results == []

    def test_resolve_fuzzy(self) -> None:
        resolver = EntityResolver(fuzzy_threshold=0.7)
        ref = EntityRef(
            entity_type="merchant",
            entity_id="FPTShop_HQ",
            source_domain="revenue",
            tenant_id="t1",
        )
        resolver.register(ref)
        results = resolver.resolve_fuzzy("FPTShop_HQ_Main", "merchant", tenant_id="t1")
        assert len(results) >= 1
        assert results[0][1] >= 0.7  # confidence

    def test_resolve_fuzzy_below_threshold(self) -> None:
        resolver = EntityResolver(fuzzy_threshold=0.95)
        ref = EntityRef(
            entity_type="merchant",
            entity_id="ABC",
            source_domain="tax",
            tenant_id="t1",
        )
        resolver.register(ref)
        results = resolver.resolve_fuzzy("XYZ_COMPLETELY_DIFFERENT", "merchant", tenant_id="t1")
        assert results == []

    def test_resolve_tries_exact_then_fuzzy(self) -> None:
        resolver = EntityResolver(fuzzy_threshold=0.7)
        ref = EntityRef(
            entity_type="employee",
            entity_id="EMP-100",
            source_domain="hr",
            tenant_id="t1",
            aliases=["E100"],
        )
        resolver.register(ref)
        # Exact match
        results = resolver.resolve("EMP-100", "employee", tenant_id="t1")
        assert len(results) == 1
        # Fuzzy fallback
        results = resolver.resolve("EMP-10", "employee", tenant_id="t1")
        assert len(results) >= 1

    def test_tenant_isolation(self) -> None:
        resolver = EntityResolver()
        ref_t1 = EntityRef(entity_type="customer", entity_id="C1", source_domain="tax", tenant_id="t1")
        ref_t2 = EntityRef(entity_type="customer", entity_id="C1", source_domain="tax", tenant_id="t2")
        resolver.register(ref_t1)
        resolver.register(ref_t2)
        results_t1 = resolver.resolve_exact("C1", "customer", tenant_id="t1")
        results_t2 = resolver.resolve_exact("C1", "customer", tenant_id="t2")
        assert len(results_t1) == 1
        assert results_t1[0].tenant_id == "t1"
        assert len(results_t2) == 1
        assert results_t2[0].tenant_id == "t2"

    def test_link_entities(self) -> None:
        resolver = EntityResolver()
        refs = [
            EntityRef(entity_type="merchant", entity_id="M1", source_domain="tax", tenant_id="t1"),
            EntityRef(entity_type="merchant", entity_id="M1", source_domain="bank", tenant_id="t1"),
            EntityRef(entity_type="merchant", entity_id="M2", source_domain="revenue", tenant_id="t1"),
        ]
        groups = resolver.link_entities(refs)
        assert "M1" in groups
        assert len(groups["M1"]) == 2
        assert "M2" in groups
        assert len(groups["M2"]) == 1

    def test_stats(self) -> None:
        resolver = EntityResolver()
        resolver.register(EntityRef(entity_type="customer", entity_id="C1", source_domain="tax", tenant_id="t1"))
        resolver.register(EntityRef(entity_type="merchant", entity_id="M1", source_domain="bank", tenant_id="t1"))
        stats = resolver.stats()
        assert stats["total_entities"] == 2
        assert stats["entity_types"] == 2
