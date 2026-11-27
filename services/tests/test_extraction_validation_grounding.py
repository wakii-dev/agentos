from __future__ import annotations

import pytest

from services.runtime.ai.eval.extraction_validation import validate_extraction_result
from services.runtime.ai.eval.grounding import verify_span


def _span(source: str, quote: str) -> dict[str, object]:
    assert quote in source
    return {"quote": quote}


@pytest.mark.parametrize(
    ("quote", "value"),
    [
        ("1.500.000", 1_500_000),
        ("12,5", 12.5),
        ("-200", -200),
        ("1.234,56", 1234.56),
        ("1,234.56", 1234.56),
        ("12,5%", 12.5),
        ("1 500 000 đồng", 1_500_000),
        ("+1.500.000 VND", 1_500_000),
        ("1.234", 1.234),
        ("1.234", 1234),
    ],
)
def test_number_grounding_supports_locked_generic_formats(quote, value):
    assert verify_span(quote, value, _span(quote, quote), "number")["status"] == "verified"


@pytest.mark.parametrize("quote", ["true", "YES", " có ", "Đúng"])
def test_boolean_true_accepts_only_generic_closed_literals(quote):
    assert verify_span(quote, True, _span(quote, quote), "boolean")["status"] == "verified"


@pytest.mark.parametrize("quote", ["false", "NO", " không ", "Sai"])
def test_boolean_false_accepts_only_generic_closed_literals(quote):
    assert verify_span(quote, False, _span(quote, quote), "boolean")["status"] == "verified"


def test_boolean_does_not_infer_domain_semantics():
    quote = "Hồ sơ đã được Giám đốc phê duyệt"
    assert verify_span(quote, True, _span(quote, quote), "boolean")["status"] == "unverified"


@pytest.mark.parametrize(
    "quote",
    ["12/3/2024", "12-03-2024", "ngày 12 tháng 3 năm 2024", "2024-03-12"],
)
def test_date_grounding_accepts_locked_formats(quote):
    assert verify_span(quote, "2024-03-12", _span(quote, quote), "date")["status"] == "verified"


@pytest.mark.parametrize("quote", ["31/02/2024", "Từ 12/03/2024 đến 13/03/2024"])
def test_date_grounding_rejects_invalid_or_ambiguous_quote(quote):
    assert verify_span(quote, "2024-03-12", _span(quote, quote), "date")["status"] == "unverified"


def test_string_relation_only_normalizes_whitespace():
    source = "Cơ quan ban hành là Bộ   Tài\nchính hôm nay."
    quote = "Cơ quan ban hành là Bộ Tài chính hôm nay."
    assert verify_span(source, "Bộ Tài chính", {"quote": quote}, "string")["status"] == "verified"
    assert verify_span(source, "bộ tài chính", {"quote": quote}, "string")["status"] == "verified"
    assert verify_span(source, "Bo Tai chinh", {"quote": quote}, "string")["status"] == "unverified"


def test_string_relation_uses_unicode_casefold_without_fuzzy_matching():
    quote = "Nghị quyết dự kiến có hiệu lực trong quý III/2026."
    assert verify_span(quote, "Quý III/2026", {"quote": quote}, "string")["status"] == "verified"
    assert verify_span(quote, "Quý IV/2026", {"quote": quote}, "string")["status"] == "unverified"


def test_quote_must_exist_but_does_not_need_model_offsets():
    source = "Tổng giá trị là 1.500.000 đồng."
    span = {"quote": "Tổng giá trị là 1.500.000 đồng."}
    assert verify_span(source, 1_500_000, span, "number")["status"] == "verified"
    assert verify_span(source, 1_500_000, {"quote": "Giá trị là 1.500.000 đồng."}, "number")["status"] == "unverified"


def test_verified_quote_can_publish_nullable_offset_after_whitespace_normalization():
    from services.runtime.operations.extract import _restore_and_derive_provenance

    source = "Cơ quan: Bộ   Tài chính"
    validated = {
        "evidence": {
            "authority": {
                "status": "verified",
                "source_span": {"quote": "Cơ quan: Bộ Tài chính"},
            }
        }
    }
    published = _restore_and_derive_provenance(
        validated, redactor=None, token_map=None, source_text=source
    )
    assert published["evidence"]["authority"]["source_span"] == {
        "quote": "Cơ quan: Bộ Tài chính",
        "start": None,
        "end": None,
    }


