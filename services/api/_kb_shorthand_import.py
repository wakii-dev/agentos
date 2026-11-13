"""Bulk dictionary import from a CSV/XLSX file — preview, then apply (R-44, ADR-0098 §6).

**Format v2 (one entry per line):** ``từ | nghĩa`` is an abbreviation, ``từ ; từ ; từ``
is a synonym set (2–10 terms). A sheet still headed with the pre-v2 columns ("Thuật
ngữ", "Nghĩa đầy đủ", "Loại") is read too: an abbreviation row is ``term | expansion``,
a synonym row the 2-term set ``term ; expansion``.

**Modes.** ``keep`` (the DEFAULT) skips a line that collides with a live meaning / set;
``overwrite`` changes an abbreviation's meaning and MERGES the line's new terms into the
ONE set it touches (still ≤ 10 terms; a line touching two sets is an error — this is the
only merge path there is, and a human chose it). Overwrites take effect at once (a live
row stays live); a NEW line lands in Đề xuất. A line touching a shared entry is always
``skip`` / ``shared_entry``.

**Preview** (:func:`build_plan`) is a pure read: every line comes back with its line
number, one of ``new`` / ``overwrite`` / ``skip`` / ``error`` and a ``reason``.
**Apply** (:func:`apply_plan`) writes the ``new`` + ``overwrite`` lines in ONE
transaction through the one store door (``kb_shorthand_store`` / ``kb_synonym_sets``),
each line audited; any refusal rolls the whole file back.

One reader: the bytes are parsed by ``services.runtime.csv_io`` only (rules §6.4).
"""
from __future__ import annotations

import logging
from pathlib import PurePosixPath
from typing import Any

logger = logging.getLogger("agentos.api._kb_shorthand_import")

CSV_SUFFIXES = (".csv", ".tsv", ".txt")
SHEET_SUFFIXES = (".xlsx", ".xlsm", ".xls")
ALLOWED_SUFFIXES = CSV_SUFFIXES + SHEET_SUFFIXES
#: A dictionary is a few hundred entries; anything larger is the wrong file.
MAX_IMPORT_BYTES = 2 * 1024 * 1024
MAX_IMPORT_ROWS = 2000

ABBR_SEP, SET_SEP = "|", ";"

#: Pre-v2 header aliases (folded: lower-case, no diacritics).
COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "term": ("thuat ngu", "tu viet tat", "viet tat", "term"),
    "expansion": ("nghia day du", "nghia", "dien giai", "cum tu day du", "expansion"),
    "kind": ("loai", "kieu", "kind"),
}
KIND_ALIASES: dict[str, str] = {
    "viet tat": "abbreviation", "tu viet tat": "abbreviation", "abbreviation": "abbreviation",
    "abbr": "abbreviation", "dong nghia": "synonym", "tu dong nghia": "synonym",
    "synonym": "synonym",
}

MODE_KEEP, MODE_OVERWRITE = "keep", "overwrite"
MODES = (MODE_KEEP, MODE_OVERWRITE)

ACTION_NEW, ACTION_OVERWRITE, ACTION_SKIP, ACTION_ERROR = "new", "overwrite", "skip", "error"
ACTIONS = (ACTION_NEW, ACTION_OVERWRITE, ACTION_SKIP, ACTION_ERROR)
WRITABLE_ACTIONS = (ACTION_NEW, ACTION_OVERWRITE)
#: ``reason`` of a skip line.
SKIP_SHARED, SKIP_SAME, SKIP_KEPT = "shared_entry", "same_meaning", "kept_existing"


class ImportFileError(ValueError):
    """The FILE is unusable (type, size, unreadable) — one 422, not a per-line list."""


def _fold(text: Any) -> str:
    from services.runtime.knowledge.lexical_leg import _ascii_fold

    return " ".join(_ascii_fold(str(text if text is not None else "")).split())


def safe_name(raw: str | None) -> str:
    """The uploaded file's BASENAME, traversal-free (§6.5) — it is echoed and logged."""
    name = PurePosixPath(str(raw or "").replace("\\", "/")).name.strip()
    if not name or name.startswith(".") or any(c < " " for c in name):
        raise ImportFileError(f"tên tệp không hợp lệ: {str(raw or '')!r}")
    return name


def _text(value: Any) -> str:
    text = " ".join(str(value if value is not None else "").split())
    return "" if text.lower() in ("nan", "none", "<na>") else text


