"""R-4 (spec teach-unpivot-honest-build) — does the trial's FINAL output have the shape the
person asked for, and what does it look like?

Harness mapping (rules §0): **Validation**. A trial used to roll up to "pass" when every step
merely RAN — a team that hands the input file back unchanged (12 columns instead of the 3 the
person described) read green. This module compares the terminal output's columns with the
expected ones, deterministically, and hands the person a small preview to read:

* :func:`expected_columns` — the declared ``columns`` of the final ``report`` step; else the
  header of the uploaded sample in an ``output`` slot; else nothing (``source=None``);
* :func:`check` — ``match`` / ``mismatch`` (an expected column is missing — extra columns
  never block) / ``unknown`` (nothing to compare with: reported, never blocking — OQ-3);
* :func:`preview` — at most :data:`PREVIEW_ROWS` rows, every cell a string of at most
  :data:`PREVIEW_CELL_CHARS` characters (OQ-4: small enough to persist with the verdict);
* :func:`attach_output_check` — the one call ``trial_runner`` makes: picks the terminal
  frame, adds ``output_check`` + ``output_preview`` and turns a mismatch into ``fail`` with a
  ``blocking`` item (so the publish gate refuses it).

Pure + deterministic, no I/O; nothing here is specific to a business process.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from ._op_columns import norm_header

PREVIEW_ROWS = 5
PREVIEW_CELL_CHARS = 200
OUTPUT_COLUMNS_MISSING = "OUTPUT_COLUMNS_MISSING"
_SOURCE_REPORT = "report"
_SOURCE_OUTPUT_SAMPLE = "output_sample"
#: Result statuses of a step that did not finish — nothing after it is the final output.
_UNFINISHED = frozenset({"skipped", "error", "fail"})


def _names(values: Any) -> list[str]:
    return [str(v).strip() for v in values if str(v).strip()] \
        if isinstance(values, (list, tuple)) else []


def _report_columns(skill: Mapping[str, Any]) -> list[str]:
    """The ``columns`` the report op of ``skill`` declares (its deliverable schema)."""
    spec = skill.get("skill_spec")
    if not isinstance(spec, Mapping):
        return []
    for op in spec.get("operations") or []:
        if isinstance(op, Mapping) and op.get("kind") == "report":
            params = op.get("params") if isinstance(op.get("params"), Mapping) else {}
            return _names(params.get("columns"))
    return []


def _is_report(skill: Mapping[str, Any]) -> bool:
    spec = skill.get("skill_spec")
    return skill.get("skill_type") == "report" or (
        isinstance(spec, Mapping) and spec.get("skill_type") == "report")


def _sample_field(sample: Any, *keys: str) -> Any:
    for key in keys:
        value = sample.get(key) if isinstance(sample, Mapping) else getattr(sample, key, None)
        if value is not None:
            return value
    return None


def _is_output_slot(slot: Any) -> bool:
    """Same rule as the Cowork/Portal ``isOutputSlot``: the slot (or its tail after the last
    ``:``) is ``output``."""
    text = str(slot or "")
    return text.rsplit(":", 1)[-1].strip().lower() == "output"


def expected_columns(
    skills: Iterable[Mapping[str, Any]], uploaded_samples: Iterable[Any] | None = None,
) -> tuple[list[str], str | None]:
    """``(columns, source)`` the final output should carry — see the module docstring."""
    reports = [s for s in skills if isinstance(s, Mapping) and _is_report(s)]
    if reports:
        declared = _report_columns(reports[-1])
        if declared:
            return declared, _SOURCE_REPORT
    for sample in uploaded_samples or []:
        if _is_output_slot(_sample_field(sample, "slot_id", "slot")):
            header = _names(list(_sample_field(sample, "columns") or []))
            if header:
                return header, _SOURCE_OUTPUT_SAMPLE
    return [], None


def check(actual_columns: Iterable[Any], expected: tuple[list[str], str | None]) -> dict:
    """The ``output_check`` verdict of ``actual_columns`` against ``expected``."""
    actual = [str(c) for c in actual_columns]
    columns, source = expected
    have = {norm_header(c) for c in actual}
    want = {norm_header(c) for c in columns}
    missing = [c for c in columns if norm_header(c) not in have]
    extra = [c for c in actual if norm_header(c) not in want] if columns else []
    status = "unknown" if not columns else ("mismatch" if missing else "match")
    return {"status": status, "expected_columns": list(columns), "actual_columns": actual,
            "missing": missing, "extra": extra, "source": source}


def _cell(value: Any) -> str:
    try:
        if value is None or value != value:  # NaN / NaT compare unequal to themselves
            return ""
    except (TypeError, ValueError):  # array-like cells: fall through to str()
        pass
    text = str(value)
    return text if len(text) <= PREVIEW_CELL_CHARS else text[:PREVIEW_CELL_CHARS - 1] + "…"


def preview(frame: Any) -> dict:
    """``{columns, rows}`` of the first :data:`PREVIEW_ROWS` rows, every cell a short string."""
    head = frame.head(PREVIEW_ROWS)
    return {"columns": [str(c) for c in frame.columns],
            "rows": [[_cell(v) for v in row] for row in head.itertuples(index=False, name=None)]}


def _as_frame(value: Any) -> Any:
    import pandas as pd

    frame = value if isinstance(value, pd.DataFrame) else getattr(value, "frame", None)
    return frame if isinstance(frame, pd.DataFrame) else None


def terminal_frame(
    results: list[dict], skill_map: Mapping[str, Mapping[str, Any]],
    produced_outputs: Mapping[str, Any],
) -> Any:
    """The frame of the LAST step (run order) that produced one — a report step first."""
    def frame_of(skill_id: Any) -> Any:
        outputs = produced_outputs.get(skill_id)
        if not isinstance(outputs, Mapping):
            return None
        return next((f for f in map(_as_frame, outputs.values()) if f is not None), None)

    rows = [r for r in results if isinstance(r, dict)]
    # A step after the candidate that never finished (skipped / error / fail) means the real
    # final output never materialised: an upstream frame is NOT the output, so say nothing
    # rather than compare the wrong table (and turn a skipped/simulated run into a "fail").
    for want_report in (True, False):
        for idx in range(len(rows) - 1, -1, -1):
            row = rows[idx]
            if row.get("status") in _UNFINISHED:
                return None
            skill = skill_map.get(row.get("skill_id")) or {}
            if want_report and not _is_report(skill):
                continue
            frame = frame_of(row.get("skill_id"))
            if frame is not None:
                return frame
    return None


def attach_output_check(
    data: dict, skill_map: Mapping[str, Mapping[str, Any]], results: list[dict],
    produced_outputs: Mapping[str, Any], uploaded_samples: Iterable[Any] | None = None,
) -> dict:
    """Add ``output_check`` + ``output_preview`` to a trial verdict ``data`` (in place, also
    returned). No terminal frame (nothing produced) ⇒ ``data`` unchanged. A ``mismatch``
    makes the run ``fail`` (never a real pass) with an ``OUTPUT_COLUMNS_MISSING`` blocking
    item in the ``{code, message}`` shape the FE reads."""
    frame = terminal_frame(results, skill_map, produced_outputs)
    if frame is None:
        return data
    verdict = check(frame.columns, expected_columns(skill_map.values(), uploaded_samples))
    data["output_check"] = verdict
    data["output_preview"] = preview(frame)
    if verdict["status"] == "mismatch":
        data["overall_status"] = "fail"
        data["real_pass"] = False
        data["blocking"] = [*(data.get("blocking") or []), {
            "code": OUTPUT_COLUMNS_MISSING,
            "message": f"Đầu ra thiếu cột: {', '.join(verdict['missing'])} — "
                       "chưa đúng kết quả mong muốn.",
        }]
    return data


__all__ = ["OUTPUT_COLUMNS_MISSING", "PREVIEW_CELL_CHARS", "PREVIEW_ROWS",
           "attach_output_check", "check", "expected_columns", "preview", "terminal_frame"]
