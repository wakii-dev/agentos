"""Fix GC (final measurement 3, groups M1 / D1) — the map gate and the write-target rule as
DATA rules (spec ``teach-recorded-workflow-e2e`` R-5 / R-7, D-2; ADR map-step fan-out note
2026-10-22). Generic synthetic fixtures (branch / region downloads), never a golden case.

Red when reverted (each checked by reverting the named piece):
* ``_device_map.settle_iterate`` call in ``_compose_sources.compose_source_branches`` →
  a one-item iterate and a period iterate each compose a ``map`` node;
* ``_device_map.iterate_period`` as the per-source period → the dates of a "last week"
  iterate fall back to the Q2 "last month" default;
* ``_device_map._list_key`` (no-address branch of ``_group_of``) → N sources iterating the
  same list compose N maps;
* the "one source per item" signature check in ``fold_iterate_groups`` → two unrelated
  sources sharing a 3-item list fold;
* ``_compose_sources.drop_write_targets`` → the written portal stays a read source.
"""
from __future__ import annotations

from services.runtime.ai._compose_sources import declared_reads, drop_write_targets
from services.runtime.ai._device_map import (
    fold_iterate_groups, iterate_period, settle_iterate,
)
from services.runtime.ai._sample_sources import fold_sample_sources
from services.runtime.ai.team_compose import compose_team_from_analysis

GROUNDED = {"version": 1, "period": None}
OUT = {"name": "Báo cáo kết quả", "type": "file", "role": "output", "format": "xlsx",
       "description": "File kết quả"}
ITEMS = [{"label": "Vùng Đông", "value": "R-E"}, {"label": "Vùng Tây", "value": "R-W"},
         {"label": "Vùng Nam", "value": "R-S"}]


def _dev(name: str, **extra) -> dict:
    return {"name": name, "type": "file", "role": "input", "access_method": "device_recording",
            "description": f"Tải {name} trên máy", **extra}


def _it(key: str, values: list, label: str = "Vùng") -> dict:
    return {"key": key, "label": label, "values": values}


def _fetch(quote: str, applies_to: str | None = None) -> dict:
    op = {"kind": "fetch", "quote": quote, "grounded": True, "description": quote}
    if applies_to:
        op["applies_to"] = applies_to
    return op


def _analysis(sources: list[dict], ops: list[dict] | None = None, **extra) -> dict:
    return {"domain_detected": "ops", "confidence": 0.9, "summary": "Tổng hợp số liệu",
            "data_sources": [*sources, OUT], "business_rules": [], "decision_points": [],
            "human_gates": [], "grounding": dict(GROUNDED),
            "detailed_operations": ops if ops is not None else [
                {"kind": "transform", "description": "lọc"}], **extra}


def _compose(analysis: dict) -> dict:
    result = compose_team_from_analysis(analysis, name="Thử")
    assert result["ok"], result
    return result["data"]


def _maps(data: dict) -> list[str]:
    return [n["id"] for n in data["current_graph"]["nodes"] if n["type"] == "map"]


def _device_ops(data: dict) -> list[dict]:
    return [op for s in data["skill_specs"] for op in s.get("operations") or []
            if (op.get("params") or {}).get("access_method") == "device_recording"]


def _card(data: dict, skill_id: str) -> dict:
    return next(c for c in data["skills"] if c["id"] == skill_id)


# ── M1-a: a map needs ≥ 2 items or a run-time list ────────────────────────────────────


def test_one_fixed_item_is_a_fixed_param_of_one_step_not_a_map():
    data = _compose(_analysis([_dev("Cổng kho", iterate=_it(
        "warehouse", [{"label": "Kho tổng", "value": "WH-01"}], "Kho"))]))
    assert _maps(data) == []
    [op] = _device_ops(data)
    assert op["params"]["dynamic_params"] == {"warehouse": "WH-01"}
    assert "param_set_proposal" not in _card(data, "cong_kho")["config_draft"]


def test_one_item_keeps_other_fixed_values_and_drops_a_same_key_run_param():
    ds = _dev("Cổng kho", fixed_params={"format": "xlsx"},
              params=[{"key": "warehouse", "type": "text", "label": "Kho"}],
              iterate=_it("warehouse", [{"label": "Kho tổng", "value": "WH-01"}]))
    out = settle_iterate(ds)
    assert "iterate" not in out
    assert out["fixed_params"] == {"format": "xlsx", "warehouse": "WH-01"}
    assert out["params"] == []


def test_period_iterate_is_a_relative_date_param_never_a_map_axis():
    # The analysis carries NO grounded period; the iterate is the only place it is named,
    # and the dates use keys outside the documented range keys (declared order decides).
    ds = _dev("Trang báo cáo", params=[{"key": "ngay_bat_dau", "type": "date", "label": "Từ"},
                                        {"key": "ngay_ket_thuc", "type": "date", "label": "Đến"}],
              iterate=_it("ky_bao_cao", [{"label": "Tuần trước", "value": "tính khi chạy"}],
                          "Tuần trước"))
    assert iterate_period(ds)["start"] == "W-1:SOW"
    data = _compose(_analysis([ds]))
    assert _maps(data) == []
    [op] = _device_ops(data)
    assert "dynamic_params" not in op["params"]   # never a junk fixed value "tính khi chạy"
    props = {p["key"]: p for p in _card(data, "trang_bao_cao")["config_draft"]["param_proposals"]}
    # the iterate's period, not the Q2 "last month" fallback
    assert props["ngay_bat_dau"]["default"] == {"relative": "W-1:SOW"}
    assert props["ngay_ket_thuc"]["default"] == {"relative": "W-1:EOW"}


