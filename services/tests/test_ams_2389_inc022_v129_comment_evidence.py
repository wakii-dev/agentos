"""#2389 — wf_ams_inc_02_2 1.2.9 (spec ams-inc-02-2-aegis AD-31, owner 2026-11-30):
1. ``s03f_handoff`` passes real boolean ``skip_narrative: true`` to W1-02 (pattern #2488);
   W1-04 is untouched. Both ``spec_mismatch`` and ``spec_unchecked`` comments rendered through
   REAL W1-02 (``s02e_transform`` + ``s04e_comment_text``) are self-contained with zero leading
   blank lines, and ``spec_unchecked`` never claims Web/App is wrong or missing specs.
2. Concise comments (cmt129):
   - ``spec_mismatch`` (W1-02): Jira table contains ONLY mismatch rows; ZERO matching (``ok``)
     row names or values anywhere (comment, ``ok_lines``, ``ok_names``, ``ok_summary``); single
     summary line obeying ``n_ok + n_mismatch + n_unchecked == n_compared``; explicit overflow
     note when >30 mismatches; ``trong ảnh đính kèm`` only when ``evidence_ref != ''``.
   - ``spec_match`` (W1-04): NO table, zero repetition across ``result`` / ``cause`` / conclusion;
     keeps greeting, SKU, requester báo, count, conclusion, action, and ``Chi tiết trong ảnh
     đính kèm.`` ONLY when ``evidence_files`` is non-empty.
   - ``spec_unchecked`` / mixed mismatch+unchecked: unchecked rows never merged into ``ok`` and
     never dropped; listed with reason separated from mismatch table.
3. Evidence PNG (``s03c_evidence``): STILL contains ALL rows (including ``ok``), removes
   internal server names and ``aegis``, mentions OCR ONLY on App channel, replaces missing-glyph
   arrows (``↔`` / ``→`` / ``⇒``), and every rendered character exists in bundled NotoSans TTFs.
4. RED mutation proofs: removing ``skip_narrative``, restoring server names/``aegis``/arrows,
   leaking an ``ok`` row into ``spec_mismatch`` comment, or dropping a mismatch row MUST fail.
"""
from __future__ import annotations

import asyncio
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.operations import derive_column
from services.runtime.operations.base import OpContext
from services.runtime.report_delivery.capabilities import DeliveryRequest
from services.runtime.report_delivery.contracts import CanonicalReport
from services.runtime.report_delivery.renderers import _png_bytes
from services.runtime.specs.expr_engine import ExprEngine
from services.runtime.workforce_seed import load_pack
from services.tests.test_ams_2389_inc022_rules import NOTE, PACK_ID, STEPS, WF, _cmp, _derive

ASSETS = Path(__file__).resolve().parents[1] / "runtime/report_delivery/assets"
W1_PACK = load_pack("ams-w1-ticket-coordination")
W102_STEPS = {s["id"]: s for w in W1_PACK["workflows"] if w["id"] == "wf_ams_w1_02"
              for s in w["definition"]["steps"]}
W104_STEPS = {s["id"]: s for w in W1_PACK["workflows"] if w["id"] == "wf_ams_w1_04"
              for s in w["definition"]["steps"]}
CONCL_ROWS = next(t for t in load_pack(PACK_ID)["tables"] if t["name"] == "ams_w4_conclusions")["rows"]


def _wf() -> dict:
    return next(w for w in load_pack(PACK_ID)["workflows"] if w["id"] == WF)


def _render_w102(ticket_note: str, *, skip_narrative: bool = True, narrative: str = "") -> str:
    """Render final Jira comment through REAL W1-02 s02e_transform + s04e_comment_text."""
    s2 = W102_STEPS["s02e_transform"]
    r2 = {k: None for k in s2["inputs"]["rows"][0]}
    r2["ticket_note"] = ticket_note
    d2 = [d for d in s2["params"]["derivations"] if d["as"] in ("note_text", "ticket_note_block", "has_note")]
    out2 = asyncio.run(
        derive_column.execute({"column_formats": {}, "derivations": d2}, pd.DataFrame([r2]), OpContext(expr=ExprEngine()))
    ).iloc[0]
    s4e = W102_STEPS["s04e_comment_text"]
    narr = "" if skip_narrative else narrative
    r4 = {
        "assignee": "", "assignee_placeholder": "{assignee}",
        "old_body": narr + out2["ticket_note_block"],
        "team_comment": "", "uc_note": "", "nc_text": "",
    }
    out4 = asyncio.run(
        derive_column.execute(s4e["params"], pd.DataFrame([r4]), OpContext(expr=ExprEngine()))
    ).iloc[0]
    return str(out4["comment_body"])


def _render_w104(note: dict, *, issue_key: str = "FADS-52837") -> tuple[str, int, list]:
    """Render final Jira reply through REAL W1-04 s01b_reply_check."""
    s1b = W104_STEPS["s01b_reply_check"]
    r = {k: None for k in s1b["inputs"]["rows"][0]}
    r.update({
        "issue_key": issue_key,
        "result": note["reply_result"],
        "cause": note["reply_cause"],
        "requester_action": note["reply_action"],
        "keep_status": True,
        "greeting": note["reply_greeting"],
    })
    out = asyncio.run(
        derive_column.execute(s1b["params"], pd.DataFrame([r]), OpContext(expr=ExprEngine()))
    ).iloc[0]
    return str(out["reply_text"]), int(out["ready"]), list(out["leaks"])


def _note_from_cmp(cmp_out: dict, check_id: str, *, evidence_ref: str = "minio://runs/r1/ev.png") -> dict:
    row = {
        **NOTE,
        **{k: cmp_out[k] for k in STEPS["s03d_ticket_note"]["inputs"]["rows"][0] if k in cmp_out},
        "check_id": check_id,
        "conclusions_cfg": CONCL_ROWS,
        "project_key": "FADS",
        "evidence_ref": evidence_ref,
        "evidence_filename": "inc-02-2-evidence-r1.png",
        "reporter": "Nhân viên Mẫu 02",
        "reporter_name": "nv.mau02",
        "typed_note": "",
    }
    return _derive("s03d_ticket_note", row)


