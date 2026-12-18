"""Operation registry (skill-fidelity spec, R-03).

Importing this package registers all first-class operation kinds. The interpreter
dispatches by ``kind`` via :func:`get`, fail-closed on unknown kinds (never falls
back to the legacy ``activities/tax.py`` path).
"""

from __future__ import annotations

from .base import (
    OpContext,
    OperationError,
    OperationFn,
    ReportArtifact,
    UnknownOperationKind,
    get,
    known_kinds,
    register,
)

# Import side-effect: each module registers its executor.
from . import (  # noqa: E402,F401
    merge,
    transform,
    reconcile,
    detect,
    report,
    fetch,
    aggregate,
    llm_generate,
    derive_column,
    pivot,
    unpivot,
    agentic_enrich,
    extract,
    read_ref,
    write_ref,
    file_protection,
    interval_continuity,
    comment_staleness,
    requester_version,
    actor_readiness,
    target_readiness,
    path_template_lookup,
    plan_time_slices,
    ui_issue_check,
    clock_now,
)
from .fetch import FetchNotAvailable  # noqa: E402
from .llm_generate import CostBudgetExceeded  # noqa: E402

__all__ = [
    "OpContext",
    "OperationError",
    "OperationFn",
    "ReportArtifact",
    "UnknownOperationKind",
    "FetchNotAvailable",
    "CostBudgetExceeded",
    "get",
    "known_kinds",
    "register",
]
