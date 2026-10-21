"""Compile a device-recording fetch op into a machine step (spec
``tax-reconciliation-onboarding`` R-5 / G-4).

Harness mapping (rules §0): **Orchestration** — the build seam that turns "this
skill reads its data by replaying a recording on the person's own machine" into
an executable ``edge_dispatch`` activity step.

Why a SECOND step and not a different step type
-----------------------------------------------
A ``fetch`` op with ``access_method == "device_recording"`` lives inside an
ordinary skill spec, next to the ops that clean the downloaded file. The skill
still runs as one ``ai_generated`` step through the interpreter, so its
transform / merge / reconcile ops and its declared outputs are untouched. What
cannot run inside the interpreter is the machine itself: a device job may wait
hours for a laptop or a captcha (``edge_dispatch`` parks with
``awaiting_device`` / ``awaiting_login`` and is retried by Temporal), and that
waiting has to be its own activity with its own retry policy, not a nested wait
inside ``run_skill_spec``.

So the build emits, for such a node ``<nid>``::

    <nid>__device   activity  edge_dispatch  {kind: replay_web, recording_id,
                                              dynamic_params, step_id, filename?}
    <nid>           ai_generated (unchanged) depends_on += <nid>__device,
                                              inputs._device_object_key =
                                                  ${<nid>__device.object_key}

and ``activities/device_download.py`` turns that object key into the fetch op's
table at run time (``fetch_data[op_id]``) — the same slot ``recording_fetch``
fills for a server-side replay.

The recording is referenced, never copied (R-5): the definition carries the
``recording_id`` and the step's fixed params; the steps are loaded from
``skill_recordings`` when the job is dispatched (``devices/replay_payload.py``).
One recording can therefore back several steps that differ only by params
(three tax codes, one portal recording).

R-8 (spec ``mcp-enablement``): the same recording path also SUBMITS a form. An ``action``
skill whose only op is ``tool_call`` with ``source="recording"`` compiles, under its own
id, to an ``edge_dispatch`` step that expects the form's read-back (``read_text`` steps)
instead of a file — see :func:`compile_device_action_step`.
"""
from __future__ import annotations

from typing import Any

from ..specs.fetch_sources import DEVICE_ACCESS_METHOD

#: Suffix of the machine step's id. A graph node that already carries the
#: resulting id is a build error (``spec_workflow`` checks), never a silent merge.
DEVICE_STEP_SUFFIX = "__device"

#: Engine input on the skill step that carries the machine step's object key.
#: ``_``-prefixed like ``_fetch_receipt``: wiring, not user data.
DEVICE_OBJECT_KEY_INPUT = "_device_object_key"

#: The job kind a recording replay runs as (``devices.jobs.JOB_KIND_VALUES``).
DEVICE_JOB_KIND = "replay_web"

#: A machine step parks on a person (closed laptop, captcha). Temporal's default
#: of 3 attempts is ~90 minutes of waiting, not enough for an overnight schedule
#: (``edge_dispatch`` module docstring, O-5); ``max_attempts: 0`` is unlimited and
#: the job's own ``timeout_at`` still bounds it.
DEVICE_RETRY_POLICY: dict[str, Any] = {
    "max_attempts": 0, "initial_interval_s": 60, "max_interval_s": 900,
}


#: R-8 — a recorded form submit is a WRITE: the action floor (``mcp_policy.ACTION_FLOOR_LEVEL``
#: L3). The machine job states it truthfully; a host whose policy pack caps below it refuses
#: the job by name (``level_exceeded``) instead of submitting un-approved on its own.
ACTION_JOB_LEVEL = 3
ACTION_SKILL_TYPE = "action"
#: ``edge_dispatch`` input: the job reports the form's read-back (a small JSON object of
#: ``read_text`` fields uploaded to the minted key) instead of a downloaded file.
EXPECT_RESULT = "result"
RESULT_FILENAME = "result.json"
RESULT_CONTENT_TYPE = "application/json"


