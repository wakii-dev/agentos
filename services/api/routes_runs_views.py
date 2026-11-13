"""Run VIEWS — artifact + source-file endpoints and the run tenant-access gate.

Split out of routes_runs.py (code-health 400-LOC guardrail). These are the
read-only artifact / evidence endpoints (artifacts, source files, downloads) plus
the fail-closed run tenant-access gate (``require_run_access`` / ``_assert_run_tenant``
/ ``_run_chain`` / ``_run_owner_access`` / ``_run_visible_to``) that other modules
and tests import. The run lifecycle (start/list/get/cancel/rerun) stays in
routes_runs.py; shared accessors (_get_store/_s3_client/_s3_presign_client) are
imported from it.

TD-0058 (P2): the read/reporting endpoints (contributions, worker-work graph, audit
export) moved VERBATIM to ``routes_runs_reports`` (a second router app.py also
includes) to bring this route file under the 400-LOC budget. The tenant-gate helpers
stay HERE because tests monkeypatch ``routes_runs_views._get_store`` /
``_s3_presign_client`` on this module and import the gate helpers from it.
"""
from __future__ import annotations

import logging
import mimetypes
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, RedirectResponse, Response

from .auth import Principal, current_principal, current_principal_or_token
from .config import settings
from .routes_runs import _get_store, _s3_client, _s3_presign_client


def _artifact_filename(row: dict, path_or_key: str) -> str:
    """Return one traversal-safe logical name without duplicating its suffix."""
    raw = str(row.get("name") or "download").strip()
    filename = Path(raw).name
    if (not filename or filename in {".", ".."} or filename.startswith(".")
            or filename != raw or "/" in raw or "\\" in raw):
        raise HTTPException(500, "artifact has an invalid filename")
    suffix = Path(path_or_key).suffix
    return filename if not suffix or filename.lower().endswith(suffix.lower()) else filename + suffix


def _content_disposition(filename: str) -> str:
    """RFC 5987 UTF-8 filename plus a quote-safe ASCII fallback."""
    fallback = "".join(ch if 32 <= ord(ch) < 127 and ch not in {'"', "\\"} else "_"
                       for ch in filename)
    return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(filename, safe='')}"


def _artifact_get_object_params(row: dict, path_or_key: str) -> dict:
    filename = _artifact_filename(row, path_or_key)
    content_type = row.get("content_type") or mimetypes.guess_type(filename)[0] or "application/octet-stream"
    return {
        "Bucket": settings.s3_bucket,
        "Key": path_or_key,
        "ResponseContentType": content_type,
        "ResponseContentDisposition": _content_disposition(filename),
    }

logger = logging.getLogger("agentos.api.routes_runs_views")

router = APIRouter(tags=["runs"])


def require_run_access(run_id: str, p: Principal = Depends(current_principal)) -> str:
    """FastAPI dependency: fail-closed tenant gate for a run-scoped endpoint.

    Structural replacement for the manual ``_assert_run_tenant(store, run_id, p)``
    call repeated in each handler — declare it via ``Depends`` so the gate cannot
    be forgotten. Resolves the store itself, runs the SAME underlying check
    (admin bypass, legacy chain-less runs allowed, 403/404 on mismatch), and
    returns ``run_id`` so a handler may bind the result if convenient.

    Behaviour is identical to ``_assert_run_tenant`` (which it calls) — adopting
    this dependency on an endpoint is a pure refactor, not a behaviour change.
    Endpoints that resolve their principal via ``require_permission(...)`` keep that
    parameter; FastAPI caches ``Depends(current_principal)`` so both the role
    gate and this tenant gate observe the same ``Principal`` in one request.
    """
    _assert_run_tenant(_get_store(), run_id, p)
    return run_id


def _run_chain(run: dict) -> str | None:
    """Extract the run's tenant (chain) from a ``store.get_run`` row.

    ``store._row`` writes the parsed inputs under the ``inputs`` key (always a
    dict) while leaving ``inputs_json`` as the raw column value — which is a
    dict under psycopg/JSONB but a JSON *string* under the SQLite test store.
    Read the parsed ``inputs`` first and only fall back to ``inputs_json``
    (parsing it if it is still a string) so the gate never raises ``AttributeError``
    on a string column.
    """
    inputs = run.get("inputs")
    if not isinstance(inputs, dict):
        raw = run.get("inputs_json")
        if isinstance(raw, str):
            import json
            try:
                raw = json.loads(raw)
            except (json.JSONDecodeError, TypeError):
                raw = None
        inputs = raw if isinstance(raw, dict) else {}
    return inputs.get("chain")


