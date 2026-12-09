"""Spec ocr-core-quality R-5 (#2823): a code read on an image needs two independent sources.

A ``code`` field read on an image (``image_input=True``) is ``verified`` only when, after
``grounding.normalize_code``, two of these agree: (a) the whole-image read, (b) the re-read
of deterministic overlapping tiles at ``kb.ocr.image_tokens_retry``, (c) ``code_candidates``
of the pack. The OCR text of the same model (``cross_text``) no longer verifies a code; a
mismatch is unverified, reason ``code_crosscheck``, with ``offered_value`` + ``read_value``.
Other field types keep document-image-read R-3. The model is a double; images synthetic.
"""
from __future__ import annotations

import asyncio
import base64
import copy
import io
import json
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from services.runtime.ai.eval.extraction_validation import validate_extraction_result
from services.runtime.ai.extraction_contract import validate_field_config
from services.runtime.ai.image_budget import ImageBudget
from services.runtime.operations._code_crosscheck import (
    code_candidates,
    crop_tiles,
    tile_boxes,
)
from services.runtime.operations.base import OpContext, OperationError
from services.runtime.specs.expr_engine import ExprEngine
from services.tests.test_document_image_read import _png, _result

LIMITS = SimpleNamespace(extract_max_fields=10, extract_max_field_name_chars=64,
                         extract_max_instruction_chars=200)
REF = "minio://agentos/tenants/t1/mcp/jira-files/TADS-MOCK-2823/receipt.png"
#: synthetic 23-digit order codes; OFF_BY_ONE differs from CODE in the last digit
CODE, OFF_BY_ONE = "99001000000000006875008", "99001000000000006875009"
CODE_SPACED = "99001000000000 006875008"
OCR = f"Nội dung CK: {CODE_SPACED}\nSố tiền 184.000 đ"


def _fields(*raw: dict) -> list[dict]:
    return validate_field_config(list(raw), limits=LIMITS)


CODE_FIELD = {"name": "order_code", "type": "code", "cross_check": True, "instruction": ""}


def _image(value, *, reads=None, candidates=(), cross_text=OCR, field=CODE_FIELD) -> dict:
    fields = _fields(field)
    return validate_extraction_result(
        cross_text or "", _result(**{field["name"]: (value, None)}), fields,
        cross_text=cross_text, image_input=True,
        code_reads=reads, code_candidates=list(candidates))


# ── the verdict (validate_extraction_result) ─────────────────────────────────


def test_a_tile_read_one_digit_off_is_unverified_and_keeps_both_values():
    out = _image(CODE, reads={"order_code": [OFF_BY_ONE, OFF_BY_ONE]})
    ev = out["evidence"]["order_code"]
    assert out["data"] == {"order_code": None}
    assert (ev["status"], ev["reason"]) == ("unverified", "code_crosscheck")
    assert ev["offered_value"] == CODE and ev["read_value"] == OFF_BY_ONE
    assert ev["source_span"] is None
    assert out["validation"] == {"outcome": "partial", "unverified_fields": ["order_code"]}


def test_a_candidate_of_the_pack_is_the_second_source():
    out = _image(CODE, candidates=[CODE_SPACED])
    assert out["data"] == {"order_code": CODE}
    assert out["evidence"]["order_code"]["status"] == "verified"
    assert "source" not in out["evidence"]["order_code"]  # a model read carries no source


def test_the_ocr_text_alone_no_longer_verifies_a_code_read_on_an_image():
    """Before R-5 this was verified: the OCR text of the same model prints the code."""
    out = _image(CODE)
    ev = out["evidence"]["order_code"]
    assert (ev["status"], ev["reason"], ev["read_value"]) == (
        "unverified", "code_crosscheck", None)


def test_a_code_without_cross_check_flag_is_judged_the_same_way():
    field = {"name": "ref", "type": "code", "instruction": ""}
    out = _image(CODE, field=field)
    assert out["evidence"]["ref"]["reason"] == "code_crosscheck"
    assert _image(CODE, field=field, reads={"ref": [CODE]})["evidence"]["ref"]["status"] \
        == "verified"


