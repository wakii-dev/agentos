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


#: A proposal op whose step was never taught carries this placeholder, not a recording.
PENDING_RECORDING_PREFIX = "rec_pending_"


def _bound_recording(op: dict) -> str:
    """The real recording an op is bound to, or ``""`` (none / a pending placeholder)."""
    bound = str((op.get("params") or {}).get("recording_id") or "").strip()
    return "" if bound.startswith(PENDING_RECORDING_PREFIX) else bound


def _fresh_pass(skill: dict, op: dict, connection: Any, *, store: Any, tenant_id: str,
                teach_session_id: str, need_file: bool) -> tuple[str, dict | None]:
    """``(status, row)`` — THE evidence rule of a machine step (R-10): the newest PASSING
    test replay of this step, of its bound recording (when one is bound), at the
    recording's CURRENT version and parameter-schema hash. ``row`` is that replay, else
    ``None`` with ``status`` ``missing`` (no pass at all) or ``stale`` (only passes of an
    older version / schema). ``need_file``: a download step's pass must carry its file."""
    from ..devices.replay_test import param_schema_hash, recording_facts

    # Evidence of THIS step's recording only: after a re-record the step points at a new
    # recording, and a pass of the previous one proves nothing about it (T-11 lane). A
    # still-pending placeholder (``rec_pending_…``) names no recording yet.
    bound = _bound_recording(op)
    rows = store._fetchall(  # noqa: SLF001
        connection,
        "SELECT test_replay_id, recording_id, recording_version, param_schema_hash, "
        "object_key FROM edge_test_replays WHERE tenant_id = ? AND teach_session_id = ? "
        "AND step_key = ? AND verdict = 'pass' AND (? = '' OR recording_id = ?) "
        "ORDER BY created_at DESC LIMIT ?",
        (tenant_id, teach_session_id, _step_key(skill), bound, bound, _CANDIDATES))
    status = "missing"
    for row in (dict(r) for r in rows):
        facts = recording_facts(store, connection, tenant_id=tenant_id,
                                recording_id=row["recording_id"])
        fresh = (facts is not None and int(facts["version"]) == int(row["recording_version"])
                 and row.get("param_schema_hash") == param_schema_hash(facts["config"]))
        if fresh and (row.get("object_key") or not need_file):
            return "pass", row
        status = "stale"
    return status, None


def device_evidence(skill: dict, *, store: Any, tenant_id: str | None,
                    teach_session_id: str | None) -> tuple[dict, dict | None]:
    """``({op_id: frame}, evidence)`` for a skill with a device-recording op.

    ``evidence`` is ``None`` for a skill without one; else ``{"status": "pass",
    "test_replay_id"}`` when a fresh PASS exists, or ``{"status": "missing"|"stale"}``.
    A download (``fetch``) feeds its file to the op; a recorded form submit (``tool_call``,
    MCP R-8) has no file — its pass (stopped at the submit point) is evidence only, so the
    Portal gate (``teachDraftModel.deviceEvidenceProblem``) sees the same verdict activate
    does (``device_step_readiness``).
    """
    from .device_step import device_recording_ops, is_device_recording_fetch_op

    ops = device_recording_ops(skill.get("skill_spec"))
    if not ops:
        return {}, None
    if store is None or not tenant_id or not teach_session_id:
        return {}, {"status": "missing"}
    downloads = is_device_recording_fetch_op(ops[0])
    with store._conn() as connection:  # noqa: SLF001
        status, chosen = _fresh_pass(skill, ops[0], connection, store=store,
                                     tenant_id=tenant_id, teach_session_id=teach_session_id,
                                     need_file=downloads)
    if chosen is None:
        return {}, {"status": status}
    if not downloads:
        return {}, {"status": "pass", "test_replay_id": chosen["test_replay_id"]}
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


#: Recording statuses a run refuses to replay (``replay_payload._UNUSABLE_STATUSES``).
_UNUSABLE = frozenset({"archived", "needs_rerecord"})
#: The LIVE version of its skill (platform-provisioned, or explicitly promoted): it is
#: what production already replays, not a teaching draft — its proof is that adoption.
_LIVE = "active"


def device_step_readiness(skill: dict, *, store: Any, tenant_id: str,
                          teach_session_id: str) -> dict | None:
    """Is a machine step (download OR recorded form submit) ready for a REAL run? (TD-1925)

    ``None`` for a skill with no device-recording op; else ``{"status": …}``:

    * ``unrecorded`` — no real recording bound (``rec_pending_…``), or the bound one is
      gone / retired / flagged broken / empty: the run would fail ``recording_missing``;
    * ``missing`` | ``stale`` — the same evidence rule the trial applies
      (:func:`_fresh_pass`): no fresh passing "Chạy thử bước này" of THIS recording;
    * ``pass`` — a fresh passing test replay (``test_replay_id``), or the recording is
      the skill's live (``active``) version.

    The activation gate (``services/api/_activate_device_readiness``) blocks on anything
    but ``pass``, so the refusal shows at activate — not at the first run.
    """
    from .device_step import device_recording_ops, is_device_recording_fetch_op

    ops = device_recording_ops(skill.get("skill_spec"))
    if not ops:
        return None
    bound = _bound_recording(ops[0])
    if not bound:
        return {"status": "unrecorded"}
    from ..devices.replay_test import recording_facts

    with store._conn() as connection:  # noqa: SLF001
        facts = recording_facts(store, connection, tenant_id=tenant_id, recording_id=bound)
        if facts is None or facts["status"] in _UNUSABLE or not facts["steps"]:
            return {"status": "unrecorded"}
        if facts["status"] == _LIVE:
            return {"status": "pass", "recording_id": bound}
        status, chosen = _fresh_pass(skill, ops[0], connection, store=store,
                                     tenant_id=tenant_id, teach_session_id=teach_session_id,
                                     need_file=is_device_recording_fetch_op(ops[0]))
    if chosen is None:
        return {"status": status}
    return {"status": "pass", "test_replay_id": chosen["test_replay_id"]}


__all__ = ["PENDING_RECORDING_PREFIX", "device_evidence", "device_step_readiness"]
