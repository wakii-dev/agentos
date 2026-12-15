"""Multipart reading for ``/feedback`` (spec platform-feedback R-5, R-6).

Bounded BEFORE anything is stored: at most :data:`MAX_FILES` parts, each read
through the ONE bounded reader (``_upload_read.read_bounded``) with the budget
that is LEFT of :data:`MAX_TOTAL_BYTES`, so the API pod never holds more than
the cap + 1 byte. Names are reduced to ``Path(name).name`` (``''`` / ``..`` /
dot-prefixed refused). Type and magic-byte checks live in the runtime
(``feedback.attachments.classify``), shared by create and reply. The reading itself is
the generic ``object_attachments`` area reader (spec work-intake S0 / AD-1).
"""
from __future__ import annotations

import json

from fastapi import UploadFile

from services.runtime.feedback import (
    MAX_CONTEXT_BYTES, MAX_FILES, MAX_TOTAL_BYTES, FeedbackValidationError, utf8_bytes,
)
from services.runtime.feedback.attachments import AREA, IncomingFile

from ._upload_read import read_bounded


async def read_files(files: list[UploadFile] | None) -> list[IncomingFile]:
    """The uploaded parts as :class:`IncomingFile` — count, name and size checked
    (``object_attachments.files.AttachmentArea.read_parts``). Alone over the cap ⇒
    ``FILE_TOO_LARGE``; together over it ⇒ ``FEEDBACK_TOO_LARGE``."""
    return await AREA.read_parts(files, read=read_bounded, max_files=MAX_FILES,
                                 max_total=MAX_TOTAL_BYTES)


def parse_context(raw: str | None) -> dict:
    """The ``context`` form field (a JSON string) → object; ≤ 64 KiB UTF-8, else 422.

    Unencodable text (a lone surrogate) is a 422 here; an escaped one (``"\\ud83d"``)
    decodes fine and is refused by ``store.validate_context`` (review pass 4, finding 2)."""
    if raw is None or not raw.strip():
        return {}
    if len(utf8_bytes(raw, "context")) > MAX_CONTEXT_BYTES:
        raise FeedbackValidationError(f"context vượt quá {MAX_CONTEXT_BYTES} byte")
    try:
        value = json.loads(raw)
    except ValueError as exc:
        raise FeedbackValidationError("context không phải JSON hợp lệ") from exc
    if not isinstance(value, dict):
        raise FeedbackValidationError("context phải là một đối tượng JSON")
    return value


__all__ = ["parse_context", "read_files"]
