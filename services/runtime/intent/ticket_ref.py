"""A chat turn that is ONLY a ticket key or ONE ticket link → the configured workflow
(#2201, spec ams-use-case-contract R-8).

"FADS-52331" or "https://<jira>/browse/FADS-52331" said alone is no question for the KB
and no words for the kNN router: it names a ticket. Code (no model) recognises it and
offers the tenant's ``intent.ticket_intake_workflow`` (:func:`.config.
ticket_intake_workflow`) as the turn's :class:`.turn_context.ContextCandidate`, with the
key in that workflow's OBJECT input (``{<input>: {<field>: key}}``). The gateway then checks
RBAC (a workflow the person may not run is refused) and S4 verifies the key as the person
(:mod:`.slot_derive_into`). One source for every rule — the target's own
``x-agentos-derive`` declaration with ``into`` (read by :func:`.slot_derive.declared`):

* a link counts only on a host ``intent.derive_hosts.<from_url.hosts_config>`` allows and
  through the declared ``from_url.path`` (:func:`.slot_derive.link_bindings`, the one link
  parser);
* a bare key counts only when its prefix is one of the declaration's ``projects`` ("INC-08"
  is a use-case code, not a ticket of the tenant).

Anything else — words around the key, two keys, a foreign host, no configured workflow, no
``into`` declaration — gives ``None``: the turn routes as before. Harness: **Context**.
"""
from __future__ import annotations

import logging
import re
from typing import Any, Callable, Mapping

from .slot_derive_spec import Derive, DeriveSpecError, parse
from .turn_context import ContextCandidate

logger = logging.getLogger("agentos.runtime.intent.ticket_ref")

#: A ticket key: ``<PREFIX>-<number>`` (the prefix grammar of ``x-agentos-derive.projects``).
_KEY = re.compile(r"(?P<prefix>[A-Z][A-Z0-9_]*)-[0-9]+")


def match(text: str, derive: Derive, hosts: frozenset[str]) -> str | None:
    """The ticket key ``text`` is (pure), or ``None``. ``text`` must be ONE token: a key
    whose prefix is in ``derive.projects``, or a link the declaration reads a key from."""
    token = (text or "").strip()
    if not token or any(c.isspace() for c in token):
        return None
    if "://" in token:
        from .slot_derive import link_bindings

        bound = link_bindings(token, derive, hosts) or {}
        key = bound.get("value", "")
        return key if _KEY.fullmatch(key) else None
    found = _KEY.fullmatch(token)
    return token if found and found.group("prefix") in derive.projects else None


def candidate(text: str, *, label: str, declarations: Mapping[str, Any],
              hosts_of: Callable[[str], frozenset[str]]) -> ContextCandidate | None:
    """The :class:`ContextCandidate` for ``label`` when ``text`` is a ticket of it (pure
    apart from ``hosts_of``). Exactly one input must declare ``into`` — else ``None``."""
    into: list[tuple[str, Derive]] = []
    for name, raw in declarations.items():
        if isinstance(raw, Mapping) and raw.get("into"):
            try:
                into.append((name, parse(raw)))
            except DeriveSpecError as exc:  # refused at seed time; never a guess here
                logger.error("ticket ref: %s of %s is malformed (%s)", name, label, exc)
                return None
    if len(into) != 1:
        return None
    name, derive = into[0]
    key = match(text, derive, hosts_of(derive.hosts_config))
    if key is None:
        return None
    return ContextCandidate(label=label, title=label, inputs={name: {derive.into: key}})


def propose(conn: Any, *, tenant_id: str, text: str) -> ContextCandidate | None:
    """The candidate for this tenant's configured workflow, or ``None`` (feature off, not
    one token, not a ticket). A one-token turn costs one Settings read + one row read."""
    token = (text or "").strip()
    if not token or any(c.isspace() for c in token) or conn is None:
        return None
    from . import config as intent_config
    from .slot_derive import declared

    workflow_id = intent_config.ticket_intake_workflow(tenant_id)
    if workflow_id is None:
        return None
    label = f"workflow:{workflow_id}"
    declarations = declared(conn, label, tenant_id=tenant_id)
    return candidate(token, label=label, declarations=declarations,
                     hosts_of=lambda name: intent_config.derive_hosts(tenant_id, name))


__all__ = ["candidate", "match", "propose"]
