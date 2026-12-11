"""#2205 — spec ams-sr-24-01 R-12 / T-7c: W1 routes a TADS ticket «MSP bị book nhưng không tìm được
phiếu book» to SR-24.01 (``wf_ams_sr_24_1``) and leaves FADS/VADS tickets and the other use cases
(INC-15.2 «điểm bị book», SR-22.3 e-invoice) where they were.

Pack DATA only (same pattern as #2077 / SR-22.3): rows in ``ams_use_case_keywords`` (project TADS),
``ams_use_case_routes``, ``ams_use_case_fields`` and the ``allowed_targets`` of W1-01 ``s07c_action``.
The expression of ``s07a_project_key.kw_hit_rules`` is NOT changed.

Offline, no DB: the pack's own ``s07a_project_key`` runs through the real ``column_derive``
operation (``operations.derive_column`` + ``ExprEngine``), as the engine does. The expression and
the rules are read from the pack, never copied here.

Red when reverted (proved below by running the same samples against a changed rule set):
  * the ``project`` of the SR-24.01 rows dropped → a FADS / VADS ticket routes to SR-24.01;
  * a bare «book» rule → every use case that says «điểm bị book» (INC-15.2) gets SR-24.01 hits.
"""
from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

import pytest

PACK = (Path(__file__).resolve().parents[1]
        / "runtime/workforce_seed/packs/ams-w1-ticket-coordination.json")
W1_01, SR2401, SR223 = "wf_ams_w1_01", "wf_ams_sr_24_1", "wf_ams_sr_22_3"
UC = "SR-24.01"

# synthetic TADS tickets (MSP / shop codes are the sample values of the spec's mock, not real data)
TEMPLATE_SENTENCE = ("MSP bị book ở màn hình tra cứu tồn kho nhưng không thấy giao dịch book "
                     "ở màn check book")
POSITIVE = [
    TEMPLATE_SENTENCE,
    "[RSA] MSP 00001313 bị book nhưng không thấy giao dịch book. Shop 80006",
    "Check book MSP 00006938, mã shop 80938",
    "Nhờ kiểm tra book cho MSP 00007748 tại shop 80605",
    "Không tìm thấy chứng từ nào book trong 90 ngày, MSP 00001313",
    "Chưa có phiếu book nào của MSP 00001313 nhưng cột Đã đặt (book) vẫn là 2",
    "MSP 00007748 hiển thị Đã đặt (book) = 6 mà tab Giao dịch đang book trống",
    "Không thấy lệnh nào của MSP 00006938 ở shop 80938",
    "Không thấy lệnh trên màn tồn kho của shop 80605",
    # the AMS template also asks "kiểm tra đơn hàng": that wording must not move the ticket
    "Nhờ kiểm tra đơn hàng. MSP 00001313 bị book ở shop 80006, không thấy giao dịch book, mã shop 80006",
]
# the other use cases that share vocabulary with SR-24.01
INC152 = "Fsell: điểm bị book, đơn huỷ, voucher đổi điểm không được trả lại"
EINVOICE = "[RSA] Nhờ kiểm tra log cấp phát hoá đơn điện tử cho đơn 99001000000000000000001"
# words that contain «book» but are not this use case
NOT_SR2401 = [
    "book", "điểm bị book", "khách book lịch hẹn", "booking online", INC152,
    "Nhờ kiểm tra đơn hàng 99001000000000000000001", "tồn kho shop 80006 lệch",
    "MSP 00001313 sai giá", "kiểm tra lệnh chuyển kho", "không thấy lệnh in",
]


def _pack() -> dict:
    return json.loads(PACK.read_text("utf-8"))


def _table(name: str, pack: dict | None = None) -> dict:
    return next(t for t in (pack or _pack())["tables"] if t["name"] == name)


