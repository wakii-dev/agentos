"""Where a machine's output lands: the server mints the key, the machine uploads.

The control channel carries a *reference*, never bytes (`edge-job.schema.json`:
"The bytes never travel through the control channel"). So a job whose result is a
file carries a presigned `PUT` in its payload, the machine uploads straight to
object storage, and the terminal report comes back with `{object_key, sha256,
bytes}`.

The key is minted **by the server**, from the run and step it belongs to, and the
presigned URL is scoped to exactly that key. `verify_result_ref` then refuses a
report that names any other key — without that check a machine could claim its
output landed somewhere it chose, and a later step would read a file nobody
authorised. The URL expiry is short for the same reason: a leaked upload URL is
only ever a window on one key.
"""
from __future__ import annotations

import logging
import re
from pathlib import PurePosixPath
from typing import Any

logger = logging.getLogger("agentos.runtime.devices.artifacts")

#: Long enough for a slow upload over a corporate proxy, short enough that a
#: leaked URL is not a standing grant.
PRESIGN_TTL_SECONDS = 900

#: Prefix every machine artefact lives under, so object-store lifecycle rules and
#: audits can treat "produced on somebody's laptop" as one class.
KEY_PREFIX = "edge"

#: Conservative filename alphabet. Anything else is replaced, so a name chosen on
#: a user's machine cannot introduce a path segment or an S3 metacharacter.
_SAFE_CHARS = re.compile(r"[^A-Za-z0-9._-]+")
_MAX_NAME = 96


def safe_filename(name: object, *, default: str = "output.bin") -> str:
    """Reduce a client-supplied name to a single safe path segment.

    `PurePosixPath(...).name` strips every directory component (including the
    `..` of a traversal attempt and a Windows-style `C:\\x` once the drive colon
    is replaced), then the alphabet filter removes the rest. A name that reduces
    to nothing — `..`, `/`, all-punctuation — falls back to `default` rather than
    producing an empty segment.
    """
    text = name if isinstance(name, str) else ""
    text = text.replace("\\", "/").strip()
    base = PurePosixPath(text).name
    cleaned = _SAFE_CHARS.sub("_", base).strip("._")
    if not cleaned or set(cleaned) <= {"_"}:
        return default
    return cleaned[:_MAX_NAME]


def mint_object_key(
    *, tenant_id: str, run_id: str, step_id: str, filename: object = None,
) -> str:
    """`edge/<tenant>/<run>/<step>/<filename>` — deterministic per step.

    Deterministic on purpose: a Temporal retry of the same step re-mints the same
    key and overwrites its own previous partial upload instead of littering the
    bucket with orphans. Each component is sanitised, so no identifier can inject
    a path segment.
    """
    parts = [
        KEY_PREFIX,
        safe_filename(tenant_id, default="unknown-tenant"),
        safe_filename(run_id, default="unknown-run"),
        safe_filename(step_id, default="unknown-step"),
        safe_filename(filename),
    ]
    return "/".join(parts)


def presign_put(object_key: str, *, content_type: str | None = None) -> dict:
    """A short-lived upload grant for exactly this key.

    Returns `{"url", "method", "object_key", "bucket", "expires_in",
    "headers"}`. Goes through the one S3 gateway (`services/infra/s3_client`) —
    the presign client is the external-URL one, because the signature has to be
    valid for the host the user's machine can actually reach.
    """
    from services.api.config import settings
    from services.infra.s3_client import get_s3_presign_client

    bucket = settings.s3_bucket
    params: dict[str, Any] = {"Bucket": bucket, "Key": object_key}
    headers: dict[str, str] = {}
    if content_type:
        params["ContentType"] = content_type
        # The signature covers Content-Type once it is signed, so the machine
        # MUST send the same value back. Say so explicitly instead of letting it
        # fail as an opaque 403 at upload time.
        headers["Content-Type"] = content_type
    url = get_s3_presign_client().generate_presigned_url(
        "put_object", Params=params, ExpiresIn=PRESIGN_TTL_SECONDS,
        HttpMethod="PUT")
    return {
        "url": url,
        "method": "PUT",
        "object_key": object_key,
        "bucket": bucket,
        "expires_in": PRESIGN_TTL_SECONDS,
        "headers": headers,
    }