@pytest.mark.parametrize("read", [CODE_SPACED, "9900100000000-0006875008", "99001.0000000000068.75008"])
def test_a_tile_read_matches_across_code_separators(read):
    out = _image(CODE, reads={"order_code": ["", read]})
    ev = out["evidence"]["order_code"]
    assert out["data"] == {"order_code": CODE} and ev["status"] == "verified"
    assert ev["source_span"] == {"quote": CODE_SPACED}  # display quote still from the OCR


def test_one_agreeing_tile_is_enough_and_the_read_value_is_the_other_source():
    agree = _image(CODE, reads={"order_code": [OFF_BY_ONE, CODE]})
    assert agree["evidence"]["order_code"]["status"] == "verified"
    other = _image(CODE, reads={"order_code": ["1", OFF_BY_ONE, OFF_BY_ONE]})
    assert other["evidence"]["order_code"]["read_value"] == OFF_BY_ONE


def test_a_code_read_from_text_is_unchanged():
    fields = _fields({"name": "order_code", "type": "code", "instruction": ""})
    out = validate_extraction_result(f"Mã đơn hàng: {CODE_SPACED}", _result(
        order_code=(CODE, f"Mã đơn hàng: {CODE_SPACED}")), fields)
    assert out["evidence"]["order_code"]["status"] == "verified"


@pytest.mark.parametrize("field, value, status", [
    ({"name": "amount", "type": "number", "cross_check": True, "instruction": ""},
     184000, "verified"),
    ({"name": "wallet", "type": "string", "instruction": ""}, "Nội dung CK", "verified"),
    ({"name": "amount", "type": "number", "cross_check": True, "instruction": ""},
     185000, "unverified"),
])
def test_other_types_on_an_image_keep_the_ocr_double_read(field, value, status):
    out = _image(value, field=field, reads={field["name"]: [str(value)]})
    ev = out["evidence"][field["name"]]
    assert ev["status"] == status
    assert ev.get("reason") in (None, "", "cross_check")


def test_the_unverified_question_keeps_the_public_reason_vocabulary():
    from services.runtime.unverified_question_projector import from_grounding

    out = _image(CODE, reads={"order_code": [OFF_BY_ONE]})
    (question,) = from_grounding(out, "run:step")
    assert question.reason_code == "unverified"
    assert question.offered_payload == {"value": CODE}


# ── source (c): the param ────────────────────────────────────────────────────


def test_code_candidates_param():
    assert code_candidates({}) == []
    assert code_candidates({"code_candidates": [CODE, " ", "-"]}) == [CODE]
    for bad in ("${ticket_codes}", ["${ticket_codes}"]):
        with pytest.raises(OperationError, match="chưa được thay"):
            code_candidates({"code_candidates": bad})
    for bad in (CODE, [123], {"a": 1}):
        with pytest.raises(OperationError, match="danh sách chuỗi"):
            code_candidates({"code_candidates": bad})


def _schema_errors(params: dict) -> list[str]:
    from services.runtime.specs.validator import validate_skill_spec

    fixture = Path(__file__).parent / "fixtures" / "an_khoa_skill_spec.json"
    spec = json.loads(fixture.read_text(encoding="utf-8"))
    spec["operations"] = [{"id": "op_x", "kind": "extract", "input_ref": "doc",
                           "params": params}]
    return [f"{e.path}: {e.message}" for e in validate_skill_spec(spec).errors
            if e.code == "schema"]


def test_the_catalog_accepts_code_candidates():
    base = {"fields": [{"name": "order_code", "type": "code", "instruction": "Mã đơn"}]}
    assert _schema_errors({**base, "code_candidates": [CODE]}) == []
    assert _schema_errors({**base, "code_candidates": "${ticket_codes}"}) == []
    assert _schema_errors({**base, "code_candidates": [1]}) != []
    assert _schema_errors({**base, "code_candidate": [CODE]}) != []  # a typo is refused


# ── source (b): the tiles ────────────────────────────────────────────────────


def test_tiles_are_deterministic_full_width_overlapping_bands():
    boxes = tile_boxes(480, 1000)
    assert boxes == tile_boxes(480, 1000)
    assert boxes == [(0, 0, 480, 500), (0, 250, 480, 750), (0, 500, 480, 1000)]
    # any line up to a quarter of the height lies whole in one band
    for top in range(0, 1000 - 250 + 1, 10):
        assert any(t <= top and top + 250 <= b for _l, t, _r, b in boxes), top


