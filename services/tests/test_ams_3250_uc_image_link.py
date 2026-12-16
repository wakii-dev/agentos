"""#3250 (spec ams-image-link-reupload, tiếp #3100 / #3157) — lớp kiểm trong SR-16.1 và SR-18.1.

W1-01 đã ghim ``ams_ticket_required_check`` 1.6.0 (ảnh dán dạng link không tính là ảnh +
``image_link_only``). Hai use case này còn ghim bản cũ (SR-16.1 1.4.0 đếm link là ảnh QR ⇒ ticket
"đủ"; SR-18.1 1.2.0 không nhắc upload lại), nên ở các ngoại lệ không qua W1-01 vẫn sai.

Đỏ khi gỡ: ghim ``s00r_required`` / ``s00l_comment_history`` quay về 1.4.0 / 1.2.0.
Không đổi gì khác: các cột UC đọc (``complete``, ``missing_text``) không đổi khi ticket có ảnh thật.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.skills.contract_trial import bind_usage
from services.runtime.specs.interpreter import Interpreter

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W5 = "ams-w5-customer-vaccination-data.json"
FRAG = "authoring/fragments/wf_ams_sr_{}.json"
UCS = {"wf_ams_sr_16_1": ("SR-16.1", "qr_otp", "16_1"), "wf_ams_sr_18_1": ("SR-18.1", "image", "18_1")}
STEPS = ("s00r_required", "s00l_comment_history")
IMG = [{"id": "1", "filename": "qr.png", "mime_type": "image/png"}]
LINK = {"body": "!https://cvx-prod.example.com/room/a.png?X-Amz-Expires=3600&x-id=GetObject!",
        "created": "2026-12-15T04:10:00.000+0000", "author": "66656"}


def _load(rel: str) -> dict:
    return json.loads((PACKS / rel).read_text("utf-8"))


def _steps(source: str, wid: str) -> dict:
    if source == "pack":
        wf = next(w for w in _load(W5)["workflows"] if w["id"] == wid)
        return {s["id"]: s for s in wf["definition"]["steps"]}
    return {s["id"]: s for s in _load(FRAG.format(UCS[wid][2]))["workflow"]["definition"]["steps"]}


def _rules(uc: str) -> list[dict]:
    table = next(t for t in _load("ams-w1-ticket-coordination.json")["tables"] if t["name"] == "ams_required_fields")
    return [r for r in table["rows"] if r["use_case"] == uc]


def _check(version: str, uc: str, *, description: str = "", comments=None, attachments=None) -> dict:
    entry = next(e for e in _load("library-ams-intake.json")["skills"]
                 if (e["skill_id"], e["version"]) == ("ams_ticket_required_check", version))
    row = {"use_case": uc, "required": _rules(uc), "summary": "", "description": description,
           "comments": comments or [], "attachments": attachments or [], "provided": {},
           "agent_comment_times": []}
    out = asyncio.run(Interpreter().run_skill_spec(bind_usage(entry, {}), {"rows": pd.DataFrame([row])}))
    return out.outputs["rows_derived"].to_dict("records")[0]


@pytest.mark.parametrize("source", ["pack", "fragment"])
@pytest.mark.parametrize("wid", sorted(UCS))
def test_both_checks_pin_the_w1_01_version(source, wid):
    steps = _steps(source, wid)
    for sid in STEPS:
        assert steps[sid]["skill_ref"] == {"skill_id": "ams_ticket_required_check", "version": "1.6.0"}, (wid, sid)


@pytest.mark.parametrize("wid", sorted(UCS))
def test_pack_and_fragment_pin_the_same_skill_and_version(wid):
    assert {s: _steps("pack", wid)[s]["skill_ref"] for s in STEPS} == \
        {s: _steps("fragment", wid)[s]["skill_ref"] for s in STEPS}


@pytest.mark.parametrize("wid", sorted(UCS))
def test_link_only_ticket_is_not_complete_and_flags_reupload(wid):
    uc, field, _ = UCS[wid]
    label = next(r["label"] for r in _rules(uc) if r["field"] == field)
    in_comment = _check("1.6.0", uc, comments=[LINK])
    in_description = _check("1.6.0", uc, description=LINK["body"])
    for got in (in_comment, in_description):
        assert got["complete"] == 0
        assert got["image_link_only"] == 1
        assert label in got["missing_text"]


@pytest.mark.parametrize("wid", sorted(UCS))
def test_real_attachment_still_counts_whatever_links_the_ticket_carries(wid):
    uc, field, _ = UCS[wid]
    label = next(r["label"] for r in _rules(uc) if r["field"] == field)
    got = _check("1.6.0", uc, comments=[LINK], attachments=IMG)
    assert got["image_link_only"] == 0
    assert label not in got["missing_text"]


@pytest.mark.parametrize("wid", sorted(UCS))
@pytest.mark.parametrize("text", ["", "mã LCV LP00123456 mã TCQG 123456789012345 shop 58123"])
def test_columns_the_uc_reads_do_not_change_for_a_ticket_without_links(wid, text):
    """Ticket không có link ảnh: 1.6.0 cho đúng ``complete`` / ``missing_text`` như bản cũ đang ghim."""
    uc, _, _ = UCS[wid]
    old = {"wf_ams_sr_16_1": "1.4.0", "wf_ams_sr_18_1": "1.2.0"}[wid]
    for atts in ([], IMG):
        a, b = _check(old, uc, description=text, attachments=atts), _check("1.6.0", uc, description=text, attachments=atts)
        for col in ("complete", "missing_text", "missing_list", "has_rules"):
            assert a[col] == b[col], (wid, atts, col, a[col], b[col])
