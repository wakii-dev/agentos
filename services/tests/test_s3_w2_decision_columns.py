"""W2 «Kết luận tất định» table (s03a_detect, first result step) of SR-22.1 / 22.2 / 23.1 / 23.2 /
23.3: ``columns_only`` — only order_code / check_id / reason are shown, never the fact columns
of the step's input (asked_user, code_valid, …). Red when the flag is removed."""
from __future__ import annotations

import json

import pytest

from services.runtime.run_result_tables import result_tables
from services.tests._golden_fake_engine import PACKS

PACK_FILE = "ams-w2-order-payment-investigation.json"
DECISION_WORKFLOWS = ("wf_ams_sr_22_1", "wf_ams_sr_22_2", "wf_ams_sr_23_1", "wf_ams_sr_23_2",
                      "wf_ams_sr_23_3")


def _definition(wf_id: str) -> dict:
    pack = json.loads((PACKS / PACK_FILE).read_text(encoding="utf-8"))
    return next(w for w in pack["workflows"] if w["id"] == wf_id)["definition"]


@pytest.mark.parametrize("wf_id", DECISION_WORKFLOWS)
def test_the_decision_table_shows_only_its_declared_columns(wf_id):
    definition = _definition(wf_id)
    first = definition["result_steps"][0]
    assert first["step"] == "s03a_detect" and first.get("columns_only") is True
    assert first["columns"] == ["order_code", "check_id", "reason"]
    row = {"order_code": "X1", "check_id": "order_not_found", "reason": "RSA không trả đơn",
           "asked_user": "u1", "code_valid": 1, "complete": 0, "commit_text": "chưa có"}
    steps = [{"step_id": "s03a_detect", "status": "succeeded", "outputs_json": [row]}]
    table = result_tables(steps, definition)[0]
    assert table["columns"] == ["order_code", "check_id", "reason"]
    assert table["rows"] == [["X1", "order_not_found", "RSA không trả đơn"]]
    assert table["column_labels"] == ["Mã đơn", "Kết luận", "Lý do"]
