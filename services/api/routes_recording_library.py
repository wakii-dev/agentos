"""Worker recording LIBRARY routes — list/get/test-run/update/detect + versioning.

Split out of routes_recording.py (code-health 400-LOC guardrail). These operate
on SAVED recordings (skill_recordings table); the live capture/replay lifecycle
(start/stop/discard/stream) stays in routes_recording.py. Shared state + helpers
(_get_store/_get_vault/_vault_tenant) are imported from routes_recording so the
SessionVault singleton + tenant resolution remain single-sourced.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from services.time_utils import utc_now_iso as _iso_now

from ..runtime.browser_worker_artifacts import put_object_ref
from ..runtime.skills.recording_lifecycle import promote_tested
from .auth import Principal, current_principal_or_token, require_permission
from .config import settings
from ._recording_shared import TestRunBody
from .routes_recording import _get_store, _get_vault, _legacy_recording_scope, _vault_tenant
from ._dev_full_access import effective_recording_tenant, is_dev_full_access
from .routes_runs import _s3_client
from ._recording_library_scope import _content_disposition, _resolve_owner_key

logger = logging.getLogger("agentos.api.routes_recording_library")

router = APIRouter(prefix="/skills", tags=["recordings"])


def _test_run_prefix(tenant_id: str, recording_id: str) -> str:
    return f"tenants/{tenant_id}/test-runs/{recording_id}/"


def _valid_test_run_key(key: str, tenant_id: str, recording_id: str) -> bool:
    """A test-run download key must live under the caller's tenant + recording
    prefix and contain no traversal — prevents cross-tenant/cross-recording reads.
    One shared rule for every client-supplied key (TD-0198)."""
    from services.infra.object_key_scope import is_tenant_scoped_key

    return is_tenant_scoped_key(key, tenant_id, "test-runs", recording_id)


class _TestRunArtifactWriter:
    """Test-run files under a tenant + recording key (no run, no artifacts row). ``upload``
    returns the KEY (served by ``test-run/file``) or None when S3 is down; ``upload_ref`` is
    the run writer's ``screenshot`` contract (``put_object_ref``): a ``minio://`` ref, loud."""

    def __init__(self, *, tenant_id: str, recording_id: str) -> None:
        self.tenant_id, self.recording_id, self.bucket = tenant_id, recording_id, settings.s3_bucket

    def _key(self, name: str) -> str:
        prefix = _test_run_prefix(self.tenant_id, self.recording_id)
        return f"{prefix}{uuid4().hex[:12]}-{Path(name).name}"

    def upload(self, *, name: str, body: bytes, content_type: str) -> str | None:
        key = self._key(name)
        try:
            _s3_client().put_object(Bucket=self.bucket, Key=key, Body=body, ContentType=content_type)
            return key
        except Exception as exc:  # pragma: no cover - infra path
            logger.warning("test-run download upload failed (%s): %s", name, exc)
            return None

    def upload_ref(self, *, name: str, body: bytes, content_type: str) -> str:
        return put_object_ref(_s3_client(), bucket=self.bucket, key=self._key(name),
                              body=body, content_type=content_type)


# ── Async test-run job ───────────────────────────────────────────────────────
# A recording replay can legitimately take tens of MINUTES (legacy aspx portals
# such as BI generate the export server-side — up to ~40 min). That exceeds the
# nginx/HTTP request budget (300 s), so running the replay INSIDE the POST request
# always timed the client out even though the browser kept going. The general fix
# (works for ANY slow portal, not just this one): run the replay as a background
# job, return an invocation_id immediately, and let the caller POLL for the result.
# The job state (status/downloads/error) is persisted to skill_recordings.test_result
# so the GET status endpoint can read it back regardless of which worker serves it.

#: Hold references to in-flight replay tasks so the event loop does not GC them.
_test_run_tasks: dict[str, asyncio.Task] = {}

#: Cap concurrent headless-browser replays. Each launches a full Chromium that may
#: live up to the 90-min download floor and buffer a large export in the (single-
#: replica) API pod — unbounded, an authenticated caller could OOM the pod for ALL
#: tenants. Excess requests are rejected with 429 rather than queued for ~90 min.
_MAX_CONCURRENT_TEST_RUNS = int(settings.max_concurrent_test_runs or 2)


