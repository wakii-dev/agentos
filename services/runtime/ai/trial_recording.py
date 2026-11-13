"""Browser-recording-replay helpers for the Mode B real trial (R-11 / R-13).

Extracted from ``trial_runner`` for code-health (file-size) reasons; behaviour is
byte-identical. ``_replay_recording_fetch`` replays a skill's TAUGHT browser
recording for real (the EXACT production wiring,
``resolve_browser_recording_fetch_data``) and ``_test_run_fetch_data`` reuses the
download a GREEN recording test-run already persisted. Both are imported back into
``trial_runner`` (re-export) so ``run_real_trial``'s call sites + any test importing
them keep working unchanged.
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("agentos.ai.trial_recording")

# A trial is a PREVIEW (R-11/R-13): it proves the team runs on REAL fetched data, not the
# full production reconcile. A portal export is routinely huge (a month of data — ~600 MB),
# and the robust reader runs an encoding×delimiter detection grid, so reading it IN FULL
# here would parse it many times over and OOM/timeout the trial process. Cap the preview to
# a generous sample — enough to exercise every transform on real columns, bounded in memory.
_TRIAL_FETCH_SAMPLE_ROWS = 100_000
_FETCH_RECEIPTS_KEY = "__fetch_receipts__"


def _replay_recording_fetch(
    skill: dict,
    *,
    run_id: str | None,
    tenant_id: str | None,
    session_worker_map: dict,
    store: Any | None,
    reference_time: Any | None = None,
    runtime_inputs: dict | None = None,
) -> tuple[dict | None, dict | None]:
    """Mode B: replay the skill's TAUGHT browser-recording fetch op(s) for real and
    return ``({op_id: DataFrame}, failure)`` — the first feeds the interpreter (reusing
    the EXACT production wiring ``resolve_browser_recording_fetch_data``); the second is
    a DISPLAY-ONLY classification of WHY the replay could not produce data, so the trial
    UI can surface the right, actionable CTA instead of a generic "fetch not ready".

    ``fetch_data`` is ``None`` when the skill has no recording-backed fetch, OR when the
    replay cannot run — in which case the interpreter's fetch op fail-closes to
    ``FetchNotAvailable`` → an honest "simulated", never a false green.

    ``failure`` is ``None`` on success / no-recording / incomplete-context, else
    ``{error_code, detail, skill_id, recording_id, op_id}`` where ``error_code`` is:
      • ``"session"``          — the skill's bound login session is missing / expired;
        DETERMINISTIC + user-fixable by binding a fresh session (the gold-standard
        ``SessionNotBoundError`` → "bind a login session" CTA);
      • ``"recording_replay"`` — the recording replayed but downloaded nothing / a
        selector failed; the recording needs RE-TEACHING.
    It is set ONLY when no real data could be obtained (the test-run fallback was also
    empty); a successful replay or a reused test-run download clears it (the skill runs
    for real). Per-skill, classification-only — it never raises (one un-bound skill must
    not crash the whole trial) and never flips the honest status to green.
    """
    spec = skill.get("skill_spec")
    if not isinstance(spec, dict):
        return None, None
    from .spec_inputs import _is_recording_fetch_op, _is_real_recording_id

    rec_ops = [
        op for op in (spec.get("operations") or [])
        if _is_recording_fetch_op(op)
        and _is_real_recording_id((op.get("params") or {}).get("recording_id"))
    ]
    if not rec_ops:
        return None, None  # no taught recording to replay → Mode B is sample-only here
    skill_id = spec.get("skill_id")
    first_op = rec_ops[0]
    first_rid = (first_op.get("params") or {}).get("recording_id")
    if store is None or not tenant_id:
        # Honest: the replay context is incomplete (infra, not user-actionable), so the
        # fetch is simulated, not green — and NOT classified as a fixable failure.
        logger.info(
            "Mode B recording replay skipped for skill %r — missing run context "
            "(store=%s tenant=%s); fetch will show simulated",
            skill_id, store is not None, bool(tenant_id),
        )
        return None, None

    fetch_data: dict | None = None
    fetch_receipts: dict = {}
    failure: dict | None = None

    # Primary path: the live in-process replay (the EXACT production wiring) — needs a
    # bound login session. The api process can launch Playwright, so this runs the real
    # browser. ``resolve_browser_recording_fetch_data`` reads the bound session + tenant
    # through ``inputs`` exactly as the production activity builds its ctx.
    if session_worker_map:
        import asyncio

        from services.runtime.activities.recording_fetch import (
            resolve_browser_recording_fetch_data,
        )
        from ..operations.base import SessionNotBoundError

        replay_inputs = {**(runtime_inputs or {}),
            "_session_worker_map": session_worker_map, "_run_chain": tenant_id,
            "_coverage_reference_at": reference_time,
        }
        coro = resolve_browser_recording_fetch_data(
            spec, None, run_id=run_id, task_id=skill_id,
            inputs=replay_inputs, store=store,
        )
        try:
            resolved = asyncio.run(coro)
            fetch_data = (resolved or {}).get("fetch_data") if isinstance(resolved, dict) else None
            fetch_receipts = (resolved or {}).get("fetch_receipts") or {}
        except SessionNotBoundError as exc:
            # DETERMINISTIC + user-fixable: the skill's bound login session is missing or
            # expired. Classify as 'session' so the trial shows the bind-session CTA (the
            # same remediation the run page offers), carrying the skill/recording the
            # typed error already identifies so the CTA targets the right step.
            coro.close()
            failure = {
                "error_code": "session", "detail": str(exc),
                # ``SessionNotBoundError.worker_id`` is the ROSTER worker the missing
                # session was bound to (``session_worker_binding``), NOT this node's
                # skill id — v2 conflated both under ``agent_id`` (naming-ignore: names
                # the v2 field whose split this comment explains). The CTA targets the
                # skill being replayed, and this function replays exactly one spec, so
                # the local ``skill_id`` is authoritative.
                "skill_id": skill_id,
                "recording_id": getattr(exc, "recording_id", None) or first_rid,
                "op_id": getattr(exc, "op_id", None) or first_op.get("id"),
            }
            logger.info("Mode B replay for skill %r — session unavailable (→ bind CTA): %s",
                        skill_id, exc)
        except Exception as exc:  # noqa: BLE001 - the recording replayed but produced
            # nothing / a selector failed → re-teach. Falls through to the test-run
            # download below; only if THAT is also empty does this surface, NOT a false green.
            coro.close()
            failure = {
                "error_code": "recording_replay", "detail": str(exc),
                "skill_id": skill_id, "recording_id": first_rid, "op_id": first_op.get("id"),
            }
            logger.info("Mode B in-process replay for skill %r failed (→ test-run "
                        "fallback / re-teach): %s", skill_id, exc)
    else:
        # A TAUGHT recording but NO bound login session at all (none captured/expired) →
        # the same DETERMINISTIC, user-fixable case as SessionNotBound: classify 'session'
        # so the user gets the bind CTA rather than a dead-end generic fetch-not-ready.
        failure = {
            "error_code": "session",
            "detail": (f"recording replay for skill {skill_id!r} has no bound login "
                       f"session — bind a login session for this step and re-run"),
            "skill_id": skill_id, "recording_id": first_rid, "op_id": first_op.get("id"),
        }

    # Fallback: a GREEN recording test-run already replayed this recording on the real
    # browser worker (the studio's "verify" step) and persisted the downloaded file. Reuse
    # that download as the fetch op's data so the skill is HONESTLY verified — the data is
    # REAL (browser-downloaded, never synthesized). This is what makes a portal team
    # publish-eligible: the in-trial live replay needs a bound session + a working
    # in-process browser, but the recording test-run is the canonical real verification
    # and its artifact IS the real fetch output. No green test-run → fetch stays simulated.
    if not fetch_data:
        fetch_data = _test_run_fetch_data(store, rec_ops, tenant_id)
        if fetch_data:
            fetch_receipts = fetch_data.pop(_FETCH_RECEIPTS_KEY, {})
            failure = None  # got REAL data → the skill runs for real, not a failure
    if fetch_data and fetch_receipts:
        fetch_data[_FETCH_RECEIPTS_KEY] = fetch_receipts
    return (fetch_data or None), failure


def _test_run_fetch_data(store: Any, rec_ops: list[dict], tenant_id: str) -> dict | None:
    """``{op_id: DataFrame}`` from each rec op's recording's latest GREEN test-run
    download (``skill_recordings.test_result``). The test-run replayed on the real
    browser worker and persisted the downloaded file to MinIO — reusing it gives the
    fetch op REAL data without re-launching a browser in the trial process. Returns
    None when no recording has a green, download-bearing test-run (→ honest simulated).
    Never raises: a load failure for one op drops that op, not the whole trial."""
    import json

    from services.runtime.specs.artifact_data import resolve_download_data

    out: dict = {}
    receipts: dict = {}
    for op in rec_ops:
        op_id = op.get("id")
        rid = (op.get("params") or {}).get("recording_id")
        if not op_id or not rid:
            continue
        try:
            with store._conn() as c:  # noqa: SLF001 - same store door the trial already uses
                row = store._fetchone(
                    c, "SELECT recorded_steps, test_result FROM skill_recordings "
                    "WHERE id=? AND tenant_id=?",
                    (rid, tenant_id),
                )
        except Exception as exc:  # noqa: BLE001
            logger.info("test-run fallback: test_result read failed for %s: %s", rid, exc)
            continue
        tr = (dict(row).get("test_result") if row else None)
        if isinstance(tr, str):
            try:
                tr = json.loads(tr)
            except (ValueError, TypeError):
                tr = None
        if not isinstance(tr, dict) or tr.get("status") not in ("success", "succeeded"):
            continue
        downloads = tr.get("downloads") or []
        if not downloads:
            continue
        key = (downloads[0] or {}).get("minio_key")
        if not key:
            continue
        try:
            params = op.get("params") or {}
            out[op_id] = resolve_download_data(
                store, downloads[0], max_rows=_TRIAL_FETCH_SAMPLE_ROWS,
                sheet=params.get("sheet"), sheet_pattern=params.get("sheet_pattern"),
            )
            # The frame and receipt must describe the same test-result snapshot.
            receipt = _test_run_receipt(rid, dict(row).get("recorded_steps"), tr)
            if receipt:
                receipt["pagination_complete"] = len(out[op_id]) < _TRIAL_FETCH_SAMPLE_ROWS
                receipts[op_id] = receipt
        except Exception as exc:  # noqa: BLE001
            logger.info("test-run fallback: download load failed for %s (%s): %s",
                        rid, key, exc)
    if receipts:
        out[_FETCH_RECEIPTS_KEY] = receipts
    return out or None


def _test_run_receipt(recording_id: str, raw_steps: Any, test_result: dict) -> dict | None:
    """Legacy test results without date evidence remain usable for previews only."""
    from services.runtime.activities.source_coverage import (
        build_recording_receipt, recording_has_date_control, recording_param_keys,
    )

    try:
        return build_recording_receipt(
            recording_id=recording_id,
            param_keys=recording_param_keys(raw_steps),
            dynamic_params=test_result.get("dynamic_params") or {},
            reference_at=test_result.get("started_at") or test_result.get("finished_at"),
            has_date_control=recording_has_date_control(raw_steps),
            requested_params=test_result.get("dynamic_params") or {},
        )
    except ValueError:
        return None


def split_replay_payload(payload: dict | None) -> tuple[dict | None, dict]:
    if not payload:
        return payload, {}
    clean = dict(payload)
    return clean, clean.pop(_FETCH_RECEIPTS_KEY, {})


def attach_fetch_receipt(
    outputs: dict | None, receipts: dict, graph: dict, skill_id: str,
    produced_outputs: dict[str, Any],
) -> None:
    if not outputs:
        return
    if receipts:
        from services.runtime.specs.fetch_receipt_output import receipt_outputs
        outputs.update(receipt_outputs({"fetch_receipts": receipts}, {}))
        return
    if "fetch_receipt" in outputs:
        return
    predecessors = [edge.get("source") for edge in (graph.get("edges") or [])
                    if edge.get("target") == skill_id]
    upstream = [(produced_outputs.get(step_id) or {}).get("fetch_receipt")
                for step_id in predecessors
                if (produced_outputs.get(step_id) or {}).get("fetch_receipt")]
    if len(upstream) == 1:
        outputs["fetch_receipt"] = upstream[0]


def apply_replay_failure(result: dict, failure: dict) -> None:
    """Enrich a simulated replay result without changing its honest status."""
    meta = dict(result.get("error_meta") or {})
    for key in ("error_code", "detail", "op_id", "skill_id", "recording_id"):
        if failure.get(key):
            meta[key] = failure[key]
    result["error_meta"] = meta
    if failure.get("detail"):
        result["output_summary"] = f"Mô phỏng (dữ liệu mẫu) — {failure['detail']}"
