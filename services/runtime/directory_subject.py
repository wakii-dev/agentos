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
    user = find_enabled_user_by_email(text)
    return str(user["username"]) if user and user.get("username") else None


__all__ = ["find_enabled_user_by_email", "subject_of"]
