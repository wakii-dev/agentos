"""Full Validation job helper for the portal-v2 setup facade (spec §(k) / T-B10).

Async start + poll glue behind ``POST/GET /v2/setup/teams/{id}/full-validate``
(``routes_v2_setup_build``). This module owns the api-layer plumbing so the route
file stays under its LOC budget and stays a thin auth+compose lane:

  * read the FULL uploaded artifacts (NOT the 5-row ``row_sample``) for the session's
    ``input_slots`` / ``expected_slot`` through the SAME canonical full-file reader the
    Mode-B trial uses (``services.runtime.specs.upload_data._read_one_ref`` → MinIO /
    local-FS + document dispatch), keyed by slot → binding via the stable FILENAME
    identity (the sample-columns slot is keyed by ``slot_id``; the durable upload
    binding is keyed by ``input_name``/filename);
  * run the engine's deterministic Full Validation OFF-THREAD
    (``services.runtime.ai._intake_full_validate.full_validate`` — owned by Worker-E,
    imported LAZILY; ABSENT → a fail-loud ``status:"error"`` result, mirroring the
    derive route's ``E3_UNAVAILABLE`` degrade so THIS route is testable independently);
  * normalize the engine result field-for-field into §(k.1) ``FullValidateResult`` and
    persist ONLY summary + previews (≤10 output, ≤50 mismatch) into
    ``v2_setup.full_validation`` — the FULL rows never enter the session JSON and never
    reach an LLM (spec §(k) principle 1/5).

BFF boundary contract with the engine (both built in parallel — spec T-E11/T-B10):
``full_validate(definition, input_frames, expected_frame, *, output_config, key_columns)``
where ``input_frames`` is ``dict[source_name -> DataFrame]`` (keyed by the SAME display
name the derive adapter uses) and ``expected_frame`` is a single ``DataFrame``.
"""
from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

from ._intake_routes_helpers import _INTAKE_SPEC_KEY
from ._v2_setup_derive import _slot_display_name, _slot_map

logger = logging.getLogger("agentos.api.routes_v2_setup")

# Preview caps — persist a bounded projection only (spec §(k): never dump full frames).
_OUTPUT_PREVIEW_CAP = 10
_MISMATCH_PREVIEW_CAP = 50

# §(k.1) FullValidateResult.summary — the fixed field set the UI + engine align on.
_SUMMARY_FIELDS = (
    "input_rows", "expected_rows", "output_rows", "matched_rows",
    "mismatched_rows", "missing_rows", "extra_rows", "match_pct",
)

_ENGINE_UNAVAILABLE_VI = (
    "Chức năng kiểm chứng toàn bộ chưa sẵn sàng (engine chưa sẵn sàng)."
)
_ARTIFACT_TODO_VI = (
    "Tải artifact kết quả chưa sẵn sàng "
    "(TODO: cần route stream artifact theo output_config §j)."
)


# ── FULL-file read (reuse the Mode-B trial / MinIO canonical reader) ──────────

def _bindings(sess: dict[str, Any]) -> dict[str, Any]:
    binds = sess.get("upload_bindings") if isinstance(sess, dict) else None
    return binds if isinstance(binds, dict) else {}


def _ref_of(binding: Any) -> str | None:
    """The durable object identity of a bound upload — MinIO key first, else the local
    path (single-process dev/test engine). ``None`` when neither is present."""
    if not isinstance(binding, dict):
        return None
    value = binding.get("key") or binding.get("path")
    return str(value) if value else None