def test_tiles_are_cut_from_the_image_and_a_broken_image_has_none():
    from PIL import Image

    tiles = crop_tiles(_png(480, 229), "image/png")
    assert [size for _b, size in tiles] == [(480, 114), (480, 114), (480, 114)]
    with Image.open(io.BytesIO(tiles[0][0])) as tile:
        assert tile.format == "PNG"
    assert crop_tiles(b"not an image", "image/png") == []


def test_band_tiles_go_through_the_one_crop_loop(monkeypatch):
    """Red if ``crop_tiles`` grows its own Pillow loop again (second path to
    ``ai.image_tiles.crop``): the band plan is handed to the shared cutter."""
    from services.runtime.ai import image_tiles

    seen = []

    def _spy(body, media, boxes):
        seen.append(boxes(480, 1000) if callable(boxes) else boxes)
        return [(b"t", (480, 500))]

    monkeypatch.setattr(image_tiles, "crop", _spy)
    assert crop_tiles(b"img", "image/png") == [(b"t", (480, 500))]
    assert seen == [tile_boxes(480, 1000)]


# ── the op: (a) + (b) + (c) wired, budgets sent ──────────────────────────────


class _Gateway:
    """Answers the whole image with ``whole`` and every tile with the next of ``tiles``."""
    calls: list[dict] = []
    whole: dict = {}
    tiles: list = []
    full_uri: str = ""
    _lock = threading.Lock()  # tiles are read concurrently

    def complete_with_tool(self, **kwargs):
        with _Gateway._lock:
            _Gateway.calls.append(kwargs)
            n = len(_Gateway.calls)
        if kwargs["images"] == [_Gateway.full_uri]:
            return SimpleNamespace(tool_input=copy.deepcopy(_Gateway.whole))
        answer = _Gateway.tiles[(n - 2) % len(_Gateway.tiles)]
        if isinstance(answer, Exception):
            raise answer
        return SimpleNamespace(tool_input=copy.deepcopy(answer))


@pytest.fixture
def vision(monkeypatch):
    from services.api import config_llm
    from services.runtime import object_refs
    from services.runtime.ai import image_budget, llm_service

    body = _png(480, 229)
    monkeypatch.setattr(object_refs, "read_ref_bytes", lambda ref, **_kw: body)
    monkeypatch.setattr(config_llm, "tier_is_self_hosted", lambda tier: tier == "vision")
    monkeypatch.setattr(llm_service, "_resolve_tier_config", lambda feature, tier, tenant=None: (
        tier, {"provider": "openai_compat", "model": f"{tier}-double"}))
    monkeypatch.setattr(llm_service, "LLMService", _Gateway)
    # dense from 0.1 MP: the 480 × 229 image (0.11 MP) gets the dense budget
    monkeypatch.setattr(image_budget, "load_budget", lambda store=None: ImageBudget(
        image_tokens=280, image_tokens_dense=560, dense_min_megapixels=0.1,
        image_tokens_retry=1120))
    _Gateway.calls, _Gateway.tiles = [], []
    _Gateway.full_uri = f"data:image/png;base64,{base64.b64encode(body).decode('ascii')}"
    return body


FIELDS = [
    {"name": "doc_type", "type": "enum", "options": ["transfer", "other"], "instruction": ""},
    {"name": "order_code", "type": "code", "cross_check": True, "instruction": "Mã đơn"},
    {"name": "amount", "type": "number", "cross_check": True, "instruction": "Số tiền"},
]


def _run(params: dict) -> dict:
    from services.runtime.operations.extract import execute

    ctx = OpContext(expr=ExprEngine(), extra={"tenant_id": "t1"})
    return asyncio.run(execute({"fields": FIELDS, "cross_text": OCR, **params},
                               {"ref": REF, "mime": "image/png"}, ctx))


def _whole(code=CODE) -> dict:
    return _result(doc_type=("transfer", None), order_code=(code, None),
                   amount=(184000, "Số tiền 184.000 đ"))


def test_the_op_rereads_the_code_on_tiles_at_the_retry_budget(vision):
    _Gateway.whole = _whole()
    _Gateway.tiles = [_result(order_code=(None, None)), _result(order_code=(CODE_SPACED, None))]
    out = _run({})
    whole, *tiles = _Gateway.calls
    assert whole["image_tokens"] == 560  # by the pixel size (R-2)
    assert len(tiles) == 3
    assert {t["image_tokens"] for t in tiles} == {1120}
    assert all(t["images"] != whole["images"] for t in tiles)
    tool = tiles[0]["tools"][0]["input_schema"]["properties"]["data"]
    assert tool["required"] == ["order_code"]  # only the code fields are re-read
    assert out["data"] == {"doc_type": "transfer", "order_code": CODE, "amount": 184000}
    assert out["evidence"]["order_code"]["status"] == "verified"


