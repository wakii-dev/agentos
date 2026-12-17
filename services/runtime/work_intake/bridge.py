"""The teach brief of an approved ticket (spec work-intake R-16, T-12; P4 bridge step 1).

:func:`render_brief` turns the ticket into what the Portal sends, under the person's own
identity, to ``POST /teach/from-requirement`` (``name`` + ``description``) and
``POST /uploads`` (``samples``). Deterministic — no LLM, no clock, no I/O: the same
ticket always renders the same text, so a second bridge attempt sends the same brief.

The description is plain Vietnamese text in a fixed section order: the ticket line,
Phiếu 6 RÕ (the projected / hand-edited fields, ``six_ro.project``), the steps
("Bước 1 [Nơi · Hệ thống] — …" with each action, input files and what the step ends
with), volume + hours per month, run mode, the answered ask-back questions, the
missing-file notes per step. Links are shown as host + path only (``links.display``). It is
capped at :data:`MAX_DESCRIPTION` characters; a cut is visible (a closing line naming
the ticket), never silent. ``samples`` = the active input files.
"""
from __future__ import annotations

from typing import Any, Iterable, Mapping

from . import six_ro
from . import links as _links
from . import story as _story

MAX_DESCRIPTION = 12000
MAX_NAME = 200


def _cut(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit - 1] + "…"


def _indent(value: str) -> str:
    return value.replace("\n", "\n  ")


def _six_ro_lines(form: Mapping[str, Any]) -> list[str]:
    values = {f["field_id"]: f["value"] for f in form["fields"]}
    lines = ["## Phiếu 6 RÕ"]
    for title, ids in six_ro.GROUPS:
        # "Thực trạng hiện nay" is the step list below, rendered once.
        shown = [f for f in ids if f != "problem.current" and values.get(f, "").strip()]
        if shown:
            lines.append(title)
            lines += [f"- {six_ro.LABELS[f]}: {_indent(values[f].strip())}" for f in shown]
    return lines


def _step_lines(story: Mapping[str, Any], files: list[Mapping[str, Any]]) -> list[str]:
    lines = ["## Các bước"]
    for i, step in enumerate(story.get("steps") or [], 1):
        place = " · ".join(p for p in (_story.where_label(step),
                                       _story._text(step.get("system_name"))) if p)
        head = f"Bước {i}" + (f" [{place}]" if place else "")
        link = _links.display(step.get("access_link"))
        email = _story.EMAIL_MODES.get(step.get("email_mode") or "")
        extras = [x for x in (f"link: {link}" if link else "", email or "") if x]
        lines.append(head + (" — " + "; ".join(extras) if extras else ""))
        lines += [f"  {i}.{k} {a}" for k, a in enumerate(_story.actions(step), 1)]
        inputs = _story.file_names(files, "input", step["key"])
        if inputs:
            lines.append("  Đầu vào: " + ", ".join(inputs))
        after = _story._text(step.get("have_after"))
        results = _story.file_names(files, "result", step["key"])
        if after or results:
            lines.append("  Kết quả: " + "; ".join(
                p for p in (after, ("file " + ", ".join(results)) if results else "") if p))
    whole = _story.file_names(files, "input", None)
    if whole:
        lines.append("Tệp của cả phiếu: " + ", ".join(whole))
    return lines


def _volume_lines(story: Mapping[str, Any]) -> list[str]:
    hours = _story.hours_per_month(story)
    volume = story.get("volume") or {}
    lines = []
    if hours is not None:
        unit = _story.PER.get(volume.get("per") or "month", _story.PER["month"])[0]
        lines.append(f"## Khối lượng\n{_story.format_number(volume.get('n'))} lần mỗi {unit}, "
                     f"mỗi lần {_story.format_number(volume.get('minutes'))} phút ≈ "
                     f"{_story.format_hours(hours)} giờ mỗi tháng")
    run = _story.run_text(story)
    if run:
        lines.append(f"## Cách chạy\n{run}")
    pain = _story._text(story.get("pain"))
    if pain:
        lines.append(f"## Bước hay sai hoặc mất thời gian nhất\n{pain}")
    return lines


def _missing_lines(story: Mapping[str, Any], notes: Any) -> list[str]:
    """"File còn thiếu": ``missing_file_notes`` = ``{step_key: note}`` (D6), shown in step
    order as "- Bước N: note" (a ticked step without a note is "- Bước N")."""
    if not isinstance(notes, Mapping) or not notes:
        return []
    lines = []
    for i, step in enumerate(story.get("steps") or [], 1):
        if step.get("key") in notes:
            note = _story._text(notes[step["key"]])
            lines.append(f"- Bước {i}" + (f": {note}" if note else ""))
    return ["## File còn thiếu", *lines] if lines else []


def _answer_lines(story: Mapping[str, Any], askback: Mapping[str, Any]) -> list[str]:
    by_id = {a.get("question_id"): a for a in askback.get("answers") or []}
    answered = [(q, six_ro.answer_text(q, by_id.get(q.get("question_id"))))
                for q in askback.get("questions") or []]
    lines = [f"- {q.get('text')} → {a}" for q, a in answered if a]
    out = (["## Câu đã xác nhận", *lines] if lines else [])
    return out + _missing_lines(story, askback.get("missing_file_notes"))


def render_brief(*, code: str | None, title: str, mode: str, story: Mapping[str, Any],
                 askback: Mapping[str, Any] | None, six_ro_form: Mapping[str, Any],
                 files: Iterable[Mapping[str, Any]], workplace_chain_name: str | None = None,
                 hub: bool = False) -> dict[str, Any]:
    """``{name, description, samples}`` (contract ``TeachBrief``)."""
    rows = list(files)
    title = _story._text(title)
    name = _cut(f"{code} · {title}" if code else title, MAX_NAME)
    head = [f"Phiếu {code}: {title}" if code else title,
            f"Nơi làm: {_story.workplace_label(mode, workplace_chain_name, hub)}"]
    sections = [head, _six_ro_lines(six_ro_form), _step_lines(story, rows),
                _volume_lines(story), _answer_lines(story, askback or {})]
    description = "\n\n".join("\n".join(s) for s in sections if s)
    if len(description) > MAX_DESCRIPTION:
        marker = f"\n… (đã cắt bớt; xem đủ ở phiếu {code or title})"
        keep = description[:MAX_DESCRIPTION - len(marker)]
        description = keep[:keep.rfind("\n")] if "\n" in keep else keep
        description += marker
    samples = [{"attachment_id": f["attachment_id"], "file_name": f["file_name"],
                "input_name": f["file_name"], "step_key": f.get("step_key")}
               for f in rows if f.get("role") == "input" and f.get("status", "active") == "active"]
    return {"name": name, "description": description, "samples": samples}


__all__ = ["MAX_DESCRIPTION", "MAX_NAME", "render_brief"]
