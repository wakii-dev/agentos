"""Spec work-intake T-8 — the Phiếu 6 RÕ projection (R-6) and the bank (R-25, R-26).

Expected values come from the locked prototype's own ``RO[].val`` over its 10 examples
(seed ``work_intake/seed_examples.json`` + sidecar ``fixtures/work_intake/prototype_expected.json``). One documented difference:
``output.result`` reads the example-only ``out`` text in the prototype; the server reads
what the story says the last step ends with (``six_ro.result_name``).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from services.runtime import work_intake as wi
from services.runtime.ai.work_intake import question_bank as qb
from services.runtime.work_intake import examples as wi_examples
from services.runtime.work_intake import six_ro

ROOT = Path(__file__).resolve().parents[2]
SCHEMAS = ROOT / "contracts" / "schemas"
EXPECTED = {e["index"]: e for e in json.loads(
    (Path(__file__).parent / "fixtures" / "work_intake" / "prototype_expected.json")
    .read_text(encoding="utf-8"))["expected"]}
EXAMPLES = [{**e, "expected": EXPECTED[e["index"]]} for e in wi_examples.load()["examples"]]


def _schema(name: str) -> dict:
    return json.loads((SCHEMAS / name).read_text(encoding="utf-8"))


def _validator(name: str) -> Draft202012Validator:
    six = _schema("work-intake-six-clear.schema.json")
    registry = Registry().with_resources([
        ("work-intake-six-clear.schema.json", Resource.from_contents(six)),
        (six["$id"], Resource.from_contents(six))])
    schema = _schema(name)
    return Draft202012Validator(schema, registry=registry)


def _project(example, askback=None, overrides=None):
    return six_ro.project(title=example["title"], mode=example["mode"], story=example["story"],
                          askback=askback, overrides=overrides, files=example["files"])


def _values(form) -> dict[str, str]:
    return {f["field_id"]: f["value"] for f in form["fields"]}


# ── one source: the contract ─────────────────────────────────────────────────

def test_the_fifteen_keys_are_read_from_the_contract():
    enum = _schema("work-intake-six-clear.schema.json")["$defs"][
        "WorkIntakeSixClearFieldId"]["enum"]
    assert six_ro.FIELD_IDS == tuple(enum) and len(enum) == 15
    assert [len(ids) for _, ids in six_ro.GROUPS] == [4, 3, 2, 2, 3, 1]
    assert [s["field_id"] for s in six_ro.field_specs()] == enum


def test_the_field_to_lane_table():
    assert {f: six_ro.group_of(f) for f in six_ro.FIELD_IDS if six_ro.group_of(f)} == {
        "goal.systems": "get", "goal.users": "out", "output.steps": "do",
        "output.result": "out"}
    with pytest.raises(wi.WorkIntakeValidationError):
        six_ro.group_of("problem.nope")


def test_twelve_required_in_the_office_eleven_elsewhere():
    for mode, count in (("office", 12), ("fptshop", 11), ("longchau", 11)):
        assert sum(six_ro.is_required(f, mode) for f in six_ro.FIELD_IDS) == count
    assert not six_ro.is_required("deadline.target", "fptshop")


# ── projection vs the prototype ──────────────────────────────────────────────

@pytest.mark.parametrize("example", EXAMPLES, ids=lambda e: f"ex{e['index']}")
def test_projection_matches_the_prototype(example):
    form = _project(example)
    _validator("work-intake-six-clear.schema.json").validate(form)
    got, want = _values(form), dict(example["expected"]["six_ro"])
    assert got.pop("output.result") == (
        f"{six_ro.result_name(example['story'])}, gửi {example['story']['recipient']}")
    want.pop("output.result")
    assert got == want
    required = [f["field_id"] for f in form["fields"] if f["required"]]
    assert required == example["expected"]["required"]


def test_states_with_no_answers():
    form = _project(EXAMPLES[0])
    state = {f["field_id"]: f["state"] for f in form["fields"]}
    assert state["problem.current"] == "story"
    assert state["goal.why"] == "suggested" and state["budget"] == "suggested"
    assert state["output.steps"] == "answer"
    assert state["problem.kpi"] == "missing"
    assert state["deadline.roadmap"] == "optional" and state["owner.units"] == "optional"
    assert six_ro.missing_required(form) == ["problem.kpi"]
    shop = _project(EXAMPLES[4])
    assert {f["field_id"]: f["state"] for f in shop["fields"]}["deadline.target"] == "optional"


def test_answers_fill_output_steps_result_and_why():
    ex = EXAMPLES[0]
    questions = qb.build(mode=ex["mode"], story=ex["story"], files=ex["files"])
    answers = [
        {"question_id": "bank.source", "choice": "Tôi tải lên mỗi lần"},
        {"question_id": "bank.changes", "choice": "Còn thứ khác", "other_text": "kỳ đối soát"},
        {"question_id": "bank.unknown", "choice": "Dừng lại hỏi tôi"},
        {"question_id": "bank.review", "choice": "Gửi thẳng"},
        {"question_id": "bank.scale", "choice": "Nơi nào cũng làm"},
    ]
    values = _values(_project(ex, {"questions": questions, "answers": answers}))
    assert values["output.steps"] == (
        "Cách chạy: Tự động theo lịch: Sáng thứ Hai hằng tuần\n"
        "Lấy dữ liệu: BaoCaoQuy_mau.csv, Bravo_TK111_mau.xlsx (Tôi tải lên mỗi lần)\n"
        "Thay đổi mỗi lần chạy: kỳ đối soát\nGặp trường hợp lạ: Dừng lại hỏi tôi")
    assert values["output.result"] == "3 file chênh lệch, gửi Nhóm kế toán đối soát. Gửi thẳng"
    assert values["goal.why"] == ("Giảm khoảng 12 giờ làm tay mỗi tháng cho mỗi phòng ban, "
                                  "phòng ban nào cũng làm việc này")


def test_answer_text_rules():
    q = {"options": ["Đúng", "Còn thứ khác"], "allow_other": True}
    assert six_ro.answer_text(q, {"choice": "Đúng", "other_text": "x"}) == "Đúng"
    assert six_ro.answer_text(q, {"choice": "Còn thứ khác", "other_text": " y "}) == "y"
    assert six_ro.answer_text(q, {"choice": "Còn thứ khác"}) == "Còn thứ khác"
    assert six_ro.answer_text({**q, "allow_other": False},
                              {"choice": "Còn thứ khác", "other_text": "y"}) == "Còn thứ khác"
    assert six_ro.answer_text(q, None) == ""


def test_result_name_falls_back_to_the_generic_word():
    assert six_ro.result_name({"steps": [{"key": "a", "have_after": "x"},
                                         {"key": "b", "have_after": " "}]}) == "x"
    assert six_ro.result_name({}) == six_ro.DEFAULT_RESULT


def test_links_in_systems_show_host_and_path_only():
    story = {"steps": [{"key": "s1", "where": "internal_system", "system_name": "Jira",
                        "access_link": "https://reqs.frt.vn/browse?jql=secret"},
                       {"key": "s2", "where": "other", "system_name": "Ngân hàng"}]}
    values = six_ro.prefill(title="t", mode="office", story=story)
    assert values["goal.systems"] == "Hệ thống nội bộ (Jira, reqs.frt.vn/browse)\nNgân hàng"


# ── hand edits (override + stale) ────────────────────────────────────────────

def test_an_edit_is_kept_and_flagged_stale_when_its_source_moves():
    ex = EXAMPLES[0]
    before = six_ro.prefill(title=ex["title"], mode="office", story=ex["story"],
                            files=ex["files"])
    edits = six_ro.apply_edits({}, {"goal.users": "Kế toán HO", "problem.kpi": ""},
                               prefilled=before, at="2026-12-15T00:00:00Z")
    form = _project(ex, overrides=edits)
    fields = {f["field_id"]: f for f in form["fields"]}
    assert fields["goal.users"]["value"] == "Kế toán HO"
    assert fields["goal.users"]["state"] == "override" and not fields["goal.users"]["stale"]
    assert fields["problem.kpi"]["state"] == "override"
    assert "problem.kpi" in six_ro.missing_required(form)  # an emptied edit is still empty
    changed = {**ex, "story": {**ex["story"], "recipient": "Nhóm khác"}}
    fields = {f["field_id"]: f for f in _project(changed, overrides=edits)["fields"]}
    assert fields["goal.users"]["value"] == "Kế toán HO" and fields["goal.users"]["stale"]
    assert fields["output.result"]["value"].endswith("gửi Nhóm khác")  # not edited: follows
    dropped = six_ro.apply_edits(edits, {"goal.users": None}, prefilled=before, at="t")
    assert set(dropped) == {"problem.kpi"}


def test_edit_validation():
    with pytest.raises(wi.WorkIntakeValidationError):
        six_ro.apply_edits({}, {"problem.nope": "x"}, prefilled={}, at="t")
    with pytest.raises(wi.WorkIntakeValidationError):
        six_ro.apply_edits({}, {"budget": "x" * (six_ro.MAX_VALUE + 1)}, prefilled={}, at="t")
    with pytest.raises(wi.WorkIntakeValidationError):
        six_ro.prefill(title="t", mode="warehouse", story={})


def test_a_long_value_is_cut_visibly():
    steps = [{"key": f"s{i}", "where": "excel_file", "actions": ["x" * 300] * 20}
             for i in range(3)]
    value = six_ro.prefill(title="t", mode="office", story={"steps": steps})["problem.current"]
    assert len(value) == six_ro.MAX_VALUE and value.endswith("…")


# ── the bank (R-25, R-26) ────────────────────────────────────────────────────

@pytest.mark.parametrize("example", EXAMPLES, ids=lambda e: f"ex{e['index']}")
def test_every_bank_question_is_a_contract_question(example):
    validator = _validator("work-intake-ask-back-question.schema.json")
    questions = qb.build(mode=example["mode"], story=example["story"], files=example["files"])
    assert [q["question_id"] for q in questions] == list(qb.QUESTION_IDS)
    for q in questions:
        validator.validate(q)
        assert q["group"] == (None if q["kind"] == "files" else six_ro.GROUP.get(q["field"]))


def test_bank_texts_read_files_recipient_and_mode():
    ex = EXAMPLES[0]
    by_id = {q["question_id"]: q for q in qb.build(mode="office", story=ex["story"],
                                                    files=ex["files"])}
    assert by_id["bank.files"]["text"].startswith(
        "Oshin số nhận được 2 file mẫu và 1 file kết quả.")
    assert by_id["bank.review"]["text"] == (
        "Trước khi gửi kết quả cho Nhóm kế toán đối soát, có cần ai xem lại không?")
    assert by_id["bank.scale"]["text"] == "Các phòng ban khác có làm việc này giống anh/chị không?"
    empty = {q["question_id"]: q for q in qb.build(mode="longchau", story={})}
    assert empty["bank.files"]["text"].startswith("Oshin số chưa nhận được file nào.")
    assert "cho người nhận," in empty["bank.review"]["text"]
    assert "nhà thuốc" in empty["bank.scale"]["text"]
    long = {q["question_id"]: q for q in qb.build(mode="office",
                                                   story={"recipient": "x" * 300})}
    assert "cho người nhận," in long["bank.review"]["text"]


def test_only_the_file_question_is_kind_files_and_not_a_node():
    questions = qb.build(mode="office", story={})
    assert [(q["question_id"], q["group"]) for q in questions if q["kind"] == "files"] == [
        ("bank.files", None)]
    assert {q["question_id"]: q["group"] for q in questions} == {
        "bank.files": None, "bank.source": "get", "bank.login": "get", "bank.changes": "do",
        "bank.writes": "do", "bank.unknown": "do", "bank.review": "out", "bank.scale": None}
    assert qb.bank_fields() == ("goal.systems", "output.steps", "output.result", "goal.why")


def test_bank_order_and_the_two_closed_questions_of_d42():
    assert qb.QUESTION_IDS == tuple(f"bank.{k}" for k in (
        "files", "source", "login", "changes", "writes", "unknown", "review", "scale"))
    by_id = {q["question_id"]: q for q in qb.build(mode="office", story={})}
    login, writes = by_id["bank.login"], by_id["bank.writes"]
    assert (login["field"], login["group"], login["from"], login["kind"], login["allow_other"],
            login["node_label"]) == ("goal.systems", "get", "missing", "choice", True,
                                     "Cách đăng nhập")
    assert login["options"] == ["Không cần đăng nhập", "Tài khoản và mật khẩu",
                                "Có mã OTP hoặc captcha", "Cách khác"]
    assert (writes["field"], writes["group"], writes["from"], writes["kind"],
            writes["allow_other"], writes["node_label"]) == (
        "output.steps", "do", "missing", "choice", True, "Ghi vào hệ thống")
    assert writes["options"] == ["Chỉ xem và lấy số liệu", "Chưa rõ",
                                 "Có, nhập hoặc sửa vào hệ thống"]
    for q in (login, writes):
        assert qb.TEXT_MIN <= len(q["text"]) <= qb.TEXT_MAX and 2 <= len(q["options"]) <= 4


def test_source_answer_wins_the_get_line_when_login_is_answered_too():
    ex = EXAMPLES[0]
    questions = qb.build(mode=ex["mode"], story=ex["story"], files=ex["files"])
    answers = [{"question_id": "bank.login", "choice": "Không cần đăng nhập"},
               {"question_id": "bank.source", "choice": "Tôi tải lên mỗi lần"}]
    steps = _values(_project(ex, {"questions": questions, "answers": answers}))["output.steps"]
    assert "(Tôi tải lên mỗi lần)" in steps and "(Không cần đăng nhập)" not in steps


def test_writes_answer_shows_in_output_steps():
    ex = EXAMPLES[0]
    questions = qb.build(mode=ex["mode"], story=ex["story"], files=ex["files"])
    answers = [{"question_id": "bank.writes", "choice": "Có, nhập hoặc sửa vào hệ thống",
                "other_text": "Bravo"}]
    steps = _values(_project(ex, {"questions": questions, "answers": answers}))["output.steps"]
    assert "Ghi vào hệ thống: Bravo" in steps
