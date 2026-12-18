"""``approver_sso`` — an MCP call made with the live company-SSO bearer of the PERSON WHO
APPROVED the approval that gates the step (ADR-0111, spec ams-sr-05-1-go-live R-2).

Harness component (rules.md §0): **Security** (whose identity a call carries) +
**Governance** (a write runs only behind a human approval, as the human who approved it;
an absent/expired session degrades to the EXISTING resolvable ``awaiting_login`` wait
assigned to THAT approver — never another person's token, never a platform identity).

The strategy is chosen per (workflow, server) like every other one, so one server may be
called both BEFORE the approval (e.g. a read that prepares the card) and AFTER it (the
writes). The rule, in order:

* an approved HUMAN approval gates the step (``mcp_person_pat.approver_of``) ⇒ the
  approver's bearer: minted from their stored SSO refresh token
  (``mcp_actor_token_refresh.actor_access_token``, #2207), else the approver slot vaulted at
  decide time (``mcp_user_token.load_approver_token``). No live bearer ⇒
  :class:`PersonSessionExpired` with the approval id (the approver signs in again);
* an auto-approved gate (``system:auto``) ⇒ refused: no human confirmed THIS write at a card;
* no gate and a WRITE ⇒ refused before the network (``not_permitted``, final);
* no gate and a read ⇒ the requester's own bearer, exactly as ``user``
  (``mcp_requester_identity.requester_identity``).

:func:`refused_for_approver_sso` maps the gateway's answer: 401, or a 403 that says the
person's company sign-in could not be used ⇒ the same approver wait; the system's own 403 ⇒
a FINAL ``not_permitted`` naming the approver and the system.
"""
from __future__ import annotations

import dataclasses
from typing import Any

from prometheus_client import Counter

from .mcp_client_hub import CallIdentity, McpCallError
from .mcp_person_session import BROKER_TOKEN_CAUSE, PersonSessionExpired, bearer_expired

APPROVER_SSO = "approver_sso"
#: The tool-contract code of the system's OWN 403 (``mcp_aegis_result.STATUS_REASONS``).
UPSTREAM_FORBIDDEN = "upstream_forbidden"
#: How each call resolved its identity (R-2: a measurable outcome — approver vs requester,
#: refusals and waits), bounded labels only.
IDENTITY_TOTAL = Counter(
    "agentos_approver_sso_identity_total",
    "approver_sso identity resolutions by outcome "
    "(approver/requester/no_gate_write/auto_gate/session_wait)",
    ["outcome"])
for _outcome in ("approver", "requester", "no_gate_write", "auto_gate", "session_wait"):
    IDENTITY_TOTAL.labels(_outcome)


def _final(message: str, reason: str = "not_permitted") -> McpCallError:
    from .mcp_person_pat import _final as final  # one definition of "no retry/no wait"
    return final(message, reason)


def _gate(conn: Any, usage: dict[str, Any]) -> dict | None:
    from .mcp_person_pat import approver_of

    return approver_of(conn, run_id=usage.get("run_id"), step_id=usage.get("usage_id"))


def _approver_bearer(policy: Any, vault: Any, *, person: str, approval_id: str,
                     usage: dict[str, Any], worker_id: str | None) -> str | None:
    """The approver's live bearer: refresh mint first, else the decide-time slot. An IdP
    or vault outage with no live slot is re-raised (never turned into a sign-in wait)."""
    from .mcp_actor_token_refresh import actor_access_token
    from .mcp_user_token import load_approver_token

    bearer, refresh_error = None, None
    try:
        bearer = actor_access_token(vault, tenant_id=policy.tenant_id, person=person)
    except McpCallError as exc:  # IdP/vault down: a live decide-time slot may still serve
        refresh_error = exc
    if not bearer or bearer_expired(bearer):
        bearer = load_approver_token(vault, tenant_id=policy.tenant_id,
                                     run_id=str(usage.get("run_id") or ""),
                                     approval_id=approval_id, worker_id=worker_id) or bearer
    if refresh_error is not None and bearer_expired(bearer):
        raise refresh_error
    return bearer