def _slot_full_refs(sess: dict[str, Any], slot_key: str) -> list[tuple[str, str | None]]:
    """Resolve a slot key → ``[(ref, filename)]`` from the durable ``upload_bindings``.

    Bridges the sample-columns slot (keyed by ``slot_id``) to the upload binding (keyed
    by ``input_name``/filename) by the stable FILENAME identity, plus a direct
    binding-name match. De-duped, order-preserving. Empty when nothing is bound (the
    caller then fails loud — never a silent partial validate)."""
    bindings = _bindings(sess)
    refs: list[tuple[str, str | None]] = []
    seen: set[str] = set()

    def _add(binding: Any) -> None:
        ref = _ref_of(binding)
        if ref and ref not in seen:
            seen.add(ref)
            refs.append((ref, (binding or {}).get("filename")))

    _add(bindings.get(slot_key))  # direct: a binding keyed by the slot key itself

    fname_index: dict[str, Any] = {}
    for binding in bindings.values():
        if isinstance(binding, dict) and binding.get("filename"):
            fname_index.setdefault(str(binding["filename"]), binding)

    slot = _slot_map(sess).get(slot_key)
    if isinstance(slot, dict):
        files = slot.get("files")
        files = files if isinstance(files, list) else [slot]
        for f in files:
            if isinstance(f, dict):
                _add(fname_index.get(str(f.get("filename"))))
    return refs


def _combine_frames(frames: list[Any]) -> Any:
    """One frame per slot: a single read passes through; multiple readable DataFrames
    concat (an intake ``merge`` semantics twin). ``None`` when nothing readable."""
    import pandas as pd

    if not frames:
        return None
    if len(frames) == 1:
        return frames[0]
    dfs = [f for f in frames if isinstance(f, pd.DataFrame)]
    if dfs and len(dfs) == len(frames):
        return pd.concat(dfs, ignore_index=True)
    return frames[0]  # mixed/large-table transport — engine materializes the rest


def _read_slot_frame(sess: dict[str, Any], store: Any, slot_key: str) -> Any:
    """FULL frame for one slot via the canonical single-file reader (MinIO/local +
    document dispatch) — the SAME path the Mode-B trial uses. Never the row_sample."""
    from services.runtime.specs.upload_data import _read_one_ref

    refs = _slot_full_refs(sess, slot_key)
    frames = [
        _read_one_ref(ref, store=store, input_name=slot_key) for ref, _fn in refs
    ]
    return _combine_frames(frames)


def read_full_frames_from_slots(
    sess: dict[str, Any], store: Any, input_slots: list[str], expected_slot: str,
) -> tuple[dict[str, Any], Any, list[str]]:
    """``({source_name: DataFrame}, expected_frame, read_issues)`` from stored uploads.

    Slot selection mirrors ``build_engine_inputs_from_slots`` (resume-safe fallback to
    the persisted sample map when the client sent no explicit selection). An input slot
    with no readable bound file is SKIPPED with a fail-loud issue (never fabricated)."""
    slot_map = _slot_map(sess)
    resolved_expected = expected_slot or ("expected" if "expected" in slot_map else "")
    resolved_inputs = input_slots or [
        key for key in slot_map if key != resolved_expected and key != "expected"
    ]
    read_issues: list[str] = []
    input_frames: dict[str, Any] = {}
    for slot_key in resolved_inputs:
        frame = _read_slot_frame(sess, store, slot_key)
        if frame is None:
            read_issues.append(f"Không đọc được dữ liệu đầy đủ cho nguồn '{slot_key}'.")
            continue
        name = _slot_display_name(slot_key, [])
        input_frames[name] = frame
    expected_frame = _read_slot_frame(sess, store, resolved_expected) if resolved_expected else None
    return input_frames, expected_frame, read_issues


# ── Engine (lazy — owned by Worker-E, absent → fail-loud) ──────────────────────

def _load_engine():
    """The engine Full Validation callable, or ``None`` when Worker-E has not shipped it.
    Lazy import so THIS route is reachable + testable before the engine lands (mirrors
    the derive route's ``E3_UNAVAILABLE`` degrade — an unmet dependency, not a bug)."""
    try:
        from services.runtime.ai._intake_full_validate import full_validate
    except ImportError:
        return None
    return full_validate


# ── Result shaping → §(k.1) FullValidateResult (field-for-field) ──────────────

def _int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _shape_summary(summary: dict[str, Any]) -> dict[str, Any]:
    return {field: summary.get(field) for field in _SUMMARY_FIELDS}