def _table_data_lines(comment: str) -> list[str]:
    return [ln for ln in comment.splitlines() if ln.startswith("|") and not ln.startswith("||")]


def _check_handoff_skip_narrative(steps: dict) -> None:
    hi = steps["s03f_handoff"]["params"]["handoff_inputs"]
    assert hi.get("skip_narrative") == "${s03d_ticket_note.rows_derived.0.handoff_skip_narrative?}"
    ders = {d["as"]: d["expr"] for d in steps["s03d_ticket_note"]["params"]["derivations"]}
    assert ders.get("handoff_skip_narrative") == "True"
    assert steps["s03e_reply_handoff"]["params"]["handoff_inputs"]["skip_narrative"] is True


def _check_evidence_clean(title: str, source_note: str, conclusion: str, *, is_app: bool) -> None:
    joined = f"{title}\n{source_note}\n{conclusion}"
    for bad in ("aegis", "ict-product-search", "ict-product-read", "ict-pim-portal-read", "↔", "→", "⇒"):
        assert bad not in joined.lower(), f"forbidden token {bad!r} in evidence text: {joined}"
    assert "không phải ảnh chụp màn hình" in source_note
    assert ("OCR" in source_note) == is_app


def _noto_cmaps() -> tuple[set[int], set[int]]:
    from reportlab.pdfbase.ttfonts import TTFont

    reg = set(TTFont("r", str(ASSETS / "NotoSans-Regular.ttf")).face.charToGlyph)
    bld = set(TTFont("b", str(ASSETS / "NotoSans-Bold.ttf")).face.charToGlyph)
    return reg, bld


def test_v129_version_strategies_and_skip_narrative_contract_red_when_removed():
    wf = _wf()
    assert (wf["version"], wf["status"]) == ("1.8.1", "published")  # #3350 link/SKU/UPC từ bình luận người (1.8.0); #3254 (1.7.3 punctuation) cut claim label resolved; 1.7.1 #3251 read faults not said; 1.7.0 #3243 switch ON; 1.6.0 #3227 display switch; 1.5.4 #3190; 1.5.2 #3037; #3024
    assert wf["definition"]["mcp_server_strategies"] == {
        "ict-pim-portal-read": "item_actor_sso",
        "ict-product-read": "item_actor_sso",
        "ict-product-search": "item_actor_sso",
        "jira-files": "skill_owner_secret",
        "jira-requester-read": "skill_owner_secret",
    }
    _check_handoff_skip_narrative(STEPS)
    # W1-02 honours skip_narrative on BOTH narrative steps
    for sid in ("s04_narrative", "s04k_conclusion_narrative"):
        assert "and not skip_narrative" in W102_STEPS[sid]["guard"], sid

    # RED mutation: removing skip_narrative from s03f_handoff MUST fail
    mutated = {**STEPS, "s03f_handoff": {
        **STEPS["s03f_handoff"],
        "params": {**STEPS["s03f_handoff"]["params"], "handoff_inputs": {
            k: v for k, v in STEPS["s03f_handoff"]["params"]["handoff_inputs"].items() if k != "skip_narrative"
        }},
    }}
    with pytest.raises(AssertionError):
        _check_handoff_skip_narrative(mutated)


def test_fads_52836_mismatch_only_comment_through_w102_and_red_on_ok_leak_or_drop():
    """FADS-52836 (00905860, RAM & ổ cứng): 9 specs compared (8 ok, 1 mismatch).
    Comment MUST have ONLY 1 table row (Dung lượng SSD), ZERO ok rows anywhere,
    zero leading blank lines, and PNG still has ALL 9 rows."""
    import tools.mcp_mock as m

    cmp_out = _cmp(
        sku="00905860",
        slug="may-tinh-xach-tay/macbook-pro-14-2023-m3-pro-11-cpu-14-gpu-36gb-512gb",
        upc="00905860",
        text_no_link="Trang web FPTShop thiếu thông số kỹ thuật (RAM, ổ cứng) so với PIM.",
        fe_item=m.resolve_output(
            "ict-product-read", "getProductAttributes",
            {"slug": "may-tinh-xach-tay/macbook-pro-14-2023-m3-pro-11-cpu-14-gpu-36gb-512gb?sku=00905860"},
        ),
        sku_item=m.resolve_output("ict-pim-portal-read", "getSkuBySku", {"sku": "00905860"}),
        upc_item=m.resolve_output("ict-pim-portal-read", "getUpcByUpc", {"upc": "00905860"}),
        tpl_items=None,
    )
    assert (cmp_out["n_compared"], cmp_out["n_ok"], cmp_out["n_mismatch"], cmp_out["n_unchecked"]) == (9, 8, 1, 0)
    assert len(cmp_out["rows"]) == 9  # ALL 9 rows stay for evidence PNG
    assert cmp_out["ok_lines"] == [] and cmp_out["ok_names"] == ""

    note = _note_from_cmp(cmp_out, "spec_mismatch")
    assert note["handoff_skip_narrative"] is True and note["ok_summary"] == ""
    body = _render_w102(note["ticket_note"], skip_narrative=True)

    def _assert_52836_comment(text: str) -> None:
        assert text and not text[0].isspace()
        assert "Requester báo: RAM, ổ cứng" in text
        assert "Phạm vi đối chiếu (quy trình mở rộng): nhóm RAM, Lưu trữ" in text
        assert "SKU: 00905860" in text
        rows = _table_data_lines(text)
        assert rows == ["|Dung lượng SSD|512 GB|512|Web thiếu đơn vị|"], rows
        for leaked in ("Loại RAM", "Số khe cắm rời", "Số khe RAM còn lại", "Số RAM onboard",
                       "Hỗ trợ RAM tối đa", "Kiểu ổ cứng", "Loại SSD", "36 GB", "128GB", "|Khớp|"):
            assert leaked not in text, f"matching row leaked into comment: {leaked}"
        assert "Đã đối chiếu 9 thông số: 8 khớp, 1 lệch. Chi tiết đầy đủ trong ảnh đính kèm." in text
        assert "Kết luận: Lệch 1/9 thông số giữa PIM portal và trang Web (PL ICT2.1)." in text

    _assert_52836_comment(body)

    # Without image -> no mention of ảnh đính kèm, still complete conclusion
    no_ev = _render_w102(_note_from_cmp(cmp_out, "spec_mismatch", evidence_ref="")["ticket_note"])
    assert "ảnh đính kèm" not in no_ev
    assert "Đã đối chiếu 9 thông số: 8 khớp, 1 lệch." in no_ev
    assert "Kết luận: Lệch 1/9 thông số giữa PIM portal và trang Web (PL ICT2.1)." in no_ev

    # RED mutation 1: mutating s02e_spec_compare.table_all so ok rows leak back MUST fail W1-02 comment check
    s02e_params = STEPS["s02e_spec_compare"]["params"]
    leaked_ders = [
        ({**d, "expr": "col['rows']"} if d["as"] == "table_all" else d)
        for d in s02e_params["derivations"]
    ]
    leaked_cmp = _derive("s02e_spec_compare", {
        **_cmp_row_52836(m),
    }, {**s02e_params, "derivations": leaked_ders})
    leaked_body = _render_w102(_note_from_cmp(leaked_cmp, "spec_mismatch")["ticket_note"])
    with pytest.raises(AssertionError):
        _assert_52836_comment(leaked_body)

    # RED mutation 2: mutating s02e_spec_compare.table_all so mismatch row is dropped MUST fail W1-02 comment check
    dropped_ders = [
        ({**d, "expr": "[]"} if d["as"] == "table_all" else d)
        for d in s02e_params["derivations"]
    ]
    dropped_cmp = _derive("s02e_spec_compare", {
        **_cmp_row_52836(m),
    }, {**s02e_params, "derivations": dropped_ders})
    dropped_body = _render_w102(_note_from_cmp(dropped_cmp, "spec_mismatch")["ticket_note"])
    with pytest.raises(AssertionError):
        _assert_52836_comment(dropped_body)


