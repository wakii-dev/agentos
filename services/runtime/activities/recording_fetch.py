"""Recording-replay fetch activity (R-06..R-08) — the runtime submitter.

When a workflow fetch step authenticates by replaying a taught browser recording
(a portal with no API, only a web UI), this activity builds a ``browser_recording``
FetchJob and drives a per-invocation BrowserWorker. The BrowserWorker reads the
bound login session via the service-principal endpoint (worker↔chain scoped, R-03)
and replays the recording to fetch evidence.

This is opt-in per step (``access_method=browser_recording``); the existing
direct-read tax sources (CQT/BI/einvoice in ``live_fetch.py``) are unchanged.

VERIFICATION: unit-tested with a fake worker + synthetic recording. End-to-end
against a REAL portal + a REAL captured recording needs real credentials and has
NOT been run unattended — see docs/specs/recording-replay-submitter.html.
"""
from __future__ import annotations

import logging
import json
from uuid import uuid4

from . import register
from .live_fetch import _resolve_run_chain, _resolve_session_worker_map

logger = logging.getLogger(__name__)


def _recording_dynamic_params(ctx: dict, dynamic_params: dict | None) -> dict[str, str]:
    """Resolve the exact scalar parameters that will be sent to the replay worker."""
    params = dict(dynamic_params or {})
    inputs = ctx.get("inputs") or {}
    nested = inputs.get("_inputs") if isinstance(inputs.get("_inputs"), dict) else {}
    reserved = {"date_range", "column_map", "live_mode", "chain", "initiator", "run_id"}
    for source in (inputs, nested):
        for key, value in (source or {}).items():
            if not isinstance(key, str) or key.startswith("_") or key in reserved:
                continue
            if isinstance(value, str) or (
                isinstance(value, (int, float)) and not isinstance(value, bool)
            ):
                params.setdefault(key, str(value))
    date_range = inputs.get("date_range") or nested.get("date_range") or {}
    if isinstance(date_range, dict):
        if date_range.get("from"):
            params.setdefault("date_from", str(date_range["from"]))
        if date_range.get("to"):
            params.setdefault("date_to", str(date_range["to"]))
    return params


def _run_values_over_defaults(ctx: dict, defaults: dict | None) -> dict:
    """The op's DSL ``dynamic_params`` are DEFAULTS: a value the user supplied for this
    run (non-blank scalar run input, or the run's ``date_range``) wins; a blank or absent
    run value leaves the default in place (owner decision ported from v2 4b49bf85 —
    "replay uses the dates the user entered"). The recording's saved param schema is
    applied AFTER this by ``_resolved_recording_params`` and stays authoritative."""
    run_values = {
        key: value for key, value in _recording_dynamic_params(ctx, {}).items()
        if value.strip()
    }
    return {**dict(defaults or {}), **run_values}


def _resolved_recording_params(store, recording_id: str, tenant_id: str, supplied: dict | None):
    """Resolve the recording's saved param config over the run's values.

    Ported from v2 (lost in the v3 codemod — every parameterised replay raised
    ``NameError``). An absent config is a no-op (the run's values pass through)."""
    if not all(hasattr(store, name) for name in ("_conn", "_fetchone")):
        return supplied  # lightweight unit/test adapters carry no recording rows
    with store._conn() as conn:  # noqa: SLF001 - runtime store boundary
        row = store._fetchone(  # noqa: SLF001
            conn,
            "SELECT dynamic_param_config, recorded_steps FROM skill_recordings "
            "WHERE id=? AND tenant_id=?",
            (recording_id, tenant_id),
        )
    if not row:
        raise RuntimeError(f"recording {recording_id!r} not found for run tenant")
    data = dict(row)
    config = data.get("dynamic_param_config") or []
    steps = data.get("recorded_steps") or []
    if isinstance(config, str):
        config = json.loads(config)
    if isinstance(steps, str):
        steps = json.loads(steps)
    if not config:
        return supplied
    from ..ai.spec_inputs import extract_recording_param_formats
    from ..recording_params import resolve_param_config
    return resolve_param_config(config, supplied, formats=extract_recording_param_formats(steps))


