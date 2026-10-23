"""A machine step's trial evidence = its last PASSING test replay (spec
teach-recorded-workflow-e2e R-10 / D-9). Split from ``trial_runner`` (size budget).

Harness mapping (rules §0): **Validation** — the trial of a skill whose data is
downloaded on the person's machine cannot replay that machine from the server. Its
real evidence is the ``edge_test_replays`` row the person produced with "Chạy thử"
(R-6): verdict ``pass``, the SAME recording version AND the same parameter-schema hash
as now. Anything else is no evidence — a re-recorded or re-parameterised step must be
tested again (``stale``), and the node then runs honestly ``simulated`` (the fetch op
fail-closes), which the activation gate already refuses.

The evidence file feeds the skill's device fetch op (``fetch_data[op_id]``) through the
canonical reader (``load_device_table`` → ``load_download_frame`` → ``csv_io``), so the
server-side ops of that skill — and every skill after it — run on the real table.
A map step: one passing row is enough here; the other rows are checked by the first
real run (stated on the card, D-9).
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("agentos.ai.trial_device_evidence")

#: How many recent passing replays of one step are considered (newest first).
_CANDIDATES = 10


def _step_key(skill: dict) -> str:
    draft = skill.get("config_draft") if isinstance(skill.get("config_draft"), dict) else {}
    spec = skill.get("skill_spec") if isinstance(skill.get("skill_spec"), dict) else {}
    return str(draft.get("step_key") or skill.get("id") or spec.get("skill_id") or "")


def device_evidence(skill: dict, *, store: Any, tenant_id: str | None,
                    teach_session_id: str | None) -> tuple[dict, dict | None]:
    """``({op_id: frame}, evidence)`` for a skill with a device-recording fetch op.

    ``evidence`` is ``None`` for a skill without one; else ``{"status": "pass",
    "test_replay_id"}`` when a fresh PASS fed the op, or ``{"status": "missing"|"stale"}``.
    """
    from .device_step import device_fetch_ops

    ops = device_fetch_ops(skill.get("skill_spec"))
    if not ops:
        return {}, None
    if store is None or not tenant_id or not teach_session_id:
        return {}, {"status": "missing"}
    from ..devices.replay_test import param_schema_hash, recording_facts

    status = "missing"
    # Evidence of THIS step's recording only: after a re-record the step points at a new
    # recording, and a pass of the previous one proves nothing about it (T-11 lane). A
    # still-pending placeholder (``rec_pending_…``) names no recording yet.
    bound = str((ops[0].get("params") or {}).get("recording_id") or "")
    only_bound = bool(bound) and not bound.startswith("rec_pending_")
    with store._conn() as connection:  # noqa: SLF001
        rows = store._fetchall(  # noqa: SLF001
            connection,
            "SELECT test_replay_id, recording_id, recording_version, param_schema_hash, "
            "object_key FROM edge_test_replays WHERE tenant_id = ? AND teach_session_id = ? "
            "AND step_key = ? AND verdict = 'pass' AND (? = '' OR recording_id = ?) "
            "ORDER BY created_at DESC LIMIT ?",
            (tenant_id, teach_session_id, _step_key(skill), bound if only_bound else "",
             bound, _CANDIDATES))
        chosen = None
        for row in (dict(r) for r in rows):
            facts = recording_facts(store, connection, tenant_id=tenant_id,
                                    recording_id=row["recording_id"])
            fresh = (facts is not None and int(facts["version"]) == int(row["recording_version"])
                     and row.get("param_schema_hash") == param_schema_hash(facts["config"]))
            if fresh and row.get("object_key"):
                chosen = row
                break
            status = "stale"
    if chosen is None:
        return {}, {"status": status}
    from ..activities.device_download import load_device_table
    from ..operations.base import OperationError

    try:
        frame = load_device_table(store, chosen["object_key"], step_id=str(ops[0].get("id")))
    except OperationError as exc:  # the evidence file is gone/unreadable: no evidence
        logger.warning("trial evidence %s unreadable: %s", chosen["test_replay_id"], exc)
        return {}, {"status": "missing"}
    logger.info("trial uses test replay %s for step %s", chosen["test_replay_id"],
                _step_key(skill))
    return ({str(ops[0].get("id")): frame},
            {"status": "pass", "test_replay_id": chosen["test_replay_id"]})


__all__ = ["device_evidence"]
