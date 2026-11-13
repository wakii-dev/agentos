"""Settle a test replay from its job's outcome (spec teach-recorded-workflow-e2e D-6).

Called from the gateway's report path (``devices.runless_results.settle``) and, for a
job that ended without any report (deadline), from ``replay_test.get``. Idempotent:
only a ``pending`` row moves (``WHERE verdict = 'pending'``), so a duplicate frame or a
re-read never re-judges evidence.

Verdict rules (fail-loud — every non-pass names its reason):

* ``succeeded`` + a file → read it with the canonical reader (``load_device_table`` →
  ``load_download_frame`` → ``csv_io``), 5-row preview, deterministic diff
  (``replay_test_diff``) ⇒ ``pass`` | ``fail/expectation_failed``.
* ``succeeded`` for a write recording stopped at its submit point (no file) ⇒ ``pass``.
* ``failed`` ⇒ ``fail`` with the host's reason (``step_failed`` | ``account_mismatch``) and
  its bounded ``reason_code`` (TD-1157: the browser's code, never its text).
* ``degraded`` ⇒ ``fail/login_required`` | ``error/<profile_*|timeout|…>``.
* the report or the file could not be read ⇒ ``error`` (never a silent pass).
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any

from . import artifacts
from .metrics import record_test_replay
from .replay_test_diff import compute_diff, preview

logger = logging.getLogger("agentos.runtime.devices.replay_test")

_LIVE = frozenset({"queued", "leased", "running"})
_FAIL_REASONS = frozenset({"step_failed", "login_required", "account_mismatch", "timeout",
                           "profile_missing", "profile_unavailable"})
_STEP_STATUS = frozenset({"ok", "failed", "skipped"})
#: TD-1157 — the shape of a failure code the host passes on (``test_replay.rs::reason_code``
#: keeps the family list; the server re-checks the shape and never trusts the host's text).
_REASON_CODE = re.compile(r"^[a-z0-9_:.-]{1,128}$")
REASON_UNPARSEABLE = "reason_unparseable"


def reason_code(value: Any) -> str | None:
    """A host-reported failure code, bounded: ``None`` when absent, the code when it is
    code-shaped, else ``reason_unparseable`` (fail-loud — never the raw text)."""
    if value is None or value == "":
        return None
    if isinstance(value, str) and _REASON_CODE.fullmatch(value):
        return value
    return REASON_UNPARSEABLE


def _json(value: Any, default: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return default
    return default if value is None else value


def _read_object(key: str) -> bytes | None:
    """The bytes of a small object the host uploaded, or None when it is not there."""
    from botocore.exceptions import ClientError

    from services.api.config import settings
    from services.infra.s3_client import get_s3_client

    try:
        return get_s3_client().get_object(Bucket=settings.s3_bucket, Key=key)["Body"].read()
    except ClientError as exc:
        if str(exc.response.get("Error", {}).get("Code", "")) in {"404", "NoSuchKey"}:
            return None
        raise


def _report(payload: dict) -> dict:
    """The host's ``replay-report.json`` (handoff S1D §1a), or ``{}``."""
    key = ((payload.get("report_upload") or {}).get("object_key")
           if isinstance(payload, dict) else None)
    raw = _read_object(key) if isinstance(key, str) and key else None
    if not raw:
        return {}
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        logger.warning("test replay report is not JSON key=%s", key)
        return {}
    return data if isinstance(data, dict) else {}


def _step_results(report: dict, payload: dict) -> list[dict]:
    """``DeviceTestReplayStep[]`` — shape-checked; a screenshot key other than the one
    the server minted is dropped (a later download must not read a key the host chose)."""
    shot = (payload.get("screenshot_upload") or {}).get("object_key")
    out = []
    for item in report.get("steps") or []:
        if not isinstance(item, dict) or not isinstance(item.get("seq"), int):
            continue
        status = item.get("status") if item.get("status") in _STEP_STATUS else "failed"
        key = item.get("screenshot_object_key")
        out.append({"seq": item["seq"], "action": str(item.get("action") or ""),
                    "status": status, "error": reason_code(item.get("error")),
                    "screenshot_object_key": key if key and key == shot else None})
    return out


