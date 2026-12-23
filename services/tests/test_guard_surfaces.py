"""T-6 contract — every conversational surface runs the ONE platform guard (R-1).

Harness-first §1.4 / spec R-1: topic safety lives in a single module every
conversational surface calls, never a per-surface filter. This test makes that
machine-checkable so a NEW surface cannot silently skip it: it enumerates
``guard.CONVERSATIONAL_SURFACES`` (the registry) and asserts, via a small AST walk
(so a mention in a comment/string never counts), that each entry module actually
CALLS ``guard.check_input`` — and that each surface's engine also calls
``check_output`` (R-4). No DB / model needed; this is pure source inspection.

Donor skeleton: the registry is EMPTY (every product surface was removed in the
dead-code cleanup), so the parametrized/loop checks below pass vacuously and the
point of the file is to spring back to life the moment a surface registers.
"""
from __future__ import annotations

import ast
import importlib
import inspect

import pytest

from services.runtime.ai.guard import (
    CONVERSATIONAL_SURFACES,
    INPUT_ONLY_SURFACES,
    OUTPUT_ONLY_SURFACES,
)

#: Where the OUTPUT guard (R-4) is called for each surface. Donor skeleton: empty,
#: must stay equal to the registry minus input-only surfaces (R-4 invariant below).
OUTPUT_GUARD_MODULES: dict[str, str] = {}


def _calls(module, name: str) -> bool:
    """True when any function/method body in *module* calls ``name`` (AST walk)."""
    src = inspect.getsource(module)
    try:
        tree = ast.parse(src)
    except (OSError, TypeError, SyntaxError):
        return False
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            fn = node.func
            if isinstance(fn, ast.Name) and fn.id == name:
                return True
            if isinstance(fn, ast.Attribute) and fn.attr == name:
                return True
    return False


def test_registry_shape():
    """Every registered surface points at an importable module (vacuous while the
    donor-skeleton registry is empty — springs back when a surface registers)."""
    for module_path in CONVERSATIONAL_SURFACES.values():
        importlib.import_module(module_path)  # raises if the path is wrong


@pytest.mark.parametrize(
    "surface,module_path",
    sorted((s, m) for s, m in CONVERSATIONAL_SURFACES.items() if s not in OUTPUT_ONLY_SURFACES))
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
    """The output-guard map must not drift from the input registry."""
    assert set(OUTPUT_GUARD_MODULES) == set(CONVERSATIONAL_SURFACES) - INPUT_ONLY_SURFACES


def test_output_only_surfaces_run_the_output_guard():
    """An output-only surface runs ``check_output`` and is never also input-only."""
    assert not OUTPUT_ONLY_SURFACES & INPUT_ONLY_SURFACES
    for surface in OUTPUT_ONLY_SURFACES:
        assert OUTPUT_GUARD_MODULES[surface] == CONVERSATIONAL_SURFACES[surface]
        module = importlib.import_module(CONVERSATIONAL_SURFACES[surface])
        assert _calls(module, "check_output"), surface


_MODEL_CALLS = ("complete", "complete_stream", "complete_with_tool", "LLMService")


def test_input_only_surfaces_make_no_model_call():
    """An input-only surface emits no model text. Walk its whole package: a model
    call there means it now needs R-4 instead of the input-only exemption."""
    import pkgutil

    for surface in sorted(INPUT_ONLY_SURFACES):
        module = importlib.import_module(CONVERSATIONAL_SURFACES[surface])
        package = importlib.import_module(module.__name__.rpartition(".")[0])
        names = [module.__name__] + [f"{package.__name__}.{m.name}"
                                     for m in pkgutil.iter_modules(package.__path__)]
        for name in names:
            mod = importlib.import_module(name)
            for call in _MODEL_CALLS:
                assert not _calls(mod, call), (
                    f"{name} calls {call}: surface {surface!r} now emits model text and "
                    "must call guard.check_output (R-4) instead of being input-only")