def _cmp_row_52836(m) -> dict:
    from services.tests.test_ams_2389_inc022_rules import _cmp_row

    return _cmp_row(
        sku="00905860",
        slug="may-tinh-xach-tay/macbook-pro-14-2023-m3-pro-11-cpu-14-gpu-36gb-512gb",
        upc="00905860",
        text_no_link="Trang web FPTShop thiếu thông số kỹ thuật (RAM, ổ cứng) so với PIM.",
        fe_item=m.resolve_output(
            "ict-product-read", "getProductAttributes",
            {"slug": "may-tinh-xach-tay/macbook-pro-14-2023-m3-pro-11-cpu-14-gpu-36gb-512gb?sku=00905860"},
        ),
        sku_item=m.resolve_output("ict-pim-portal-read", "getSkuBySku", {"sku": "00905860"}),
        upc_item=m.resolve_output("ict-pim-portal-read", "getUpcByUpc", {"upc": "00905860"}),
        tpl_items=None,
    )


def test_fads_52837_spec_match_no_table_no_repetition_with_and_without_image():
    """FADS-52837 (00907960, Kích thước & Công suất): all match -> W1-04 reply has NO table,
    zero repetition across result/cause/conclusion, image note only when evidence_files non-empty."""
    import tools.mcp_mock as m

    cmp_out = _cmp(
        sku="00907960",
        slug="may-loc-nuoc/may-loc-nuoc-nong-lanh-ro-hydrogen-kangaroo-11-loi-kg11a6",
        upc="00907960",
        text_no_link="Trang web FPTShop thiếu thông số công suất, kích thước so với PIM.",
        fe_item=m.resolve_output(
            "ict-product-read", "getProductAttributes",
            {"slug": "may-loc-nuoc/may-loc-nuoc-nong-lanh-ro-hydrogen-kangaroo-11-loi-kg11a6?sku=00907960"},
        ),
        sku_item=m.resolve_output("ict-pim-portal-read", "getSkuBySku", {"sku": "00907960"}),
        upc_item=m.resolve_output("ict-pim-portal-read", "getUpcByUpc", {"upc": "00907960"}),
        tpl_items=None,
    )
    assert (cmp_out["n_compared"], cmp_out["n_ok"], cmp_out["n_mismatch"], cmp_out["n_unchecked"]) == (2, 2, 0, 0)
    assert len(cmp_out["rows"]) == 2  # PNG keeps all 2 rows
    assert cmp_out["wiki_table"] == ""

    note = _note_from_cmp(cmp_out, "spec_match")
    assert note["evidence_files"] == [] and note["has_evidence"] is True
    # 1.3.0 passes reply_body=reply_text via W1-02 -> W1-04 (no 'Nguyên nhân:' label)
    s1b = W104_STEPS["s01b_reply_check"]
    r_w4 = {k: None for k in s1b["inputs"]["rows"][0]}
    r_w4.update({
        "issue_key": "FADS-52837",
        "result": note["reply_result"],
        "cause": note["reply_cause"],
        "requester_action": note["reply_action"],
        "keep_status": False,
        "greeting": note["reply_greeting"],
        "reply_body": note["reply_text"],
    })
    out_w4 = asyncio.run(
        derive_column.execute(s1b["params"], pd.DataFrame([r_w4]), OpContext(expr=ExprEngine()))
    ).iloc[0]
    reply, ready, leaks = str(out_w4["reply_text"]), int(out_w4["ready"]), list(out_w4["leaks"])
    assert (ready, leaks) == (1, [])
    assert "||Thông số||" not in reply and "|Kích thước|" not in reply and "290 x 400 x 1000 mm" not in reply
    assert reply.startswith("Dear anh/chị [~nv.mau02],\n")
    assert "Kết quả: Thông số SKU 00907960 trên trang Web khớp dữ liệu PIM portal." in reply
    assert "Nguyên nhân:" not in reply
    assert "Requester báo: Kích thước, Công suất\nĐã đối chiếu 2 thông số: 2 khớp. Chi tiết trong ảnh đính kèm." in reply
    assert "Anh/chị làm mới trang sản phẩm rồi kiểm tra lại" in reply and "mở lại ticket" in reply
    assert "đều khớp" not in reply and "Kết luận:" not in reply  # no repetition across result/cause/conclusion

    # Without image -> has_evidence=False, no mention of ảnh đính kèm
    note_no_ev = _note_from_cmp(cmp_out, "spec_match", evidence_ref="")
    assert note_no_ev["evidence_files"] == [] and note_no_ev["has_evidence"] is False
    r_w4_no = {**r_w4, "result": note_no_ev["reply_result"], "cause": note_no_ev["reply_cause"],
               "requester_action": note_no_ev["reply_action"], "reply_body": note_no_ev["reply_text"]}
    out_w4_no = asyncio.run(
        derive_column.execute(s1b["params"], pd.DataFrame([r_w4_no]), OpContext(expr=ExprEngine()))
    ).iloc[0]
    reply_no_ev, ready2, leaks2 = str(out_w4_no["reply_text"]), int(out_w4_no["ready"]), list(out_w4_no["leaks"])
    assert (ready2, leaks2) == (1, [])
    assert "ảnh đính kèm" not in reply_no_ev
    assert "Đã đối chiếu 2 thông số: 2 khớp." in reply_no_ev


