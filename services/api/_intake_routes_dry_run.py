"""Intake dry-run route, split from routes_intake under the route LOC ceiling."""
from __future__ import annotations

import asyncio
import hashlib

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from prometheus_client import Counter

from .auth import Principal, current_principal
from ._intake_dry_run import (
    dry_run_for_session as _dry_run_for_session,
    read_dry_run_uploads as _read_dry_run_uploads,
)
from ._intake_definition import dry_run_gate_signature, resolve_definition
from ._intake_dry_run_clusters import apply_discrepancy_clusters
from ._intake_dry_run_persisted import dry_run_persisted_samples
from ._intake_golden import (
    parse_golden_keys as _parse_golden_keys,
    parse_golden_tolerance as _parse_golden_tolerance,
    read_expected_upload as _read_expected_upload,
)
from ._intake_routes_helpers import (
    _INTAKE_SPEC_KEY,
    dry_run_persist_updates as _dry_run_persist_updates,
    _require_intake_session,
)
from ._teams_helpers import _emit_sse, _record_audit
from .teams_trial_state import no_verdict_payload, read_trial_authority
from ._source_sample_resolver import SourceSampleResolutionError

dry_run_router = APIRouter(tags=["teams-intake"])
INTAKE_DRY_RUN_INPUT_MODE = Counter(
    "teams_intake_dry_run_input_mode_total",
    "Intake dry-run calls using persisted artifacts or deprecated multipart uploads",
    ["mode"],
)


@dry_run_router.post("/{session_id}/intake/dry-run")
async def intake_dry_run(
    session_id: str,
    files: list[UploadFile] | None = File(None),
    expected: UploadFile | None = File(None),
    golden_keys: str = Form(""),
    golden_tolerance: str = Form(""),
    include_clusters: bool = Form(False),
    p: Principal = Depends(current_principal),
) -> dict:
    """Run the confirmed op-chain on bounded sample uploads and optional golden."""
    tenant_id, store, sess = _require_intake_session(session_id, p)
    legacy_multipart = bool(files)
    INTAKE_DRY_RUN_INPUT_MODE.labels(
        mode="legacy_multipart" if legacy_multipart else "persisted",
    ).inc()
    samples = await _read_dry_run_uploads(files) if legacy_multipart else []
    expected_part = await _read_expected_upload(expected)
    keys = _parse_golden_keys(golden_keys)
    tolerance = _parse_golden_tolerance(golden_tolerance)
    spec = sess.get(_INTAKE_SPEC_KEY)
    name = (sess.get("name") or "").strip() or "Đội intake"
    revision = (spec or {}).get("source_sample_revision", 0) if isinstance(spec, dict) else 0
    initial_definition = resolve_definition(spec, tenant_id, name).get("definition")
    chain_signature = dry_run_gate_signature(initial_definition)
    golden_input = (
        {"sha256": hashlib.sha256(expected_part[1]).hexdigest(),
         "keys": keys, "tolerance": tolerance}
        if expected_part is not None else None
    )
    try:
        if legacy_multipart:
            data = await asyncio.to_thread(
                _dry_run_for_session, spec, tenant_id, name, samples,
                expected_part, keys, tolerance,
            )
        else:
            data = await asyncio.to_thread(
                dry_run_persisted_samples, spec, tenant_id, session_id, name,
                expected_part, keys, tolerance,
            )
    except SourceSampleResolutionError as exc:
        raise HTTPException(exc.status_code, {"error": exc.code, "source_name": exc.source_name}) from exc
    # ER-1 opt-in clusters: enrich the golden diff AFTER the branch, so BOTH the persisted
    # and the (transitional) multipart lane get ``golden.clusters[]`` — not just uploads.
    if include_clusters:
        data = await asyncio.to_thread(
            apply_discrepancy_clusters, data, include_clusters=True,
        )
    golden = (data.get("preview") or {}).get("golden") or {}
    with store.locked_session(session_id, tenant_id) as locked:
        current_spec = locked.data.get(_INTAKE_SPEC_KEY)
        current_revision = (current_spec or {}).get("source_sample_revision", 0) if isinstance(current_spec, dict) else 0
        current_definition = resolve_definition(current_spec, tenant_id, name).get("definition")
        stale = (current_revision != revision or
                 dry_run_gate_signature(current_definition) != chain_signature)
        if stale:
            data.pop("_verified_definition", None)
            data["trial_stale"] = True
            gate_ok = False
        else:
            updates, gate_ok = _dry_run_persist_updates(
                current_spec, tenant_id, name, data, locked.data, golden_input,
            )
            if legacy_multipart and isinstance(current_spec, dict) and current_spec.get("source_samples"):
                # A transitional multipart request verifies its own bytes, not the
                # durable manifest. It cannot publish-green the latter.
                updates.pop("trial_status", None)
                updates.pop("intake_dry_run_gate", None)
                gate_ok = False
            if not legacy_multipart and not gate_ok and locked.data.get("intake_dry_run_gate"):
                # A newer failed golden/logic check supersedes an older green dry-run.
                # Use the canonical no-verdict payload, not a partial status edit.
                authority = read_trial_authority(locked.data)
                updates.update(no_verdict_payload(authority.generation + 1))
                updates["intake_dry_run_gate"] = None
            if updates:
                locked.merge(updates)
    if gate_ok:
        data["publish_gate_satisfied_via"] = "intake_dry_run"
    _record_audit(
        tenant_id, session_id, p, action="intake.dry_run", phase="intake",
        after_state={"ready": bool(data.get("ok")),
                     "overall_status": data.get("overall_status"),
                     "agents": len(data.get("per_agent") or []),
                     "issues": len(data.get("issues") or []),
                     "golden": bool(golden), "golden_match_pct": golden.get("match_pct"),
                     "publish_gate_satisfied": gate_ok, "legacy_multipart": legacy_multipart,
                     "trial_stale": bool(data.get("trial_stale")),
                     "clusters_included": include_clusters,
                     "cluster_count": len(golden.get("clusters") or [])},
    )
    _emit_sse(session_id, "phase_complete", {"phase": "intake_dry_run", "session_id": session_id})
    return {"ok": True, "data": data}
