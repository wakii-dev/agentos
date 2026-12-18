"""The structured story of a work-intake ticket (spec work-intake R-5, R-10).

ONE owner of:

* validation of the story — :data:`STORY_SCHEMA` (JSON Schema 2020-12, closed: an unknown
  key is a 422; OWNED and published by ``story_schema.py``, re-exported here with its
  vocabularies) + the semantic rules JSON Schema cannot say, both behind
  :func:`validate_story`;
* (links are NOT owned here: every link rule — validation, redaction pieces, display,
  LLM host, export — is :mod:`.links`, D27; :func:`validate_story` calls it);
* the computed, never stored values: hours per month (:func:`hours_per_month`, P:368)
  and the 9-item completeness checklist (:func:`checklist`, NEED_ALL P:290).

Pure: no DB, no I/O. The ticket ``title`` and ``workplace_mode`` are columns, not story
keys; files are rows of ``work_intake_attachments`` (``role`` / ``step_key``), passed in
as plain mappings. Names (``pic_name`` / ``teacher_name``) are typed text, never
accounts — the team sets ``pic_sub`` / ``teacher_sub`` (columns) by PATCH.
"""
from __future__ import annotations

import copy
import datetime as _dt
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Iterable, Mapping

from jsonschema import Draft202012Validator

from . import WORKPLACE_MODES, WorkIntakeValidationError
from . import links as _links
from .story_schema import (CHECKLIST_KEYS, EMAIL_MODES, PER, RUN_MODES, STORY_SCHEMA, WHERE,
                           WHERE_OTHER)

#: Workplace mode → the unit word of the form (MODES[].unit, P:302-305).
MODE_UNIT: dict[str, str] = {"office": "phòng ban", "fptshop": "shop", "longchau": "nhà thuốc",
                             "vaccine": "trung tâm tiêm", "lab": "lab"}
if set(MODE_UNIT) != set(WORKPLACE_MODES):
    raise RuntimeError("MODE_UNIT must cover every workplace mode")
#: Workplace mode → the word before the chain name ("Shop FPTShop", "Lab Long Châu").
_MODE_WORD: dict[str, str] = {"fptshop": "Shop", "longchau": "Nhà thuốc",
                              "vaccine": "Tiêm chủng", "lab": "Lab"}


def chain_of(row: Mapping[str, Any]) -> str | None:
    """The chain a ticket is for: ``workplace_chain``, NULL (old rows) = its own tenant."""
    return row.get("workplace_chain") or row.get("tenant_id")


def workplace_label(mode: str, chain_name: str | None, hub: bool = False) -> str:
    """The server-side label of a workplace (export, teach brief); the Portal composes
    the same strings in ``workIntakeCopy.workplaceLabel``. ``hub`` = the ticket's tenant
    is not the chain, so an office names its chain ("Khối văn phòng FPTShop")."""
    if mode == "office":
        return f"Khối văn phòng {chain_name}" if hub and chain_name else "Khối văn phòng"
    word = _MODE_WORD.get(mode, mode)
    return f"{word} {chain_name}" if chain_name else word


#: Modes in which the go-live date is required (NEED_ALL drops ``golive`` elsewhere).
GO_LIVE_REQUIRED_MODES: tuple[str, ...] = ("office",)

_VALIDATOR = Draft202012Validator(STORY_SCHEMA)


def _text(value: Any) -> str:
    return str(value).strip() if isinstance(value, str) else ""


def validate_story(story: Any) -> dict[str, Any]:
    """Validate ``story`` (shape + semantics) and return a deep copy.

    Raises :class:`WorkIntakeValidationError` naming the first offending path: unknown
    key, wrong type, over a cap, a duplicate step key, a go-live date that is not a real
    ``YYYY-MM-DD`` date, or a link that breaks ``links.parse``."""
    if not isinstance(story, Mapping):
        raise WorkIntakeValidationError("story phải là một object")
    errors = sorted(_VALIDATOR.iter_errors(story), key=lambda e: list(e.absolute_path))
    if errors:
        first = errors[0]
        where = "/".join(str(p) for p in first.absolute_path) or "story"
        raise WorkIntakeValidationError(f"story không hợp lệ tại {where}: {first.message}")
    out = copy.deepcopy(dict(story))
    keys = [step["key"] for step in out.get("steps") or []]
    if len(keys) != len(set(keys)):
        raise WorkIntakeValidationError("story.steps: key của bước bị trùng")
    for i, step in enumerate(out.get("steps") or []):
        if _text(step.get("access_link")):
            try:
                step["access_link"] = _links.validate(step["access_link"])
            except WorkIntakeValidationError as exc:
                raise WorkIntakeValidationError(f"story.steps/{i}/access_link: {exc}") from exc
    date = _text((out.get("go_live") or {}).get("date"))
    if date:
        try:
            _dt.date.fromisoformat(date)
            if len(date) != 10:
                raise ValueError(date)
        except ValueError as exc:
            raise WorkIntakeValidationError(
                "story.go_live.date phải là ngày dạng YYYY-MM-DD") from exc
    return out