def is_device_recording_fetch_op(op: Any) -> bool:
    """True for a fetch op replayed on the person's own machine."""
    if not isinstance(op, dict) or op.get("kind") != "fetch":
        return False
    params = op.get("params") or {}
    return (params.get("source") == "recording"
            and params.get("access_method") == DEVICE_ACCESS_METHOD)


def is_device_recording_action_op(op: Any) -> bool:
    """True for an ``action`` op that submits a web form by replaying a recording on the
    person's own machine (spec mcp-enablement R-8: ``tool_call`` + ``source="recording"``)."""
    if not isinstance(op, dict) or op.get("kind") != "tool_call":
        return False
    params = op.get("params") or {}
    return (params.get("source") == "recording"
            and params.get("access_method") == DEVICE_ACCESS_METHOD)


def is_device_recording_op(op: Any) -> bool:
    """Either side of a recording replayed on the person's machine: a download (fetch)
    or a form submit (action). ONE predicate for "this op needs a Cowork recording"."""
    return is_device_recording_fetch_op(op) or is_device_recording_action_op(op)


def device_fetch_ops(spec: dict | None) -> list[dict]:
    """Every device-recording fetch op of a skill spec, in declaration order."""
    ops = (spec or {}).get("operations") or []
    return [op for op in ops if is_device_recording_fetch_op(op)]


def device_recording_ops(spec: dict | None) -> list[dict]:
    """Every device-recording op (fetch or action) of a skill spec, in declaration order."""
    ops = (spec or {}).get("operations") or []
    return [op for op in ops if is_device_recording_op(op)]


def device_step_id(node_id: str) -> str:
    return f"{node_id}{DEVICE_STEP_SUFFIX}"


def _fixed_params(op_id: str, raw: Any) -> dict[str, str]:
    """The step's fixed replay params. Strings only — the same rule as
    ``FETCH_RECORDED_CONFIG_SCHEMA.dynamic_params`` — checked here so a bad value
    fails the BUILD (→ GRAPH_INVALID) instead of a job on somebody's laptop."""
    if raw is None:
        return {}
    if not isinstance(raw, dict) or not all(
            isinstance(k, str) and k and isinstance(v, str) for k, v in raw.items()):
        raise ValueError(
            f"device fetch op {op_id!r}: dynamic_params must map names to strings")
    return dict(raw)


def compile_device_step(spec: dict | None, *, node_id: str, title: str) -> dict | None:
    """The ``edge_dispatch`` step for ``node_id``'s device op, or ``None``.

    Fail-loud (``ValueError`` → activate maps it to GRAPH_INVALID) when the spec
    has more than one device op (one skill = one job; two machine downloads are
    two skills) or the op names no recording. A ``rec_pending_*`` id is emitted
    as is: the run then fails the step with ``recording_missing`` — the person
    is told which step still needs recording, nothing is guessed.
    """
    ops = device_fetch_ops(spec)
    if not ops:
        return None
    if len(ops) > 1:
        raise ValueError(
            f"node {node_id!r} has {len(ops)} device fetch ops — one skill runs one "
            "machine job; split them into separate skills")
    op = ops[0]
    op_id = str(op.get("id") or "")
    params = op.get("params") or {}
    recording_id = params.get("recording_id")
    if not isinstance(recording_id, str) or not recording_id.strip():
        raise ValueError(f"device fetch op {op_id!r} of node {node_id!r} has no recording_id")
    step_id = device_step_id(node_id)
    inputs: dict[str, Any] = {
        "kind": DEVICE_JOB_KIND,
        "recording_id": recording_id.strip(),
        # ``edge_dispatch`` needs its own id: the generic activity path pops
        # ``_task_id`` before the activity sees its inputs.
        "step_id": step_id,
    }
    fixed = _fixed_params(op_id, params.get("dynamic_params"))
    if fixed:
        inputs["dynamic_params"] = fixed
    filename = params.get("filename")
    if isinstance(filename, str) and filename.strip():
        inputs["filename"] = filename.strip()
    return {
        "id": step_id,
        "type": "activity",
        "activity": "edge_dispatch",
        "title": f"{title} — chạy trên máy",
        "inputs": inputs,
        "retry_policy": dict(DEVICE_RETRY_POLICY),
        "device_for": {"step_id": node_id, "op_id": op_id},
    }


