"""#1716 — platform.admin VIEWS a draft / lesson it does not own; writes stay owner-scoped.

The draft list (``GET /v2/setup/teach``) shows every user's draft to an admin, but opening
one answered 403: ``v2_get_draft`` re-resolved the session WITHOUT ``is_admin`` after the
``get_draft`` it composes had already allowed it, and the lesson read door
(``routes_teach_lesson._lesson``) did the same. Both now apply the ONE read policy of
``_teams_session.require_session`` (admin bypass on reads only).

Offline (no PG): routes are called as functions over the in-memory session double. Each
"admin can read" test is red when the ``is_admin`` kwarg is removed again; the
"mutation stays owner-scoped" test is red if the bypass leaks to a write door.
"""
from __future__ import annotations

import asyncio

import pytest
from fastapi import HTTPException

from services.api import routes_teach_lesson as lesson_routes
from services.api import routes_v2_setup
from services.api.auth import Principal
from services.tests._teams_session_double import InMemoryTeamsSessionStore

OWNER_TENANT = "long_chau"


def _principal(username: str, tenant: str, *, admin: bool) -> Principal:
    return Principal(username=username, email=f"{username}@example.com", name=username,
                     roles=["platform.admin"] if admin else ["user"], groups=[],
                     tenant_id=tenant)


ADMIN_OTHER_TENANT = _principal("admin.platform", "fptshop", admin=True)
PEER_SAME_TENANT = _principal("peer", OWNER_TENANT, admin=False)


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> InMemoryTeamsSessionStore:
    st = InMemoryTeamsSessionStore()
    tenant_of = lambda p: p.tenant_id  # noqa: E731 - the verified token's chain
    monkeypatch.setattr(lesson_routes, "_get_store", lambda: st)
    monkeypatch.setattr(lesson_routes, "_get_tenant_id", tenant_of)
    from services.api import _teams_helpers
    monkeypatch.setattr(_teams_helpers, "_get_store", lambda: st)
    monkeypatch.setattr(_teams_helpers, "_get_tenant_id", tenant_of)
    return st


def _owned_session(st: InMemoryTeamsSessionStore) -> str:
    return st.create_session(OWNER_TENANT, owner="owner.user", name="Đối soát")


# ── lesson door ──────────────────────────────────────────────────────────────

@pytest.fixture
def lesson(store: InMemoryTeamsSessionStore, monkeypatch: pytest.MonkeyPatch) -> list:
    """A started lesson; ``skill_loop`` stubbed so only the access gate is under test."""
    audits: list = []
    monkeypatch.setattr(lesson_routes.version, "is_lesson", lambda _s: True)
    monkeypatch.setattr(lesson_routes.skill_loop, "view", lambda s: {"phase": "plan"})
    monkeypatch.setattr(lesson_routes.skill_loop, "next",
                        lambda s, **_kw: {"phase": "skills"})
    monkeypatch.setattr(lesson_routes, "_record_audit", lambda *a, **kw: audits.append(a))
    sid = _owned_session(store)
    store.update(sid, **{lesson_routes.STATE_KEY: {"ir": {}}})
    return [sid, audits]


def test_admin_views_lesson_of_another_user_in_another_tenant(lesson: list) -> None:
    sid, audits = lesson
    out = asyncio.run(lesson_routes.lesson_view(sid, ADMIN_OTHER_TENANT))
    assert out == {"ok": True, "data": {"phase": "plan"}}
    assert audits == []  # a read is never audited as a write


def test_non_admin_peer_still_refused_on_lesson_view(lesson: list) -> None:
    sid, _ = lesson
    with pytest.raises(HTTPException) as exc:
        asyncio.run(lesson_routes.lesson_view(sid, PEER_SAME_TENANT))
    assert exc.value.status_code == 403


def test_admin_bypass_does_not_reach_lesson_write_doors(lesson: list) -> None:
    sid, audits = lesson
    body = lesson_routes.VersionBody(expect_version=0)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(lesson_routes.lesson_next(sid, body, ADMIN_OTHER_TENANT))
    assert exc.value.status_code == 403
    assert audits == []


# ── v2 draft detail ──────────────────────────────────────────────────────────

@pytest.fixture
def v2_draft(store: InMemoryTeamsSessionStore, monkeypatch: pytest.MonkeyPatch) -> dict:
    """``get_draft`` (already admin-aware, tested on PG elsewhere) stubbed to its envelope;
    the flag resolver records which tenant it was asked about."""
    from services.api import config_flags, routes_teams_drafts

    seen: dict = {}

    async def _engine_get_draft(session_id: str, p: Principal) -> dict:
        return {"ok": True, "data": {"session_id": session_id}}

    def _flag(*, tenant_id: str) -> bool:
        seen["flag_tenant"] = tenant_id
        return False

    monkeypatch.setattr(routes_teams_drafts, "get_draft", _engine_get_draft)
    monkeypatch.setattr(config_flags, "intake_from_example_enabled", _flag)
    sid = _owned_session(store)
    store.update(sid, v2_setup={"step": 3, "scheduleFreq": "daily"})
    seen["sid"] = sid
    return seen


def test_admin_opens_v2_draft_of_another_user_in_another_tenant(v2_draft: dict) -> None:
    out = asyncio.run(routes_v2_setup.v2_get_draft(v2_draft["sid"], ADMIN_OTHER_TENANT))
    data = out["data"]
    assert data["v2_setup"]["step"] == 3
    assert data["form_draft"] == {"scheduleFreq": "daily"}
    # The draft's own tenant decides the door it was built with, not the admin's tenant.
    assert v2_draft["flag_tenant"] == OWNER_TENANT


def test_non_admin_peer_still_refused_on_v2_draft(v2_draft: dict) -> None:
    with pytest.raises(HTTPException) as exc:
        asyncio.run(routes_v2_setup.v2_get_draft(v2_draft["sid"], PEER_SAME_TENANT))
    assert exc.value.status_code == 403
