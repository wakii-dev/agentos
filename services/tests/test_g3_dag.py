"""tk_b80c956d4c G3 portal-side — DAG compatibility asserts (Nhiệm vụ 2).

Asserts: PHASE_TEMPLATES checkpoint flag per route + advance gating qua
gate_decisions — khớp PLAN v2.1 (checkpoint-per-step CK1, build xong → qg)."""

from __future__ import annotations

from services.api.harness_watch import PHASE_TEMPLATES


def test_fullflow_checkpoint_flags_theo_plan_v21() -> None:
    flags = {ph["key"]: ph.get("checkpoint", False) for ph in PHASE_TEMPLATES["fullflow"]}
    # PLAN v2.1: checkpoint-per-step CK1 — shape và mr là gate người thật;
    # build/quality_gate bot tự chạy; review checkpoint cuối.
    assert flags["shape"] is True
    assert flags["mr"] is True
    assert not flags["build"] and not flags["quality_gate"]
    kinds = {ph["key"]: ph["kind"] for ph in PHASE_TEMPLATES["fullflow"]}
    assert kinds["review"] == "checkpoint"


def test_quickfix_discovery_template_hop_le() -> None:
    qf = {ph["key"]: ph for ph in PHASE_TEMPLATES["quickfix"]}
    assert qf["mr"].get("checkpoint") is True and qf["fix"].get("checkpoint") is None
    dc = {ph["key"]: ph for ph in PHASE_TEMPLATES["discovery"]}
    assert dc["proposal"]["kind"] == "checkpoint"
    assert dc["analysis"].get("checkpoint") is None


def test_moi_route_co_phase_checkpoint_cuoi_khong_bot() -> None:
    """Phase cuối mỗi route phải qua người thật: kind checkpoint (duyệt portal)
    hoặc checkpoint flag (gate_decisions decided_by người thật — quickfix mr)."""
    for route, phases in PHASE_TEMPLATES.items():
        last = phases[-1]
        assert last["kind"] == "checkpoint" or last.get("checkpoint") is True, route


def _gate_row(ticket_id: str, phase_key: str) -> tuple:
    return (ticket_id, f"{ticket_id}/{phase_key}", "approved", "owner@x.local")


def test_advance_gating_doc_ky_thuat_gate_decisions() -> None:
    """Advance gating (harness_watch.advance) đọc gate_decisions LIKE
    '%/<phase>' action='approved' — assert đúng contract SQL dùng trong code."""
    import inspect
    from services.api import harness_watch
    src = inspect.getsource(harness_watch)
    assert "gate_decisions WHERE ticket_id=%s" in src
    assert "gate_id LIKE %s" in src
    assert "'approved'" in src