def _audit_safe_result(result_dict: dict) -> dict:
    """A test-run result trimmed for the audit log: keep status/shape, DROP the raw
    dynamic_param VALUES (a user may type an MST/period there) and download filenames
    (often carry entity names) — both are PII-adjacent and don't belong in audit. The
    full result still lives in the tenant-scoped test_result + is returned to the
    caller; only the audit copy is minimised."""
    r = result_dict or {}
    return {
        "invocation_id": r.get("invocation_id"),
        "status": r.get("status"),
        "failed_step_seq": r.get("failed_step_seq"),
        "error": r.get("error"),
        "n_downloads": len(r.get("downloads") or []),
        "dynamic_param_keys": sorted((r.get("dynamic_params") or {}).keys()),
    }


def _inflight_test_runs() -> int:
    """Count live replay tasks, pruning any that finished without self-cleaning."""
    for inv in [k for k, t in _test_run_tasks.items() if t.done()]:
        _test_run_tasks.pop(inv, None)
    return len(_test_run_tasks)


def _attach_download_urls(skill_id: str, recording_id: str, result_dict: dict) -> dict:
    """Add a streamed, tenant/recording-scoped retrieval URL to each download."""
    for d in result_dict.get("downloads") or []:
        key = d.get("minio_key")
        if key:
            d["download_url"] = (
                f"/skills/{skill_id}/recordings/{recording_id}/test-run/file?key={quote(key, safe='')}"
            )
    return result_dict


def _persist_test_result(store, *, skill_id: str, recording_id: str, tid: str, payload: dict,
                         allow_provisional: bool = False) -> None:
    """Persist a test-run result AND promote the recording when it passed (T-31).

    This is the ONE place both lanes (the background replay task and the inline
    path) write ``test_result``, so the ``draft → tested`` promotion lives here
    rather than in each caller — the carried code only ever wrote the blob, which
    left "has this been proven?" with no durable answer and the publish gate with
    nothing to read. ``promote_tested`` is monotonic and status-guarded in SQL: it
    never demotes an ``active`` recording and a re-run cannot double-promote.
    """
    with store._conn() as c:
        if allow_provisional is True:
            sql = ("UPDATE skill_recordings SET test_result=%s WHERE id=%s "
                   "AND (skill_id=%s OR source_key=%s) AND tenant_id=%s")
            params = (store._json(payload), recording_id, skill_id, skill_id, tid)
        else:
            sql = ("UPDATE skill_recordings SET test_result=%s WHERE id=%s "
                   "AND skill_id=%s AND tenant_id=%s")
            params = (store._json(payload), recording_id, skill_id, tid)
        store._exec(c, sql, params)
    promote_tested(store, recording_id=recording_id, tenant_id=tid, result=payload,
                   actor=str((payload or {}).get("actor") or ""))


def _capture_download_columns(store, result_dict: dict, tid: str) -> None:
    """A1 (spec intake-fetch-column-sampling R-2): stamp each download's HEADER onto
    ``test_result.downloads[].columns`` so the readiness/contract gate can ground a
    browser-recording FETCH branch in its REAL columns (else every fetched column looks
    ``COLUMN_NOT_IN_SAMPLE`` — the report_frt trial false-block).

    Header extraction (bounded ``max_rows=1``, best-effort) is delegated to the SHARED
    ``_intake_fetch_columns._header_columns`` — the SAME primitive the gate's MinIO fallback
    reader uses, so the writer and reader never drift. A read failure leaves ``columns``
    absent (the gate then falls back to a MinIO header read) — a diagnostics aid must NEVER
    fail a green test-run. Mutates ``result_dict`` in place (caller persists it)."""
    from ._intake_fetch_columns import _header_columns

    for d in result_dict.get("downloads") or []:
        if not isinstance(d, dict) or d.get("columns"):
            continue  # already captured / malformed entry
        cols = _header_columns(store, d)
        if cols:
            d["columns"] = cols


