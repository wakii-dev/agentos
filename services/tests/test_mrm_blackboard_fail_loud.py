"""MR-M — P3-3: blackboard fail-loud on a missing REQUIRED ${ref}.

Conservative scope (do NOT break existing teams):
  * Namespaced ``${step_id.key}`` does NOT collide with another step's same-named
    key (each step's result is stored under ``vars_[step_id]``).
  * The flat ``${key}`` form is STILL honored (backward compat — the body
    setdefault-flattens each step's keys into vars_).
  * A FULL-MATCH required ``${ref}`` → None RAISES UnresolvedReferenceError; an
    OPTIONAL ``${ref?}`` or a ``${ref || 'fallback'}`` does NOT raise; an EMBEDDED
    ``${missing}`` inside a larger string keeps the legacy ``''`` (no raise).
  * Both engines (Temporal body ``workflow._resolve`` and dev
    ``executor._resolve_value``) fail IDENTICALLY (shared UnresolvedReferenceError).
  * fail_loud=False (the pre-patch / legacy path) returns None/'' verbatim.
"""
from __future__ import annotations

import pytest

from services.runtime.refs import UnresolvedReferenceError
from services.runtime.workflow import _resolve as wf_resolve
from services.runtime.executor import _resolve_value as ex_resolve


# Parametrize over BOTH engine resolvers so parity is asserted in one place.
@pytest.fixture(params=[wf_resolve, ex_resolve], ids=["temporal_body", "dev_executor"])
def resolve(request):
    return request.param


# ── Namespacing: no cross-step collision ──────────────────────────────────────

def test_namespaced_ref_no_collision(resolve):
    """``${a.x}`` resolves step a's x even when step b ALSO has an x."""
    vars_ = {"a": {"x": "from_a"}, "b": {"x": "from_b"}}
    assert resolve("${a.x}", vars_, fail_loud=True) == "from_a"
    assert resolve("${b.x}", vars_, fail_loud=True) == "from_b"


def test_flat_namespace_still_honored(resolve):
    """The flat ``${key}`` form is preserved (backward compat with existing teams)."""
    vars_ = {"total": 7, "a": {"x": 1}}
    assert resolve("${total}", vars_, fail_loud=True) == 7


# ── Fail-loud on a required missing ref ────────────────────────────────────────

def test_required_missing_full_match_raises(resolve):
    vars_ = {"present": 1}
    with pytest.raises(UnresolvedReferenceError) as ei:
        resolve("${missing}", vars_, fail_loud=True)
    assert ei.value.ref == "missing"


def test_required_missing_nested_full_match_raises(resolve):
    vars_ = {"a": {"x": 1}}
    with pytest.raises(UnresolvedReferenceError):
        resolve("${a.y}", vars_, fail_loud=True)


# ── Exemptions: optional + fallback don't raise ───────────────────────────────

def test_optional_ref_does_not_raise(resolve):
    vars_ = {}
    assert resolve("${missing?}", vars_, fail_loud=True) is None


def test_fallback_literal_does_not_raise(resolve):
    vars_ = {}
    assert resolve("${missing || 'd'}", vars_, fail_loud=True) == "d"


def test_fallback_to_present_var(resolve):
    vars_ = {"backup": "real"}
    assert resolve("${missing || backup}", vars_, fail_loud=True) == "real"


def test_fallback_numeric_and_bool_literals(resolve):
    vars_ = {}
    assert resolve("${missing || 0}", vars_, fail_loud=True) == 0
    assert resolve("${missing || false}", vars_, fail_loud=True) is False


# ── Embedded ref keeps legacy '' (no raise) ───────────────────────────────────

def test_embedded_missing_keeps_empty_string(resolve):
    vars_ = {"name": "An"}
    # ``hello ${name} ${missing}`` → embedded; missing segment → '' (no raise).
    out = resolve("hello ${name} ${missing}", vars_, fail_loud=True)
    assert out == "hello An "


# ── Legacy path (fail_loud=False) is verbatim None/'' ─────────────────────────

def test_legacy_full_match_missing_returns_none(resolve):
    vars_ = {}
    assert resolve("${missing}", vars_, fail_loud=False) is None


def test_legacy_default_param_does_not_raise(resolve):
    """fail_loud defaults to False — the legacy callers (amount/guard/config) keep
    the lenient behaviour."""
    vars_ = {}
    assert resolve("${missing}", vars_) is None


# ── Recursion into dict/list carries fail_loud ─────────────────────────────────

def test_fail_loud_propagates_into_dict_and_list(resolve):
    vars_ = {"ok": 1}
    with pytest.raises(UnresolvedReferenceError):
        resolve({"nested": {"v": "${missing}"}}, vars_, fail_loud=True)
    with pytest.raises(UnresolvedReferenceError):
        resolve(["${missing}"], vars_, fail_loud=True)
    # No raise when everything resolves.
    assert resolve({"a": "${ok}"}, vars_, fail_loud=True) == {"a": 1}