def test_the_op_holds_a_code_the_tiles_read_otherwise(vision):
    _Gateway.whole = _whole()
    _Gateway.tiles = [_result(order_code=(OFF_BY_ONE, None))]
    ev = _run({})["evidence"]["order_code"]
    assert (ev["status"], ev["reason"]) == ("unverified", "code_crosscheck")
    assert (ev["offered_value"], ev["read_value"]) == (CODE, OFF_BY_ONE)


def test_a_known_candidate_needs_no_reread(vision):
    _Gateway.whole = _whole()
    out = _run({"code_candidates": [CODE]})
    assert len(_Gateway.calls) == 1
    assert out["evidence"]["order_code"]["status"] == "verified"


def test_a_malformed_tile_answer_reads_nothing_there(vision):
    _Gateway.whole = _whole()
    _Gateway.tiles = [{"data": "x"}]
    ev = _run({})["evidence"]["order_code"]
    assert (ev["reason"], ev["read_value"]) == ("code_crosscheck", None)


def test_a_failed_tile_call_fails_loud(vision):
    _Gateway.whole = _whole()
    _Gateway.tiles = [RuntimeError("vision down")]
    with pytest.raises(OperationError, match="đọc lại mã"):
        _run({})


def test_an_unbound_candidates_wiring_fails_before_any_call(vision):
    _Gateway.whole = _whole()
    with pytest.raises(OperationError, match="chưa được thay"):
        _run({"code_candidates": "${codes}"})
    assert _Gateway.calls == []


# ── R-11: the field's own shape (`pattern`, a code field only) ───────────────

#: synthetic: a 20-digit code (the wrong shape for a 23-digit order code)
SHORT = "99001000000000006875"
SHAPED = {**CODE_FIELD, "pattern": r"\d{23}"}


def test_pattern_is_kept_on_a_code_field_and_absent_otherwise():
    (field,) = _fields(SHAPED)
    assert field["pattern"] == r"\d{23}"
    (plain,) = _fields(CODE_FIELD)
    assert "pattern" not in plain


@pytest.mark.parametrize("raw, match", [
    ({"name": "ref", "type": "string", "pattern": r"\d+", "instruction": ""}, "chỉ dùng cho kiểu code"),
    ({"name": "ref", "type": "date", "pattern": r"\d+", "instruction": ""}, "chỉ dùng cho kiểu code"),
    ({**CODE_FIELD, "pattern": 23}, "pattern phải là chuỗi"),
    ({**CODE_FIELD, "pattern": ""}, "pattern phải là chuỗi"),
    ({**CODE_FIELD, "pattern": "x" * 201}, "pattern phải là chuỗi"),
    ({**CODE_FIELD, "pattern": r"[0-9"}, "pattern không hợp lệ"),
])
def test_a_wrong_pattern_declaration_fails_loud(raw, match):
    with pytest.raises(OperationError, match=match):
        _fields(raw)


def test_the_pattern_is_never_sent_to_the_model():
    from services.runtime.ai.extraction_contract import build_tool

    assert "pattern" not in json.dumps(build_tool(_fields(SHAPED)))


def test_a_code_of_the_pattern_shape_is_judged_as_before():
    out = _image(CODE, reads={"order_code": [CODE_SPACED]}, field=SHAPED)
    assert out["data"] == {"order_code": CODE}
    assert out["evidence"]["order_code"]["status"] == "verified"
    # separators are removed before the pattern applies
    assert _image(CODE_SPACED, candidates=[CODE], field=SHAPED)["evidence"]["order_code"][
        "status"] == "verified"


