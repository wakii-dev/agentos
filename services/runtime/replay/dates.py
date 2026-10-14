"""Date-field commit helpers for replay (TD-0035: extracted VERBATIM from replay_engine.py).

Flexible date parse + format-candidate ordering + Ant-picker commit/read-back.
Re-exported by ``services.runtime.replay_engine``.
"""
from __future__ import annotations

from datetime import date, datetime


#: Formats the platform may inject a date string in (recorded value / mission param).
#: VN portals commonly dd/mm/yyyy; ISO yyyy-mm-dd is also emitted.
_DATE_PARSE_FORMATS = ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%Y/%m/%d", "%m/%d/%Y")

#: Order to RE-RENDER a parsed date when the target picker rejects the recorded
#: format. ISO first — many Ant pickers parse only YYYY-MM-DD (a value typed in
#: dd/mm/yyyy shows in the box but Ant discards it on commit, leaving the field
#: empty). Generic: no per-portal format hardcode.
_DATE_RENDER_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d")

def _parse_date_flexible(value: str) -> "date | None":
    """Parse a date string across the formats the platform emits, or None."""
    v = (value or "").strip()
    if not v:
        return None
    for fmt in _DATE_PARSE_FORMATS:
        try:
            return datetime.strptime(v, fmt).date()
        except ValueError:
            continue
    return None

def _date_candidates(value: str, prefer_fmt: "str | None" = None) -> "list[tuple[str | None, str]]":
    """Ordered ``(render_fmt, string)`` candidates to try when filling a date field.

    ``render_fmt`` is the strftime pattern that produced the string, or ``None`` for
    the raw injected value. Order:
      1. ``prefer_fmt`` first (if given + the value parses) — the format that ALREADY
         committed an earlier date field in this replay. This is critical for a linked
         RANGE picker: once 'from' commits as ISO, typing the *wrong* format into 'to'
         RESETS the whole range (proven on the FRT portal), so subsequent segments must
         lead with the known-good format and never re-try the corrupting one.
      2. the raw injected value (fast path when its format already matches).
      3. the parsed date re-rendered across the common formats.

    A non-date free-text value yields just ``[(None, value)]`` (unchanged)."""
    v = value or ""
    d = _parse_date_flexible(v)
    out: "list[tuple[str | None, str]]" = []
    seen: set[str] = set()

    def _add(fmt: "str | None", s: str) -> None:
        if s and s not in seen:
            seen.add(s)
            out.append((fmt, s))

    if d is not None and prefer_fmt:
        try:
            _add(prefer_fmt, d.strftime(prefer_fmt))
        except (ValueError, KeyError):
            pass
    if v.strip():
        _add(None, v)
    if d is not None:
        for fmt in _DATE_RENDER_FORMATS:
            _add(fmt, d.strftime(fmt))
    return out

async def _set_date_value(page, loc, value: str, timeout_ms: int, prefer_fmt: "str | None" = None) -> "tuple[str, str | None]":
    """Commit a date into a date / RANGE picker and RETURN the value read back from
    the field (``""`` if nothing committed).

    Ant Design date & range pickers are *controlled* inputs with a hard FORMAT gate:
    a value typed in the wrong format shows in the box but Ant DISCARDS it on Enter/
    blur, leaving the field empty. This is the ``report_frt`` root cause — the picker
    parses only ``YYYY-MM-DD`` while the run injected ``30/06/2026`` (dd/mm/yyyy), so
    the range never committed, the portal blocked the search ('Bắt buộc nhập'), and a
    downstream step failed with a MISLEADING error.

    Strategy (generic, no per-portal logic):
      • Build format candidates (``_date_candidates``): the injected value first, then
        the same parsed date re-rendered as ISO / dd-mm / etc.
      • For each candidate: open/focus the field (force-click fallback — the trigger
        is often readonly until clicked), route typing to the ant-v3 popup input when
        the trigger is readonly, CLEAR, type REAL keystrokes (Ant's onChange fires on
        keydown, where ``fill()`` is silently dropped), press Enter, then READ BACK.
      • The first candidate whose read-back is non-empty wins → that format parsed.

    Returns ``(committed_value, winning_fmt)``. ``winning_fmt`` is the strftime
    pattern (or ``None`` = raw value) that committed — the caller CACHES it and passes
    it back as ``prefer_fmt`` for the next date field, so a linked range picker's
    second segment leads with the known-good format and never re-types the corrupting
    one. An empty ``committed_value`` lets the caller FAIL LOUD at the date step.
    """
    async def _readback() -> str:
        try:
            return (await loc.input_value(timeout=2000)) or ""
        except Exception:
            return ""

    candidates = _date_candidates(value, prefer_fmt)
    if not candidates:
        return "", None

    readonly = await loc.get_attribute("readonly")
    short = min(timeout_ms, 5000)
    for fmt, cand in candidates:
        # Open / focus the field. Range & ant-v3 triggers are readonly UNTIL clicked;
        # force-click as a fallback (strict actionability can time out on a readonly
        # trigger).
        try:
            await loc.click(timeout=short)
        except Exception:
            try:
                await loc.click(force=True, timeout=short)
            except Exception:
                pass
        # ant-v3 readonly trigger routes typing to its editable popup input.
        target = loc
        if readonly is not None:
            popup = page.locator(
                ".ant-calendar-input, "
                ".ant-picker-input input:not([readonly]), "
                ".ant-picker-dropdown input:not([readonly])"
            ).first
            try:
                await popup.wait_for(state="visible", timeout=min(timeout_ms, 4000))
                await popup.click(timeout=3000)
                target = popup
            except Exception:
                target = loc
        # CLEAR the field we are about to type into. This used to press ``Control+a``,
        # which is select-all on Windows/Linux but MOVES THE CARET TO LINE START on
        # macOS/Chromium — so each candidate was inserted at position 0 and the field
        # accumulated every format tried, e.g. "2026/04/30" + "30-04-2026" + "30/04/2026"
        # (2026-07-27 audit, TD-0121). ``fill("")`` clears deterministically on every
        # platform; ``ControlOrMeta+a`` is the keyboard fallback for a widget that ignores
        # fill. Ant still needs REAL keystrokes for the VALUE — only the clear is filled.
        try:
            await target.fill("", timeout=2000)
        except Exception:
            try:
                await target.press("ControlOrMeta+a", timeout=2000)
                await target.press("Delete", timeout=2000)
            except Exception:
                pass
        try:
            await page.keyboard.type(cand, delay=25)
            await page.keyboard.press("Enter")
        except Exception:
            pass
        await page.wait_for_timeout(300)
        committed = await _readback()
        if committed.strip():
            return committed, fmt
    # NOTHING committed. Leave the field EMPTY rather than holding the last candidate the
    # picker rejected: a portal field carrying an unparsed date string is silent-wrong input
    # for whatever the run submits next, and the caller fails loud on an empty return anyway.
    for cleanup_target in ({target} if target is not loc else set()) | {loc}:
        try:
            await cleanup_target.fill("", timeout=1000)
        except Exception:  # noqa: BLE001 - best effort; the empty return is the real signal
            pass
    return "", None