def actions(step: Mapping[str, Any]) -> list[str]:
    """The non-blank actions of a step, stripped (prototype ``acts``)."""
    return [a.strip() for a in step.get("actions") or [] if isinstance(a, str) and a.strip()]


def where_label(step: Mapping[str, Any]) -> str:
    return WHERE.get(step.get("where") or "", "")


def hours_per_month(story: Mapping[str, Any]) -> float | None:
    """``n × minutes × runs-per-month(per) / 60`` (P:368) — ``None`` until both the count
    and the minutes are positive. Computed, never stored (the story is the one source)."""
    volume = story.get("volume") or {}
    n, minutes = volume.get("n") or 0, volume.get("minutes") or 0
    if not (n > 0 and minutes > 0):
        return None
    factor = PER.get(volume.get("per") or "", ("", 1))[1]
    return float(n) * factor * float(minutes) / 60


def _js_fixed(value: float, places: int) -> str:
    """JavaScript ``Math.round`` / ``toFixed`` on the exact binary value (half-up)."""
    exp = Decimal(1).scaleb(-places)
    return str(Decimal(value).quantize(exp, rounding=ROUND_HALF_UP))


def format_hours(hours: float | None) -> str:
    """The form's hours text (P:368): whole when ≥10 or integral, else one decimal; the
    Vietnamese decimal comma. ``"0"`` when there is nothing to count (as the prototype)."""
    h = float(hours or 0)
    text = _js_fixed(h, 0) if h >= 10 or h % 1 == 0 else _js_fixed(h, 1)
    return text.replace(".", ",")


def format_number(value: Any) -> str:
    """A count typed in the form: integral without decimals, else the decimal comma."""
    number = float(value or 0)
    return str(int(number)) if number.is_integer() else repr(number).replace(".", ",")


def run_text(story: Mapping[str, Any]) -> str:
    """"Cách chạy" (prototype ``runTxt``): the chip label, ``: <detail>`` when the chip
    asks for one; for "Khác" the typed condition alone."""
    run = story.get("run_mode") or {}
    kind, detail = run.get("kind"), _text(run.get("detail"))
    if kind not in RUN_MODES:
        return ""
    label, asks = RUN_MODES[kind]
    if kind == "other" and detail:
        return detail
    return label + (": " + detail if detail and asks else "")


def file_names(files: Iterable[Mapping[str, Any]], role: str,
               step_key: str | None | object = ...) -> list[str]:
    """Names of the active files with ``role`` (optionally of one step), first seen
    order, de-duplicated (prototype ``allf``)."""
    names: list[str] = []
    for f in files:
        if f.get("role") != role or f.get("status", "active") != "active":
            continue
        if step_key is not ... and f.get("step_key") != step_key:
            continue
        name = _text(f.get("file_name"))
        if name and name not in names:
            names.append(name)
    return names


def checklist(title: str, story: Mapping[str, Any], mode: str,
              files: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """The 9 completeness items ``{key, done, required}`` (prototype ``has``): a step
    counts when it has a place AND an action; ``input_files`` = ≥1 active input file
    anywhere on the ticket; ``go_live`` is required only in :data:`GO_LIVE_REQUIRED_MODES`."""
    if mode not in WORKPLACE_MODES:
        raise WorkIntakeValidationError(f"workplace_mode không hợp lệ: {mode!r}")
    volume = story.get("volume") or {}
    done = {
        "title": bool(_text(title)),
        "steps": any(s.get("where") and actions(s) for s in story.get("steps") or []),
        "input_files": bool(file_names(files, "input")),
        "volume_count": bool(volume.get("n")),
        "volume_minutes": bool(volume.get("minutes")),
        "run_mode": (story.get("run_mode") or {}).get("kind") in RUN_MODES,
        "recipient": bool(_text(story.get("recipient"))),
        "pic": bool(_text(story.get("pic_name"))),
        "go_live": bool(_text((story.get("go_live") or {}).get("date"))),
    }
    return [{"key": key, "done": done[key],
             "required": key != "go_live" or mode in GO_LIVE_REQUIRED_MODES}
            for key in CHECKLIST_KEYS]


def missing_checklist(items: Iterable[Mapping[str, Any]]) -> list[str]:
    """Keys of the required items that are not done (the submit gate, item 1)."""
    return [i["key"] for i in items if i["required"] and not i["done"]]


__all__ = [
    "CHECKLIST_KEYS", "EMAIL_MODES", "GO_LIVE_REQUIRED_MODES", "MODE_UNIT", "PER",
    "RUN_MODES", "STORY_SCHEMA", "WHERE", "WHERE_OTHER", "actions", "checklist",
    "file_names", "format_hours", "format_number", "hours_per_month",
    "missing_checklist", "run_text", "validate_story", "where_label",
]
