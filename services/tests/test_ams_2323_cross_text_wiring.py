"""#2323 — the OCR text of a picture reaches the ``extract`` op of ``document_image_extract``.

Failure (E2E TADS-67302 on INC-03.1 2.7.0): «Chưa đọc chắc … (đọc trên ảnh: 6875008; OCR:
6875008)» — both reads agree, the field is still unverified. Root: ``document_image_extract@1.0.0``
declares ``cross_text`` with ``source: "skill"``; the interpreter substitutes a ``${name}`` op
param only for a ``source: "user"`` non-table input (``specs/interpreter._substitute_scalar_params``),
so the op got the literal ``"${cross_text}"`` and every cross_check field failed against it.
Why not caught: the golden double (``_w2_inc031_doubles.image_model``) read ``cross_text`` from
the STEP wiring, never from the op params the interpreter hands the op.

Here the REAL path: the library entry (``loader.load_pack``) bound with the pack step's own
``params`` (``contract_trial.bind_usage`` = ``skill_library.apply_params`` + the skill-spec
validator, what ``resolve_step`` does), its ``inputs`` checked (``data_flow.usage_problems``) and
resolved for one ``for_each`` item (``executor._resolve_value``), then ``Interpreter.run_skill_spec``
→ the registered ``extract`` op. Only the model, the object store and the tier config are doubles;
the OCR text and the image are synthetic.

* 1.1.0: the op receives the OCR text, the agreeing reads are verified (red without the library fix);
* 1.0.0: the token is NOT substituted and the op now refuses it (red without the extract fix);
* the pack pins 1.1.0 (INC-03.1 2.7.1, INC-03.2 2.6.1); 1.0.0 stays byte-identical.
"""
from __future__ import annotations

import asyncio
import struct
import zlib
from types import SimpleNamespace

import pytest

from services.runtime.operations.base import OpContext, OperationError
from services.runtime.specs.expr_engine import ExprEngine
from services.tests.test_ams_2158_inc03_unviewable_order_code import (
    W2_OVERLAY,
    WORKFLOWS,
    _load,
)
from services.tests.test_ams_2175_ewallet_txn_code import _wf_steps

REF = "minio://agentos/tenants/long_chau/mcp/jira-files/TADS-MOCK-2323/chi-tiet-2323.png"
#: synthetic OCR text of the «Chi tiết đơn hàng» picture (TADS-67302 shape, no real data)
OCR = "Chi tiết đơn hàng\n6875008 Đã giao\nKho mẫu\nTổng cộng 184.000đ"
ITEM = {"file": "chi-tiet-2323.png", "text": OCR, "ref": REF, "mime": "image/png"}


def _png(width: int, height: int) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    rows = b"".join(b"\x00" + b"\xff\xff\xff" * width for _ in range(height))
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def _entry(version: str) -> dict:
    from services.runtime.workforce_seed.loader import load_pack

    return next(e for e in load_pack("library-text")["skills"]
                if e["skill_id"] == "document_image_extract" and e["version"] == version)


class _Gateway:
    """The vision model on the synthetic picture: it answers the fields the call's tool asks
    for — every field on the whole image, only the code fields on a tile (ocr-core-quality
    R-5 re-read) — with what the picture prints."""
    calls: list[dict] = []

    def complete_with_tool(self, **kwargs):
        _Gateway.calls.append(kwargs)
        answer = {"doc_type": ("order_detail", None), "order_code": (None, None),
                  "order_number": ("6875008", "6875008"),
                  "amount": ("184.000đ", "Tổng cộng 184.000đ"), "paid_at": (None, None),
                  "transaction_ref": (None, None), "wallet": (None, None)}
        asked = kwargs["tools"][0]["input_schema"]["properties"]["data"]["properties"]
        answer = {k: v for k, v in answer.items() if k in asked}
        return SimpleNamespace(tool_input={
            "data": {k: v for k, (v, _q) in answer.items()},
            "evidence": {k: {"source_span": {"quote": q} if q else None}
                         for k, (_v, q) in answer.items()}})


@pytest.fixture
def seams(monkeypatch):
    """Doubles of the model, the object store and the tier config; a spy on the op's
    ``cross_text`` — the value the interpreter handed the op."""
    from services.api import config_llm
    from services.runtime import object_refs
    from services.runtime.ai import llm_service
    from services.runtime.operations import extract

    monkeypatch.setattr(object_refs, "read_ref_bytes", lambda ref, **_kw: _png(1280, 900))
    monkeypatch.setattr(config_llm, "tier_is_self_hosted", lambda tier: tier == "vision")
    monkeypatch.setattr(llm_service, "_resolve_tier_config", lambda feature, tier, tenant=None: (
        tier, {"provider": "openai_compat", "model": f"{tier}-double"}))
    monkeypatch.setattr(llm_service, "LLMService", _Gateway)
    _Gateway.calls = []
    seen: list = []
    real = extract._cross_text

    def _spy(params, ctx):
        seen.append(params.get("cross_text"))
        return real(params, ctx)

    monkeypatch.setattr(extract, "_cross_text", _spy)
    return seen


