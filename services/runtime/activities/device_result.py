"""The read-back of a form submitted on the person's machine becomes the step's
result (spec ``mcp-enablement`` R-8).

Harness mapping (rules §0): **Validation** — a recorded ``action`` (``ai/device_step.
compile_device_action_step``) fills in and submits a web form, then reads the result
back with ``read_text`` steps. The machine uploads that read-back as a small JSON object
to the key the server minted (bytes never ride the control channel, exactly like a
download); ``edge_dispatch`` verifies the upload (``artifacts.verify_result_ref``) and
this module reads it and holds it to what the recording declared.

Fail-closed, at the step that submitted the form — a non-retryable failure, because
re-polling the same finished job cannot change what the machine read:

* an object larger than :data:`MAX_RESULT_BYTES`, not JSON, or not an object;
* a field set different from the recording's ``read_text`` fields (missing or extra);
* a value that is not a non-empty string of at most :data:`MAX_FIELD_CHARS` characters.

On success each field is returned twice: under ``result`` (the whole read-back) and
flattened (``${<step>.<field>}``), the same convention as ``mcp_call`` outputs.
"""
from __future__ import annotations

import json
import logging
from typing import Any

logger = logging.getLogger("agentos.runtime.activities.device_result")

#: Upper bound on the uploaded read-back. It is a handful of short strings.
MAX_RESULT_BYTES = 64 * 1024
#: Upper bound on one field — the extension caps what it reads at the same length.
MAX_FIELD_CHARS = 2000


def _refuse(message: str) -> Exception:
    from temporalio.exceptions import ApplicationError

    return ApplicationError(
        f"bad_result: {message}", "bad_result", type="EdgeResultInvalid", non_retryable=True)


def _read_object(object_key: str, *, max_bytes: int = MAX_RESULT_BYTES) -> bytes:
    """What the machine uploaded, through the shared S3 gateway, bounded: one byte over
    ``max_bytes`` comes back so the caller can tell "too large" from "exactly full"."""
    from services.api.config_infra import get_s3_bucket_if_set
    from services.infra.s3_client import get_s3_client

    bucket = get_s3_bucket_if_set()
    if not bucket:
        raise _refuse(f"S3 bucket not configured — cannot read the device result {object_key!r}")
    obj = get_s3_client().get_object(
        Bucket=bucket, Key=object_key, Range=f"bytes=0-{max_bytes}")
    return obj["Body"].read()


def parse_result(raw: bytes, *, expected_fields: list[str]) -> dict[str, str]:
    """Validate the read-back bytes against the recording's ``read_text`` fields."""
    if len(raw) > MAX_RESULT_BYTES:
        raise _refuse(f"kết quả biểu mẫu vượt {MAX_RESULT_BYTES} byte")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise _refuse("kết quả biểu mẫu từ máy không phải JSON hợp lệ") from exc
    if not isinstance(data, dict):
        raise _refuse("kết quả biểu mẫu từ máy phải là một đối tượng {tên: giá trị}")
    expected = set(expected_fields)
    missing = sorted(expected - set(data))
    extra = sorted(set(data) - expected)
    if missing or extra:
        raise _refuse(
            "máy không đọc lại đúng các kết quả bản ghi đã khai "
            f"(thiếu: {missing or '-'}, thừa: {extra or '-'})")
    out: dict[str, str] = {}
    for name in expected_fields:
        value = data[name]
        if not isinstance(value, str) or not value.strip() or len(value) > MAX_FIELD_CHARS:
            raise _refuse(
                f"kết quả {name!r} phải là chuỗi không rỗng, tối đa {MAX_FIELD_CHARS} ký tự")
        out[name] = value.strip()
    return out


def result_outputs(object_key: str, *, expected_fields: list[str]) -> dict[str, Any]:
    """``{"result": {...}, <field>: <text>, ...}`` for the step's outputs."""
    fields = parse_result(_read_object(object_key), expected_fields=expected_fields)
    logger.info("device form result read: %d field(s) from %s", len(fields), object_key)
    return {"result": dict(fields), **fields}


__all__ = ["MAX_FIELD_CHARS", "MAX_RESULT_BYTES", "parse_result", "result_outputs"]
