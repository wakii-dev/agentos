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

from services.runtime.ai.guard import (
    CONVERSATIONAL_SURFACES,
    INPUT_ONLY_SURFACES,
    OUTPUT_ONLY_SURFACES,
)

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
    # teach-recorded-workflow-e2e R-14: the run_result narrative guards both directions
    # in its own module (fail-closed).
    "run_summary": "services.runtime.ai.run_summary_narrative",
    # kb-chat-run-recap R-4: the KB chat run recap guards both directions (fail-closed).
    "run_recap": "services.runtime.ai.run_recap",
    # mcp-external-gateway R-6: text about to leave for a vendor SaaS (output only).
    "external_publish": "services.runtime.tools.mcp_egress_guard",
    # #1607 (TD-2168): the Intent Gateway's light-tier slot fill proposes values shown on
    # the plan card — model output — so ``intent.slot_model`` runs the output guard.
    "intent": "services.runtime.intent.slot_model",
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


@pytest.mark.parametrize(
    "surface,module_path",
    sorted((s, m) for s, m in CONVERSATIONAL_SURFACES.items() if s not in OUTPUT_ONLY_SURFACES))
def test_entry_module_calls_check_input(surface, module_path):
    """R-1/R-3: every registered conversational surface runs the input guard (a surface
    with no person-typed turn, ``OUTPUT_ONLY_SURFACES``, is proven below instead)."""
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
    runs the input guard but forgets the output guard is a gap. The only exemption is
    a surface that emits no model text at all (``INPUT_ONLY_SURFACES``, proven below)."""
    assert set(OUTPUT_GUARD_MODULES) == set(CONVERSATIONAL_SURFACES) - INPUT_ONLY_SURFACES


def test_output_only_surfaces_run_the_output_guard():
    """An output-only surface is exempt from ``check_input`` ONLY because nobody types
    into it: it must then run ``check_output`` itself, and may not also be input-only
    (a surface guarded in neither direction would be a hole)."""
    assert not OUTPUT_ONLY_SURFACES & INPUT_ONLY_SURFACES
    for surface in OUTPUT_ONLY_SURFACES:
        assert OUTPUT_GUARD_MODULES[surface] == CONVERSATIONAL_SURFACES[surface]
        module = importlib.import_module(CONVERSATIONAL_SURFACES[surface])
        assert _calls(module, "check_output"), surface


def test_external_publish_is_a_registered_output_surface():
    """mcp-external-gateway R-6 — RED when the egress surface leaves the registry."""
    assert CONVERSATIONAL_SURFACES.get("external_publish") == \
        "services.runtime.tools.mcp_egress_guard"
    assert "external_publish" in OUTPUT_ONLY_SURFACES


def test_intent_gateway_is_a_registered_surface():
    """TD-0440 — RED when the Intent Gateway is missing from the registry: its
    ``check_input`` call could then be dropped without any test noticing."""
    assert CONVERSATIONAL_SURFACES.get("intent") == "services.runtime.intent.gateway"


_MODEL_CALLS = ("complete", "complete_stream", "complete_with_tool", "LLMService")


def test_input_only_surfaces_make_no_model_call():
    """An input-only surface is exempt from ``check_output`` ONLY because it emits no
    model text. Walk its whole package: a model call there means it now needs R-4.
    A loop, not a parametrize: the set is empty since #1607 and must stay enforced (not
    reported as a skip) the moment a surface is added to it."""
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
