"""Recording readiness of machine steps — the publish door (factory S3i-gen).

Harness component (rules §0): **Governance** (a fail-closed gate on the ONE writer of
``status='published'``, ``workflow_versions.published.set_published``).

A machine step that replays a recorded flow (``activity: edge_dispatch``, ``kind:
replay_web`` — ``ai/device_step``) needs the ``recording_id`` of a recording made in a REAL
user session on that system. The pack generator never invents one: it emits the step with
``recording.required`` and no id, and the workflow installs as ``tested``. Publishing such a
definition would only fail later, at the first run, deep in ``edge_dispatch``
(``_replay_material``) — so this hook refuses it at the door, naming the step and the
system, until the owner binds a recording (overlay ``steps.<id>.inputs.recording_id``).

``pack_lint`` (``recording``) applies the same rule offline (:func:`unbound_recording_steps`
— one rule, two doors). Nothing here reads a recording or touches the DB.
"""
from __future__ import annotations

import json
from typing import Any

#: The hook name on ``set_published`` and the ``PublishRefused.reason`` it raises.
HOOK_NAME = "device_recording"
#: The activity + job kind of a machine step that replays a recording.
EDGE_ACTIVITY, REPLAY_KIND = "edge_dispatch", "replay_web"


def unbound_recording_steps(definition: Any) -> list[tuple[str, str]]:
    """``[(step id, reason)]`` of every replay machine step with no ``recording_id``."""
    if isinstance(definition, str):
        try:
            definition = json.loads(definition)
        except ValueError:
            return []
    if not isinstance(definition, dict):
        return []
    out = []
    for step in definition.get("steps") or []:
        inputs = step.get("inputs") or {}
        if step.get("activity") != EDGE_ACTIVITY or inputs.get("kind") != REPLAY_KIND:
            continue
        rid = inputs.get("recording_id")
        if not (isinstance(rid, str) and rid.strip()):
            declared = step.get("recording") or {}
            out.append((str(step.get("id")), str(declared.get("reason") or
                        f"bước trên máy '{step.get('title') or step.get('id')}' chưa gắn bản ghi")))
    return out


def _publish_hook(cur: Any, ctx: Any) -> None:
    """``set_published`` pre-publish hook (module doc). Reads the definition the caller is
    publishing (or the row the caller just wrote, through its cursor)."""
    from ..workflow_versions.publish import PublishRefused

    definition = ctx.definition
    if definition is None:
        if ctx.version_id:
            cur.execute("SELECT definition_json FROM workflow_versions WHERE id = %s",
                        (ctx.version_id,))
        else:
            cur.execute("SELECT definition_json FROM workflows WHERE id = %s "
                        "AND tenant_id IS NOT DISTINCT FROM %s",
                        (ctx.workflow_id, ctx.tenant_id))
        row = cur.fetchone()
        definition = (row[next(iter(row))] if isinstance(row, dict) else row[0]) if row else None
    unbound = unbound_recording_steps(definition)
    if unbound:
        raise PublishRefused(HOOK_NAME, " ".join(
            f"Quy trình {ctx.workflow_id}: bước {sid} — {reason}" for sid, reason in unbound))


def _register() -> None:
    from ..workflow_versions.published import register_pre_publish_hook

    register_pre_publish_hook(HOOK_NAME, _publish_hook)


_register()

__all__ = ["HOOK_NAME", "unbound_recording_steps"]