def test_boolean_context_rejects_multiple_literals():
    quote = "Giá trị cũ là có nhưng giá trị mới là không."
    assert verify_span(quote, True, {"quote": quote}, "boolean")["status"] == "unverified"


def test_field_states_demote_fabrication_without_hiding_it():
    source = "Số 123/QĐ"
    fields = [
        {"name": "number", "type": "string", "instruction": ""},
        {"name": "date", "type": "date", "instruction": ""},
        {"name": "authority", "type": "string", "instruction": ""},
    ]
    raw = {
        "data": {"number": "123/QĐ", "date": None, "authority": "Bộ Tài chính"},
        "evidence": {
            "number": {"source_span": _span(source, "123/QĐ")},
            "date": {"source_span": None},
            "authority": {"source_span": {"quote": "Bộ"}},
        },
    }

    output = validate_extraction_result(source, raw, fields)

    assert output["content_kind"] == "structured_data"
    assert output["data"] == {"number": "123/QĐ", "date": None, "authority": None}
    assert output["evidence"]["number"]["status"] == "verified"
    assert output["evidence"]["date"]["status"] == "empty"
    assert output["evidence"]["authority"] == {
        "status": "unverified",
        "source_span": None,
        "offered_value": "Bộ Tài chính",
        "offered_quote": "Bộ",
        "reason": "quote không tồn tại trong tài liệu nguồn",
    }
    assert output["validation"] == {
        "outcome": "partial",
        "unverified_fields": ["authority"],
    }
    # TD-0193: ``label`` is optional in params_extract — a label-less field displays
    # under its canonical name instead of crashing the verifier with KeyError.
    assert output["fields"] == [
        {"name": "number", "label": "number", "type": "string"},
        {"name": "date", "label": "date", "type": "date"},
        {"name": "authority", "label": "authority", "type": "string"},
    ]


@pytest.mark.parametrize(
    "raw",
    [
        {"data": {"x": "a"}, "evidence": {"x": {"source_span": None}}},
        {"data": {"x": None}, "evidence": {"x": {"source_span": {"quote": "a"}}}},
    ],
)
def test_null_span_invariant_remains_structural(raw):
    """#1717 (f41aa9b9) replaced the raise with per-field demotion: a value without a quote
    and a null value carrying a leftover span both degrade the FIELD, never the run. The
    invariant is still structural: nothing absent from the source is ever published."""
    fields = [{"name": "x", "type": "string", "instruction": ""}]
    out = validate_extraction_result("b", raw, fields)  # "a" is not in the source
    assert out["data"]["x"] is None
    assert out["evidence"]["x"]["source_span"] is None
    assert out["evidence"]["x"]["status"] != "verified"


@pytest.mark.asyncio
async def test_extract_grounds_redacted_coordinates_before_restoring(monkeypatch):
    from services.runtime.ai.llm_service import LLMResponse, LLMService
    from services.runtime.ai.redactor import TokenMap
    from services.runtime.operations.extract import execute
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    original = "Người ký: Nguyễn Văn An"
    token_map = TokenMap(tenant_id="tenant-test")
    token = token_map.get_or_create("NAME", "Nguyễn Văn An")
    redacted = f"Người ký: {token}"
    tool_input = {
        "data": {"signer": token},
        "evidence": {"signer": {"source_span": {"quote": f"Người ký: {token}"}}},
    }
    monkeypatch.setattr(
        "services.runtime.ai.job_analyzer.apply_redaction",
        lambda text, tenant, **_: (redacted, {"skipped": False, "reason": "test"}, token_map),
    )
    monkeypatch.setattr(
        LLMService,
        "complete_with_tool",
        lambda self, **kwargs: LLMResponse(text="", model="test", tool_input=tool_input),
    )

    output = await execute(
        {"fields": [{"name": "signer", "type": "string", "instruction": ""}]},
        original,
        OpContext(expr=ExprEngine(), extra={"tenant_id": "tenant-test"}),
    )

    assert output["data"]["signer"] == "Nguyễn Văn An"
    assert output["evidence"]["signer"]["status"] == "verified"
    assert output["evidence"]["signer"]["source_span"] == {
        "start": 0,
        "end": len(original),
        "quote": original,
    }
    assert output["validation"] == {"outcome": "pass", "unverified_fields": []}


