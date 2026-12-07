"""#2488 — vận hành 25–26/11: đoạn tóm tắt ticket do mô hình viết (W1-02 s04_narrative / s04k_conclusion_narrative)
bỏ được theo use case: INC-19.1 luôn bỏ (TADS-67604 khoanh đỏ), SR-22.2 bỏ ở Bước 8 (FB-0054: câu mở đầu
«Chưa đủ cơ sở…» thay đoạn tóm tắt; Bước 5 giữ — FB-0052 cần «Nhu cầu BU»). SR-22.2 không còn bắt buộc «mã user
thao tác» (ams_required_fields 1.1.8; W1-01 1.63.1 đọc lại bảng). Đỏ khi hoàn lại. Không cần database."""
from __future__ import annotations

import json
from pathlib import Path

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"


def _wf(pack: str, wid: str) -> dict:
    return next(w for w in json.loads((PACKS / pack).read_text("utf-8"))["workflows"] if w["id"] == wid)


def _steps(pack: str, wid: str) -> dict:
    return {s["id"]: s for s in _wf(pack, wid)["definition"]["steps"]}


def test_w1_02_takes_skip_narrative_and_both_summaries_honour_it():
    wf = _wf("ams-w1-ticket-coordination.json", "wf_ams_w1_02")
    inp = next(i for i in wf["definition"]["inputs"] if i["name"] == "skip_narrative")
    assert (inp["type"], inp["required"], inp["handoff_only"], inp["advanced"]) == ("boolean", False, True, True)
    steps = {s["id"]: s for s in wf["definition"]["steps"]}
    for sid in ("s04_narrative", "s04k_conclusion_narrative"):
        assert "and not skip_narrative" in steps[sid]["guard"], sid  # #2497 wraps it


def test_inc_19_1_always_and_sr_22_2_only_at_step_8_skip_it():
    w2 = "ams-w2-order-payment-investigation.json"
    s19 = _steps(w2, "wf_ams_inc_19_1")
    assert s19["s03d_handoff"]["params"]["handoff_inputs"]["skip_narrative"] == (
        "${s03c_ticket_text.rows_derived.0.handoff_skip_narrative?}")
    assert {d["as"]: d["expr"] for d in s19["s03c_ticket_text"]["params"]["derivations"]}["handoff_skip_narrative"] == "True"
    s22 = _steps(w2, "wf_ams_sr_22_2")
    assert s22["s03e_handoff"]["params"]["handoff_inputs"]["skip_narrative"] == (
        "${s03d_ticket_text.rows_derived.0.handoff_skip_narrative?}")
    expr = {d["as"]: d["expr"] for d in s22["s03d_ticket_text"]["params"]["derivations"]}["handoff_skip_narrative"]
    assert expr == "True if col['to_monitor'] == 1 else None"


def test_sr_22_2_no_longer_requires_the_user_code():
    pack = json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text("utf-8"))
    table = next(t for t in pack["tables"] if t["name"] == "ams_required_fields")
<<<<<<< HEAD
    assert table["version"] == "1.12.3"  # #2171: 1.1.9 = + INC-14.1 order_code, shop; #2488: 1.1.8 = − SR-22.2 user
=======
    assert table["version"] == "1.13.0"  # #2731: + SR-14.1 lcv_code; #2171: 1.1.9 = + INC-14.1 order_code, shop; #2488: 1.1.8 = − SR-22.2 user
>>>>>>> 6c7095fa7 (wip(ams): SR-14.1 dời pin còn sót sau rebase (#2731))
    fields = {r["field"] for r in table["rows"] if r["use_case"] == "SR-22.2"}
    assert "user" not in fields and {"promo_code", "time", "goal"} <= fields