def test_a_wrong_shape_is_held_even_when_a_second_source_agrees():
    from services.runtime.ai.extraction_contract import EXTRACTION_DEMOTED

    before = EXTRACTION_DEMOTED.labels("shape")._value.get()
    out = _image(SHORT, reads={"order_code": [SHORT]}, candidates=[SHORT], field=SHAPED)
    ev = out["evidence"]["order_code"]
    assert out["data"] == {"order_code": None}
    assert ev == {"status": "unverified", "source_span": None, "offered_value": SHORT,
                  "offered_quote": None, "reason": "shape"}
    assert EXTRACTION_DEMOTED.labels("shape")._value.get() == before + 1
    # without the pattern the same two sources verify it (the check is the pattern's)
    assert _image(SHORT, reads={"order_code": [SHORT]})["evidence"]["order_code"][
        "status"] == "verified"


def test_a_wrong_shape_printed_verbatim_in_a_text_source_is_not_rescued():
    """Red if ``shape`` leaves ``_SOURCE_REASONS``: ``ground_value_in_source`` would find
    the 20 digits in the text and verify the wrong field value."""
    source = f"Mã đơn hàng: {SHORT}"
    out = validate_extraction_result(
        source, _result(order_code=(SHORT, None)),
        _fields({"name": "order_code", "type": "code", "pattern": r"\d{23}", "instruction": ""}))
    ev = out["evidence"]["order_code"]
    assert out["data"] == {"order_code": None}
    assert (ev["status"], ev["reason"]) == ("unverified", "shape")


def test_shape_keeps_the_public_reason_vocabulary():
    from services.runtime.unverified_question_projector import from_grounding

    (question,) = from_grounding(_image(SHORT, field=SHAPED), "run:step")
    assert question.reason_code == "unverified"


# ── R-5 extension: an EMPTY whole-image code, a band read and a candidate ────

ORDER_NUMBER = {"name": "order_number", "type": "code", "instruction": "Số đơn"}


def test_an_empty_code_takes_the_band_read_equal_to_a_candidate_of_its_shape():
    out = _image(None, reads={"order_code": ["", CODE_SPACED]}, candidates=[CODE],
                 field=SHAPED)
    ev = out["evidence"]["order_code"]
    assert out["data"] == {"order_code": CODE_SPACED}
    assert ev == {"status": "verified", "source_span": {"quote": CODE_SPACED},
                  "source": "band_read"}  # provenance: not the model's whole-image read


@pytest.mark.parametrize("field", [
    ORDER_NUMBER,                                  # no pattern: never promoted
    {**ORDER_NUMBER, "pattern": r"\d{10}"},        # the candidate is not this field's shape
])
def test_two_sources_agreeing_on_a_number_do_not_put_it_in_another_field(field):
    """The e3 class: the band read and the ticket's order code agree on 23 digits, but
    ``order_number`` is not the order code — it must stay empty, never verified."""
    out = _image(None, reads={"order_number": [CODE]}, candidates=[CODE], field=field)
    assert out["data"] == {"order_number": None}
    assert out["evidence"]["order_number"] == {"status": "empty", "source_span": None}


def test_no_promotion_without_an_agreeing_read_or_with_two_candidates_read():
    other = "99001000000000006875111"
    assert _image(None, reads={"order_code": [OFF_BY_ONE]}, candidates=[CODE],
                  field=SHAPED, cross_text="")["data"] == {"order_code": None}
    assert _image(None, reads={"order_code": [CODE, other]}, candidates=[CODE, other],
                  field=SHAPED)["data"] == {"order_code": None}  # ambiguous
    assert _image(None, reads={"order_code": [CODE]}, candidates=[CODE], field=SHAPED,
                  cross_text="")["data"] == {"order_code": CODE}  # a band read == (c), no OCR text


# ── R-5 amendment (B 2026-12-09): the OCR text counts as a re-read of an EMPTY code ──


def test_an_empty_code_takes_the_one_candidate_of_its_shape_found_in_the_ocr_text():
    """Red if ``promoted_code`` ignores ``cross_text``: no tile read, the ticket's code is
    printed (with a separator) in the OCR text of the same image. Counted apart from a
    band read, so the dashboard tells the two sources apart."""
    from services.runtime.ai.extraction_contract import EXTRACTION_SPAN_RECOVERED

    def count(reason: str) -> float:
        return EXTRACTION_SPAN_RECOVERED.labels(reason)._value.get()

    before = (count("code_ocr_text"), count("code_band_read"))
    out = _image(None, reads={}, candidates=[CODE], field=SHAPED)
    ev = out["evidence"]["order_code"]
    assert out["data"] == {"order_code": CODE}
    assert ev == {"status": "verified", "source_span": {"quote": CODE_SPACED},
                  "source": "ocr_text"}  # the W2 pack shows it as code_source ocr_extract
    assert (count("code_ocr_text"), count("code_band_read")) == (before[0] + 1, before[1])


