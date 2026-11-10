"""ams-w1 T-4a (R-7): a blank required handoff input is MISSING — refused, non-retryable."""
from __future__ import annotations

import pytest

from services.runtime.triggers.targets import SpawnRefused, application_error, check_declared_inputs

DEF = {"inputs": [{"name": "username", "type": "string", "required": True},
                  {"name": "note", "type": "string"}]}


@pytest.mark.parametrize("blank", ["", "   ", "\t\n", None])
def test_blank_required_string_is_refused_naming_the_input(blank):
    with pytest.raises(SpawnRefused) as err:
        check_declared_inputs(DEF, {"username": blank})
    assert "username" in str(err.value) and err.value.code == "HandoffInputInvalid"
    app = application_error(err.value)
    assert app.non_retryable and app.type == "HandoffInputInvalid"


def test_missing_required_is_refused():
    with pytest.raises(SpawnRefused):
        check_declared_inputs(DEF, {})


def test_blank_optional_and_real_value_pass():
    check_declared_inputs(DEF, {"username": "nv.a", "note": ""})
