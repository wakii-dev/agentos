"""The ``screenshot`` step of a recording replay (spec recording-screenshot-evidence R-2,
R-7, R-10).

Harness: **Tool** (a recorded action the server replay executes) + **Observability**
(the PNG is evidence a later step reads by its ``minio://`` ref; every capture is
counted). A screenshot step is passive — it never changes the page — and its PNG is the
DELIVERABLE of the step, so every boundary fails loud instead of degrading:

* the element of an ``element`` scope is not on the page ⇒ the step fails (the replay
  then takes its usual failure screenshot), never an empty or full-page image instead;
* the PNG is larger than :data:`MAX_SCREENSHOT_BYTES` ⇒ the step fails, never cut down;
* the uploader cannot hand back a ref (no object store, no run, no tenant) ⇒ the step
  fails — unlike the best-effort failure screenshot, nothing downstream can use a shot
  that was not stored;
* a ``mask`` selector that cannot be turned into a locator ⇒ the step fails (an unmasked
  field would leak what the person asked to hide).

The uploader contract is ``minio_writer.upload_ref(name=, body=, content_type=) -> str``
(``browser_worker_artifacts._MinIOArtifactWriter.upload_ref``): the platform-bucket ref
under ``tenants/<t>/runs/<run>/browser/``, or an exception. One entry per shot:
``{name, filename, ref, size_bytes, sha256}`` — :func:`screenshot_table` turns the list
into the table a ``fetch`` step returns.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any

from prometheus_client import Counter, Histogram

from .resolve import _build_locator, _resolve_locator

#: The recorded action (``RECORDED_STEP_SCHEMA`` enum).
SCREENSHOT_ACTION = "screenshot"
#: ``scope`` values; an absent scope is the full page (B, OQ-5).
SCOPES: tuple[str, ...] = ("viewport", "full_page", "element")
DEFAULT_SCOPE = "full_page"
#: The shot's name: a slug, unique per recording; the file is ``<name>.png``.
NAME_PATTERN = r"^[a-z][a-z0-9-]{0,62}$"
_NAME_RE = re.compile(NAME_PATTERN)
#: Largest PNG a step may produce (the attachment cap of ``tools/mcp_file_input``).
MAX_SCREENSHOT_BYTES = 5 * 1024 * 1024
#: Columns of the table a screenshot-only fetch returns (one row per shot).
TABLE_COLUMNS: tuple[str, ...] = ("name", "ref", "filename", "size_bytes", "sha256")

#: Bounded ``outcome`` values of :data:`SCREENSHOT_TOTAL`.
OUTCOMES: tuple[str, ...] = ("ok", "invalid", "element_not_found", "mask_invalid",
                             "too_large", "upload_unavailable", "error")
SCREENSHOT_TOTAL = Counter(
    "agentos_replay_screenshot_total",
    "Screenshot steps of a server-side recording replay, by outcome",
    ["outcome"],
)
SCREENSHOT_BYTES = Histogram(
    "agentos_replay_screenshot_bytes",
    "Size of the PNG a successful screenshot step stored",
    buckets=(50_000, 100_000, 250_000, 500_000, 1_000_000, 2_000_000, 3_000_000,
             MAX_SCREENSHOT_BYTES),
)


class ScreenshotError(RuntimeError):
    """A screenshot step that cannot deliver its PNG; ``outcome`` is the metric label.

    A ``RuntimeError`` (not ``ValueError``) on purpose: ``replay()`` handles it like any
    failing step — failure screenshot, ``status='failed'``, stop."""

    def __init__(self, outcome: str, message: str) -> None:
        self.outcome = outcome if outcome in OUTCOMES else "error"
        super().__init__(message)


def _count(outcome: str) -> None:
    SCREENSHOT_TOTAL.labels(outcome=outcome if outcome in OUTCOMES else "error").inc()


def _checked(step: dict, taken: list[dict]) -> tuple[str, str, list[dict]]:
    """``(name, scope, selectors)`` of a well-formed step (else :class:`ScreenshotError`)."""
    seq = step.get("seq")
    name = step.get("name")
    if not isinstance(name, str) or not _NAME_RE.match(name):
        raise ScreenshotError("invalid", f"Bước {seq}: tên ảnh {name!r} không hợp lệ "
                              f"(chữ thường, số, gạch nối; bắt đầu bằng chữ).")
    if any(shot.get("name") == name for shot in taken):
        raise ScreenshotError("invalid", f"Bước {seq}: tên ảnh {name!r} đã dùng ở một bước "
                              "chụp trước trong cùng bản ghi.")
    scope = step.get("scope") or DEFAULT_SCOPE
    if scope not in SCOPES:
        raise ScreenshotError("invalid", f"Bước {seq}: phạm vi chụp {scope!r} không hợp lệ.")
    selectors = [s for s in step.get("selectors") or [] if isinstance(s, dict)]
    if scope == "element" and not selectors:
        raise ScreenshotError("invalid", f"Bước {seq}: chụp một vùng cần bộ chọn phần tử.")
    return name, scope, selectors


def _masks(page: Any, step: dict) -> list[Any]:
    """One locator per ``mask`` selector (all its matches are covered)."""
    out = []
    for sel in step.get("mask") or []:
        strategy = sel.get("strategy") if isinstance(sel, dict) else None
        value = sel.get("value") if isinstance(sel, dict) else None
        loc = None
        if isinstance(value, str) and value:
            loc = (page.locator(f"xpath={value}") if strategy == "xpath"
                   else _build_locator(page, str(strategy), value))
        if loc is None:
            raise ScreenshotError("mask_invalid", f"Bước {step.get('seq')}: vùng che "
                                  f"{sel!r} không dựng được bộ chọn — không chụp ảnh lộ "
                                  "vùng cần che.")
        out.append(loc)
    return out


async def take_screenshot(page: Any, step: dict, *, minio_writer: Any, timeout_ms: int,
                          taken: list[dict]) -> dict:
    """Capture one ``screenshot`` step, store it, return its result entry.

    ``taken`` = the shots this replay already holds (a repeated name fails loud)."""
    try:
        name, scope, selectors = _checked(step, taken)
        upload_ref = getattr(minio_writer, "upload_ref", None)
        if upload_ref is None:
            raise ScreenshotError("upload_unavailable", f"Bước {step.get('seq')}: không có "
                                  "kho tệp để lưu ảnh chụp — bước chụp ảnh cần kho tệp.")
        masks = _masks(page, step)
        if scope == "element":
            loc, _ = await _resolve_locator(page, selectors, timeout_ms)
            if loc is None:
                raise ScreenshotError("element_not_found", f"Bước {step.get('seq')}: không "
                                      f"thấy vùng cần chụp cho ảnh {name!r}.")
            png = await loc.screenshot(mask=masks, timeout=timeout_ms)
        else:
            png = await page.screenshot(full_page=scope == "full_page", mask=masks,
                                        timeout=timeout_ms)
        if len(png) > MAX_SCREENSHOT_BYTES:
            raise ScreenshotError("too_large", f"Bước {step.get('seq')}: ảnh {name!r} "
                                  f"{len(png)} byte vượt giới hạn {MAX_SCREENSHOT_BYTES} — "
                                  "chụp một vùng nhỏ hơn.")
        filename = f"{name}.png"
        try:
            ref = upload_ref(name=filename, body=png, content_type="image/png")
        except Exception as exc:
            raise ScreenshotError("upload_unavailable", f"Bước {step.get('seq')}: không "
                                  f"lưu được ảnh {name!r}: {exc}") from exc
    except ScreenshotError as exc:
        _count(exc.outcome)
        raise
    except Exception:
        _count("error")
        raise
    _count("ok")
    SCREENSHOT_BYTES.observe(len(png))
    return {"name": name, "filename": filename, "ref": ref, "size_bytes": len(png),
            "sha256": hashlib.sha256(png).hexdigest()}


def screenshot_table(shots: list[dict]) -> Any:
    """The ``fetch`` result of a screenshot recording: one row per stored shot."""
    import pandas as pd

    rows = [{col: shot.get(col) for col in TABLE_COLUMNS} for shot in shots
            if isinstance(shot, dict) and shot.get("ref") and shot.get("name")]
    return pd.DataFrame(rows, columns=list(TABLE_COLUMNS))


__all__ = ["DEFAULT_SCOPE", "MAX_SCREENSHOT_BYTES", "NAME_PATTERN", "OUTCOMES",
           "SCOPES", "SCREENSHOT_ACTION", "SCREENSHOT_BYTES", "SCREENSHOT_TOTAL",
           "ScreenshotError", "TABLE_COLUMNS", "screenshot_table", "take_screenshot"]
