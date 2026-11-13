"""Sheet → page-reader match → Process IR (spec cowork-sheet-row-enrich R-1/R-2, H3/H5/H7).

Harness mapping (rules §0): **Context** — every fact of the plan is read from DATA, never
from the model: the sheet profile (H5: header, link columns + hosts, column kinds), the
page-reader profile whose hosts own the link column's majority host (H3), and the profile
fields whose label / aliases name an existing header (case-, spacing- and
diacritics-insensitive, ``text_utils.alnum_key_vi``). Nothing here names a site.

:func:`match_sheet` picks the plan's facts (``None`` = this capability does not apply);
:func:`plan_ir` writes them as a Process IR the GENERIC compiler turns into the workflow
(``process_ir.compose.compose_from_ir``): an ``upload`` Source (the attached file), a
``device_recording`` Source read with the profile and mapped over the run file's link
column (``map_over.from_input`` + ``column``, ``on_item_error = collect``), and an xlsx
Output written back INTO the file copy row by row (``template.mode = update_by_key``).
Pure, deterministic, no I/O.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePath
from typing import Any, Mapping, Sequence

from ..text_utils import alnum_key_vi

#: The note column written per row (created at the end when the sheet has none, H7).
NOTE_HEADER = "Ghi chú cập nhật"
#: Folded words that mark a date column as the "last updated" stamp of a row.
_STAMP_WORDS = ("capnhat", "update")
#: IR element ids (stable — the graph node / step keys derive from the names below).
SHEET_SOURCE, PAGES_SOURCE, COPY_OUTPUT, URL_PARAM_ID = (
    "src_sheet", "src_pages", "out_copy", "prm_url")
#: Names the compiler slugs into the skill ids (``trang_cua_tung_link`` = the device step key).
PAGES_NAME = "Trang của từng link"
COPY_NAME = "Bản sao cập nhật"
#: A reader field's ``kind`` for text (H11 §1); its ``template.set`` item carries it (§5).
TEXT_KIND = "text"


@dataclass(frozen=True)
class SheetMatch:
    """The data facts a plan is built from."""

    profile_id: str
    origin: str
    link_column: str
    hosts: tuple[tuple[str, int], ...]
    targets: tuple[dict[str, str], ...]
    stamp_header: str | None
    note_header: str


def majority_host(link_column: Mapping[str, Any]) -> str | None:
    """The host most links of the column point at (ties: alphabetical)."""
    hosts = link_column.get("hosts") or {}
    ranked = sorted(hosts.items(), key=lambda kv: (-int(kv[1]), str(kv[0])))
    return str(ranked[0][0]) if ranked else None


def _link_column(profile: Mapping[str, Any]) -> dict[str, Any] | None:
    columns = [c for c in profile.get("link_columns") or [] if int(c.get("valid") or 0) > 0]
    return max(columns, key=lambda c: int(c["valid"])) if columns else None


def match_targets(fields: Sequence[Mapping[str, Any]], headers: Sequence[str],
                  exclude: Sequence[str] = ()) -> list[dict[str, str]]:
    """``[{field, header, label, kind?}]`` — each reader field whose label or an alias names
    ONE header (folded); a header is claimed once, fields keep the profile order. ``kind`` is
    set only for a text field (H11 §5; a field without ``kind`` is a number)."""
    claimed = set(exclude)
    out: list[dict[str, str]] = []
    for field in fields:
        names = {alnum_key_vi(str(a)) for a in [field.get("label"), *field.get("aliases", [])]
                 if a} - {""}
        hits = [h for h in headers if h not in claimed and alnum_key_vi(h) in names]
        if len(hits) == 1:
            claimed.add(hits[0])
            target = {"field": str(field["name"]), "header": hits[0],
                      "label": str(field.get("label") or field["name"])}
            if field.get("kind") == TEXT_KIND:
                target["kind"] = TEXT_KIND
            out.append(target)
    return out


def stamp_header(columns: Sequence[Mapping[str, Any]]) -> str | None:
    """The row's "updated at" column: the ONE date column, else the one date column whose
    name says it is an update time; ``None`` when that is not unambiguous."""
    dates = [str(c["name"]) for c in columns if c.get("kind") == "date"]
    if len(dates) == 1:
        return dates[0]
    named = [d for d in dates if any(w in alnum_key_vi(d) for w in _STAMP_WORDS)]
    return named[0] if len(named) == 1 else None


def note_header(headers: Sequence[str]) -> str:
    """The existing note column (folded name match), else :data:`NOTE_HEADER` (created)."""
    wanted = alnum_key_vi(NOTE_HEADER)
    return next((h for h in headers if alnum_key_vi(h) == wanted), NOTE_HEADER)


def match_sheet(profile: Mapping[str, Any], *, reader_for: Any, load_reader: Any
                ) -> tuple[SheetMatch, dict[str, Any]] | None:
    """The plan facts of a profiled sheet, with the matched reader profile; ``None`` when
    the sheet has no link column, no reader owns its majority host, or none of the reader's
    fields is a column of the sheet. ``reader_for(url) -> profile id | None`` and
    ``load_reader(id) -> dict`` are the page-reader registry (H3)."""
    from ..devices.site_grants import normalise_origin

    link = _link_column(profile)
    host = majority_host(link) if link else None
    profile_id = reader_for(f"https://{host}/") if host else None
    if not profile_id:
        return None
    reader = load_reader(profile_id)
    headers = [str(c["name"]) for c in profile.get("columns") or []]
    targets = match_targets(reader.get("fields") or [], headers, exclude=[link["name"]])
    if not targets:
        return None
    hosts = tuple(sorted(((str(h), int(n)) for h, n in (link.get("hosts") or {}).items()),
                         key=lambda kv: (-kv[1], kv[0])))
    return SheetMatch(
        profile_id=profile_id, origin=normalise_origin(f"https://{host}"),
        link_column=str(link["name"]), hosts=hosts, targets=tuple(targets),
        stamp_header=stamp_header(profile.get("columns") or []),
        note_header=note_header(headers)), reader


def _evidence(text: str | None, filename: str) -> list[dict[str, Any]]:
    quote = (text or "").strip()[:200] or filename
    return [{"turn": 0, "quote": quote}]


def _set_item(target: Mapping[str, str]) -> dict[str, str]:
    """One ``template.set`` item; only a text field adds ``kind`` (number items unchanged)."""
    field = target["field"]
    item = {"header": target["header"], "from": field, "approx_from": f"{field}__approx",
            "reason_from": f"{field}__reason", "label": target["label"]}
    if target.get("kind") == TEXT_KIND:
        item["kind"] = TEXT_KIND
    return item


def plan_ir(match: SheetMatch, *, filename: str, sheet: str | None, columns: Sequence[str],
            text: str | None) -> dict[str, Any]:
    """The Process IR of "read each row's page, write the numbers into a copy"."""
    ev = _evidence(text, filename)
    template: dict[str, Any] = {
        "source": SHEET_SOURCE, "mode": "update_by_key",
        "key": {"header": None, "from": "__row_key", "kind": "sheet_row"},
        "set": [_set_item(t) for t in match.targets],
        "note": {"header": match.note_header, "create": True}}
    if sheet:
        template["sheet"] = sheet
    if match.stamp_header:
        template["stamp"] = {"header": match.stamp_header}
    return {
        "ir_version": "2.1",
        "sources": [
            {"id": SHEET_SOURCE, "name": PurePath(filename).name, "acquire": "upload",
             "sample_file": PurePath(filename).name, "columns": list(columns),
             "evidence": ev},
            {"id": PAGES_SOURCE, "name": PAGES_NAME, "acquire": "device_recording",
             "page_reader": match.profile_id, "evidence": ev,
             "map_over": {"over_param": "url", "from_input": SHEET_SOURCE,
                          "column": match.link_column, "on_item_error": "collect"}}],
        "steps": [],
        "outputs": [{"id": COPY_OUTPUT, "name": COPY_NAME, "format": "xlsx",
                     "input": PAGES_SOURCE, "template": template, "evidence": ev}],
        "params": [{"id": URL_PARAM_ID, "evidence": ev, "param": {
            "key": "url", "label": match.link_column, "type": "text", "format": None,
            "enum_values": None, "required": True, "mode": "iterate", "default": None,
            "min": None, "max": None}}],
        "notifications": [], "approvals": [], "questions": []}


__all__ = ["COPY_NAME", "NOTE_HEADER", "PAGES_NAME", "SheetMatch", "majority_host",
           "match_sheet", "match_targets", "note_header", "plan_ir", "stamp_header"]
