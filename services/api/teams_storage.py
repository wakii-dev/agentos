"""Teams file storage — MinIO with local-FS fallback.

Mirrors _MinIOArtifactWriter pattern from browser_worker.py:
lazy boto3 init, env-driven, graceful fallback.
"""
from __future__ import annotations

import logging
from pathlib import Path
from pathlib import PurePosixPath

from .config import get_s3_bucket, get_s3_endpoint, get_teams_upload_dir

logger = logging.getLogger("agentops.api.teams_storage")


def teams_sanitize_filename(raw_filename: object) -> str:
    """Return a client-path-independent basename for Teams requirement files."""
    if not isinstance(raw_filename, str):
        return ""
    # Browsers/clients may submit either POSIX paths or Windows ``C:\\fakepath``.
    # Normalize separators before taking the basename so Linux pods never persist
    # or log a client-side path prefix.
    return PurePosixPath(raw_filename.replace("\\", "/")).name


class TeamsFileStorage:
    """Upload/download files for AI team creation sessions.

    When AGENTOPS_S3_ENDPOINT is set, uses MinIO (S3-compatible).
    Otherwise falls back to local filesystem.
    """

    def __init__(self) -> None:
        self._local_root = Path(get_teams_upload_dir())
        self._endpoint = get_s3_endpoint()
        self._bucket = get_s3_bucket()
        self._s3 = None

    def _client(self):
        if self._s3 is not None:
            return self._s3
        if not self._endpoint:
            return None
        try:
            from services.infra.s3_client import get_s3_client
            self._s3 = get_s3_client()
            return self._s3
        except Exception as exc:
            logger.warning("MinIO client init failed: %s", exc)
            return None

    def _s3_key(self, tenant_id: str, session_id: str, filename: str) -> str:
        return f"{tenant_id}/requirements/{session_id}/{filename}"

    def put(self, tenant_id: str, session_id: str, filename: str, content: bytes) -> dict:
        """Store file. Returns {path, backend, url?}."""
        client = self._client()
        if client is not None:
            key = self._s3_key(tenant_id, session_id, filename)
            try:
                client.put_object(Bucket=self._bucket, Key=key, Body=content)
                return {"path": key, "backend": "minio"}
            except Exception as exc:
                logger.warning("MinIO upload failed, falling back to local: %s", exc)

        # Local fallback
        local_dir = self._local_root / tenant_id / "requirements" / session_id
        local_dir.mkdir(parents=True, exist_ok=True)
        file_path = local_dir / filename
        file_path.write_bytes(content)
        return {"path": str(file_path), "backend": "local"}

    def get(self, tenant_id: str, session_id: str, filename: str) -> bytes | None:
        """Retrieve file content. Returns None if not found."""
        client = self._client()
        if client is not None:
            key = self._s3_key(tenant_id, session_id, filename)
            try:
                resp = client.get_object(Bucket=self._bucket, Key=key)
                return resp["Body"].read()
            except Exception:
                pass

        # Local fallback
        file_path = self._local_root / tenant_id / "requirements" / session_id / filename
        if file_path.exists():
            return file_path.read_bytes()
        return None