def _read(data: bytes, suffix: str, **kwargs: Any):
    """``csv_io`` — the ONLY reader. Any parser failure is one file error."""
    from services.runtime.csv_io import read_csv_robust, read_excel_robust

    try:
        if suffix in SHEET_SUFFIXES:
            return read_excel_robust(data, dtype=str, max_rows=MAX_IMPORT_ROWS + 1, **kwargs)
        return read_csv_robust(data, dtype=str, max_rows=MAX_IMPORT_ROWS + 1,
                               on_bad_lines="skip", **kwargs)
    except Exception as exc:  # noqa: BLE001 — any parser failure is one file error
        logger.warning("kb shorthand import: unreadable file (%s): %s", suffix, exc)
        raise ImportFileError(f"không đọc được tệp: {exc}") from exc


def _columns(frame: Any) -> dict[str, str]:
    """``{field: header}`` of a pre-v2 sheet (``{}`` when it has no term column)."""
    found: dict[str, str] = {}
    headers = [(str(c), _fold(c)) for c in list(frame.columns)]
    for field, aliases in COLUMN_ALIASES.items():
        match = next((raw for alias in aliases for raw, folded in headers
                      if folded == alias and raw not in found.values()), None)
        if match is not None:
            found[field] = match
    return found if "term" in found else {}


def _lines(data: bytes, filename: str) -> list[tuple[int, str]]:
    """``[(line number as the admin sees it, v2 line text)]``."""
    suffix = f".{filename.rsplit('.', 1)[-1].lower()}" if "." in filename else ""
    if suffix not in ALLOWED_SUFFIXES:
        raise ImportFileError(
            f"định dạng không được hỗ trợ (chỉ nhận {', '.join(ALLOWED_SUFFIXES)})")
    if not data:
        raise ImportFileError("tệp rỗng")
    if len(data) > MAX_IMPORT_BYTES:
        raise ImportFileError(f"tệp {len(data)} byte vượt giới hạn {MAX_IMPORT_BYTES} byte")
    frame = _read(data, suffix)
    columns = _columns(frame)
    out: list[tuple[int, str]] = []
    if columns:    # pre-v2 columns: header = line 1
        for offset, rec in enumerate(frame.to_dict(orient="records")):
            term, meaning = _text(rec.get(columns["term"])), _text(
                rec.get(columns.get("expansion", ""), ""))
            raw_kind = _text(rec.get(columns.get("kind", ""), ""))
            kind = KIND_ALIASES.get(_fold(raw_kind), "abbreviation" if not raw_kind else "?")
            if not term and not meaning:
                continue
            sep = f" {SET_SEP} " if kind == "synonym" else f" {ABBR_SEP} "
            out.append((offset + 2, f"{term}{sep}{meaning}" if kind != "?"
                        else f"?{raw_kind}"))
    elif suffix in SHEET_SUFFIXES:
        grid = _read(data, suffix, header=None)
        for offset, rec in enumerate(grid.itertuples(index=False)):
            cells = [_text(c) for c in rec if _text(c)]
            if cells:
                out.append((offset + 1, cells[0] if len(cells) == 1 else "\t".join(cells)))
    else:          # v2 lines in a text file: one column, the first line read as header
        frame = _read(data, suffix, sep="\t")
        head = _text(frame.columns[0]) if len(frame.columns) else ""
        if ABBR_SEP in head or SET_SEP in head:
            out.append((1, head))
        for offset, rec in enumerate(frame.itertuples(index=False)):
            text = _text(rec[0]) if len(rec) else ""
            if text:
                out.append((offset + 2, text))
    if len(out) > MAX_IMPORT_ROWS:
        raise ImportFileError(f"tệp có {len(out)} dòng, vượt giới hạn {MAX_IMPORT_ROWS} dòng")
    return out


