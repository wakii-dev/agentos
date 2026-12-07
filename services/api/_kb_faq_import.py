"""Bulk FAQ import into ONE document from an .xlsx / .csv file — preview, then apply
(spec kb-faq-excel-import R-2…R-8, issue #2736).

Template columns (row 1): ``Câu hỏi*``, ``Đáp án*``, ``Mục nguồn``, ``Cách hỏi khác``
(paraphrases separated by ``;``). One row = one FAQ.

**Not a second write path.** The import is a loop over the single manual add
(:func:`services.api._kb_faq_db.create_manual`) with ``hold_for_review=True``: the same
department / chain / admin read-only rules (checked ONCE for the document by
:func:`services.api._kb_faq_manual.prepare_document`, so they surface as one file-level
error in the FAQ envelope), the same grounding gate per row, the same revision + journal.
The only difference is the outcome: every imported FAQ waits in Chờ duyệt, even when the
importer holds the final stage (OQ-1).

**Preview** (:func:`build_plan`) is a pure read: each line comes back with its
spreadsheet row number (header = 1), ``new`` / ``skip`` / ``error`` and a ``reason``.
**Apply** (:func:`apply_plan`) never trusts a plan from the client: it re-reads the FILE,
re-validates every line, then writes the ``new`` lines in ONE transaction; a refusal on
any line rolls the whole file back.

One reader: the bytes are parsed by ``services.runtime.csv_io`` only (rules §6.4). Line
numbers are exact for ``.xlsx`` (the sheet row). For ``.csv`` they count RECORDS: the
parser drops wholly blank lines and a quoted cell may span lines, so after either the
number is lower than the text-editor line — the template and the guide use ``.xlsx``.
"""
from __future__ import annotations

import io
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Sequence

from ._kb_faq_manual import prepare_document, prepare_manual, resolve_section_path
from ._kb_shorthand_import import ImportFileError, safe_name

logger = logging.getLogger("agentos.api._kb_faq_import")

ALLOWED_SUFFIXES = (".xlsx", ".csv")
MAX_IMPORT_BYTES = 2 * 1024 * 1024
MAX_IMPORT_ROWS = 300
#: Rows read from a sheet before the data-row limit is judged (blank formatted rows).
_READ_CAP = MAX_IMPORT_ROWS * 5
MAX_QUESTION_CHARS, MAX_ANSWER_CHARS, MAX_PARAPHRASES = 1000, 20000, 10
QUESTION_PREVIEW_CHARS = 120
_HEADER_SCAN_ROWS = 10

#: Header aliases (folded: lower-case, no diacritics, trailing ``*`` ignored).
COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "question": ("cau hoi", "question"),
    "answer": ("dap an", "cau tra loi", "tra loi", "answer"),
    "section": ("muc nguon", "muc", "section"),
    "paraphrases": ("cach hoi khac", "paraphrases"),
}
REQUIRED_FIELDS = ("question", "answer")
TEMPLATE_HEADERS = ("Câu hỏi*", "Đáp án*", "Mục nguồn", "Cách hỏi khác")

ACTION_NEW, ACTION_SKIP, ACTION_ERROR = "new", "skip", "error"
REASONS = ("missing_question", "missing_answer", "too_long", "too_many_paraphrases",
           "section_not_found", "grounding_blocked", "duplicate_existing", "duplicate_in_file")
GROUNDING_HINT = "Gợi ý: để trống Mục nguồn hoặc chọn khoản con."
IMPORT_NOTE = "nhập từ tệp {name}, dòng {line}"
#: Per-document lock of one apply (released at commit / rollback) — the repo's pattern
#: (``fact_conflict_reconcile``, ``kb_run_message``).
_APPLY_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))"


class NothingToApplyError(Exception):
    """The file has no ``new`` line — nothing was written (422 ``FAQ_IMPORT_NOTHING_TO_APPLY``).
    Deliberately NOT a ``ValueError``: ``faq_errors`` would answer a generic validation 422."""


class RowRefusedError(Exception):
    """A line was refused while writing; the whole file was rolled back (422
    ``FAQ_IMPORT_ROW_REFUSED``). Not a ``ValueError`` for the same reason."""

    def __init__(self, line: int, reason: str, detail: str) -> None:
        super().__init__(f"dòng {line}: {detail}")
        self.line, self.reason, self.detail = line, reason, detail


