"""Factory S2a — document field reading routes to a person below the confidence threshold.

Spec digital-worker-factory R-8: "OCR từng trường bắt buộc ≥ 0.95, dưới ngưỡng chuyển
người". Harness: **Validation** — the confidence is DETERMINISTIC (a value verified against
its verbatim quote = 1.0, empty or unverified = 0.0; the model's own confidence is never
read) and **Governance** — a required field below the threshold sets
``review.route = human`` (the HR approval step reads it), never a guessed value.
Synthetic, PII-free documents only.
"""
from __future__ import annotations

import asyncio

import pytest

from services.api.config import settings
from services.runtime.ai.eval.extraction_validation import (
    ROUTE_AUTO, ROUTE_HUMAN, validate_extraction_result,
)
from services.runtime.ai.extraction_contract import validate_field_config
from services.runtime.operations.base import OperationError
from services.runtime.skills.contract_trial import bind_usage
from services.runtime.workforce_seed import load_pack

SOURCE = ("Giấy chứng nhận nghỉ việc hưởng BHXH (mẫu). Họ tên: Nhân Viên Mẫu Một. "
          "Loại nghỉ: nghỉ ốm. Nghỉ từ ngày 2026-10-05.")
FIELDS = [{"name": "ho_ten", "type": "string", "instruction": "Họ tên"},
          {"name": "loai_nghi", "type": "string", "instruction": "Loại nghỉ"},
          {"name": "ngay_nghi", "type": "date", "instruction": "Ngày bắt đầu nghỉ"}]
REVIEW = {"min_confidence": 0.95, "required": ["ho_ten", "loai_nghi", "ngay_nghi"]}


def _raw(**values) -> dict:
    quotes = {"ho_ten": "Họ tên: Nhân Viên Mẫu Một", "loai_nghi": "Loại nghỉ: nghỉ ốm",
              "ngay_nghi": "Nghỉ từ ngày 2026-10-05"}
    return {"data": {f["name"]: values.get(f["name"]) for f in FIELDS},
            "evidence": {f["name"]: {"source_span": (
                {"quote": values.get(f["name"] + "_quote", quotes[f["name"]])}
                if values.get(f["name"]) is not None else None)} for f in FIELDS}}


def _validate(raw: dict, review: dict | None = REVIEW) -> dict:
    return validate_extraction_result(SOURCE, raw, validate_field_config(FIELDS, limits=settings),
                                      review)


def test_every_required_field_verified_routes_automatically():
    out = _validate(_raw(ho_ten="Nhân Viên Mẫu Một", loai_nghi="nghỉ ốm", ngay_nghi="2026-10-05"))
    assert out["confidence"] == {"ho_ten": 1.0, "loai_nghi": 1.0, "ngay_nghi": 1.0}
    assert out["review"] == {**REVIEW, "below": [], "route": ROUTE_AUTO}


def test_an_empty_required_field_goes_to_a_person():
    """'Không đọc được → đánh dấu cần bổ sung' (template HR-08 TT2)."""
    out = _validate(_raw(ho_ten="Nhân Viên Mẫu Một", loai_nghi="nghỉ ốm"))
    assert out["data"]["ngay_nghi"] is None
    assert out["review"]["below"] == ["ngay_nghi"] and out["review"]["route"] == ROUTE_HUMAN


def test_an_unquoted_value_is_demoted_and_goes_to_a_person():
    """A value the document does not carry verbatim scores 0 — never shipped as read."""
    out = _validate(_raw(ho_ten="Nhân Viên Mẫu Hai", ho_ten_quote="Họ tên: Nhân Viên Mẫu Hai",
                         loai_nghi="nghỉ ốm", ngay_nghi="2026-10-05"))
    assert out["data"]["ho_ten"] is None and out["confidence"]["ho_ten"] == 0.0
    assert out["review"]["below"] == ["ho_ten"] and out["review"]["route"] == ROUTE_HUMAN


def test_an_optional_field_below_the_threshold_does_not_route():
    review = {"min_confidence": 0.95, "required": ["ho_ten"]}
    out = _validate(_raw(ho_ten="Nhân Viên Mẫu Một"), review)
    assert out["confidence"]["loai_nghi"] == 0.0
    assert out["review"]["route"] == ROUTE_AUTO


def test_a_required_name_that_is_no_field_fails_loud():
    with pytest.raises(OperationError, match="ho_ten_typo"):
        _validate(_raw(), {"min_confidence": 0.95, "required": ["ho_ten_typo"]})


def test_without_review_the_extraction_contract_is_unchanged():
    out = _validate(_raw(ho_ten="Nhân Viên Mẫu Một"), None)
    assert "review" not in out and "confidence" not in out


def test_the_definition_runs_the_one_extract_op_with_redaction_and_routes_in_a_trial():
    """Through the interpreter (trial = the op's fail-closed mock, no model): the extract
    op applies the platform redaction first and the definition's threshold routes the
    unread document to a person."""
    from services.runtime.specs.interpreter import Interpreter

    entry = next(e for e in load_pack("library-text")["skills"]
                 if e["skill_id"] == "document_ocr_fields")
    spec = bind_usage(entry, {"fields": FIELDS, "required_fields": REVIEW["required"]})
    extra = {"run_id": "t", "step_id": "t", "trial": True, "_llm_simulated": []}
    result = asyncio.run(Interpreter().run_skill_spec(spec, {"document": SOURCE}, extra=extra))
    review = result.outputs["extraction"]["review"]
    assert extra["_llm_simulated"] == ["read_fields"]
    assert review["route"] == ROUTE_HUMAN and review["below"] == REVIEW["required"]


def test_a_redaction_failure_never_reaches_the_model(monkeypatch):
    """Fail-closed PII boundary (rules §4.6): redaction error ⇒ the op stops."""
    from services.runtime.ai import job_analyzer
    from services.runtime.specs.interpreter import Interpreter

    def boom(*_a, **_k):
        raise RuntimeError("redactor down")

    monkeypatch.setattr(job_analyzer, "apply_redaction", boom)
    entry = next(e for e in load_pack("library-text")["skills"]
                 if e["skill_id"] == "document_ocr_fields")
    spec = bind_usage(entry, {"fields": FIELDS, "required_fields": ["ho_ten"]})
    with pytest.raises(Exception, match="PII"):
        asyncio.run(Interpreter().run_skill_spec(
            spec, {"document": SOURCE}, extra={"run_id": "t", "step_id": "t", "trial": True}))