def approver_sso_identity(policy: Any, *, principal_token: str | None,
                          principal_sub: str | None, vault: Any, conn: Any,
                          usage: dict[str, Any], worker_id: str | None = None) -> CallIdentity:
    """The ``approver_sso`` identity (module rules, in order). Raises; never widens."""
    if conn is None or vault is None:
        raise McpCallError("Không có kết nối dữ liệu/vault để đọc phiên đăng nhập.",
                           reason="auth")
    gate = _gate(conn, usage)
    if gate is None:
        if policy.is_write:
            IDENTITY_TOTAL.labels("no_gate_write").inc()
            raise _final(f"Bước ghi {policy.server_key}.{policy.tool_name} chỉ chạy bằng phiên "
                         "đăng nhập của người đã duyệt phiếu, nhưng bước này không có phiếu "
                         "duyệt (người thật) đã duyệt.")
        from .mcp_requester_identity import requester_identity

        IDENTITY_TOTAL.labels("requester").inc()
        return requester_identity(dataclasses.replace(policy, token_strategy="user"),
                                  principal_token=principal_token,
                                  principal_sub=principal_sub, conn=conn)
    if gate.get("auto"):
        IDENTITY_TOTAL.labels("auto_gate").inc()
        raise _final(f"Bước {policy.server_key}.{policy.tool_name} cần người duyệt xác nhận "
                     "trên phiếu; phiếu này được duyệt tự động nên không có phiên đăng nhập "
                     "của người duyệt để thực hiện.")
    person, approval_id = str(gate["decided_by"]), str(gate["approval_id"])
    from .mcp_actor_subject import actor_subject

    person = actor_subject(person)
    bearer = _approver_bearer(policy, vault, person=person, approval_id=approval_id,
                              usage=usage, worker_id=worker_id)
    from .mcp_person_pat_home import guard_session  # cross-tenant-staff R-6

    guard_session(conn, policy, person=person, bearer=bearer, usage=usage)
    # Absent or expired ⇒ wait for THAT approver (a write is never dialled anonymously). A
    # live bearer whose company sign-in the gateway cannot use is the gateway's 403, mapped
    # by :func:`refused_for_approver_sso` to the same wait (#2244: the gateway judges it).
    if bearer_expired(bearer):
        IDENTITY_TOTAL.labels("session_wait").inc()
        raise PersonSessionExpired(person, approval_id=approval_id)
    IDENTITY_TOTAL.labels("approver").inc()
    return CallIdentity(kind="user", sub=person, token=bearer)


def refused_for_approver_sso(exc: McpCallError, conn: Any, policy: Any,
                             identity: CallIdentity | None,
                             usage: dict[str, Any] | None = None) -> McpCallError:
    """How a refused ``approver_sso`` call reads (``exc`` unchanged for any other call)."""
    if (policy.token_strategy != APPROVER_SSO or identity is None
            or exc.reason not in ("auth", "not_permitted")):
        return exc
    gate = _gate(conn, usage or {})
    if gate is None or gate.get("auto"):  # the requester's read: the ``user`` reading
        from .mcp_requester_identity import stale_sign_in_refusal

        return stale_sign_in_refusal(exc, conn, dataclasses.replace(policy, token_strategy="user"))
    from .mcp_gateway_deny import (
        GATEWAY_FORBIDDEN, GATEWAY_UNAUTHENTICATED, gateway_cannot_use_sign_in,
    )
    from .mcp_person_pat import system_label, system_of

    person, approval_id = identity.sub or "", str(gate["approval_id"])
    if exc.code == GATEWAY_UNAUTHENTICATED:
        return PersonSessionExpired(person, approval_id=approval_id)
    system = system_of(conn, tenant_id=policy.tenant_id, server_key=policy.server_key)
    label = system_label(conn, tenant_id=policy.tenant_id, system=system)
    if exc.code == GATEWAY_FORBIDDEN and gateway_cannot_use_sign_in(exc):
        # #3070: same root as item_actor_sso — only a new company sign-in clears it.
        return PersonSessionExpired(person, approval_id=approval_id,
                                    cause=BROKER_TOKEN_CAUSE, message=(
            f"{label} chưa nhận được phiên đăng nhập công ty hiện tại của người duyệt "
            f"{person}. Anh/chị {person} đăng nhập lại bằng SSO công ty để quy trình chạy "
            "tiếp từ bước này."))
    if exc.code in (GATEWAY_FORBIDDEN, UPSTREAM_FORBIDDEN) or exc.reason == "not_permitted":
        final = _final(f"{label} từ chối thao tác của người duyệt {person}: tài khoản này "
                       f"chưa có quyền thực hiện trên {label}. Nhờ cấp quyền cho người duyệt, "
                       "hoặc để người có quyền duyệt phiếu.")
        final.code = exc.code  # WHO refused (system vs gateway) stays readable downstream
        if exc.code == UPSTREAM_FORBIDDEN:  # the system's code, and its words beside ours
            from .mcp_aegis_result import system_message

            final.upstream_code = getattr(exc, "upstream_code", "")
            final.system_words = system_message(str(exc))
        return final
    return exc


__all__ = ["APPROVER_SSO", "IDENTITY_TOTAL", "approver_sso_identity",
           "refused_for_approver_sso"]