def test_two_items_and_a_runtime_list_are_still_maps():
    two = _compose(_analysis([_dev("Cổng kho", iterate=_it("warehouse", ITEMS[:2]))]))
    assert len(_maps(two)) == 1
    runtime = _compose(_analysis([_dev("Cổng kho", iterate=_it("warehouse", []))]))
    assert len(_maps(runtime)) == 1
    empty = _dev("Cổng kho", iterate=_it("warehouse", []))
    assert settle_iterate(empty) is empty   # the person supplies the list at run time


def test_multi_item_iterate_of_months_is_not_read_as_a_period():
    ds = _dev("Báo cáo tháng", iterate=_it("thang", ["01/2025", "02/2025", "03/2025"], "Tháng"))
    assert iterate_period(ds) is None
    assert settle_iterate(ds) is ds


# ── M1-b: the same item list under one declared read is ONE map ────────────────────────


def _three_regions(quotes: list[str | None]) -> tuple[list[dict], list[dict]]:
    names = ["Doanh số Vùng Đông", "Doanh số Vùng Tây", "Doanh số Vùng Nam"]
    sources = [_dev(n, iterate=_it("region", ITEMS)) for n in names]
    ops = [_fetch(q, n) for n, q in zip(names, quotes) if q]
    return sources, ops


def test_same_list_same_declared_read_folds_into_one_map():
    sources, ops = _three_regions(["đăng nhập từng vùng và tải file doanh số"] * 3)
    data = _compose(_analysis(sources, ops + [{"kind": "transform", "description": "lọc"}]))
    assert len(_maps(data)) == 1
    [body] = [c for c in data["skills"] if c["config_draft"].get("map_step_id")]
    rows = body["config_draft"]["param_set_proposal"]["rows"]
    assert [r["values"]["region"] for r in rows] == ["R-E", "R-W", "R-S"]


def test_same_list_different_declared_reads_stay_separate_maps():
    sources, ops = _three_regions(["tải doanh số", "tải tồn kho", "tải công nợ"])
    reads = declared_reads(sources, _analysis(sources, ops))[0]
    assert len(fold_iterate_groups(sources, plain=True, reads=reads)) == 3


def test_same_list_no_declared_read_folds_only_one_source_per_item():
    sources, _ = _three_regions([None, None, None])
    assert len(fold_iterate_groups(sources, plain=True, reads={})) == 1
    # two sources sharing a three-item list are not "one source per item": no evidence
    assert len(fold_iterate_groups(sources[:2], plain=True, reads={})) == 2


def test_same_list_different_recording_groups_stay_separate():
    a = _dev("Doanh số", recording_group="cong_ban_hang", iterate=_it("region", ITEMS))
    b = _dev("Tồn kho", recording_group="cong_kho", iterate=_it("region", ITEMS))
    assert len(fold_iterate_groups([a, b], plain=True, reads={})) == 2


# ── D1: a write target is not a data source unless its read is declared ────────────────


def _write_analysis(portal: dict, ops: list[dict], grounded: bool = True, **action) -> dict:
    upload = {"name": "Danh sách đề xuất", "type": "file", "role": "input",
              "access_method": "upload", "filename": "de_xuat.xlsx"}
    analysis = _analysis([upload, portal], ops, system_actions=[{
        "access_method": "device_recording", "name": "Gửi phiếu",
        "description": "Bấm Gửi phiếu trên cổng đối tác", **action}])
    analysis["grounding"]["headers"] = [{"file": "de_xuat.xlsx", "columns": ["Mã", "Số lượng"],
                                         "instructed": False}]
    if not grounded:
        analysis.pop("grounding")
    return analysis


def _names(analysis: dict) -> list[str]:
    return [d["name"] for d in analysis["data_sources"] if d.get("role") != "output"]


def test_written_portal_without_a_declared_read_is_not_a_source():
    analysis = _write_analysis(_dev("Cổng đối tác"), [{"kind": "transform",
                                                      "applies_to": "Danh sách đề xuất"}])
    assert _names(drop_write_targets(analysis)) == ["Danh sách đề xuất"]
    # …so the upload is not mistaken for the portal's sample (the requested call order).
    folded, questions = fold_sample_sources(drop_write_targets(analysis))
    assert _names(folded) == ["Danh sách đề xuất"] and questions == []


def test_written_portal_kept_when_its_read_is_declared_or_cannot_be_ruled_out():
    portal = _dev("Cổng đối tác")
    declared = _write_analysis(portal, [_fetch("tải danh sách giá", "Cổng đối tác")])
    unattributed = _write_analysis(portal, [_fetch("tải danh sách giá")])
    ungrounded = _write_analysis(portal, [], grounded=False)
    for analysis in (declared, unattributed, ungrounded):
        assert "Cổng đối tác" in _names(drop_write_targets(analysis))


def test_portal_at_another_written_address_is_not_the_write_target():
    portal = _dev("Cổng giá", target_url="https://gia.example.test/")
    analysis = _write_analysis(portal, [], target_url="https://doi-tac.example.test/form")
    assert "Cổng giá" in _names(drop_write_targets(analysis))
    same = _write_analysis(_dev("Cổng giá", target_url="https://doi-tac.example.test/form/"),
                           [], target_url="https://doi-tac.example.test/form")
    assert "Cổng giá" not in _names(drop_write_targets(same))


def test_device_sources_without_a_write_are_untouched():
    analysis = _analysis([_dev("Báo cáo tồn"), _dev("Đơn chờ xuất")], [])
    assert drop_write_targets(analysis) is analysis
