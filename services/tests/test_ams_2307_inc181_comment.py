"""#2307 — the comment of wf_ams_inc_18_1 1.4.1 (spec ams-inc-18-1-aegis nháp 14, AD-40 / AD-42 /
AD-43, T-23; review !1135).

Offline, no DB: the pack's OWN ``s02b_facts`` → ``s03a_detect`` → ``s03e_ticket_text`` run through
the REAL ``column_derive`` op, wired by the step's own input references (``${s02b_facts…}``), and the
golden on the fake engine. Pins the AD-40 shape (*Kết quả:* / *Đã kiểm:* / bảng wiki / *Kết luận:*,
no «Nguyên nhân:»), the three shortened levels of ``ticket_note`` over 3,900 characters, and the
RSA 1 sentence that follows what POS really holds (AD-42).

Red when reverted: dropping ``rsa1_pos`` from ``concl`` brings back «POS chưa nhận» on a POS-N order;
swapping ``note_2`` for ``note_1`` in ``ticket_note`` lets a 4,000+ note through; dropping the
``pos_latest_sync`` fallback of ``wiki_table`` blanks the POS time of a 3↔T match.
"""
from __future__ import annotations

import re

import pytest

from services.tests.test_ams_2307_inc181_pack import W1_02_RUNS, W1_04_RUNS, _records, _run
from services.tests.test_ams_2307_inc181_rules import CODE, _conclude, _derive, _pos, _table, _wf_steps

WF = "wf_ams_inc_18_1"
LECH = ("pos_not_received", "pos_not_completed", "status_mismatch")
WIKI_HEAD = "||Hệ thống||Trạng thái||Thời điểm||"
REF = re.compile(r"^\$\{(s02b_facts|s00b_ticket_facts)\.rows_derived\.0\.([a-z_0-9]+)\??\}$")


def _text(over: dict | None = None, **kw) -> dict:
    """``s03e_ticket_text`` on the facts of one run: every input the step reads from
    ``s02b_facts`` / the gate comes from the real facts row, the rest is what the run supplies."""
    cid, facts = _conclude(**kw)
    actions = {r["conclusion"]: r["requester_action"] for r in _table("ams_w4_inc_18_1_conclusions")}
    step = _wf_steps()["s03e_ticket_text"]
    row = {}
    for name, ref in step["inputs"]["rows"][0].items():
        hit = REF.match(ref)
        row[name] = facts.get(hit.group(2), "") if hit else ""
    row.update({"check_id": cid, "action_row": actions.get(cid, ""), "reporter_name": "nv.mau18",
                "monitor_user": "monitor.mau01", "evidence_ref": "obj://mau",
                "evidence_filename": "order-pos-check-mau.png", **(over or {})})
    return {"cid": cid, **_derive(step, row)}


def test_the_wiki_table_names_both_systems_with_status_and_time():
    got = _text(rsa=4, pos=_pos("F"))
    assert got["cid"] == "matched"
    assert got["wiki_table"] == (f"{WIKI_HEAD}\n|mRSA|4 — Hoàn tất|18/11/2026 10:05|\n"
                                 "|POS|F — Hoàn tất (nguồn ordr)|18/11/2026 10:00|")
    assert got["checked_block"].startswith("*Đã kiểm:*\n- Đơn trên mRSA: 4 — Hoàn tất, lúc 18/11/2026 10:05.")
    body = got["reply_text"]
    assert body.startswith("Dear anh/chị [~nv.mau18],\n\n*Kết quả:* Đơn " + CODE)
    order = [body.index(x) for x in ("*Kết quả:*", "*Đã kiểm:*", WIKI_HEAD, "*Kết luận:*")]
    assert order == sorted(order)


@pytest.mark.parametrize("rsa,pos,cell", [(3, "T", "T — Đã trả hàng"), (2, "C", "C — Hủy"),
                                          (6, "D", "D — Hoàn tất thu cọc"), (5, "W", "W — Đang trả hàng")])
def test_a_non_final_match_shows_the_latest_sync_time_in_the_pos_row(rsa, pos, cell):
    """AD-43 (review !1135): RSA ≠ 4 has no «completed» sync row — the POS time cell falls back
    to the latest sync instead of staying blank; the result names the real status."""
    labels = {r["code"]: r["label"] for r in _table("ams_w4_pos_status")}
    assert cell == f"{pos} — {labels[pos]}"
    got = _text(rsa=rsa, pos=_pos(pos, sync=(rsa,)))
    assert got["cid"] == "matched"
    assert got["wiki_table"].endswith(f"|POS|{cell} (nguồn ordr)|18/11/2026 10:00|")
    assert "chưa có lần đồng bộ hoàn tất" not in got["reply_text"] + got["ticket_note"]
    assert "*Kết luận:* Không lỗi — " in got["reply_text"]
    if pos == "W":
        assert "POS cần xác nhận nghiệp vụ." in got["reply_text"]
        assert "cần xác nhận nghiệp vụ" in got["ticket_note"]


