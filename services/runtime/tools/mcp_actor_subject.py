"""``item_actor_pat`` actor reference → AgentOS username, as an MCP call outcome (spec
ams-w1-03-monitor-pat-auto R-10). Split from ``mcp_person_pat`` (size budget); the identity
read itself stays there.
"""
from __future__ import annotations

import dataclasses
from typing import Any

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


def approver_fallback(policy: Any, usage: dict[str, Any]) -> Any:
    """``policy`` as an ``approver_pat`` call when an ``item_actor_pat`` item names NO actor
    and its step opted in (``for_each.actor_fallback: "approver"`` ⇒ ``usage
    ['item_actor_fallback']``, spec ams-w1-auto-access-monitor R-13): the write then acts as
    the gating approval's decider (or the auto-approve rule's on-behalf person), exactly
    like ``approver_pat``. Anything else ⇒ ``policy`` unchanged — a NAMED actor without a
    PAT stays :class:`PersonPatMissing` (never another person's PAT); no opt-in ⇒ the
    blank actor stays a final refusal."""
    if (policy.token_strategy != "item_actor_pat"
            or str(usage.get("item_actor_sub") or "").strip()
            or usage.get("item_actor_fallback") != "approver"):
        return policy
    return dataclasses.replace(policy, token_strategy="approver_pat")


def _final_refusal(message: str) -> McpCallError:
    from .mcp_person_pat import _final

    return _final(message)


__all__ = ["actor_subject", "approver_fallback"]
