"""S3/MinIO upload + source-materialization helpers for runtime activities.

Note: boto3 is imported lazily inside ``_client()`` because top-level
``import boto3`` triggers ``urllib3`` → ``http.client`` access that the
Temporal workflow sandbox restricts (urllib3 dynamically creates classes
inheriting from ``http.client.IncompleteRead`` at module-import time).
Lazy import keeps the activity module loadable inside the worker process.

UC10 R2 — worker-agnostic source delivery
------------------------------------------
An uploaded file lands on the API pod's LOCAL filesystem, but the transform
activity that reads it runs on one of >=2 worker replicas — a different host.
``persist_uploaded_sources`` (called at run-start, API side) uploads each
uploaded source to ``runs/{run_id}/sources/{basename}`` and ``materialize_run_source``
(called by the transform activity, worker side) downloads it back if the local
path is absent. Both reuse the established ``runs/{run_id}/sources/{name}`` key
convention that the live-fetch path and the ``/runs/{id}/source-files`` view
already use. The read path FAILS LOUD: a truly-missing source never becomes a
silent empty run.
"""
from __future__ import annotations

import logging
from pathlib import Path

logger = logging.getLogger(__name__)


def _client():
    from services.infra.s3_client import get_s3_client
    return get_s3_client()


def upload_to_s3(key: str, data: bytes | str) -> None:
    """Upload data (bytes) or file (str path) to the agentos bucket.

    Best-effort by design (it is called on the WRITE path after a source is
    already in hand): a transient S3 hiccup logs a warning rather than failing
    the activity. Callers that need a hard guarantee the object landed (e.g. the
    run-start persist below, which must refuse to dispatch a run whose source did
    NOT persist) verify with ``_s3_object_exists`` afterwards.
    """
    from services.api.config import get_s3_bucket
    bucket = get_s3_bucket()
    try:
        s3 = _client()
        if isinstance(data, str):
            s3.upload_file(data, bucket, key)
        else:
            s3.put_object(Bucket=bucket, Key=key, Body=data)
        logger.info("Uploaded s3://%s/%s", bucket, key)
    except Exception as exc:  # noqa: BLE001 — write path is best-effort; see docstring
        logger.warning("S3 upload failed for %s: %s", key, exc)


