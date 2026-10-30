"""Every workflow the worker registers must pass Temporal's sandbox validation.

E2E-2 (kind): the wave-3 ``IntentCoverageWorkflow`` crash-looped the worker at boot
(``Failed validating workflow IntentCoverageWorkflow`` — the sandbox re-imports the
workflow module, which ran ``services/runtime/intent/__init__`` → gateway → metrics →
``prometheus_client`` → restricted ``urllib``). No test built the sandbox, so unit
tests were green while the worker could not start. This runs the SAME check the
``Worker`` constructor runs (``SandboxedWorkflowRunner.prepare_workflow``) for every
class in the worker's ``workflows=[…]`` list, so a non-deterministic import reachable
from a workflow module fails here instead of on the cluster.
"""
from __future__ import annotations

import asyncio
import re
from pathlib import Path

import pytest
from temporalio import workflow
from temporalio.worker.workflow_sandbox import SandboxedWorkflowRunner

WORKER = Path(__file__).resolve().parents[1] / "runtime" / "worker.py"


def _registered_workflows() -> list[type]:
    from services.runtime.intent.coverage_workflow import COVERAGE_WORKFLOWS
    from services.runtime.intent.reeval_workflow import REEVAL_WORKFLOWS
    from services.runtime.kb_derive_workflow import KB_DERIVE_WORKFLOWS
    from services.runtime.kb_sync_workflow import KB_SYNC_WORKFLOWS
    from services.runtime.triggers.workflows import TRIGGER_WORKFLOWS
    from services.runtime.workflow import RunWorkflow, ScheduledRunWorkflow

    extra = []
    for name in ("RESOLUTION_WORKFLOWS", "KB_INGEST_WORKFLOWS", "KB_LIFECYCLE_WORKFLOWS",
                 "VENDOR_OAUTH_WORKFLOWS"):
        extra += list(_import_list(name))
    return [RunWorkflow, ScheduledRunWorkflow, *extra, *KB_SYNC_WORKFLOWS,
            *KB_DERIVE_WORKFLOWS, *TRIGGER_WORKFLOWS, *COVERAGE_WORKFLOWS,
            *REEVAL_WORKFLOWS]


def _import_list(name: str) -> list[type]:
    """Resolve a ``from .x import NAME`` inside ``worker.main`` to its list."""
    src = WORKER.read_text(encoding="utf-8")
    m = re.search(rf"from \.([\w.]+) import [^\n]*\b{name}\b", src)
    assert m, f"worker.py no longer imports {name}"
    mod = __import__(f"services.runtime.{m.group(1)}", fromlist=[name])
    return getattr(mod, name)


def test_the_list_covers_every_workflow_group_the_worker_registers():
    src = WORKER.read_text(encoding="utf-8")
    block = re.search(r"workflows=\[(.*?)\]", src, re.S).group(1)
    groups = set(re.findall(r"\*?([A-Z][A-Za-z_]+)", block))
    assert groups == {"RunWorkflow", "ScheduledRunWorkflow", "RESOLUTION_WORKFLOWS",
                      "KB_INGEST_WORKFLOWS", "KB_SYNC_WORKFLOWS", "KB_DERIVE_WORKFLOWS",
                      "TRIGGER_WORKFLOWS", "COVERAGE_WORKFLOWS", "REEVAL_WORKFLOWS",
                      "KB_LIFECYCLE_WORKFLOWS", "VENDOR_OAUTH_WORKFLOWS"}, (
        "worker registers a new workflow group — add it to _registered_workflows")


@pytest.mark.parametrize("cls", _registered_workflows(), ids=lambda c: c.__name__)
def test_workflow_passes_sandbox_validation(cls):
    defn = workflow._Definition.must_from_class(cls)

    async def prepare() -> None:  # the runner needs a running loop, as in Worker()
        SandboxedWorkflowRunner().prepare_workflow(defn)

    asyncio.run(prepare())
