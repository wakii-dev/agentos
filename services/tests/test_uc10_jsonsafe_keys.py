"""UC10-succeed Stage-4: jsonsafe_outputs must coerce non-str dict KEYS.

Root cause (live UC10 run run_02915cbe9c0e49c0): the best-effort run_steps display
write for the reconcile/detect/report steps failed with
``TypeError: keys must be str, int, float, bool or None, not type`` — a dict reached
the JSON boundary with a ``type`` object (a numpy/pandas dtype surfaced as a key) as a
KEY. ``jsonsafe_outputs`` coerced VALUES but not KEYS, so the bad key survived and
``json.dumps`` raised → the succeeded steps were displayed as FAILED (false-red) even
though the activities (and the đối-soát result: 10108 matched, 1 lệch) succeeded.

Fix: ``jsonsafe_outputs`` now stringifies any key json.dumps can't handle (everything
except str/int/float/bool/None), JSON-faithfully, so the boundary never throws.
"""
from __future__ import annotations

import json

from services.runtime.specs.run_agent_spec_exec import jsonsafe_outputs


def test_jsonsafe_coerces_type_object_keys():
    """A dict with a ``type`` object key (the exact UC10 failure) must serialize."""
    out = jsonsafe_outputs({"dtypes": {int: "i8", str: "obj"}, "ok": "fptshop"})
    # Must round-trip through JSON without raising.
    json.dumps(out)
    assert out["ok"] == "fptshop"
    assert set(out["dtypes"].keys()) == {"<class 'int'>", "<class 'str'>"}


def test_jsonsafe_native_keys_json_normalized():
    """str keys pass through; int/bool/None keys are normalized to strings by the
    final JSON round-trip (standard json behaviour) — and crucially never raise.
    (_safe_key is still required because json's ``default=str`` covers VALUES, not
    KEYS, so a type/tuple key would still raise without it.)"""
    out = jsonsafe_outputs({"a": 1, 2: "two"})
    json.dumps(out)  # never raises
    assert out["a"] == 1
    assert out["2"] == "two"  # json maps the int key 2 → "2"


def test_jsonsafe_coerces_nested_and_tuple_keys():
    """Nested dicts + tuple/object keys (e.g. a MultiIndex) are stringified deep."""
    out = jsonsafe_outputs({"outer": {("a", "b"): 1, object: 2}})
    json.dumps(out)  # never raises
    assert "('a', 'b')" in out["outer"]


def test_jsonsafe_still_coerces_values():
    """The pre-existing value coercion is unchanged (a DataFrame → records)."""
    import pandas as pd
    df = pd.DataFrame([{"x": 1}, {"x": 2}])
    out = jsonsafe_outputs({"df": df})
    json.dumps(out)
    assert out["df"] == [{"x": 1}, {"x": 2}]