@dataclass
class _Item:
    """One data line: the parsed cells and the verdict (internal; never serialised)."""

    line: int
    question: str
    answer: str
    section_text: str
    paraphrases: list[str] = field(default_factory=list)
    action: str = ACTION_ERROR
    reason: str | None = None
    detail: str | None = None
    section: dict[str, Any] | None = None
    warnings: list[str] = field(default_factory=list)
    faq_id: int | None = None

    def row(self) -> dict[str, Any]:
        path = str((self.section or {}).get("section_path") or "") or None
        return {"line": self.line, "question": self.question[:QUESTION_PREVIEW_CHARS],
                "action": self.action, "reason": self.reason, "detail": self.detail,
                "warnings": list(self.warnings), "section_path": path,
                "faq_id": self.faq_id}


# ── reading the file ─────────────────────────────────────────────────────────


def _fold_header(text: Any) -> str:
    from services.runtime.knowledge.lexical_leg import _ascii_fold

    return " ".join(_ascii_fold(re.sub(r"\*+\s*$", "", str(text or "").strip())).split())


def _cell(value: Any) -> str:
    text = str(value if value is not None else "").strip()
    return "" if text.lower() in ("nan", "none", "<na>") else text


def columns_of(headers: Sequence[Any]) -> dict[str, int]:
    """``{field: column index}`` by header alias; the first column of an alias wins."""
    folded = [_fold_header(h) for h in headers]
    found: dict[str, int] = {}
    for name, aliases in COLUMN_ALIASES.items():
        for alias in aliases:
            if alias in folded:
                found[name] = folded.index(alias)
                break
    return found


def _missing_columns(found: dict[str, int]) -> ImportFileError:
    names = {"question": "Câu hỏi", "answer": "Đáp án"}
    missing = ", ".join(f"“{names[f]}”" for f in REQUIRED_FIELDS if f not in found)
    return ImportFileError(f"thiếu cột bắt buộc: {missing} (dòng đầu tiên phải là tiêu đề "
                           f"cột: {', '.join(TEMPLATE_HEADERS)})")


def _read(data: bytes, suffix: str, **kwargs: Any):
    """``csv_io`` — the ONLY reader. Any parser failure is one file error."""
    from services.runtime.csv_io import read_csv_robust, read_excel_robust

    try:
        # One row past the cap: reaching it means the file was CUT, which must fail loud —
        # a silent cut dropped the data rows after many formatted blank rows (MR !1090).
        if suffix == ".xlsx":
            frame = read_excel_robust(data, dtype=str, max_rows=_READ_CAP + 1, **kwargs)
        else:
            frame = read_csv_robust(data, dtype=str, max_rows=_READ_CAP + 1, **kwargs)
    except Exception as exc:  # noqa: BLE001 — any parser failure is one file error
        logger.warning("kb faq import: unreadable file (%s): %s", suffix, type(exc).__name__)
        raise ImportFileError(f"không đọc được tệp: {exc}") from exc
    if len(frame) > _READ_CAP:
        raise ImportFileError(
            f"tệp có hơn {_READ_CAP} dòng, kể cả dòng trống có định dạng — hãy xoá các dòng "
            f"trống thừa (tối đa {MAX_IMPORT_ROWS} dòng dữ liệu)")
    return frame


def _table(data: bytes, suffix: str) -> tuple[dict[str, int], list[tuple[int, list[str]]]]:
    """``(columns, [(line, cells)])`` — blank lines are NOT dropped here."""
    if suffix == ".xlsx":
        grid = _read(data, suffix, header=None)
        cells = [[_cell(c) for c in rec] for rec in grid.itertuples(index=False)]
        for index, rec in enumerate(cells[:_HEADER_SCAN_ROWS]):
            found = columns_of(rec)
            if "question" in found:    # the header row; its row number is the line number
                if any(f not in found for f in REQUIRED_FIELDS):
                    raise _missing_columns(found)
                return found, [(i + 1, row) for i, row in enumerate(cells) if i > index]
        raise _missing_columns({})
    frame = _read(data, suffix)
    found = columns_of(list(frame.columns))
    if any(f not in found for f in REQUIRED_FIELDS):
        raise _missing_columns(found)
    return found, [(i + 2, [_cell(c) for c in rec])
                   for i, rec in enumerate(frame.itertuples(index=False))]


def too_large_text(size: int | None = None) -> str:
    """The over-size reason a person reads (shown verbatim in ``message_vi``): sizes in
    MB through ``_upload_read.size_text`` — the ONE size formatter (MR !1089); the file
    size rounded up, the limit down — plus what to do, as the document upload says it.
    ``size`` is unknown when the bounded read stopped at the limit (only the limit)."""
    from ._upload_read import size_text

    head = (f"tệp {size_text(size, up=True)} vượt giới hạn {size_text(MAX_IMPORT_BYTES)}"
            if size is not None else f"tệp vượt giới hạn {size_text(MAX_IMPORT_BYTES)}")
    return f"{head} — vui lòng tách thành nhiều tệp nhỏ hơn hoặc thử lại với tệp khác"


