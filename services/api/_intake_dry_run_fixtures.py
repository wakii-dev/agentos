"""Legacy multipart sample preparation helpers for intake dry-run.

Persisted source samples use the identity-based resolver instead; these helpers
remain for the bounded transition window and existing direct callers.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from services.runtime.text_utils import alnum_key_vi
from ._intake_archive import ZIP_MAX_EXTRACTED, expand_zip_uploads
from ._intake_dry_run_read import _read_capped_frame
from ._intake_sampling import sanitize_sample_filename

logger = logging.getLogger("agentops.api.routes_intake")


# ── 1. Read uploaded samples → DataFrames keyed by a sanitized stem ───────────


async def read_dry_run_uploads(files: list) -> list[tuple[str | None, bytes]]:
    """Count-gated, size-capped read of the dry-run's multipart ``UploadFile`` parts
    (OQ-3 memory bound — the route's one read path).

    The COUNT gate fires BEFORE any part is read (N giant parts must not be buffered
    just to be rejected), and each part is read with ``cap + 1`` bytes so an oversized
    upload is detected WITHOUT pulling an arbitrarily large spooled part back into RAM
    (Starlette spools big parts to disk; an uncapped ``.read()`` would re-buffer the
    whole part before the size gate in ``read_sample_frames`` could fire — the
    490MB-export pod-eviction class). Worst case in memory: ``12 × (64MB + 1B)``."""
    from ._intake_dry_run import DRY_RUN_MAX_FILE_SIZE, DRY_RUN_MAX_TOTAL_FILES

    if len(files or []) > DRY_RUN_MAX_TOTAL_FILES:
        raise HTTPException(
            413,
            {"error": "TOO_MANY_FILES",
             "detail": f"Tối đa {DRY_RUN_MAX_TOTAL_FILES} file mẫu mỗi lần chạy thử"},
        )
    return [(f.filename, await f.read(DRY_RUN_MAX_FILE_SIZE + 1)) for f in (files or [])]


def read_sample_frames(files: list[tuple[str | None, bytes]], row_cap: int | None = None) -> dict[str, "Any"]:
    """Read uploaded sample file(s) into row-capped DataFrames keyed by the
    sanitized filename STEM (e.g. ``cqt.xlsx`` → key ``cqt``).

    Each file is sanitized the SAME way the column-sampler does (``Path(name).name``
    + reject traversal/hidden/empty + tabular ext allowlist), size-capped, and read
    with at most ``row_cap`` rows (default ``DRY_RUN_ROW_CAP`` — a logic check, never a
    full run; a RECONCILIATION passes ``RECONCILE_DRY_RUN_ROW_CAP`` so its golden match
    sees every row). A read error surfaces as a 400 (unreadable sample), never a 500. The
    stem key lets the fixture builder match a sample to a run-input by name
    (``file_cqt_upload`` ← ``file_cqt`` / ``cqt`` …) without naming each upload by hand."""
    from ._intake_dry_run import DRY_RUN_MAX_FILE_SIZE

    if not files:
        raise HTTPException(400, {"error": "NO_SAMPLE", "detail": "Chưa có file mẫu để chạy thử"})
    # RZ-01: expand any .zip upload into its tabular members (bounded + zip-slip/bomb-safe)
    # BEFORE the per-file tabular gate — each member then flows through the unchanged read
    # path as if uploaded on its own. Non-zip uploads pass through untouched.
    files = expand_zip_uploads(files)
    if len(files) > ZIP_MAX_EXTRACTED:
        raise HTTPException(
            413,
            {"error": "TOO_MANY_FILES",
             "detail": f"Tối đa {ZIP_MAX_EXTRACTED} file mẫu mỗi lần chạy thử (kể cả sau giải nén .zip)"},
        )
    frames: dict[str, Any] = {}
    for raw_name, content in files:
        filename = sanitize_sample_filename(raw_name)  # 400 on traversal/hidden/bad-ext
        if len(content) > DRY_RUN_MAX_FILE_SIZE:
            raise HTTPException(
                413,
                {"error": "FILE_TOO_LARGE",
                 "detail": f"File '{filename}' vượt giới hạn 64MB cho chạy thử"},
            )
        frame = _read_capped_frame(filename, content, row_cap=row_cap)
        stem = Path(filename).stem.strip() or filename
        # Last-writer-wins on a duplicate stem is fine — the user re-uploaded the same role.
        frames[stem] = frame
    return frames


# ── 2. Map uploaded samples → per-agent fixture inputs ────────────────────────


def build_sample_fixtures(
    definition: dict[str, Any], frames: dict[str, "Any"],
    raw_files: list[tuple[str | None, bytes]] | None = None,
    row_cap: int | None = None,
) -> tuple[dict[str, dict], list[str]]:
    """Build ``{agent_id: {"inputs": {input_name: DataFrame}}}`` from the uploaded
    sample ``frames`` (keyed by filename stem) + a list of run-input names matched.

    Resolution per agent: for each of the agent's ``agent_spec`` inputs, bind a
    sample frame when the input name is a RUN-LEVEL input (a top-level
    ``definition.inputs`` entry the user supplies) AND a sample stem matches it.
    Matching is name-aware + forgiving: an input ``file_cqt_upload`` is matched by
    a stem that is a substring of (or contained in) the input name (``cqt`` /
    ``file_cqt`` / ``file_cqt_upload``) so the user need not name the upload exactly.

    Inputs that are produced by an UPSTREAM agent (the join/group/filter chain) are
    NOT bound here — they flow from the real upstream output in the chained preview
    (``run_dry_run``). Returns the fixture map + the matched run-input names.
    """
    run_input_names = {
        i.get("name") for i in (definition.get("inputs") or []) if isinstance(i, dict)
    }
    # All upstream output names (an input bound to one of these is an internal edge).
    produced: set[str] = set()
    for step in definition.get("steps") or []:
        spec = (step.get("config") or {}).get("agent_spec") or {}
        for out in spec.get("outputs") or []:
            if out.get("name"):
                produced.add(out["name"])

    fixtures: dict[str, dict] = {}
    matched: list[str] = []
    sheet_cache: dict[tuple, Any] = {}
    for step in definition.get("steps") or []:
        spec = (step.get("config") or {}).get("agent_spec")
        sid = step.get("id")
        if not isinstance(spec, dict) or not sid:
            continue
        agent_inputs: dict[str, Any] = {}
        for inp in spec.get("inputs") or []:
            name = inp.get("name")
            if not name or name in produced:
                continue  # produced upstream → chained, not user-supplied
            frame = _sheet_frame(
                inp, name, name in run_input_names, raw_files, sheet_cache, row_cap,
            )
            if frame is None:
                frame = _match_frame(name, name in run_input_names, frames)
            if frame is not None:
                agent_inputs[name] = frame
                matched.append(name)
        if agent_inputs:
            fixtures[sid] = {"inputs": agent_inputs}
    return fixtures, matched


def template_files_for_samples(
    definition: dict[str, Any], raw_files: list[tuple[str | None, bytes]] | None,
) -> dict[str, bytes]:
    """spec excel-multi-sheet-selection R-9 (dry-run): a report deliverable that fills a sheet
    of an input workbook gets that workbook from the matching uploaded sample (the same
    forgiving stem match as the fixtures), so the dry-run previews the real template write."""
    wanted: list[str] = []
    for step in definition.get("steps") or []:
        spec = (step.get("config") or {}).get("agent_spec") or {}
        for op in spec.get("operations") or []:
            if not isinstance(op, dict) or op.get("kind") != "report":
                continue
            for deliverable in (op.get("params") or {}).get("deliverables") or []:
                template = deliverable.get("template") if isinstance(deliverable, dict) else None
                if isinstance(template, dict) and isinstance(template.get("input"), str):
                    wanted.append(template["input"])
    if not wanted or not raw_files:
        return {}
    by_stem: dict[str, bytes] = {}
    for raw_name, content in raw_files:
        filename = sanitize_sample_filename(raw_name)
        by_stem.setdefault(Path(filename).stem.strip() or filename, content)
    out: dict[str, bytes] = {}
    for name in dict.fromkeys(wanted):
        content = _match_frame(name, True, by_stem)
        if content is not None:
            out[name] = content
    return out


def _sheet_frame(
    inp: dict[str, Any], name: str, is_run_input: bool,
    raw_files: list[tuple[str | None, bytes]] | None, cache: dict[tuple, Any],
    row_cap: int | None = None,
) -> "Any":
    """spec excel-multi-sheet-selection T-6: an upload input that configures a workbook sheet
    reads THAT sheet of its matching sample — the up-front frames are first-sheet reads. Same
    forgiving stem match as :func:`_match_frame`; ``None`` when no sheet is configured or no
    sample matches (caller falls back to the up-front frame).

    When a sheet IS configured but no sample matches, that fallback validates the logic
    against the FIRST sheet while the RUN will read the configured one — a dry-run that goes
    green on the wrong data. Behaviour is unchanged (the frame is still better than nothing)
    but it is logged, never silent: the count/name only, never cell content."""
    sheet, pattern = inp.get("sheet"), inp.get("sheet_pattern")
    if not (sheet or pattern) or not raw_files:
        return None
    by_stem: dict[str, tuple[str, bytes]] = {}
    for raw_name, content in raw_files:
        filename = sanitize_sample_filename(raw_name)
        by_stem.setdefault(Path(filename).stem.strip() or filename, (filename, content))
    match = _match_frame(name, is_run_input, by_stem)
    if match is None:
        logger.warning(
            "dry-run: input %r cấu hình sheet %r nhưng không khớp tệp mẫu nào — kiểm tra thử "
            "chạy trên sheet ĐẦU của mẫu, trong khi RUN sẽ đọc sheet đã cấu hình",
            name, sheet or pattern,
        )
        return None
    filename, content = match
    # ``row_cap`` MUST ride along: this per-sheet RE-READ used to fall back to the default
    # 5k slice, so an upload input that configures a sheet silently truncated even on a
    # RECONCILIATION dry-run — quietly undoing the full-input read and turning almost every
    # row into a one-side-only "discrepancy" the publish gate would read as a real verdict.
    key = (filename, sheet, pattern, row_cap)
    if key not in cache:
        cache[key] = _read_capped_frame(
            filename, content, row_cap=row_cap, sheet=sheet, sheet_pattern=pattern,
        )
    return cache[key]


def _match_frame(input_name: str, is_run_input: bool, frames: dict[str, "Any"]) -> "Any":
    """Pick the sample frame for an agent input ``input_name`` from ``frames`` (keyed
    by stem). Exact stem match first; else a forgiving substring match (the stem is
    contained in the input name, e.g. ``cqt`` ⊂ ``file_cqt_upload``). With a SINGLE sample
    and a SINGLE unbound run-input, bind it directly (the common one-file dry-run).
    Returns the frame or ``None`` (no match)."""
    if input_name in frames:
        return frames[input_name]
    norm_in = norm_name(input_name)
    # Exact normalized match (file_cqt_upload ↔ file_cqt_upload).
    for stem, frame in frames.items():
        if norm_name(stem) == norm_in:
            return frame
    # Substring match: the stem appears inside the input name (cqt ⊂ file_cqt_upload).
    for stem, frame in frames.items():
        ns = norm_name(stem)
        if ns and (ns in norm_in or norm_in in ns):
            return frame
    # Single-file / single-run-input convenience: bind the lone sample.
    if is_run_input and len(frames) == 1:
        return next(iter(frames.values()))
    return None


def norm_name(value: str) -> str:
    """Accent-FOLDED lowercase alnum key — ``input_name``s come from the accent-stripping
    ``slugify``, so without the fold a VI-named source never binds. Shared with exec."""
    return alnum_key_vi(value)
