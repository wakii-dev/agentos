"""intake-source-ref-lineage: fan-in (join/reconcile) input refs resolve to a source's
CURRENT branch HEAD — the latest transform that linearly extended it — so prior custom
steps (a derived KEY_ID, an inserted dedup/group) flow into a later join/reconcile instead
of being silently bypassed. A FORKED source (ambiguous head) fails loud (wire the step Tn).

Split out of ``test_intake_builder.py`` to keep that file under its size budget; reuses its
builder helpers so the two-source đối-soát fixtures stay DRY.
"""
from __future__ import annotations

from services.runtime.ai.intake_builder import build_from_mapped
from services.runtime.ai.intake_mapper import map_intake
from services.tests.test_intake_builder import TENANT, _steps_by_id, _two_source_intake


def test_source_ref_resolves_to_branch_head_not_raw():
    """A reconcile/join that references a SOURCE by NAME reads that source's CURRENT branch
    head — the latest transform that linearly extended it, here a derived KEY_ID — NOT the raw
    bytes. Before this fix the reconcile read the raw source (lacking KEY_ID) and only failed
    at RUNTIME ('left missing key columns'); correctness depended on whether the LLM happened
    to wire the step vs the source name."""
    intake = _two_source_intake([
        {"op": "derive", "params": {"as": "KEY_ID", "expr": "col['So_HD']"},
         "from_ref": "BI", "description": "Chuẩn hoá khoá BI."},
        {"op": "derive", "params": {"as": "KEY_ID", "expr": "col['So_HD']"},
         "from_ref": "CQT", "description": "Chuẩn hoá khoá CQT."},
        {"op": "reconcile", "params": {"key": ["KEY_ID"]},
         "left_ref": "BI", "right_ref": "CQT", "description": "Đối soát theo KEY_ID."},
    ])
    res = build_from_mapped(intake, map_intake(intake, tenant_id=TENANT).as_dict(),
                            tenant_id=TENANT, name="Lineage head")
    assert res["ok"] is True, res.get("issues")
    steps = _steps_by_id(res["definition"])
    # The reconcile reads the two DERIVE outputs (branch heads carrying KEY_ID), not raw bi/cqt.
    assert set(steps["transform_2_reconcile"]["depends_on"]) == {"transform_0_derive", "transform_1_derive"}


def test_fan_in_step_ref_follows_inserted_branch_step_to_head():
    """A reconcile whose ``left_ref`` names a STEP (T1) whose branch was later LINEARLY extended
    by an inserted step (a GROUP added to dedupe before the join) must read the branch HEAD (the
    group), NOT the pre-group step — so the inserted dedup is CONSUMED, not silently bypassed.
    Mirrors session ts_0143e03537ce where the reconcile read the raw (duplicate-key) bank branch
    and inflated the result rows."""
    intake = _two_source_intake([
        {"op": "derive", "params": {"as": "KEY_ID", "expr": "col['So_HD']"},
         "from_ref": "BI", "description": "Chuẩn hoá khoá BI."},                      # T1
        {"op": "group", "params": {"by": ["KEY_ID"], "agg": {"Tien_BI": "sum"}},
         "from_ref": "T1", "description": "Gộp BI theo KEY_ID (khử trùng)."},         # T2 extends BI
        {"op": "derive", "params": {"as": "KEY_ID", "expr": "col['So_HD']"},
         "from_ref": "CQT", "description": "Chuẩn hoá khoá CQT."},                     # T3
        {"op": "reconcile", "params": {"key": ["KEY_ID"]},
         "left_ref": "T1", "right_ref": "T3", "description": "Đối soát theo KEY_ID."},  # T4
    ])
    res = build_from_mapped(intake, map_intake(intake, tenant_id=TENANT).as_dict(),
                            tenant_id=TENANT, name="Fan-in head follow")
    assert res["ok"] is True, res.get("issues")
    deps = set(_steps_by_id(res["definition"])["transform_3_reconcile"]["depends_on"])
    # left_ref=T1 followed the BI branch HEAD (the group), not the pre-group derive.
    assert "transform_1_group" in deps, deps
    assert "transform_0_derive" not in deps, deps
    assert "transform_2_derive" in deps, deps  # the CQT branch head (not extended) unchanged


def test_forked_source_ref_fails_loud():
    """When a source is read by >1 branch (its head is ambiguous), a later reference to that
    source BY NAME is a FAIL-LOUD refusal (wire the exact step Tn), never a silent pick of one
    branch. Here T1 re-reads the RAW source after T0 advanced its head → BI forks → the
    reconcile naming BI refuses."""
    intake = _two_source_intake([
        {"op": "filter", "params": {"column": "So_HD", "predicate": "== 1"},
         "from_ref": "BI", "description": "Nhánh 1 từ BI."},
        {"op": "filter", "params": {"input_ref": "bi_data", "column": "So_HD", "predicate": "== 2"},
         "description": "Nhánh 2 đọc thẳng BI (fork)."},
        {"op": "reconcile", "params": {"key": ["So_HD"]},
         "left_ref": "BI", "right_ref": "CQT", "description": "Đọc BI đã fork."},
    ])
    res = build_from_mapped(intake, map_intake(intake, tenant_id=TENANT).as_dict(),
                            tenant_id=TENANT, name="Forked")
    assert res["ok"] is False
    assert any("tách thành nhiều nhánh" in str(i) for i in res.get("issues") or [])
