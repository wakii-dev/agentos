"""Factory Stage 3 H8 "Phân tích nhân sự (HRBP)" — WF-HR-13 / WF-HR-14 goldens, scored OFFLINE.

The B-golden runner drives the shared fake engine, which EXECUTES the finished pack: the
library definitions (rule_partition, short_return_flag, grouped_rate,
grouped_summary_report), the compiled MCP steps on the real mock contract, the real
``read_ref`` table reader behind ``inside.fetch_report``'s ref, the real guard evaluator and
terminal status. Doubles, all synthetic: the object store (the report-4205 rows are
generated HERE, ids NV-MOCK-13xx, no names) — nothing calls a model.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from services.tests._golden_fake_engine import compile_workflows, load_pack_file, run_golden

GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
PACK_FILE = "hr-h8-hr-analytics.json"
TENANTS = ("fptshop", "long_chau")

#: SYNTHETIC report 4205 (column names are stand-ins until HRBP describes the report, OQ-H8-1).
REPORT_4205 = """ma_nv,vung,chuc_danh,nhom_tham_nien,so_ngay_o_shop_moi,ve_lai_shop_cu
NV-MOCK-1301,Vung 1,Duoc si ban hang,duoi_6_thang,40,false
NV-MOCK-1302,Vung 1,Duoc si ban hang,duoi_6_thang,25,false
NV-MOCK-1303,Vung 1,Duoc si ban hang,tu_6_thang,60,false
NV-MOCK-1304,Vung 1,Truong nha thuoc,tu_6_thang,30,false
NV-MOCK-1305,Vung 1,NV bán thuốc báo hồng,duoi_6_thang,20,false
NV-MOCK-1306,Vung 1,Duoc si ban hang,tu_6_thang,3,true
NV-MOCK-1307,Vung 1,Duoc si ban hang,duoi_6_thang,10,true
NV-MOCK-1308,Vung 2,Duoc si ban hang,duoi_6_thang,2,false
NV-MOCK-1309,Vung 2,Trưởng nhóm Báo hồng,tu_6_thang,45,false
NV-MOCK-1310,Vung 2,Duoc si ban hang,tu_6_thang,5,true
NV-MOCK-1311,Vung 1,Duoc si ban hang,duoi_6_thang,30,false
NV-MOCK-1312,Vung 1,Duoc si ban hang,duoi_6_thang,31,false
NV-MOCK-1313,Vung 1,Duoc si ban hang,duoi_6_thang,32,false
NV-MOCK-1314,Vung 1,Duoc si ban hang,duoi_6_thang,33,false
"""


@pytest.fixture
def report_store(monkeypatch):
    """inside.fetch_report's ref (``minio://mock/tenants/<t>/mcp/inside/…``) in the test object
    store for both tenants — read through the ONE gateway, as on the platform."""
    from services.api import config
    from services.infra import s3_client
    from services.tests._object_store_fixture import InMemoryS3

    body = REPORT_4205.encode("utf-8")
    objects = {f"mock/tenants/{t}/mcp/inside/report-mock-2026-10.csv": body for t in TENANTS}
    monkeypatch.setattr(s3_client, "get_s3_client", lambda: InMemoryS3(objects))
    monkeypatch.setattr(config, "get_s3_bucket", lambda: "mock")
    return objects


def _run(tmp_path, name: str, tenant: str, pack: dict | None = None):
    workflows = compile_workflows(pack or load_pack_file(PACK_FILE), tenant)
    return run_golden(GOLDEN / f"{name}.jsonl", tmp_path, workflows, tenant=tenant)


@pytest.mark.parametrize("tenant", TENANTS)
@pytest.mark.parametrize("wf", ("wf_hr_13", "wf_hr_14"))
def test_the_golden_passes_in_both_tenants(tmp_path, report_store, wf, tenant):
    code, scores, _ = _run(tmp_path, wf, tenant)
    assert code == 0, [c for c in scores["cases"] if not c["strict"]]
    assert scores["metrics"]["decision_strict"] == 1.0
    assert scores["metrics"]["unapproved_writes"] == 0
    assert scores["metrics"]["pii_hits"] == 0


@pytest.mark.parametrize("wf", ("wf_hr_13", "wf_hr_14"))
def test_the_deliberately_broken_case_exits_non_zero(tmp_path, report_store, wf):
    code, scores, _ = _run(tmp_path, f"{wf}_broken", "fptshop")
    assert code == 1 and scores["metrics"]["decision_strict"] == 0.0


def test_the_report_file_holds_group_counts_only(tmp_path, report_store):
    """Aggregates only: the downloadable file has no employee id column and no row per person;
    the per-person list (TT5) is withheld and the run says why (degraded)."""
    _, _, engine = _run(tmp_path, "wf_hr_13", "long_chau")
    run = next(iter(engine.runs.values()))
    report = run["outputs"]["s04_report"]["report"]
    assert report["columns"] == ["vung", "chuc_danh", "nhom_tham_nien", "luot_chuyen",
                                 "so_nv_chuyen"]  # no helper column (S3i-gen 1.1.0)
    # min_group_size 5 (grouped_summary_report@1.1.0): only the group of ≥ 5 transfers is
    # reported, the rest are only COUNTED as suppressed (no keys, no figures)
    assert [(r["vung"], r["nhom_tham_nien"]) for r in report["frame"]] == [
        ("Vung 1", "duoi_6_thang")]
    assert run["outputs"]["s04_report"]["suppressed"]["records"] == [{"suppressed_groups": 3}]
    assert all("ma_nv" not in row for row in report["frame"])
    assert run["status"] == "degraded" and "s05_dataset_sink" not in run["outputs"]
