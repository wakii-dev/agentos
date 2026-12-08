"""KB document media type — the ONE place it is decided (GitLab #2777).

A KB original reaches the object store through several doors (multipart upload,
re-upload, link fetch, connector sync) and leaves through one presigned "view"
link. Before #2777 every door stored whatever ``Content-Type`` its client sent and
the view link signed that value back as ``ResponseContentType``: a real PDF sent as
``application/octet-stream`` could not be shown in the "Bản gốc" frame, and an
upload declared ``text/html`` was served inline on the object-store host.

Two rules, both here:

* :func:`detect` — the stored type comes from the file NAME (the KB extension
  allowlist already gates it) plus a byte sniff, through the shared
  ``content_formats.classify_content`` registry. A client header is never an input.
* :func:`serving` — the view link derives its type from the object key with the
  same :func:`detect`, so rows stored before the fix are served correctly without a
  data migration, and only :data:`INLINE_SAFE` types may render inline; anything
  else (HTML, SVG, XML, office files…) is sent as an attachment.
"""
from __future__ import annotations

from pathlib import PurePosixPath

OCTET_STREAM = "application/octet-stream"

#: Types a browser renders without running document-supplied script. Everything
#: outside this set is served ``attachment`` — never ``text/html`` / SVG / XML inline.
INLINE_SAFE: frozenset[str] = frozenset({
    "application/pdf", "text/plain",
    "image/png", "image/jpeg", "image/gif", "image/webp",
})


def _normalize(value: str | None) -> str:
    return (value or "").split(";", 1)[0].strip().lower()


def detect(filename: str, prefix: bytes = b"") -> str:
    """Media type of a KB original from its name + leading bytes; never a client header.

    ``.txt`` is KB plain text (the shared registry files it under the ``csv`` table
    format), everything else is the registry format's canonical type. Unknown ⇒
    ``application/octet-stream`` (fail-safe: never inline).
    """
    from services.runtime.content_formats import classify_content
    from services.runtime.knowledge.source_parse import PLAIN_TEXT_SUFFIXES
    from services.runtime.operation_errors import OperationError

    name = (filename or "").split("?", 1)[0].rsplit("/", 1)[-1]
    if PurePosixPath(name).suffix.lower() in PLAIN_TEXT_SUFFIXES:
        return "text/plain"
    try:
        return classify_content(name, None, prefix).content_types[0]
    except OperationError:
        return OCTET_STREAM


def stored(filename: str, content: bytes = b"", hint: str | None = None) -> str:
    """The value written to ``kb_document.mime_type`` (``content`` may be the whole file).

    :func:`detect` decides; ``hint`` (a connector's server-side type) is kept only
    when the name and bytes say nothing — and :func:`serving` still gates inline.
    """
    from services.api.config import settings

    detected = detect(filename, content[: settings.doc_sniff_prefix_bytes])
    if detected == OCTET_STREAM:
        return _normalize(hint) or OCTET_STREAM
    return detected


def serving(object_key: str, stored_type: str | None = None) -> tuple[str, bool]:
    """``(content_type, inline_allowed)`` for a presigned link to ``object_key``.

    Derived from the key's basename with :func:`detect` (existing rows need no
    backfill); the stored value is used only when the key carries no known
    extension. ``inline_allowed`` is ``True`` only for :data:`INLINE_SAFE`.
    """
    mime = detect(str(object_key or "").rsplit("/", 1)[-1])
    if mime == OCTET_STREAM:
        mime = _normalize(stored_type) or OCTET_STREAM
    return mime, mime in INLINE_SAFE


__all__ = ["INLINE_SAFE", "OCTET_STREAM", "detect", "serving", "stored"]
