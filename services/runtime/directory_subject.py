"""Person references from other systems → the AgentOS subject (spec ams-w1-03-monitor-pat-auto R-10).

Harness component: **Context** (ground "who" in the ONE user directory, not in a Jira field).
A Jira username may be an employee code (``75986``) that is not the AgentOS username
(``anhhh30``); the email is the key both systems share. Reads Keycloak only through
``keycloak_client`` (its admin client + ``directory_errors``), never a second client.
"""
from __future__ import annotations

from . import keycloak_client as kc


def find_enabled_user_by_email(email: str) -> dict | None:
    """The ONE enabled Keycloak user whose email is exactly ``email`` (case-insensitive);
    ``None`` when there is none or more than one (ambiguous ⇒ never guess a person).
    Raises ``keycloak_client.DirectoryUnavailableError`` when the directory cannot answer."""
    wanted = str(email or "").strip().lower()
    if not wanted:
        return None
    with kc.directory_errors():
        users = [u for u in kc.get_keycloak_admin_client().list_users(search=wanted)
                 if str(u.get("email") or "").strip().lower() == wanted
                 and u.get("enabled", False)]
    return users[0] if len(users) == 1 else None


def subject_of(ref: str | None) -> str | None:
    """The AgentOS subject (Keycloak username) a person REFERENCE from another system names
    (spec ams-w1-03-monitor-pat-auto R-10): an email ⇒ the one enabled user holding it (a
    Jira username may be an employee code that is not the AgentOS username, so the email is
    the shared key); anything else is already a username and passes through. ``None`` when
    the reference is blank or the email matches no single user. Raises
    ``keycloak_client.DirectoryUnavailableError`` when the directory cannot answer (never "unknown person")."""
    text = str(ref or "").strip()
    if not text:
        return None
    if "@" not in text:
        return text
    from services.api.config_run_limits import get_directory_subject_cache_seconds

    from . import sot_cache

    # Cached through the ONE cache layer (spec approvals-pagination-expiry R-8): a list read
    # checks many cards naming the same Monitor. Only a FOUND user is cached: "no such user"
    # and a directory that cannot answer both raise inside the loader, so nothing is stored
    # and a user created or re-enabled meanwhile is seen on the next read.
    try:
        return sot_cache.cached_get(
            "directory_subject", text.lower(), lambda: _username_by_email(text),
            ttl=get_directory_subject_cache_seconds())
    except _NoUser:
        return None


class _NoUser(LookupError):
    """The email names no single enabled user (never cached)."""


def _username_by_email(email: str) -> str:
    user = find_enabled_user_by_email(email)
    if not (user and user.get("username")):
        raise _NoUser(email)
    return str(user["username"])


__all__ = ["find_enabled_user_by_email", "subject_of"]
