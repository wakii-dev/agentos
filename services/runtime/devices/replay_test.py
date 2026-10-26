""""Chạy thử bước này" — a teach-time test replay on the person's own machine (spec
teach-recorded-workflow-e2e R-6 / D-6, evidence for R-10).

Harness mapping (rules §0): **Validation** (a deterministic expected ↔ actual diff,
``replay_test_diff``) + **Orchestration** (one ``edge_jobs`` row of kind
``replay_test``; NOT a shift — no ``runs`` row, so run history and run metrics stay
clean) + **Observability** (``agentos_device_test_replay_*``, audit
``edge.test_replay.run``).

One send path (rules §13.1.3): the steps, params and origin come from
``replay_payload.replay_web_material`` — the very builder a production
``replay_web`` uses, steps loaded from the DB — so what is tested is what will run.
The upload grants come from ``artifacts`` like any machine file.

Never writes: a recording whose ``effect`` is ``write`` — or was never classified
(NULL ⇒ write, MCP R-13 / TD-0674, ``recording_effect.effect_of``; the SAME rule a
production ``replay_web`` pauses on) — is replayed only up to
``write_approvals.commit_point`` (``payload.stop_before_seq``) and the host never runs
that step (R-6, R-13). A test replay never asks for a confirmation: it stops instead.

Job frame + the ``replay-report.json`` the host uploads:
``docs/_handoff/teach-recorded-workflow-e2e-stage-1-S1D.md`` §1a.
"""
from __future__ import annotations

import json
import logging
import secrets
from typing import Any

from . import artifacts, capabilities as caps_module, jobs as jobs_module
from . import recording_effect, replay_payload, write_approvals
from .metrics import record_test_replay
from .profiles import normalise_profile
from .replay_test_ingest import ingest, row_view  # noqa: F401 — re-exported

logger = logging.getLogger("agentos.runtime.devices.replay_test")

KIND = "replay_test"
#: A test replay is a person at the keyboard: a short deadline, not a working day.
TEST_JOB_TIMEOUT_SECONDS = 30 * 60
REPORT_FILENAME = "replay-report.json"
SCREENSHOT_FILENAME = "failed-step.jpg"  # host uploads JPEG q60 (AD-S1G-5, 1 MiB frame cap)
_COLUMNS = (
    "test_replay_id, tenant_id, teach_session_id, step_key, recording_id, "
    "recording_version, params, verdict, fail_reason, step_results, object_key, diff, "
    "job_id, device_id, created_by, created_at, finished_at, param_schema_hash, "
    "failed_step_seq, file_meta, preview, reason_code")


#: ``ReplayPayloadError`` reasons a test replay reports under their own code (422).
OWN_CODE_REASONS = frozenset({"origin_mismatch"})


class TestReplayError(ValueError):
    """A test replay that cannot be queued. ``reason`` is a bounded code; ``status``
    the HTTP answer the route maps it to (404 / 409 / 422)."""

    __test__ = False  # not a pytest class

    def __init__(self, reason: str, message: str, *, status: int = 422,
                 key: str | None = None, detail: str | None = None) -> None:
        self.reason, self.status, self.key, self.detail = reason, status, key, detail
        super().__init__(message)


