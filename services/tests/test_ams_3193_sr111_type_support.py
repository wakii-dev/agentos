"""SR-11.1 — chuyển dự án thì đổi Type về Support Request (#3193).

Chị Ngân chốt 15/12/2026 10:53:

    ủa e, thực tế vẫn là đẩy lên Cổng tiêm chủng á, cứ đưa về dự án giúp chị
    và **type support** nha

Hai việc trong một câu:

* **đưa về dự án hết** — đã đúng từ #3185: luồng A (mũi chưa đồng bộ) và luồng B
  (ticket có nêu câu lỗi cổng) đều về ``anhblv1`` / dự án Vaccine; câu lỗi chỉ còn
  dùng để gắn Epic, **không đổi người nhận việc**;
* **type support** — ``wf_ams_sr_11_1`` chưa truyền ``issue_type_to`` nên ticket
  ``Incident`` giữ nguyên Type khi chuyển dự án. Đúng lỗi vừa sửa cho SR-22.2 (#3189).

Offline, no DB.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.specs.expr_engine import evaluate

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
PACK = "ams-w5-customer-vaccination-data.json"
WF = "wf_ams_sr_11_1"


def _pack(name: str = PACK) -> dict:
    return json.loads((PACKS / name).read_text(encoding="utf-8"))


def _wf(wid: str = WF) -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == wid)


def _steps(wid: str = WF) -> dict:
    return {s["id"]: s for s in _wf(wid)["definition"]["steps"]}


def _ev(step: str, name: str, col: dict, wid: str = WF):
    expr = next(d["expr"] for d in _steps(wid)[step]["params"]["derivations"] if d["as"] == name)
    return evaluate(expr, {"col": col})


def test_the_ticket_type_moves_to_support_request():
    assert _ev("s02d_ticket_text", "issue_type_to", {}) == "Support Request"


def test_the_type_reaches_w1_02():
    handoff = _steps()["s02e_handoff"]["params"]["handoff_inputs"]
    assert handoff["issue_type_to"] == "${s02d_ticket_text.rows_derived.0.issue_type_to}"
    assert handoff["issue_type"] == "${issue_type}", "W1-02 cần cả Type hiện tại để bỏ qua khi trùng"


def test_the_overlay_says_the_same():
    overlay = _pack("authoring/" + PACK)["workflows"][WF]
    derivations = overlay["steps"]["s02d_ticket_text"]["params"]["derivations"]
    assert any(d.get("as") == "issue_type_to" for d in derivations)
    assert overlay["steps"]["s02e_handoff"]["params"]["handoff_inputs"]["issue_type_to"]


def test_it_follows_the_use_cases_already_accepted():
    """SR-01.2 / SR-16.1 / SR-18.1 trong cùng pack đã làm vậy — SR-11.1 bị sót."""
    done = [w["id"] for w in _pack()["workflows"] if "issue_type_to" in json.dumps(w, ensure_ascii=False)]
    assert WF in done
    for other in ("wf_ams_sr_01_2", "wf_ams_sr_16_1", "wf_ams_sr_18_1"):
        assert other in done


def test_sr_14_1_is_left_alone():
    """SR-14.1 cũng thiếu, nhưng AMS chốt trong ngữ cảnh SR-11.1 — hỏi trước, không tự suy."""
    sr141 = json.dumps(_wf("wf_ams_sr_14_1"), ensure_ascii=False)
    assert "issue_type_to" not in sr141


# ── #3185 vẫn đứng: A và B về cùng một chỗ ───────────────────────────────────
@pytest.mark.parametrize("check_id", ["not_synced", "portal_error"])
def test_both_flows_still_go_to_the_same_team(check_id):
    rules = next(t for t in _pack()["tables"] if t["name"] == "ams_tcqg_error_rules")["rows"]
    assert {r["assignee"] for r in rules} == {"anhblv1"}
    assert {r["team"] for r in rules} == {"rsa_vaccine"}
    assert len(rules) == 3, "chỉ giữ 3 nhóm có Epic chính thức (#3185)"


def test_versions():
    assert _wf()["version"] == "2.3.0"
    assert _pack("authoring/" + PACK)["workflows"][WF]["version"] == "2.3.0"