def parse_line(text: str) -> dict[str, Any]:
    """One v2 line → ``{kind, terms, expansion}``; a malformed line raises ``ValueError``."""
    from services.runtime.ai.kb_shorthand_store import MAX_EXPANSION_CHARS, norm_term
    from services.runtime.ai.kb_synonym_sets import SET_MAX, SET_MIN

    if text.startswith("?"):
        raise ValueError(f"cột loại không hợp lệ: {text[1:]!r} ('viết tắt' / 'đồng nghĩa')")
    if "\t" in text:
        raise ValueError("mỗi dòng một ô: 'từ | nghĩa' hoặc 'từ ; từ ; từ'")
    if ABBR_SEP in text and SET_SEP in text:
        raise ValueError("một dòng chỉ dùng '|' (viết tắt) hoặc ';' (bộ đồng nghĩa)")
    if ABBR_SEP in text:
        parts = [p.strip() for p in text.split(ABBR_SEP)]
        if len(parts) != 2 or not all(parts):
            raise ValueError("viết tắt phải là 'từ | nghĩa' (đủ hai vế)")
        term, meaning = norm_term(parts[0]), " ".join(parts[1].split())
        if len(meaning) > MAX_EXPANSION_CHARS:
            raise ValueError("nghĩa quá dài")
        return {"kind": "abbreviation", "terms": [term], "expansion": meaning}
    if SET_SEP in text:
        terms = [norm_term(p) for p in text.split(SET_SEP) if p.strip()]
        if len(set(terms)) != len(terms):
            raise ValueError("bộ có từ lặp lại")
        if not SET_MIN <= len(terms) <= SET_MAX:
            raise ValueError(f"bộ đồng nghĩa cần {SET_MIN}–{SET_MAX} từ (có {len(terms)})")
        return {"kind": "synonym", "terms": terms, "expansion": ""}
    raise ValueError("không đúng định dạng: 'từ | nghĩa' hoặc 'từ ; từ ; từ'")


def _classify(cur: Any, tenant_id: str, entry: dict[str, Any], held: dict[str, Any],
              mode: str) -> None:
    """Fill ``action`` / ``reason`` (+ ``current_expansion`` / ``group_id``) of one entry."""
    from services.runtime.ai import kb_shorthand_store as store
    from services.runtime.ai import kb_synonym_sets as sets

    terms = entry["terms"]
    if any(held[t].shared for t in terms):
        entry.update(action=ACTION_SKIP, reason=SKIP_SHARED)
        return
    if entry["kind"] == "abbreviation":
        h, row = held[terms[0]], held[terms[0]].row
        if row is None or row["status"] == store.STATUS_REJECTED:
            store.refuse_held(h)   # an edge of a set still holds it
            entry.update(action=ACTION_NEW, reason="reuse" if row else None)
        elif row["kind"] != store.KIND_ABBREVIATION:
            store.refuse_held(h)
        elif " ".join(str(row["expansion"]).split()) == entry["expansion"]:
            entry.update(action=ACTION_SKIP, reason=SKIP_SAME)
        else:
            entry.update(action=ACTION_OVERWRITE if mode == MODE_OVERWRITE else ACTION_SKIP,
                         reason=None if mode == MODE_OVERWRITE else SKIP_KEPT,
                         current_expansion=str(row["expansion"] or ""))
        return
    groups: set[int] = set()
    for t in terms:
        row = held[t].row
        if row is not None and row["status"] != store.STATUS_REJECTED:
            if row["kind"] != store.KIND_SYNONYM:
                store.refuse_held(held[t])
            groups.add(int(row["group_id"] or row["id"]))
        elif row is None and held[t].edge_group is not None:
            groups.add(held[t].edge_group)
    if not groups:
        entry.update(action=ACTION_NEW, reason=None)
        return
    if len(groups) > 1:
        raise store.DictionaryRuleError(store.CODE_TERM_TAKEN, "dòng nối hai bộ đồng nghĩa "
                                        "đang có — sửa từng bộ", group_ids=sorted(groups))
    gid = groups.pop()
    view = sets.shape(sets.members(cur, tenant_id, gid))
    missing = [t for t in terms if t not in view["terms"]]
    entry.update(group_id=view["group_id"], current_terms=view["terms"],
                 set_status=view["status"])
    if not missing:
        entry.update(action=ACTION_SKIP, reason=SKIP_SAME)
    elif mode != MODE_OVERWRITE:
        entry.update(action=ACTION_SKIP, reason=SKIP_KEPT)
    elif len(view["terms"]) + len(missing) > sets.SET_MAX:
        raise store.DictionaryRuleError(store.CODE_SET_SIZE, f"gộp vào bộ sẽ vượt "
                                        f"{sets.SET_MAX} từ", group_id=view["group_id"])
    else:
        entry.update(action=ACTION_OVERWRITE, reason=None, merge_terms=missing)