@pytest.mark.parametrize("pos", ["N", "O", "S", "A"])
def test_rsa_1_says_pos_has_the_order_when_it_does(pos):
    """AD-42 (review !1135 mục 3): RSA 1 with a POS document on the map (1↔N/O/S/A) — the result,
    the conclusion and the action all say POS HAS the order; none says «POS chưa nhận»."""
    label = {r["code"]: r["label"] for r in _table("ams_w4_pos_status")}[pos]
    doc = f"POS đã nhận đơn (chứng từ {pos} — {label}) là đúng luồng"
    got = _text(rsa=1, pos=_pos(pos, sync=(1,)))
    assert got["cid"] == "rsa_not_completed"
    assert got["result_line"] == f"Đơn {CODE} đang ở trạng thái mới trên mRSA (chưa được xử lý); {doc}."
    assert got["concl"] == f"Đơn chưa được xử lý trên mRSA — {doc}, không lỗi đồng bộ."
    action = (f"Đơn đang ở trạng thái mới trên mRSA (chưa được xử lý) nên {doc}; nhờ anh/chị xử lý đơn "
              "trên mRSA, nếu sau khi hoàn tất vẫn lệch thì phản hồi lại ticket.")
    assert got["todo"] == got["reply_action"] == action
    assert "chưa nhận" not in got["reply_body"]
    assert got["reply_body"].endswith(f"*Kết luận:* {got['concl']}\n\n{action}")
    assert f"|POS|{pos} — {label} (nguồn ordr)|18/11/2026 10:00|" in got["reply_body"]


def test_rsa_1_without_a_pos_order_says_not_received():
    got = _text(rsa=1, pos=_pos(found=False))
    assert got["cid"] == "rsa_not_completed"
    assert got["concl"] == ("Đơn chưa được xử lý trên mRSA — POS chưa nhận đơn là đúng luồng, "
                            "không lỗi đồng bộ.")
    assert got["todo"].startswith("Đơn đang ở trạng thái mới trên mRSA (chưa được xử lý) nên "
                                  "POS chưa nhận đơn là đúng luồng; nhờ anh/chị xử lý đơn trên mRSA")


@pytest.mark.parametrize("pos,label", [("F", "Hoàn tất"), ("T", "Đã trả hàng")])
def test_rsa_1_with_a_pos_document_off_the_map_is_not_called_normal(pos, label):
    """RSA 1 leaves at rsa_not_completed whatever POS holds (AD-43) — but a POS document that is
    NOT the 1↔N/O/S/A pair is only named, never called «đúng luồng» / «không lỗi đồng bộ»."""
    got = _text(rsa=1, pos=_pos(pos, sync=(1,)))
    assert got["cid"] == "rsa_not_completed"
    doc = f"POS đang có chứng từ {pos} — {label} (khác trạng thái trên mRSA)"
    assert got["concl"] == f"Đơn chưa được xử lý trên mRSA — {doc}."
    assert got["todo"].startswith(f"Đơn đang ở trạng thái mới trên mRSA (chưa được xử lý); {doc}; nhờ")
    assert "đúng luồng" not in got["reply_body"] and "không lỗi" not in got["reply_body"]


def test_rsa_1_with_conflicting_pos_documents_is_not_called_normal():
    """G8 P2 (review 1.4.1): RSA 1 leaves before ``pos_status_conflict`` — documents that disagree
    with each other are named as such, never «đúng luồng»."""
    got = _text(rsa=1, pos=_pos("N", sync=(1,), docs=2, conflict=True))
    assert got["cid"] == "rsa_not_completed"
    assert got["concl"] == ("Đơn chưa được xử lý trên mRSA — POS có các chứng từ của đơn lệch trạng thái nhau.")
    assert "đúng luồng" not in got["reply_body"] and "không lỗi" not in got["reply_body"]


def test_rsa_1_with_an_unknown_pos_code_names_the_code_only():
    """G8 P2 (review 1.4.1): a POS code outside the table has no label and cannot be compared —
    the sentence names the code, with no blank label and no «khác trạng thái» claim."""
    got = _text(rsa=1, pos=_pos("Z", sync=(1,)))
    assert got["cid"] == "rsa_not_completed"
    assert got["concl"] == ("Đơn chưa được xử lý trên mRSA — POS đang có chứng từ mã Z chưa có trong bảng "
                            "trạng thái POS.")
    assert " —  " not in got["reply_body"] and "đúng luồng" not in got["reply_body"]


def test_the_latest_sync_is_the_newest_row_whatever_the_order():
    """G8 P3 (review 1.4.1): the POS time of a non-final match is the NEWEST sync row — the API
    promises newest-first, the workflow does not depend on it."""
    pos = _pos("T", sync=(3, 3, 3))
    assert [r["created_at"][11:16] for r in pos["sync_rows"]] == ["10:00", "10:01", "10:02"]
    for rows in (pos["sync_rows"], pos["sync_rows"][::-1]):
        got = _text(rsa=3, pos={**pos, "sync_rows": rows})
        assert got["wiki_table"].endswith("|POS|T — Đã trả hàng (nguồn ordr)|18/11/2026 10:02|")


