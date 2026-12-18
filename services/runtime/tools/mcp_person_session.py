"""The acting person's BEARER on a person-PAT call — spec mcp-aegis-jira-confluence R-11,
early review P1-1.

Harness component (rules.md §0): **Validation** (a stale session is detected BEFORE the
network, deterministically) + **Governance** (it degrades to the EXISTING resolvable
``awaiting_login`` wait assigned to THAT person, never to a final "no permission").

Why it exists
=============
``runner_pat`` / ``approver_pat`` send the acting person's own bearer next to their PAT
(aegis authenticates the JWT, the system authorises the PAT). The bearer was vaulted ONCE:
the runner's at run start (``mcp_user_token.store_user_token``), the approver's at decide
(``store_approver_token``). The vault keeps it 24 h, the JWT dies much sooner (Keycloak
``accessTokenLifespan``), so a step that runs after a slow approval presents a dead token.
Before this module that read as the system refusing a permission ("nhờ quản trị cấp
quyền") — wrong, and unfixable by the person.

The rule, in one place:

* **before the call** — :func:`bearer_expired` reads the JWT's ``exp`` from the payload
  only (NO signature work: the gateway verifies; this is a liveness hint) with a small clock
  skew. An absent or expired bearer raises :class:`PersonSessionExpired`.
* **gateway 401** — the same exception (``mcp_person_pat.refused_by_system``): the gateway
  is the authority on a token the hint could not judge.
* **park** — ``mcp_person_pat.park_if_person_wait`` parks the run on the existing
  ``awaiting_login`` wait, inbox task to that person, source :func:`wait_source` (which slot
  — the runner's, or the approver's for ONE approval).
* **resume** — when that person next presents a live bearer at login (``GET /auth/me``,
  which the BFF calls with the fresh token on every sign-in and the Portal on load),
  :func:`refill_waits` writes it into exactly the slot the parked step reads, and the API
  resumes through the existing post-login path (``routes_sessions_resume``).
* **cause** (#3070) — a wait records WHY it parked (``human_tasks.wait_cause``):
  :data:`BEARER_CAUSE` (the AgentOS bearer is dead — any live bearer of that person clears
  it, as above) or :data:`BROKER_TOKEN_CAUSE` (the gateway could not use the company sign-in
  behind the person's SSO session, ``mcp_gateway_deny.UNUSABLE_SIGN_IN_REASONS``). A bearer
  of the SAME SSO session cannot clear the second kind, so ``GET /auth/me`` leaves it
  parked; only a new company sign-in does (the BFF's refresh-token handoff,
  ``routes_auth_internal``), which resumes it through the same path.

Never another person's bearer: a wait is refilled only by its assignee, and an approver slot
only when that person is still the approver of the approval gating the parked step.
"""
from __future__ import annotations

import base64
import binascii
import json
import logging
import time
from typing import Any

from prometheus_client import Counter

from .mcp_client_hub import McpCallError

logger = logging.getLogger("agentos.runtime.tools.mcp_person_session")

#: ``McpCallError.code`` of "the acting person's session is over" (resolvable by login).
SESSION_EXPIRED_CODE = "session_expired"
#: ``human_tasks.source_system`` of a session wait; ``:approver:<approval_id>`` names the
#: approver slot. Namespaced so neither a portal login nor a PAT registration clears it.
WAIT_SOURCE = "mcp-session"
_APPROVER_PART = ":approver:"
#: ``:actor:<person>`` names the per-item acting person's slot (``item_actor_sso``, ADR-0103).
_ACTOR_PART = ":actor:"
#: Seconds of clock skew: a token that dies within this window counts as dead already
#: (the call would land after it).
CLOCK_SKEW_S = 30
#: Where the person signs in again (Portal login; ``next`` brings them back to the run).
LOGIN_PATH = "/login"
#: ``human_tasks.wait_cause`` of a session wait (#3070). ``bearer`` is stored as NULL (every
#: wait written before the column existed is one); ``broker_token`` = the gateway could not
#: use the company sign-in behind the person's SSO session.
BEARER_CAUSE, BROKER_TOKEN_CAUSE = "bearer", "broker_token"
WAIT_CAUSES = (BEARER_CAUSE, BROKER_TOKEN_CAUSE)
#: What a live bearer did to the session waits it met, by the wait's cause: ``refilled`` (slot
#: written, run resumed) / ``deferred`` (left parked: this bearer cannot clear that cause).
WAIT_REFILL_TOTAL = Counter(
    "agentos_person_session_wait_refill_total",
    "Session waits met by a live bearer, by wait cause (bearer/broker_token) and outcome "
    "(refilled/deferred)",
    ["cause", "outcome"])
for _cause in WAIT_CAUSES:  # every series exists from the first scrape
    for _outcome in ("refilled", "deferred"):
        WAIT_REFILL_TOTAL.labels(_cause, _outcome)


