"""Spec ``workflow-text-edit`` R-1, R-3, R-4 — the pure half: which strings of a
definition are editable display text, and when a replacement is refused.

No database: the module under test is pure. The definition is synthetic and names no
use case.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from services.runtime import workflow_text_edit as wte
from services.runtime.workflow_text_edit import TextEditError, apply_edits, list_texts

DEFINITION = {
    "id": "wf_sample",
    "name": "Quy trình mẫu",
    "inputs": [
        {"name": "from_date", "type": "date", "label": "Từ ngày", "note": "Ngày đầu kỳ"},
        {"name": "source_file", "type": "file", "label": "Tệp nguồn"},
        {"name": "limit", "type": "number", "label": 5},
        {"type": "text", "label": "Ô không có tên"},
    ],
    "steps": [
        {"id": "s01_read", "type": "tool", "title": "Đọc dữ liệu",
         "params": {"title": "cột dữ liệu", "expr": "${from_date}"}},
        {"id": "s02_check", "type": "tool", "title": "Kiểm tra",
         "config": {"reason": "Thiếu mã", "skill_ref": {"skill_id": "sk", "version": "1.0.0"}}},
        {"id": "s03_approval", "type": "approval", "title": "Duyệt kết quả",
         "payload": {"title": "Kết quả kỳ ${from_date}",
                     "summary": "Có ${s02_check.count} dòng cần xem, mẫu {{ky}} và ${from_date}.",
                     "approver_hint": "Trưởng nhóm xem trước khi duyệt",
                     "rows": "${s02_check.rows}"}},
        {"type": "tool", "title": "Bước không có id"},
        {"id": "s05_notify", "type": "notify", "title": None},
    ],
    "_authorization_grants": {"datasets.raw_read": {"actor": "someone"}},
}

EXPECTED_TEXTS = [
    {"path": "steps.s01_read.title", "text": "Đọc dữ liệu"},
    {"path": "steps.s02_check.title", "text": "Kiểm tra"},
    {"path": "steps.s03_approval.title", "text": "Duyệt kết quả"},
    {"path": "steps.s03_approval.payload.title", "text": "Kết quả kỳ ${from_date}"},
    {"path": "steps.s03_approval.payload.summary",
     "text": "Có ${s02_check.count} dòng cần xem, mẫu {{ky}} và ${from_date}."},
    {"path": "steps.s03_approval.payload.approver_hint",
     "text": "Trưởng nhóm xem trước khi duyệt"},
    {"path": "inputs.from_date.label", "text": "Từ ngày"},
    {"path": "inputs.from_date.note", "text": "Ngày đầu kỳ"},
    {"path": "inputs.source_file.label", "text": "Tệp nguồn"},
]


def _problems(definition, edits) -> list[dict]:
    with pytest.raises(TextEditError) as caught:
        apply_edits(definition, edits)
    return caught.value.problems


def _codes(definition, edits) -> list[tuple[str, str]]:
    return [(p["path"], p["code"]) for p in _problems(definition, edits)]


def _diff_paths(before, after, prefix="") -> list[str]:
    """Every JSON location where two documents differ (whole-document compare)."""
    if isinstance(before, dict) and isinstance(after, dict):
        out: list[str] = []
        for key in sorted(set(before) | set(after)):
            if key not in before or key not in after:
                out.append(f"{prefix}/{key}")
            else:
                out += _diff_paths(before[key], after[key], f"{prefix}/{key}")
        return out
    if isinstance(before, list) and isinstance(after, list) and len(before) == len(after):
        return [d for i, (b, a) in enumerate(zip(before, after))
                for d in _diff_paths(b, a, f"{prefix}/{i}")]
    return [] if before == after and type(before) is type(after) else [prefix]


# ── the allowlist is data ────────────────────────────────────────────────────

def test_the_allowlist_file_is_the_v1_field_list():
    data = json.loads(Path(wte.__file__).with_name("workflow_text_fields.json").read_text("utf-8"))
    assert data["collections"] == {"steps": "id", "inputs": "name"}
    assert sorted(data["fields"]) == sorted([
        "steps.*.title", "steps.*.payload.summary", "steps.*.payload.approver_hint",
        "steps.*.payload.title", "inputs.*.label", "inputs.*.note"])
    assert sorted(wte.allowed_patterns()) == sorted(data["fields"])


@pytest.mark.parametrize("content", [
    {"collections": {"steps": "id"}, "fields": ["steps.title"]},
    {"collections": {"steps": "id"}, "fields": ["tools.*.title"]},
    {"collections": {"steps": "id"}, "fields": ["steps.*.title", "steps.*.title"]},
    {"collections": {"steps": "id"}, "fields": []},
    {"collections": {}, "fields": ["steps.*.title"]},
    {"fields": ["steps.*.title"]},
])
def test_a_malformed_allowlist_fails_loud(tmp_path, monkeypatch, content):
    bad = tmp_path / "fields.json"
    bad.write_text(json.dumps(content), encoding="utf-8")
    monkeypatch.setattr(wte, "_FIELDS_FILE", bad)
    wte.allowed_fields.cache_clear()
    try:
        with pytest.raises(ValueError):
            wte.allowed_fields()
    finally:
        monkeypatch.undo()
        wte.allowed_fields.cache_clear()


# ── list_texts (R-1) ─────────────────────────────────────────────────────────

def test_list_texts_returns_every_existing_text_field_by_id_and_name():
    assert list_texts(DEFINITION) == EXPECTED_TEXTS


def test_list_texts_skips_items_without_a_name_and_non_text_fields():
    paths = [t["path"] for t in list_texts(DEFINITION)]
    assert "inputs.limit.label" not in paths          # a number, not a text
    assert "steps.s05_notify.title" not in paths      # null
    assert not any("không có" in t["text"] for t in list_texts(DEFINITION))  # unnamed items
    assert not any(".params." in p or ".config." in p or p.endswith(".rows") for p in paths)


@pytest.mark.parametrize("definition", [None, [], "x", {}, {"steps": "nope", "inputs": 3},
                                        {"steps": [None, 1, "a", []], "inputs": [None]}])
def test_list_texts_tolerates_a_malformed_definition(definition):
    assert list_texts(definition) == []


def test_a_name_with_a_dot_is_addressable():
    definition = {"steps": [{"id": "grp.s1", "title": "Một"}],
                  "inputs": [{"name": "a.b", "label": "Nhãn"}]}
    assert list_texts(definition) == [{"path": "steps.grp.s1.title", "text": "Một"},
                                      {"path": "inputs.a.b.label", "text": "Nhãn"}]
    updated, changes = apply_edits(definition, [{"path": "steps.grp.s1.title", "text": "Hai"},
                                                {"path": "inputs.a.b.label", "text": "Mới"}])
    assert updated["steps"][0]["title"] == "Hai" and updated["inputs"][0]["label"] == "Mới"
    assert [c["path"] for c in changes] == ["steps.grp.s1.title", "inputs.a.b.label"]


def test_a_path_two_places_share_is_left_out_and_refused():
    duplicate_ids = {"steps": [{"id": "s1", "title": "A"}, {"id": "s1", "title": "B"},
                               {"id": "s2", "title": "C"}]}
    assert list_texts(duplicate_ids) == [{"path": "steps.s2.title", "text": "C"}]
    assert _codes(duplicate_ids, [{"path": "steps.s1.title", "text": "X"}]) == [
        ("steps.s1.title", wte.AMBIGUOUS_PATH)]
    # a dotted id colliding with a nested field of another step
    collide = {"steps": [{"id": "a.payload", "title": "A"},
                         {"id": "a", "title": "T", "payload": {"title": "B"}}]}
    assert [t["path"] for t in list_texts(collide)] == ["steps.a.title"]
    assert _codes(collide, [{"path": "steps.a.payload.title", "text": "X"}]) == [
        ("steps.a.payload.title", wte.AMBIGUOUS_PATH)]


# ── apply_edits: the happy path (R-2 at the pure level) ──────────────────────

def test_apply_changes_only_the_edited_paths_and_never_the_input():
    original = copy.deepcopy(DEFINITION)
    edits = [
        {"path": "steps.s01_read.title", "text": "Đọc dữ liệu đầu vào"},
        {"path": "inputs.from_date.label", "text": "Ngày bắt đầu"},
        {"path": "steps.s03_approval.payload.approver_hint", "text": "Quản lý xem trước"},
    ]
    updated, changes = apply_edits(DEFINITION, edits)
    assert DEFINITION == original, "apply_edits mutated its input"
    assert changes == [
        {"path": "steps.s01_read.title", "before": "Đọc dữ liệu",
         "after": "Đọc dữ liệu đầu vào"},
        {"path": "inputs.from_date.label", "before": "Từ ngày", "after": "Ngày bắt đầu"},
        {"path": "steps.s03_approval.payload.approver_hint",
         "before": "Trưởng nhóm xem trước khi duyệt", "after": "Quản lý xem trước"},
    ]
    assert _diff_paths(DEFINITION, updated) == [
        "/inputs/0/label", "/steps/0/title", "/steps/2/payload/approver_hint"]
    # the result shares no mutable node with the input
    updated["steps"][2]["payload"]["rows"] = "changed"
    updated["_authorization_grants"]["datasets.raw_read"]["actor"] = "other"
    assert DEFINITION == original
    # and reads back through list_texts
    texts = {t["path"]: t["text"] for t in list_texts(apply_edits(DEFINITION, edits)[0])}
    assert texts["steps.s01_read.title"] == "Đọc dữ liệu đầu vào"
    assert texts["inputs.from_date.label"] == "Ngày bắt đầu"


def test_an_edit_equal_to_the_current_text_is_valid_and_changes_nothing():
    updated, changes = apply_edits(DEFINITION, [
        {"path": "steps.s01_read.title", "text": "Đọc dữ liệu"},
        {"path": "steps.s02_check.title", "text": "Kiểm tra lại"}])
    assert [c["path"] for c in changes] == ["steps.s02_check.title"]
    assert _diff_paths(DEFINITION, updated) == ["/steps/1/title"]
    same, none = apply_edits(DEFINITION, [{"path": "steps.s01_read.title",
                                           "text": "Đọc dữ liệu"}])
    assert none == [] and same == DEFINITION and same is not DEFINITION


def test_placeholders_may_move_but_not_change():
    path = "steps.s03_approval.payload.summary"
    moved = "Mẫu {{ky}}: kỳ ${from_date} có ${s02_check.count} dòng."
    updated, changes = apply_edits(DEFINITION, [{"path": path, "text": moved}])
    assert updated["steps"][2]["payload"]["summary"] == moved and len(changes) == 1


# ── apply_edits: every refusal (R-3, R-4) ────────────────────────────────────

@pytest.mark.parametrize("path,code", [
    ("name", wte.PATH_NOT_ALLOWED),                          # workflow name: not here
    ("steps.s01_read.params.title", wte.PATH_NOT_ALLOWED),   # data, not display text
    ("steps.s02_check.config.reason", wte.PATH_NOT_ALLOWED),
    ("steps.s03_approval.payload.rows", wte.PATH_NOT_ALLOWED),
    ("inputs.from_date.type", wte.PATH_NOT_ALLOWED),
    ("steps..title", wte.PATH_NOT_ALLOWED),
    ("_authorization_grants.datasets.raw_read.actor", wte.PATH_NOT_ALLOWED),
    ("steps.s99_missing.title", wte.UNKNOWN_ITEM),
    ("inputs.no_such_input.label", wte.UNKNOWN_ITEM),
    ("steps.s01_read.payload.summary", wte.FIELD_MISSING),   # step has no payload
    ("inputs.source_file.note", wte.FIELD_MISSING),          # absent: never created
    ("inputs.limit.label", wte.FIELD_MISSING),               # not a text
    ("steps.s05_notify.title", wte.FIELD_MISSING),           # null
])
def test_a_path_outside_the_allowlist_or_the_definition_is_refused(path, code):
    assert _codes(DEFINITION, [{"path": path, "text": "Câu mới"}]) == [(path, code)]


@pytest.mark.parametrize("text", ["", "   ", "\n\t "])
def test_empty_text_is_refused(text):
    assert _codes(DEFINITION, [{"path": "steps.s01_read.title", "text": text}]) == [
        ("steps.s01_read.title", wte.EMPTY_TEXT)]


@pytest.mark.parametrize("text", ["a\x00b", "chuông\x07", "xoá\x7f", "\ud800 lẻ"])
def test_a_character_the_database_cannot_store_is_refused(text):
    """NUL and lone surrogates fail the JSONB insert; other control characters store
    but do not belong in a display text. All are refused naming the path — tab and
    line breaks stay allowed."""
    path = "steps.s01_read.title"
    assert _codes(DEFINITION, [{"path": path, "text": text}]) == [
        (path, wte.INVALID_CHARACTERS)]
    kept = "dòng 1\n\tdòng 2\r\n"
    assert apply_edits(DEFINITION, [{"path": path, "text": kept}])[1][0]["after"] == kept


def test_text_length_limit():
    path = "steps.s01_read.title"
    at_limit = "a" * wte.MAX_TEXT_LENGTH
    assert apply_edits(DEFINITION, [{"path": path, "text": at_limit}])[1][0]["after"] == at_limit
    assert _codes(DEFINITION, [{"path": path, "text": at_limit + "a"}]) == [
        (path, wte.TEXT_TOO_LONG)]
    assert wte.MAX_TEXT_LENGTH == 2000 and wte.MAX_EDITS == 100


@pytest.mark.parametrize("text,missing,extra", [
    ("Có dòng cần xem, mẫu {{ky}} và ${from_date}.", ["${s02_check.count}"], []),
    ("Có ${s02_check.count} dòng, mẫu {{ky}}, ${from_date}, ${limit}.", [], ["${limit}"]),
    ("Có ${s02_check.count} dòng cần xem và ${from_date}.", ["{{ky}}"], []),
    ("Có ${s02_check.total} dòng, mẫu {{ ky }} và ${from_date}.",
     ["${s02_check.count}", "{{ky}}"], ["${s02_check.total}", "{{ ky }}"]),
    ("${from_date} ${from_date} có ${s02_check.count} dòng, mẫu {{ky}}.", [], ["${from_date}"]),
])
def test_a_changed_placeholder_set_is_refused(text, missing, extra):
    path = "steps.s03_approval.payload.summary"
    [problem] = _problems(DEFINITION, [{"path": path, "text": text}])
    assert (problem["path"], problem["code"]) == (path, wte.PLACEHOLDERS_CHANGED)
    assert problem["missing"] == missing and problem["extra"] == extra
    for token in missing + extra:
        assert token in problem["message"]


def test_a_text_without_placeholders_may_not_gain_one():
    assert _codes(DEFINITION, [{"path": "steps.s01_read.title", "text": "Đọc ${x}"}]) == [
        ("steps.s01_read.title", wte.PLACEHOLDERS_CHANGED)]


def test_a_duplicate_path_in_one_request_is_refused():
    assert _codes(DEFINITION, [{"path": "steps.s01_read.title", "text": "Một"},
                               {"path": "steps.s01_read.title", "text": "Hai"}]) == [
        ("steps.s01_read.title", wte.DUPLICATE_PATH)]


def test_edit_count_limit():
    one = {"path": "steps.s01_read.title", "text": "Câu mới"}
    assert _codes(DEFINITION, [one] * (wte.MAX_EDITS + 1)) == [("", wte.TOO_MANY_EDITS)]
    assert _codes(DEFINITION, []) == [("", wte.NO_EDITS)]
    assert _codes(DEFINITION, None) == [("", wte.NO_EDITS)]
    many = {"steps": [{"id": f"s{i}", "title": f"Bước {i}"} for i in range(wte.MAX_EDITS)]}
    _updated, changes = apply_edits(many, [{"path": f"steps.s{i}.title", "text": f"Mới {i}"}
                                           for i in range(wte.MAX_EDITS)])
    assert len(changes) == wte.MAX_EDITS


@pytest.mark.parametrize("edit", [None, "steps.s01_read.title", {"path": "steps.s01_read.title"},
                                  {"text": "x"}, {"path": 5, "text": "x"},
                                  {"path": "steps.s01_read.title", "text": 5},
                                  {"path": "", "text": "x"}])
def test_a_malformed_edit_is_refused(edit):
    [problem] = _problems(DEFINITION, [edit])
    assert problem["code"] == wte.INVALID_EDIT


def test_a_definition_that_is_not_an_object_is_refused():
    assert _codes(None, [{"path": "steps.s1.title", "text": "x"}]) == [("", wte.FIELD_MISSING)]


def test_every_problem_is_reported_and_nothing_is_applied():
    original = copy.deepcopy(DEFINITION)
    edits = [
        {"path": "steps.s01_read.title", "text": "Câu hợp lệ"},
        {"path": "steps.s02_check.config.reason", "text": "x"},
        {"path": "steps.s99_missing.title", "text": "x"},
        {"path": "inputs.source_file.note", "text": "x"},
        {"path": "inputs.from_date.label", "text": "  "},
        {"path": "inputs.from_date.note", "text": "n" * 2001},
        {"path": "steps.s03_approval.payload.title", "text": "Kết quả"},
        {"path": "steps.s01_read.title", "text": "Lặp lại"},
    ]
    problems = _problems(DEFINITION, edits)
    assert [(p["path"], p["code"]) for p in problems] == [
        ("steps.s02_check.config.reason", wte.PATH_NOT_ALLOWED),
        ("steps.s99_missing.title", wte.UNKNOWN_ITEM),
        ("inputs.source_file.note", wte.FIELD_MISSING),
        ("inputs.from_date.label", wte.EMPTY_TEXT),
        ("inputs.from_date.note", wte.TEXT_TOO_LONG),
        ("steps.s03_approval.payload.title", wte.PLACEHOLDERS_CHANGED),
        ("steps.s01_read.title", wte.DUPLICATE_PATH),
    ]
    assert all(p["message"] for p in problems)
    assert DEFINITION == original
