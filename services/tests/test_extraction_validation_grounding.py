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


# ── ocr-core-quality R-6: `datetime`, one instant whose parts may sit on two lines ──

from types import SimpleNamespace  # noqa: E402

from services.runtime.ai.extraction_contract import build_tool, validate_field_config  # noqa: E402
from services.runtime.ai.eval.grounding import (  # noqa: E402
    cross_check_span,
    datetime_iso,
    document_datetime,
    ground_value_in_source,
)

_LIMITS = SimpleNamespace(extract_max_fields=10, extract_max_field_name_chars=64,
                          extract_max_instruction_chars=200)
#: synthetic bank-transfer screen OCR: the time and the date on two lines
_SCREEN = "Chuyển tiền thành công\n14:35\n\n05/10/2026\nSố tiền 184.000 đ"
_PAID_AT = validate_field_config([{"name": "paid_at", "type": "datetime", "instruction": ""}],
                                 limits=_LIMITS)


@pytest.mark.parametrize("text, iso, seconds", [
    ("14:35 05/10/2026", "2026-10-05T14:35", False),
    ("05/10/2026 14:35:20", "2026-10-05T14:35:20", True),
    ("2026-10-05T14:35", "2026-10-05T14:35", False),
    ("14h35 ngày 5 tháng 10 năm 2026", "2026-10-05T14:35", False),
    ("02:35 PM 05-10-2026", "2026-10-05T14:35", False),
])
def test_document_datetime_reads_one_date_and_one_time(text, iso, seconds):
    instant, has_seconds = document_datetime(text)
    assert instant.isoformat(timespec="seconds" if seconds else "minutes") == iso
    assert has_seconds is seconds


@pytest.mark.parametrize("text", ["14:35", "05/10/2026", "14:35 15:00 05/10/2026",
                                  "2026-10-05T14:35+07:00", "25:10 05/10/2026"])
def test_document_datetime_refuses_anything_but_one_local_instant(text):
    assert document_datetime(text) is None


def _paid_at(value, quote=None, source=_SCREEN, image=False):
    result = {"data": {"paid_at": value},
              "evidence": {"paid_at": {"source_span": {"quote": quote} if quote else None}}}
    if image:
        return validate_extraction_result(source, result, _PAID_AT, cross_text=source,
                                          image_input=True)
    return validate_extraction_result(source, result, _PAID_AT)


@pytest.mark.parametrize("image", [False, True])
def test_a_datetime_composed_from_two_lines_is_verified(image):
    """The model writes ``<time> <date>`` from two OCR lines; the verbatim string is not
    in the source, the typed instant is."""
    quoted = _paid_at("14:35 05/10/2026", quote="14:35 05/10/2026", image=image)
    assert quoted["data"] == {"paid_at": "2026-10-05T14:35"}
    assert quoted["evidence"]["paid_at"]["status"] == "verified"
    # no quote at all: the two lines are found in the source by their typed parts
    bare = _paid_at("14:35 05/10/2026", image=image)
    ev = bare["evidence"]["paid_at"]
    assert bare["data"] == {"paid_at": "2026-10-05T14:35"}
    assert ev["status"] == "verified" and ev["source_span"] == {"quote": "14:35\n05/10/2026"}


@pytest.mark.parametrize("value", ["14:36 05/10/2026", "14:35 06/10/2026", "14:35:20 05/10/2026"])
def test_a_wrong_time_or_date_is_unverified(value):
    out = _paid_at(value, quote=value)
    assert out["data"] == {"paid_at": None}
    assert out["evidence"]["paid_at"]["status"] == "unverified"


def test_parts_far_apart_or_ambiguous_do_not_verify():
    far = "14:35\nNgười nhận\nNgân hàng\n05/10/2026"
    assert ground_value_in_source(far, "2026-10-05T14:35", "datetime") is None
    two_dates = "14:35 05/10/2026 06/10/2026"
    assert ground_value_in_source(two_dates, "2026-10-05T14:35", "datetime") is None
    assert cross_check_span(_SCREEN, "2026-10-05T14:35", "datetime") == {
        "quote": "14:35\n05/10/2026"}


@pytest.mark.parametrize("value", ["05/10/2026", "14:35 15:00", "ngày mai"])
def test_a_value_that_is_not_one_datetime_is_held_not_a_failed_run(value):
    """A date alone (no time of day), two times or prose: kept as written, held."""
    out = _paid_at(value, quote=value)
    ev = out["evidence"]["paid_at"]
    assert out["data"] == {"paid_at": None}
    assert (ev["status"], ev["offered_value"]) == ("unverified", value)


