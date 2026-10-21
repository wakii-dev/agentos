"""R-18 — bulk dictionary import from a CSV/XLSX file (preview, then apply).

HR already keeps the abbreviation/synonym list in a spreadsheet, and the complaint
(#2) is having to retype it one term at a time. So the file becomes the input: this
module turns an uploaded sheet into dictionary rows, reports what is wrong PER LINE
before anything is written, and leaves the writing to the one store door.

Three rules this module exists to keep:

1. **One reader.** The bytes are parsed by ``services.runtime.csv_io``
   (``read_csv_robust`` / ``read_excel_robust``) — rules §6.4 forbids a second
   ``pd.read_csv``/``read_excel`` anywhere else, because two readers disagreeing on
   encoding/delimiter is how the same file imports differently twice.
2. **One writer.** Nothing here touches SQL; :func:`apply_plan` hands the accepted
   rows to ``kb_shorthand_store.write_rows`` in ONE transaction, so a failure
   half-way cannot leave half a dictionary behind (R-18 "không ghi nửa vời") and the
   tenant scoping / validation / cache invalidation stay in the one place that owns
   them.
3. **Preview before write.** :func:`build_plan` is a pure read: it classifies every
   line as ``new`` / ``update`` / ``duplicate`` / ``error`` with the line number the
   admin sees in Excel, so "ghi đè nghĩa đang dùng" is a visible decision rather
   than a surprise — an imported ``active`` expansion is applied to live questions
   the moment it lands.

Imported rows are ``status='active', source='admin'``: a human uploading their own
list IS the review (R-18 "từ mới có hiệu lực ngay lượt sau"). That is the opposite
of the mined proposals in :mod:`kb_synonym_mining`, which no human has seen yet and
therefore land ``proposed``.

**Conflict policy is the import's own choice (R-24, B Q23 = (a)).** An ``update``
line names a term the tenant is already using with a DIFFERENT wording. Whether
that file wins is the admin's decision PER IMPORT, not a property of the code:

* ``CONFLICT_KEEP`` (the DEFAULT) never touches an existing row, so a re-run or a
  partially-overlapping file adds only what is new and leaves every wording the
  assistant is using today exactly as it was. The ``update`` lines are reported as
  SKIPPED — the preview already told the admin which live expansions they are;
* ``CONFLICT_UPSERT`` is the deliberate "ghi đè" — the file is the source of truth
  and its wording replaces what is there.

The policy only decides what happens to ``update`` lines: ``new`` rows always land
(the term does not exist either way) and ``duplicate``/``error`` lines are untouched
by either policy. The store's ``ON CONFLICT … DO NOTHING`` already implements
``keep`` (``kb_shorthand_store.CONFLICT_KEEP``); this module only PICKS it. It is a
soft policy, not an absolute block — the hard refusal is the per-line validation
that already runs in :func:`build_plan` (a bad row is ``error`` and is never
written under either policy).
"""
from __future__ import annotations

import logging
from pathlib import PurePosixPath
from typing import Any

logger = logging.getLogger("agentos.api._kb_shorthand_import")

#: What a dictionary file may be. Deliberately NOT the KB document allowlist
#: (``_kb_upload.allowed_extensions``): that one is "what the ingest pipeline can
#: parse into policy text", this one is "what ``csv_io`` can read as a table".
CSV_SUFFIXES = (".csv", ".tsv", ".txt")
SHEET_SUFFIXES = (".xlsx", ".xlsm", ".xls")
ALLOWED_SUFFIXES = CSV_SUFFIXES + SHEET_SUFFIXES

#: Bounds. A dictionary is a few hundred terms; anything larger is a wrong file and
#: is refused BEFORE parsing, so the API pod cannot be made to parse a 600 MB export.
MAX_IMPORT_BYTES = 2 * 1024 * 1024
MAX_IMPORT_ROWS = 2000

#: Header aliases, compared folded (lower-case, no diacritics, collapsed spaces), so
#: "Thuật ngữ", "THUAT NGU" and "term" are the same column. Vietnamese first: that
#: is what HR's existing sheets are headed with.
COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "term": ("thuat ngu", "tu viet tat", "viet tat", "term"),
    "expansion": ("nghia day du", "nghia", "dien giai", "cum tu day du", "expansion"),
    "kind": ("loai", "kieu", "kind"),
    "scope": ("pham vi", "scope"),
    "note": ("ghi chu", "note"),
}