def download_from_s3(key: str, dest_path: str) -> str:
    """Download an S3 object to ``dest_path``. READ PATH = FAIL LOUD.

    Mirrors ``upload_to_s3`` (lazy boto3 via ``get_s3_client`` + ``get_s3_bucket``)
    but, unlike the best-effort upload, does NOT swallow errors: on the read path a
    missing / unreadable source must surface so a run never proceeds on a silently
    absent file. boto3 (>=1.35, verified via Context7 /boto/boto3) raises a botocore
    ``ClientError`` (404) when the key is absent — we let it propagate; the caller
    (``materialize_run_source``) decides the user-facing message. The metered S3
    client already emits a latency + ok/error metric for ``download_file``
    (services.infra.s3_client._METERED_OPS), so no extra metric is added here.

    Returns the destination path on success.
    """
    from services.api.config import get_s3_bucket
    bucket = get_s3_bucket()
    dest = Path(dest_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    s3 = _client()
    # boto3 current API: download_file(Bucket, Key, Filename) — positional.
    s3.download_file(bucket, key, str(dest))
    logger.info("Downloaded object %s from the platform store", _key_digest(key))
    return str(dest)


#: Ceiling for :func:`download_bytes_from_s3`, which holds the WHOLE object in memory
#: (TD-0271). Its callers read bounded originals — a KB upload is capped at 25 MiB
#: (``_kb_upload.FALLBACK_MAX_BYTES``) and a connector document at
#: ``kb_connector_doc_max_bytes`` (25 MiB default) — so 64 MiB only ever stops an object
#: that should never have been stored, before it can OOM the worker.
DOWNLOAD_BYTES_MAX = 64 * 1024 * 1024


class ObjectTooLargeError(ValueError):
    """An object exceeds the in-memory read ceiling. ``code`` is the job error code."""

    code = "object_too_large"


def download_bytes_from_s3(key: str, *, max_bytes: int = DOWNLOAD_BYTES_MAX) -> bytes:
    """Read an S3 object fully into memory, at most ``max_bytes``. READ PATH = FAIL LOUD.

    Same gateway as :func:`download_from_s3` (lazy boto3 via ``_client`` →
    ``get_s3_client``, bucket from config) but returns the body instead of writing a
    file — the KB ingest activity converts the original in memory and never needs a
    scratch file (the worker runs with ``readOnlyRootFilesystem``). Errors propagate:
    a missing/unreadable original must fail the ingest, never yield empty content.
    The metered client already emits latency + ok/error metrics for ``get_object``.

    Size bound (TD-0271): the object's declared ``ContentLength`` (returned by the same
    ``get_object`` call — no extra round trip) refuses an oversized object before a byte
    is read; the body is then read as ``max_bytes + 1`` so a missing or lying header can
    never pull more than the ceiling into memory. Over the ceiling ⇒
    :class:`ObjectTooLargeError`, never a truncated body.
    """
    from services.api.config import get_s3_bucket
    bucket = get_s3_bucket()
    obj = _client().get_object(Bucket=bucket, Key=key)
    declared = obj.get("ContentLength") if isinstance(obj, dict) else None
    if isinstance(declared, int) and declared > max_bytes:
        _close_body(obj.get("Body"))
        raise ObjectTooLargeError(
            f"s3://{bucket}/{key} is {declared} bytes, over the {max_bytes}-byte read limit"
        )
    raw = obj["Body"]
    body = raw.read(max_bytes + 1) if hasattr(raw, "read") else raw
    _close_body(raw)
    if isinstance(body, str):
        body = body.encode("utf-8")
    if len(body) > max_bytes:
        raise ObjectTooLargeError(
            f"s3://{bucket}/{key} is over the {max_bytes}-byte read limit"
        )
    if not body:
        raise FileNotFoundError(f"s3://{bucket}/{key} is empty")
    logger.info("Read object %s (%d bytes)", _key_digest(key), len(body))
    return bytes(body)


def _key_digest(key: str) -> str:
    """A short, stable digest of an object key for the read-path log (S2b P3): a key can
    carry a person's id (``…/NV-0001/…``), so the reader never logs it in clear."""
    import hashlib

    return "sha256:" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]


def _close_body(body) -> None:
    """Release the HTTP stream of a body we stop reading early (botocore StreamingBody)."""
    close = getattr(body, "close", None)
    if callable(close):
        close()


def materialize_run_source(run_id: str, workspace: str, path: str) -> str:
    """Return a LOCAL path to an uploaded run source, fetching it from S3 if needed.

    Contract (UC10 R2 — worker-agnostic source delivery):
      • FAST PATH — if ``path`` exists locally and is non-empty, return it
        unchanged (same-pod upload, in-process run, or a prior materialize on this
        replica). No S3 round-trip.
      • Else download ``runs/{run_id}/sources/{basename}`` to
        ``{workspace}/sources/{basename}`` and return that local path.
      • FAIL LOUD — if the source is neither local nor materializable from S3 (or
        S3 errors), raise ``FileNotFoundError``. A truly-missing source must NEVER
        become a silent empty run.

    Pure-ish + unit-testable: all S3 I/O flows through ``download_from_s3`` →
    ``_client`` → ``get_s3_client``, which tests monkeypatch with an in-memory fake.
    """
    src = Path(path)
    # FAST PATH: present on this host already.
    if src.exists() and src.stat().st_size > 0:
        return str(src)

    name = src.name
    if not name:
        raise FileNotFoundError(
            f"cannot materialize run source: empty/invalid path {path!r} (run {run_id})"
        )
    if not run_id:
        raise FileNotFoundError(
            f"cannot materialize source {name!r}: missing run_id (path {path!r})"
        )
    if not workspace:
        raise FileNotFoundError(
            f"cannot materialize source {name!r} for run {run_id}: missing workspace"
        )

    dest = Path(workspace) / "sources" / name
    # Already materialized on this replica by an earlier step of the same run.
    if dest.exists() and dest.stat().st_size > 0:
        return str(dest)

    key = f"runs/{run_id}/sources/{name}"
    try:
        download_from_s3(key, str(dest))
    except Exception as exc:  # noqa: BLE001 — fail loud (contract); never silent green
        raise FileNotFoundError(
            f"source {name!r} for run {run_id} is not available locally ({path!r}) "
            f"and could not be materialized from s3 key {key!r}: {exc}"
        ) from exc

    # Defensive: a download that 'succeeded' but wrote nothing is still a missing
    # source — refuse to hand back an empty file (no silent green).
    if not dest.exists() or dest.stat().st_size == 0:
        raise FileNotFoundError(
            f"materialized source {name!r} for run {run_id} is empty after download "
            f"from s3 key {key!r}"
        )
    return str(dest)