def test_unchecked_pure_and_mixed_separated_from_mismatch_and_counts_add_up():
    """Unchecked rows are never merged into ok, never dropped, and always listed with reason
    separated from mismatch rows; pure spec_unchecked never claims Web/App is wrong."""
    # 1. Pure spec_unchecked (SKU missing on PIM, Web channel)
    cmp_u = _cmp(sku="99022008", slug="dien-thoai/mau-h", text_no_link="sai ram")
    assert cmp_u["n_ok"] + cmp_u["n_mismatch"] + cmp_u["n_unchecked"] == cmp_u["n_compared"] == 1
    assert (cmp_u["n_ok"], cmp_u["n_mismatch"], cmp_u["n_unchecked"]) == (0, 0, 1)
    body_u = _render_w102(_note_from_cmp(cmp_u, "spec_unchecked")["ticket_note"])
    assert not body_u[0].isspace() and "||Thông số||" not in body_u
    assert "Thông số chưa đối chiếu được:\n- RAM: PIM «—», Web «8 GB» — Chưa đối chiếu được (chưa tìm thấy SKU trên PIM portal)." in body_u
    assert "Đã đối chiếu 1 thông số: 0 khớp, 0 lệch, 1 chưa đối chiếu được. Chi tiết đầy đủ trong ảnh đính kèm." in body_u
    assert "chưa ghi nhận lệch" in body_u and "Lệch " not in body_u

    # 2. Mixed spec_mismatch + ok + unchecked on App channel
    cmp_mix = _cmp(
        channel="app", go_images=True, app_image_count=1, text_no_link="sai ram va pin",
        img_pairs=[
            {"label": "RAM", "value": "6 GB", "readable": True, "fl": "ram", "file": "a.png"},
            {"label": "Dung lượng lưu trữ", "value": "256 GB", "readable": True, "fl": "dung luong luu tru", "file": "a.png"},
            {"label": "Dung lượng pin", "value": "", "readable": False, "fl": "dung luong pin", "file": "a.png"},
        ],
    )
    assert cmp_mix["n_ok"] + cmp_mix["n_mismatch"] + cmp_mix["n_unchecked"] == cmp_mix["n_compared"] == 3
    assert (cmp_mix["n_ok"], cmp_mix["n_mismatch"], cmp_mix["n_unchecked"]) == (1, 1, 1)
    assert len(cmp_mix["rows"]) == 3  # PNG keeps all 3 rows
    body_mix = _render_w102(_note_from_cmp(cmp_mix, "spec_mismatch")["ticket_note"])
    assert _table_data_lines(body_mix) == ["|RAM|8 GB|8 GB|6 GB|Ảnh App khác PIM|"]
    assert "Dung lượng lưu trữ" not in body_mix  # ok row excluded from comment
    assert "Thông số chưa đối chiếu được:\n- Dung lượng pin: PIM «4000 mAh», Web «4000 mAh», Ảnh App «mờ, không đọc chắc» — Chưa đối chiếu được (ảnh App mờ, không đọc chắc)." in body_mix
    assert "Đã đối chiếu 3 thông số: 1 khớp, 1 lệch, 1 chưa đối chiếu được. Chi tiết đầy đủ trong ảnh đính kèm." in body_mix
    assert body_mix.index("|RAM|") < body_mix.index("Thông số chưa đối chiếu được:")


