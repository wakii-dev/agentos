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

#2496 (INC-21.1 1.7.0) re-pins this file: the SKU line is the TEAM line (result + reason, never the
reply with «Nhờ …»), the header names no system, the ticket conclusion is the top SKU's result and the
PL is handed to W1-02 (``handoff_pl``), not written as «Chuyển PL …» (pack_lint ticket_note).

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
HEADER = ("Đã kiểm dữ liệu In Bom, ngành hàng / loại hàng trên PIM và tồn kho ICT (đọc qua API lúc chạy); "
          "shop 99901, SKU nhập khi chạy.")
LINE = ("SKU 99000107 không có tồn ở kho 99901010 của shop 99901 (các kho có bản ghi: không có bản ghi "
        "tồn) nên màn In Bom không hiện boom — đúng thiết kế.")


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


def _out(**over) -> dict:
    pl_row, team_row = over.pop("pl_row", ""), over.pop("team_row", "")  # #2518: the s05d
    handovers = [f"{pl_row}|{team_row or ''}"] if pl_row else []  # «PL|team» of a team row
    row = {"check_id": "no_stock", "evidence_filename": "boom-evidence-run_x.png",
           "evidence_ref": "", "issue_key": "FADS-2103", "pl_in": None, "pl_row": pl_row,
           "handovers": handovers,
           "reply_causes": [], "reply_results": [], "ready": 1, "reporter": "",
           "comment_lines": [], "comment_actions": [], "check_ids": [],
           "top_sku": "99000107", "top_result": "không có tồn ở kho cần xét — đúng thiết kế",
           "shop": "99901", "source": "nhập khi chạy", "ticket_lines": [LINE], **over}
    return _derive(_steps(W2_FILE, "wf_ams_inc_21_1")["s05f_ticket_text"]["params"], row)


def _note(**over) -> str:
    return _out(**over)["ticket_note"]


# ── INC-21.1: the note ──────────────────────────────────────────────────────────


def test_one_sku_without_pl_is_the_header_and_the_one_sku_line():
    assert _note() == HEADER + "\n" + LINE
    assert "Kết luận của ticket" not in _note() and "ghi chú đề xuất" not in _note()


@pytest.mark.parametrize("check_id", ["no_stock", "lookup_failed"])
def test_the_sku_line_is_the_team_line_of_every_branch(check_id):
    step = _steps(W2_FILE, "wf_ams_inc_21_1")["s05d_sku_lines"]
    only = {"derivations": [d for d in step["params"]["derivations"] if d["as"] == "ticket_line"],
            "column_formats": {}}
    assert len(only["derivations"]) == 1
    row = _derive(only, {"check_id": check_id, "team_line": "SKU 1: kết quả — lý do.",
                         "reply_line": "[8c] câu phản hồi. Nhờ …"})
    assert row["ticket_line"] == "SKU 1: kết quả — lý do."
    reads = _steps(W2_FILE, "wf_ams_inc_21_1")["s05f_ticket_text"]["inputs"]["rows"][0]
    assert reads["ticket_lines"] == "${s05d_sku_lines.rows_derived.*.ticket_line?}"
    assert "note_lines" not in reads and "reply_lines" not in reads


@pytest.mark.parametrize(("pl_row", "team_row", "pl_in", "pl", "team"), [
    ("Data", None, None, "Data", None),          # the Data branches: PL, no team
    ("Data", "", None, "Data", None),
    ("ICT1", "be_rsa", None, "ICT1", "be_rsa"),
    ("Data", None, "ICT9", "ICT9", None),        # the PL typed on the run wins
])
def test_the_pl_is_handed_over_never_written_in_the_note(pl_row, team_row, pl_in, pl, team):
    one = _out(pl_row=pl_row, team_row=team_row, pl_in=pl_in)
    assert (one["handoff_pl"], one["handoff_team"]) == (pl, team)
    assert one["ticket_note"] == HEADER + "\n" + LINE and "Chuyển" not in one["ticket_note"]


def test_the_ticket_conclusion_is_stated_only_from_two_sku_lines_up():
    other = "SKU 99000101 tại shop 99901 đang có boom BoomGia trên dữ liệu In Bom: dữ liệu đã đủ mẫu boom cần in."
    two = _note(ticket_lines=[LINE, other])
    assert two.split("\n") == [HEADER, LINE, other, "Kết luận của ticket (SKU 99000107): không có tồn ở "
                                                     "kho cần xét — đúng thiết kế."]
    assert two.count("Kết luận của ticket") == 1
    assert _note(ticket_lines=[LINE, "", None]) == HEADER + "\n" + LINE  # blanks are no lines
