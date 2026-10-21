"""TD-0228 — BR attribution matches the analyzer's structured ``produces`` columns exactly.

The column-grounded bridge used ``any(token in description)``: a derived column "Tiền"
was attributed to every rule whose prose merely contains "tiền" ("Tính tiền thuế").
When the analyzer states the columns an operation produces, those EXACT names decide;
the prose substring stays only as the fallback for analyses without ``produces``.
"""
from __future__ import annotations

from services.runtime.ai._op_rule_attribution import semantic_source_br
from services.runtime.ai.job_analyzer import ANALYSIS_TOOL_SCHEMA

_OP = {"kind": "derive_column", "params": {"derivations": [{"as": "Tiền", "expr": "a+b"}]}}


def _analysis(produces=None):
    detailed = {"kind": "transform", "description": "Tính tiền thuế phải nộp",
                "source_br": ["BR-1"]}
    if produces is not None:
        detailed["produces"] = produces
    return {"detailed_operations": [detailed]}


def test_structured_produces_overrides_the_prose_substring():
    assert semantic_source_br(_OP, _analysis(["Thuế"])) == []
    assert semantic_source_br(_OP, _analysis(["Tiền"])) == ["BR-1"]


def test_prose_substring_is_still_the_fallback_without_produces():
    assert semantic_source_br(_OP, _analysis()) == ["BR-1"]


def test_the_analyzer_schema_offers_produces():
    items = ANALYSIS_TOOL_SCHEMA["input_schema"]["properties"]["detailed_operations"]["items"]
    assert items["properties"]["produces"]["type"] == "array"
    assert "produces" not in items["required"]