def compile_device_action_step(step: dict) -> dict:
    """R-8: the ``edge_dispatch`` step for an ``ai_generated`` step whose skill submits a
    web form through a recording; any other step is returned unchanged (same object).

    REPLACED under the same id, like ``ai/mcp_step`` (and unlike the download above): the
    form's read-back IS the step's result and an ``action`` skill has nothing else to run
    (its op-family is ``{tool_call}``). The job reads the result back instead of a file
    (``expect: result`` → ``activities/device_result.py``), runs at the action floor L3,
    and carries ``device_for.op_kind = "tool_call"`` so ``tools/mcp_gate`` treats it as a
    write that needs an ``approval`` ancestor. Fail-loud (``ValueError`` → GRAPH_INVALID):
    the op must be its skill's only op, owned by ``action``, and name a recording.
    """
    spec = (step.get("config") or {}).get("skill_spec")
    if step.get("type") != "ai_generated" or not isinstance(spec, dict):
        return step
    ops = [op for op in (spec.get("operations") or []) if isinstance(op, dict)]
    if not any(is_device_recording_action_op(op) for op in ops):
        return step
    node_id = str(step.get("id"))
    if len(ops) != 1:
        raise ValueError(
            f"step {node_id!r}: a recorded form submit must be its skill's only operation "
            f"({len(ops)} found) — split it into separate skills")
    if str(spec.get("skill_type") or "") != ACTION_SKILL_TYPE:
        raise ValueError(
            f"step {node_id!r}: op 'tool_call' belongs to skill_type 'action', "
            f"not {spec.get('skill_type')!r}")
    op = ops[0]
    op_id = str(op.get("id") or "")
    params = op.get("params") or {}
    recording_id = params.get("recording_id")
    if not isinstance(recording_id, str) or not recording_id.strip():
        raise ValueError(f"recorded action op {op_id!r} of node {node_id!r} has no recording_id")
    inputs: dict[str, Any] = {
        "kind": DEVICE_JOB_KIND, "recording_id": recording_id.strip(), "step_id": node_id,
        "level": ACTION_JOB_LEVEL, "expect": EXPECT_RESULT,
        "filename": RESULT_FILENAME, "content_type": RESULT_CONTENT_TYPE,
    }
    fixed = _fixed_params(op_id, params.get("dynamic_params"))
    if fixed:
        inputs["dynamic_params"] = fixed
    compiled = {k: v for k, v in step.items() if k not in ("type", "config", "inputs")}
    compiled.update({
        "type": "activity", "activity": "edge_dispatch", "inputs": inputs,
        "retry_policy": dict(DEVICE_RETRY_POLICY),
        "outputs": [str(o["name"]) for o in (spec.get("outputs") or [])
                    if isinstance(o, dict) and o.get("name")],
        "device_for": {"step_id": node_id, "op_id": op_id,
                       "skill_id": str(spec.get("skill_id") or node_id),
                       "skill_type": ACTION_SKILL_TYPE, "op_kind": "tool_call"},
    })
    return compiled


def compile_device_action_steps(steps: list[dict]) -> list[dict]:
    """:func:`compile_device_action_step` over a step list (order and ids preserved)."""
    return [compile_device_action_step(s) if isinstance(s, dict) else s for s in steps]


__all__ = [
    "ACTION_JOB_LEVEL",
    "EXPECT_RESULT",
    "RESULT_CONTENT_TYPE",
    "RESULT_FILENAME",
    "compile_device_action_step",
    "compile_device_action_steps",
    "device_recording_ops",
    "is_device_recording_action_op",
    "is_device_recording_op",
    "DEVICE_JOB_KIND",
    "DEVICE_OBJECT_KEY_INPUT",
    "DEVICE_RETRY_POLICY",
    "DEVICE_STEP_SUFFIX",
    "compile_device_step",
    "device_fetch_ops",
    "device_step_id",
    "is_device_recording_fetch_op",
]
