"""``item_actor_sso`` — an MCP read made with the live SSO bearer of the person named PER
for_each item (e.g. the ticket's Monitor). Spec ams-inc-03-1-aegis R-3/R-4, AD-2, ADR-0103.

Harness component (rules.md §0): **Security** (whose identity a call carries) +
**Governance** (an absent/expired session degrades to the EXISTING resolvable
``awaiting_login`` wait assigned to THAT person; never another person's token).

Differs from ``item_actor_pat`` (``mcp_person_pat.item_actor_identity``) in the one thing
that matters to aegis ``lc-sso-user``: the bearer is the PERSON's own SSO JWT, not the
platform service JWT. It is read, in order, from (#2207):

1. ``mcp_actor_token_refresh.actor_access_token`` — minted from the refresh token of the
   person's last SSO sign-in (per person, lives as long as their SSO session);
2. their per-run slot (``mcp_user_token.load_actor_token``, refilled at sign-in).

Fail-closed rules, in order:

* no conn/vault ⇒ ``auth``; tool not an L0 read ⇒ ``policy`` (scope of ADR-0103);
* no person named on the item ⇒ a FINAL error naming the tool;
* Keycloak or the vault unreachable and no live JWT in the run slot ⇒ a retryable
  ``timeout`` (an outage is never turned into a sign-in wait);
* a bearer issued for another (home) tenant ⇒ a live cross-tenant grant, else FINAL
  (spec cross-tenant-staff R-6, ``mcp_person_pat_home.guard_session``).

The bearer's own ``exp`` is NOT judged here (#2244, spec item-actor-sso-defer-to-aegis):
whatever Keycloak token the person has — even one that looks expired, or none at all — goes
to the gateway, which verifies it and exchanges it for the company SSO token itself. Only
the gateway's refusal leads to a sign-in wait, so a step never waits on a guess.

:func:`refused_for_item_actor` maps the gateway's answer: 401, or a 403 that says the
person's company sign-in could not be used (#2082) ⇒ the same session wait; the system's own
403 ⇒ a neutral final sentence; any other 403 ⇒ the R-4 final sentence (no retry, no
identity change).
"""
from __future__ import annotations

from typing import Any

from prometheus_client import Counter

from .mcp_client_hub import CallIdentity, McpCallError
from .mcp_person_session import BROKER_TOKEN_CAUSE, PersonSessionExpired, bearer_expired

ITEM_ACTOR_SSO = "item_actor_sso"
#: #2244 R-4: what was sent to the gateway, by the bearer's UNVERIFIED ``exp`` at send time
#: (``none`` = no token at all). Read beside the sign-in waits: how many bearers that looked
#: expired the gateway still accepted.
BEARER_SENT = Counter("agentos_item_actor_bearer_sent_total",
                      "item_actor_sso calls dialled, by the bearer's local look (live/stale/none)",
                      ["local"])
for _local in ("live", "stale", "none"):  # every series exists from the first scrape
    BEARER_SENT.labels(_local)
#: The only delegation level this strategy may run at (ADR-0103 §Phạm vi).
ALLOWED_LEVEL = "L0"
#: The tool-contract code of the system's OWN 403 (``mcp_aegis_result.STATUS_REASONS``).
UPSTREAM_FORBIDDEN = "upstream_forbidden"


def _final(message: str, reason: str = "auth") -> McpCallError:
    from .mcp_person_pat import _final as final  # one definition of "no retry/no wait"
    return final(message, reason)