def refresh_upload(payload: object) -> object:
    """`payload` with its `upload` grant re-signed NOW, for the same object key.

    B-2: the grant minted at dispatch lives `PRESIGN_TTL_SECONDS`; a job that
    waits for a laptop, is requeued or is re-sent after a reconnect would carry
    an expired URL and fail as a 403 on the machine. So a grant is minted every
    time a job is handed to a machine (lease, resume) and the stored one is never
    reused. The key is the one the server minted at dispatch — re-signing never
    moves where the output lands, which is what `verify_result_ref` holds the
    report to. A payload without `upload` is returned unchanged; an `upload`
    whose key is not a server-minted one fails loud rather than being signed.
    """
    if not isinstance(payload, dict) or payload.get("upload") is None:
        return payload
    upload = payload["upload"]
    key = upload.get("object_key") if isinstance(upload, dict) else None
    if not isinstance(key, str) or not key.startswith(f"{KEY_PREFIX}/"):
        raise ValueError("`payload.upload` không mang khoá đối tượng do máy chủ cấp.")
    headers = upload.get("headers") if isinstance(upload.get("headers"), dict) else {}
    content_type = headers.get("Content-Type")
    return {**payload, "upload": presign_put(
        key, content_type=content_type if isinstance(content_type, str) else None)}


def _stored_size(object_key: str) -> int:
    """`ContentLength` of the stored object; `ValueError` when it is not there.

    Through the one S3 gateway (`get_s3_client`, metered). A store error other
    than "no such object" is NOT turned into a verdict about the machine's
    output — it propagates, so the activity retries instead of failing the step.
    """
    from botocore.exceptions import ClientError

    from services.api.config import settings
    from services.infra.s3_client import get_s3_client

    try:
        head = get_s3_client().head_object(Bucket=settings.s3_bucket, Key=object_key)
    except ClientError as exc:
        code = str(exc.response.get("Error", {}).get("Code", ""))
        if code in {"404", "NoSuchKey", "NotFound"}:
            raise ValueError(
                "Máy báo đã tải lên nhưng không có đối tượng nào ở khoá đã cấp.") from exc
        raise
    return int(head.get("ContentLength", -1))


def verify_result_ref(result_ref: object, *, expected_key: str) -> dict:
    """Validate a reported `{object_key, sha256, bytes}` against the minted key.

    Raises `ValueError` on anything else. The key comparison is the point: the
    server decided where the output goes, so a report naming a different key is
    either a bug or an attempt to point a later step at a file of the machine's
    choosing. `sha256` must be the lower-case hex the contract specifies
    (`EdgeJobSha256Hex`), and `bytes` a non-negative integer.

    M6: the claim is then checked against the store itself — the object must
    exist and its size must equal the reported `bytes`. A report is the
    machine's word; a later step reads the object, so the object is what counts.
    """
    if not isinstance(result_ref, dict):
        raise ValueError("Kết quả phải là một đối tượng {object_key, sha256, bytes}.")
    key = result_ref.get("object_key")
    if key != expected_key:
        raise ValueError(
            "Kết quả trả về trỏ tới một đối tượng khác với đối tượng đã cấp phép.")
    digest = result_ref.get("sha256")
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("`sha256` phải là 64 ký tự hex thường.")
    size = result_ref.get("bytes")
    if isinstance(size, bool) or not isinstance(size, int) or size < 0:
        raise ValueError("`bytes` phải là số nguyên không âm.")
    stored = _stored_size(key)
    if stored != size:
        raise ValueError(
            f"Kích thước đối tượng đã lưu ({stored} byte) khác với máy báo ({size} byte).")
    return {"object_key": key, "sha256": digest, "bytes": size}


__all__ = [
    "KEY_PREFIX",
    "PRESIGN_TTL_SECONDS",
    "mint_object_key",
    "presign_put",
    "refresh_upload",
    "safe_filename",
    "verify_result_ref",
]