def _is_oversight_role(p: Principal) -> bool:
    """True for an OVERSIGHT-class role (``*.approver`` / ``*.auditor``). These roles
    legitimately review/audit runs they did NOT initiate (the approval + audit flows),
    so they may access any run WITHIN THEIR TENANT. Regular operator/lead roles are NOT
    oversight → own runs only."""
    return any(
        isinstance(r, str) and (r.endswith(".approver") or r.endswith(".auditor"))
        for r in (getattr(p, "roles", []) or [])
    )


def _run_owner_access(run: dict, p: Principal) -> bool:
    """Per-user run access (security fix — cross-user run leak). admin → any run (all
    tenants, for test/debug). Else: the run's tenant must match AND the caller must be
    the run's OWNER — EXCEPT an oversight-class role (approver/auditor) may access
    any run in its tenant (to approve/audit a run it did not start). This blocks a
    co-tenant operator from opening or downloading another operator's run, while
    preserving the approval + audit flows. A legacy run with no chain is still gated by
    ownership for a non-admin (no blanket visibility).

    Owner = ``services.runtime.run_owner.run_owner`` (review NE-2): the initiator for a
    run a person started; the WORKFLOW owner for a scheduled / system / trial run — the
    person ``notify_send`` sends the result to, so the link in that message opens."""
    if getattr(p, "is_admin", False):
        return True
    chain = _run_chain(run)
    if chain and getattr(p, "tenant_id", None) != chain:
        return False
    username = getattr(p, "username", None)
    if run.get("initiator") == username:
        return True
    if username and _workflow_owner_of_unattended_run(run) == username:
        return True
    return _is_oversight_role(p) or _holds_an_approval_role_of(run, p)


def _holds_an_approval_role_of(run: dict, p: Principal) -> bool:
    """The caller holds the ``approver_role`` of an approval of THIS run (same tenant —
    checked above). A step's approver is named by role, and not every such role is
    ``*.approver`` (HR ``hr.lead`` confirms the contract in wf_hr_07): without this the
    assigned approver could not open the run to decide (E2E-4: 403 "run belongs to
    another user"). The decide route still asserts the assignment itself."""
    roles = {r for r in (getattr(p, "roles", []) or []) if isinstance(r, str)}
    run_id = run.get("run_id")
    if not roles or not run_id:
        return False
    store = _get_store()
    with store._conn() as c:
        row = store._fetchone(c, "SELECT 1 FROM approvals WHERE run_id=%s AND approver_role "
                                 "= ANY(%s) LIMIT 1", (run_id, sorted(roles)))
    return row is not None


def _workflow_owner_of_unattended_run(run: dict) -> str:
    """The owner of a run nobody started by hand (its workflow's owner), else ``""``.
    Reads the workflow row only for such a run — a person's run never costs a query."""
    from services.runtime.run_owner import is_person_initiator, run_owner

    workflow_id = run.get("workflow_id")
    if is_person_initiator(run) or not workflow_id:
        return ""
    store = _get_store()
    with store._conn() as c:
        row = store._fetchone(c, "SELECT owner_sub, created_by FROM workflows WHERE id=%s",
                              (workflow_id,))
    return run_owner(run, dict(row) if row else None)


def _assert_run_tenant(store, run_id: str, p: Principal) -> None:
    """Fail-closed access gate for run-scoped reads/files (detail, artifacts, stream,
    approvals). admin bypasses; otherwise the caller must own the run (or be an approver
    in its tenant — see :func:`_run_owner_access`). Raises 404 (unknown) / 403 otherwise."""
    if getattr(p, "is_admin", False):
        return
    run = store.get_run(run_id)
    if not run:
        raise HTTPException(404, "run not found")
    if not _run_owner_access(run, p):
        raise HTTPException(403, {"error": "FORBIDDEN",
                                  "message": "run belongs to another user"})


def _run_visible_to(run: dict, p: Principal) -> bool:
    """Whether a principal may see a run (non-raising twin of :func:`_assert_run_tenant`),
    used by run detail. Per-user: admin → all; else own run (or approver in-tenant)."""
    return _run_owner_access(run, p)


@router.get("/runs/{run_id}/artifacts")
async def run_artifacts(
    run_id: str,
    p: Principal = Depends(current_principal),
    _gate: str = Depends(require_run_access),
) -> list[dict]:
    return _get_store().list_artifacts(run_id)


@router.get("/runs/{run_id}/source-files")
async def list_source_files(
    run_id: str,
    p: Principal = Depends(current_principal),
    _gate: str = Depends(require_run_access),
) -> list[dict]:
    """List raw source files persisted to MinIO under runs/{run_id}/sources/."""
    try:
        s3 = _s3_client()
        prefix = f"runs/{run_id}/sources/"
        resp = s3.list_objects_v2(Bucket=settings.s3_bucket, Prefix=prefix)
        files: list[dict] = []
        for obj in resp.get("Contents", []):
            name = obj["Key"].removeprefix(prefix)
            if name:
                files.append({"name": name, "size_bytes": obj["Size"], "key": obj["Key"]})
        return files
    except Exception as exc:
        logger.warning("list_source_files S3 failed: %s", exc)
        return []