@pytest.mark.parametrize("cross_text, candidates, field", [
    (OCR, [CODE], ORDER_NUMBER),                         # no pattern: never promoted
    (OCR, [CODE], {**ORDER_NUMBER, "pattern": r"\d{10}"}),  # not this field's shape
    (f"Mã {CODE}1", [CODE], SHAPED),                    # inside a longer number
    (f"{CODE} / {OFF_BY_ONE}", [CODE, OFF_BY_ONE], SHAPED),  # two candidates: ambiguous
    ("Số tiền 184.000 đ", [CODE], SHAPED),              # not in the text
])
def test_the_ocr_text_promotes_nothing_without_one_whole_candidate_of_the_shape(
        cross_text, candidates, field):
    out = _image(None, reads={}, candidates=candidates, cross_text=cross_text, field=field)
    assert out["data"] == {field["name"]: None}


def test_the_ocr_text_never_verifies_a_filled_code():
    """The amendment covers an EMPTY field only: a whole-image read that no tile read and
    no candidate confirms stays unverified even when the OCR text prints it."""
    out = _image(CODE, reads={}, candidates=[], field=SHAPED)
    assert out["evidence"]["order_code"]["reason"] == "code_crosscheck"


def test_an_empty_code_is_never_promoted_on_a_text_input():
    fields = _fields(SHAPED)
    out = validate_extraction_result(f"x {CODE}", _result(order_code=(None, None)), fields,
                                     code_reads={"order_code": [CODE]}, code_candidates=[CODE])
    assert out["data"] == {"order_code": None}


def test_fields_to_reread_an_empty_code_only_with_a_candidate_of_its_shape():
    from services.runtime.operations._code_crosscheck import fields_to_reread

    shaped, plain = _fields(SHAPED, ORDER_NUMBER)
    raw = _result(order_code=(None, None), order_number=(None, None))
    assert fields_to_reread([shaped, plain], raw, [CODE]) == [shaped]
    assert fields_to_reread([shaped, plain], raw, []) == []
    assert fields_to_reread([shaped, plain], raw, [SHORT]) == []
    # a value of the wrong shape is held whatever the tiles read: no re-read
    assert fields_to_reread([shaped], _result(order_code=(SHORT, None)), []) == []


SHAPED_FIELDS = [FIELDS[0], {**FIELDS[1], "pattern": r"\d{23}"},
                 {"name": "order_number", "type": "code", "instruction": "Số đơn"}, FIELDS[2]]


def _run_shaped(params: dict) -> dict:
    from services.runtime.operations.extract import execute

    ctx = OpContext(expr=ExprEngine(), extra={"tenant_id": "t1"})
    return asyncio.run(execute({"fields": SHAPED_FIELDS, "cross_text": OCR, **params},
                               {"ref": REF, "mime": "image/png"}, ctx))


def _whole_empty() -> dict:
    return _result(doc_type=("transfer", None), order_code=(None, None),
                   order_number=(None, None), amount=(184000, "Số tiền 184.000 đ"))


def test_the_op_promotes_an_empty_code_only_into_the_field_of_its_shape(vision):
    _Gateway.whole = _whole_empty()
    _Gateway.tiles = [_result(order_code=(CODE, None), order_number=(CODE, None))]
    out = _run_shaped({"code_candidates": [CODE]})
    assert len(_Gateway.calls) == 4  # whole + 3 bands
    tool = _Gateway.calls[1]["tools"][0]["input_schema"]["properties"]["data"]
    assert tool["required"] == ["order_code"]  # order_number has no pattern: not re-read
    assert out["data"]["order_code"] == CODE
    assert out["evidence"]["order_code"]["status"] == "verified"
    assert out["data"]["order_number"] is None
    assert out["evidence"]["order_number"]["status"] == "empty"


def test_the_op_makes_no_extra_call_for_an_empty_code_without_candidates(vision):
    _Gateway.whole = _whole_empty()
    out = _run_shaped({})
    assert len(_Gateway.calls) == 1
    assert out["data"]["order_code"] is None
