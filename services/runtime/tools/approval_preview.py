"""What approving a card will do: the planned writes shown to the approver.

Harness component (rules.md §0): **Governance** (the human sees the consequence before
deciding). Built from the same resolved candidates as the egress bindings, so it needs no
per-workflow text. Display only: the gate on what is sent stays ``mcp_egress_guard``.
"""
from __future__ import annotations

from typing import Any

PLANNED_KEY = "planned_actions"
#: Longest argument value kept on the card.
MAX_VALUE_CHARS = 1000
_KEY_ARGS = ("issue_key", "key", "ticket_key")
_ACTOR_BY_STRATEGY = {"skill_owner_secret": "owner", "approver_pat": "approver",
                      "runner_pat": "runner", "user": "runner",
                      "client_credentials": "service"}


def _text(value: Any) -> str:
    text = value if isinstance(value, str) else repr(value)
    return text[:MAX_VALUE_CHARS]


def describe_action(candidate: dict[str, Any], *, strategy: str | None, owner: str,
                    runner: str, browse_url: str) -> dict[str, Any]:
    """One card row (pure): tool, arguments, whose credential, ticket link."""
    arguments = candidate.get("arguments") or {}
    actor = _ACTOR_BY_STRATEGY.get(str(strategy), "unknown")
    key = next((str(arguments[k]) for k in _KEY_ARGS if arguments.get(k)), "")
    link = browse_url.replace("{key}", key) if key and "{key}" in browse_url else ""
    return {"step_id": str(candidate.get("step_id") or ""), "server": candidate.get("server"),
            "tool": candidate.get("tool"), "conditional": bool(candidate.get("conditional")),
            "arguments": {str(k): _text(v) for k, v in arguments.items()},
            "actor": actor, "actor_name": {"owner": owner, "runner": runner}.get(actor, ""),
            "ticket": key, "ticket_url": link}


def planned_actions(store: Any, run_id: str, candidates: list[dict]) -> list[dict[str, Any]]:
    """The card rows of ``run_id`` (the run's workflow decides each server's strategy)."""
    from services.api.config_integrations import get_ticket_browse_url

    from ..triggers.targets import worker_owner
    from .mcp_credentials_resolve import usage_strategies

    run = store.get_run(run_id) or {}
    workflow_id, tenant_id = str(run.get("workflow_id") or ""), str(run.get("tenant_id") or "")
    with store._conn() as conn:
        strategies = usage_strategies(conn, tenant_id=tenant_id, workflow_id=workflow_id)
    owner = worker_owner(store, workflow_id)
    browse = get_ticket_browse_url()
    return [describe_action(c, strategy=strategies.get(str(c.get("server"))), owner=owner,
                            runner=str(run.get("initiator") or ""), browse_url=browse)
            for c in candidates]
