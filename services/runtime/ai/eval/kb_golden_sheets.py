"""Q&A workbook reader for the KB golden set (R-33, T-26).

Split out of :mod:`.kb_golden_build` so the builder keeps one job (turning Q&A
rows into conversations) and this module keeps the other (getting Q&A rows out
of a spreadsheet) — and so both stay inside the 500-LOC guardrail.

**Discovery is generic, not per-workbook.** A sheet qualifies when its header row
has a question column and at least one answer column, matched
diacritic-insensitively (``cau hoi`` / ``tra loi``). Category, and *which* answer
column is current when a sheet keeps several dated revisions, are derived from
the header text itself. A new Q&A workbook therefore needs no code change and
nothing here is keyed to one file name (architecture-conformance §2: no per-case
hardcode).
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

from . import kb_golden_text as gt


@dataclass(frozen=True)
class QaItem:
    """One sheet row: a question with its current reference answer."""

    tenant: str
    category: str
    question: str
    answer: str
    sheet: str
    row: int


_HEADER_QUESTION = ("cau hoi", "question")
_HEADER_ANSWER = ("tra loi", "answer", "confirm", "update")
_HEADER_CATEGORY = ("phan loai", "team", "nhom", "loai", "category")
_HEADER_NOTE = ("ghi chu", "note")
_DATE_IN_HEADER = re.compile(r"(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})")




def _norm_header(value: Any) -> str:
    return re.sub(r"\s+", " ", gt.strip_diacritics(str(value or "")).strip().lower())


def _header_date(header: str) -> tuple[int, int, int]:
    """Date in a dated answer header (``TRẢ LỜI (cập nhật 30/09/2026)``)."""
    match = _DATE_IN_HEADER.search(header)
    if not match:
        return (0, 0, 0)
    day, month, year = (int(g) for g in match.groups())
    return (year + 2000 if year < 100 else year, month, day)


def _classify_columns(header_row: Iterable[Any]) -> dict[str, Any] | None:
    """Map a header row to column roles, or ``None`` when it is not a Q&A sheet."""
    headers = [_norm_header(c) for c in header_row]
    question = next((i for i, h in enumerate(headers)
                     if any(k in h for k in _HEADER_QUESTION)), None)
    answers = [i for i, h in enumerate(headers)
               if i != question and any(k in h for k in _HEADER_ANSWER)
               and not any(k in h for k in _HEADER_NOTE)]
    if question is None or not answers:
        return None
    category = next((i for i, h in enumerate(headers)
                     if i != question and i not in answers
                     and any(h == k or h.startswith(k) for k in _HEADER_CATEGORY)), None)
    # Several dated revisions of the same answer ⇒ the latest dated header wins;
    # undated headers sort first, ties break rightmost (sheets append to the right).
    answers.sort(key=lambda i: (_header_date(headers[i]), i))
    return {"question": question, "answers": answers, "category": category,
            "headers": headers}


def _cell(value: Any) -> str:
    text = unicodedata.normalize("NFC", str(value)) if value is not None else ""
    return re.sub(r"[ \t]+", " ", text).strip()


def load_sheet(path: Path, tenant: str, *, min_rows: int = 20) -> list[QaItem]:
    """Every Q&A row of every qualifying sheet in one workbook."""
    import openpyxl

    items: list[QaItem] = []
    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        for sheet in workbook.worksheets:
            rows = sheet.iter_rows(values_only=True)
            header = next(rows, None)
            if header is None:
                continue
            cols = _classify_columns(header)
            if cols is None:
                continue
            found: list[QaItem] = []
            for index, row in enumerate(rows, start=2):
                question = _cell(row[cols["question"]]) if cols["question"] < len(row) else ""
                answer = next(
                    (_cell(row[i]) for i in reversed(cols["answers"])
                     if i < len(row) and _cell(row[i])), "")
                if len(question) < 8 or len(answer) < 8:
                    continue
                category = (_cell(row[cols["category"]])
                            if cols["category"] is not None and cols["category"] < len(row)
                            else "")
                found.append(QaItem(tenant=tenant, category=category or "Chung",
                                    question=question, answer=answer,
                                    sheet=sheet.title, row=index))
            if len(found) >= min_rows:
                items.extend(found)
    finally:
        workbook.close()
    return items


def dedupe(items: list[QaItem]) -> list[QaItem]:
    """Drop rows repeating a (tenant, question) already seen — sheets overlap."""
    seen: set[tuple[str, str]] = set()
    kept: list[QaItem] = []
    for item in items:
        key = (item.tenant, gt.strip_diacritics(item.question).lower())
        if key in seen:
            continue
        seen.add(key)
        kept.append(item)
    return kept


def load_corpus(path: Path) -> list[QaItem]:
    """Every Q&A row of an already-built ``conversations.jsonl`` (R-34).

    The second way into the same :class:`QaItem` list, so this module stays the
    one place that produces Q&A rows. A rebuild needs the exact row set the
    corpus was built from; the source workbooks are company files kept outside
    the repo, so ``--source`` is not reproducible for anyone else — but every
    ``direct`` conversation already carries the whole row verbatim (question,
    reference answer, tenant, category, ``source={sheet,row}``), field for field.
    Reading them back makes the rebuild deterministic from a file the next person
    actually has, and makes any diff against the frozen ``baseline_v1``
    attributable to the generator alone (ADR-0075 §3).

    Fail-loud: a ``direct`` record missing its provenance or reference answer
    raises. Dropping rows silently would shrink the corpus and quietly make the
    eval easier — the exact failure mode R-34 exists to close.
    """
    rows: list[QaItem] = []
    with path.open(encoding="utf-8") as fh:
        for number, line in enumerate(fh, start=1):
            if not line.strip():
                continue
            conv = json.loads(line)
            if conv.get("kind") != "direct":
                continue
            turn = (conv.get("turns") or [{}])[0]
            source = conv.get("source") or {}
            answer = str((turn.get("expect") or {}).get("reference_answer") or "")
            if not (turn.get("user") and answer and source.get("sheet")):
                raise ValueError(
                    f"{path}:{number}: direct conversation {conv.get('id')!r} has "
                    "no question / reference_answer / source — cannot rebuild")
            rows.append(QaItem(
                tenant=str(conv["tenant"]),
                category=str(conv.get("category") or "Chung"),
                question=str(turn["user"]), answer=answer,
                sheet=str(source["sheet"]), row=int(source["row"])))
    if not rows:
        raise ValueError(f"{path}: no direct conversations to rebuild from")
    return rows


__all__ = ["QaItem", "dedupe", "load_corpus", "load_sheet"]