def item_actor_sso_identity(policy: Any, *, vault: Any, worker_id: str | None, conn: Any,
                            usage: dict[str, Any]) -> CallIdentity:
    """The ``item_actor_sso`` identity: ``CallIdentity(kind='user', sub=<person>,
    token=<their live SSO bearer>)``. Raises per the module rules; never widens."""
    if conn is None or vault is None:
        raise McpCallError("Không có kết nối dữ liệu/vault để đọc phiên đăng nhập.",
                           reason="auth")
    if policy.effects != "read" or policy.delegation_level != ALLOWED_LEVEL:
        raise McpCallError(
            f"{policy.server_key}.{policy.tool_name} không được gọi bằng phiên đăng nhập "
            f"của người đứng tên: chỉ cho phép tool đọc mức {ALLOWED_LEVEL} "
            f"(đang là {policy.effects}/{policy.delegation_level}).", reason="policy")
    from .mcp_person_pat import ITEM_ACTOR_SUB_KEY

    person = str(usage.get(ITEM_ACTOR_SUB_KEY) or "").strip()
    if not person:
        raise _final(f"Không xác định được người đứng tên (Monitor) cho lượt gọi "
                     f"{policy.server_key}.{policy.tool_name} — không chọn được phiên đăng nhập.")
    from .mcp_actor_subject import actor_subject
    from .mcp_actor_token_refresh import actor_access_token
    from .mcp_user_token import load_actor_token

    person = actor_subject(person)
    # #2207: the person's own token minted from their SSO refresh token (per person, not
    # per run); none ⇒ the per-run slot a sign-in refilled (``refill_waits``), as before.
    bearer, refresh_error = None, None
    try:
        bearer = actor_access_token(vault, tenant_id=policy.tenant_id, person=person)
    except McpCallError as exc:  # IdP/vault down: a live run slot may still serve
        refresh_error = exc
    if not bearer:
        bearer = load_actor_token(vault, tenant_id=policy.tenant_id,
                                  run_id=str(usage.get("run_id") or ""), person=person,
                                  worker_id=worker_id)
    if refresh_error is not None and bearer_expired(bearer):
        raise refresh_error  # an outage is never turned into "please sign in again"
    # cross-tenant-staff R-6: a bearer of the person's HOME tenant on this tenant's run is
    # presented only under a live grant (checked per call, audited as kind="session").
    from .mcp_person_pat_home import guard_session

    guard_session(conn, policy, person=person, bearer=bearer, usage=usage)
    # #2244: no local verdict on ``exp`` — the gateway decides (an absent bearer is dialled
    # without one, ``mcp_wire`` ``anonymous_ok``); its 401/403 is mapped below.
    BEARER_SENT.labels("none" if not bearer else
                       "stale" if bearer_expired(bearer) else "live").inc()
    return CallIdentity(kind="user", sub=person, token=bearer or "")


def refused_for_item_actor(exc: McpCallError, conn: Any, policy: Any,
                           identity: CallIdentity | None) -> McpCallError:
    """How a refused ``item_actor_sso`` call reads (``exc`` unchanged for any other call):

    * gateway 401 ⇒ :class:`PersonSessionExpired` (that person signs in again);
    * gateway 403 whose own reason says it could not use the person's company sign-in
      (``mcp_gateway_deny.gateway_cannot_use_sign_in``, #2082) ⇒ the same wait, with the
      sentence asking for a company sign-in again (#2207: no sign-out) (``MAX_LOGIN_WAITS``
      then fail loud), parked with cause ``broker_token`` (#3070: only a new company
      sign-in resumes it, a Portal reload does not);
    * the system's OWN 403 (``upstream_forbidden``) ⇒ FINAL ``not_permitted`` with a neutral
      sentence (#2082: it also covers a record the system will not show — never "the Monitor
      lacks the permission"); the system's bounded business code (``upstream_code``, e.g.
      ``PISCoreAPI:00404`` "no transaction") stays on the error beside it (#2302 F-101), so a
      step can still tell "nothing there" from a refusal — the system's text never does;
    * any other gateway 403 / ``not_permitted`` (a real grant denial) ⇒ the R-4 sentence."""
    from .mcp_gateway_deny import (
        GATEWAY_FORBIDDEN, GATEWAY_UNAUTHENTICATED, gateway_cannot_use_sign_in,
        item_actor_forbidden_message, item_actor_relogin_message,
        item_actor_upstream_forbidden_message,
    )

    if (policy.token_strategy != ITEM_ACTOR_SSO or identity is None
            or exc.reason not in ("auth", "not_permitted")):
        return exc
    person = identity.sub or ""
    if exc.code == GATEWAY_UNAUTHENTICATED:
        return PersonSessionExpired(person, item_actor=True)
    if not (exc.code in (GATEWAY_FORBIDDEN, UPSTREAM_FORBIDDEN)
            or exc.reason == "not_permitted"):
        return exc
    from .mcp_person_pat import system_label, system_of

    system = system_of(conn, tenant_id=policy.tenant_id, server_key=policy.server_key)
    label = system_label(conn, tenant_id=policy.tenant_id, system=system)
    if gateway_cannot_use_sign_in(exc):
        return PersonSessionExpired(person, item_actor=True, cause=BROKER_TOKEN_CAUSE,
                                    message=item_actor_relogin_message(person, label))
    message = (item_actor_upstream_forbidden_message(label) if exc.code == UPSTREAM_FORBIDDEN
               else item_actor_forbidden_message(person, label))
    final = _final(message, reason="not_permitted")
    final.code = exc.code  # #2082: WHO refused (system vs gateway) stays readable downstream
    if exc.code == UPSTREAM_FORBIDDEN:  # #2302 F-101: the system's bounded business code
        final.upstream_code = getattr(exc, "upstream_code", "")  # (never its message)
    return final


__all__ = ["ALLOWED_LEVEL", "BEARER_SENT", "ITEM_ACTOR_SSO", "item_actor_sso_identity",
           "refused_for_item_actor"]
