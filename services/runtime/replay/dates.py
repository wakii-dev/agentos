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

#: Reason code carried by a date step whose field reads back a DIFFERENT date than the
#: one requested (TD-0237) — e.g. the picker kept its pre-filled default.
DATE_READBACK_MISMATCH = "date_readback_mismatch"


class DateReadbackMismatch(RuntimeError):
    """A date field committed a value, but not the requested date (TD-0237).

    Raised instead of returning the wrong value: the replay engine records it as a
    FAILED step (screenshot + ``result.error``) before Search/Download can fetch data
    for the wrong date range. A ``RuntimeError`` on purpose — the engine re-raises
    ``ValueError`` out of the step loop, while every other step error becomes a failed
    step."""

    code = DATE_READBACK_MISMATCH

    def __init__(self, requested: str, read_back: "list[str]"):
        self.requested = requested
        self.read_back = read_back
        seen = ", ".join(repr(v) for v in read_back)
        super().__init__(
            f"[{DATE_READBACK_MISMATCH}] Ô ngày không nhận giá trị '{requested}': sau khi "
            f"thử mọi định dạng, ô vẫn hiển thị {seen} (khác ngày yêu cầu — có thể là ngày "
            f"mặc định của trang). Dừng trước khi tìm/tải để không lấy dữ liệu sai khoảng "
            f"ngày. Kiểm tra ô chọn ngày hoặc ghi lại (re-record)."
        )


def _parse_date_with_fmt(value: str) -> "tuple[date | None, str | None]":
    """Parse a date string across the formats the platform emits → ``(date, fmt)``."""
    v = (value or "").strip()
    if not v:
        return None, None
    for fmt in _DATE_PARSE_FORMATS:
        try:
            return datetime.strptime(v, fmt).date(), fmt
        except ValueError:
            continue
    return None, None


def _parse_date_flexible(value: str) -> "date | None":
    """Parse a date string across the formats the platform emits, or None."""
    return _parse_date_with_fmt(value)[0]


def _readback_is_date(read_back: str, requested: date, typed_fmt: "str | None") -> bool:
    """True when the value read back from a date field IS ``requested`` (TD-0237).

    Semantic, not textual: the picker may re-display the typed date in its own format
    (typed ISO, shown dd/mm/yyyy). The format we TYPED is tried first — it disambiguates
    dd/mm vs mm/dd — then the platform's parse order (``_DATE_PARSE_FORMATS``, dd/mm
    first). A datetime picker's trailing time (``2026-06-30 00:00``) is ignored. An
    unparseable or different value is NOT the requested date — never "non-empty = ok"."""
    v = (read_back or "").strip()
    if not v:
        return False
    for text in dict.fromkeys((v, v.split()[0])):
        if typed_fmt:
            try:
                return datetime.strptime(text, typed_fmt).date() == requested
            except ValueError:
                pass
        parsed = _parse_date_flexible(text)
        if parsed is not None:
            return parsed == requested
    return False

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
      • The first candidate whose read-back IS the requested date wins (TD-0237:
        parsed + compared semantically, so a picker that keeps its pre-filled default
        date does NOT count as committed). A non-date free-text value keeps the old
        "read-back non-empty" rule — there is no date to compare against.

    Returns ``(committed_value, winning_fmt)``. ``winning_fmt`` is the strftime
    pattern (or ``None`` = raw value) that committed — the caller CACHES it and passes
    it back as ``prefer_fmt`` for the next date field, so a linked range picker's
    second segment leads with the known-good format and never re-types the corrupting
    one. An empty ``committed_value`` lets the caller FAIL LOUD at the date step; a
    field that only ever reads back a DIFFERENT date raises ``DateReadbackMismatch``.
    """
    async def _readback() -> str:
        try:
            return (await loc.input_value(timeout=2000)) or ""
        except Exception:
            return ""

    candidates = _date_candidates(value, prefer_fmt)
    if not candidates:
        return "", None
    requested, raw_fmt = _parse_date_with_fmt(value)
    wrong_reads: "list[str]" = []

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
        if requested is None:
            if committed.strip():  # free text: nothing to compare against
                return committed, fmt
        elif _readback_is_date(committed, requested, fmt or raw_fmt):
            return committed, fmt
        elif committed.strip() and committed not in wrong_reads:
            wrong_reads.append(committed)
    # NOTHING committed. Leave the field EMPTY rather than holding the last candidate the
    # picker rejected: a portal field carrying an unparsed date string is silent-wrong input
    # for whatever the run submits next, and the caller fails loud on an empty return anyway.
    for cleanup_target in ({target} if target is not loc else set()) | {loc}:
        try:
            await cleanup_target.fill("", timeout=1000)
        except Exception:  # noqa: BLE001 - best effort; the empty return is the real signal
            pass
    if wrong_reads:
        raise DateReadbackMismatch(value, wrong_reads)
    return "", None
