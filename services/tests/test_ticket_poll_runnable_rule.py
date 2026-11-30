"""#2565 — a ticket poll decides "may the target run" through the ONE rule
(``triggers.targets.unrunnable`` via ``assert_target_runnable``), not a copy.

No database: the cursor row and the target row are doubles; membership is a sentinel so a
poll that passes the tenant + status rule shows as ``reached``.
"""
from __future__ import annotations

import asyncio

import pytest

from services.runtime.triggers import targets, ticket_poll
from services.runtime.triggers.targets import SpawnRefused, TargetWorkflow

CALLER = "tenant-a"
WF = "wf_target"
WATERMARK = "2026-11-30T00:00:00+00:00"
KEY = "ticket#t1"
STATUSES = ["published", "tested", "archived", "draft", "", None]  # None = no row
TENANTS = {"same": CALLER, "other": "tenant-b", "tenantless": ""}


class _Reached(Exception):
    """Raised by the membership sentinel: the poll passed tenant + status."""


def _outcome(monkeypatch, *, status, target_tenant, caller=CALLER):
    cursor = {"tenant_id": caller, "trigger_key": KEY, "status": "active",
              "workflow_id": WF, "watermark": WATERMARK}
    target = None if status is None else TargetWorkflow(
        id=WF, tenant_id=target_tenant, status=status, worker_id="wk", owner_sub="sub-owner",
        created_by="x")
    monkeypatch.setattr(ticket_poll, "_cursor", lambda *_a, **_k: cursor)
    monkeypatch.setattr(targets, "find_target", lambda *_a, **_k: target)

    def _membership(*_a, **_k):
        raise _Reached

    monkeypatch.setattr("services.runtime.workers.membership.may_run_as_subject", _membership)
    try:
        out = asyncio.run(ticket_poll.poll_once(object(), tenant_id=caller, key=KEY,
                                                workspace="/nonexistent"))
    except _Reached:
        return "reached"
    except SpawnRefused as exc:
        return exc.code
    assert out == {"items": [], "watermark": WATERMARK, "skipped": "not_published"}
    return "skip"


def _expected(status, tenant):
    if status is None:
        return "TargetNotFound"
    if tenant != "same":
        return FOREIGN_UNPUBLISHED if status != "published" else "TargetForbidden"
    return "reached" if status == "published" else "skip"


# The one decided change of #2565: an unpublished target of ANOTHER tenant (or a caller /
# target without a tenant) is the rule's TargetForbidden, no longer a quiet skip.
FOREIGN_UNPUBLISHED = "TargetForbidden"


@pytest.mark.parametrize("status", STATUSES)
@pytest.mark.parametrize("tenant", list(TENANTS))
def test_poll_decision_matrix(monkeypatch, status, tenant):
    assert _outcome(monkeypatch, status=status, target_tenant=TENANTS[tenant]) == \
        _expected(status, tenant)


def test_empty_caller_tenant_row(monkeypatch):
    for status in ("published", "draft"):
        got = _outcome(monkeypatch, status=status, target_tenant="", caller="")
        assert got == ("TargetForbidden" if status == "published" else FOREIGN_UNPUBLISHED)


def test_poll_asks_the_one_rule(monkeypatch):
    """ticket_poll holds no status check of its own: every decision goes through
    ``targets.unrunnable`` (red when an inline ``status != "published"`` is restored)."""
    seen = []
    real = targets.unrunnable

    def spy(target, tenant_id, **kw):
        seen.append(target.status)
        return real(target, tenant_id, **kw)

    monkeypatch.setattr(targets, "unrunnable", spy)
    for status in ("draft", "archived", "published"):
        _outcome(monkeypatch, status=status, target_tenant=CALLER)
    assert seen == ["draft", "archived", "published"]


def test_not_ready_skip_keeps_the_cursor_watermark(monkeypatch):
    assert _outcome(monkeypatch, status="tested", target_tenant=CALLER) == "skip"  # asserts the dict
