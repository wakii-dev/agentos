"""What approving a card will do: the planned writes shown to the approver.

Harness component (rules.md §0): **Governance** (the human sees the consequence before
deciding). Built from the same resolved candidates as the egress bindings, so it needs no
per-workflow text. Display only: the gate on what is sent stays ``mcp_egress_guard``.
"""
from __future__ import annotations

import re
from typing import Any

from ..object_refs import SCHEMES

PLANNED_KEY = "planned_actions"
#: Longest argument value kept on the card.
MAX_VALUE_CHARS = 1000
_KEY_ARGS = ("issue_key", "key", "ticket_key")
#: A platform object ref in any argument (AD-34): its key never reaches the card.
_OBJECT_REF = re.compile("(?:" + "|".join(SCHEMES) + r")[^\s'\"]+")
REF_MASK = "(tệp của nền tảng)"
#: The card row of a declared file argument, whatever the tool calls that field on the wire.
FILE_ROW = "file"
_ACTOR_BY_STRATEGY = {"skill_owner_secret": "owner", "approver_pat": "approver",
                      "runner_pat": "runner", "user": "runner",
                      "client_credentials": "service", "item_actor_pat": "item",
                      "item_actor_sso": "item"}


def _text(value: Any) -> str:
    text = value if isinstance(value, str) else repr(value)
    return _OBJECT_REF.sub(REF_MASK, text)[:MAX_VALUE_CHARS]


def describe_action(candidate: dict[str, Any], *, strategy: str | None, owner: str,
                    runner: str, browse_url: str,
                    files: dict[str, str] | None = None) -> dict[str, Any]:
    """One card row (pure): tool, arguments, whose credential, ticket link. ``files`` =
    ``mcp_file_input.describe_file_inputs``: a file shows its name and size, not its ref."""
    files = files or {}
    arguments = candidate.get("arguments") or {}
    actor = _ACTOR_BY_STRATEGY.get(str(strategy), "unknown")
    key = next((str(arguments[k]) for k in _KEY_ARGS if arguments.get(k)), "")
    link = browse_url.replace("{key}", key) if key and "{key}" in browse_url else ""
    return {"step_id": str(candidate.get("step_id") or ""), "server": candidate.get("server"),
            "tool": candidate.get("tool"), "conditional": bool(candidate.get("conditional")),
            "arguments": {FILE_ROW if k in files else str(k): files.get(k) or _text(v)
                          for k, v in arguments.items()},
            "actor": actor,
            "actor_name": {"owner": owner, "runner": runner,
                           "item": _item_actor_name(candidate)}.get(actor, ""),
            "ticket": key, "ticket_url": link}


def _item_actor_name(candidate: dict[str, Any]) -> str:
    """Who a per-item write is attributed to (``item_actor_pat``): the AgentOS username the
    item's reference names (an email ⇒ ``directory_subject.subject_of``), shown with the
    reference when they differ; the bare reference when the directory cannot say — the
    call itself fails closed then (spec ams-w1-03-monitor-pat-auto R-10/R-11)."""
    ref = str(candidate.get("actor") or "").strip()
    if not ref:
        return ""
    from ..directory_subject import subject_of
    from ..keycloak_client import DirectoryUnavailableError

    try:
        sub = subject_of(ref)
    except DirectoryUnavailableError:
        sub = None
    return ref if not sub or sub == ref else f"{sub} ({ref})"


def planned_actions(store: Any, run_id: str, candidates: list[dict]) -> list[dict[str, Any]]:
    """The card rows of ``run_id`` (the run's workflow decides each server's strategy)."""
    from services.api.config_integrations import get_ticket_browse_url

    from ..triggers.targets import worker_owner
    from .mcp_credentials_resolve import usage_strategies
    from .mcp_file_input import describe_file_inputs

    run = store.get_run(run_id) or {}
    workflow_id, tenant_id = str(run.get("workflow_id") or ""), str(run.get("tenant_id") or "")
    with store._conn() as conn:
        strategies = usage_strategies(conn, tenant_id=tenant_id, workflow_id=workflow_id)
        executors = {i: _bound_executor(conn, tenant_id=tenant_id, workflow_id=workflow_id,
                                        candidate=c) for i, c in enumerate(candidates)
                     if strategies.get(str(c.get("server"))) == "skill_owner_secret"}
        files = [describe_file_inputs(conn, tenant_id=tenant_id, server_key=str(c.get("server")),
                                      tool_name=str(c.get("tool")),
                                      arguments=c.get("arguments") or {}, run_id=run_id)
                 for c in candidates]
    owner = worker_owner(store, workflow_id)
    browse = get_ticket_browse_url()
    return [describe_action(c, strategy=strategies.get(str(c.get("server"))),
                            owner=executors.get(i) or owner,
                            runner=str(run.get("initiator") or ""), browse_url=browse,
                            files=files[i])
            for i, c in enumerate(candidates)]


def _bound_executor(conn: Any, *, tenant_id: str, workflow_id: str,
                    candidate: dict) -> str | None:
    """Whose credential a ``skill_owner_secret`` row will present: the bound credential's
    owner — the workflow owner, or the admin who bound their own (spec
    approver-executor-split R-11/R-5) — read through THE resolver the call uses. ``None``
    when the usage is not bound yet (the run refuses it at call time; the card then names
    the workflow owner, who must bind it)."""
    from .mcp_credentials_resolve import CredentialUnavailable, resolve_owner_credential

    try:
        return resolve_owner_credential(
            conn, tenant_id=tenant_id, server_key=str(candidate.get("server") or ""),
            usage_id=str(candidate.get("step_id") or "") or None,
            workflow_id=workflow_id or None).owner_sub
    except CredentialUnavailable:
        return None