def _read_test_result(store, skill_id: str, recording_id: str, tid: str, *,
                      allow_provisional: bool = False) -> tuple[bool, dict | None]:
    """Read the recording's test_result. Returns (recording_found, parsed_result)."""
    with store._conn() as c:
        if allow_provisional is True:
            sql = ("SELECT test_result FROM skill_recordings WHERE id=%s "
                   "AND (skill_id=%s OR source_key=%s) AND tenant_id=%s")
            params = (recording_id, skill_id, skill_id, tid)
        else:
            sql = ("SELECT test_result FROM skill_recordings WHERE id=%s "
                   "AND skill_id=%s AND tenant_id=%s")
            params = (recording_id, skill_id, tid)
        row = store._fetchone(c, sql, params)
    if not row:
        return False, None
    tr = dict(row).get("test_result")
    if isinstance(tr, str):
        tr = json.loads(tr)
    return True, tr


def _parse_iso(value) -> "datetime | None":
    """Parse an ISO-8601 timestamp to a tz-aware UTC datetime, or None if unparseable.
    A naive timestamp is assumed UTC (the job always writes tz-aware, but be safe)."""
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _is_stale_running(tr: dict) -> bool:
    """A "running" result is stale when its in-process replay task is no longer
    alive. Primary liveness signal is ``heartbeat_at``: the job ticks it every
    ``recording_test_run_heartbeat_interval_s``; when the owning API pod is rolled
    out / OOM-killed / crashes, the heartbeat stops and ages past
    ``recording_test_run_liveness_timeout_s`` → the row is failed within seconds so
    the UI stops polling (instead of hanging out the 90-min download budget). A
    genuinely slow-but-alive replay keeps heart-beating, so a long legitimate
    download is NEVER falsely failed — liveness is decoupled from total duration,
    and it is correct across replicas (the owning pod heartbeats its own row).

    Legacy rows written before heartbeats existed carry no ``heartbeat_at``; they
    fall back to the original ``started_at`` + download-floor deadline so no
    in-flight pre-upgrade row regresses."""
    if (tr or {}).get("status") != "running":
        return False
    now = datetime.now(timezone.utc)
    hb = _parse_iso(tr.get("heartbeat_at"))
    if hb is not None:
        timeout_s = max(1, int(settings.recording_test_run_liveness_timeout_s))
        return (now - hb).total_seconds() > timeout_s
    # Legacy (no heartbeat): the old started_at + download-floor + grace deadline.
    t0 = _parse_iso(tr.get("started_at"))
    if t0 is None:
        return False
    deadline_s = int(settings.replay_download_timeout_s) + 300
    return (now - t0).total_seconds() > deadline_s


def _touch_heartbeat(store, *, skill_id: str, recording_id: str, tid: str,
                     invocation_id: str, ts: str,
                     steps_completed: int = 0, current_step_seq: "int | None" = None,
                     allow_provisional: bool = False) -> None:
    """Stamp ``heartbeat_at`` + live progress (``steps_completed`` /
    ``current_step_seq``) on the recording's test_result IFF it is still the
    RUNNING row for this invocation. No-op once the row is terminal or a newer
    invocation superseded it (the WHERE guard) so a heartbeat never resurrects a
    finished/superseded run. Best-effort: a transient DB error must not kill the
    replay — the caller swallows it."""
    base_sql = (
            "UPDATE skill_recordings "
            # Every param is cast: an untyped bind inside jsonb_build_object is
            # indeterminate on Postgres ("could not determine data type of parameter
            # $1") and silently fails the whole tick — which is exactly what left a
            # killed replay stuck "running" for 90 min before the ::text fix. The
            # progress fields (steps_completed / current_step_seq) let the UI show
            # live per-step progress; current_step_seq NULL renders as jsonb null.
            "SET test_result = test_result || jsonb_build_object("
            "'heartbeat_at', %s::text, "
            "'steps_completed', %s::int, "
            "'current_step_seq', %s::int) ")
    if allow_provisional is True:
        sql = base_sql + "WHERE id=%s AND (skill_id=%s OR source_key=%s) AND tenant_id=%s "
        owner_params = (skill_id, skill_id)
    else:
        sql = base_sql + "WHERE id=%s AND skill_id=%s AND tenant_id=%s "
        owner_params = (skill_id,)
    sql += "AND test_result->>'invocation_id'=%s AND test_result->>'status'='running'"
    with store._conn() as c:
        store._exec(c, sql, (ts, steps_completed, current_step_seq, recording_id,
                            *owner_params, tid, invocation_id))