def build_plan(conn: Any, tenant_id: str, data: bytes, filename: str | None, *,
               mode: str | None = None) -> dict[str, Any]:
    """Classify every line. PURE READ. ``{filename, mode, summary, rows}``."""
    from services.runtime.ai import kb_shorthand_store as store

    policy = (mode or MODE_KEEP).strip()
    if policy not in MODES:
        raise ValueError(f"mode phải thuộc {MODES}, nhận {policy!r}")
    name = safe_name(filename)
    entries: list[dict[str, Any]] = []
    for line, text in _lines(data, name):
        entry: dict[str, Any] = {"line": line, "text": text, "kind": None, "terms": [],
                                 "expansion": "", "action": ACTION_ERROR, "reason": None}
        try:
            entry.update(parse_line(text))
        except ValueError as exc:
            entry["reason"] = str(exc)
        entries.append(entry)
    with conn.cursor() as cur:
        held = store.holders(cur, tenant_id, [t for e in entries for t in e["terms"]])
        claimed: dict[str, int] = {}
        for entry in entries:
            if entry["reason"] is not None:
                continue
            clash = next((t for t in entry["terms"] if t in claimed), None)
            if clash is not None:
                entry["reason"] = f"“{clash}” trùng với dòng {claimed[clash]}"
                continue
            try:
                _classify(cur, tenant_id, entry, held, policy)
            except store.DictionaryRuleError as exc:
                entry.update(action=ACTION_ERROR, reason=str(exc), code=exc.code)
                continue
            claimed.update({t: entry["line"] for t in entry["terms"]})
    conn.rollback()   # nothing to keep: a preview never writes
    summary = {a: sum(1 for e in entries if e["action"] == a) for a in ACTIONS}
    summary.update(total=len(entries), mode=policy,
                   would_write=summary[ACTION_NEW] + summary[ACTION_OVERWRITE])
    return {"filename": name, "mode": policy, "summary": summary, "rows": entries}


def apply_plan(conn: Any, tenant_id: str, plan: dict[str, Any], *,
               created_by: str = "") -> dict[str, Any]:
    """Write the ``new`` + ``overwrite`` lines in ONE transaction (each audited). A rule
    refusal raised here (a race since the preview) rolls back the whole file."""
    from services.runtime.ai import kb_shorthand_store as store
    from services.runtime.ai import kb_synonym_sets as sets

    written = 0
    with conn.cursor() as cur:
        for e in (r for r in plan["rows"] if r["action"] in WRITABLE_ACTIONS):
            try:
                if e["kind"] == "abbreviation":
                    store.put_abbreviation(
                        cur, tenant_id, term=e["terms"][0], expansion=e["expansion"],
                        status=store.STATUS_PROPOSED, actor=created_by, note=f"nhập tệp "
                        f"{plan['filename']} dòng {e['line']}",
                        overwrite=e["action"] == ACTION_OVERWRITE)
                elif e["action"] == ACTION_NEW:
                    sets.write_set(cur, tenant_id, e["terms"], group_id=None,
                                   status_of=lambda _t, _r: store.STATUS_PROPOSED,
                                   actor=created_by, action="import")
                else:
                    sets.write_set(cur, tenant_id, [*e["current_terms"], *e["merge_terms"]],
                                   group_id=e["group_id"], actor=created_by,
                                   action="import_merge",
                                   status_of=lambda _t, r, st=e["set_status"]:
                                   str(r["status"]) if r else st)
            except store.DictionaryRuleError as exc:
                exc.extra["line"] = e["line"]
                raise
            written += 1
    conn.commit()
    store.invalidate()
    applied = {"written": written, "mode": plan["mode"],
               "skipped": plan["summary"][ACTION_SKIP],
               "errors": plan["summary"][ACTION_ERROR]}
    logger.info("kb shorthand import tenant=%s file=%s mode=%s written=%d skipped=%d "
                "errors=%d actor=%s", tenant_id, plan["filename"], plan["mode"], written,
                applied["skipped"], applied["errors"], created_by)
    return {**plan, "applied": applied}


__all__ = [
    "ACTIONS", "ACTION_ERROR", "ACTION_NEW", "ACTION_OVERWRITE", "ACTION_SKIP",
    "ALLOWED_SUFFIXES", "COLUMN_ALIASES", "CSV_SUFFIXES", "ImportFileError", "KIND_ALIASES",
    "MAX_IMPORT_BYTES", "MAX_IMPORT_ROWS", "MODES", "MODE_KEEP", "MODE_OVERWRITE",
    "SHEET_SUFFIXES", "SKIP_KEPT", "SKIP_SAME", "SKIP_SHARED", "WRITABLE_ACTIONS",
    "apply_plan", "build_plan", "parse_line", "safe_name",
]