def parse_file(data: bytes, filename: str) -> list[_Item]:
    """The file's data lines as items (blank lines ignored). Raises
    :class:`ImportFileError` for the file as a whole: type, size, unreadable, missing
    column, no data, more than :data:`MAX_IMPORT_ROWS` lines."""
    suffix = f".{filename.rsplit('.', 1)[-1].lower()}" if "." in filename else ""
    if suffix not in ALLOWED_SUFFIXES:
        raise ImportFileError(
            f"định dạng không được hỗ trợ (chỉ nhận {', '.join(ALLOWED_SUFFIXES)})")
    if not data:
        raise ImportFileError("tệp rỗng")
    if len(data) > MAX_IMPORT_BYTES:
        raise ImportFileError(too_large_text(len(data)))
    found, lines = _table(data, suffix)

    def at(cells: list[str], name: str) -> str:
        index = found.get(name)
        return cells[index] if index is not None and index < len(cells) else ""

    items: list[_Item] = []
    for line, cells in lines:
        question, answer, section = at(cells, "question"), at(cells, "answer"), at(cells, "section")
        raw_paraphrases = at(cells, "paraphrases")
        if not (question or answer or section or raw_paraphrases):
            continue
        items.append(_Item(
            line=line, question=question, answer=answer, section_text=section,
            paraphrases=[p.strip() for p in raw_paraphrases.split(";") if p.strip()]))
    if not items:
        raise ImportFileError("tệp không có dòng dữ liệu nào (ngoài dòng tiêu đề)")
    if len(items) > MAX_IMPORT_ROWS:
        raise ImportFileError(f"tệp có {len(items)} dòng, vượt giới hạn {MAX_IMPORT_ROWS} dòng")
    return items


# ── classifying lines ────────────────────────────────────────────────────────


def _refuse(item: _Item, reason: str, detail: str) -> _Item:
    item.action, item.reason, item.detail = ACTION_ERROR, reason, detail
    return item


def _check_text(item: _Item) -> bool:
    """The cheap, DB-free line rules. ``False`` ⇒ the item already carries its error."""
    item.question = " ".join(item.question.split())
    if not item.question:
        _refuse(item, "missing_question", "Thiếu câu hỏi.")
    elif not item.answer:
        _refuse(item, "missing_answer", "Thiếu đáp án.")
    elif len(item.question) > MAX_QUESTION_CHARS or len(item.answer) > MAX_ANSWER_CHARS:
        _refuse(item, "too_long", f"Câu hỏi tối đa {MAX_QUESTION_CHARS} ký tự, đáp án tối đa "
                                  f"{MAX_ANSWER_CHARS} ký tự.")
    elif len(item.paraphrases) > MAX_PARAPHRASES:
        _refuse(item, "too_many_paraphrases",
                f"Tối đa {MAX_PARAPHRASES} cách hỏi khác (đang có {len(item.paraphrases)}).")
    else:
        return True
    return False


def _repeats(seen: list[tuple[str, int | None]], key: str, section_id: int | None) -> bool:
    """The rule of ``faq_store.find_existing`` applied between the lines of one file:
    same ``question_key``; a line WITHOUT a section repeats any earlier line, a line WITH
    a section repeats only an earlier line of that same section."""
    return any(k == key and (section_id is None or s == section_id) for k, s in seen)


def _classify(conn: Any, tenant_id: str, document_id: int, ctx: Any,
              item: _Item, seen: list[tuple[str, int | None]], *, actor: str,
              roles: Sequence[str]) -> None:
    from services.runtime.knowledge import faq_store

    if not _check_text(item):
        return
    if item.section_text:
        item.section, why = resolve_section_path(item.section_text,
                                                 list(ctx.sections(conn).values()))
        if item.section is None:
            _refuse(item, "section_not_found", why)
            return
    plan = prepare_manual(
        conn, tenant_id, question=item.question, answer=item.answer, document_id=document_id,
        section_id=int(item.section["id"]) if item.section else None,
        paraphrases=item.paraphrases, actor=actor, roles=roles, hold_for_review=True,
        ctx=ctx, strict=False)
    if not plan.verdict.ok:
        hint = f" {GROUNDING_HINT}" if item.section_text else ""
        _refuse(item, "grounding_blocked", f"{plan.verdict.detail}{hint}".strip())
        return
    if plan.exact is not None:
        item.action, item.reason = ACTION_SKIP, "duplicate_existing"
        item.detail = f"Câu hỏi đã có trong văn bản (FAQ #{plan.exact['id']})."
        return
    key = faq_store.question_key(item.question)
    # A repeat inside the file is a SKIP, not an error: the first line wins and the
    # others add nothing, so the author has nothing to fix; the preview names the line.
    if _repeats(seen, key, plan.section_id):
        item.action, item.reason = ACTION_SKIP, "duplicate_in_file"
        item.detail = "Câu hỏi lặp lại trong tệp — chỉ dòng đầu được nhập."
        return
    seen.append((key, plan.section_id))
    item.action = ACTION_NEW


