"""One captured page ⇒ a 1-row table (spec ``cowork-sheet-row-enrich`` H4).

Columns, in order::

    __row_key, __url,
    <field>, <field>__approx, <field>__reason      (for every profile field)
    __read_status, __read_reason,
    __final_url                                    (additive, last)

* ``<field>`` — a number field (``kind`` ``number``, the default) is ``Int64``
  (nullable), ``<NA>`` when the number was not verified; a text field (``kind``
  ``text``) is ``object`` holding the normalised ``str`` or ``None``;
* ``<field>__approx`` is ``bool`` — the page only shows a rounded count (always
  ``False`` for a text field);
* ``<field>__reason`` is ``str`` — ``""`` when a value was read, else the field code
  (``missing`` / ``unparsed`` / a profile ``unverifiable.reason``) or, on a page-level
  failure, the page code — a null value always carries its reason;
* ``__read_status`` ∈ ``ok`` (every field read) · ``partial`` (≥1 field null) ·
  ``failed`` (page-level :class:`PageReadError`);
* ``__read_reason`` — the page code on ``failed``, else ``""``;
* ``__final_url`` — the URL the browser ended on, from the capture marker line
  (:func:`~.engine.captured_url`), ``""`` when the page carries none.

``__row_key`` / ``__url`` come from the map item ``_map_row = {row_key, values{url}}``
(H6) when the step runs inside a map; otherwise ``""``.
"""
from __future__ import annotations

from pathlib import PurePosixPath
from typing import Any

import pandas as pd

from ..operations.base import OperationError
from .engine import FieldRead, PageReadError, captured_url, field_kind, read_page

ROW_KEY_COL = "__row_key"
URL_COL = "__url"
STATUS_COL = "__read_status"
REASON_COL = "__read_reason"
FINAL_URL_COL = "__final_url"

#: Captured page bound — the host's ``MAX_CAPTURE_BYTES`` (H1, 12 MiB).
MAX_PAGE_BYTES = 12 * 1024 * 1024
_HTML_EXTS = (".html", ".htm")


def page_reader_profile(profile_id: str, filename: str) -> dict:
    """The validated profile for a fetch op's ``page_reader`` — fail-loud
    (``OperationError``) when the file is not a captured ``.html``/``.htm`` page or the
    profile is unknown/malformed."""
    from . import load_profile

    if PurePosixPath(filename or "").suffix.lower() not in _HTML_EXTS:
        raise OperationError(
            f"page_reader {profile_id!r} needs a captured .html page, got {filename!r}",
            kind="fetch")
    try:
        return load_profile(profile_id)
    except (KeyError, ValueError) as exc:
        raise OperationError(f"page_reader {profile_id!r}: {exc}", kind="fetch") from exc


def page_frame_from_bytes(profile: dict, body: bytes, key: str, map_row: Any = None):
    """Decode a captured page (UTF-8, ≤ :data:`MAX_PAGE_BYTES`) and read it."""
    if len(body) > MAX_PAGE_BYTES:
        raise OperationError(
            f"captured page {key!r} exceeds {MAX_PAGE_BYTES} bytes", kind="fetch")
    try:
        html = body.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise OperationError(f"captured page {key!r} is not UTF-8: {exc}", kind="fetch") from exc
    return page_read_frame(profile, html, map_row)


def map_row_identity(map_row: Any) -> tuple[str, str]:
    """``(row_key, url)`` of a map item, ``("", "")`` when absent."""
    if not isinstance(map_row, dict):
        return "", ""
    values = map_row.get("values") if isinstance(map_row.get("values"), dict) else {}
    row_key, url = map_row.get("row_key"), values.get("url")
    return (row_key if isinstance(row_key, str) else "",
            url if isinstance(url, str) else "")


def page_read_frame(profile: dict, html: str, map_row: Any = None) -> pd.DataFrame:
    """Read ``html`` with ``profile`` and return the H4 1-row frame. Never raises for
    a page the reader cannot read — that row is ``failed`` with its code."""
    row_key, url = map_row_identity(map_row)
    kinds = {f["name"]: field_kind(f) for f in profile["fields"]}
    names = list(kinds)
    try:
        fields = read_page(url, html, profile).fields
        page_code = ""
    except PageReadError as exc:
        page_code = exc.code
        fields = {name: FieldRead(reason=exc.code) for name in names}
    if page_code:
        status = "failed"
    elif any(fields[name].value is None for name in names):
        status = "partial"
    else:
        status = "ok"

    cols: dict[str, pd.Series] = {
        ROW_KEY_COL: pd.Series([row_key], dtype=object),
        URL_COL: pd.Series([url], dtype=object),
    }
    for name in names:
        read = fields[name]
        if kinds[name] == "text":
            cols[name] = pd.Series([read.value], dtype=object)
        else:
            cols[name] = pd.Series(pd.array([read.value], dtype="Int64"))
        cols[f"{name}__approx"] = pd.Series([bool(read.approx)], dtype=bool)
        cols[f"{name}__reason"] = pd.Series(["" if read.value is not None else read.reason],
                                            dtype=object)
    cols[STATUS_COL] = pd.Series([status], dtype=object)
    cols[REASON_COL] = pd.Series([page_code], dtype=object)
    cols[FINAL_URL_COL] = pd.Series([captured_url(html) or ""], dtype=object)
    return pd.DataFrame(cols)


__all__ = ["FINAL_URL_COL", "MAX_PAGE_BYTES", "REASON_COL", "ROW_KEY_COL", "STATUS_COL",
           "URL_COL",
           "map_row_identity", "page_frame_from_bytes", "page_read_frame",
           "page_reader_profile"]
