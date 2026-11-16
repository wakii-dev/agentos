"""TD-0580 — ``workflow.py`` split guard.

``_run_frontier`` (+ ``BARRIER_STEP_TYPES``) moved to ``workflow_frontier`` as a
mixin and the ``${ref}`` resolver helpers to ``workflow_resolve``. The existing
determinism scan (``test_run_workflow_replay``) only walks the ``RunWorkflow``
class in ``workflow.py``, so this file extends the same banned-API scan to the
extracted modules and pins that they stay sandbox-safe (stdlib/temporalio/.refs
imports only) and that ``RunWorkflow`` still owns the moved behaviour.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

_RUNTIME = Path(__file__).resolve().parents[1] / "runtime"
_SPLIT_MODULES = ("workflow_frontier.py", "workflow_resolve.py")
_BANNED_CALLS = {
    ("datetime", "now"), ("datetime", "utcnow"), ("datetime", "today"),
    ("time", "time"), ("time", "sleep"),
    ("random", "random"), ("random", "randint"), ("random", "choice"),
    ("uuid", "uuid4"), ("uuid", "uuid1"),
}
# Sandbox-safe import roots (anything else could drag I/O / non-determinism into
# the Temporal workflow sandbox when workflow.py is re-imported there).
_ALLOWED_IMPORT_ROOTS = {"__future__", "asyncio", "json", "logging", "re", "typing",
                         "operator", "temporalio"}
# ``map_step`` (teach-recorded R-7): the frontier binds a map's collect step through it;
# its MODULE-LEVEL imports are stdlib only — pinned in test_teach_rec_map_compile.
# ``reject_steps`` (#2149): pure stdlib (typing only) — the frontier's on_reject_steps rule.
_ALLOWED_RELATIVE = {"refs", "map_step", "reject_steps"}


@pytest.mark.parametrize("fname", _SPLIT_MODULES)
def test_split_module_has_no_nondeterministic_calls(fname: str) -> None:
    tree = ast.parse((_RUNTIME / fname).read_text(encoding="utf-8"))
    bad = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            base = node.func.value
            base_name = base.id if isinstance(base, ast.Name) else (
                base.attr if isinstance(base, ast.Attribute) else "")
            if (base_name, node.func.attr) in _BANNED_CALLS:
                bad.append(f"{base_name}.{node.func.attr} (line {node.lineno})")
    assert not bad, f"{fname}: non-deterministic calls {bad}"


@pytest.mark.parametrize("fname", _SPLIT_MODULES)
def test_split_module_imports_are_sandbox_safe(fname: str) -> None:
    tree = ast.parse((_RUNTIME / fname).read_text(encoding="utf-8"))
    bad = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            bad += [a.name for a in node.names if a.name.split(".")[0] not in _ALLOWED_IMPORT_ROOTS]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                if (node.module or "") not in _ALLOWED_RELATIVE:
                    bad.append("." * node.level + (node.module or ""))
            elif (node.module or "").split(".")[0] not in _ALLOWED_IMPORT_ROOTS:
                bad.append(node.module or "")
    assert not bad, f"{fname}: imports outside the sandbox-safe set: {bad}"


def test_run_workflow_inherits_frontier_and_reexports_helpers() -> None:
    from services.runtime import workflow, workflow_frontier, workflow_resolve

    assert workflow.RunWorkflow._run_frontier is workflow_frontier.FrontierSchedulerMixin._run_frontier
    assert workflow.BARRIER_STEP_TYPES is workflow_frontier.BARRIER_STEP_TYPES
    for name in ("_lookup", "_resolve", "_resolve_amount", "_legacy_eval_guard", "_json_safe"):
        assert getattr(workflow, name) is getattr(workflow_resolve, name), name
    # _execute_step stays on RunWorkflow (it references workflow.py's activities).
    assert "_execute_step" in workflow.RunWorkflow.__dict__