def _steps(pack: dict | None = None) -> dict[str, dict]:
    # #2275: W1-01's s02_detect / s07a_project_key bind library skills; effective_steps gives their params
    from services.tests._pack_step_params import effective_steps
    wf = next(w for w in (pack or _pack())["workflows"] if w["id"] == W1_01)
    return {s["id"]: s for s in effective_steps(wf["definition"]["steps"])}


def _ver(v: str) -> tuple[int, ...]:
    return tuple(map(int, v.split(".")))


def _rules() -> list[dict]:
    return _table("ams_use_case_keywords")["rows"]


def _derived(key: str, text: str, rules: list[dict] | None = None) -> dict:
    """``s07a_project_key`` on one synthetic ticket — the pack's derivations, real op."""
    import pandas as pd

    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    rules = _rules() if rules is None else rules
    row = {"key": key, "text": text, "use_case_code": "", "target_user": "",
           "comments": None, "attachments": None, "kw_rules": rules}
    out = asyncio.run(derive_column.execute(_steps()["s07a_project_key"]["params"],
                                            pd.DataFrame([row]), OpContext(expr=ExprEngine())))
    return out.iloc[0].to_dict()


def _route(key: str, text: str, rules: list[dict] | None = None) -> str:
    return _derived(key, text, rules)["use_case"]


def _hit(key: str, text: str, rules: list[dict] | None = None) -> set[str]:
    return {r["use_case"] for r in _derived(key, text, rules)["kw_hit_rules"]}


def _mine(rules: list[dict] | None = None) -> list[dict]:
    return [r for r in (_rules() if rules is None else rules) if r["use_case"] == UC]


# ── data and versions (R-12) ──────────────────────────────────────────────────

def test_route_row_and_version():
    routes = _table("ams_use_case_routes")
    assert {"use_case": UC, "workflow_id": SR2401, "needs_confirmation": 0, "concludes": True} in routes["rows"]
    assert _ver(routes["version"]) >= (1, 9, 0)
    assert [r["use_case"] for r in routes["rows"]].count(UC) == 1


def test_fields_row_is_the_sr_22_3_row_and_version():
    fields = _table("ams_use_case_fields")
    row = {"project": "TADS", "use_case": UC, "pl": "", "epic": "", "assignee": "",
           "monitor_only": True, "monitor_ams_required": True,  # #2469: Monitor do người chạy chọn (khuôn #2218)
           "ack_comment": "", "required_in_use_case": False, "labels": [], "final_assign_manual": False}  # + ack_comment (#2841), required_in_use_case (#2798)
    assert row in fields["rows"]
    sr223 = next(r for r in fields["rows"] if r["project"] == "TADS" and r["use_case"] == "SR-22.3")
    skip = {"use_case", "monitor_ams_required"}  # SR-22.3 still reads the ticket's Monitor; SR-24.01 takes the chosen one
    assert {k: v for k, v in sr223.items() if k not in skip} == {k: v for k, v in row.items() if k not in skip}
    assert _ver(fields["version"]) >= (1, 26, 0)


def test_keyword_rows_are_scoped_to_tads_and_specific():
    from services.runtime.workforce_seed.pack_tables import table_problems

    assert table_problems(_pack()) == []
    table = _table("ams_use_case_keywords")
    assert _ver(table["version"]) >= (1, 10, 0)
    mine = _mine()
    assert len(mine) >= 5
    assert {r["project"] for r in mine} == {"TADS"}
    assert all(r["all_of"] and all(p.startswith("(?i)") for p in r["all_of"]) for r in mine)
    assert all(0 < r["weight"] <= 2 for r in mine)


def test_no_sr_24_01_rule_is_the_bare_word_book():
    """«book» alone is INC-15.2's «điểm bị book» (Fsell) and more: every row needs a phrase."""
    mine = _mine()
    for text in ("book", "điểm bị book", "khách book lịch hẹn", "booking online"):
        assert UC not in _hit("TADS-1", text), text
    for r in mine:  # no row is satisfied by a lone «book»
        assert not all(re.search(p, "book") for p in r["all_of"]), r["all_of"]