def _run_step(wf: str, version: str) -> dict:
    """Bind the pack's s02d usage to ``version`` and run it for one picture."""
    from services.runtime.executor import _resolve_value
    from services.runtime.skills.contract_trial import bind_usage
    from services.runtime.specs.interpreter import Interpreter
    from services.runtime.workforce_seed.data_flow import usage_problems

    step = _wf_steps(W2_OVERLAY, wf)["s02d_image_fields"]
    # #2823 T-5c: the pack now also binds code_candidates (1.2.0); this case pins the
    # cross_text wiring of 1.0.0 / 1.1.0, which declare no such input.
    step = {**step, "inputs": {k: v for k, v in step["inputs"].items() if k != "code_candidates"}}
    spec = bind_usage(_entry(version), step["params"])
    assert usage_problems(spec, {"id": "s02d_image_fields", **step}) == []
    inputs = _resolve_value(step["inputs"], {"img": ITEM}, fail_loud=True)
    assert inputs == {"image": {"ref": REF, "mime": "image/png"}, "cross_text": OCR}
    result = asyncio.run(Interpreter().run_skill_spec(
        spec, inputs, extra={"run_id": "run-2323", "step_id": "s02d_image_fields",
                             "tenant_id": "long_chau"}))
    return result.outputs["extraction"]


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_ocr_text_reaches_the_op_and_agreeing_reads_are_verified(seams, wf):
    out = _run_step(wf, "1.1.0")
    assert seams == [OCR]  # the op got the OCR text of THIS picture, not "${cross_text}"
    # ocr-core-quality R-5: the code order_number read on the whole image (call 1) is re-read
    # on the 3 tiles of the picture (calls 2-4, only that field) — the OCR text no longer
    # verifies a code, the agreeing tile read does. Was 1 call before R-5.
    assert len(_Gateway.calls) == 1 + 3
    assert {c["model_tier"] for c in _Gateway.calls} == {"vision"}
    assert [sorted(c["tools"][0]["input_schema"]["properties"]["data"]["properties"])
            for c in _Gateway.calls[1:]] == [["order_number"]] * 3
    assert out["data"]["order_number"] == "6875008"
    assert out["evidence"]["order_number"]["status"] == "verified"
    assert out["data"]["amount"] == "184.000đ"
    assert out["evidence"]["amount"]["status"] == "verified"
    assert "order_number" not in out["validation"]["unverified_fields"]
    assert out["image"] == {"width": 1280, "height": 900}


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_1_0_0_never_receives_the_text_and_the_op_refuses_the_token(seams, wf):
    """The defect, pinned: source ``skill`` is not substituted (the interpreter's rule is
    right), so the op sees the bare token — and now fails loud instead of reading every
    cross_check field as unverified."""
    with pytest.raises(OperationError, match=r"cross_text chưa được thay"):
        _run_step(wf, "1.0.0")
    assert seams == ["${cross_text}"]
    assert _Gateway.calls == []  # refused before any model call


@pytest.mark.parametrize("token", ["${cross_text}", "${img_text}", "${_x1}"])
def test_the_extract_op_refuses_an_unbound_cross_text_token(seams, token):
    from services.runtime.operations.extract import execute

    ctx = OpContext(expr=ExprEngine(), extra={"tenant_id": "t1"})
    with pytest.raises(OperationError, match="kiểm khai báo đầu vào của skill"):
        asyncio.run(execute({"fields": [{"name": "f", "type": "code", "cross_check": True,
                                         "instruction": ""}], "cross_text": token},
                            {"ref": REF, "mime": "image/png"}, ctx))
    assert _Gateway.calls == []


@pytest.mark.parametrize("text", ["Mã ${cross_text} trên ảnh", "$ {cross_text}", "${1x}", ""])
def test_text_that_is_not_a_whole_token_is_read_as_text(seams, text):
    from services.runtime.operations.extract import _cross_text

    assert _cross_text({"cross_text": text}, OpContext(expr=ExprEngine(), extra={})) == text


def test_the_library_keeps_1_0_0_and_adds_1_1_0_with_a_user_cross_text():
    from services.runtime.skills.versioning import infer_bump

    old, new = _entry("1.0.0"), _entry("1.1.0")
    src = {v: {i["name"]: (i["source"], i["type"]) for i in e["spec"]["inputs"]}
           for v, e in (("1.0.0", old), ("1.1.0", new))}
    assert src["1.0.0"]["cross_text"] == ("skill", "string")  # published, immutable
    assert src["1.1.0"] == {"image": ("skill", "object"), "cross_text": ("user", "string"),
                            "fields": ("const", "array")}
    assert new["spec"]["operations"] == old["spec"]["operations"]
    assert infer_bump(old["spec"], new["spec"]) == "patch"  # same I/O names/types, same chain


def test_the_pack_pins_the_image_read_and_bumps_both_workflows():
    overlay = _load(W2_OVERLAY)["workflows"]
    assert (overlay["wf_ams_inc_03_1"]["version"], overlay["wf_ams_inc_03_2"]["version"]) \
        == ("2.20.0", "2.19.0")  # #3089 R-24 (mã ngắn 5+7); #2823 R-5b source; #2823 T-13; #2823 T-5c; #2823; #2500; #2489; #2426 (detail re-read, partial); #2420, #2415, #2383, #2368, #2360, #2354 bumped both again on top of #2323's 2.7.1 / 2.6.1
    for wf in WORKFLOWS:
        assert _wf_steps(W2_OVERLAY, wf)["s02d_image_fields"]["skill_ref"] == {
            "skill_id": "document_image_extract", "version": "1.2.0"}  # #2823 T-5c; #2323: 1.1.0
    notes = _load(W2_OVERLAY)["pack"]["_comment"]
    assert any(n.startswith("#2323") for n in notes)


@pytest.mark.parametrize("version", ["1.0.0", "1.1.0"])
def test_both_contract_cases_pass(version):
    from services.runtime.skills.contract_trial_cases import case_for, case_trial
    from services.runtime.skills.versioning import gate_signature

    entry = _entry(version)
    assert case_trial(entry, case_for(entry)) == gate_signature(entry["spec"])