def summarize(items: Sequence[_Item]) -> dict[str, int]:
    count = {a: sum(1 for i in items if i.action == a)
             for a in (ACTION_NEW, ACTION_SKIP, ACTION_ERROR)}
    return {"total": len(items), **count,
            "warning": sum(1 for i in items if i.warnings)}


def _evaluate(conn: Any, tenant_id: str, document_id: int, data: bytes, filename: str | None,
              *, actor: str, roles: Sequence[str]) -> tuple[str, Any, list[_Item]]:
    """Parse + classify. File errors first (no DB), then the DOCUMENT-level rules once
    (they raise the FAQ envelope's errors), then every line. Pure read."""
    name = safe_name(filename)     # basename only (§6.5): echoed in the response and logs
    items = parse_file(data, name)
    ctx = prepare_document(conn, tenant_id, document_id=document_id, actor=actor,
                           roles=roles, hold_for_review=True)
    seen: list[tuple[str, int | None]] = []
    for item in items:
        _classify(conn, tenant_id, document_id, ctx, item, seen, actor=actor, roles=roles)
    return name, ctx, items


def _payload(name: str, document_id: int, items: Sequence[_Item], *, dry_run: bool,
             applied: dict[str, Any] | None) -> dict[str, Any]:
    return {"document_id": int(document_id), "filename": name, "dry_run": dry_run,
            "summary": summarize(items), "rows": [i.row() for i in items],
            "applied": applied}


def build_plan(conn: Any, tenant_id: str, document_id: int, data: bytes,
               filename: str | None, *, actor: str, roles: Sequence[str]) -> dict[str, Any]:
    """Classify every line. PURE READ: the transaction is rolled back at the end."""
    name, _ctx, items = _evaluate(conn, tenant_id, document_id, data, filename,
                                  actor=actor, roles=roles)
    conn.rollback()   # nothing to keep: a preview never writes
    return _payload(name, document_id, items, dry_run=True, applied=None)


def apply_plan(conn: Any, tenant_id: str, document_id: int, data: bytes,
               filename: str | None, *, actor: str, roles: Sequence[str]) -> dict[str, Any]:
    """Re-validate the FILE (a plan from the client is never trusted) and write its
    ``new`` lines in ONE transaction, each as a Chờ duyệt FAQ through ``create_manual``.

    No ``new`` line ⇒ :class:`NothingToApplyError`. A refusal on any line (a gate or a
    race since the preview, a DB fault) rolls back every line and raises
    :class:`RowRefusedError` naming the line.

    kb_notify: ``create_manual`` enqueues its BR-15 notice as an outbox row INSIDE this
    transaction (``kb_notify.emit``), so the rollback removes it and no event outlives a
    row that no longer exists; delivery happens only after the commit (``faq_errors``).
    """
    from . import _kb_faq_db as faqdb

    # Two confirms of the same document must not both pass the duplicate check before
    # either commits (READ COMMITTED hides the other's rows): serialise them per document
    # for this transaction; the second then sees the first's FAQ as `duplicate_existing`.
    with conn.cursor() as cur:
        cur.execute(_APPLY_LOCK_SQL, (f"kb_faq_import:{tenant_id}:{int(document_id)}",))
    name, ctx, items = _evaluate(conn, tenant_id, document_id, data, filename,
                                 actor=actor, roles=roles)
    todo = [i for i in items if i.action == ACTION_NEW]
    if not todo:
        conn.rollback()
        raise NothingToApplyError("không có dòng nào để nhập")
    for item in todo:
        try:
            made = faqdb.create_manual(
                conn, tenant_id, question=item.question, answer=item.answer,
                document_id=document_id,
                section_id=int(item.section["id"]) if item.section else None,
                paraphrases=item.paraphrases, actor=actor, roles=roles,
                hold_for_review=True,
                revision_note=IMPORT_NOTE.format(name=name, line=item.line), ctx=ctx)
        except Exception as exc:  # noqa: BLE001 — ANY refusal on one line undoes the file
            conn.rollback()
            raise _refused(item, exc) from exc
        item.faq_id = int(made["id"])
        item.warnings = ["near_duplicate" for w in made.get("warnings") or []
                         if w.get("code") == "NEAR_DUPLICATE"]
    conn.commit()
    logger.info("kb faq import tenant=%s document=%s created=%d actor=%s",
                tenant_id, document_id, len(todo), actor)
    return _payload(name, document_id, items, dry_run=False,
                    applied={"created": len(todo), "faq_ids": [i.faq_id for i in todo]})


