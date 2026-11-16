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
        validate_raw_result({"data": {}}, FIELDS)
    with pytest.raises(OperationError):
        validate_raw_result({"data": {}, "evidence": {}, "x": 1}, FIELDS)


@pytest.mark.parametrize("bad", [None, [], "x"])
def test_data_or_evidence_not_a_dict_still_fails_loud(bad):
    """#2137: only the envelope shape fails loud; missing/extra keys degrade."""
    good = _result("X1", "X1")
    with pytest.raises(OperationError):
        validate_raw_result({"data": bad, "evidence": good["evidence"]}, FIELDS)
    with pytest.raises(OperationError):
        validate_raw_result({"data": good["data"], "evidence": bad}, FIELDS)


def test_missing_field_in_data_and_evidence_is_demoted_not_the_run():
    """#2137 (was: raised for a missing configured field): the field reads as null."""
    result = _result("X1", "X1")
    del result["data"]["shop_code"], result["evidence"]["shop_code"]
    out = validate_raw_result(result, FIELDS)
    assert out["data"] == {"order_code": "X1", "shop_code": None}
    assert out["evidence"]["shop_code"] == {"source_span": None}
    assert out["evidence"]["order_code"] == {"source_span": {"quote": "X1"}}


def test_empty_data_and_evidence_degrade_every_field_to_null():
    out = validate_raw_result({"data": {}, "evidence": {}}, FIELDS)
    assert out["data"] == {"order_code": None, "shop_code": None}
    assert out["evidence"] == {n: {"source_span": None} for n in ("order_code", "shop_code")}


def test_missing_only_in_evidence_goes_through_existing_grounding():
    result = _result("X1", "X1")
    del result["evidence"]["shop_code"]
    out = validate_raw_result(result, FIELDS)  # no source text: unproved -> demoted (#1717)
    assert out["data"] == {"order_code": "X1", "shop_code": None}
    assert out["evidence"]["shop_code"] == {"source_span": None}
    out = validate_raw_result(_without_evidence("shop_code"), FIELDS, source_text="Shop S1 / X1")
    assert out["data"]["shop_code"] == "S1"  # value found verbatim in the source: recovered
    assert _has_quote_span(out["evidence"]["shop_code"])


def _without_evidence(name):
    result = _result("X1", "X1")
    del result["evidence"][name]
    return result


def _has_quote_span(ev):
    return isinstance(ev["source_span"], dict) and bool(ev["source_span"].get("quote"))


def test_extra_keys_are_dropped_not_raised():
    """#2137 (was: raised for an unknown key)."""
    result = _result("X1", "X1")
    result["data"]["invented"] = "zzz"
    result["evidence"]["other"] = {"source_span": {"quote": "zzz"}}
    out = validate_raw_result(result, FIELDS)
    assert set(out["data"]) == {"order_code", "shop_code"}
    assert set(out["evidence"]) == {"order_code", "shop_code"}
    assert out["data"] == {"order_code": "X1", "shop_code": "S1"}


def test_missing_and_extra_are_metered():
    from services.runtime.ai.extraction_contract import EXTRACTION_DEMOTED, EXTRACTION_SPAN_RECOVERED

    def count(counter, label):
        return counter.labels(label)._value.get()

    missing0 = count(EXTRACTION_DEMOTED, "missing_field")
    extra0 = count(EXTRACTION_SPAN_RECOVERED, "extra_field")
    result = _result("X1", "X1")
    del result["data"]["shop_code"]
    result["data"]["invented"] = 1
    validate_raw_result(result, FIELDS)
    assert count(EXTRACTION_DEMOTED, "missing_field") == missing0 + 1
    assert count(EXTRACTION_SPAN_RECOVERED, "extra_field") == extra0 + 1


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
