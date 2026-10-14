"""Tests for cross-domain dependency resolver."""
from __future__ import annotations

import pytest

from services.runtime.cross_domain.dependency_resolver import (
    CyclicDependencyError,
    DependencyResolver,
)


class TestDependencyResolver:
    def test_no_dependencies_single_group(self) -> None:
        steps = [
            {"id": "a"},
            {"id": "b"},
            {"id": "c"},
        ]
        resolver = DependencyResolver(steps)
        groups = resolver.resolve()
        assert len(groups) == 1
        assert set(groups[0]) == {"a", "b", "c"}

    def test_linear_chain(self) -> None:
        steps = [
            {"id": "a"},
            {"id": "b", "depends_on": ["a"]},
            {"id": "c", "depends_on": ["b"]},
        ]
        resolver = DependencyResolver(steps)
        groups = resolver.resolve()
        assert len(groups) == 3
        assert groups[0] == ["a"]
        assert groups[1] == ["b"]
        assert groups[2] == ["c"]

    def test_parallel_then_aggregate(self) -> None:
        """Three parallel steps feeding into one aggregate."""
        steps = [
            {"id": "tax"},
            {"id": "bank"},
            {"id": "revenue"},
            {"id": "aggregate", "depends_on": ["tax", "bank", "revenue"]},
        ]
        resolver = DependencyResolver(steps)
        groups = resolver.resolve()
        assert len(groups) == 2
        assert set(groups[0]) == {"tax", "bank", "revenue"}
        assert groups[1] == ["aggregate"]

    def test_diamond_dependency(self) -> None:
        steps = [
            {"id": "start"},
            {"id": "left", "depends_on": ["start"]},
            {"id": "right", "depends_on": ["start"]},
            {"id": "end", "depends_on": ["left", "right"]},
        ]
        resolver = DependencyResolver(steps)
        groups = resolver.resolve()
        assert len(groups) == 3
        assert groups[0] == ["start"]
        assert set(groups[1]) == {"left", "right"}
        assert groups[2] == ["end"]

    def test_cyclic_dependency_raises(self) -> None:
        steps = [
            {"id": "a", "depends_on": ["b"]},
            {"id": "b", "depends_on": ["a"]},
        ]
        resolver = DependencyResolver(steps)
        with pytest.raises(CyclicDependencyError):
            resolver.resolve()

    def test_three_node_cycle(self) -> None:
        steps = [
            {"id": "a", "depends_on": ["c"]},
            {"id": "b", "depends_on": ["a"]},
            {"id": "c", "depends_on": ["b"]},
        ]
        resolver = DependencyResolver(steps)
        with pytest.raises(CyclicDependencyError):
            resolver.resolve()

    def test_can_parallelize(self) -> None:
        steps = [
            {"id": "a"},
            {"id": "b"},
            {"id": "c", "depends_on": ["a"]},
        ]
        resolver = DependencyResolver(steps)
        assert resolver.can_parallelize("a", "b") is True
        assert resolver.can_parallelize("a", "c") is False

    def test_get_execution_plan(self) -> None:
        steps = [
            {"id": "a"},
            {"id": "b"},
            {"id": "c", "depends_on": ["a", "b"]},
        ]
        resolver = DependencyResolver(steps)
        plan = resolver.get_execution_plan()
        assert len(plan) == 2
        assert plan[0]["parallel"] is True
        assert plan[1]["parallel"] is False

    def test_ignores_unknown_dependencies(self) -> None:
        """Dependencies referencing non-existent steps are ignored."""
        steps = [
            {"id": "a", "depends_on": ["nonexistent"]},
            {"id": "b"},
        ]
        resolver = DependencyResolver(steps)
        groups = resolver.resolve()
        # Both should be in first group since 'nonexistent' is not in steps
        assert len(groups) == 1
        assert set(groups[0]) == {"a", "b"}
