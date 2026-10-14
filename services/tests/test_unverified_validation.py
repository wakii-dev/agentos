from services.runtime.unverified_validation import value_matches_type


def test_generic_json_field_type_validation():
    assert value_matches_type("x", "string")
    assert value_matches_type(2, "integer")
    assert not value_matches_type(True, "integer")
    assert value_matches_type(2.5, "number")
    assert not value_matches_type(float("nan"), "number")
    assert value_matches_type("2026-09-11", "date")
    assert not value_matches_type("11/09/2026", "date")
    assert not value_matches_type("x", "unknown")
