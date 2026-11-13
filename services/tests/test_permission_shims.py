"""TD-0453: the ``skill.*`` / ``workflow.*`` permission shims have ONE path.

Every key is registered in ``permissions.PERMISSIONS``, so the old
"not registered yet → check the declared role set" fallback was a second, dead
authorization path. These tests pin that the shims always delegate to the
canonical evaluator — even if a key were missing from the registry — and still
fail fast on an unknown key.
"""
from __future__ import annotations

import pytest


@pytest.mark.parametrize("module, fn, key", [
    ("services.api._lifecycle_permissions", "require_lifecycle_permission", "workflow.read"),
    ("services.api._skills_access", "require_skill_permission", "skill.read"),
])
def test_the_dependency_always_delegates_to_require_permission(monkeypatch, module, fn, key):
    import importlib

    import services.api.permissions as perms

    mod = importlib.import_module(module)
    monkeypatch.setattr(perms, "PERMISSIONS", {})
    seen: list[str] = []
    sentinel = object()
    monkeypatch.setattr(mod, "require_permission",
                        lambda k: seen.append(k) or sentinel)
    assert getattr(mod, fn)(key) is sentinel
    assert seen == [key]
    assert not hasattr(mod, "_registry_has")


@pytest.mark.parametrize("module, fn", [
    ("services.api._lifecycle_permissions", "has_lifecycle_permission"),
    ("services.api._skills_access", "has_skill_permission"),
])
def test_the_point_check_always_uses_the_evaluator(monkeypatch, module, fn):
    import importlib

    import services.api.authz_evaluator as authz
    import services.api.permissions as perms

    mod = importlib.import_module(module)
    monkeypatch.setattr(perms, "PERMISSIONS", {})
    calls: list[str] = []

    class _Decision:
        allow = True

    monkeypatch.setattr(authz, "authorize", lambda p, k: calls.append(k) or _Decision())
    key = "workflow.publish_wide" if "lifecycle" in module else "skill.publish_wide"

    class _P:
        def has_any(self, roles):  # the removed fallback would have asked this
            return False

    assert getattr(mod, fn)(_P(), key) is True
    assert calls == [key]


@pytest.mark.parametrize("module, fn", [
    ("services.api._lifecycle_permissions", "require_lifecycle_permission"),
    ("services.api._lifecycle_permissions", "has_lifecycle_permission"),
    ("services.api._skills_access", "require_skill_permission"),
    ("services.api._skills_access", "has_skill_permission"),
])
def test_an_unknown_key_still_fails_fast(module, fn):
    import importlib

    mod = importlib.import_module(module)
    args = ("nope.key",) if fn.startswith("require") else (object(), "nope.key")
    with pytest.raises(ValueError):
        getattr(mod, fn)(*args)
