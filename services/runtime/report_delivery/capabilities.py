"""Single source of truth for report delivery capabilities and request validation."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import PurePath
from typing import Any, Iterable


@dataclass(frozen=True)
class Capability:
    format: str
    channels: frozenset[str]
    extension: str | None
    media_type: str
    label_vi: str
    label_en: str
    passthrough: bool = False
    extension_locked: bool = False
    aliases: frozenset[str] = frozenset()
    #: The rendered file is handed on to a later step of the run: it is stored under the
    #: run's tenant (what ``object_refs`` reads) and its ``minio://`` ref rides in the step
    #: output; a file that cannot be stored fails the step (nothing to hand on).
    hands_on_ref: bool = False


@dataclass(frozen=True)
class DeliveryRequest:
    channel: str
    format: str
    filename: str | None = None
    #: xlsx download written INTO a sheet of an input workbook copy (spec
    #: excel-multi-sheet-selection R-9): ``{input, sheet, sheet_pattern?}``. With
    #: ``mode = "update_by_key"`` (spec cowork-sheet-row-enrich H7) it also carries
    #: ``key, set, stamp?, note?`` and ``sheet`` may be omitted (first visible sheet).
    template: dict[str, Any] | None = None
    #: Heading lines of an image deliverable, printed above the table.
    title: str | None = None
    source_note: str | None = None
    show_source_line: bool = True
    #: One file per distinct value of this column (spec hr-16 G-2); ``filename`` then holds
    #: ``{column}`` placeholders filled per group (``operations/report.py``).
    split_by: str | None = None
    #: With ``split_by`` (png, #2297): at most this many files — more groups ⇒ no file and an
    #: ``over_cap`` flag in the artifact's ``split`` (never a silent cut); and the column of the
    #: ``header_table`` rows that holds the group value, so each file reads ITS header row.
    max_groups: int | None = None
    header_key: str | None = None
    #: png only (spec ams-inc-15-1-aegis R-11): label/value lines printed under the title,
    #: each ``{label, value}`` (literal) or ``{label, from}`` (a field of the op's header
    #: record); and the rows whose ``column`` reads ``equals`` drawn on ``fill``, bold.
    info: tuple[dict[str, str], ...] | None = None
    highlight: dict[str, Any] | None = None


_CAPABILITIES: tuple[Capability, ...] = (
    Capability("text", frozenset({"inline"}), None, "text/plain; charset=utf-8", "Văn bản", "Text"),
    Capability("pdf", frozenset({"download"}), ".pdf", "application/pdf", "PDF", "PDF"),
    Capability("md", frozenset({"inline", "download"}), ".md", "text/markdown; charset=utf-8", "Markdown", "Markdown"),
    Capability("txt", frozenset({"download"}), ".txt", "text/plain; charset=utf-8", "Văn bản (.txt)", "Text (.txt)"),
    Capability("xlsx", frozenset({"download"}), ".xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "Excel (.xlsx)", "Excel (.xlsx)", aliases=frozenset({"excel"})),
    Capability("docx", frozenset({"download"}), ".docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "Word (.docx)", "Word (.docx)", aliases=frozenset({"word"})),
    Capability("csv", frozenset({"download"}), ".csv", "text/csv; charset=utf-8", "CSV (.csv)", "CSV (.csv)"),
    Capability("png", frozenset({"download"}), ".png", "image/png", "Ảnh PNG (.png)", "PNG image (.png)", hands_on_ref=True),
    Capability("attachment", frozenset({"download"}), None, "application/octet-stream", "Tệp đính kèm", "Attachment", passthrough=True, extension_locked=True),
)
CAPABILITIES = {item.format: item for item in _CAPABILITIES}
OUTPUT_FORMATS = ("xlsx", "csv", "pdf", "docx", "md", "txt")
_FORMAT_ALIASES = {
    "excel": "xlsx", "xls": "xlsx", "spreadsheet": "xlsx", "word": "docx",
    "doc": "docx", "markdown": "md", "plain text": "txt", "text": "txt",
}


def supported_formats() -> tuple[str, ...]:
    return tuple(CAPABILITIES)


def default_format_for_channel(channel: str | None) -> str:
    """The DEFAULT deliverable format when only the channel was stated.

    ``xlsx`` stays the default for a download (or no channel at all). An ``inline``
    deliverable cannot be xlsx — defaulting it so produced an op the normalizer below
    rejects at run time ("format 'xlsx' does not support channel 'inline'", teach E2E
    2026-10-18). Rule: the first :data:`OUTPUT_FORMATS` entry whose capability supports
    the channel — registry-driven, no per-channel table to drift. Unknown channel ⇒
    ``xlsx`` (the explicit channel still reaches the validator and fails loud there).
    """
    wanted = str(channel or "").strip().lower()
    if not wanted:
        return "xlsx"
    for fmt in OUTPUT_FORMATS:
        capability = CAPABILITIES.get(fmt)
        if capability is not None and wanted in capability.channels:
            return fmt
    return "xlsx"


def normalize_report_format(value: Any, *, default: str | None = None) -> str:
    """Return the canonical id for a known user-facing report format.

    Intake extraction may emit a natural label (for example ``Excel``) while the
    executable contract uses stable ids (``xlsx``).  Known labels, extensions and
    aliases are normalized here at the capability registry boundary.  Unknown values
    remain intact so validation can fail loudly instead of silently changing intent.
    """
    missing = value is None or (isinstance(value, str) and not value.strip())
    candidate = default if missing and default is not None else value
    raw = str(candidate if candidate is not None else "").strip().casefold()
    for capability in _CAPABILITIES:
        accepted = {
            capability.format,
            capability.label_vi.strip().casefold(),
            capability.label_en.strip().casefold(),
            *(alias.strip().casefold() for alias in capability.aliases),
        }
        if capability.extension:
            accepted.add(capability.extension.lower())
            accepted.add(capability.extension.lstrip(".").lower())
        if raw in accepted:
            return capability.format
    return raw


def report_format_picker_options() -> list[dict[str, Any]]:
    """Registry projection for the output-format picker (SoT for GET /report/formats).

    Both locale labels are emitted so the client can switch language without a
    round-trip. Keeping this projection here (not inline in the route) prevents the
    route from drifting when a new :class:`Capability` field is added.
    """
    return [
        {
            "id": item.format,
            "label_vi": item.label_vi,
            "label_en": item.label_en,
            "channels": sorted(item.channels),
            "extensions": [item.extension] if item.extension else [],
            "passthrough": item.passthrough,
            "extension_locked": item.extension_locked,
        }
        for item in _CAPABILITIES
    ]


def normalize_output_format(value: Any) -> str:
    """Validate the file formats selectable by the Portal v2 output control.

    Reuses the unified ``normalize_report_format`` (canonicalizes known labels, leaves
    an unknown value intact) and then STRICTLY enforces membership in ``OUTPUT_FORMATS``
    — so the Portal v2 output picker fails loudly on an unsupported format (e.g. the
    legacy ``pages``), which the intake format-chooser surface catches as a blocker.
    """
    fmt = normalize_report_format(value)
    if fmt not in OUTPUT_FORMATS:
        raise ValueError(
            f"unsupported report format {value!r}; supported: {', '.join(OUTPUT_FORMATS)}")
    return fmt


def output_format_options(language: str = "vi") -> list[dict[str, Any]]:
    return [item for item in supported_format_options(language) if item["format"] in OUTPUT_FORMATS]


def supported_format_options(language: str = "vi") -> list[dict[str, Any]]:
    locale = "en" if language == "en" else "vi"
    return [
        {
            "format": item.format,
            "label": item.label_en if locale == "en" else item.label_vi,
            "channels": sorted(item.channels),
            "extension": item.extension,
            "extensions": [item.extension] if item.extension else [],
            "passthrough": item.passthrough,
            "extension_locked": item.extension_locked,
        }
        for item in _CAPABILITIES
    ]


#: Longest download file name (characters, extension included) — a file system / object-key bound.
MAX_FILENAME_CHARS = 200


def _safe_filename(value: Any, capability: Capability) -> str:
    raw = str(value or "report").strip()
    if not raw or raw in {".", ".."} or raw.startswith("."):
        raise ValueError("report filename must be a non-hidden file name")
    if PurePath(raw).name != raw or "/" in raw or "\\" in raw:
        raise ValueError("report filename must not contain a directory")
    extension = capability.extension or ""
    stem = PurePath(raw).stem if PurePath(raw).suffix else raw
    name = f"{stem}{extension}"
    if len(name) > MAX_FILENAME_CHARS:
        raise ValueError(f"report filename is too long ({len(name)} characters, "
                         f"at most {MAX_FILENAME_CHARS})")
    return name


#: Template write modes: ``fill`` replaces the sheet's data block (R-9, the default);
#: ``update_by_key`` updates cells of the existing rows (cowork-sheet-row-enrich H7);
#: ``marker`` writes only the ``{{field}}`` cells of the marked row (hr-12-bhxh-decrease-resigned R-6).
TEMPLATE_MODES = ("fill", "update_by_key", "marker")


def _template(item: dict[str, Any], fmt: str, channel: str) -> dict[str, Any] | None:
    raw = item.get("template")
    if raw is None:
        return None
    if fmt not in ("xlsx", "docx") or channel != "download":
        raise ValueError("report template requires an xlsx or docx download deliverable")
    if not isinstance(raw, dict):
        raise ValueError("report template requires non-empty 'input' and 'sheet'")
    mode = raw.get("mode", "fill")
    if mode not in TEMPLATE_MODES:
        raise ValueError(f"report template mode must be one of {', '.join(TEMPLATE_MODES)}")
    if fmt == "docx" and mode != "marker":
        raise ValueError("a docx report template requires mode 'marker'")
    required = ("input",) if mode == "update_by_key" or fmt == "docx" else ("input", "sheet")
    if not all(isinstance(raw.get(key), str) and raw[key].strip() for key in required):
        raise ValueError(f"report template requires non-empty {' and '.join(map(repr, required))}")
    # ``fill`` stays byte-identical to the historic shape (no ``mode`` key added).
    out: dict[str, Any] = {
        key: raw[key].strip() for key in ("input", "sheet", "sheet_pattern")
        if isinstance(raw.get(key), str) and raw[key].strip()
    }
    if mode == "update_by_key":
        out.update(_update_by_key_members(raw))
    elif mode == "marker":
        out["mode"] = "marker"
    optional = raw.get("optional_columns")  # template_report_fill@1.4.0; absent ⇒ 1.3.0 shape
    if optional not in (None, "", []):
        if fmt != "xlsx" or mode != "marker" or not isinstance(optional, list) or not all(
                isinstance(n, str) and n.strip() for n in optional):
            raise ValueError("report template optional_columns must be a list of column names "
                             "on an xlsx template in mode 'marker'")
        out["optional_columns"] = list(dict.fromkeys(n.strip() for n in optional))
    return out


def _update_by_key_members(raw: dict[str, Any]) -> dict[str, Any]:
    """Shape check of the H7 members; the writer re-checks them against the workbook."""
    key, sets = raw.get("key"), raw.get("set")
    if not isinstance(key, dict) or key.get("kind") != "sheet_row" or not key.get("from"):
        raise ValueError("update_by_key template requires key {from, kind: 'sheet_row'}")
    if not isinstance(sets, list) or not sets or not all(
        isinstance(entry, dict) and entry.get("header") and entry.get("from") for entry in sets
    ):
        raise ValueError("update_by_key template requires a non-empty 'set' of {header, from}")
    out: dict[str, Any] = {"mode": "update_by_key", "key": dict(key),
                           "set": [dict(entry) for entry in sets]}
    for name in ("stamp", "note"):
        value = raw.get(name)
        if value is None:
            continue
        if not isinstance(value, dict) or not value.get("header"):
            raise ValueError(f"update_by_key template '{name}' requires a 'header'")
        out[name] = dict(value)
    return out


#: Heading lines a deliverable may leave blank = no such line (#2360); the title stays required.
_BLANK_ALLOWED_HEADINGS = frozenset({"source_note"})


def _image_heading(item: dict[str, Any], fmt: str) -> dict[str, Any]:
    """``title`` / ``source_note`` / ``show_source_line`` of a deliverable: png only (fail loud)."""
    out: dict[str, Any] = {}
    for name in ("title", "source_note"):
        value = item.get(name)
        if value is None:
            continue
        if fmt != "png":
            raise ValueError(f"report {name!r} requires a png deliverable")
        if isinstance(value, str) and not value.strip() and name in _BLANK_ALLOWED_HEADINGS:
            continue
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"report {name!r} must be non-empty text")
        out[name] = value.strip()
    show = item.get("show_source_line")
    if show is not None:
        if fmt != "png":
            raise ValueError("report 'show_source_line' requires a png deliverable")
        if not isinstance(show, bool):
            raise ValueError("report 'show_source_line' must be true or false")
        out["show_source_line"] = show
    return out


#: Default look of a highlighted image row (R-11): yellow background, bold text.
HIGHLIGHT_FILL = "#FFFF00"
_HEX_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _image_rows(item: dict[str, Any], fmt: str) -> dict[str, Any]:
    """``info`` / ``highlight`` of a png deliverable (R-11), shape-checked, fail loud."""
    out: dict[str, Any] = {}
    info, highlight = item.get("info"), item.get("highlight")
    if (info is not None or highlight is not None) and fmt != "png":
        raise ValueError("report 'info' / 'highlight' require a png deliverable")
    if info is not None:
        if not isinstance(info, list) or not info:
            raise ValueError("report 'info' must be a non-empty array of {label, value|from}")
        lines = []
        for entry in info:
            keys = set(entry) if isinstance(entry, dict) else set()
            if keys not in ({"label", "value"}, {"label", "from"}) or not (
                isinstance(entry["label"], str) and entry["label"].strip()):
                raise ValueError("each report 'info' line must be {label, value} or "
                                 "{label, from} with a non-empty label")
            if "from" in entry and not (isinstance(entry["from"], str) and entry["from"].strip()):
                raise ValueError("report 'info' 'from' must name a header field")
            if "value" in entry and (not isinstance(entry["value"], (str, int, float))
                                     or isinstance(entry["value"], bool)):
                raise ValueError("report 'info' 'value' must be text or a number")
            lines.append({k: (v.strip() if isinstance(v, str) else v) for k, v in entry.items()})
        out["info"] = tuple(lines)
    if highlight is not None:
        if not isinstance(highlight, dict) or not set(highlight) <= {
                "column", "equals", "fill", "bold"} or not {"column", "equals"} <= set(highlight):
            raise ValueError("report 'highlight' must be {column, equals, fill?, bold?}")
        if not isinstance(highlight["column"], str) or not highlight["column"].strip():
            raise ValueError("report 'highlight' 'column' must be a column name")
        if not isinstance(highlight["equals"], (str, int, float)) \
                or isinstance(highlight["equals"], bool):
            raise ValueError("report 'highlight' 'equals' must be text or a number")
        fill = highlight.get("fill", HIGHLIGHT_FILL)
        if not isinstance(fill, str) or not _HEX_COLOR.match(fill):
            raise ValueError("report 'highlight' 'fill' must be a colour #RRGGBB")
        bold = highlight.get("bold", True)
        if not isinstance(bold, bool):
            raise ValueError("report 'highlight' 'bold' must be true or false")
        equals = highlight["equals"]
        if isinstance(equals, float) and equals.is_integer():
            equals = int(equals)  # 5.0 reads "5" in a cell (renderers._cell_text)
        out["highlight"] = {"column": highlight["column"].strip(),
                            "equals": str(equals).strip(),
                            "fill": fill.upper(), "bold": bold}
    return out


SPLIT_PLACEHOLDER = re.compile(r"\{([^{}]+)\}")


def _split_by(item: dict[str, Any], channel: str, filename: str | None,
              template: dict[str, Any] | None) -> str | None:
    """``split_by`` of a deliverable: a column name, download only, with ``{column}`` in the
    file name (else every group would get the same name). Shape only; the column itself is
    checked against the table at run time."""
    value = item.get("split_by")
    if value is None:
        return None
    if channel != "download":
        raise ValueError("report 'split_by' requires a download deliverable")
    if not isinstance(value, str) or not value.strip():
        raise ValueError("report 'split_by' must be a column name")
    if (template or {}).get("mode") == "update_by_key":
        raise ValueError("report 'split_by' cannot be combined with an update_by_key template")
    if not SPLIT_PLACEHOLDER.search(filename or ""):
        raise ValueError("report 'split_by' requires a filename with a {column} placeholder")
    return value.strip()


#: Most files one grouped image deliverable may ask for (``max_groups``).
MAX_GROUPS_LIMIT = 500


def _split_options(item: dict[str, Any], split_by: str | None, fmt: str) -> dict[str, Any]:
    """``max_groups`` / ``header_key`` of a grouped png deliverable (#2297), fail loud. Both are
    ignored while ``split_by`` is unset (a skill passes its defaults either way)."""
    key = item.get("header_key")
    if split_by is None:
        if key is not None:
            raise ValueError("report 'header_key' requires 'split_by'")
        return {}
    out: dict[str, Any] = {}
    cap = item.get("max_groups")
    if cap is not None:
        if isinstance(cap, bool) or not isinstance(cap, int) or not 1 <= cap <= MAX_GROUPS_LIMIT:
            raise ValueError(f"report 'max_groups' must be a whole number 1..{MAX_GROUPS_LIMIT}")
        out["max_groups"] = cap
    if key is not None:
        if fmt != "png" or not isinstance(key, str) or not key.strip():
            raise ValueError("report 'header_key' must be a column name of a png deliverable")
        out["header_key"] = key.strip()
    return out


def normalize_output_filename(fmt: str, value: Any) -> str:
    """Validate a Portal-selected download name and align its extension to ``fmt``."""
    if isinstance(value, str) and value.strip().endswith("."):
        raise ValueError("report filename must not end with a dot")
    return _safe_filename(value, CAPABILITIES[normalize_output_format(fmt)])


def normalize_delivery_filename(fmt: str, value: Any) -> str:
    """The download name of ANY registered deliverable format (png included), as
    :func:`normalize_output_filename` does for the Portal-selectable ones."""
    return _safe_filename(value, CAPABILITIES[normalize_report_format(fmt)])


def normalize_output_config(value: Any, *, default_filename: Any = "report") -> dict[str, str]:
    """Validate one user-owned download config at the runtime boundary."""
    if not isinstance(value, dict) or set(value) - {"format", "filename"} or not value.get("format"):
        raise ValueError("output config requires format and optional filename only")
    fmt = normalize_output_format(value["format"])
    filename = default_filename if value.get("filename") is None else value["filename"]
    return {"format": fmt, "filename": normalize_output_filename(fmt, filename)}


def normalize_deliverables(
    params: dict[str, Any], *, default: Iterable[dict[str, Any]] | None = None
) -> tuple[DeliveryRequest, ...]:
    """Validate the executable contract; legacy ``format`` becomes one delivery."""
    raw = params.get("deliverables")
    if raw is None:
        if "format" in params:
            fmt = normalize_report_format(params["format"])
            raw = [{"channel": "inline" if fmt == "text" else "download", "format": fmt,
                    "filename": params.get("filename")}]
        elif default is not None:
            raw = list(default)
        else:
            raise ValueError("report requires deliverables or legacy format")
    if not isinstance(raw, list) or not raw:
        raise ValueError("report deliverables must be a non-empty array")
    normalized: list[DeliveryRequest] = []
    download_names: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("each report deliverable must be an object")
        fmt = normalize_report_format(item.get("format", ""))
        capability = CAPABILITIES.get(fmt)
        if capability is None:
            raise ValueError(
                f"unsupported report format {fmt!r}; supported: {', '.join(supported_formats())}"
            )
        channel = str(item.get("channel", "")).lower()
        if channel not in capability.channels:
            raise ValueError(f"report format {fmt!r} does not support channel {channel!r}")
        filename = None
        if channel == "download":
            filename = _safe_filename(item.get("filename"), capability)
            if item.get("split_by") is None and filename in download_names:
                raise ValueError(f"duplicate report download filename {filename!r}")
            download_names.add(filename)
        template = _template(item, fmt, channel)
        split_by = _split_by(item, channel, filename, template)
        normalized.append(DeliveryRequest(
            channel, fmt, filename, template, **_image_heading(item, fmt), split_by=split_by,
            **_split_options(item, split_by, fmt), **_image_rows(item, fmt)))
    return tuple(normalized)


def normalize_attachment_deliverable(
    params: dict[str, Any], *, source_filename: str
) -> DeliveryRequest:
    """Validate the deliberately narrow binary pass-through contract.

    The source suffix is authoritative: callers may rename only the stem.  A
    missing filename preserves the source name, while an explicitly supplied
    different suffix is rejected instead of being silently rewritten.
    """
    source = str(source_filename or "").strip()
    if not source or source in {".", ".."} or source.startswith("."):
        raise ValueError("attachment source filename must be a non-hidden file name")
    if PurePath(source).name != source or "/" in source or "\\" in source:
        raise ValueError("attachment source filename must not contain a directory")
    source_suffix = PurePath(source).suffix

    raw = params.get("deliverables")
    if raw is None and params.get("format") == "attachment":
        raw = [{"channel": "download", "format": "attachment", "filename": params.get("filename")}]
    if not isinstance(raw, list) or len(raw) != 1 or not isinstance(raw[0], dict):
        raise ValueError("binary report requires exactly one attachment deliverable")
    item = raw[0]
    if str(item.get("format", "")).lower() != "attachment":
        raise ValueError("binary report only supports format 'attachment'")
    if str(item.get("channel", "")).lower() != "download":
        raise ValueError("attachment format only supports channel 'download'")

    requested = str(item.get("filename") or source).strip()
    if not requested or requested in {".", ".."} or requested.startswith("."):
        raise ValueError("attachment filename must be a non-hidden file name")
    if PurePath(requested).name != requested or "/" in requested or "\\" in requested:
        raise ValueError("attachment filename must not contain a directory")
    requested_suffix = PurePath(requested).suffix
    if requested_suffix and requested_suffix.lower() != source_suffix.lower():
        raise ValueError(
            f"attachment filename suffix must remain {source_suffix or '(none)'}"
        )
    if not source_suffix and requested_suffix:
        raise ValueError("attachment filename suffix must match the suffix-less source")
    stem = PurePath(requested).stem if requested_suffix else requested
    if not stem or stem.startswith("."):
        raise ValueError("attachment filename stem must not be empty or hidden")
    return DeliveryRequest("download", "attachment", f"{stem}{source_suffix}")
