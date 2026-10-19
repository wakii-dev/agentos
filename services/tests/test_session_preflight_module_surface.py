"""Characterization tests for the ``session_preflight`` module surface (MR !394 · 2A.1).

``services/runtime/session_preflight.py`` grew past the 500-LOC budget and was split
into three bounded modules (``session_requirements`` — pure structural derivation,
``session_gate`` — the metadata liveness gate + owner alert, ``session_binding_resolver``
— store-backed tenant-scoped binding resolution). ``session_preflight`` remains the
stable import surface every API/runtime/worker caller uses.

These tests LOCK the current behaviour that the split must preserve:

* the exact public re-export surface (``__all__``) and the module each symbol lives in,
* that a facade name is the SAME object as the owning module's (a re-export, not a
  wrapper that could drift or swallow arguments),
* that every ``from ... session_preflight import ...`` statement under ``services/``
  still resolves (AST-discovered, so it stays correct as sibling owners are split), and
* the two public helpers that had no direct test (``portal_for_capability``,
  ``definition_fetch_capabilities``) plus the ``check_liveness`` reason precedence /
  ``not_captured`` branch that only had indirect coverage.

Deliberately NOT asserted here: any typed probe-outcome/remediation contract. That is a
later package; this file characterizes today's behaviour only.
"""
from __future__ import annotations

import ast
import pathlib
import time

import pytest

from services.runtime import (
    session_binding_resolver,
    session_gate,
    session_preflight,
    session_requirements,
)

# symbol → module that must OWN it after the split.
_OWNERSHIP = {
    "browser_recording_worker_ids": session_requirements,
    "collect_session_capabilities": session_requirements,
    "collect_session_keys": session_requirements,
    "definition_fetch_capabilities": session_requirements,
    "derive_required_sessions": session_requirements,
    "portal_for_capability": session_requirements,
    "required_sessions_for_inputs": session_requirements,
    "alert_sessions_dead": session_gate,
    "check_liveness": session_gate,
    "_REASON_LABEL_VI": session_gate,
    "browser_recording_bindings": session_binding_resolver,
    "collect_recording_session_keys": session_binding_resolver,
    "service_session_bindings": session_binding_resolver,
}

# Every `from ... session_preflight import ...` statement in the tree is discovered by
# AST scan (below) rather than hardcoded, so this stays correct while sibling owners are
# still being split. The names below are the ones the run-start gate cannot lose; they
# are checked against the facade surface directly.
_RUN_START_CRITICAL = (
    "collect_session_keys",
    "collect_recording_session_keys",
    "check_liveness",
    "alert_sessions_dead",
    "collect_session_capabilities",
    "required_sessions_for_inputs",
    "portal_for_capability",
    "browser_recording_bindings",
    "derive_required_sessions",
    "service_session_bindings",
)

_SERVICES_ROOT = pathlib.Path(__file__).resolve().parents[1]


def _discover_preflight_imports() -> tuple[list[tuple[str, str]], int]:
    """Scan services/**.py for imports OUT OF session_preflight.

    Returns ``([(relative path, imported name)], files_parsed)``. Any module path whose
    last segment is ``session_preflight`` counts, so relative (``.session_preflight``,
    ``..runtime.session_preflight``) and absolute forms are all covered.
    """
    sites: list[tuple[str, str]] = []
    parsed = 0
    for path in sorted(_SERVICES_ROOT.rglob("*.py")):
        if "node_modules" in path.parts:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:  # a deliberately broken fixture must not fail this scan
            continue
        parsed += 1
        rel = str(path.relative_to(_SERVICES_ROOT.parent))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                if node.module.split(".")[-1] != "session_preflight":
                    continue
                for alias in node.names:
                    sites.append((rel, alias.name))
    return sites, parsed


def test_facade_public_surface_is_exact():
    """``session_preflight.__all__`` is the frozen import surface of the pre-flight."""
    assert sorted(session_preflight.__all__) == sorted(_OWNERSHIP)
    # No duplicates (a duplicated entry would hide a genuinely missing re-export).
    assert len(session_preflight.__all__) == len(set(session_preflight.__all__))


@pytest.mark.parametrize("name", sorted(_OWNERSHIP))
def test_facade_reexport_is_the_owning_modules_object(name):
    """The facade re-exports — it must not wrap, copy or shadow the implementation."""
    assert hasattr(session_preflight, name), f"{name} missing from session_preflight"
    facade_obj = getattr(session_preflight, name)
    owner = _OWNERSHIP[name]
    assert hasattr(owner, name), f"{name} missing from {owner.__name__}"
    assert facade_obj is getattr(owner, name)


def test_every_session_preflight_import_in_the_tree_resolves():
    """No caller anywhere under services/ imports a name the facade no longer exports."""
    sites, parsed = _discover_preflight_imports()
    assert parsed > 100, f"AST scan only parsed {parsed} files — scanner is broken"
    assert sites, "no session_preflight import found — the scan cannot be trusted"
    broken = [
        (path, name) for path, name in sites if not hasattr(session_preflight, name)
    ]
    assert not broken, f"imports that no longer resolve: {broken}"