@router.get("/runs/{run_id}/source-files/{filename}")
async def download_source_file(run_id: str, filename: str,
                                p: Principal = Depends(current_principal_or_token)):
    """Download a source file via presigned URL redirect (302)."""
    _assert_run_tenant(_get_store(), run_id, p)
    safe_name = Path(filename).name
    key = f"runs/{run_id}/sources/{safe_name}"
    try:
        presign = _s3_presign_client()
        url = presign.generate_presigned_url(
            "get_object", Params={"Bucket": settings.s3_bucket, "Key": key}, ExpiresIn=3600)
        return RedirectResponse(url, status_code=302)
    except Exception as exc:
        logger.warning("Source file presign failed, streaming: %s", exc)
        try:
            s3 = _s3_client()
            obj = s3.get_object(Bucket=settings.s3_bucket, Key=key)
            body = obj["Body"].read()
            ctype = mimetypes.guess_type(safe_name)[0] or "application/octet-stream"
            return Response(content=body, media_type=ctype,
                            headers={"Content-Disposition": f'attachment; filename="{safe_name}"'})
        except Exception:
            raise HTTPException(404, f"source file not found: {exc}")


@router.get("/artifacts/{artifact_id}/download")
async def download_artifact(artifact_id: int, p: Principal = Depends(current_principal_or_token)):
    store = _get_store()
    row = store.get_artifact(artifact_id)
    if not row:
        raise HTTPException(404, "artifact not found")
    _assert_run_tenant(store, row["run_id"], p)
    path_or_key = row["path"]
    store.audit(run_id=row["run_id"], actor=p.username, event_type="artifact.downloaded",
                 payload={"artifact_id": artifact_id, "name": row["name"]})

    if not path_or_key.startswith("/") and not Path(path_or_key).exists():
        try:
            presign = _s3_presign_client()
            url = presign.generate_presigned_url(
                "get_object", Params=_artifact_get_object_params(row, path_or_key), ExpiresIn=3600)
            return RedirectResponse(url, status_code=302)
        except Exception as exc:
            logger.warning("Presigned URL failed, streaming: %s", exc)
            try:
                s3 = _s3_client()
                obj = s3.get_object(Bucket=settings.s3_bucket, Key=path_or_key)
                body = obj["Body"].read()
                filename = _artifact_filename(row, path_or_key)
                ctype = row.get("content_type") or obj.get("ContentType") or mimetypes.guess_type(filename)[0] or "application/octet-stream"
                return Response(content=body, media_type=ctype,
                                headers={"Content-Disposition": _content_disposition(filename)})
            except Exception:
                raise HTTPException(404, f"artifact unavailable: {exc}")

    path = Path(path_or_key)
    if not path.exists():
        raise HTTPException(404, "artifact file missing")
    ctype = row.get("content_type") or (mimetypes.guess_type(str(path))[0] or "application/octet-stream")
    return FileResponse(str(path), filename=_artifact_filename(row, path_or_key), media_type=ctype)


@router.get("/artifacts/{artifact_id}/download-url")
async def get_artifact_download_url(artifact_id: int, p: Principal = Depends(current_principal)):
    """Presigned download URL as JSON so the SPA surfaces clear 401/403/404 errors
    instead of navigating a tab into a raw 302/error. Bearer header = LIVE token,
    avoiding the stale ?t= query-token captured at <a>-render time (the 401 root cause).
    The 302 endpoint stays for direct <a> clicks / local-file streaming."""
    store = _get_store()
    row = store.get_artifact(artifact_id)
    if not row:
        raise HTTPException(404, "artifact not found")
    _assert_run_tenant(store, row["run_id"], p)
    path_or_key = row["path"]
    filename = _artifact_filename(row, path_or_key)
    if not path_or_key.startswith("/") and not Path(path_or_key).exists():
        try:
            presign = _s3_presign_client()
            url = presign.generate_presigned_url("get_object",
                Params=_artifact_get_object_params(row, path_or_key), ExpiresIn=3600)
        except Exception as exc:
            logger.warning("download-url presign failed: %s", exc)
            raise HTTPException(500, f"could not generate download link: {exc}")
        # Audit only once a link is actually issued — never record a "downloaded"
        # event for a 404 (local-only path) or a 500 (presign failure).
        store.audit(run_id=row["run_id"], actor=p.username, event_type="artifact.downloaded",
                    payload={"artifact_id": artifact_id, "name": row["name"], "via": "download-url"})
        return {"url": url, "filename": filename}
    raise HTTPException(404, "artifact not available for direct download")