#: ``loại`` values → ``kb_shorthand.kind``. An unrecognised value is a ROW ERROR,
#: never a silent default: "viết tắt" REPLACES the word in a question while "đồng
#: nghĩa" ADDS to it, so guessing would change what the file means.
KIND_ALIASES: dict[str, str] = {
    "viet tat": "abbreviation", "tu viet tat": "abbreviation",
    "abbreviation": "abbreviation", "abbr": "abbreviation",
    "dong nghia": "synonym", "tu dong nghia": "synonym", "synonym": "synonym",
}

#: ``phạm vi`` values. Only the caller's OWN tenant can be written here — the
#: shared dictionary is seeded by migration and is read-only through the API
#: (``kb_shorthand_store`` writes ``WHERE tenant_id = %s`` by construction), so a
#: row asking for "chung" is reported rather than quietly imported as a tenant row.
SCOPE_TENANT_VALUES = ("", "rieng", "noi bo", "tenant", "don vi", "cong ty")
SCOPE_SHARED_VALUES = ("chung", "dung chung", "toan he thong", "shared", "global")

#: Row classification (the FE shows one badge per line).
ACTION_NEW = "new"
ACTION_UPDATE = "update"
ACTION_DUPLICATE = "duplicate"
ACTION_ERROR = "error"
ACTIONS = (ACTION_NEW, ACTION_UPDATE, ACTION_DUPLICATE, ACTION_ERROR)

#: Rows that :func:`apply_plan` writes. ``duplicate`` is already in the dictionary
#: with the same meaning (nothing to do) and ``error`` was never accepted.
WRITABLE_ACTIONS = (ACTION_NEW, ACTION_UPDATE)


class ImportFileError(ValueError):
    """The FILE is unusable (wrong type, too big, unreadable, no term column).

    Distinct from a row error on purpose: the route answers 422 with one message
    about the file, instead of a per-row list that would all say the same thing.
    """


def _fold(text: Any) -> str:
    """Folded comparison key — the Python mirror of SQL ``kb_unaccent`` (§6.4 DRY)."""
    from services.runtime.knowledge.lexical_leg import _ascii_fold

    return " ".join(_ascii_fold(str(text if text is not None else "")).split())


def safe_name(raw: str | None) -> str:
    """The uploaded file's BASENAME, traversal-free (§6.5).

    The file is never written to disk — it is parsed from memory — but the name is
    echoed back in the response and the log line, so it is reduced to a basename
    with no separators, no ``..`` and no dot-prefix first.
    """
    name = PurePosixPath(str(raw or "").replace("\\", "/")).name.strip()
    if not name or name.startswith(".") or any(c < " " for c in name):
        raise ImportFileError(f"tên tệp không hợp lệ: {str(raw or '')!r}")
    return name


def _frame(data: bytes, filename: str):
    """Parse the upload into a DataFrame through ``csv_io`` — the ONLY reader."""
    from services.runtime.csv_io import read_csv_robust, read_excel_robust

    suffix = f".{filename.rsplit('.', 1)[-1].lower()}" if "." in filename else ""
    if suffix not in ALLOWED_SUFFIXES:
        raise ImportFileError(
            f"định dạng không được hỗ trợ (chỉ nhận {', '.join(ALLOWED_SUFFIXES)})")
    if not data:
        raise ImportFileError("tệp rỗng")
    if len(data) > MAX_IMPORT_BYTES:
        raise ImportFileError(
            f"tệp {len(data)} byte vượt giới hạn {MAX_IMPORT_BYTES} byte")
    try:
        if suffix in SHEET_SUFFIXES:
            return read_excel_robust(data, dtype=str, max_rows=MAX_IMPORT_ROWS + 1)
        return read_csv_robust(data, dtype=str, max_rows=MAX_IMPORT_ROWS + 1,
                               on_bad_lines="skip")
    except ImportFileError:
        raise
    except Exception as exc:  # noqa: BLE001 — any parser failure is one file error
        logger.warning("kb shorthand import: unreadable file %s: %s", filename, exc)
        raise ImportFileError(f"không đọc được tệp: {exc}") from exc


def _columns(frame: Any) -> dict[str, str]:
    """``{field: original header}`` for the columns we recognised.

    First match wins and a header is claimed once, so a sheet with both "Thuật ngữ"
    and "Term" does not bind the same field twice. A missing ``term`` column is a
    FILE error — without it there is nothing to import.
    """
    taken: set[str] = set()
    found: dict[str, str] = {}
    headers = [(str(c), _fold(c)) for c in list(frame.columns)]
    for field, aliases in COLUMN_ALIASES.items():
        for alias in aliases:
            match = next((raw for raw, folded in headers
                          if folded == alias and raw not in taken), None)
            if match is not None:
                found[field] = match
                taken.add(match)
                break
    if "term" not in found:
        raise ImportFileError(
            "thiếu cột thuật ngữ — cần một cột tên "
            f"{' / '.join(COLUMN_ALIASES['term'][:2])}")
    return found


