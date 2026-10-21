"""TD-0549 — ONE owner-or-admin predicate for login-session writes.

``_sessions_owner.may_write_session`` is shared by the binding/capture gate
(``assert_session_owner``) and the revoke transaction
(``_session_revoke_service._authorize``); the blank-legacy-actor rule is an explicit
``blank_actor_admin_only`` flag instead of a second inline predicate.
"""
from __future__ import annotations

import pytest

from services.api import _session_revoke_service as revoke
from services.api import _sessions_owner as owner
from services.api.auth import Principal
from services.api.errors import AppException


def _p(username: str, *roles: str) -> Principal:
    return Principal(username=username, email="", name="", roles=list(roles), groups=[],
                     tenant_id="fptshop")


@pytest.mark.parametrize("flag", [True, False])
def test_owner_and_admin_may_write_a_stranger_may_not(flag):
    assert owner.may_write_session("alice", _p("alice"), blank_actor_admin_only=flag)
    assert owner.may_write_session("alice", _p("root", "platform.admin"),
                                   blank_actor_admin_only=flag)
    assert not owner.may_write_session("alice", _p("bob"), blank_actor_admin_only=flag)


def test_blank_actor_is_admin_only_only_when_the_flag_says_so():
    blank_user = _p("")
    assert not owner.may_write_session("  ", blank_user, blank_actor_admin_only=True)
    assert not owner.may_write_session(None, blank_user, blank_actor_admin_only=True)
    assert owner.may_write_session(None, _p("root", "platform.admin"),
                                   blank_actor_admin_only=True)


def test_assert_session_owner_caller_uses_the_shared_predicate(monkeypatch):
    with pytest.raises(AppException) as exc:
        owner.assert_session_owner({"actor": "alice"}, _p("bob"), "s1")
    assert exc.value.definition.code == "PERMISSION_DENIED"
    owner.assert_session_owner({"actor": "alice"}, _p("alice"), "s1")

    seen = {}

    def spy(actor, p, *, blank_actor_admin_only):
        seen["flag"] = blank_actor_admin_only
        return True

    monkeypatch.setattr(owner, "may_write_session", spy)
    owner.assert_session_owner({"actor": "alice"}, _p("bob"), "s1")
    assert seen == {"flag": False}


def test_revoke_caller_uses_the_shared_predicate_with_blank_actor_admin_only(monkeypatch):
    with pytest.raises(AppException) as exc:
        revoke._authorize({"actor": "", "source_system": "erp"}, session_id="s1",
                          principal=_p(""))
    assert exc.value.definition.code == "PERMISSION_DENIED"
    assert revoke._authorize({"actor": "alice", "source_system": "erp"}, session_id="s1",
                             principal=_p("alice")) == ("alice", "erp")

    seen = {}

    def spy(actor, p, *, blank_actor_admin_only):
        seen["flag"] = blank_actor_admin_only
        return True

    monkeypatch.setattr(revoke, "may_write_session", spy)
    assert revoke._authorize({"actor": "alice", "source_system": "erp"}, session_id="s1",
                             principal=_p("bob")) == ("alice", "erp")
    assert seen == {"flag": True}
