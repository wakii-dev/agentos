"""``directory_subject.subject_of`` / ``find_enabled_user_by_email`` (spec
ams-w1-03-monitor-pat-auto R-10): a person reference from another system ⇒ the AgentOS
username. A Jira username may be an employee code (``75986``) that is not the AgentOS
username (``anhhh30``); the email is the shared key. Never guess: none or several users with
the email ⇒ ``None``; a disabled account never matches; a directory outage raises.
"""
from __future__ import annotations

import pytest

from services.runtime import directory_subject as ds
from services.runtime import keycloak_client as kc

USERS = [
    {"username": "anhhh30", "email": "AnhHH30@fpt.com", "enabled": True},
    {"username": "nghiv", "email": "nghiv@fpt.com", "enabled": False},
    {"username": "dup1", "email": "dup@fpt.com", "enabled": True},
    {"username": "dup2", "email": "dup@fpt.com", "enabled": True},
    {"username": "anhhh300", "email": "anhhh300@fpt.com", "enabled": True},
]


class _Admin:
    def __init__(self, users=USERS, fail=False):
        self.users, self.fail, self.searches = users, fail, []

    def list_users(self, first=0, max=200, search=None):
        self.searches.append(search)
        if self.fail:
            raise RuntimeError("keycloak down")
        return [u for u in self.users if search and search in u["email"].lower()]


@pytest.fixture
def admin(monkeypatch):
    a = _Admin()
    monkeypatch.setattr(kc, "get_keycloak_admin_client", lambda: a)
    return a


def test_email_resolves_to_the_one_enabled_username_case_insensitively(admin):
    assert ds.subject_of("anhhh30@FPT.com") == "anhhh30"     # not the anhhh300 prefix match


def test_username_passes_through_without_a_directory_call(admin):
    assert ds.subject_of("dieppnn") == "dieppnn"
    assert admin.searches == []


@pytest.mark.parametrize("ref", ["nobody@fpt.com", "nghiv@fpt.com", "dup@fpt.com", "", None])
def test_unknown_disabled_ambiguous_or_blank_is_none(admin, ref):
    assert ds.subject_of(ref) is None


def test_directory_outage_raises_not_unknown(monkeypatch):
    monkeypatch.setattr(kc, "get_keycloak_admin_client", lambda: _Admin(fail=True))
    with pytest.raises(kc.DirectoryUnavailableError):
        ds.subject_of("anhhh30@fpt.com")