def _build_recording_job(ctx: dict, session_key: str, recording_id: str, dynamic_params: dict | None):
    """Build a ``browser_recording`` FetchJob from run ctx (pure, no I/O — testable).

    Fails closed: the session must have a run-start-bound fetch worker, the run
    must carry its identity-derived chain (tenant), and a recording_id is
    required — otherwise the replay cannot be tenant-scoped or located.

    BYOT O-5: the job also carries WHO the run acts for (``on_behalf_of``). A run
    that names nobody is NOT widened to "use whatever session is bound" — the
    session read then fails closed and the step surfaces ``awaiting_login``.
    """
    from ..browser_worker import FetchJob
    from ..session_runner_gate import resolve_run_actor
    worker_map = _resolve_session_worker_map(ctx)
    worker_id = worker_map.get(session_key)
    if not worker_id:
        raise RuntimeError(
            f"session '{session_key}' has no bound fetch worker (run-start binding missing)"
        )
    chain = _resolve_run_chain(ctx)
    if not chain:
        raise RuntimeError("run chain (tenant) missing — cannot tenant-scope recording replay")
    if not recording_id:
        raise RuntimeError("recording_id required for a browser_recording fetch")
    # Feed the run's own date range into the recording's date params so a taught
    # date_field bound to {{runtime.date_from}}/{{runtime.date_to}} replays the
    # run's period — not the literal date captured while recording. Explicit defaults
    # remain authoritative; the receipt later proves they match the requested values.
    params = _recording_dynamic_params(ctx, dynamic_params)
    # Same ctx traversal as _resolve_run_chain: in-process puts run inputs at
    # ctx["inputs"]; the Temporal worker nests them under ctx["inputs"]["_inputs"].
    # BUG #2: surface the recording's OWN runtime params. The run form (RunNew) now
    # renders a field per {{runtime.<key>}} the recording binds (e.g. from_Date /
    # to_Date) and sends them as TOP-LEVEL run inputs. Forward each scalar run input
    # as a dynamic_param under its own key so the replay's _substitute resolves
    # {{runtime.from_Date}} from the input named "from_Date". Only str/number/bool
    # scalars are forwarded (a dict/list input — date_range, column_map, the wiring
    # keys — is not a placeholder value); reserved/internal keys (leading "_",
    # date_range, column_map, live_mode, chain) are skipped. setdefault keeps an
    # explicit DSL dynamic_param authoritative.
    return FetchJob(
        job_id=f"rec_{uuid4().hex[:12]}",
        url="",  # the recording drives navigation
        auth_key=session_key,
        extract={},
        task_id=ctx.get("task_id"),
        run_id=ctx.get("run_id"),
        tenant_id=chain,
        access_method="browser_recording",
        recording_id=recording_id,
        worker_id=worker_id,
        dynamic_params=params,
        on_behalf_of=resolve_run_actor(ctx),
    )