def _terminal_status(data: dict[str, Any], summary: dict[str, Any] | None,
                     key_columns: Any) -> str:
    """passed (full match) | failed | error. Fail-loud: no summary or no stable align
    key (``key_columns is None``) → ``error`` (spec §(k.2): never compare by row order)."""
    if data.get("status") == "error" or data.get("error"):
        return "error"
    if not isinstance(summary, dict):
        return "error"
    if key_columns is None:
        return "error"
    diff = (_int(summary.get("mismatched_rows"))
            + _int(summary.get("missing_rows"))
            + _int(summary.get("extra_rows")))
    return "passed" if diff == 0 else "failed"


def _output_artifact(output_config: dict[str, Any], data: dict[str, Any]) -> dict[str, Any] | None:
    """``{filename, format, download_url}`` per output_config §j. Forwards an
    engine-provided artifact verbatim; else synthesizes metadata from output_config with
    ``download_url=None`` (no invented streaming infra — caller flags the TODO)."""
    engine_art = data.get("output_artifact")
    engine_art = engine_art if isinstance(engine_art, dict) else {}
    oc = output_config if isinstance(output_config, dict) else {}
    filename = engine_art.get("filename") or oc.get("filename")
    fmt = engine_art.get("format") or oc.get("format")
    download_url = engine_art.get("download_url")
    if (not isinstance(download_url, str) or not download_url.startswith("/v2/")
            or "\\" in download_url or "#" in download_url
            or "\r" in download_url or "\n" in download_url
            or any(part in {".", ".."} for part in download_url.split("?", 1)[0].split("/"))
            or re.search(r"%(?:25|2e|2f|5c)", download_url.split("?", 1)[0], re.I)):
        download_url = None
    if not filename and not fmt and not download_url:
        return None
    return {"filename": filename, "format": fmt, "download_url": download_url}


def shape_full_validate_result(
    engine_result: Any, output_config: dict[str, Any], *, extra_issues: list[str] | None = None,
) -> dict[str, Any]:
    """Normalize the engine result into the exact §(k.1) FullValidateResult the UI reads.

    Accepts either a bare result dict or an ``{ok, data}`` envelope. Persists a bounded
    projection only: output_preview ≤10, mismatch_preview ≤50 (full rows never stored)."""
    if isinstance(engine_result, dict) and isinstance(engine_result.get("data"), dict):
        data = engine_result["data"]
    else:
        data = engine_result if isinstance(engine_result, dict) else {}

    summary = data.get("summary") if isinstance(data.get("summary"), dict) else None
    key_columns = data.get("key_columns", None)
    if not (isinstance(key_columns, list) or key_columns is None):
        key_columns = None
    output_preview = [r for r in (data.get("output_preview") or []) if isinstance(r, dict)]
    mismatch_preview = [r for r in (data.get("mismatch_preview") or []) if isinstance(r, dict)]

    issues: list[str] = [str(i) for i in (data.get("issues") or [])]
    for extra in (extra_issues or []):
        if extra not in issues:
            issues.append(extra)

    status = _terminal_status(data, summary, key_columns)
    result: dict[str, Any] = {"status": status}
    if summary is not None:
        result["summary"] = _shape_summary(summary)
    result["key_columns"] = key_columns
    result["output_preview"] = output_preview[:_OUTPUT_PREVIEW_CAP]
    result["mismatch_preview"] = mismatch_preview[:_MISMATCH_PREVIEW_CAP]

    artifact = _output_artifact(output_config, data)
    if artifact is not None:
        result["output_artifact"] = artifact
        if not artifact.get("download_url") and _ARTIFACT_TODO_VI not in issues:
            issues.append(_ARTIFACT_TODO_VI)

    result["issues"] = issues
    return result


def _error_result(issues: list[str]) -> dict[str, Any]:
    return {"status": "error", "key_columns": None, "issues": list(issues)}


# ── Compute + persist (off-thread job) ────────────────────────────────────────

