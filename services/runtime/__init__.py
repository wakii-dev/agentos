"""HO AgentOS workflow runtime.

Architecture:
- `dsl.py` parses workflow DSL JSON into pydantic models.
- `executor.py` runs a parsed workflow step-by-step.
- `activities/` contains domain activity handlers.
- `store.py` persists runs / approvals / audit events to PostgreSQL (psycopg, sync).
- `bus.py` is an in-process signal/wait bus mimicking Temporal signals for approvals.

In production the executor is replaced by a Temporal worker (`worker.py`) that
registers the same activities. The activities themselves are pure functions so
they work in either mode.

The re-exports below are LAZY (PEP 562, same pattern as ``specs/__init__``). The
Temporal workflow sandbox re-imports every non-passthrough module for EACH workflow
run; an eager ``from .store import Store`` here made every run re-import
``executor`` + ``store`` + the whole ``psycopg`` package inside the sandbox, and
those copies are never freed (worker OOM, factory D-6). Importing this package must
stay free of I/O libraries: ``test_runtime_package_import_is_light`` pins it.
"""
from __future__ import annotations

_EXPORTS = {
    "WorkflowDefinition": "dsl",
    "parse_workflow": "dsl",
    "load_workflow": "dsl",
    "Executor": "executor",
    "RunStatus": "executor",
    "Store": "store",
}


def __getattr__(name: str):  # PEP 562 — resolved on first access, never at import
    module = _EXPORTS.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    from importlib import import_module

    return getattr(import_module(f".{module}", __name__), name)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(_EXPORTS))


__all__ = sorted(_EXPORTS)