async def _heartbeat_loop(*, store, skill_id: str, recording_id: str, tid: str,
                          invocation_id: str, progress: dict,
                          allow_provisional: bool = False) -> None:
    """Tick ``heartbeat_at`` + live progress every
    ``recording_test_run_heartbeat_interval_s`` while the replay runs, proving the
    owning pod is alive AND surfacing which step is executing. ``progress`` is the
    shared dict ``replay()`` mutates in-memory; each tick snapshots it into
    test_result so the UI (polling every 5s) can highlight the running step.
    Cancelled by ``_run_replay_job`` once the replay finishes (the terminal write is
    the final liveness signal)."""
    interval = max(1, int(settings.recording_test_run_heartbeat_interval_s))
    while True:
        await asyncio.sleep(interval)
        try:
            await asyncio.to_thread(
                _touch_heartbeat, store, skill_id=skill_id, recording_id=recording_id,
                tid=tid, invocation_id=invocation_id, ts=_iso_now(),
                steps_completed=int(progress.get("steps_completed", 0) or 0),
                current_step_seq=progress.get("current_step_seq"),
                allow_provisional=allow_provisional,
            )
        except Exception:  # never let a heartbeat hiccup abort the replay
            logger.warning("test-run heartbeat tick failed for %s", invocation_id, exc_info=True)


