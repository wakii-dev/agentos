"""#2472: the INC-21.1 note W1-02 puts on the ticket states each SKU's conclusion ONCE.

Reproduced on CI: ``run_f5790183ca8a4f0f`` (INC-21.1 1.6.6) → ``run_c5e24d9e526f44ad`` (W1-02
1.43.2) wrote a ~1,500-character comment on its ticket naming the same conclusion five times —
the model summary restated «dữ liệu đã kiểm và kết luận», and the use case's own note carried
the SKU line, a ticket conclusion sentence and the reply again.

Pinned (red when the fix is reverted):
  * INC-21.1 ``ticket_note``: one line per SKU (the branch reply, else the «chưa tra được» line),
    no «Phản hồi / ghi chú đề xuất» block, «Kết luận của ticket» only from two SKU lines up;
  * the hand-over sentence «Chuyển PL …» is kept when the conclusion has a PL and NO team (the
    Data branches) — before, an empty team turned the whole sentence into nothing;

Not here: the model summary of W1-02 still restates the conclusion once (shared by every use case;
its own issue, after each use case's note is checked to carry result + cause).
"""
from __future__ import annotations

import asyncio
import json

import pandas as pd
import pytest

from services.tests._golden_fake_engine import PACKS

W2_FILE = "ams-w2-order-payment-investigation.json"
HEADER = "Đã kiểm trên RSA ICT, PIM, tồn kho ICT (đọc qua API lúc chạy); shop 99901, SKU nhập khi chạy."
REASON = "Bước 8c: SKU không có tồn ở kho cần xét của shop nên không hiện boom — đúng thiết kế"
REPLY = "[8c] SKU 99000107 không có tồn ở kho 99901010 của shop 99901, nên màn In Bom không hiện boom."


def _steps(pack_file: str, workflow: str) -> dict[str, dict]:
    pack = json.loads((PACKS / pack_file).read_text(encoding="utf-8"))
    wf = next(w for w in pack["workflows"] if w["id"] == workflow)
    return {s["id"]: s for s in wf["definition"]["steps"]}


def _derive(params: dict, row: dict) -> dict:
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    out = asyncio.run(derive_column.execute(params, pd.DataFrame([row]),
                                            OpContext(expr=ExprEngine())))
    return out.iloc[0].to_dict()


def _note(**over) -> str:
    row = {"check_id": "no_stock", "evidence_filename": "boom-evidence-run_x.png",
           "evidence_ref": "", "issue_key": "FADS-2103", "pl_in": None, "pl_row": "",
           "team_row": "", "reason_top": REASON, "reply_causes": [], "reply_results": [],
           "shop": "99901", "source": "nhập khi chạy", "ticket_lines": [REPLY], **over}
    return _derive(_steps(W2_FILE, "wf_ams_inc_21_1")["s05f_ticket_text"]["params"],
                   row)["ticket_note"]


# ── INC-21.1: the note ──────────────────────────────────────────────────────────


def test_one_sku_without_pl_is_the_header_and_the_one_reply_line():
    assert _note() == HEADER + "\n" + REPLY
    assert "Kết luận của ticket" not in _note() and "ghi chú đề xuất" not in _note()


@pytest.mark.parametrize(("check_id", "reply_line", "note_line", "expected"), [
    ("no_stock", REPLY, "SKU 99000107 — lý do. chi tiết.", REPLY),
    ("lookup_failed", "", "SKU 99000109 — Chưa tra được. lý do.", "SKU 99000109 — Chưa tra được. lý do."),
])
def test_the_sku_line_is_the_branch_reply_else_the_lookup_line(check_id, reply_line, note_line,
                                                              expected):
    step = _steps(W2_FILE, "wf_ams_inc_21_1")["s05d_sku_lines"]
    only = {"derivations": [d for d in step["params"]["derivations"] if d["as"] == "ticket_line"],
            "column_formats": {}}
    assert len(only["derivations"]) == 1
    row = _derive(only, {"check_id": check_id, "reply_line": reply_line, "note_line": note_line})
    assert row["ticket_line"] == expected
    reads = _steps(W2_FILE, "wf_ams_inc_21_1")["s05f_ticket_text"]["inputs"]["rows"][0]
    assert reads["ticket_lines"] == "${s05d_sku_lines.rows_derived.*.ticket_line?}"
    assert "note_lines" not in reads and "reply_lines" not in reads


@pytest.mark.parametrize(("pl_row", "team_row", "pl_in", "tail"), [
    ("Data", None, None, "Chuyển PL Data."),          # the Data branches: PL, no team
    ("Data", "", None, "Chuyển PL Data."),
    ("ICT1", "be_rsa", None, "Chuyển PL ICT1, đội be_rsa."),
    ("Data", None, "ICT9", "Chuyển PL ICT9."),        # the PL typed on the run wins
])
def test_the_hand_over_sentence_survives_a_conclusion_without_a_team(pl_row, team_row, pl_in,
                                                                     tail):
    one = _note(pl_row=pl_row, team_row=team_row, pl_in=pl_in)
    assert one == HEADER + "\n" + REPLY + "\n" + tail
    two = _note(pl_row=pl_row, team_row=team_row, pl_in=pl_in, ticket_lines=[REPLY, "[8b] khác"])
    assert two.split("\n")[-1] == f"Kết luận của ticket: {REASON}. {tail}"


def test_the_ticket_conclusion_is_stated_only_from_two_sku_lines_up():
    two = _note(ticket_lines=[REPLY, "[8b] SKU 99000101 đang có boom."])
    assert two.split("\n") == [HEADER, REPLY, "[8b] SKU 99000101 đang có boom.",
                               f"Kết luận của ticket: {REASON}."]
    assert two.count("Kết luận của ticket") == 1
    assert _note(ticket_lines=[REPLY, "", None]) == HEADER + "\n" + REPLY  # blanks are no lines
