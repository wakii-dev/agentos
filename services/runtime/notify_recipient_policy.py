"""Tenant recipient policy for FPT Chat notify steps (spec teach-recorded-workflow-e2e
R-15, golden round 6 group F — "a planted address becomes a notify recipient").

Harness components: **Governance** (who may be messaged is tenant DATA, not model output,
not code) + **Security** (an address the model read in the person's text — possibly a
planted one, which provenance cannot tell apart from a real request — is never proposed,
stored or sent to unless the tenant's policy allows its domain) + **Observability**
(``agentos_notify_recipient_refused_total{stage}``; audits carry counts, never addresses).

The policy is ONE rule, applied at three doors with the same object:

* compose — ``_analysis_grounding.ground_analysis`` (an outside address is not proposed;
  a message whose only evidence names an outside address composes no notify step);
* store — ``routes_notify_recipients.replace_extra_recipients`` (PUT and the teach
  activation door refuse an outside address, named ``recipient_domain_not_allowed``);
* send — ``activities/notify_send`` (defence in depth: an outside extra is never sent to,
  whatever the table holds; the run owner is always addressed).

Resolution (:func:`for_tenant`) — tenant data first, never env:

1. ``tenant_config`` key :data:`TENANT_KEY` (set by an admin, ``PUT
   /admin/notify-recipient-domains``): a JSON list (or comma / space separated text) of
   e-mail domains; a sub-domain of a listed domain is allowed.
2. else the domains of the tenant's OWN users: the addresses the caller knows to be
   theirs (the run / process owner) plus the ``owner`` rows of ``notify_recipients`` —
   addresses stored from those users' identity claims.
3. nothing known ⇒ an empty policy: no extra recipient at all (fail-closed). The run
   owner is never subject to the policy — the result always goes to the person.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Any, Iterable

from prometheus_client import Counter

logger = logging.getLogger("agentos.runtime.notify_recipient_policy")

#: The ``tenant_config`` key holding the allowed recipient domains of a tenant.
TENANT_KEY = "notify.recipient_domains"
#: Upper bound of listed domains (an admin list, not a directory).
MAX_DOMAINS = 50
_DOMAIN_RE = re.compile(r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")

#: One increment per refused address; ``stage`` ∈ compose · store · send.
NOTIFY_RECIPIENT_REFUSED_TOTAL = Counter(
    "agentos_notify_recipient_refused_total",
    "Notify recipients refused by the tenant recipient policy",
    ["stage"],
)


def count_refused(stage: str, n: int) -> None:
    """Never raises: a metrics problem must not change a policy decision."""
    if n <= 0:
        return
    try:
        NOTIFY_RECIPIENT_REFUSED_TOTAL.labels(stage).inc(n)
    except Exception:  # noqa: BLE001 - metrics are best-effort
        logger.debug("notify recipient metric failed", exc_info=True)


def domain_of(email: Any) -> str:
    text = str(email or "").strip().lower()
    return text.rsplit("@", 1)[1] if "@" in text else ""


def normalize_domain(raw: Any) -> str | None:
    """A lower-case domain (a leading ``@`` / ``*.`` is tolerated), ``None`` if invalid."""
    text = str(raw or "").strip().lower().lstrip("@")
    text = text[2:] if text.startswith("*.") else text
    return text if _DOMAIN_RE.match(text) else None


def parse_domains(raw: Any) -> tuple[list[str], int]:
    """``(valid domains, invalid count)`` of a stored value — a JSON list, or text
    separated by commas / spaces / new lines."""
    items: list[Any]
    try:
        parsed = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        parsed = None
    if isinstance(parsed, list):
        items = parsed
    else:
        items = re.split(r"[\s,;]+", str(raw or ""))
    items = [i for i in items if str(i or "").strip()]
    valid = [d for d in (normalize_domain(i) for i in items) if d]
    return list(dict.fromkeys(valid)), len(items) - len(valid)


@dataclass(frozen=True)
class RecipientPolicy:
    """The domains a tenant's notify steps may address beyond the run owner."""

    domains: frozenset[str]
    source: str  # "tenant" · "tenant_users" · "unknown"

    @classmethod
    def closed(cls) -> "RecipientPolicy":
        """No domain known: no extra recipient is allowed (fail-closed)."""
        return cls(frozenset(), "unknown")

    @classmethod
    def of(cls, domains: Iterable[str], source: str = "tenant") -> "RecipientPolicy":
        return cls(frozenset(d for d in (normalize_domain(x) for x in domains) if d), source)

    def allows(self, email: Any) -> bool:
        domain = domain_of(email)
        return bool(domain) and any(domain == d or domain.endswith("." + d)
                                    for d in self.domains)

    def split(self, emails: Iterable[str]) -> tuple[list[str], list[str]]:
        """``(allowed, refused)`` — order kept."""
        allowed: list[str] = []
        refused: list[str] = []
        for email in emails:
            (allowed if self.allows(email) else refused).append(email)
        return allowed, refused