async def _run_replay_job(
    *, skill_id: str, recording_id: str, tid: str, steps: list, storage_state,
    session_phase_end: int = 0,
    dynamic_params: dict, invocation_id: str, started_at: str, actor: str,
    allow_provisional: bool = False,
) -> None:
    """Background replay: launch a headless browser, run the recorded steps, then
    persist the final result to ``test_result``. Never raises — a failure is
    recorded as a ``failed`` result the poll endpoint surfaces."""
    from dataclasses import asdict

    from playwright.async_api import async_playwright

    from ..runtime.replay_engine import ReplayResult, SelectorNotFound, replay

    store = _get_store()
    writer = _TestRunArtifactWriter(tenant_id=tid, recording_id=recording_id)
    # Shared live-progress dict: replay() mutates it in-memory as it advances; the
    # heartbeat loop snapshots it into test_result each tick so the UI shows which
    # step is running. Single writer (the heartbeat loop) → no extra DB load.
    progress: dict = {"steps_completed": 0, "current_step_seq": None}
    # Liveness heartbeat: prove the owning pod is alive for the whole replay so a
    # stranded 'running' row (this pod dies mid-replay) is failed within
    # ``recording_test_run_liveness_timeout_s`` instead of the 90-min download budget.
    hb_task = asyncio.create_task(_heartbeat_loop(
        store=store, skill_id=skill_id, recording_id=recording_id, tid=tid,
        invocation_id=invocation_id, progress=progress,
        allow_provisional=allow_provisional,
    ))
    try:
        async with async_playwright() as pw:
            # Test-run (teach-verify) replay on the browser pool when isolation is ON
            # (spec browser-record-multiuser-isolation, T-6b) — the verify Chromium
            # runs on the pool instead of inside the single API pod, so concurrent
            # teaching doesn't pile Chromiums onto the API event loop. Fail-safe
            # fallback to in-process launch.
            from ..runtime.browser_pool_client import acquire_browser
            browser, _pooled = await acquire_browser(pw)
            # Inject the FULL captured storage_state (cookies + localStorage/origins),
            # not just cookies — an OIDC SPA keeps its auth token in localStorage, so a
            # cookies-only context lands on the login page and the first post-login
            # selector fails. ``session_phase_end`` skips the recorded login phase
            # (incl. the single-use OIDC callback) so the replay starts already
            # authenticated on the app (see runtime.session_state).
            from ..runtime.session_state import has_state
            ctx_kwargs = {"viewport": {"width": 1280, "height": 720}}
            if has_state(storage_state):
                ctx_kwargs["storage_state"] = storage_state
            from services.runtime.browser_context_opts import apply_tls_opts
            context = await browser.new_context(**apply_tls_opts(ctx_kwargs))
            page = await context.new_page()
            try:
                result = await replay(
                    page, steps, session_cookies=None, session_phase_end=session_phase_end,
                    dynamic_params=dynamic_params, minio_writer=writer,
                    invocation_id=invocation_id, progress=progress,
                    download_timeout_s=settings.recording_test_run_download_timeout_s,
                )
            except SelectorNotFound as exc:
                # Preserve the failure screenshot the engine captured (else the
                # uploaded shot is orphaned and test_result.screenshots stays empty).
                shots = ([{"step_seq": exc.step_seq, "minio_key": exc.screenshot_url}]
                         if exc.screenshot_url else [])
                result = ReplayResult(status="failed", failed_step_seq=exc.step_seq,
                                      error=str(exc), screenshots=shots)
            except ValueError as exc:
                result = ReplayResult(status="failed", error=str(exc))
            finally:
                await browser.close()
    except Exception as exc:  # browser launch / unexpected — record, never crash the loop
        result = ReplayResult(status="failed", error=f"{type(exc).__name__}: {exc}")
    finally:
        # Stop heart-beating BEFORE the terminal write — that write is the final
        # liveness signal; a lingering heartbeat could re-stamp a finished row.
        hb_task.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await hb_task

    result_dict = _attach_download_urls(skill_id, recording_id, asdict(result))
    result_dict.update({
        "invocation_id": invocation_id, "started_at": started_at,
        "finished_at": _iso_now(), "dynamic_params": dynamic_params,
    })
    # A1 (spec intake-fetch-column-sampling R-2): capture each download's header so the
    # contract/column gate can validate a browser-recording fetch branch against its REAL
    # columns. Off the event loop (pandas read); best-effort (never fails the test-run).
    try:
        await asyncio.to_thread(_capture_download_columns, store, result_dict, tid)
    except Exception:  # noqa: BLE001 - capture is best-effort; a failure must not abort persist
        logger.debug("test-run: download header capture step errored", exc_info=True)
    try:
        # store._conn/_exec + audit are SYNCHRONOUS (blocking psycopg under a
        # threading lock + a sync SSE publish). The API runs one event loop on a
        # single replica, so calling them inline would stall every other request —
        # offload to a thread.
        await asyncio.to_thread(
            _persist_test_result, store, skill_id=skill_id, recording_id=recording_id,
            tid=tid, payload=result_dict, allow_provisional=allow_provisional,
        )
        await asyncio.to_thread(
            store.audit, event_type="recording.test_run", actor=actor, tenant_id=tid,
            payload={"recording_id": recording_id, "result": _audit_safe_result(result_dict)},
        )
    except Exception:
        logger.exception("failed to persist test-run result for %s", invocation_id)
    finally:
        _test_run_tasks.pop(invocation_id, None)


@router.get("/{skill_id}/recordings")
async def list_recordings(
    skill_id: str,
    p: Principal = Depends(require_permission("recording.manage")),
) -> list[dict]:
    """List recordings for a skill, scoped to tenant."""
    store = _get_store()
    # dev-full-access (temp): list this skill's recordings across ALL tenants.
    if is_dev_full_access(p):
        with store._conn() as c:
            rows = store._fetchall(
                c,
                "SELECT id, version, status, recorded_at, recorded_by, "
                "jsonb_array_length(recorded_steps) AS step_count "
                "FROM skill_recordings WHERE skill_id=%s ORDER BY version DESC",
                (skill_id,),
            )
        return [dict(r) for r in rows]
    tid = _vault_tenant(p)
    with store._conn() as c:
        rows = store._fetchall(
            c,
            "SELECT id, version, status, recorded_at, recorded_by, "
            "jsonb_array_length(recorded_steps) AS step_count "
            "FROM skill_recordings WHERE skill_id=%s AND tenant_id=%s ORDER BY version DESC",
            (skill_id, tid),
        )
    return [dict(r) for r in rows]


