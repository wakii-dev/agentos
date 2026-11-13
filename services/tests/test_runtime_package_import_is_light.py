"""AD-S5-5 (D-6, worker OOM): the Temporal workflow sandbox import tree carries no I/O stack.

temporalio's ``SandboxedWorkflowRunner`` re-imports every non-passthrough module for EACH
workflow run and those copies are never freed. The eager ``services/runtime/__init__``
(``from .store import Store``) dragged ``executor`` + ``store`` + the whole ``psycopg``
package into every run's sandbox: ≈6 MB per workflow start on kind until OOMKilled
(``docs/_handoff/digital-worker-factory-s5-oom.md``). Red when the eager re-exports return.
"""
from __future__ import annotations

import subprocess
import sys

_FORBIDDEN = ("psycopg", "services.runtime.store", "services.runtime.executor")


def _loaded_after(stmt: str) -> list[str]:
    code = (f"import sys; {stmt}; "
            f"print(','.join(m for m in {_FORBIDDEN!r} if m in sys.modules))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         check=True)
    return [m for m in out.stdout.strip().split(",") if m]


def test_runtime_package_import_is_light():
    assert _loaded_after("import services.runtime") == []


def test_workflow_modules_do_not_pull_the_io_stack():
    """Every workflow module the sandbox loads per run (``worker.py`` registers them)."""
    modules = ("workflow", "triggers.workflows", "intent.coverage_workflow",
               "intent.reeval_workflow", "kb_derive_workflow", "kb_ingest_workflow",
               "kb_sync_workflow", "resolution_workflow")  # every @workflow.defn module
    assert _loaded_after("; ".join(f"import services.runtime.{m}" for m in modules)) == []


def test_lazy_reexports_still_resolve():
    import services.runtime as rt
    from services.runtime.dsl import parse_workflow
    from services.runtime.executor import Executor, RunStatus
    from services.runtime.store import Store

    assert rt.Store is Store and rt.Executor is Executor and rt.RunStatus is RunStatus
    assert rt.parse_workflow is parse_workflow and callable(rt.load_workflow)
    assert {"Store", "Executor", "WorkflowDefinition"} <= set(dir(rt))
    assert sorted(rt.__all__) == sorted(["WorkflowDefinition", "parse_workflow",
                                         "load_workflow", "Executor", "RunStatus", "Store"])