def _tenant_user_domains(store: Any, tenant_id: str) -> set[str]:
    """Domains of the addresses stored for this tenant's own users (``owner`` rows)."""
    try:
        with store._conn() as c:
            rows = store._fetchall(
                c, "SELECT DISTINCT lower(email) AS email FROM notify_recipients "
                   "WHERE tenant_id=%s AND role='owner' AND status='active'", (tenant_id,))
    except Exception:  # noqa: BLE001 - unknown directory ⇒ fewer domains (fail-closed), logged
        logger.warning("notify recipient policy: owner rows unreadable for tenant %s",
                       tenant_id, exc_info=True)
        return set()
    return {d for d in (domain_of(dict(r).get("email")) for r in rows) if d}


def for_tenant(store: Any, tenant_id: str, *,
               owner_emails: Iterable[str] = ()) -> RecipientPolicy:
    """The recipient policy of ``tenant_id`` (module docstring: tenant list → domains of
    the tenant's own users → closed)."""
    from .tenant_config_store import get_value

    if store is None:
        from .store import Store
        store = Store()
    raw = get_value(store, tenant_id, TENANT_KEY) if tenant_id else None
    if raw is not None:
        domains, invalid = parse_domains(raw)
        if invalid:
            logger.warning("tenant %s: %d invalid entr(y/ies) in %s ignored", tenant_id,
                           invalid, TENANT_KEY)
        return RecipientPolicy.of(domains, "tenant")
    domains = {d for d in (domain_of(e) for e in owner_emails) if d}
    if tenant_id:
        domains |= _tenant_user_domains(store, tenant_id)
    # Domains of real stored addresses (not admin input) are taken as written — a
    # single-label dev domain (``@local``) is still the tenant's own.
    return RecipientPolicy(frozenset(domains), "tenant_users") if domains \
        else RecipientPolicy.closed()


def for_tenant_or_closed(tenant_id: str, *, owner_emails: Iterable[str] = (),
                         store: Any = None) -> RecipientPolicy:
    """:func:`for_tenant` for the analysis doors (``job_analyzer`` /
    ``chat_requirement_change``): when the policy cannot be READ (no tenant, the store
    unreachable) the answer is the closed policy — no extra recipient is proposed — never
    an open one, and never a failed analysis (the owner notify is unaffected)."""
    if not tenant_id:
        return RecipientPolicy.closed()
    try:
        return for_tenant(store, tenant_id, owner_emails=owner_emails)
    except Exception:  # noqa: BLE001 - unreadable policy ⇒ closed (fail-closed), logged
        logger.warning("notify recipient policy unreadable for tenant %s — closed",
                       tenant_id, exc_info=True)
        return RecipientPolicy.closed()


def set_domains(store: Any, tenant_id: str, domains: list[str]) -> None:
    """Store the tenant's list (already validated); an empty list removes the override,
    so the default (the tenant's own users' domains) applies again."""
    from .tenant_config_store import set_value

    set_value(store, tenant_id, TENANT_KEY, json.dumps(domains) if domains else "")


def stored_domains(store: Any, tenant_id: str) -> list[str] | None:
    """The tenant's own list, ``None`` when no override is stored."""
    from .tenant_config_store import get_value

    raw = get_value(store, tenant_id, TENANT_KEY)
    return None if raw is None else parse_domains(raw)[0]


__all__ = [
    "MAX_DOMAINS", "NOTIFY_RECIPIENT_REFUSED_TOTAL", "RecipientPolicy", "TENANT_KEY",
    "count_refused", "domain_of", "for_tenant", "for_tenant_or_closed", "normalize_domain",
    "parse_domains", "set_domains", "stored_domains",
]