@router.get("/{skill_id}/recordings/{recording_id}")
async def get_recording(
    skill_id: str,
    recording_id: str,
    p: Principal = Depends(require_permission("recording.manage")),
    *, allow_provisional: bool = Depends(_legacy_recording_scope),
) -> dict:
    """Get a single recording with full steps."""
    store = _get_store()
    tid = effective_recording_tenant(store, p, recording_id)
    with store._conn() as c:
        if allow_provisional is True:
            row = store._fetchone(
                c, "SELECT * FROM skill_recordings WHERE id=%s AND tenant_id=%s "
                   "AND (skill_id=%s OR source_key=%s)",
                (recording_id, tid, skill_id, skill_id),
            )
        else:
            row = store._fetchone(
                c, "SELECT * FROM skill_recordings WHERE id=%s AND skill_id=%s AND tenant_id=%s",
                (recording_id, skill_id, tid),
            )
    if not row:
        raise HTTPException(404, "recording not found")
    return store._row(row, json_cols=["recorded_steps", "test_result"])


@router.post("/{skill_id}/recordings/{recording_id}/test-run")
async def recording_test_run(
    skill_id: str,
    recording_id: str,
    body: TestRunBody,
    p: Principal = Depends(require_permission("recording.manage")),
    *, allow_provisional: bool = Depends(_legacy_recording_scope),
) -> dict:
    """Execute a test replay of a recording."""
    store = _get_store()
    tid = effective_recording_tenant(store, p, recording_id)
    provisional = allow_provisional is True
    with store._conn() as c:
        select = ("SELECT recorded_steps, session_ref, session_phase_end, dynamic_param_config "
                  "FROM skill_recordings WHERE id=%s ")
        if provisional:
            row = store._fetchone(
                c, select + "AND (skill_id=%s OR source_key=%s) AND tenant_id=%s",
                (recording_id, skill_id, skill_id, tid),
            )
        else:
            row = store._fetchone(
                c, select + "AND skill_id=%s AND tenant_id=%s",
                (recording_id, skill_id, tid),
            )
    if not row:
        raise HTTPException(404, "recording not found")
    rowd = dict(row)
    steps = rowd.get("recorded_steps")
    if isinstance(steps, str):
        steps = json.loads(steps)

    from ..runtime.ai.spec_inputs import extract_recording_param_formats
    from ..runtime.recording_params import RecordingParamError, resolve_param_config
    raw_config = rowd.get("dynamic_param_config") or []
    if isinstance(raw_config, str):
        raw_config = json.loads(raw_config)
    try:
        resolved_params = resolve_param_config(
            raw_config,
            body.dynamic_params,
            formats=extract_recording_param_formats(steps),
        )
    except (RecordingParamError, json.JSONDecodeError) as exc:
        raise HTTPException(
            422, {"error": "INVALID_RECORDING_PARAMS", "message": str(exc)}
        ) from exc

    # Fail-loud date-range guard: an inverted range (from_Date > to_Date) is injected
    # into the portal's date pickers via page.fill(), which bypasses the widget's own
    # "to >= from" constraint — the value never commits and the replay HANGS at the
    # export/download step until timeout, then fails with the opaque "downloaded no
    # file". Reject up-front with an actionable message instead. Generic + fail-open:
    # only a strict from > to is blocked (from == to is a valid single-day range).
    from ..runtime.date_range_validation import assert_valid_date_ranges, DateRangeError
    try:
        assert_valid_date_ranges(resolved_params)
    except DateRangeError as exc:
        raise HTTPException(422, {"error": "INVALID_DATE_RANGE", "message": str(exc)})

    # Authenticate the replay with the recording's OWN captured session unless the
    # caller overrides it — otherwise replay opens the portal's login page and the
    # post-login steps fail ("selector not found at step 0").
    session_id = body.session_id or rowd.get("session_ref")
    storage_state = None
    if session_id:
        vault = _get_vault()
        try:
            blob = vault.get(
                session_id, actor=p.username, roles=p.roles,
                task_id=recording_id, action="test_run", tenant_id=tid,
                caller_kind=p.kind, caller_worker_id=p.worker_id, is_admin=p.is_admin,
            )
        except PermissionError as exc:
            # The captured session is stale (TTL lapsed / revoked) or the caller
            # is not authorized for it. A stale session is an expected lifecycle
            # state — fail FAST with a clear, actionable result (the UI already
            # renders failed runs) instead of launching a browser that would only
            # fail at step 0 on the portal login page, or bubbling a raw 500.
            msg = str(exc)
            if "expired" in msg or "revoked" in msg:
                from dataclasses import asdict
                from ..runtime.replay_engine import ReplayResult
                reason = "hết hạn" if "expired" in msg else "bị thu hồi"
                result_dict = asdict(ReplayResult(
                    status="failed",
                    error=(f"Phiên capture đã {reason} — hãy capture lại recording "
                           "(hoặc chọn một phiên còn hiệu lực) trước khi Test Run."),
                ))
                store.audit(
                    event_type="recording.test_run", actor=p.username, tenant_id=tid,
                    payload={"recording_id": recording_id, "result": _audit_safe_result(result_dict),
                             "session_state": "expired" if "expired" in msg else "revoked"},
                )
                return result_dict
            # tenant mismatch / not owner / not bound → genuine authorization denial
            raise HTTPException(403, f"session access denied: {msg}")
        if blob:
            from ..runtime.session_vault import decode_session_blob
            from ..runtime.session_state import extract_storage_state
            # FULL storage_state (cookies + localStorage/origins) — an OIDC SPA keeps
            # its auth token in localStorage, so cookies alone never authenticate.
            storage_state = extract_storage_state(decode_session_blob(blob))

    # Cap concurrent headless replays so an authenticated caller can't OOM the
    # single-replica API pod (each is a Chromium + a possibly-large export buffer).
    if _inflight_test_runs() >= _MAX_CONCURRENT_TEST_RUNS:
        raise HTTPException(429, {"error": "TEST_RUN_BUSY",
                                  "detail": "Đang có lần chạy thử khác — vui lòng thử lại sau."})

    # A replay can run for tens of minutes (slow legacy portals) — far beyond the
    # HTTP/nginx budget. Start it as a BACKGROUND job and return immediately with an
    # invocation_id; the caller polls GET …/test-run/status. The job persists its
    # result to test_result on completion.
    invocation_id = f"inv_{uuid4().hex[:12]}"
    started_at = _iso_now()
    running = {
        "invocation_id": invocation_id, "status": "running", "started_at": started_at,
        "heartbeat_at": started_at,
        # Live-progress seed (updated by the heartbeat tick during replay): 0 done,
        # no step running yet. The UI reads these to show per-step progress.
        "steps_completed": 0, "current_step_seq": None,
        # Full ReplayResult shape from the first poll on: the UI now renders the
        # RUNNING result too, and its render reads screenshots/downloads — omitting
        # them makes ``.length`` throw on undefined (blank "đã có lỗi" mid-run).
        "total_steps": len(steps), "downloads": [], "screenshots": [],
        "failed_step_seq": None, "error": None, "duration_ms": 0,
        "dynamic_params": resolved_params,
    }
    await asyncio.to_thread(
        _persist_test_result, store, skill_id=skill_id, recording_id=recording_id,
        tid=tid, payload=running, allow_provisional=provisional,
    )
    task = asyncio.create_task(_run_replay_job(
        skill_id=skill_id, recording_id=recording_id, tid=tid, steps=steps,
        storage_state=storage_state,
        session_phase_end=int(rowd.get("session_phase_end") or 0),
        dynamic_params=resolved_params, invocation_id=invocation_id,
        started_at=started_at, actor=p.username,
        allow_provisional=provisional,
    ))
    _test_run_tasks[invocation_id] = task
    return {
        "status": "running", "invocation_id": invocation_id,
        "poll_url": f"/skills/{skill_id}/recordings/{recording_id}/test-run/status?invocation_id={invocation_id}",
    }


