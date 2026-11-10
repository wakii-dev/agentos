"""#1717: a value without evidence is demoted to null, it never stops the run."""
import pytest

from services.runtime.ai.extraction_contract import validate_raw_result
from services.runtime.operations.base import OperationError

FIELDS = [{"name": "order_code", "type": "string"}, {"name": "shop_code", "type": "string"}]


def _result(order, order_span, shop="S1", shop_span="S1"):
    return {"data": {"order_code": order, "shop_code": shop},
            "evidence": {"order_code": {"source_span": order_span},
                         "shop_code": {"source_span": shop_span}}}


@pytest.mark.parametrize("span", [None, "", {"quote": " "}, {"other": "x"}])
def test_value_without_evidence_is_demoted(span):
    out = validate_raw_result(_result("X1", span), FIELDS)
    assert out["data"] == {"order_code": None, "shop_code": "S1"}
    assert out["evidence"]["order_code"] == {"source_span": None}


def test_null_value_drops_a_leftover_span():
    out = validate_raw_result(_result(None, "stray"), FIELDS)
    assert out["data"]["order_code"] is None
    assert out["evidence"]["order_code"] == {"source_span": None}


def test_wrong_structure_still_fails_loud():
    with pytest.raises(OperationError):
        validate_raw_result({"data": {}, "evidence": {}}, FIELDS)


@pytest.mark.parametrize("bad_ev", [None, {}, {"quote": "x"}, ["S1"]])
def test_bad_evidence_shape_of_one_field_demotes_it_not_the_run(bad_ev):
    """#1993: the self-hosted tier randomly answers a per-field evidence of the wrong
    shape (W1-01 s08b_confirm_extract, field evidence_image) — the run must go on."""
    result = _result("X1", "X1")
    result["evidence"]["shop_code"] = bad_ev
    out = validate_raw_result(result, FIELDS)
    assert out["data"]["order_code"] == "X1"
    assert set(out["evidence"]["shop_code"]) == {"source_span"}
    assert out["data"]["shop_code"] is None  # "S1" has no proof in any of these shapes


@pytest.mark.parametrize("ev", ["S1", {"source_span": {"quote": "S1"}, "extra": 1}])
def test_salvageable_evidence_keeps_its_quote(ev):
    """A bare quote, or ``source_span`` beside stray keys, is still a proof (Phase C grounds it)."""
    result = _result("X1", "X1")
    result["evidence"]["shop_code"] = ev
    out = validate_raw_result(result, FIELDS)
    assert out["data"]["shop_code"] == "S1"
    assert out["evidence"]["shop_code"] == {"source_span": {"quote": "S1"}}


def test_null_value_with_null_evidence_passes():
    result = _result("X1", "X1", shop=None)
    result["evidence"]["shop_code"] = None
    out = validate_raw_result(result, FIELDS)
    assert out["data"]["shop_code"] is None and out["evidence"]["shop_code"] == {"source_span": None}
