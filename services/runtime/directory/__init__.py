"""People directory — "who approves for whom", resolved from real sources.

Small on purpose: the only question this package answers today is
:func:`~services.runtime.directory.manager_lookup.resolve_manager`. It exists as a
package rather than a loose module because the manager lookup is the first of a
family (org chart, delegate-while-away, deputy) that must share ONE resolution
order and ONE provenance record, instead of each caller inventing its own.
"""
from __future__ import annotations

from .manager_lookup import (
    MANAGER_SOURCES,
    ManagerNotFound,
    ManagerRef,
    resolve_manager,
)

__all__ = [
    "MANAGER_SOURCES",
    "ManagerNotFound",
    "ManagerRef",
    "resolve_manager",
]