@router.get("/{skill_id}/recordings/{recording_id}/test-run/status")
async def recording_test_run_status(
    skill_id: str,
    recording_id: str,
    invocation_id: str | None = Query(None),
    p: Principal = Depends(require_permission("recording.manage")),
    *, allow_provisional: bool = Depends(_legacy_recording_scope),
) -> dict:
    """Poll the latest test-run result for a recording (async job, see POST).

    Returns the stored ``test_result`` JSON: ``status`` ∈ running|success|failed,
    plus ``downloads`` (each with a ``download_url``) and ``error`` when failed.
    """
    store = _get_store()
    tid = effective_recording_tenant(store, p, recording_id)
    provisional = allow_provisional is True
    found, tr = await asyncio.to_thread(
        _read_test_result, store, skill_id, recording_id, tid,
        allow_provisional=provisional,
    )
    if not found:
        raise HTTPException(404, "recording not found")
    if not tr:
        return {"status": "none"}
    # Stale-"running" recovery: a pod restart / task cancellation leaves the row
    # stuck at "running" forever (the job never writes a terminal result). If it has
    # exceeded the longest a replay can legitimately run (download floor + grace),
    # report it as failed so the client stops polling instead of hanging 60 min.
    if _is_stale_running(tr):
        return {**tr, "status": "failed",
                "error": "Lần chạy thử không hoàn tất (có thể do dịch vụ khởi động lại) — hãy chạy lại."}
    # If the caller asks about a specific invocation that isn't the one stored, the
    # stored run either superseded it or hasn't written yet — report still running.
    if invocation_id and tr.get("invocation_id") and tr.get("invocation_id") != invocation_id:
        return {"status": "running", "invocation_id": invocation_id, "note": "superseded_or_pending"}
    return tr


