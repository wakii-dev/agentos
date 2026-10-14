from services.runtime.ai._intake_semantic_coverage import semantic_coverage_errors
from services.runtime.ai._intake_extractor_prompt import _SYSTEM_PROMPT
from services.runtime.ai.intake_extractor import _call_llm


REQ = "Bóc tách ngày từ header và xuất đúng định dạng DD/MM/YYYY."


def _intake(transforms):
    return {"transforms": transforms}


def test_explicit_date_format_without_transform_fails_coverage():
    errors = semantic_coverage_errors(REQ, _intake([{"op": "filter", "params": {}}]))
    assert errors and "DD/MM/YYYY" in errors[0]


def test_normalize_date_satisfies_plain_date_reformat_coverage():
    intake = _intake([{
        "op": "normalize",
        "params": {"field": "Ngày", "ops": ["date"], "date_format": "dd/MM/yyyy"},
    }])
    assert semantic_coverage_errors("Chuẩn hóa cột ngày theo DD/MM/YYYY", intake) == []


def test_normalize_alone_does_not_claim_embedded_header_extraction():
    intake = _intake([{
        "op": "normalize",
        "params": {"field": "Ngày", "ops": ["date"], "date_format": "dd/MM/yyyy"},
    }])
    assert semantic_coverage_errors(REQ, intake)


def test_regex_extract_derive_satisfies_embedded_date_coverage():
    intake = _intake([{
        "op": "derive",
        "params": {"field": "Ngày", "expr": r"regex_extract(Ngày, '\d{1,2}/\d{1,2}/\d{4}')"},
    }])
    assert semantic_coverage_errors(REQ, intake) == []


def test_unrelated_requirement_does_not_invent_date_step():
    assert semantic_coverage_errors("Đổi Ca 1 thành BO_0815", _intake([])) == []


def test_prompt_taxonomy_and_date_overwrite_teaching_match_capabilities():
    assert "normalize" in _SYSTEM_PROMPT and "unpivot" in _SYSTEM_PROMPT
    assert "DATE NORMALIZATION / EXTRACTION" in _SYSTEM_PROMPT
    assert "overwrite the source column" in _SYSTEM_PROMPT


def test_llm_retries_with_semantic_coverage_feedback():
    def candidate(transforms):
        return {
            "goal": "Chuẩn hóa ngày",
            "sources": [], "sessions": [], "transforms": transforms, "output": [],
            "schedule": {"mode": "manual"},
        }

    class Response:
        def __init__(self, tool_input):
            self.tool_input = tool_input

    class Stub:
        def __init__(self):
            self.prompts = []

        def complete_with_tool(self, **kwargs):
            self.prompts.append(kwargs["user_prompt"])
            if len(self.prompts) == 1:
                return Response(candidate([]))
            return Response(candidate([{
                "op": "normalize", "description": "Chuẩn hóa ngày",
                "params": {"field": "Ngày", "ops": ["date"], "date_format": "dd/MM/yyyy"},
            }]))

    stub = Stub()
    result = _call_llm(stub, "system", REQ, "tenant")
    assert len(stub.prompts) == 2
    assert "first extraction was incomplete" in stub.prompts[1]
    assert result["transforms"][0]["op"] == "normalize"