@pytest.mark.parametrize(
    ("quote", "value", "field_type"),
    [
        # A number that appears ONLY as a sub-string of a larger number token must NOT
        # ground — the parser tokenises whole numbers, it does not match digit substrings.
        ("Số tiền 1.234.567 đồng", 234, "integer"),
        ("Mã 12345", 1234, "integer"),
        # Space-grouped thousands: "100 200" is the single token 100200, so neither part
        # grounds on its own (only the grouped reading does).
        ("Tổng 100 200", 100, "integer"),
        # Percent points: "12,5%" reads as 12.5, never as 125.
        ("Tỷ lệ 12,5%", 125, "number"),
        # An integer field rejects a decimal-only reading of an ambiguous token.
        ("Giá 12.500 nghìn", 12.5, "integer"),
        # Sign matters: an unsigned quote token cannot ground a negative value.
        ("Chênh lệch 5 phần trăm", -5, "integer"),
        # A value absent from the quote entirely is a fabrication → never grounds.
        ("Doanh thu 100 và chi phí 200", 777, "number"),
    ],
)
def test_number_grounding_rejects_hallucinated_or_wrong_reading(quote, value, field_type):
    """Anti-hallucination floor (R-3): a numeric value grounds ONLY when it equals a
    same-type number token actually present in the quote under a plausible locale reading —
    not a digit substring, not a different-reading of the same token, not a sign flip, and
    never a value absent from the text. Locks the reworked number parser (Changelog Pass-3)
    so a future refactor cannot silently let a wrong number pass."""
    assert verify_span(quote, value, {"quote": quote}, field_type)["status"] == "unverified"


@pytest.mark.parametrize(
    ("quote", "value", "field_type"),
    [
        ("Tổng 100 200 đồng", 100200, "integer"),  # space-grouped reading grounds
        ("Điều 05 khoản 2", 5, "integer"),          # leading zero grounds as its value
    ],
)
def test_number_grounding_accepts_present_token_readings(quote, value, field_type):
    """Positive twin of the anti-hallucination test: the genuine reading of a present token
    still grounds, so the negative guard above is not merely rejecting everything."""
    assert verify_span(quote, value, {"quote": quote}, field_type)["status"] == "verified"


def test_a_quote_given_as_a_bare_string_is_the_same_evidence():
    """E2E-3 on kind: the self-hosted tier answered ``"source_span": "Mã đơn: DH-1"`` (not
    ``{"quote": …}``) on every W1-01 run, which failed structurally. Same evidence ⇒
    normalised, and the quote is STILL grounded verbatim (a non-verbatim string fails)."""
    fields = [{"name": "code", "type": "string", "instruction": ""}]
    doc = "Ticket mẫu. Mã đơn: DH-1."
    out = validate_extraction_result(
        doc, {"data": {"code": "DH-1"}, "evidence": {"code": {"source_span": "Mã đơn: DH-1"}}},
        fields)
    assert out["data"]["code"] == "DH-1"
    invented = validate_extraction_result(
        doc, {"data": {"code": "DH-9"}, "evidence": {"code": {"source_span": "Mã đơn: DH-9"}}},
        fields)
    assert invented["data"]["code"] is None  # not in the document ⇒ demoted, never trusted
    # A blank quote is no evidence. Since #1717 (f41aa9b9) that demotes the field instead of
    # raising, and R-6 (ams-w1) may re-ground the value from the SOURCE (never the model):
    # a value present verbatim keeps a source-derived span, an absent one stays null.
    blank = validate_extraction_result(
        doc, {"data": {"code": "DH-1"}, "evidence": {"code": {"source_span": "  "}}}, fields)
    assert blank["data"]["code"] == "DH-1"
    assert blank["evidence"]["code"]["status"] == "verified"
    assert blank["evidence"]["code"]["source_span"]["quote"] in doc
    blank_invented = validate_extraction_result(
        doc, {"data": {"code": "DH-9"}, "evidence": {"code": {"source_span": "  "}}}, fields)
    assert blank_invented["data"]["code"] is None
    assert blank_invented["evidence"]["code"]["source_span"] is None
