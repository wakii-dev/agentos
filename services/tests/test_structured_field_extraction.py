from __future__ import annotations

import subprocess
import sys

from types import SimpleNamespace

import pytest

from services.runtime.ai.extraction_contract import build_tool, validate_field_config, validate_result
from services.runtime.operations.base import OpContext, OperationError, known_kinds
from services.runtime.specs.expr_engine import ExprEngine
from services.runtime.specs.validator import validate_skill_spec


def test_document_format_import_does_not_cycle_through_extract_operation():
    code = (
        "import services.runtime.content_formats; "
        "import services.runtime.document_content; "
        "import services.runtime.operations.extract"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr


LIMITS = SimpleNamespace(
    extract_max_fields=3,
    extract_max_field_name_chars=32,
    extract_max_instruction_chars=100,
)


def _fields():
    return [
        {"name": "document_number", "type": "string", "instruction": "Số hiệu"},
        {"name": "issued_date", "type": "date", "instruction": "Ngày ban hành"},
    ]


def test_compiler_builds_closed_nullable_schema():
    fields = validate_field_config(_fields(), limits=LIMITS)
    schema = build_tool(fields)["input_schema"]
    assert schema["required"] == ["data", "evidence"]
    assert schema["properties"]["data"]["required"] == ["document_number", "issued_date"]
    assert schema["properties"]["data"]["properties"]["issued_date"]["type"] == ["string", "null"]
    assert schema["properties"]["data"]["additionalProperties"] is False
    span_schema = schema["properties"]["evidence"]["properties"]["document_number"]["properties"]["source_span"]["anyOf"][1]
    assert span_schema["required"] == ["quote"]
    assert set(span_schema["properties"]) == {"quote"}


@pytest.mark.parametrize(
    "fields",
    [
        [],
        [{"name": "", "type": "string", "instruction": ""}],
        [
            {"name": "same", "type": "string", "instruction": ""},
            {"name": "same", "type": "date", "instruction": ""},
        ],
        [{"name": "x", "type": "object", "instruction": ""}],
    ],
)
def test_invalid_field_config_fails_loud(fields):
    with pytest.raises(OperationError):
        validate_field_config(fields, limits=LIMITS)


def test_field_label_is_preserved_while_name_uses_shared_vietnamese_slug():
    fields = validate_field_config(
        [{"name": "Ngày có hiệu lực!", "type": "date", "instruction": "Ngày áp dụng"}],
        limits=LIMITS,
    )
    assert fields == [{
        "name": "ngay_co_hieu_luc",
        "label": "Ngày có hiệu lực!",
        "type": "date",
        "instruction": "Ngày áp dụng",
    }]


def test_result_validates_shape_and_type_without_phase_c_grounding():
    quote = "123/QĐ"
    result = {
        "data": {"document_number": quote, "issued_date": "2026-08-24"},
        "evidence": {
            "document_number": {"source_span": {"quote": quote}},
            "issued_date": {"source_span": {"quote": "Ngày 2026-08-24."}},
        },
    }
    assert validate_result(result, _fields()) == {
        "content_kind": "structured_data",
        **result,
    }
    result["evidence"]["document_number"]["source_span"]["quote"] = "bịa"
    assert validate_result(result, _fields())["evidence"]["document_number"]["source_span"]["quote"] == "bịa"


def test_raw_model_contract_does_not_trust_offsets():
    """Offsets are not part of the model contract. Since f41aa9b9 (#1717) a value whose
    evidence is not a bare ``{"quote"}`` is demoted to null (counted), not a failed run."""
    from services.runtime.ai.extraction_contract import EXTRACTION_DEMOTED

    before = EXTRACTION_DEMOTED.labels("missing_span")._value.get()
    result = {
        "data": {"document_number": "123/QĐ", "issued_date": None},
        "evidence": {
            "document_number": {
                "source_span": {"start": 0, "end": 6, "quote": "123/QĐ"}
            },
            "issued_date": {"source_span": None},
        },
    }
    out = validate_result(result, _fields())
    assert out["data"]["document_number"] is None
    assert out["evidence"]["document_number"] == {"source_span": None}
    assert EXTRACTION_DEMOTED.labels("missing_span")._value.get() == before + 1


@pytest.mark.parametrize("value,iso", [("05/10/2026", "2026-10-05"), ("5-10-2026", "2026-10-05"),
                                       ("ngày 5 tháng 10 năm 2026", "2026-10-05"),
                                       ("2026-10-05", "2026-10-05")])
def test_a_document_written_date_is_normalised_and_still_grounded(value, iso):
    """E2E-4b (kind, gemma-4): the model copies the document's ``05/10/2026`` into a
    ``date`` field, which failed every HR-08 run. The same date becomes ISO, and Phase C
    still grounds it against the verbatim quote."""
    from services.runtime.ai.eval.extraction_validation import validate_extraction_result

    source = "Nghi tu ngay 05/10/2026 den ngay 09/10/2026"
    fields = [{"name": "tu_ngay", "type": "date", "instruction": ""}]
    result = {"data": {"tu_ngay": value},
              "evidence": {"tu_ngay": {"source_span": {"quote": "Nghi tu ngay 05/10/2026"}}}}
    out = validate_extraction_result(source, result, fields)
    assert out["data"] == {"tu_ngay": iso}
    assert out["evidence"]["tu_ngay"]["status"] == "verified"


@pytest.mark.parametrize("value", ["05/10/2026 den 09/10/2026", "31/02/2026", "tuần sau"])
def test_a_date_that_is_not_one_calendar_date_still_fails_loud(value):
    fields = [{"name": "tu_ngay", "type": "date", "instruction": ""}]
    result = {"data": {"tu_ngay": value}, "evidence": {"tu_ngay": {"source_span": {"quote": "x"}}}}
    with pytest.raises(OperationError, match="sai kiểu"):
        validate_result(result, fields)


@pytest.mark.parametrize("value", [True, float("nan"), float("inf")])
def test_number_rejects_boolean_and_non_finite(value):
    source = "42"
    fields = [{"name": "amount", "type": "number", "instruction": ""}]
    result = {
        "data": {"amount": value},
        "evidence": {"amount": {"source_span": {"quote": "42"}}},
    }
    with pytest.raises(OperationError, match="sai kiểu"):
        validate_result(result, fields)


def test_extract_registered_with_faithful_skill_type_and_persona():
    from services.runtime.skill_types import skill_type_for_op
    from services.runtime.ai.skill_labels import resolve_persona

    assert "extract" in known_kinds()
    assert skill_type_for_op("extract") == "extractor"
    assert resolve_persona("extractor", op_kind="extract") == "An Trích Xuất"


def test_extract_must_be_terminal_in_skill_spec():
    import json
    from pathlib import Path

    spec = json.loads(
        (Path(__file__).parent / "fixtures" / "an_khoa_skill_spec.json").read_text(encoding="utf-8")
    )
    spec["skill_id"] = "extract_worker"
    spec["name"] = "An Trích Xuất"
    spec["skill_type"] = "extractor"
    spec["operations"] = [
        {"id": "extract_fields", "kind": "extract", "input_ref": "cqt_files", "params": {"fields": _fields()}},
        {"id": "after", "kind": "report", "input_ref": "extract_fields", "params": {"format": "txt"}},
    ]
    result = validate_skill_spec(spec)
    assert any(error.code == "terminal_op" for error in result.errors)


def test_intake_builder_refuses_malformed_extract_fields_before_readiness():
    from services.runtime.ai._intake_build_transforms import _build_transform_op

    op, issue = _build_transform_op(
        "extract_0",
        "extract",
        {
            "fields": [
                {
                    "name": "Ngày có hiệu lực",
                    "description": "Ngày bộ luật được áp dụng trên toàn quốc",
                }
            ]
        },
        input_refs=["legal_document"],
    )

    assert op is None
    assert issue is not None
    assert "Bước trích xuất chưa hợp lệ" in issue


def test_intake_builder_accepts_and_canonicalizes_valid_extract_fields():
    from services.runtime.ai._intake_build_transforms import _build_transform_op

    op, issue = _build_transform_op(
        "extract_0", "extract", {"fields": _fields()}, input_refs=["legal_document"]
    )

    assert issue is None
    assert op == {
        "id": "extract_0",
        "kind": "extract",
        "params": {"fields": [
            {**field, "label": field["name"]} for field in _fields()
        ]},
        "input_ref": "legal_document",
    }


def test_intake_extract_wires_structured_json_into_requested_report_worker():
    from services.runtime.ai.intake_builder import build_from_mapped
    from services.runtime.ai.intake_mapper import map_intake
    from services.runtime.ai.intake_schema import make_empty

    intake = make_empty()
    intake.update({
        "goal": "Trích thông tin văn bản luật",
        "sources": [{
            "name": "URL văn bản luật",
            "kind": "api",
            "auth": "none",
            "role": "input",
            "content_kind": "document",
            "description": "URL công khai",
        }],
        "transforms": [{
            "op": "extract",
            "params": {"fields": [{
                "name": "Ngày có hiệu lực",
                "type": "date",
                "instruction": "Ngày bắt đầu áp dụng",
            }]},
            "description": "Trích ngày có hiệu lực",
            "from_ref": "URL văn bản luật",
        }],
        "output": [{
            "name": "Kết quả trích xuất",
            "format": "xlsx",
            "description": "Thông tin đã trích",
        }],
    })
    mapped = map_intake(intake, tenant_id="fptshop").as_dict()
    result = build_from_mapped(intake, mapped, tenant_id="fptshop", name="Trích luật")

    assert result["ok"] is True, result.get("issues")
    steps = {step["id"]: step for step in result["definition"]["steps"]}
    assert "transform_0_extract" in steps
    assert "report_output" in steps
    spec = steps["transform_0_extract"]["config"]["skill_spec"]
    assert spec["outputs"] == [{
        "name": "transform_0_extract_out",
        "type": "structured_data",
    }]
    assert spec["operations"][0]["params"]["fields"] == [{
        "name": "ngay_co_hieu_luc",
        "label": "Ngày có hiệu lực",
        "type": "date",
        "instruction": "Ngày bắt đầu áp dụng",
    }]
    report_spec = steps["report_output"]["config"]["skill_spec"]
    assert report_spec["inputs"] == [{
        "name": "transform_0_extract_out", "type": "structured_data", "source": "skill",
    }]
    assert report_spec["operations"][0]["params"]["deliverables"] == [{
        "channel": "download", "format": "xlsx", "filename": "ket_qua_trich_xuat.xlsx",
    }]


@pytest.mark.asyncio
async def test_trial_handles_inline_document_without_calling_provider(monkeypatch):
    from services.runtime.operations.extract import execute

    monkeypatch.setattr(
        "services.runtime.ai.job_analyzer.apply_redaction",
        lambda text, tenant, **_: (text, {"skipped": True, "reason": "test"}, None),
    )
    ctx = OpContext(expr=ExprEngine(), extra={"trial": True, "tenant_id": "tenant-test"})
    output = await execute(
        {"fields": _fields()},
        {"content_kind": "document", "metadata": {}, "text": "Số 123/QĐ"},
        ctx,
    )
    assert output["data"] == {"document_number": None, "issued_date": None}
    # R-7: label is the display SoT; when the caller omits it, validate_field_config
    # defaults label to the field name — so the echoed fields carry label == name here.
    assert output["fields"] == [
        {"name": field["name"], "label": field.get("label", field["name"]), "type": field["type"]}
        for field in _fields()
    ]
    assert output["evidence"] == {
        "document_number": {"status": "empty", "source_span": None},
        "issued_date": {"status": "empty", "source_span": None},
    }
    assert output["validation"] == {"outcome": "pass", "unverified_fields": []}
    assert ctx.extra["_llm_simulated"] == ["extract"]


@pytest.mark.asyncio
async def test_trial_resolves_spilled_document_envelope(monkeypatch):
    from services.runtime.document_transport import make_envelope
    from services.runtime.operations.extract import execute

    class MemoryDocumentStore:
        def __init__(self):
            self.objects = {}

        def put(self, key, body):
            self.objects[key] = body
            return key

        def get(self, key):
            return self.objects[key]

    store = MemoryDocumentStore()
    envelope = make_envelope(
        "Số 123/QĐ" * 200, {"format": "text"}, inline_max_bytes=16, store=store
    )
    monkeypatch.setattr(
        "services.runtime.ai.job_analyzer.apply_redaction",
        lambda text, tenant, **_: (text, {"skipped": True, "reason": "test"}, None),
    )
    ctx = OpContext(expr=ExprEngine(), extra={"trial": True, "document_store": store})
    output = await execute({"fields": _fields()}, envelope, ctx)
    assert output["content_kind"] == "structured_data"


@pytest.mark.asyncio
async def test_preflight_rejects_before_provider(monkeypatch):
    from services.runtime.operations import extract

    monkeypatch.setattr(
        "services.runtime.ai.job_analyzer.apply_redaction",
        lambda text, tenant, **_: (text, {"skipped": True}, None),
    )
    monkeypatch.setattr(extract.settings, "extract_max_input_tokens", 1)
    ctx = OpContext(expr=ExprEngine(), extra={})
    with pytest.raises(OperationError, match="Dữ liệu quá lớn"):
        await extract.execute({"fields": _fields()}, "nội dung", ctx)
    assert ctx.extra["_extract_preflight_rejections"][0]["actual"] > 1


@pytest.mark.asyncio
@pytest.mark.parametrize("classes,strict", [(["candidate_cv"], True), ([], False)])
async def test_a_run_declaring_personal_data_is_always_redacted_strictly(
        monkeypatch, classes, strict):
    """Senior review 2026-10-25 (factory R-15): the default policy SKIPPED redaction of an
    uploaded document ("UI disclaimer"), so a CV or a birth certificate reached the model
    raw. A run that declares personal data forces the strict branch."""
    from services.runtime.ai.llm_data_class_guard import scope
    from services.runtime.operations.extract import execute

    seen: list[bool] = []

    def _redact(text, tenant, *, force_strict=False):
        seen.append(force_strict)
        return text, {"skipped": not force_strict, "reason": "test"}, None

    monkeypatch.setattr("services.runtime.ai.job_analyzer.apply_redaction", _redact)
    ctx = OpContext(expr=ExprEngine(), extra={"trial": True, "tenant_id": "tenant-test"})
    with scope("run_x", "tenant-test", "wf_x", classes):
        await execute({"fields": _fields()},
                      {"content_kind": "document", "metadata": {}, "text": "Số 123/QĐ"}, ctx)
    assert seen == [strict]