def _long(n: int) -> str:
    return ("chữ mẫu " * (n // 8 + 1))[:n]


@pytest.mark.parametrize("level,kw,over,gone", [
    (1, {"rsa": 4, "pos": _pos("W")}, {}, ()),
    # level 2: the «Đã kiểm» list is what overflows ⇒ dropped, the table stays
    (2, {"rsa": 4, "pos": _pos("W")}, {"pos_docs_text": _long(4000)}, ("*Đã kiểm:*",)),
    # level 3: the table itself overflows (a long POS label) ⇒ result + conclusion only
    (3, {"rsa": 4, "pos": _pos("D", sync=(6,))}, {"pos_name": _long(4000)}, ("*Đã kiểm:*", WIKI_HEAD)),
    # level 4: even the result line overflows (a long mRSA label) ⇒ conclusion + action only
    (4, {"rsa": 4, "pos": _pos("W")}, {"rsa_name": _long(4000)}, ("*Đã kiểm:*", WIKI_HEAD, "*Kết quả:*")),
])
def test_ticket_note_shrinks_by_level_and_always_keeps_the_conclusion(level, kw, over, gone):
    """AD-40 / T-23: ``ticket_note`` ≤ 3,900 characters (under the 4,000 cap of W1-02); each level
    drops whole blocks — full → no «Đã kiểm» → no table → conclusion only — and every level keeps
    *Kết luận:* and the action."""
    got = _text(over, **kw)
    assert got["cid"] in LECH
    note = got["ticket_note"]
    assert note == got[f"note_{level}"] and len(note) <= 3900
    for lower in range(1, level):
        assert len(got[f"note_{lower}"]) > 3900
    lines = note.split("\n")
    todo = "Nhờ team ICT kiểm tra đồng bộ đơn sang POS."
    assert lines.index(f"*Kết luận:* {got['concl']}") + 1 == lines.index(todo)
    assert level == 1 or lines[-1] == todo
    assert not [x for x in gone if x in note]
    for kept in {"*Đã kiểm:*", WIKI_HEAD, "*Kết quả:*"} - set(gone):
        assert kept in note
    assert note.startswith(f"Đã kiểm trạng thái đơn {CODE} trên mRSA và POS.")


def test_the_golden_comments_follow_the_new_shape_on_every_branch(tmp_path):
    """T-23 / Verification: on every golden run the text that reaches the ticket — ``reply_body``
    (W1-04), ``reply_text`` (matched → W1-02 → W1-04), ``ticket_note`` (lệch → W1-02) — has
    *Kết quả:* and *Kết luận:*, no «Nguyên nhân:», and is exactly what the hand-off carries."""
    code, _, engine = _run(tmp_path)
    assert code == 0
    seen: dict[str, int] = {}
    for state in engine._state.values():
        if state["compiled"].canonical.split(".")[0] != WF:
            continue
        vars_ = state["vars"]
        cid = _records(vars_["s03a_detect"]["decisions"])[0]["check_id"]
        text = _records(vars_["s03e_ticket_text"]["rows_derived"])[0]
        sent = {k: vars_[k].get("inputs") or {} for k in ("s03f_reply_handoff", "s03g_handoff")
                if k in vars_ and not vars_[k].get("skipped") and vars_[k].get("target_workflow")}
        for col in ("reply_body", "reply_text", "ticket_note", "reply_result", "reply_cause", "reply_action"):
            assert "Nguyên nhân" not in (text[col] or ""), (cid, col)
        assert len(text["ticket_note"] or "") <= 3900, cid
        if cid in W1_04_RUNS:
            body = text["reply_body"]
            assert "*Kết quả:* " in body and "*Kết luận:* " in body, cid
            assert (WIKI_HEAD in body) == (cid != "need_code"), cid
            assert text["reply_text"] == "" and text["ticket_note"] == "", cid
            if sent:  # a held system fault (timeout / 5xx) sends no card
                assert sent["s03f_reply_handoff"]["reply_body"] == body, cid
        elif cid in W1_02_RUNS:
            body = text["reply_text"] if cid == "matched" else text["ticket_note"]
            assert "*Kết luận:* " in body and (WIKI_HEAD in body or cid in LECH), cid
            assert text["reply_body"] == (body if cid == "matched" else ""), cid
            assert sent["s03g_handoff"]["ticket_note"] == text["ticket_note"] != "", cid
            assert sent["s03g_handoff"]["reply_text"] == text["reply_text"], cid
            assert (text["reply_text"] != "") == (cid == "matched"), cid
            if cid in LECH:
                assert "*Kết quả:* " in body and "*Kết luận:* " in body, cid
        else:
            assert cid in ("ticket_unreadable", "no_monitor") and not sent, cid
        seen[cid] = seen.get(cid, 0) + 1
    assert set(W1_04_RUNS) | set(W1_02_RUNS) <= set(seen)