def _json(value: Any, default: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return default
    return default if value is None else value


def param_schema_hash(config: Any) -> str:
    """What evidence is pinned to — THE hash of ``recording_params`` (S1-B), so the
    params route and this table can never disagree about "the same schema"."""
    from ..recording_params import param_schema_hash as _hash

    return _hash(config if config is not None else [])


def recording_facts(store: Any, connection: Any, *, tenant_id: str,
                    recording_id: str) -> dict | None:
    """``{version, config, steps, status}`` of a recording in this tenant, else None.

    ``version`` is the number evidence is PINNED to (R-10): the row's ``current_version``,
    fixed when the row is written. ``skill_recordings.version`` is not — adopting a teach
    recording into its skill renumbers it to stay unique per skill
    (``_provisional_recording_binding``), which is not an edit and must not turn a test
    replay "stale" (T-11 lane). An edit of the steps is a NEW row (``save_step_list`` /
    ``copy_on_write``), so it still moves the pin."""
    row = store._fetchone(  # noqa: SLF001
        connection,
        "SELECT current_version, dynamic_param_config, recorded_steps, status "
        "FROM skill_recordings WHERE id = ? AND tenant_id = ?", (recording_id, tenant_id))
    if row is None:
        return None
    data = dict(row)
    return {"version": int(data.get("current_version") or 1),
            "config": _json(data.get("dynamic_param_config"), []),
            "steps": _json(data.get("recorded_steps"), []),
            "status": str(data.get("status") or "")}


def _pick_device(store: Any, connection: Any, *, tenant_id: str, user_sub: str,
                 device_id: str | None) -> str | None:
    """The caller's machine: the named one (own + active + `replay_web`), else
    unpinned (any of their machines that holds the grant leases it)."""
    from . import active_devices_for

    linked = active_devices_for(store, connection, tenant_id=tenant_id, user_sub=user_sub,
                                online_only=False)
    if device_id:
        mine = next((d for d in linked if d.get("device_id") == device_id), None)
        if mine is None:
            raise TestReplayError("device_unavailable", "Máy không thuộc về bạn hoặc đã thu hồi.",
                                  status=409)
        linked = [mine]
    if not any(caps_module.permits(d.get("capabilities"), KIND) for d in linked):
        raise TestReplayError(
            "device_unavailable",
            "Chưa có máy nào của bạn được cấp quyền chạy trình duyệt (replay_web).", status=409)
    return device_id


def _param_set_row(store: Any, connection: Any, *, tenant_id: str, user_sub: str,
                   row_key: str) -> tuple[dict, dict]:
    """``(values, profile)`` of one param-set row (its values + its isolated profile).

    Only a row of a workflow the caller owns (``owner_sub``, else the legacy
    ``created_by`` — ``_workflows_lifecycle_state.owner_of``): row values are business
    data and the profile key is that owner's sign-in, so another person's ``wpr_…`` key
    answers exactly like an unknown one (review DEV-3)."""
    row = store._fetchone(  # noqa: SLF001
        connection,
        "SELECT ps.workflow_id, ps.step_id, ps.rows, ps.login_policy "
        "FROM workflow_param_sets ps JOIN workflows w "
        "ON w.id = ps.workflow_id AND w.tenant_id = ps.tenant_id "
        "WHERE ps.tenant_id = ? AND ps.status = 'active' AND ps.rows @> ?::jsonb "
        "AND COALESCE(NULLIF(w.owner_sub, ''), w.created_by) = ? "
        "ORDER BY ps.updated_at DESC LIMIT 1",
        (tenant_id, json.dumps([{"row_key": row_key}]), user_sub))
    if row is None:
        raise TestReplayError("param_invalid", f"Không tìm thấy dòng tham số {row_key!r}.",
                              key="param_set_row_key", detail="bind")
    from ..map_step import LOGIN_FRESH, default_profile, isolated_profile, profile_key
    from ..workflow_param_sets_store import profile_scope

    data = dict(row)
    item = next(r for r in _json(data["rows"], []) if r.get("row_key") == row_key)
    label = item.get("label") or row_key
    scope = profile_scope(store, connection, tenant_id=tenant_id,
                          workflow_id=data["workflow_id"])  # the lineage the run uses
    raw = (isolated_profile(profile_key(tenant_id, scope, data["step_id"], row_key), label)
           if (data.get("login_policy") or LOGIN_FRESH) == LOGIN_FRESH
           else default_profile(label))
    return dict(item.get("values") or {}), normalise_profile(raw)


def _text_values(values: dict) -> dict[str, str]:
    out: dict[str, str] = {}
    for key, value in (values or {}).items():
        if isinstance(value, bool):
            out[str(key)] = "true" if value else "false"
        elif isinstance(value, (str, int, float)):
            out[str(key)] = str(value)
    return out


def _grants(tenant_id: str, test_replay_id: str, step_key: str) -> dict:
    def grant(filename: str | None, content_type: str | None = None) -> dict:
        key = artifacts.mint_object_key(tenant_id=tenant_id, run_id=test_replay_id,
                                        step_id=step_key, filename=filename)
        return artifacts.presign_put(key, content_type=content_type)
    return {"upload": grant(None),
            "report_upload": grant(REPORT_FILENAME, "application/json"),
            "screenshot_upload": grant(SCREENSHOT_FILENAME, "image/jpeg")}


def create(store: Any, connection: Any, *, tenant_id: str, user_sub: str,
           teach_session_id: str, step_key: str, recording_id: str,
           device_id: str | None = None, sample: dict | None = None,
           param_set_row_key: str | None = None) -> dict:
    """Queue one test replay and its ``replay_test`` job. Returns the row view."""
    facts = recording_facts(store, connection, tenant_id=tenant_id, recording_id=recording_id)
    if facts is None:
        raise TestReplayError("not_found", f"Không tìm thấy bản ghi {recording_id!r}.",
                              status=404)
    pinned = _pick_device(store, connection, tenant_id=tenant_id, user_sub=user_sub,
                          device_id=device_id)
    values, profile = {}, normalise_profile(None)
    if param_set_row_key:
        values, profile = _param_set_row(store, connection, tenant_id=tenant_id,
                                         user_sub=user_sub, row_key=param_set_row_key)
    values = _text_values({**values, **(sample or {})})
    try:
        material = replay_payload.replay_web_material(
            store, connection, tenant_id=tenant_id, recording_id=recording_id,
            user_sub=user_sub, device_id=pinned, job_kind=KIND,
            fixed_params=values, expect_result=any(  # a read-back is validated, never run
                isinstance(s, dict) and s.get("action") == replay_payload.READ_TEXT_ACTION
                for s in facts["steps"]))
        effect = material.pop("effect")
        is_write = effect == recording_effect.EFFECT_WRITE
        # A download is pinned to the machine whose write grant `download_dir` is.
        pinned = material.pop("device_id", pinned)
        stop_before = (write_approvals.commit_point(
            write_approvals.replayed_steps(facts["steps"]), recording_id=recording_id)
            if is_write else None)
    except replay_payload.ReplayPayloadError as exc:
        if exc.reason in replay_payload.MACHINE_STATE_REASONS:  # the machine, not the recording
            raise TestReplayError(exc.reason, str(exc), status=409) from exc
        # A parameter value or a link on another site than the job's (H9) is the TEST's
        # input, not a broken recording: each keeps its own code.
        reason = exc.reason if exc.reason.startswith("param_") \
            or exc.reason in OWN_CODE_REASONS else "recording_invalid"
        raise TestReplayError(reason, str(exc), key=exc.key, detail=exc.detail) from exc
    # Review CW-4 (server half; the host refuses too): an account check at or after the
    # commit point would never run in a test that stops there — refused, never skipped.
    late = [c for c in material.get("account_checks") or []
            if stop_before is not None and c["step_seq"] >= stop_before]
    if late:
        raise TestReplayError(
            "recording_invalid", f"Bước kiểm tài khoản (bước {late[0]['step_seq']}) nằm sau "
            f"điểm dừng của lần chạy thử (bước {stop_before}) nên không kiểm được — gắn "
            "kiểm tài khoản vào một bước trước đó.", key=late[0]["key"],
            detail="check")
    material.pop("result_fields", None)  # a test replay never runs the read-back
    params = dict(material.get("dynamic_params") or {})
    test_replay_id = f"etr_{secrets.token_hex(8)}"
    store._exec(  # noqa: SLF001
        connection,
        "INSERT INTO edge_test_replays (test_replay_id, tenant_id, teach_session_id, "
        "step_key, recording_id, recording_version, params, param_schema_hash, created_by) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (test_replay_id, tenant_id, teach_session_id, step_key, recording_id,
         facts["version"], store._json(params), param_schema_hash(facts["config"]),
         user_sub))
    from ..activities.edge_dispatch import job_level

    # ``effect`` rides on the job (as ``edge_dispatch`` sets it): the host honours the
    # owner's read-only origins (``allowlist.read_origins``, H9) only for a ``read`` job.
    payload = {**material, "kind": KIND, "level": job_level({}, KIND), "effect": effect,
               "recording_id": recording_id, "stop_before_seq": stop_before,
               **_grants(tenant_id, test_replay_id, step_key)}
    job = jobs_module.create_runless(
        store, connection, tenant_id=tenant_id, kind=KIND, step_id=step_key,
        payload=payload, user_scope=user_sub, timeout_s=TEST_JOB_TIMEOUT_SECONDS,
        profile=profile, test_replay_id=test_replay_id, device_id=pinned)
    store._exec(  # noqa: SLF001
        connection, "UPDATE edge_test_replays SET job_id = ?, device_id = ? "
        "WHERE test_replay_id = ?", (job["job_id"], pinned, test_replay_id))
    logger.info("test replay queued id=%s job=%s step=%s write=%s", test_replay_id,
                job["job_id"], step_key, is_write)
    return get(store, connection, tenant_id=tenant_id, test_replay_id=test_replay_id)


