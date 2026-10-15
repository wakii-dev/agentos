"""Invariant enforcement at the common gate (spec persona-inherits-skill_type T-4).

The common ``validate_skill_spec`` gate enforces, fail-closed:
  I-persona — ``skill_type`` must be a registered skill type (``_skill_type_errors``, pre-existing).
  I-tool    — tools ⊆ skill_type.default_tools + delegation ≤ ceiling (``_tool_errors``, pre-existing).
  I-op      — no ORPHAN op: every op belongs to some skill_type's op-family (``_op_family_errors``, NEW).
Plus ``invoke_tool`` wires the fail-closed runtime tool gate (OQ-2).
"""
from __future__ import annotations

import pytest

from services.runtime.specs.validator import _op_family_errors
from services.runtime.tools.binding import ToolNotPermitted, invoke_tool


# ── I-op: no orphan ops (the task #19 acceptance) ───────────────────────────

def test_iop_accepts_multirole_skill():
    # A fetch skill that ALSO cleans/merges (the capture-execute-verify model) is fine —
    # I-op does not require ops to match THIS skill's skill_type, only to be non-orphan.
    spec = {"skill_type": "fetch",
            "operations": [{"kind": "fetch"}, {"kind": "merge"}, {"kind": "transform"}]}
    assert _op_family_errors(spec) == []


def test_iop_accepts_all_known_op_kinds():
    for kind in ("merge", "aggregate", "transform", "derive_column", "pivot",
                 "reconcile", "fetch", "report", "llm_generate", "detect"):
        assert _op_family_errors({"skill_type": "transform",
                                  "operations": [{"kind": kind}]}) == [], kind


def test_iop_rejects_agentic_enrich_orphan():
    # The #19 acceptance: agentic_enrich belongs to NO skill_type's op-family → rejected.
    errs = _op_family_errors({"skill_type": "fetch", "operations": [{"kind": "agentic_enrich"}]})
    assert len(errs) == 1
    assert errs[0].code == "op_family"
    assert "orphan" in errs[0].message and "agentic_enrich" in errs[0].message


def test_iop_rejects_unknown_op():
    errs = _op_family_errors({"skill_type": "transform", "operations": [{"kind": "nonsense_op"}]})
    assert len(errs) == 1 and errs[0].code == "op_family"


# ── I-tool runtime gate (invoke_tool) ───────────────────────────────────────

def test_invoke_tool_denies_tool_outside_allowlist():
    # A transform skill inherits NO tools → any tool invocation is denied fail-closed.
    with pytest.raises(ToolNotPermitted):
        invoke_tool({"skill_type": "transform"}, "http_fetch")


def test_invoke_tool_passes_gate_then_no_handler():
    # A fetch skill inherits http_fetch → the gate PASSES; execution then fails because
    # the descriptor is catalog-only (handler=None) — proving the gate let it through.
    with pytest.raises(NotImplementedError):
        invoke_tool({"skill_type": "fetch"}, "http_fetch")


def test_invoke_tool_explicit_allowlist_denies_others():
    spec = {"skill_type": "fetch", "allowed_tools": ["redact_text"]}
    with pytest.raises(ToolNotPermitted):
        invoke_tool(spec, "http_fetch")  # not in the explicit allow-list