# ── ocr-core-quality T-13: a `datetime` may carry a time of day alone ──

#: synthetic bank screen: the time with a leading zero, the date in a form not read
_BANK = "Chuyển khoản thành công\n09:05 - 08 thg 9, 2026\nSố tiền 184.000 đ"


@pytest.mark.parametrize("text, iso", [
    ("14:35 05/10/2026", "2026-10-05T14:35"), ("2026-10-05T14:35:20", "2026-10-05T14:35:20"),
    ("9:05", "09:05"), ("09:05:20", "09:05:20"), ("02:35 PM", "14:35"), ("lúc 14h35", "14:35"),
    ("05/10/2026", None), ("9:05 10:00", None), ("9:05 05/10/2026 06/10/2026", None),
    ("9:05 13/13/2026", None), ("09:05+07:00", None), ("", None), (None, None),
])
def test_datetime_iso_is_date_and_time_or_time_alone(text, iso):
    assert datetime_iso(text) == iso


@pytest.mark.parametrize("image", [False, True])
@pytest.mark.parametrize("value", ["9:05", "09:05", "09:05 08 thg 9, 2026", "9:05 SA"])
@pytest.mark.parametrize("quoted", [True, False])
def test_a_time_alone_is_verified_when_the_time_is_in_the_source(image, value, quoted):
    """The model writes the time without its leading zero, or with a date the platform
    does not read: the value is the time of day, verified by the time in the source —
    with the model's quote, or without one on the source line that holds it."""
    out = _paid_at(value, quote=value if quoted else None, source=_BANK, image=image)
    assert out["data"] == {"paid_at": "09:05"}
    ev = out["evidence"]["paid_at"]
    assert ev["status"] == "verified"
    if not quoted:
        assert ev["source_span"] == {"quote": "09:05 - 08 thg 9, 2026"}


@pytest.mark.parametrize("value", ["9:06", "09:05:20", "21:05"])
def test_a_wrong_time_alone_is_unverified(value):
    out = _paid_at(value, quote=value, source=_BANK)
    assert out["data"] == {"paid_at": None}
    assert out["evidence"]["paid_at"]["status"] == "unverified"


def test_a_time_alone_is_grounded_on_its_line_and_a_date_still_needs_its_date():
    assert ground_value_in_source(_BANK, "09:05", "datetime") == {
        "quote": "09:05 - 08 thg 9, 2026"}
    assert ground_value_in_source("Số tiền 905.000 đ", "09:05", "datetime") is None
    # a value WITH a date is never verified by the time alone
    assert ground_value_in_source(_BANK, "2026-09-08T09:05", "datetime") is None


def test_datetime_is_a_plain_string_in_the_tool_and_date_is_unchanged():
    schema = build_tool(_PAID_AT)["input_schema"]["properties"]["data"]["properties"]["paid_at"]
    assert schema["type"] == ["string", "null"] and "format" not in schema
    date_field = validate_field_config([{"name": "d", "type": "date", "instruction": ""}],
                                       limits=_LIMITS)
    # `date` still compares one date and is never recovered from the source by itself
    out = validate_extraction_result(_SCREEN, {"data": {"d": "05/10/2026"},
                                               "evidence": {"d": {"source_span": None}}},
                                     date_field)
    assert out["data"] == {"d": None}
    assert ground_value_in_source(_SCREEN, "2026-10-05", "date") is None


def test_datetime_recovery_runs_verify_span_only_on_lines_that_hold_the_instant(monkeypatch):
    """Red if the typed check stops short-circuiting: ``verify_span`` re-normalises the
    WHOLE source per candidate quote, so a long text would cost O(lines × length)."""
    from services.runtime.ai.eval import grounding

    calls = []
    real = grounding.verify_span

    def _count(*args, **kwargs):
        calls.append(args[2])
        return real(*args, **kwargs)

    monkeypatch.setattr(grounding, "verify_span", _count)
    source = "\n".join([f"Dòng {i} không có giờ" for i in range(300)]
                       + ["Thời gian 14:35 05/10/2026"])
    span = ground_value_in_source(source, "2026-10-05T14:35", "datetime")
    assert span == {"quote": "Thời gian 14:35 05/10/2026"}
    assert len(calls) == 1