@register("fetch_via_recording")
async def fetch_via_recording(
    ctx: dict,
    *,
    session_key: str,
    recording_id: str,
    dynamic_params: dict | None = None,
    _worker=None,  # test seam: inject a fake BrowserWorker (no real browser/DB)
) -> dict:
    """Replay a taught browser recording to fetch a source, returning evidence.

    Q2: one BrowserWorker per invocation — Playwright launches + closes its own
    chromium inside ``_fetch_via_recording``, so there is no shared/pooled state
    to leak across runs.
    """
    job = _build_recording_job(ctx, session_key, recording_id, dynamic_params)
    worker = _worker
    if worker is None:
        from ..browser_worker import BrowserWorker
        from services.runtime.store import Store
        # The browser_recording branch of BrowserWorker._handle reads the bound
        # session via the service-principal endpoint (runtime_session_client),
        # NOT the vault — self.vault is only touched by the real/mock direct-read
        # path, which this job never reaches. Passing vault=None avoids coupling
        # this activity to AGENTOS_DB_URL/AGENTOPS_VAULT_KEY (which SessionVault()
        # would require) for env it does not use. The store IS required (recording
        # load + artifact register), so fail-closed if it cannot be constructed.
        worker = BrowserWorker(vault=None, store=ctx.get("store") or Store())
    # One-shot processing (same pattern as FetchWorker.fetch_invoice).
    result = await worker._handle(job)  # noqa: SLF001
    if not result.get("ok"):
        err = result.get("error") or result
        # BYOT O-5: the bound session is not usable BY THIS PERSON (owned by somebody
        # else, or their own has expired). Resolvable by exactly one action — that
        # person logs in — so the shift PARKS (inbox notice + `awaiting_login`) and
        # fails with the `awaiting_login` type naming the portal, NEVER by falling
        # back to whoever's session happens to be bound. The workflow then waits for
        # that login and re-dispatches THIS step (session_resume).
        from ..session_runner_gate import AWAITING_LOGIN_CODE
        if result.get("resolution_code") == AWAITING_LOGIN_CODE:
            from ..session_resume import park_and_raise_awaiting_login, park_context
            park = park_context(ctx)
            # ctx carries the store on the Temporal path; fall back to the worker's
            # own store (the in-process path constructs it above). A missing store
            # only costs the inbox notice — park_login_wait degrades to None and the
            # raise below still fires, i.e. today's hard failure, never a silent pass.
            await park_and_raise_awaiting_login(
                park["store"] or getattr(worker, "store", None),
                run_id=park["run_id"], tenant_id=park["tenant_id"] or job.tenant_id,
                step_id=park["step_id"], on_behalf_of=job.on_behalf_of,
                source_system=result.get("source_system"),
                target_url=result.get("target_url"), worker_id=job.worker_id,
                recording_id=recording_id, session_key=session_key)
        # "session unavailable" = the worker's BOUND login session is missing/expired/
        # forbidden (browser_worker._handle's RuntimeSessionError branch). This is
        # DETERMINISTIC + user-fixable by binding a fresh session, so raise the typed
        # SessionNotBoundError: it fails the run FAST (non_retryable, not a retry-storm)
        # AND the run page classifies it as a SESSION failure → shows the "bind a login
        # session" CTA. The message embeds worker '<id>' so the bind dialog targets the
        # right step (skillIdFromReason). A transient "session fetch failed" (network/
        # Keycloak) stays a retryable RuntimeError. Other replay failures (selector/no
        # file) also stay RuntimeError — those need a re-teach, not a session bind.
        if isinstance(err, str) and "session unavailable" in err:
            from ..operations.base import SessionNotBoundError
            raise SessionNotBoundError(
                f"recording replay for worker {job.worker_id!r} could not start — its "
                f"bound login session is unavailable or expired; bind a fresh login "
                f"session for this step and re-run",
                worker_id=job.worker_id, recording_id=recording_id)
        raise RuntimeError(f"recording replay failed: {err}")
    logger.info("recording replay ok (job=%s recording=%s)", job.job_id, recording_id)
    return result


def _session_key_for_worker(ctx: dict, worker_id: str | None) -> str | None:
    """The login session_key bound to this fetch worker at run start — the reverse of
    the ``{session_key: worker_id}`` map. None when the worker has no bound session."""
    if not worker_id:
        return None
    for skey, aid in (_resolve_session_worker_map(ctx) or {}).items():
        if aid == worker_id:
            return skey
    return None


def _recording_session_key(ctx: dict, grant) -> str | None:
    """The login THIS recording replays with — re-resolved on every dispatch (#490, R-11).

    Recording first: the recording's own live ``session_ref`` (run start's priority 1
    too). A self-owned recording without one falls back to the run-start session bound
    to its worker (workflow snapshot / legacy binding, ``_session_worker_map``); a
    cross-skill (library) usage never does — its usages share no worker identity that
    could tell their portals apart. ``runner_session_for_worker`` then applies BYOT: keep
    the key when this run may read it, else the runner's own bound session on the SAME
    portal. The pick is threaded into ``ctx`` under the recording's login identity, so
    ``_build_recording_job`` reads it as that worker. The vault still enforces binding +
    tenant + owner on whatever is chosen here."""
    from ..session_binding_resolver import runner_session_for_worker
    from ..session_runner_gate import resolve_run_actor

    mapped = grant.session_ref
    if mapped is None and grant.self_owned:
        mapped = _session_key_for_worker(ctx, grant.worker_id)
    key = runner_session_for_worker(
        ctx.get("store"), worker_id=grant.worker_id, tenant_id=_resolve_run_chain(ctx),
        on_behalf_of=resolve_run_actor(ctx), mapped_key=mapped,
        same_portal_only=not grant.self_owned)
    worker_map = _resolve_session_worker_map(ctx)
    if key and grant.worker_id and worker_map.get(key) != grant.worker_id:
        inputs = dict(ctx.get("inputs") or {})
        inputs["_session_worker_map"] = {**worker_map, key: grant.worker_id}
        ctx["inputs"] = inputs
    return key


