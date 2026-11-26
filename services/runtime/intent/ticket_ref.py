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

#2492 (playbook «Luồng 2 — chat»): a turn routed to a USE CASE the intake workflow hands
tickets to (its steps' ``allowed_targets``) that names exactly ONE ticket of the tenant goes
through the intake workflow too (:func:`reroute`) — so chat meets the same Monitor / data
gates as the Jira scanner, never a use case run on its own. Data, not a per-use-case ``if``.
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


def find_one(text: str, derive: Derive, hosts: frozenset[str]) -> str | None:
    """The ONE ticket key a free-text turn names (pure): every whitespace token is read by
    :func:`match` (trailing punctuation stripped); exactly one distinct key ⇒ that key."""
    keys = set()
    for raw in (text or "").split():
        token = raw.strip(".,;:!?()[]{}<>«»\"'")
        key = match(token, derive, hosts) if token else None
        if key:
            keys.add(key)
    return next(iter(keys)) if len(keys) == 1 else None


def _intake_targets(definition: Mapping[str, Any]) -> frozenset[str]:
    """Workflow ids the intake workflow may hand a ticket to (its steps' allowed_targets).

    The STORED definition is the compiled one (``loader.published_definition``): a
    ``workflow_handoff`` usage is a ``handoff`` step whose list sits in ``inputs`` — the
    pack's ``params`` are gone once the seed embedded the skill. Both shapes are read."""
    out: set[str] = set()
    for step in (definition or {}).get("steps") or ():
        if not isinstance(step, Mapping):
            continue
        for where in (step.get("inputs"), step.get("params")):
            targets = where.get("allowed_targets") if isinstance(where, Mapping) else None
            if isinstance(targets, (list, tuple)):
                out.update(str(t) for t in targets)
    return frozenset(out)


def _base(workflow_id: str) -> str:
    return str(workflow_id or "").split(".", 1)[0]


def _family(workflow_id: str) -> str:
    """``wf_ams_w1_01`` → ``wf_ams_w1_``: the stem the intake shares with its own sibling
    workflows (W1-02, W1-04), which it also hands to but which are no use case."""
    base = _base(workflow_id)
    stem = base.rstrip("0123456789")
    return stem if stem != base else base + "."


def reroute(conn: Any, *, tenant_id: str, text: str, target: str) -> ContextCandidate | None:
    """#2492: the intake candidate for a turn routed to ``target`` (``workflow:<id>``) when
    the intake workflow hands tickets to that use case and the turn names exactly one ticket
    of the tenant; else ``None`` (feature off, another kind of label, the intake itself, a
    workflow it does not route to, no / two tickets) — the turn routes as before."""
    target = str(target or "")
    if target and ":" not in target:
        target = f"workflow:{target}"  # a bare workflow id (some callers pass plan.target)
    if conn is None or not target.startswith("workflow:"):
        return None
    from . import config as intent_config

    workflow_id = intent_config.ticket_intake_workflow(tenant_id)
    if workflow_id is None:
        return None
    wanted = _base(target.split(":", 1)[1])
    if wanted == _base(workflow_id):
        return None
    from services.runtime.ai.surface_cowork import workflow_context

    family = _family(workflow_id)  # the intake's own siblings (W1-02 …) are not use cases
    targets = {_base(t) for t in _intake_targets(
        (workflow_context(conn, workflow_id, tenant_id) or {}).get("definition") or {})
        if not _base(t).startswith(family)}
    if wanted not in targets:
        return None
    found = _named_ticket(conn, tenant_id=tenant_id, text=text, workflow_id=workflow_id)
    if found is not None:
        logger.info("ticket ref: a ticket for %s goes through %s (#2492)", wanted, workflow_id)
    return found


def _named_ticket(conn: Any, *, tenant_id: str, text: str,
                  workflow_id: str) -> ContextCandidate | None:
    """The intake candidate when ``text`` names exactly ONE ticket of the tenant (the intake's
    one ``into`` declaration: its projects, its link hosts); else ``None``."""
    from . import config as intent_config
    from .slot_derive import declared

    label = f"workflow:{workflow_id}"
    into = [(name, raw) for name, raw in declared(conn, label, tenant_id=tenant_id).items()
            if isinstance(raw, Mapping) and raw.get("into")]
    if len(into) != 1:
        return None
    name, raw = into[0]
    try:
        derive = parse(raw)
    except DeriveSpecError as exc:  # refused at seed time; never a guess here
        logger.error("ticket ref: %s of %s is malformed (%s)", name, label, exc)
        return None
    key = find_one(text, derive, intent_config.derive_hosts(tenant_id, derive.hosts_config))
    if key is None:
        return None
    return ContextCandidate(label=label, title=label, inputs={name: {derive.into: key}})


def intake(conn: Any, *, tenant_id: str, text: str) -> ContextCandidate | None:
    """#2507: the intake candidate for a free-text turn that names exactly one ticket of the
    tenant, whatever use case it is about — for a turn Stage A could not settle (it asked which
    work), so the intake workflow reads the ticket and routes it (playbook «Luồng 2 — chat»).
    ``None`` when the feature is off or the turn names no / two tickets."""
    if conn is None:
        return None
    from . import config as intent_config

    workflow_id = intent_config.ticket_intake_workflow(tenant_id)
    if workflow_id is None:
        return None
    found = _named_ticket(conn, tenant_id=tenant_id, text=text, workflow_id=workflow_id)
    if found is not None:
        logger.info("ticket ref: a ticket on an unsettled turn goes through %s (#2507)", workflow_id)
    return found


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


__all__ = ["candidate", "find_one", "intake", "match", "propose", "reroute"]