def test_w1_01_dispatch_and_version():
    wf = next(w for w in _pack()["workflows"] if w["id"] == W1_01)
    assert _ver(wf["version"]) >= (1, 45, 0)  # the only reader of the 3 tables: the bump rebinds them
    params = _steps()["s07c_action"]["params"]
    allowed = params["allowed_targets"]
    assert SR2401 in allowed and SR223 in allowed  # appended after ci's targets (order is not a contract)
    assert len(allowed) == len(set(allowed))
    # what the hand-off gives wf_ams_sr_24_1: the four inputs of the spec + shop_code, taken from W1's extraction
    given = params["handoff_inputs"]
    for name in ("issue_key", "project_key", "issue_type", "monitor", "shop_code"):
        assert name in given, name
    assert "shop_code" in {f["name"] for f in
                           _steps()["s02_detect"]["params"]["fields"]}


# ── routing with the pack's own expression (R-12) ─────────────────────────────

@pytest.mark.parametrize("text", POSITIVE)
def test_a_tads_book_ticket_routes_to_sr_24_01(text):
    col = _derived("TADS-67005", text)
    assert col["use_case"] == UC, (text, col["kw_scores"])
    assert {r["use_case"] for r in col["kw_hit_rules"]} >= {UC}


def test_the_template_sentence_scores_over_the_shop_rules():
    """«mã shop» is an SR-05.1 row (weight 1, every project); SR-24.01 has to win with it present.
    #2583: the row now needs a create/update verb (spec ams-w1-01-keyword-fix), so the fixture
    carries «đổi» to keep SR-05.1 scoring."""
    scores = dict(map(tuple, _derived("TADS-67005", POSITIVE[-1] + ", đổi mã shop 80006")["kw_scores"]))
    assert scores[UC] > scores.get("SR-05.1", 0) >= 1


@pytest.mark.parametrize("project", ["FADS", "VADS", "QADS"])
@pytest.mark.parametrize("text", POSITIVE)
def test_other_projects_never_get_sr_24_01(project, text):
    col = _derived(f"{project}-9", text)
    assert UC not in {r["use_case"] for r in col["kw_hit_rules"]}
    assert col["use_case"] != UC


@pytest.mark.parametrize("text", NOT_SR2401)
def test_nearby_tads_wordings_do_not_hit_sr_24_01(text):
    assert UC not in _hit("TADS-1", text), text


def test_inc_15_2_and_sr_22_3_samples_keep_their_route():
    assert _route("TADS-1", INC152) == "INC-15.2"
    assert UC not in _hit("TADS-1", INC152)
    assert _route("TADS-1", EINVOICE) == "SR-22.3"
    assert UC not in _hit("TADS-1", EINVOICE)


# ── red when reverted: the same samples against a changed rule set ────────────

def test_red_when_the_project_column_of_the_sr_24_01_rows_is_dropped():
    unscoped = [dict(r, project="") if r["use_case"] == UC else r for r in _rules()]
    for project in ("FADS", "VADS"):  # the blank project = every project (the old behaviour)
        assert _route(f"{project}-9", TEMPLATE_SENTENCE, unscoped) == UC
        assert _route(f"{project}-9", TEMPLATE_SENTENCE) != UC  # the pack as shipped


def test_red_when_a_bare_book_rule_is_added():
    with_bare = [*_rules(), {"use_case": UC, "all_of": ["(?i)\\bbook\\b"], "weight": 1,
                             "project": "TADS"}]
    assert UC in _hit("TADS-1", "điểm bị book", with_bare)  # what the sample tests would see
    assert UC not in _hit("TADS-1", "điểm bị book")  # the pack as shipped
    assert UC in _hit("TADS-1", INC152, with_bare)
    assert UC not in _hit("TADS-1", INC152)