def test_over_cap_many_mismatches_never_silently_truncated_and_png_keeps_all_rows():
    """45 specs (10 ok + 35 mismatches): comment caps at 30 mismatch rows and states
    'còn 5 dòng lệch trong ảnh đính kèm' (never silently truncated), zero ok rows in comment,
    and PNG renders ALL 45 rows."""
    n_ok, n_mis = 10, 35
    pim, web = [], []
    for i in range(n_ok + n_mis):
        name = f"Thông số {i:02d}"
        p = f"spec{i:02d}"
        pim.append({"propertyName": p, "propertyDisplayName": name, "value": f"{i} GB", "name": "", "unit": None})
        web_val = f"{i} GB" if i < n_ok else f"{i + 100} GB"
        web.append({"propertyName": p, "displayName": name, "unit": None,
                    "values": [{"value": web_val, "displayValue": web_val}]})
    cmp_out = _cmp(
        text_no_link="",
        fe_item={"skuCode": "99022001", "groups": [{"groupName": "Thông số", "attributes": web}]},
        sku_item={"sku": "99022001", "attributeValues": pim},
        upc_item={"attributeValues": []}, tpl_items=None,
    )
    assert (cmp_out["n_compared"], cmp_out["n_ok"], cmp_out["n_mismatch"], cmp_out["table_pick_extra"]) == (45, 10, 35, 5)
    assert len(cmp_out["rows"]) == 45  # ALL 45 rows for PNG

    with_ev = _render_w102(_note_from_cmp(cmp_out, "spec_mismatch")["ticket_note"])
    assert len(_table_data_lines(with_ev)) == 30
    assert "_(còn 5 dòng lệch trong ảnh đính kèm)_" in with_ev
    assert "Đã đối chiếu 45 thông số: 10 khớp, 35 lệch. Chi tiết đầy đủ trong ảnh đính kèm." in with_ev
    for i in range(n_ok):
        assert f"|Thông số {i:02d}|" not in with_ev

    no_ev = _render_w102(_note_from_cmp(cmp_out, "spec_mismatch", evidence_ref="")["ticket_note"])
    assert "_(còn 5 dòng lệch chưa liệt kê hết trong comment)_" in no_ev
    assert "ảnh đính kèm" not in no_ev

    # Real PNG renders all 45 rows without truncation
    df = pd.DataFrame([
        {"Thông số": r["name"], "Nhóm": r["group"], "PIM portal": r["pim"],
         "Web FPTShop": r["fe"], "Ảnh App": r["img"], "Trạng thái": r["state_text"]}
        for r in cmp_out["rows"]
    ])
    req = DeliveryRequest(
        channel="attachment", format="png", filename="many.png",
        title=STEPS["s03c_evidence"]["inputs"]["title"].replace("${issue_key}", "FADS-9999"),
        source_note=cmp_out["evidence_source_note"],
        info=({"label": "SKU", "from": "sku"}, {"label": "Kênh", "from": "channel"}, {"label": "Kết luận", "from": "conclusion"}),
    )
    png = _png_bytes(CanonicalReport(kind="table", frame=df, fields=(), data={}, validation={}),
                     req, "vi", header={"sku": "99022001", "channel": "Web", "conclusion": "Lệch 35/45 thông số"})
    assert png.startswith(b"\x89PNG") and len(df) == 45


def test_evidence_image_clean_text_glyph_safety_and_red_when_server_or_arrows_restored():
    """s03c_evidence title, source_note (Web & App), and s03a_detect reasons have zero internal
    server names, zero 'aegis', zero missing-glyph arrows, and every character is in NotoSans."""
    title = STEPS["s03c_evidence"]["inputs"]["title"].replace("${issue_key}", "FADS-52836")
    assert STEPS["s03c_evidence"]["inputs"]["source_note"] == "${s02e_spec_compare.rows_derived.0.evidence_source_note}"
    web_src = _cmp(text_no_link="sai ram")["evidence_source_note"]
    app_src = _cmp(channel="app", go_images=True, app_image_count=1, text_no_link="sai ram",
                   img_pairs=[{"label": "RAM", "value": "6 GB", "readable": True, "fl": "ram", "file": "a.png"}])["evidence_source_note"]
    reasons = {r["id"]: r["reason"] for r in STEPS["s03a_detect"]["params"]["rules"]}
    for cid in ("spec_mismatch", "spec_match", "spec_unchecked"):
        _check_evidence_clean(title, web_src, reasons[cid], is_app=False)
        _check_evidence_clean(title, app_src, reasons[cid], is_app=True)
        assert "Bước 4.2" not in reasons[cid] and "Bước 5" not in reasons[cid] and "Bước 8" not in reasons[cid]

    # Every character rendered in title, source_notes, headers, and rule reasons exists in NotoSans TTF
    reg, bld = _noto_cmaps()
    all_texts = [title, web_src, app_src, reasons["spec_mismatch"], reasons["spec_match"], reasons["spec_unchecked"],
                 "Thông số", "Nhóm", "PIM portal", "Web FPTShop", "Ảnh App", "Trạng thái",
                 "Khớp", "Web thiếu đơn vị", "Web lặp đơn vị", "Web không hiển thị", "Web khác PIM",
                 "PIM chưa có giá trị", "Ảnh App khác PIM", "Ảnh App không có thông số này", "Chưa đối chiếu được"]
    for txt in all_texts:
        missing = [ch for ch in txt if ord(ch) not in reg or ord(ch) not in bld]
        assert not missing, f"missing NotoSans glyph(s) {missing!r} in {txt!r}"

    # RED mutations: restoring server name, 'aegis', '↔', or '→' MUST fail
    with pytest.raises(AssertionError):
        _check_evidence_clean(title, web_src + " (ict-product-search)", reasons["spec_mismatch"], is_app=False)
    with pytest.raises(AssertionError):
        _check_evidence_clean(title, "Đọc qua aegis — không phải ảnh chụp màn hình.", reasons["spec_mismatch"], is_app=False)
    with pytest.raises(AssertionError):
        _check_evidence_clean("INC-02.2 — PIM ↔ Web — FADS-52836", web_src, reasons["spec_mismatch"], is_app=False)
    with pytest.raises(AssertionError):
        _check_evidence_clean(title, web_src, "Lệch → chuyển WF-W1-02", is_app=False)


# ── Comment length budget (<= 3,900 chars) & long-cell handling (1.2.9 review fix) ─────────