@router.get("/{skill_id}/recordings/{recording_id}/test-run/file")
async def test_run_download_file(
    skill_id: str,
    recording_id: str,
    key: str = Query(..., description="S3 key returned by the test-run download entry"),
    p: Principal = Depends(current_principal_or_token),
    *, allow_provisional: bool = Depends(_legacy_recording_scope),
):
    """Stream a file downloaded during a test-run.

    Uses ``current_principal_or_token`` (accepts the JWT via ``?t=``) so the
    result's ``download_url`` works as a plain ``<a href>`` click, matching the
    artifact/source-file download endpoints. The key must live under the
    caller's tenant + recording prefix; streaming through the API (not a
    presigned redirect) keeps it reachable when MinIO is cluster-internal.
    """
    # role-parameterization P1: same gate as every recording endpoint
    # (require_permission("recording.manage") — identical default role set),
    # routed through the one dual-read evaluator instead of a literal tuple.
    from .authz_evaluator import authorize
    if not authorize(p, "recording.manage").allow:
        raise HTTPException(403, "insufficient role")
    store = _get_store()
    tid = effective_recording_tenant(store, p, recording_id)
    provisional = allow_provisional is True
    _resolve_owner_key(store, key=skill_id, recording_id=recording_id,
                       tid=tid, allow_provisional=provisional)
    if not _valid_test_run_key(key, tid, recording_id):
        raise HTTPException(403, {"error": "KEY_OUT_OF_SCOPE",
                                  "message": "key is outside the tenant/recording scope"})
    try:
        obj = _s3_client().get_object(Bucket=settings.s3_bucket, Key=key)
        body = obj["Body"].read()
        ctype = obj.get("ContentType") or "application/octet-stream"
    except Exception as exc:
        raise HTTPException(404, f"test-run file not found: {exc}")
    return Response(content=body, media_type=ctype,
                    headers={"Content-Disposition": _content_disposition(Path(key).name)})


from .routes_recording_versions import (  # noqa: E402
    router as _versions_router,
    recording_update,  # noqa: F401 - compatibility export
    recording_detect,  # noqa: F401 - compatibility export
    recording_rerecord,  # noqa: F401 - compatibility export
    recording_versions,  # noqa: F401 - compatibility export
    recording_rollback,  # noqa: F401 - compatibility export
    recording_diff,  # noqa: F401 - compatibility export
)

router.include_router(_versions_router)