def _cell(row: Any, columns: dict[str, str], field: str) -> str:
    """One trimmed cell as text ("nan"/None → "")."""
    header = columns.get(field)
    if not header:
        return ""
    value = row.get(header)
    if value is None:
        return ""
    text = " ".join(str(value).split())
    return "" if text.lower() in ("nan", "none", "<na>") else text


def _row_kind(raw: str) -> str:
    kind = KIND_ALIASES.get(_fold(raw))
    if kind is None:
        raise ValueError(
            f"cột loại không hợp lệ: {raw!r} (nhận 'viết tắt' hoặc 'đồng nghĩa')")
    return kind


def _check_scope(raw: str, tenant_id: str) -> None:
    folded = _fold(raw)
    if folded in SCOPE_TENANT_VALUES or folded == _fold(tenant_id):
        return
    if folded in SCOPE_SHARED_VALUES:
        raise ValueError(
            "phạm vi 'chung' không nhập được qua tệp — mục dùng chung do hệ thống "
            "seed; để trống để nhập cho đơn vị của bạn")
    raise ValueError(f"phạm vi không hợp lệ: {raw!r} (để trống = đơn vị của bạn)")


def build_plan(
    conn: Any, tenant_id: str, data: bytes, filename: str | None,
    *, conflict: str | None = None,
) -> dict[str, Any]:
    """Classify every line of the upload. PURE READ — nothing is written.

    Returns ``{filename, columns, summary, rows}`` where each row carries the
    spreadsheet line number (header = line 1), the parsed values, its ``action``
    and, when refused, a human ``error``. ``conflict`` is the policy the admin
    will apply with (R-24, B Q23 = (a)); the preview reports ``would_write`` /
    ``would_skip`` for that policy and flags each ``update`` row with ``would_skip``
    so "số dòng sẽ bỏ qua" is visible BEFORE anything is written. Default is
    :data:`~kb_shorthand_store.CONFLICT_KEEP`.
    """
    from services.runtime.ai import kb_shorthand_store as store

    policy = (conflict or store.CONFLICT_KEEP).strip()
    if policy not in store.CONFLICTS:
        raise ValueError(f"conflict phải thuộc {store.CONFLICTS}, nhận {policy!r}")
    name = safe_name(filename)
    frame = _frame(data, name)
    columns = _columns(frame)
    records = frame.to_dict(orient="records")
    if len(records) > MAX_IMPORT_ROWS:
        raise ImportFileError(
            f"tệp có {len(records)} dòng, vượt giới hạn {MAX_IMPORT_ROWS} dòng")

    parsed: list[dict[str, Any]] = []
    seen: dict[str, int] = {}
    for offset, record in enumerate(records):
        line = offset + 2  # +1 for the header row, +1 because humans count from 1
        term = _cell(record, columns, "term").lower()
        entry: dict[str, Any] = {
            "line": line, "term": term,
            "expansion": _cell(record, columns, "expansion"),
            "kind": store.DEFAULT_KIND, "note": _cell(record, columns, "note"),
            "action": ACTION_ERROR, "error": None,
        }
        try:
            if not term and not entry["expansion"]:
                continue  # a blank filler line, not an error
            if not term:
                raise ValueError("thiếu thuật ngữ")
            if not entry["expansion"]:
                raise ValueError("thiếu nghĩa đầy đủ")
            if columns.get("kind"):
                entry["kind"] = _row_kind(_cell(record, columns, "kind"))
            _check_scope(_cell(record, columns, "scope"), tenant_id)
            if term in seen:
                raise ValueError(f"trùng thuật ngữ với dòng {seen[term]}")
            seen[term] = line
        except ValueError as exc:
            entry["error"] = str(exc)
            parsed.append(entry)
            continue
        parsed.append(entry)

    existing = store.terms_for(conn, tenant_id, [e["term"] for e in parsed])
    for entry in parsed:
        if entry["error"]:
            continue
        current = existing.get(entry["term"])
        if current is None:
            entry["action"] = ACTION_NEW
        elif (str(current["expansion"]) == entry["expansion"]
              and str(current["kind"]) == entry["kind"]
              and str(current["status"]) == "active"):
            entry["action"] = ACTION_DUPLICATE
        else:
            entry["action"] = ACTION_UPDATE
            entry["current_expansion"] = str(current["expansion"] or "")
    summary = {action: sum(1 for e in parsed if e["action"] == action)
               for action in ACTIONS}
    summary["total"] = len(parsed)
    # R-24 (B Q23): tell the admin — BEFORE they apply — what the chosen conflict
    # policy will do. Under ``keep`` an ``update`` line is kept (not written), so it
    # is counted in ``would_skip``; under ``upsert`` it is overwritten.
    keeps_updates = policy == store.CONFLICT_KEEP
    for entry in parsed:
        if entry["action"] == ACTION_UPDATE:
            entry["would_skip"] = keeps_updates
    summary["conflict"] = policy
    summary["would_write"] = summary[ACTION_NEW] + (
        0 if keeps_updates else summary[ACTION_UPDATE])
    # Lines that will NOT change a row under this policy: always the duplicates,
    # plus the updates when the policy keeps them.
    summary["would_skip"] = summary[ACTION_DUPLICATE] + (
        summary[ACTION_UPDATE] if keeps_updates else 0)
    return {"filename": name, "columns": columns, "summary": summary, "rows": parsed}


