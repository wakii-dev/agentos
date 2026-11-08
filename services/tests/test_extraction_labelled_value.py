"""Spec ams-w1-auto-access-monitor R-6: a short labelled value that sits verbatim in the
source (``User: 39668``) is grounded from the SOURCE when the model gave no/invalid quote;
a value absent from the source is still demoted."""
import pytest

from services.runtime.ai.eval.extraction_validation import validate_extraction_result
from services.runtime.ai.eval.grounding import ground_value_in_source
from services.runtime.ai.extraction_contract import validate_raw_result

SOURCE = "Kính gửi anh chị,\nCho user: 42113\nUser: 39668\nNội dung: cấp quyền BO\n"
FIELDS = [{"name": "target_user", "type": "string", "label": "User", "instruction": ""}]
NUM_FIELDS = [{"name": "target_user", "type": "integer", "label": "User", "instruction": ""}]


def _raw(value, span):
    return {"data": {"target_user": value}, "evidence": {"target_user": {"source_span": span}}}


@pytest.mark.parametrize("value", ["39668", "42113"])
@pytest.mark.parametrize("span", [None, "", {"quote": "bịa ra"}])
def test_labelled_string_value_is_grounded_from_source(value, span):
    out = validate_extraction_result(SOURCE, _raw(value, span), FIELDS)
    assert out["data"]["target_user"] == value
    assert out["evidence"]["target_user"]["status"] == "verified"
    assert value in out["evidence"]["target_user"]["source_span"]["quote"]
    assert out["evidence"]["target_user"]["source_span"]["quote"] in SOURCE


def test_labelled_integer_value_is_grounded_from_source():
    out = validate_extraction_result(SOURCE, _raw(42113, None), NUM_FIELDS)
    assert out["data"]["target_user"] == 42113
    assert out["evidence"]["target_user"]["source_span"] == {"quote": "Cho user: 42113"}


@pytest.mark.parametrize("value", ["77777", "4211", "3966"])
def test_value_not_in_source_as_whole_token_is_still_demoted(value):
    out = validate_extraction_result(SOURCE, _raw(value, None), FIELDS)
    assert out["data"]["target_user"] is None
    assert out["evidence"]["target_user"]["status"] == "empty"


def test_invalid_quote_for_absent_value_stays_unverified():
    out = validate_extraction_result(SOURCE, _raw("77777", {"quote": "User: 77777"}), FIELDS)
    assert out["data"]["target_user"] is None
    assert out["evidence"]["target_user"]["status"] == "unverified"


def test_without_source_text_contract_still_demotes():
    out = validate_raw_result(_raw("39668", None), FIELDS)
    assert out["data"]["target_user"] is None


def test_helper_skips_booleans_and_dates():
    assert ground_value_in_source("Có: true", True, "boolean") is None
    assert ground_value_in_source("Ngày 2026-11-05", "2026-11-05", "date") is None
