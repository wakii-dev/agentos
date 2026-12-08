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