@pytest.mark.parametrize("name", _RUN_START_CRITICAL)
def test_run_start_gate_names_stay_on_the_facade(name):
    """The names the run-start fail-fast gate needs must remain importable from here."""
    assert hasattr(session_preflight, name)
    assert name in session_preflight.__all__


# ── portal_for_capability (used by routes_runs; had no direct test) ───────────


@pytest.mark.parametrize(
    "capability,slug",
    [
        ("fetch.cqt", "cqt_portal"),
        ("fetch.bi", "bi_report"),
        ("fetch.einvoice", "einvoice"),
    ],
)
def test_portal_for_capability_maps_each_fetch_capability(capability, slug):
    assert session_preflight.portal_for_capability(capability) == slug


@pytest.mark.parametrize("capability", ["", "fetch.unknown", "transform.join", "cqt_portal"])
def test_portal_for_capability_returns_none_for_non_fetch(capability):
    """A non-fetch capability yields None — the gate must not invent a portal."""
    assert session_preflight.portal_for_capability(capability) is None


# ── definition_fetch_capabilities (internal binding signal; had no direct test) ──


def test_definition_fetch_capabilities_reads_capability_and_activity_forms():
    definition = {
        "steps": [
            {"id": "a", "capability": "fetch.cqt"},
            {"id": "b", "capability_id": "fetch.bi"},
            {"id": "c", "activity": "fetch_einvoice_sources"},
            {"id": "d", "activity": "fetch_tax_sources"},  # composite → at least CQT
            {"id": "e", "capability": "transform.join"},  # not a fetch capability
        ]
    }
    assert session_preflight.definition_fetch_capabilities(definition) == {
        "fetch.cqt",
        "fetch.bi",
        "fetch.einvoice",
    }


def test_definition_fetch_capabilities_is_empty_for_generic_graph():
    """A team-built node graph with no fetch step declares no portal need."""
    definition = {
        "steps": [
            {"id": "n1", "type": "transform", "inputs": {"session_key": "${session_key}"}},
            {"id": "n2", "type": "report"},
        ]
    }
    assert session_preflight.definition_fetch_capabilities(definition) == set()


def test_definition_fetch_capabilities_recurses_nested_nodes():
    definition = {"graph": {"nodes": [{"config": {"activity": "fetch_bi_source"}}]}}
    assert session_preflight.definition_fetch_capabilities(definition) == {"fetch.bi"}


# ── check_liveness reason precedence + not_captured branch ────────────────────


class _MetaVault:
    """Metadata-only vault double — mirrors the read API check_liveness uses."""

    def __init__(self, metas: dict):
        self._metas = metas
        self.reads: list[str] = []

    def _read_meta(self, key, *, tenant_id=None):
        self.reads.append(key)
        return self._metas.get(key)


def test_check_liveness_reports_not_captured_for_unfinished_capture():
    """A session row that never finished capture is dead with reason 'not_captured'."""
    vault = _MetaVault(
        {"sess_pending": {"actor": "alice", "status": "pending", "expires_at": None}}
    )
    dead = session_preflight.check_liveness(vault, {"sess_pending"})
    assert dead == [
        {"session_key": "sess_pending", "reason": "not_captured", "owner": "alice"}
    ]


def test_check_liveness_revoked_wins_over_expired():
    """Precedence is revoked → expired → unknown; a revoked+expired row reads revoked."""
    past = time.time() - 3600
    vault = _MetaVault(
        {"s": {"actor": "bob", "status": "captured", "revoked": True, "expires_at": past}}
    )
    dead = session_preflight.check_liveness(vault, {"s"})
    assert [d["reason"] for d in dead] == ["revoked"]


def test_check_liveness_alive_session_is_absent_from_result():
    """A captured, non-revoked, future-expiry session is NOT reported (no over-gating)."""
    vault = _MetaVault(
        {
            "alive": {
                "actor": "alice",
                "status": "captured",
                "revoked": False,
                "expires_at": time.time() + 3600,
            }
        }
    )
    assert session_preflight.check_liveness(vault, {"alive"}) == []


def test_check_liveness_is_deterministic_and_sorted_by_key():
    """Keys are probed and reported in sorted order (stable 409 payload ordering)."""
    vault = _MetaVault({})  # every key missing → every key reported
    keys = {"c_sess", "a_sess", "b_sess"}
    dead = session_preflight.check_liveness(vault, keys)
    assert [d["session_key"] for d in dead] == ["a_sess", "b_sess", "c_sess"]
    assert vault.reads == ["a_sess", "b_sess", "c_sess"]
    assert {d["reason"] for d in dead} == {"missing"}


def test_check_liveness_meta_read_failure_is_treated_as_missing():
    """A vault read error must not crash the gate — the session reads as missing."""

    class _BoomVault:
        def _read_meta(self, key, *, tenant_id=None):
            raise RuntimeError("vault unavailable")

    dead = session_preflight.check_liveness(_BoomVault(), {"s"})
    assert dead == [{"session_key": "s", "reason": "missing", "owner": None}]


def test_reason_labels_cover_every_reason_check_liveness_can_emit():
    """Every reason the gate emits has a Vietnamese label for the owner alert."""
    emitted = {"missing", "revoked", "expired", "unknown", "not_captured"}
    assert emitted <= set(session_gate._REASON_LABEL_VI)
