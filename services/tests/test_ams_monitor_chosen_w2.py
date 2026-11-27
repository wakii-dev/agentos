"""Khuôn #2218 (spec ams-inc-15-1-aegis Draft 5 R-24) cho các WF W2 khác — Monitor do người chạy CHỌN,
không bao giờ đọc Monitor của ticket. SR-22.2 (#2090) trước; INC-07.1 (#2177), INC-19.1 (#2219) thêm vào CASES.

* (a) ô ``monitor`` bắt buộc = đúng ô của INC-15.1 (username trong ``ams_monitors`` của W1).
* (b) ``s00m_monitor_email`` đọc email Jira của Monitor đã chọn; ``s00b_ticket_facts`` lấy người đứng tên
  tra cứu aegis từ đó; không bước nào đọc ``s00a_jira_get_issue.monitor*``.
* (c) bước chuyển W1-02 truyền đúng username đã chọn.
* (d) W1 ``ams_use_case_fields``: mọi dòng của use case có monitor_ams_required ⇒ W1-01 trao username.
* Đỏ khi hoàn tác: golden của WF đỏ nếu s00b đọc lại Monitor của ticket.

Offline, không DB (như test_ams_2218)."""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest

from services.tests.test_ams_w1_inc031_monitor_first import _fields, _guard
from services.tests.test_ams_w1_inc031_monitor_first import _steps as _w1_steps

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
W2_FILE = "ams-w2-order-payment-investigation.json"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
AMS_USER = "90005"
TEAM = [{"username": AMS_USER, "label": f"{AMS_USER} - Mau05"}]

#: wf_id → (use case, bước chuyển W1-02, ca golden phải đỏ khi Monitor của ticket đứng tên lại)
CASES = {
    "wf_ams_sr_22_2": ("SR-22.2", "s03e_handoff", {"n_no_monitor_degrades"}),
    "wf_ams_inc_19_1": ("INC-19.1", "s03d_handoff", {"h_no_monitor"}),
    "wf_ams_inc_07_1": ("INC-07.1", "s03d_handoff", {"g_no_monitor"}),
    "wf_ams_sr_22_1": ("SR-22.1", "s03e_handoff", {"i_no_monitor_degrades"}),  # #2502 (E2E TADS-67672)
}


def _load(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def _wf(pack: dict, wf_id: str) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == wf_id)


def _steps(wf_id: str) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(_load(PACKS / W2_FILE), wf_id)["definition"]["steps"]}


def _resolve(value, vars_: dict):
    from services.runtime.executor import _resolve_value

    return _resolve_value(value, vars_, fail_loud=True)


@pytest.mark.parametrize("wf_id", sorted(CASES))
def test_monitor_input_is_the_inc_15_1_required_choice(wf_id):
    w2 = _load(PACKS / W2_FILE)
    ref = next(i for i in _wf(w2, "wf_ams_inc_15_1")["definition"]["inputs"] if i["name"] == "monitor")
    item = next(i for i in _wf(w2, wf_id)["definition"]["inputs"] if i["name"] == "monitor")
    assert item == ref and item["required"] is True
    assert item["x-agentos-options-from"] == {"table": "ams_monitors", "value": "username", "label": "label"}


@pytest.mark.parametrize("wf_id", sorted(CASES))
def test_lookups_sign_as_the_chosen_monitor_never_the_ticket_monitor(wf_id):
    steps = _steps(wf_id)
    m = steps["s00m_monitor_email"]
    assert m["skill_ref"] == {"skill_id": "mcp_jira_jira_get_user_access", "version": "1.0.2"}
    assert m["params"] == {"username": "${monitor}"} and "guard" not in m
    facts = steps["s00b_ticket_facts"]
    assert "s00m_monitor_email" in facts["depends_on"]
    assert facts["inputs"]["rows"][0]["monitor_email"] == "${s00m_monitor_email.email?}"
    body = json.dumps(_wf(_load(PACKS / W2_FILE), wf_id), ensure_ascii=False)
    assert not re.search(r"s00a_jira_get_issue\.monitor", body)
    assert "chưa có Monitor" not in body and "gắn Monitor cho ticket" not in body
    # mọi bước aegis lấy actor từ dòng tra cứu (email của Monitor đã chọn)
    actors = {s["for_each"]["actor_from"] for s in steps.values() if (s.get("for_each") or {}).get("actor_from")}
    assert actors and all(re.fullmatch(r"\$\{[a-z_]+\.monitor_email\}", a) for a in actors), actors


@pytest.mark.parametrize("wf_id", sorted(CASES))
def test_hand_off_gives_w1_02_the_chosen_username(wf_id):
    _, handoff, _ = CASES[wf_id]
    h = _steps(wf_id)[handoff]["params"]["handoff_inputs"]
    vars_ = {"monitor": AMS_USER, "s00a_jira_get_issue": {"monitor_name": "monitor.mau"}}
    assert _resolve(h["monitor"], vars_) == AMS_USER


@pytest.mark.parametrize("wf_id", sorted(CASES))
def test_w1_01_hands_the_ams_username(wf_id):
    uc, _, _ = CASES[wf_id]
    table = next(t for t in _load(W1)["tables"] if t["name"] == "ams_use_case_fields")
    rows = [r for r in table["rows"] if r["use_case"] == uc]
    assert rows and all(r["monitor_only"] is True and r["monitor_ams_required"] is True for r in rows)
    row = _fields(use_case=uc, route=wf_id, ticket_monitor=AMS_USER, ams_team=TEAM, status="In Progress")
    assert (row["monitor_ams_required"], row["monitor"], row["handoff_monitor"]) == (True, AMS_USER, AMS_USER)
    steps = _w1_steps()
    vars_ = {"s07d_fields": {"rows_derived": [row]}, "s07b_route": {"rows_mapped": [{"workflow_id": wf_id}]},
             "s03_evaluator": {"verdict": {"blocked": 0}},
             "s05a_ask_text": {"rows_derived": [{"monitor_email": "nv90005@example.com"}]}}
    assert _guard(steps["s07c_action"]["guard"], vars_) is True
    assert _resolve(steps["s07c_action"]["params"]["handoff_inputs"]["monitor"], vars_) == AMS_USER
    assert wf_id in steps["s07c_action"]["params"]["allowed_targets"]


@pytest.mark.parametrize("wf_id", sorted(CASES))
def test_golden_is_red_when_the_ticket_monitor_signs_again(wf_id, tmp_path):
    from services.tests._golden_fake_engine import compile_workflows, load_pack_file, run_golden

    _, _, must_be_red = CASES[wf_id]
    pack = copy.deepcopy(load_pack_file(W2_FILE))
    steps = {s["id"]: s for s in _wf(pack, wf_id)["definition"]["steps"]}
    steps["s00b_ticket_facts"]["inputs"]["rows"][0]["monitor_email"] = "${s00a_jira_get_issue.monitor_email?}"
    code, scores, _ = run_golden(GOLDEN / f"{wf_id}.jsonl", tmp_path, compile_workflows(pack, "long_chau"),
                                 tenant="long_chau")
    assert code == 1
    assert must_be_red <= {c["id"] for c in scores["cases"] if not c["strict"]}
