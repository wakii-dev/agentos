"""HO AgentOps workflow runtime.

Architecture:
- `dsl.py` parses workflow DSL JSON into pydantic models.
- `executor.py` runs a parsed workflow step-by-step.
- `activities/` contains domain activity handlers.
- `store.py` persists runs / approvals / audit events to PostgreSQL (psycopg, sync).
- `bus.py` is an in-process signal/wait bus mimicking Temporal signals for approvals.

In production the executor is replaced by a Temporal worker (`worker.py`) that
registers the same activities. The activities themselves are pure functions so
they work in either mode.
"""
from .dsl import WorkflowDefinition, parse_workflow, load_workflow
from .executor import Executor, RunStatus
from .store import Store

__all__ = [
    "WorkflowDefinition",
    "parse_workflow",
    "load_workflow",
    "Executor",
    "RunStatus",
    "Store",
]
