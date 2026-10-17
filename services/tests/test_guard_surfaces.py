"""T-6 contract — every conversational surface runs the ONE platform guard (R-1).

Harness-first §1.4 / spec R-1: topic safety lives in a single module every
conversational surface calls, never a per-surface filter. This test makes that
machine-checkable so a NEW surface cannot silently skip it: it enumerates
``guard.CONVERSATIONAL_SURFACES`` (the registry) and asserts, via a small AST walk
(so a mention in a comment/string never counts), that each entry module actually
CALLS ``guard.check_input`` — and that each surface's engine also calls
``check_output`` (R-4). No DB / model needed; this is pure source inspection, the
same grep/AST posture as the other ``*_guard`` conformance tests in the repo.
"""
from __future__ import annotations

import ast
import importlib
import inspect

import pytest

from services.runtime.ai.guard import CONVERSATIONAL_SURFACES

#: Where the OUTPUT guard (R-4) is called for each surface. For KB the call lives
#: in the progressive-streaming compute (``kb_answer_stages.compose`` delegates to
#: ``kb_answer_progressive`` via ``yield from``, T-14); for the builder it is the
#: ``chat_worker_guard`` adapter that owns check_input too; for Cowork it is the
#: ``surface_cowork`` adapter, which guards both directions of a ``POST /chat``
#: turn (T-16 / R-17).
OUTPUT_GUARD_MODULES = {
    "kb_chat": "services.runtime.ai.kb_answer_progressive",
    "teams_chat": "services.runtime.ai.chat_worker_guard",
    "cowork": "services.runtime.ai.surface_cowork",
}


def _calls(module, func_name: str) -> bool:
    """True iff ``module``'s source has a real CALL to ``func_name`` (``name(...)``
    or ``obj.name(...)``) — an AST walk, so an import line, comment or docstring
    mention does not satisfy it."""
    tree = ast.parse(inspect.getsource(module))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        if isinstance(fn, ast.Name) and fn.id == func_name:
            return True
        if isinstance(fn, ast.Attribute) and fn.attr == func_name:
            return True
    return False


def test_registry_shape():
    """The registry is non-empty and covers the surfaces the spec names (KB chat +
    the team-building assistant), each pointing at an importable module."""
    assert CONVERSATIONAL_SURFACES, "at least one conversational surface must be registered"
    assert {"kb_chat", "teams_chat"} <= set(CONVERSATIONAL_SURFACES)
    for module_path in CONVERSATIONAL_SURFACES.values():
        importlib.import_module(module_path)  # raises if the path is wrong


@pytest.mark.parametrize("surface,module_path", sorted(CONVERSATIONAL_SURFACES.items()))
def test_entry_module_calls_check_input(surface, module_path):
    """R-1/R-3: every registered conversational surface runs the input guard."""
    module = importlib.import_module(module_path)
    assert _calls(module, "check_input"), (
        f"surface {surface!r} ({module_path}) must call guard.check_input — topic "
        "safety is ONE shared layer every conversational surface calls, not a "
        "per-surface filter (R-1)")


@pytest.mark.parametrize("surface,module_path", sorted(OUTPUT_GUARD_MODULES.items()))
def test_surface_runs_output_guard(surface, module_path):
    """R-4: every surface judges its ANSWER through the shared output guard too."""
    module = importlib.import_module(module_path)
    assert _calls(module, "check_output"), (
        f"surface {surface!r} ({module_path}) must call guard.check_output (R-4)")


def test_output_guard_surfaces_cover_the_registry():
    """The output-guard map must not drift from the input registry — a surface that
    runs the input guard but forgets the output guard is a gap."""
    assert set(OUTPUT_GUARD_MODULES) == set(CONVERSATIONAL_SURFACES)