async def resolve_browser_recording_fetch_data(
    skill_spec: dict, fetch: dict | None, *, run_id, task_id, inputs: dict, store,
) -> dict:
    """Replay every TAUGHT browser-recording fetch op in ``skill_spec`` and inject the
    downloaded + parsed file as the op's ``fetch_data[op_id]`` — so the interpreter's
    ``fetch`` op returns the freshly-downloaded data instead of needing a user upload.
    This is the run-path wiring that turns a taught recording into live run data.

    A fetch op qualifies when ``params.source == 'recording'`` AND
    ``params.access_method == 'browser_recording'`` AND it carries a REAL recording_id
    (NOT the ``rec_pending_*`` not-yet-taught sentinel). Pending/absent recordings are
    left untouched (the worker still surfaces "Cần dạy"; the fixture / FetchNotAvailable
    path applies). Runs ONLY in the prod ``run_skill_spec`` activity (a browser-capable
    worker); the dev executor's golden runs carry no real recordings → no-op there.

    Fail-closed: a taught op with no bound login session, or a replay that downloads
    nothing and takes no screenshot / cannot be parsed, RAISES (never a silent empty
    frame). A screenshot-only replay yields the table of its PNG refs (R-3)."""
    # R-7: the recording family's OTHER mode — a recording replayed on the person's
    # own machine (``access_method=device_recording``) — lands its file in the same
    # ``fetch_data`` slot, read from the machine step's object key.
    from .device_download import resolve_device_recording_fetch_data

    fetch = resolve_device_recording_fetch_data(
        skill_spec, fetch, run_id=run_id, task_id=task_id, inputs=inputs, store=store)
    ops = (skill_spec or {}).get("operations") or []
    rec_ops = [
        op for op in ops
        if op.get("kind") == "fetch"
        and (op.get("params") or {}).get("source") == "recording"
        and (op.get("params") or {}).get("access_method") == "browser_recording"
    ]
    if not rec_ops:
        return dict(fetch or {})

    from ..ai.operation_synthesizer import is_pending_recording
    from ..specs.artifact_data import resolve_download_data

    out = dict(fetch or {})
    fetch_data = dict(out.get("fetch_data") or {})
    fetch_receipts = dict(out.get("fetch_receipts") or {})
    # spec excel-multi-sheet-selection OQ-1: N ops reading N sheets of ONE recording share a
    # single replay (keyed by recording id) — one download, each op parses its own sheet.
    replays: dict[tuple, dict] = {}
    ctx = {"run_id": run_id, "task_id": task_id, "store": store, "inputs": inputs}
    from ..recording_authority import authorize_recording_replay

    for op in rec_ops:
        op_id = op.get("id")
        rec_id = (op.get("params") or {}).get("recording_id")
        if not rec_id or is_pending_recording(rec_id):
            continue  # not taught yet — leave to the needs-teaching / fixture path
        if op_id in fetch_data:
            continue  # already supplied (e.g. a fixture snapshot in a trial)
        # R-11: authority + login are scoped to the RECORDING (tenant + named by this
        # step), not to skill_spec.skill_id — a library skill step replays its own one.
        grant = authorize_recording_replay(store, recording_id=rec_id, op_id=op_id,
                                           tenant_id=_resolve_run_chain(ctx),
                                           skill_spec=skill_spec)
        worker_id = grant.worker_id
        session_key = _recording_session_key(ctx, grant)
        if not session_key:
            # DETERMINISTIC (no retry can conjure a missing binding) → SessionNotBoundError
            # ⊂ OperationError fails the run FAST (non_retryable) instead of retry-storming
            # for many minutes. Carries worker_id/recording_id for the targeted re-bind CTA.
            from ..operations.base import SessionNotBoundError
            raise SessionNotBoundError(
                f"browser-recording fetch {op_id!r} (recording {rec_id}) has no bound "
                f"login session for worker {worker_id!r} — bind a session at run start",
                op_id=op_id, worker_id=worker_id, recording_id=rec_id)
        # portal-v2 ER: resolve this op's dynamic params (date range, etc.) before replay.
        configured_params = _resolved_recording_params(
            store,
            rec_id,
            _resolve_run_chain(ctx),
            _run_values_over_defaults(ctx, (op.get("params") or {}).get("dynamic_params")),
        )
        # #1619: ONE value = the replay request. ``_build_recording_job`` derives the job's
        # params with this same pure function (idempotent here — every run key is already
        # set), so the cache key, the replay and the receipt below all see exactly what is
        # sent; the receipt can never claim a period the replay did not request.
        replay_params = _recording_dynamic_params(ctx, configured_params)
        # ci replay-dedup cache — but keyed by (recording, resolved params): two ops sharing a
        # recording_id yet differing params MUST NOT reuse each other's replay (that would be a
        # silent-wrong parameter bleed). Same recording + same params → reuse the fetched evidence.
        cache_key = (rec_id, repr(sorted(replay_params.items())))
        if cache_key not in replays:
            replays[cache_key] = await fetch_via_recording(
                ctx,
                session_key=session_key,
                recording_id=rec_id,
                dynamic_params=replay_params,
            )
        result = replays[cache_key]
        # ``_handle`` returns the EvidenceBundle under ``evidence`` (``ok``/``mode``/
        # ``evidence``), so the downloaded files are ``evidence.downloads`` — a list of
        # ``{filename, artifact_id, size_bytes}`` — NOT a top-level ``downloads`` key.
        # Reading the wrong key silently yielded [] → "downloaded no file" on a replay
        # that actually downloaded (the run-path bug this fixes).
        evidence = result.get("evidence") or {}
        downloads = evidence.get("downloads") or []
        # Spec recording-screenshot-evidence R-3: a recording whose deliverable is its
        # ``screenshot`` steps downloads nothing — its result is the table of stored PNG
        # refs (one row per shot). A downloaded file stays the result when there is one;
        # neither a file nor a shot fails loud as before.
        shots = [s for s in evidence.get("screenshots") or [] if s.get("ref")]
        if not downloads and not shots:
            raise RuntimeError(
                f"browser-recording fetch {op_id!r} replayed recording {rec_id} but "
                f"downloaded no file and took no screenshot")
        params = op.get("params") or {}
        if downloads:
            fetch_data[op_id] = resolve_download_data(
                store, downloads[0], run_id=run_id, step_id=op_id,
                sheet=params.get("sheet"), sheet_pattern=params.get("sheet_pattern"))
        else:
            from ..replay.screenshot import screenshot_table
            fetch_data[op_id] = screenshot_table(shots)
        if not all(hasattr(store, name) for name in ("_conn", "_fetchone", "_now")):
            continue  # lightweight unit/test adapters do not provide runtime receipt metadata
        with store._conn() as connection:  # noqa: SLF001 - runtime store boundary
            row = store._fetchone(  # noqa: SLF001
                connection,
                "SELECT recorded_steps FROM skill_recordings WHERE id=? AND tenant_id=?",
                (rec_id, _resolve_run_chain(ctx)),
            )
            run = store._fetchone(  # noqa: SLF001
                connection, "SELECT started_at FROM runs WHERE run_id=?", (run_id,),
            ) if run_id else None
        from .source_coverage import (
            build_recording_receipt, recording_has_date_control, recording_param_keys,
        )
        nested = inputs.get("_inputs") if isinstance(inputs.get("_inputs"), dict) else {}
        reference_at = (
            inputs.get("_coverage_reference_at") or nested.get("_coverage_reference_at")
            or ((dict(run).get("started_at")) if run else None) or store._now()
        )
        raw_steps = dict(row).get("recorded_steps") if row else None
        fetch_receipts[op_id] = build_recording_receipt(
            recording_id=rec_id,
            param_keys=recording_param_keys(raw_steps),
            dynamic_params=replay_params,  # what was SENT (coverage checks it vs requested)
            reference_at=reference_at, has_date_control=recording_has_date_control(raw_steps),
            requested_params=_recording_dynamic_params(ctx, {}),
        )

    out["fetch_data"] = fetch_data
    if fetch_receipts:
        out["fetch_receipts"] = fetch_receipts
    return out