def session_message(person: str) -> str:
    """What the person sees (run status + step error + inbox task)."""
    return (f"Phiên đăng nhập của anh/chị {person} đã hết hạn. Đăng nhập lại Portal/Cowork "
            "để quy trình chạy tiếp từ bước này.")


def bearer_claims(token: str | None) -> dict | None:
    """The UNVERIFIED payload of a JWT-shaped ``token`` (NO signature work: the gateway
    verifies — a liveness / tenant HINT only), ``None`` when unreadable."""
    parts = str(token or "").split(".")
    if len(parts) != 3:
        return None
    try:
        padded = parts[1] + "=" * (-len(parts[1]) % 4)
        claims = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")))
    except (ValueError, binascii.Error, UnicodeError):
        return None
    return claims if isinstance(claims, dict) else None


def bearer_expired(token: str | None, *, now: float | None = None,
                   skew: int = CLOCK_SKEW_S) -> bool:
    """``True`` when ``token`` is absent, or a JWT whose UNVERIFIED ``exp`` is at or before
    ``now + skew``. A token whose payload carries no readable ``exp`` (an opaque dev token)
    is not judged here (``False``) — the gateway's 401 is then the answer."""
    if not token:
        return True
    claims = bearer_claims(token)
    exp = claims.get("exp") if claims else None
    if not isinstance(exp, (int, float)) or isinstance(exp, bool):
        return False
    return float(exp) <= (time.time() if now is None else now) + skew


class PersonSessionExpired(McpCallError):
    """``person``'s bearer for this step is absent or expired — resolvable by THAT person
    signing in again. ``approval_id`` set ⇒ the approver slot of that approval;
    ``item_actor`` ⇒ ``person``'s own per-item slot (``item_actor_sso``). ``message`` replaces
    :func:`session_message` when the cause is known to need more than a reload (#2082).
    ``cause`` (#3070) = which sign-in clears the wait: :data:`BEARER_CAUSE` (any live bearer
    of that person) or :data:`BROKER_TOKEN_CAUSE` (only a new company sign-in)."""

    def __init__(self, person: str, *, approval_id: str | None = None,
                 item_actor: bool = False, message: str | None = None,
                 cause: str = BEARER_CAUSE) -> None:
        if cause not in WAIT_CAUSES:
            raise ValueError(f"unknown session wait cause: {cause!r}")
        super().__init__(message or session_message(person), reason="auth",
                         code=SESSION_EXPIRED_CODE)
        self.person, self.approval_id, self.item_actor = person, approval_id, item_actor
        self.cause = cause

    @property
    def wait_cause(self) -> str | None:
        """The ``human_tasks.wait_cause`` value this expiry parks with (NULL = bearer)."""
        return None if self.cause == BEARER_CAUSE else self.cause

    @property
    def source(self) -> str:
        """The wait source this expiry parks on (the slot the resumed step reads)."""
        return wait_source(self.approval_id, item_actor=self.person if self.item_actor else None)


def wait_source(approval_id: str | None = None, *, item_actor: str | None = None) -> str:
    """The park/resume key of a session wait (one definition, both sides)."""
    if item_actor and approval_id:
        raise ValueError("a session wait names either an approval or an item actor")
    if item_actor:
        return f"{WAIT_SOURCE}{_ACTOR_PART}{item_actor}"
    return f"{WAIT_SOURCE}{_APPROVER_PART}{approval_id}" if approval_id else WAIT_SOURCE


def is_session_wait(source: str | None) -> bool:
    text = str(source or "")
    return text == WAIT_SOURCE or text.startswith(
        (WAIT_SOURCE + _APPROVER_PART, WAIT_SOURCE + _ACTOR_PART))


def session_wait_actor(source: str | None) -> str | None:
    """The per-item acting person a session wait parks on (``:actor:<person>``, #2418) — the
    one who must sign in again, often NOT the person reading the chat (a chosen Monitor)."""
    text = str(source or "")
    prefix = WAIT_SOURCE + _ACTOR_PART
    return (text[len(prefix):].strip() or None) if text.startswith(prefix) else None


def wait_cause_of(wait: dict) -> str:
    """The cause of a pending wait row (``human_tasks.wait_cause``; NULL / absent ⇒ bearer)."""
    return BROKER_TOKEN_CAUSE if wait.get("wait_cause") == BROKER_TOKEN_CAUSE else BEARER_CAUSE


def waited_before(wait: dict, signed_in_at: float | None) -> bool:
    """Was ``wait`` already there when the person signed in (epoch seconds, ``None`` = not
    asked)? The two clocks (IdP, database) may differ by :data:`CLOCK_SKEW_S`."""
    began = wait.get("created_at")
    if signed_in_at is None or not hasattr(began, "timestamp"):
        return signed_in_at is None
    return began.timestamp() <= signed_in_at + CLOCK_SKEW_S


