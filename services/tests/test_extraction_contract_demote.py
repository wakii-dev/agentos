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
