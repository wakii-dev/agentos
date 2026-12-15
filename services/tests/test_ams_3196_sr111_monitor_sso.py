"""SR-11.1 đọc RSA Vaccine bằng SSO của Monitor, không đòi PAT cá nhân (#3196).

E2E 14/12 (VADS-35623…35630): 7 ticket test đứng im, log worker lặp 81 lần::

    mcp_call failed server=vac-person-lookup tool=getVaccinePersonByLcvId reason=auth
    McpCallError: Thiếu thông tin đăng nhập của người dùng để gọi công cụ…

Nguyên nhân KHÔNG phải Monitor thiếu kết nối, mà là ``wf_ams_sr_11_1`` thiếu khối
``definition.mcp_server_strategies`` nên rơi về ``token_strategy`` mặc định của pack
(``user`` = đòi PAT cá nhân), trong khi MỌI use case khác đọc ``vac-*`` đều dùng
``item_actor_sso`` (SSO của Monitor)::

    wf_ams_sr_11_1   vac-person-lookup   user             <-- duy nhất
    wf_ams_sr_14_1   vac-person-lookup   item_actor_sso
    wf_ams_sr_01_2   vac-person-lookup   item_actor_sso
    wf_ams_sr_18_1   vac-person-lookup   item_actor_sso

Đúng bài học INC-08.1 trong playbook: *"UC tra hệ thống bằng tài khoản chủ W1-01 ⇒ bị
từ chối — mọi UC đọc hệ thống công ty dùng SSO Monitor (#2065)"*.

Offline, no DB.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
PACK = "ams-w5-customer-vaccination-data.json"
WF = "wf_ams_sr_11_1"
VAC = ("vac-person-lookup", "vac-injection-history-read")


def _pack(name: str = PACK) -> dict:
    return json.loads((PACKS / name).read_text(encoding="utf-8"))


def _wf(wid: str = WF) -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == wid)


@pytest.mark.parametrize("server", VAC)
def test_the_vaccine_reads_use_the_monitor_sso(server):
    strategies = _wf()["definition"]["mcp_server_strategies"]
    assert strategies[server] == "item_actor_sso", "đỏ khi gỡ: rơi về 'user' ⇒ reason=auth"


def test_it_matches_every_other_use_case_reading_rsa_vaccine():
    """SR-14.1 / SR-18.1 / SR-01.2 đã nghiệm thu — SR-11.1 từng là ngoại lệ duy nhất."""
    for other in ("wf_ams_sr_14_1", "wf_ams_sr_18_1"):
        peer = _wf(other)["definition"].get("mcp_server_strategies") or {}
        for server in peer:
            if server.startswith("vac-"):
                assert peer[server] == "item_actor_sso"
    mine = _wf()["definition"]["mcp_server_strategies"]
    assert set(mine) == set(VAC)
    assert set(mine.values()) == {"item_actor_sso"}


def test_the_pack_default_is_still_user_so_the_override_is_what_matters():
    """Khai ở cấp pack vẫn là 'user' — chính khối của WF mới quyết định."""
    entry = next(s for s in _pack()["mcp_servers"] if s["server_key"] == "vac-person-lookup")
    assert entry["token_strategy"] == "user"


def test_the_steps_still_act_as_the_monitor():
    steps = {s["id"]: s for s in _wf()["definition"]["steps"]}
    for sid in ("s01a_get_person_by_lcv", "s01d_get_history"):
        assert steps[sid]["for_each"]["actor_from"] == "${cust.monitor_email}"


def test_it_still_only_reads():
    tools = [s["skill_ref"]["skill_id"] for s in _wf()["definition"]["steps"] if s.get("skill_ref")]
    assert not any("update" in t or "create" in t or "push" in t for t in tools)


def test_the_overlay_says_the_same():
    overlay = _pack("authoring/" + PACK)["workflows"][WF]
    assert overlay["mcp_server_strategies"] == {s: "item_actor_sso" for s in VAC}


def test_versions():
    assert _wf()["version"] == "2.4.0"
    assert _pack("authoring/" + PACK)["workflows"][WF]["version"] == "2.4.0"