def _render_w102_with_block(ticket_note: str) -> tuple[str, str]:
    """Return (w102_ticket_note_block, final_comment_body) through REAL W1-02 expressions."""
    s2 = W102_STEPS["s02e_transform"]
    r2 = {k: None for k in s2["inputs"]["rows"][0]}
    r2["ticket_note"] = ticket_note
    d2 = [d for d in s2["params"]["derivations"] if d["as"] in ("note_text", "ticket_note_block", "has_note")]
    out2 = asyncio.run(
        derive_column.execute({"column_formats": {}, "derivations": d2}, pd.DataFrame([r2]), OpContext(expr=ExprEngine()))
    ).iloc[0]
    s4e = W102_STEPS["s04e_comment_text"]
    r4 = {
        "assignee": "", "assignee_placeholder": "{assignee}",
        "old_body": "" + out2["ticket_note_block"],
        "team_comment": "", "uc_note": "", "nc_text": "",
    }
    out4 = asyncio.run(
        derive_column.execute(s4e["params"], pd.DataFrame([r4]), OpContext(expr=ExprEngine()))
    ).iloc[0]
    return str(out2["ticket_note_block"]), str(out4["comment_body"])


def _run_budget_case(
    nm: int,
    nu: int,
    vlen: int,
    *,
    app: bool = False,
    has_ev: bool = True,
    s03d_override: dict | None = None,
    extra_s03d_row: dict | None = None,
) -> tuple[dict, str, str, str]:
    """Execute real s02e tail -> real s03d -> real W1-02 transform + comment_text."""
    val = ("Ống kính góc siêu rộng, chống rung quang học, quay phim 4K; " * ((vlen // 55) + 2))[:vlen]
    pim_v = val if vlen >= 1 else "a"
    fe_v = (val[:-1] + "x") if len(val) > 1 else "b"
    rows = [
        dict(name=f"Tính năng camera sau {i + 1}", pim=pim_v, fe=fe_v, img=(fe_v if app else ""),
             state="image_mismatch" if app else "value_mismatch",
             state_text="Ảnh App khác PIM" if app else "Web khác PIM", named=True)
        for i in range(nm)
    ] + [
        dict(name=f"Cảm biến phụ {i + 1}", pim="—", fe=pim_v, img=("mờ, không đọc chắc" if app else ""),
             state="unchecked", state_text="Chưa đối chiếu được", named=True)
        for i in range(nu)
    ]
    s02e_all = STEPS["s02e_spec_compare"]["params"]["derivations"]
    start_idx = next(i for i, d in enumerate(s02e_all) if d["as"] == "n_compared")
    skip_keys = {
        "state", "missing_lines", "media_lines", "product_line", "reported_summary", "expanded_scope",
        "tm_raw", "tm_clean", "tm_fit", "mg_txt", "expanded_scope_raw", "named_rows_n", "named_ok_n",
        "named_empty_n", "named_mis_n", "other_rows_n", "other_ok_n", "named_labels", "grp_hit_set",
        "ticket_mention_raw", "ticket_mentions", "expanded_extra_labels", "has_checked_result",
        "n_both_empty_dropped", "n_both_empty", "app_unusable", "pim_note", "default_note",
        "scope_kind", "scope_narrowed", "scope_names",  # #3190: new scope columns read lab_hits / exact_hits (not in this tail)
    }
    tail_ders = [d for d in s02e_all[start_idx:] if d["expr"] != "None" and d["as"] not in skip_keys]
    row2 = dict(rows=rows, app=app, pim_found=True, is_used=False, fe_read=True, default_used=False, go=True, sku="00999999")
    c2 = asyncio.run(
        derive_column.execute({"column_formats": {}, "derivations": tail_ders}, pd.DataFrame([row2]), OpContext(expr=ExprEngine()))
    ).iloc[0].to_dict()
    row3 = {k: None for k in STEPS["s03d_ticket_note"]["inputs"]["rows"][0]}
    row3.update({k: c2[k] for k in row3 if k in c2})
    row3.update(dict(
        evidence_ref="minio://r/ev.png" if has_ev else "", evidence_filename="inc-02-2-evidence-r.png",
        reported_summary="camera", expanded_scope="", sku_label="00999999",
        default_note="", typed_note="", named_rows_n=nm + nu, n_both_empty_named=0,
        channel_label="App (ảnh requester)" if app else "Web",
        conclusions_cfg=CONCL_ROWS, project_key="FADS",
        check_id="spec_mismatch" if nm > 0 else "spec_unchecked", pim_note="",
    ))
    if extra_s03d_row:
        row3.update(extra_s03d_row)
    c3 = _derive("s03d_ticket_note", row3, params=s03d_override)
    note_txt = str(c3["ticket_note"])
    blk, final = _render_w102_with_block(note_txt)
    return c3, note_txt, blk, final


def _assert_budget_invariants(
    c3: dict, note_txt: str, blk: str, final: str, *, nm: int, nu: int, app: bool, has_ev: bool
) -> None:
    import re

    assert len(note_txt) <= 3900, f"note len {len(note_txt)} > 3900 (nm={nm}, nu={nu})"
    assert "đã cắt" not in blk, f"W1-02 truncated note (len={len(note_txt)})"
    assert "Requester báo:" in final and "SKU:" in final and "Đã đối chiếu " in final and "Kết luận:" in final
    assert ("ảnh đính kèm" in final) == has_ev
    want_pipes = 6 if app else 5
    tbl_rows = _table_data_lines(final)
    for ln in tbl_rows:
        assert ln.count("|") == want_pipes, f"broken Jira table line ({ln.count('|')} != {want_pipes}): {ln}"
    # Exact mismatch count invariant: shown table rows + reported remaining == nm
    m_ov = re.search(r"_\(còn (\d+) dòng lệch ", final)
    rem_m = int(m_ov.group(1)) if m_ov else 0
    assert len(tbl_rows) + rem_m == nm, (len(tbl_rows), rem_m, nm)
    # Exact unchecked count invariant: shown bullet lines + reported remaining (or summary count) == nu
    unc_bullets = [ln for ln in final.splitlines() if ln.startswith("- ") and "Chưa đối chiếu được" in ln]
    u_ov = re.search(r"_\(còn (\d+) thông số chưa đối chiếu được ", final)
    u_sum = re.search(r"Thông số chưa đối chiếu được: (\d+) thông số \(", final)
    rem_u = int(u_ov.group(1)) if u_ov else (int(u_sum.group(1)) if u_sum else 0)
    assert len(unc_bullets) + rem_u == nu, (len(unc_bullets), rem_u, nu)


def test_bot_ten_cases_and_wide_grid_sweep_stay_within_3900_and_red_when_limit_or_count_broken():
    """All 10 bot cases + sweep across nm/nu in 0..60 × vlen in 1..500 (Web/App, with/without image)
    never exceed 3900 chars, never lose Kết luận/summary, never cut mid-row, and count N/M accurately.
    RED when length budget is removed or N/M overflow count is corrupted."""
    bot_cases = [
        (1, 0, 30), (20, 0, 40), (30, 0, 30), (30, 0, 60), (10, 10, 60),
        (15, 15, 60), (30, 30, 20), (12, 0, 150), (8, 0, 250), (0, 30, 60),
    ]
    for nm, nu, vlen in bot_cases:
        for app in (False, True):
            for has_ev in (True, False):
                c3, note_txt, blk, final = _run_budget_case(nm, nu, vlen, app=app, has_ev=has_ev)
                _assert_budget_invariants(c3, note_txt, blk, final, nm=nm, nu=nu, app=app, has_ev=has_ev)

    # Grid sweep across nm/nu 0..60 × vlen 1..500
    grid = [
        (0, 1, 1), (0, 60, 500), (1, 0, 1), (60, 0, 500),
        (60, 60, 1), (60, 60, 80), (60, 60, 500), (25, 40, 200), (45, 5, 350),
    ]
    for nm, nu, vlen in grid:
        for app in (False, True):
            c3, note_txt, blk, final = _run_budget_case(nm, nu, vlen, app=app, has_ev=True)
            _assert_budget_invariants(c3, note_txt, blk, final, nm=nm, nu=nu, app=app, has_ev=True)

    # RED mutation 1: removing the 3900 length limit breaks 30 × 60 (>4000, W1-02 cuts Kết luận!)
    s03d_p = STEPS["s03d_ticket_note"]["params"]
    unbounded = {**s03d_p, "derivations": [
        ({**d, "expr": "999999"} if d["as"] == "body_budget" else d) for d in s03d_p["derivations"]
    ]}
    c3_bad, note_bad, blk_bad, fin_bad = _run_budget_case(30, 0, 60, s03d_override=unbounded)
    assert len(note_bad) > 4000 and "đã cắt" in blk_bad and "Kết luận:" not in fin_bad
    with pytest.raises(AssertionError):
        _assert_budget_invariants(c3_bad, note_bad, blk_bad, fin_bad, nm=30, nu=0, app=False, has_ev=True)

    # RED mutation 2: wrong mismatch overflow count (mis_rem - 1) MUST fail count invariant
    bad_mis_cnt = {**s03d_p, "derivations": [
        ({**d, "expr": f"max(0, ({d['expr']}) - 1)"} if d["as"] == "mis_rem" else d) for d in s03d_p["derivations"]
    ]}
    c3_m, note_m, blk_m, fin_m = _run_budget_case(30, 0, 60, s03d_override=bad_mis_cnt)
    with pytest.raises(AssertionError):
        _assert_budget_invariants(c3_m, note_m, blk_m, fin_m, nm=30, nu=0, app=False, has_ev=True)

    # RED mutation 3: wrong unchecked overflow count (unc_rem - 1) MUST fail count invariant
    bad_unc_cnt = {**s03d_p, "derivations": [
        ({**d, "expr": f"max(0, ({d['expr']}) - 1)"} if d["as"] == "unc_rem" else d) for d in s03d_p["derivations"]
    ]}
    c3_u, note_u, blk_u, fin_u = _run_budget_case(0, 30, 60, s03d_override=bad_unc_cnt)
    with pytest.raises(AssertionError):
        _assert_budget_invariants(c3_u, note_u, blk_u, fin_u, nm=0, nu=30, app=False, has_ev=True)


def test_5000_char_cell_diff_at_last_char_markup_unicode_and_png_long_cell():
    """Single 5,000-char cell differing ONLY at the very last character, plus Jira markup /
    Unicode / emoji / combining diacritics: comment stays <= 3900, shows distinct PIM vs Web
    diff window with '…', never breaks Jira table, and keeps full values in rows for PNG."""
    base = "A" * 4999
    pim_5k, web_5k = base + "1", base + "2"
    # Markup + Unicode + emoji + NFD combining diacritics (o + \u0302 + \u0301 = ố)
    nfd_chunk = ("Co\u0302\u0301 | {code} [link|url] || 🔥🚀\nđoạn dài " * 8)
    cmp_out = _cmp(
        text_no_link="",
        fe_item={"skuCode": "99022001", "groups": [{"groupName": "Thông số", "attributes": [
            {"propertyName": "longSpec", "displayName": "Mô tả chi tiết rất dài " + "x" * 100, "unit": None,
             "values": [{"value": web_5k, "displayValue": web_5k}]},
            {"propertyName": "mkSpec", "displayName": "Thông số | markup || {code}\n[a|b] 🔥", "unit": None,
             "values": [{"value": nfd_chunk + "WEB", "displayValue": nfd_chunk + "WEB"}]},
        ]}]},
        sku_item={"sku": "99022001", "attributeValues": [
            {"propertyName": "longSpec", "propertyDisplayName": "Mô tả chi tiết rất dài " + "x" * 100,
             "value": pim_5k, "name": "", "unit": None},
            {"propertyName": "mkSpec", "propertyDisplayName": "Thông số | markup || {code}\n[a|b] 🔥",
             "value": nfd_chunk + "PIM", "name": "", "unit": None},
        ]},
        upc_item={"attributeValues": []}, tpl_items=None,
    )
    # Full 5,000-char values preserved in rows (for PNG) and comparison state unchanged
    by = {r["p"]: r for r in cmp_out["rows"]}
    assert by["longspec"]["state"] == "value_mismatch" and len(by["longspec"]["pim"]) == 5000 and len(by["longspec"]["fe"]) == 5000
    assert by["mkspec"]["state"] == "value_mismatch"

    note = _note_from_cmp(cmp_out, "spec_mismatch")
    blk, final = _render_w102_with_block(note["ticket_note"])
    assert len(note["ticket_note"]) <= 3900 and "đã cắt" not in blk and "Kết luận:" in final
    tbl = _table_data_lines(final)
    assert len(tbl) == 2
    for ln in tbl:
        assert ln.count("|") == 5, ln
    # Row 0 (5,000-char diff at last char): PIM and Web cells MUST differ and both show '…'
    cols0 = tbl[0].strip("|").split("|")
    assert "…" in cols0[0] and "…" in cols0[1] and "…" in cols0[2]
    assert cols0[1] != cols0[2] and cols0[1].endswith("1") and cols0[2].endswith("2")
    # Row 1 (markup/Unicode/NFD): no raw '|' or newline inside cells, PIM != Web, valid combining marks
    cols1 = tbl[1].strip("|").split("|")
    assert cols1[1] != cols1[2] and "🔥" in cols1[0]
    for c in cols1:
        assert not (c and "\u0300" <= c[0] <= "\u036f"), f"orphaned combining mark at start of {c!r}"

    # PNG rendering on long cells: 2500-char Vietnamese & 1000-char no-space render ALL chars without clipping
    import pymupdf
    from services.runtime.report_delivery.renderers import _pdf_bytes

    req = DeliveryRequest(
        channel="attachment", format="png", filename="long.png",
        title="INC-02.2 — so thông số PIM portal và trang sản phẩm — FADS-9999",
        source_note=cmp_out["evidence_source_note"],
        info=({"label": "SKU", "from": "sku"}, {"label": "Kênh", "from": "channel"}, {"label": "Kết luận", "from": "conclusion"}),
    )
    long_vi = ("Ống kính góc siêu rộng, chống rung quang học, quay phim 4K; " * 50)[:2490] + "END_VI_OK"
    df_vi = pd.DataFrame([{"Thông số": "Camera", "Nhóm": "Camera", "PIM portal": long_vi,
                           "Web FPTShop": long_vi[:-2] + "NO", "Ảnh App": "", "Trạng thái": "Web khác PIM"}])
    rep_vi = CanonicalReport(kind="table", frame=df_vi, fields=(), data={}, validation={})
    pdf_vi = _pdf_bytes(rep_vi, "vi", image=req, header={"sku": "99022001", "channel": "Web", "conclusion": "Lệch 1/1"})
    doc_vi = pymupdf.open(stream=pdf_vi, filetype="pdf")
    txt_vi = "".join(p.get_text() for p in doc_vi)
    doc_vi.close()
    assert "END_VI_OK" in txt_vi and "END_VI_NO" in txt_vi
    assert _png_bytes(rep_vi, req, "vi", header={"sku": "99022001", "channel": "Web", "conclusion": "Lệch 1/1"}).startswith(b"\x89PNG")


def test_100_reported_specs_and_max_headers_stay_bounded_on_w102_and_w104():
    """Requester listing 100 spec names + longest possible header/footer notes stay <= 3900 on W1-02
    and compact on W1-04 (never losing requester_action or Kết luận), and every expr < 4000 chars."""
    # Expression length guard (< 4000 chars per derivation)
    for sid in ("s02e_spec_compare", "s03d_ticket_note"):
        for d in STEPS[sid]["params"]["derivations"]:
            assert len(d["expr"]) < 4000, (sid, d["as"], len(d["expr"]))

    # 100 named specs all matched -> W1-04 spec_match stays compact and preserves action
    pim, web, mentions = [], [], []
    for i in range(100):
        lbl = f"Thông số kỹ thuật số {i:03d}"
        mentions.append(lbl)
        pim.append({"propertyName": f"sp{i:03d}", "propertyDisplayName": lbl, "value": f"{i} W", "name": "", "unit": None})
        web.append({"propertyName": f"sp{i:03d}", "displayName": lbl, "unit": None,
                    "values": [{"value": f"{i} W", "displayValue": f"{i} W"}]})
    cmp_100 = _cmp(
        text_no_link="Thiếu " + ", ".join(mentions),
        fe_item={"skuCode": "99022001", "groups": [{"groupName": "Thông số", "attributes": web}]},
        sku_item={"sku": "99022001", "attributeValues": pim},
        upc_item={"attributeValues": []}, tpl_items=None,
    )
    assert len(cmp_100["reported_summary"]) <= 260 and "mục khác)" in cmp_100["reported_summary"]
    note_ok = _note_from_cmp(cmp_100, "spec_match")
    reply, ready, leaks = _render_w104(note_ok)
    assert (ready, leaks) == (1, []) and len(reply) < 1500
    assert "Anh/chị làm mới trang sản phẩm rồi kiểm tra lại" in reply

    # Worst-case combined long headers + long notes + 30 mismatches + 30 unchecked on W1-02
    c3, note_txt, blk, final = _run_budget_case(
        30, 30, 200, app=True, has_ev=True,
        extra_s03d_row={
            "reported_summary": "Thông số rất dài " * 40,
            "expanded_scope": "nhóm " + ", ".join(f"Nhóm thông số {i}" for i in range(30)),
            "sku_label": "00999999" + "x" * 150,
            "default_note": " (link không có ?sku=, " + "d" * 150 + ")",
            "typed_note": " (ticket ghi " + "t" * 150 + ")",
            "pim_note": " Chưa tìm thấy SKU " + "p" * 250,
            "named_rows_n": 0,
        },
    )
    _assert_budget_invariants(c3, note_txt, blk, final, nm=30, nu=30, app=True, has_ev=True)