def session_of(store: Any, connection: Any, *, tenant_id: str, test_replay_id: str) -> str:
    """The teach session a replay belongs to — a plain read (no settle), so the route
    checks ownership before :func:`get` writes anything."""
    row = store._fetchone(  # noqa: SLF001
        connection, "SELECT teach_session_id FROM edge_test_replays "
        "WHERE test_replay_id = ? AND tenant_id = ?", (test_replay_id, tenant_id))
    if row is None:
        raise TestReplayError("not_found", "Không tìm thấy lần chạy thử.", status=404)
    return str(dict(row)["teach_session_id"])


def get(store: Any, connection: Any, *, tenant_id: str, test_replay_id: str) -> dict:
    """The row view. Settles a pending replay whose job ended without a report (the
    deadline passed) — evidence is never left ``pending`` forever."""
    row = store._fetchone(  # noqa: SLF001
        connection, f"SELECT {_COLUMNS} FROM edge_test_replays "
        "WHERE test_replay_id = ? AND tenant_id = ?", (test_replay_id, tenant_id))
    if row is None:
        raise TestReplayError("not_found", "Không tìm thấy lần chạy thử.", status=404)
    data = dict(row)
    if data["verdict"] == "pending" and data.get("job_id"):
        # `job_lifecycle` settles a job past its deadline itself (the expiry settles
        # its evidence row — `jobs_transitions._settle_runless`); `ingest` covers a job
        # that ended any other way without a report. Either way: read the row again.
        job, _end = jobs_module.job_lifecycle(store, connection, job_id=data["job_id"],
                                              tenant_id=tenant_id)
        settled = ingest(store, connection, job)
        if settled is not None:
            from ..teach_events import publish

            publish(settled or None)  # the row is durable either way (readers poll)
        data = dict(store._fetchone(  # noqa: SLF001
            connection, f"SELECT {_COLUMNS} FROM edge_test_replays "
            "WHERE test_replay_id = ?", (test_replay_id,)))
    facts = recording_facts(store, connection, tenant_id=tenant_id,
                            recording_id=data["recording_id"])
    return row_view(data, facts=facts, current_hash=param_schema_hash(facts["config"])
                    if facts else None)