def _refill_one(conn, vault: Any, wait: dict, *, tenant_id: str, person: str,
                token: str) -> bool:
    """Write ``token`` into the slot ``wait``'s parked step reads, as that step reads it
    (the worker id the activity used, recorded on the wait). ``False`` = not entitled."""
    from .mcp_person_pat import approver_of
    from .mcp_user_token import store_actor_token, store_approver_token, store_user_token

    run_id, source = str(wait.get("run_id") or ""), str(wait.get("source_system") or "")
    worker_id = wait.get("worker_id") or None
    if not run_id:
        return False
    if source == WAIT_SOURCE:  # the runner's slot: the wait was assigned to the run's actor
        store_user_token(vault, tenant_id=tenant_id, run_id=run_id, token=token,
                         actor=person, worker_id=worker_id)
        return True
    if source.startswith(WAIT_SOURCE + _ACTOR_PART):  # item actor: ONLY that person's slot
        named = source[len(WAIT_SOURCE + _ACTOR_PART):]
        if not named or named != person or str(wait.get("assignee") or person) != person:
            return False
        store_actor_token(vault, tenant_id=tenant_id, run_id=run_id, person=person,
                          token=token, actor=person, worker_id=worker_id)
        return True
    approval_id = source[len(WAIT_SOURCE + _APPROVER_PART):]
    current = approver_of(conn, run_id=run_id, step_id=wait.get("step_id"))
    if (not current or str(current.get("approval_id")) != approval_id
            or str(current.get("decided_by")) != person):
        return False
    store_approver_token(vault, tenant_id=tenant_id, run_id=run_id, approval_id=approval_id,
                         token=token, actor=person, worker_id=worker_id)
    return True


def refill_waits(store: Any, conn, vault: Any, *, tenant_id: str, person: str,
                 token: str | None, home_tenant: str | None = None,
                 cause: str = BEARER_CAUSE, signed_in_at: float | None = None) -> list[str]:
    """``person`` presented a live ``token``: refill every session wait of ``cause`` assigned
    to them and return the wait sources to resume (the API signals them). A dead token, or
    no wait, refills nothing. Per-wait faults are logged, never raised (the login stands).

    ``cause`` (#3070) = what this sign-in can clear. The default (``GET /auth/me``: a live
    bearer, possibly of the SAME SSO session) refills :data:`BEARER_CAUSE` waits only — a
    :data:`BROKER_TOKEN_CAUSE` wait is left untouched (no slot written, no source returned,
    so no signal and no login wait consumed). The refresh-token handoff of a new company
    sign-in passes :data:`BROKER_TOKEN_CAUSE` and refills exactly those.

    ``signed_in_at`` (#3310) = when that sign-in happened: a wait that began AFTER it is left
    alone (:func:`waited_before`), because this very sign-in is what the gateway refused.

    ``home_tenant`` = the tenant the person signed in to. A wait in ANOTHER tenant is
    refilled only while the person holds a live grant there (spec cross-tenant-staff R-6,
    read now — a revoked grant refills nothing)."""
    from ..session_resume import pending_login_waits

    if not person or not token or bearer_expired(token):
        return []
    if home_tenant and tenant_id != home_tenant:
        from ..workers.cross_tenant_staff import access
        if not access(conn, person_sub=person, target_tenant=tenant_id).active:
            return []
    waits = [w for w in pending_login_waits(store, tenant_id=tenant_id, assignee=person)
             if is_session_wait(w.get("source_system")) and waited_before(w, signed_in_at)]
    sources: list[str] = []
    for wait in waits:
        if (found := wait_cause_of(wait)) != cause:
            if found == BROKER_TOKEN_CAUSE:  # a bearer cannot clear it: stays parked
                WAIT_REFILL_TOTAL.labels(found, "deferred").inc()
            continue
        try:
            if _refill_one(conn, vault, wait, tenant_id=tenant_id, person=person, token=token):
                sources.append(str(wait["source_system"]))
                WAIT_REFILL_TOTAL.labels(cause, "refilled").inc()
        except Exception as exc:  # noqa: BLE001 - one run must not block the others
            logger.warning("session refill failed (run=%s): %s", wait.get("run_id"),
                           type(exc).__name__)
    return sorted(set(sources))


__all__ = [
    "BEARER_CAUSE",
    "BROKER_TOKEN_CAUSE",
    "CLOCK_SKEW_S",
    "LOGIN_PATH",
    "SESSION_EXPIRED_CODE",
    "WAIT_CAUSES",
    "WAIT_REFILL_TOTAL",
    "WAIT_SOURCE",
    "PersonSessionExpired",
    "bearer_claims",
    "bearer_expired",
    "is_session_wait",
    "refill_waits",
    "session_message",
    "wait_cause_of",
    "wait_source",
    "waited_before",
]
