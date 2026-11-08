"""``item_actor_pat`` actor reference → AgentOS username, as an MCP call outcome (spec
ams-w1-03-monitor-pat-auto R-10). Split from ``mcp_person_pat`` (size budget); the identity
read itself stays there.
"""
from __future__ import annotations

from .mcp_client_hub import McpCallError


def actor_subject(ref: str) -> str:
    """The AgentOS username behind a per-item actor reference (spec
    ams-w1-03-monitor-pat-auto R-10): an email (e.g. the Jira Monitor's ``monitor_email``,
    because a Jira username may be an employee code) ⇒ the one enabled Keycloak user holding
    it. Fail-closed, never another person: no single user ⇒ ``_final`` naming the email; the
    directory down ⇒ a retryable failure (a deployment fault, not "unknown person")."""
    from ..directory_subject import subject_of
    from ..keycloak_client import DirectoryUnavailableError

    try:
        sub = subject_of(ref)
    except DirectoryUnavailableError as exc:
        raise McpCallError(f"Không tra được người đứng tên '{ref}' trong danh bạ: {exc}",
                           reason="timeout", retryable=True) from None
    if not sub:
        raise _final_refusal(f"Không tìm thấy đúng một người dùng AgentOS có email '{ref}' "
                             "(người đứng tên comment) — không chọn được mã truy cập.")
    return sub


def _final_refusal(message: str) -> McpCallError:
    from .mcp_person_pat import _final

    return _final(message)


__all__ = ["actor_subject"]
