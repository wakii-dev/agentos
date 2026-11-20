"""Browser-worker evidence artifact writer + replay error type.

TD-0035/TD-0162 sibling extraction: the MinIO artifact uploader (moved VERBATIM from
``browser_worker.py`` to keep that file under its size budget) plus the typed
``RecordingReplayError`` that lets ``_fetch_via_recording`` fail LOUD on a failed replay
instead of returning a success-looking evidence bundle.
"""
from __future__ import annotations

import logging
from uuid import uuid4

logger = logging.getLogger(__name__)


class RecordingReplayError(RuntimeError):
    """Raised by ``BrowserWorker._fetch_via_recording`` when a replay reports
    ``status == 'failed'`` (TD-0162).

    Carries the replay ``reason`` (status / selector string — NO secrets) and the
    failing step seq so the ``_handle`` boundary can return a classified
    ``{ok: False, code: 'REPLAY_FAILED', ...}`` instead of a success-looking evidence
    bundle. Fail-loud, not silent-wrong.
    """

    def __init__(self, reason: str, *, failed_step_seq: "int | None" = None) -> None:
        self.reason = reason
        self.failed_step_seq = failed_step_seq
        super().__init__(reason)


def put_object_ref(client, *, bucket: str | None, key: str, body: bytes,
                   content_type: str) -> str:
    """Store ``body`` at ``bucket/key`` and return its ``minio://<bucket>/<key>`` ref —
    FAIL LOUD (no client / bucket raises, a ``put_object`` error propagates).

    The ONE ``upload_ref`` core of every replay writer (spec recording-screenshot-evidence
    R-2): the run writer below and the Studio test-run writer
    (``routes_recording_library._TestRunArtifactWriter``) differ only in their key."""
    if client is None or not bucket:
        raise RuntimeError("object store unavailable — the file cannot be kept")
    client.put_object(Bucket=bucket, Key=key, Body=body, ContentType=content_type)
    return f"minio://{bucket}/{key}"


class _MinIOArtifactWriter:
    """Best-effort uploader for browser evidence.

    Falls back silently when boto3/MinIO are unreachable so that real-mode
    smoke runs in environments without artifact storage still produce a
    useful evidence dict (with ``*_artifact_id = None``).
    """

    def __init__(self, store=None, run_id: str | None = None, tenant_id: str | None = None) -> None:
        self.store = store
        self.run_id = run_id
        self.tenant_id = tenant_id
        from services.api.config import get_s3_bucket, get_s3_endpoint
        self.bucket = get_s3_bucket()
        self.endpoint = get_s3_endpoint()
        self._s3 = None

    def _client(self):
        if self._s3 is not None:
            return self._s3
        if not self.endpoint:
            return None
        try:
            from services.infra.s3_client import get_s3_client
            self._s3 = get_s3_client()
            return self._s3
        except Exception as exc:  # pragma: no cover
            logger.warning("MinIO client unavailable: %s", exc)
            return None

    def _key(self, name: str) -> str:
        # Tenant-prefix the key so artifacts are namespaced per tenant (hard
        # multi-tenant isolation); fall back to the run-scoped key when the
        # tenant is unknown. Reads use the key stored in artifacts.path, so old
        # run-scoped objects keep resolving.
        if self.tenant_id:
            return f"tenants/{self.tenant_id}/runs/{self.run_id}/browser/{uuid4().hex[:12]}-{name}"
        return f"runs/{self.run_id}/browser/{uuid4().hex[:12]}-{name}"

    def _register(self, *, name: str, key: str, body: bytes, content_type: str) -> int | None:
        if self.store is None:
            return None
        try:
            return self.store.add_artifact(
                self.run_id, name, key, content_type=content_type, size_bytes=len(body),
            )
        except Exception as exc:  # pragma: no cover
            logger.warning("artifact register failed (%s): %s", name, exc)
            return None

    def upload(self, *, name: str, body: bytes, content_type: str) -> int | None:
        client = self._client()
        if client is None or not self.run_id:
            return None
        key = self._key(name)
        try:
            client.put_object(Bucket=self.bucket, Key=key, Body=body, ContentType=content_type)
        except Exception as exc:  # pragma: no cover - infra path
            logger.warning("MinIO upload failed (%s): %s", name, exc)
            return None
        return self._register(name=name, key=key, body=body, content_type=content_type)

    def upload_ref(self, *, name: str, body: bytes, content_type: str) -> str:
        """Store ``body`` and return its ``minio://<bucket>/<key>`` ref — FAIL LOUD.

        For a file that IS the deliverable of a step (a replay ``screenshot``, spec
        recording-screenshot-evidence R-2): a later step reads it by ref (``object_refs``
        checks bucket + tenant; ``mcp_file_input._require_own_file`` needs the run id as a
        key segment), so no object store, no run or no tenant raises instead of the
        best-effort ``None`` of :meth:`upload`. The artifact row is still registered
        (best-effort) so the run lists the file."""
        if not self.run_id or not self.tenant_id:
            raise RuntimeError("object store unavailable for this run (no run or tenant) "
                               "— the file cannot be kept")
        key = self._key(name)
        ref = put_object_ref(self._client(), bucket=self.bucket, key=key, body=body,
                             content_type=content_type)
        self._register(name=name, key=key, body=body, content_type=content_type)
        return ref
