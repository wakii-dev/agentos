"""Test seam: the user directory behind the AUTOMATIC doors (spec cross-tenant-staff R-10).

``workers.auto_subject`` reads the subject's roles + home tenant from Keycloak on every
schedule / ticket / handoff / arming decision. The test harness has no Keycloak, so by
default the directory answers "no such user" — the documented fallback (AD-12: the old
assignment-only stand-in), i.e. every pre-existing door test keeps its behaviour. A test of
the cross-tenant rule overrides it with its own ``monkeypatch.setattr(cross_tenant_staff,
"home_identity", …)`` (set later in the same test ⇒ wins).
"""
from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _directory_unknown_for_auto_doors(monkeypatch):
    from services.runtime.workers import cross_tenant_staff

    monkeypatch.setattr(cross_tenant_staff, "home_identity", lambda sub: None)