def _judge_file(store: Any, job: dict, payload: dict, expectations: Any,
                report: dict) -> dict:
    """Verdict fields for a succeeded job that should have produced a file."""
    from ..activities.device_download import _head, load_device_table, sniff_suffix
    from ..operations.base import OperationError

    expected_key = (payload.get("upload") or {}).get("object_key") or ""
    try:
        ref = artifacts.verify_result_ref(job.get("result_ref"), expected_key=expected_key)
    except ValueError as exc:
        return {"verdict": "error", "fail_reason": "bad_result", "detail": str(exc)}
    mismatch = [str(k) for k in report.get("account_mismatch") or []]
    try:
        kind = sniff_suffix(_head(ref["object_key"]), ref["object_key"]).lstrip(".")
        frame = load_device_table(store, ref["object_key"])
        columns, rows, shown = [str(c) for c in frame.columns], len(frame), preview(frame)
    except OperationError as exc:
        kind, columns, rows, shown = None, None, None, None
        logger.info("test replay file unreadable key=%s: %s", ref["object_key"], exc)
    diff = compute_diff(expectations, columns=columns, row_count=rows, file_kind=kind,
                        account_mismatch=mismatch,
                        account_checked=bool(payload.get("account_checks")))
    ok = diff["ok"] and columns is not None
    return {"verdict": "pass" if ok else "fail",
            "fail_reason": None if ok else "expectation_failed", "diff": diff,
            "object_key": ref["object_key"], "preview": shown,
            "file_meta": {"filename": None, "sha256": ref["sha256"], "bytes": ref["bytes"]}}


def _judge(store: Any, job: dict, expectations: Any) -> dict:
    payload = _json(job.get("payload"), {})
    report = _report(payload)
    status = job.get("status")
    out: dict[str, Any] = {"step_results": _step_results(report, payload),
                           "failed_step_seq": report.get("failed_step_seq")
                           if isinstance(report.get("failed_step_seq"), int) else None}
    if status == "succeeded" and payload.get("stop_before_seq") is None:
        out.update(_judge_file(store, job, payload, expectations, report))
    elif status == "succeeded":  # a write recording, stopped before its submit
        mismatch = [str(k) for k in report.get("account_mismatch") or []]
        ok = not mismatch
        out.update({"verdict": "pass" if ok else "fail",
                    "fail_reason": None if ok else "account_mismatch",
                    "diff": compute_diff(expectations, columns=None, row_count=None,
                                         file_kind=None, account_mismatch=mismatch)
                    if mismatch else None})
    elif status == "failed":
        reason = report.get("fail_reason")
        # The top-level code (host ≥ TD-1157), else the failed row's own error (older host).
        failed_row = next((s for s in out["step_results"] if s["status"] == "failed"), {})
        out.update({"verdict": "fail",
                    "fail_reason": reason if reason in _FAIL_REASONS else "step_failed",
                    "reason_code": reason_code(report.get("reason_code"))
                    or failed_row.get("error")})
    elif status == "degraded":
        reason = str(job.get("degrade_reason") or "")
        out.update({"verdict": "fail" if reason == "login_required" else "error",
                    "fail_reason": reason if reason in _FAIL_REASONS else (reason or "error")})
    else:  # cancelled / resolved
        out.update({"verdict": "error", "fail_reason": "timeout"})
    return out