def _refused(item: _Item, exc: Exception) -> RowRefusedError:
    from services.runtime.knowledge import faq_approval

    if isinstance(exc, faq_approval.GateBlocked):
        return RowRefusedError(item.line, "grounding_blocked", str(exc))
    if isinstance(exc, (ValueError, PermissionError)):
        return RowRefusedError(item.line, "refused", str(exc))
    # Type + line only: a DB error message can carry the row (question / answer text).
    logger.warning("kb faq import: line %s failed while writing (%s)", item.line,
                   type(exc).__name__)
    return RowRefusedError(item.line, "write_failed",
                           "Lỗi hệ thống khi lưu dòng này — toàn bộ tệp chưa được nhập.")


# ── the template ─────────────────────────────────────────────────────────────

_GUIDE = (
    "Mỗi dòng là một FAQ của MỘT văn bản nguồn (chọn văn bản khi nhập).",
    "Cột bắt buộc: Câu hỏi*, Đáp án*. Cột tùy chọn: Mục nguồn, Cách hỏi khác.",
    "Mục nguồn: đường dẫn mục của văn bản, ví dụ “Điều 5 › Khoản 1”; có thể ghi phần cuối "
    "của đường dẫn nếu chỉ khớp một mục. Để trống nếu FAQ dựa trên cả văn bản.",
    "Cách hỏi khác: nhiều cách hỏi, ngăn cách bằng dấu chấm phẩy (;), tối đa 10.",
    "Mọi số và ngày trong đáp án phải có trong văn bản nguồn (mục đã chọn).",
    "Tối đa 300 dòng mỗi tệp. Chỉ nhận .xlsx hoặc .csv.",
    "FAQ nhập từ tệp luôn ở trạng thái Chờ duyệt cho tới khi được duyệt.",
    "Dòng ví dụ ở cuối sheet này chỉ để tham khảo: điền FAQ vào sheet “FAQ”.",
)
#: The example row lives on the GUIDE sheet, never on ``FAQ``: an example left in the
#: data sheet would be imported as a real FAQ when its section exists.
_EXAMPLE = ("Đơn xin nghỉ phép gửi trước mấy ngày?",
            "Nhân viên gửi đơn trước 3 ngày làm việc cho quản lý trực tiếp.",
            "Điều 6 › Khoản 1", "Nghỉ phép nộp đơn trước bao lâu; Thủ tục xin nghỉ phép")


def template_xlsx() -> bytes:
    """The import template: sheet ``FAQ`` (the header row only) and ``Huong dan`` (the
    rules, then one example row under the same headers)."""
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "FAQ"        # ASCII: a sheet name is a machine label
    sheet.append(list(TEMPLATE_HEADERS))
    guide = workbook.create_sheet("Huong dan")
    for line in _GUIDE:
        guide.append([line])
    guide.append([])
    guide.append(["Ví dụ:"])
    guide.append(list(TEMPLATE_HEADERS))
    guide.append(list(_EXAMPLE))
    for target, widths in ((sheet, (48, 60, 28, 48)), (guide, (60, 60, 28, 48))):
        for column, width in zip("ABCD", widths):
            target.column_dimensions[column].width = width
    buf = io.BytesIO()
    workbook.save(buf)
    return buf.getvalue()


__all__ = [
    "ACTION_ERROR", "ACTION_NEW", "ACTION_SKIP", "ALLOWED_SUFFIXES", "COLUMN_ALIASES",
    "ImportFileError", "MAX_IMPORT_BYTES", "MAX_IMPORT_ROWS", "NothingToApplyError",
    "too_large_text",
    "REASONS", "RowRefusedError", "TEMPLATE_HEADERS", "apply_plan", "build_plan",
    "columns_of", "parse_file", "safe_name", "summarize", "template_xlsx",
]