def apply_plan(
    conn: Any, tenant_id: str, plan: dict[str, Any], *, created_by: str = "",
    conflict: str | None = None,
) -> dict[str, Any]:
    """Write the ``new`` + ``update`` rows of ``plan`` in ONE transaction.

    ``conflict`` is the import's policy on lines that would OVERWRITE a wording the
    tenant is already using (``update`` lines) — R-24, B Q23 = (a):

    * ``None`` / :data:`~kb_shorthand_store.CONFLICT_KEEP` (the DEFAULT) keeps the
      existing wording. ``new`` lines still land; ``update`` lines are REPORTED as
      skipped and nothing live changes — the safe default so a re-run or an
      overlapping file never silently rewrites a live expansion;
    * :data:`~kb_shorthand_store.CONFLICT_UPSERT` is the deliberate overwrite: the
      file wins and its wording replaces what is there.

    Either way, error lines are skipped (already reported per line) and ``duplicate``
    lines are left alone, so re-importing the same file writes NOTHING new — R-18's
    idempotence. Returns the plan with an ``applied`` block:
    ``{written, skipped, overwritten, errors, conflict}`` — ``skipped`` counts every
    ``update``/``duplicate`` line that did NOT change a row (so under ``keep`` it
    includes the kept overwrites), ``overwritten`` counts the ``update`` rows this
    import actually changed.
    """
    from services.runtime.ai import kb_shorthand_store as store

    policy = (conflict or store.CONFLICT_KEEP).strip()
    if policy not in store.CONFLICTS:
        raise ValueError(f"conflict phải thuộc {store.CONFLICTS}, nhận {policy!r}")

    writable = [r for r in plan["rows"] if r["action"] in WRITABLE_ACTIONS]
    landed = store.write_rows(
        conn, tenant_id,
        [{"term": r["term"], "expansion": r["expansion"], "kind": r["kind"],
          "note": r["note"]} for r in writable],
        status="active", source="admin", created_by=created_by,
        conflict=policy)
    # ``write_rows`` returns only the rows that LANDED. Under ``keep`` an ``update``
    # term already exists ⇒ ``DO NOTHING`` ⇒ it is absent from ``landed``; under
    # ``upsert`` every writable row is present. The landed terms are the source of
    # truth for what changed — never the action counts, which only say what WOULD
    # happen.
    landed_terms = {str(r["term"]) for r in landed}
    updates = plan["summary"][ACTION_UPDATE]
    overwritten = sum(1 for r in writable
                      if r["action"] == ACTION_UPDATE and r["term"] in landed_terms)
    applied = {
        "written": len(landed),
        "overwritten": overwritten,
        # duplicates (never written) + the update lines the policy chose to keep.
        "skipped": plan["summary"][ACTION_DUPLICATE] + (updates - overwritten),
        "errors": plan["summary"][ACTION_ERROR],
        "conflict": policy,
    }
    logger.info("kb shorthand import tenant=%s file=%s policy=%s written=%d "
                "overwritten=%d skipped=%d errors=%d actor=%s", tenant_id,
                plan["filename"], policy, applied["written"], applied["overwritten"],
                applied["skipped"], applied["errors"], created_by)
    return {**plan, "applied": applied}


__all__ = [
    "ACTIONS", "ACTION_DUPLICATE", "ACTION_ERROR", "ACTION_NEW", "ACTION_UPDATE",
    "ALLOWED_SUFFIXES", "COLUMN_ALIASES", "CSV_SUFFIXES", "ImportFileError",
    "KIND_ALIASES", "MAX_IMPORT_BYTES", "MAX_IMPORT_ROWS", "SCOPE_SHARED_VALUES",
    "SCOPE_TENANT_VALUES", "SHEET_SUFFIXES", "WRITABLE_ACTIONS", "apply_plan",
    "build_plan", "safe_name",
]