def _compute_full_validation(store: Any, session_id: str) -> dict[str, Any]:
    """Blocking: re-read the session, read FULL frames, run the engine, shape the result.
    Runs OFF the event loop via ``asyncio.to_thread``."""
    sess = store.get(session_id) or {}
    spec = sess.get(_INTAKE_SPEC_KEY)
    definition = spec.get("definition") if isinstance(spec, dict) else None
    v2 = sess.get("v2_setup") if isinstance(sess.get("v2_setup"), dict) else {}
    output_config = v2.get("output_config") if isinstance(v2.get("output_config"), dict) else {}
    input_slots = v2.get("input_slots") or []
    expected_slot = v2.get("expected_slot") or ""

    if not isinstance(definition, dict) or not definition:
        return _error_result(["Chưa có quy trình đã lưu để kiểm chứng."])

    input_frames, expected_frame, read_issues = read_full_frames_from_slots(
        sess, store, input_slots, expected_slot,
    )
    if not input_frames or expected_frame is None:
        return _error_result(
            read_issues + ["Không đọc được dữ liệu đầy đủ đã tải lên để kiểm chứng."]
        )

    engine = _load_engine()
    if engine is None:
        return _error_result([_ENGINE_UNAVAILABLE_VI])

    engine_result = engine(
        definition, input_frames, expected_frame,
        output_config=output_config, key_columns=None,
    )
    return shape_full_validate_result(engine_result, output_config, extra_issues=read_issues)


def _gate_updates_for_passed(definition: Any, result: dict[str, Any]) -> dict[str, Any]:
    """When full-validation is GREEN on the user's REAL data, emit the DURABLE publish-gate
    marker (the SAME op-chain signature the intake dry-run persists) so activate is not
    blocked — the show-me equivalent of a real Mode-B pass.

    Applies to BOTH lanes because full-validation now runs on REAL data for each:
      * fetch-less (upload) → the user's uploaded full file;
      * portal (recording-fetch) → the fetched file materialized from the green step-2
        test-run (portal-as-sample) — a green run there inherently REQUIRED a successful
        fetch, so it proves fetch AND calc together (no separate Mode-B replay).
    The signature includes each fetch op's ``recording_id``, so re-teaching a portal (or any
    real edit) changes it → the gate re-demands verification (no stale-green). Fail-closed:
    not passed / no runnable chain (no signature) → no marker."""
    if result.get("status") != "passed":
        return {}
    from ._intake_definition import dry_run_gate_signature

    sig = dry_run_gate_signature(definition)
    return {"intake_dry_run_gate": {"signature": sig}} if sig else {}


async def run_full_validate_and_persist(*, store: Any, session_id: str,
                                        tenant_id: str, actor: str,
                                        job_id: str, signature: str) -> None:
    """The async job: compute off-thread, then persist the terminal result. Never raises
    (a compute failure is captured as a fail-loud ``error`` result)."""
    try:
        result = await asyncio.to_thread(_compute_full_validation, store, session_id)
    except Exception as exc:  # noqa: BLE001 - job boundary: any failure → fail-loud error result
        logger.exception("full-validate job failed for session %s", session_id)
        result = _error_result([f"Lỗi khi chạy kiểm chứng toàn bộ: {exc}"])
    from ._v2_full_validate_state import complete_validation

    complete_validation(store, session_id, tenant_id, job_id, signature, result)


def _launch_job(store: Any, session_id: str, tenant_id: str, actor: str,
                job_id: str, signature: str) -> None:
    """Spawn the off-thread job on the running loop (indirection kept as a module
    function so tests can replace it without a dangling background task)."""
    asyncio.create_task(run_full_validate_and_persist(
        store=store, session_id=session_id, tenant_id=tenant_id, actor=actor,
        job_id=job_id, signature=signature,
    ))


def start_full_validate(store: Any, session_id: str, tenant_id: str, actor: str,
                        sess: dict[str, Any]) -> dict[str, Any]:
    """Kick off (idempotent): if a run is already ``running`` return running WITHOUT a
    duplicate job; otherwise persist ``running`` and (re)start on the fresh definition."""
    from ._v2_full_validate_state import begin_validation

    running, created = begin_validation(store, session_id, tenant_id)
    if created:
        _launch_job(store, session_id, tenant_id, actor,
                    running["job_id"], running["input_signature"])
    return {"ok": True, "data": {"status": "running"}}


__all__ = [
    "read_full_frames_from_slots",
    "run_full_validate_and_persist",
    "shape_full_validate_result",
    "start_full_validate",
]
