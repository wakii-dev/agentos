"""Declared triggers of a workflow — where they live and how they are named (pure).

Durable home (factory T-1/T-5, stage-0c-wire): a pack workflow's ARMABLE triggers
(``schedule``, ``ticket``) are copied by the loader into its definition under
:data:`DEFINITION_KEY`, so they are versioned with the definition
(``workflows.definition_json`` + the immutable ``workflow_versions`` row) — a later
publish, an unarchive or a worker restart re-derives the armed state from the DB,
never from the pack file (rules §5.1). ``chat`` needs no arming and ``handoff`` is
declared by the CALLING workflow's step, so neither is stored here (no hash churn for
packs that declare only those).

The materialised state lives in the existing tables: ``trigger_cursor`` (ticket) and
``workflow_schedules`` (schedule) — see :mod:`.arming`.

Naming: the ``i``-th trigger of a kind is ``trigger_id = "<kind><i>"``; a ticket
trigger's cursor key is ``"<workflow_id>#<trigger_id>"`` (``ticket_poll.trigger_key``)
and its OWN skill usage for owner credentials is ``"trigger:<trigger_id>"`` (B's rule:
the credential is registered on the exact usage — the poll never borrows a step's).
No DB, no I/O, no Temporal import.
"""
from __future__ import annotations

import copy
from typing import Any

#: Kinds that need arming (a Temporal Schedule); the only kinds stored in the definition.
ARMABLE_KINDS: tuple[str, ...] = ("schedule", "ticket")
#: Key of the declared armable triggers inside a workflow definition.
DEFINITION_KEY = "triggers"
#: ``usage_id`` prefix of a trigger's own skill usage (``skill_credential_bindings``).
USAGE_PREFIX = "trigger:"


def armable(triggers: Any) -> list[dict[str, Any]]:
    """The schedule/ticket triggers of a pack workflow's ``triggers[]`` (deep copies)."""
    return [copy.deepcopy(t) for t in triggers or []
            if isinstance(t, dict) and t.get("kind") in ARMABLE_KINDS]


def definition_triggers(definition: Any) -> list[tuple[str, dict[str, Any]]]:
    """``[(trigger_id, trigger)]`` declared in ``definition`` — per-kind index ids."""
    out: list[tuple[str, dict[str, Any]]] = []
    seen: dict[str, int] = {}
    raw = (definition or {}).get(DEFINITION_KEY) if isinstance(definition, dict) else None
    for trigger in raw or []:
        kind = trigger.get("kind") if isinstance(trigger, dict) else None
        if kind not in ARMABLE_KINDS:
            continue
        index = seen.get(kind, 0)
        seen[kind] = index + 1
        out.append((f"{kind}{index}", trigger))
    return out


def usage_id(trigger_id: str) -> str:
    return f"{USAGE_PREFIX}{trigger_id}"


def is_trigger_usage(usage: str | None) -> bool:
    return str(usage or "").startswith(USAGE_PREFIX)


def trigger_id_of_key(trigger_key: str) -> str:
    """``"<workflow_id>#ticket0"`` → ``"ticket0"``."""
    return str(trigger_key).rsplit("#", 1)[-1]


def trigger_usages(definition: Any) -> list[dict[str, Any]]:
    """The owner-credential usages of the declared ticket triggers (a schedule calls no
    tool itself — its run's steps use their own usages): ``[{usage_id, server_key,
    skill_id: None, trigger_id, label}]``."""
    return [{"usage_id": usage_id(tid), "server_key": str(t.get("server") or ""),
             "skill_id": None, "trigger_id": tid,
             "label": f"quét ticket {t.get('tool') or ''}".strip()}
            for tid, t in definition_triggers(definition) if t.get("kind") == "ticket"]


__all__ = ["ARMABLE_KINDS", "DEFINITION_KEY", "USAGE_PREFIX", "armable",
           "definition_triggers", "is_trigger_usage", "trigger_id_of_key",
           "trigger_usages", "usage_id"]