def list_latest(store: Any, connection: Any, *, tenant_id: str,
                teach_session_id: str) -> list[dict]:
    """``DeviceTestReplayList.items`` — the newest replay of every ``step_key`` of one
    teach session (by ``created_at``), each read through ``get`` (the ONE row view:
    settle-on-read + ``stale``), ordered by ``step_key``. Ownership is the caller's."""
    found = store._fetchall(  # noqa: SLF001
        connection,
        "SELECT DISTINCT ON (step_key) test_replay_id FROM edge_test_replays "
        "WHERE tenant_id = ? AND teach_session_id = ? "
        "ORDER BY step_key, created_at DESC, test_replay_id DESC",
        (tenant_id, teach_session_id))
    return [get(store, connection, tenant_id=tenant_id,
                test_replay_id=dict(r)["test_replay_id"]) for r in found]


def screenshot_key(view: dict, *, tenant_id: str, seq: int | None = None) -> str | None:
    """The object key of the screenshot of step ``seq`` (default ``failed_step_seq``)
    of a ``row_view`` — only the key the server minted for this replay (ingest already
    drops any other), never one a client names. None ⇒ no screenshot for that step."""
    seq = view.get("failed_step_seq") if seq is None else seq
    if not isinstance(seq, int):
        return None
    minted = artifacts.mint_object_key(tenant_id=tenant_id, run_id=view["test_replay_id"],
                                       step_id=view["step_key"], filename=SCREENSHOT_FILENAME)
    key = next((s.get("screenshot_object_key") for s in view.get("step_results") or []
                if isinstance(s, dict) and s.get("seq") == seq), None)
    return key if key and key == minted else None


def read_screenshot(key: str) -> bytes | None:
    """The screenshot bytes through the ONE object-store reader of this package
    (``replay_test_ingest._read_object``), or None when the host never uploaded it."""
    from .replay_test_ingest import _read_object

    return _read_object(key)


__all__ = ["KIND", "TEST_JOB_TIMEOUT_SECONDS", "TestReplayError", "create", "get", "ingest",
           "list_latest", "param_schema_hash", "read_screenshot", "recording_facts",
           "record_test_replay", "row_view", "screenshot_key", "session_of"]
