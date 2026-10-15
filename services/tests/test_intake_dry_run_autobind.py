"""P0-D — auto-bind a single uploaded sample to a single fetch-producer output.

REAL-PATH: build a Mode-B (portal/fetch) team, dry-run it with a NATURALLY-named single
sample (a filename a human would actually use — NOT the invisible machine producer name
``he_thong_bi_fptshop_data``), and assert the downstream transform chain ACTUALLY EXECUTES
(per-op results present) instead of a wall of ``unresolved input_ref``. Pushed through the
REAL builder + REAL chained dry-run interpreter on the REAL FAF001 sample bytes.
"""
from __future__ import annotations

import collections
from pathlib import Path

import pytest

from services.runtime.ai.intake_builder import build_from_mapped
from services.api._intake_dry_run import run_dry_run
from services.api._intake_dry_run_exec import _fetch_producer_outputs

_FAF001_CSV = Path("docs/requirements/af/fptshop/cqt/bi_faf001_17052026.csv")


def _mode_b_definition() -> dict:
    """A Mode-B team: a PORTAL (fetch) source + derive + group → report. The derive/group
    reference REAL FAF001 columns so the only obstacle to execution is the un-bound fetch
    output (which P0-D auto-binds)."""
    intake = {
        "goal": "BI fetch + transform",
        "sources": [
            {"name": "Hệ thống BI FPTShop", "kind": "portal", "auth": "login",
             "role": "input", "description": "BI portal"},
            {"name": "Báo cáo", "kind": "file", "auth": "none", "role": "output",
             "description": "out"},
        ],
        "transforms": [
            {"op": "derive", "params": {
                "field": "MAP", "expr": "col['Ký hiệu HĐ'] + col['Số Hóa Đơn Đỏ']",
            }, "from_ref": "Hệ thống BI FPTShop"},
            {"op": "group", "params": {
                "by": ["Ký hiệu HĐ"], "agg": {"Doanh Số Thực": "sum"},
            }, "from_ref": "T1"},
        ],
        "output": [{"name": "Báo cáo", "format": "xlsx", "description": "out"}],
        "schedule": {"mode": "manual"},
    }
    mapped = {"mapped": [
        {"element_ref": "sources[0]", "primitive_kind": "source",
         "primitive": "portal-fetch", "confidence": 0.9, "rationale": "x", "unknown": False},
        {"element_ref": "transforms[0]", "primitive_kind": "transform",
         "primitive": "derive_column", "confidence": 0.9, "rationale": "x", "unknown": False},
        {"element_ref": "transforms[1]", "primitive_kind": "transform",
         "primitive": "aggregate", "confidence": 0.9, "rationale": "x", "unknown": False},
    ], "unmapped": [], "readiness": {"ok": True, "issues": []}}
    result = build_from_mapped(intake, mapped, tenant_id="fptshop", name="BI Mode-B")
    assert result["ok"], result.get("issues")
    return result["definition"]


def test_fetch_producer_outputs_finds_the_portal_output():
    definition = _mode_b_definition()
    outputs = _fetch_producer_outputs(definition)
    # Exactly one fetch-producer output (the portal skill's table).
    assert len(outputs) == 1
    assert outputs[0].endswith("_data")


@pytest.mark.skipif(not _FAF001_CSV.exists(),
                    reason="real FAF001 BRD CSV is local-only (gitignored customer data)")
def test_mode_b_dry_run_naturally_named_sample_executes_chain():
    """The KILL: a Mode-B dry-run with a NATURALLY-named single sample executes the
    transform chain — per-op results present, NOT a wall of unresolved input_ref."""
    definition = _mode_b_definition()
    content = _FAF001_CSV.read_bytes()
    # A filename a human would use — it does NOT match the machine producer name.
    files = [("bao_cao_ban_hang.csv", content)]

    result = run_dry_run(definition, files)

    # The lone sample was auto-bound to the lone fetch-producer output (surfaced, not silent).
    bound = result.get("bound_sources")
    assert bound and len(bound) == 1
    assert bound[0]["sample"] == "bao_cao_ban_hang"
    assert bound[0]["output"].endswith("_data")

    per_op = result["preview"]["per_op"]
    statuses = collections.Counter(o.get("status") for o in per_op)
    # The fetch op is honestly simulated (no fetch taught) …
    assert statuses["simulated"] == 1
    # … but EVERY downstream transform/report op EXECUTED on the auto-bound sample.
    # Before P0-D these errored 'unresolved input_ref' (the hole).
    assert statuses["error"] == 0
    executed = [o for o in per_op if o.get("kind") in ("derive_column", "aggregate", "report")]
    assert len(executed) == 3
    assert all(o.get("status") == "ok" for o in executed)
    # The derive ran on the real 5000-row sample; the group collapsed it.
    derive = next(o for o in per_op if o.get("kind") == "derive_column")
    group = next(o for o in per_op if o.get("kind") == "aggregate")
    assert derive["rows"] > 0
    assert 0 < group["rows"] <= derive["rows"]


@pytest.mark.skipif(not _FAF001_CSV.exists(),
                    reason="real FAF001 BRD CSV is local-only (gitignored customer data)")
def test_two_samples_does_not_auto_bind():
    """Conservative: with ≥2 uploaded samples the lone-sample auto-bind does NOT fire (a
    sample must never be bound to the WRONG fetch table) — name-match is then required."""
    definition = _mode_b_definition()
    content = _FAF001_CSV.read_bytes()
    files = [("one.csv", content), ("two.csv", content)]
    result = run_dry_run(definition, files)
    # No auto-bind → the fetch output stays unseeded → the chain cannot resolve it.
    assert not result.get("bound_sources")
