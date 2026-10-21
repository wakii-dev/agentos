"""Static error-registry invariants (TD-0443 / TD-0444 / TD-0539).

* Every code lives in ``error_registry._DEFINITIONS`` — nothing is spliced into
  ``ERROR_REGISTRY`` at import time by a route module (TD-0443 retired the
  workforce splice, which also logged a false-alarm "error" line on every boot).
* Every slug is English kebab-case: ``ProblemDetail.type`` is pinned to
  ``^/problems/[a-z0-9-]+$`` — an off-pattern slug makes the error handler itself
  raise, turning the intended 4xx into a 500.
"""
from __future__ import annotations

import re

import pytest

from services.api.error_registry import _DEFINITIONS, ERROR_REGISTRY, get_error_definition

_SLUG = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_CODE = re.compile(r"^[A-Z][A-Z0-9_]+$")


def test_every_slug_is_english_kebab_case():
    bad = [d.code for d in _DEFINITIONS if not _SLUG.match(d.slug)]
    assert not bad, f"non-kebab slugs: {bad}"


def test_every_code_matches_the_problem_code_pattern():
    bad = [d.code for d in _DEFINITIONS if not _CODE.match(d.code)]
    assert not bad, f"invalid codes: {bad}"


def test_slugs_are_unique():
    slugs = [d.slug for d in _DEFINITIONS]
    assert len(slugs) == len(set(slugs))


@pytest.mark.parametrize("code, status", [
    # TD-0443 — formerly spliced by _workforce_permissions.register_error_codes
    ("WORKER_INVALID", 422),
    ("WORKER_FORBIDDEN", 403),
    ("WORKER_PUBLISH_FORBIDDEN", 403),
    # TD-0444 — /skills canonical problems
    ("SKILL_NOT_FOUND", 404),
    ("SKILL_CONFLICT", 409),
    ("SKILL_GATE_CLOSED", 403),
    # TD-0539 — /service-grants canonical problems
    ("GRANT_NOT_ALLOWED", 422),
    ("TENANT_REQUIRED", 403),
])
def test_codes_are_declared_statically(code, status):
    declared = {d.code: d for d in _DEFINITIONS}
    assert code in declared, f"{code} must be declared in _DEFINITIONS, not spliced"
    assert declared[code].status == status
    assert get_error_definition(code) is ERROR_REGISTRY[code]


def test_the_registry_is_exactly_the_static_definitions():
    """Importing the route modules must not mutate the registry."""
    import services.api.routes_worker_members  # noqa: F401
    import services.api.routes_workers  # noqa: F401

    assert set(ERROR_REGISTRY) == {d.code for d in _DEFINITIONS}


def test_the_workforce_splice_is_gone():
    import services.api._workforce_permissions as wp

    assert not hasattr(wp, "register_error_codes")
    assert not hasattr(wp, "WORKFORCE_ERROR_ROWS")