def ingest(store: Any, connection: Any, job: dict) -> dict | None:
    """Settle the ``edge_test_replays`` row of a terminal/degraded ``replay_test`` job.
    Returns the ``test_replay.done`` teach event appended in this transaction (publish
    it after commit — ``teach_events.publish``) when this call moved the row out of
    ``pending``; ``{}`` when the session has no event log; ``None`` when nothing moved."""
    if job.get("kind") != "replay_test" or not job.get("test_replay_id"):
        return None
    if job.get("status") in _LIVE:
        return None
    row = store._fetchone(  # noqa: SLF001
        connection,
        "SELECT r.verdict, r.created_at, r.tenant_id, r.teach_session_id, r.step_key, "
        "s.dynamic_param_config "
        "FROM edge_test_replays r LEFT JOIN skill_recordings s "
        "ON s.id = r.recording_id AND s.tenant_id = r.tenant_id "
        "WHERE r.test_replay_id = ? FOR UPDATE OF r", (job["test_replay_id"],))
    if row is None or dict(row)["verdict"] != "pending":
        return None
    config = _json(dict(row).get("dynamic_param_config"), [])
    expectations = config.get("expectations") if isinstance(config, dict) else None
    try:
        out = _judge(store, job, expectations)
    except Exception as exc:  # noqa: BLE001 — store/IO fault: evidence says "error", loudly
        logger.warning("test replay ingest failed id=%s: %s", job["test_replay_id"], exc)
        out = {"verdict": "error", "fail_reason": "bad_result", "step_results": [],
               "failed_step_seq": None}
    cursor = store._exec(  # noqa: SLF001
        connection,
        "UPDATE edge_test_replays SET verdict = ?, fail_reason = ?, step_results = ?, "
        "failed_step_seq = ?, reason_code = ?, object_key = ?, diff = ?, preview = ?, "
        "file_meta = ?, finished_at = NOW() WHERE test_replay_id = ? AND verdict = 'pending'",
        (out["verdict"], out.get("fail_reason"), store._json(out.get("step_results") or []),
         out.get("failed_step_seq"), out.get("reason_code"), out.get("object_key"),
         store._json(out["diff"]) if out.get("diff") is not None else None,
         store._json(out["preview"]) if out.get("preview") is not None else None,
         store._json(out["file_meta"]) if out.get("file_meta") is not None else None,
         job["test_replay_id"]))
    if not getattr(cursor, "rowcount", 0):
        return None
    created = dict(row).get("created_at")
    seconds = None
    if created is not None and hasattr(created, "timestamp"):
        from datetime import datetime, timezone

        seconds = datetime.now(timezone.utc).timestamp() - created.timestamp()
    record_test_replay(out["verdict"], out.get("fail_reason"), seconds)
    logger.info("test replay settled id=%s verdict=%s reason=%s", job["test_replay_id"],
                out["verdict"], out.get("fail_reason"))
    from ..teach_events import append_in_tx

    data = dict(row)
    return append_in_tx(
        connection, session_id=data["teach_session_id"], kind="test_replay.done",
        payload={"test_replay_id": job["test_replay_id"], "step_key": data["step_key"],
                 "verdict": out["verdict"]},
        door="server", tenant_id=data["tenant_id"], missing_ok=True) or {}


def _iso(value: Any) -> str | None:
    return value.isoformat() if hasattr(value, "isoformat") else (value or None)


def row_view(data: dict, *, facts: dict | None, current_hash: str | None) -> dict:
    """``DeviceTestReplay`` (contract shape). ``stale``: the recording's version or its
    parameter schema moved since this replay (or the recording is gone)."""
    stale = (facts is None or int(facts["version"]) != int(data["recording_version"])
             or not data.get("param_schema_hash")
             or current_hash != data.get("param_schema_hash"))
    meta = _json(data.get("file_meta"), None)
    file = ({"object_key": data["object_key"], "filename": (meta or {}).get("filename"),
             "sha256": (meta or {}).get("sha256"), "bytes": (meta or {}).get("bytes")}
            if data.get("object_key") else None)
    return {
        "test_replay_id": data["test_replay_id"], "teach_session_id": data["teach_session_id"],
        "step_key": data["step_key"], "recording_id": data["recording_id"],
        "recording_version": int(data["recording_version"]),
        "param_schema_hash": data.get("param_schema_hash") or "0" * 64,
        "params": _json(data.get("params"), {}), "verdict": data["verdict"], "stale": bool(stale),
        "job_id": data.get("job_id"), "device_id": data.get("device_id"),
        "fail_reason": data.get("fail_reason"), "failed_step_seq": data.get("failed_step_seq"),
        "reason_code": data.get("reason_code"),
        "step_results": _json(data.get("step_results"), []), "file": file,
        "preview": _json(data.get("preview"), None), "diff": _json(data.get("diff"), None),
        "created_by": data.get("created_by"), "created_at": _iso(data.get("created_at")),
        "finished_at": _iso(data.get("finished_at")),
    }


__all__ = ["ingest", "row_view"]