# ── Run-start persistence (API side) ─────────────────────────────────────────


class SourcePersistError(Exception):
    """An uploaded source could not be made worker-readable at run-start.

    Framework-agnostic (no FastAPI dependency) so it can live next to the S3
    seam; the API route translates it into an HTTP 500 + a failed-run record so a
    run that would die file-not-found in transform is never dispatched.
    """


def _s3_object_exists(key: str) -> bool:
    """Existence probe via ``head_object``. Returns False on a missing key OR any
    S3 error — a False result drives a FAIL-LOUD decision in the caller (refuse to
    dispatch the run), so this is a fail-safe probe, NOT a silent swallow.
    """
    from services.api.config import get_s3_bucket
    try:
        _client().head_object(Bucket=get_s3_bucket(), Key=key)
        return True
    except Exception as exc:  # noqa: BLE001 — probe: absent/unreadable ⇒ False ⇒ caller fails loud
        logger.info("S3 head_object miss for %s: %s", key, exc)
        return False


def persist_uploaded_sources(run_id: str, inputs: dict) -> None:
    """Persist every uploaded source for ``run_id`` to ``runs/{run_id}/sources/{name}``
    so ANY worker replica can materialize it (the API-pod-local upload path is
    invisible to a multi-replica worker pod).

    Tenant-safe: objects go under the run's OWN ``runs/{run_id}/`` prefix.

    Tolerates the ``files_cqt`` / ``file_bi`` aliases that ``resolve_tax_inputs``
    accepts. No-op when S3 is not configured (dev / in-process; the in-process
    executor reads the API-local path directly on the same host) or when there are
    no uploaded sources (a live-fetch run; the fetch path self-materializes).

    FAIL LOUD: a provided source that is neither a local existing file NOR an
    already-materializable S3 object raises ``SourcePersistError`` — the caller
    must refuse to dispatch the run.
    """
    from services.api.config import get_s3_bucket_if_set, get_s3_endpoint

    if not (get_s3_endpoint() and get_s3_bucket_if_set()):
        return  # S3 not configured — in-process/local host reads the path directly.

    cqt = inputs.get("cqt_files") or inputs.get("files_cqt") or []
    if isinstance(cqt, str):
        cqt = [cqt]
    bi = inputs.get("bi_file") or inputs.get("file_bi")
    provided = [*cqt, bi] if bi else list(cqt)
    if not provided:
        return  # live-fetch run — no uploaded sources to persist.

    for raw in provided:
        if not raw or not isinstance(raw, str):
            continue
        name = Path(raw).name
        if not name:
            raise SourcePersistError(f"invalid uploaded source path {raw!r}")
        key = f"runs/{run_id}/sources/{name}"
        src = Path(raw)
        if src.exists() and src.stat().st_size > 0:
            upload_to_s3(key, str(src))  # best-effort; verified below
            if not _s3_object_exists(key):
                raise SourcePersistError(
                    f"uploaded source {name!r} did not persist to s3 key {key!r} "
                    f"(S3 unreachable?) — refusing to dispatch a run that would fail "
                    f"file-not-found on the worker"
                )
        elif not _s3_object_exists(key):
            # Not a local file AND not already in S3 → the worker can never read it.
            raise SourcePersistError(
                f"uploaded source {name!r} is missing locally ({raw!r}) and absent "
                f"from s3 key {key!r} — refusing to dispatch a run that would fail "
                f"file-not-found on the worker"
            )
