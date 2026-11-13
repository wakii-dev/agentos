"""Per-op sample dry-run for the structured-intake door (routes_intake R-06).

Runs the CONFIRMED op-chain (the built ``WorkflowDefinition``) over the user's
UPLOADED SAMPLE file(s) at intake — BEFORE any expensive browser-fetch teaching
(logic ⟂ fetch, spec R-06). It surfaces the table after EACH op (not just the
final result) so the user pinpoints which op's formula is wrong, plus precise
per-op errors ("join_key 'X' absent in file B") — never a silent pass.

Kept OUT of ``routes_intake.py`` to hold that endpoint file under the 400-LOC
guardrail (the route is the thin lane). Two honest signals are produced:

  1. ``trial_runner.run_real_trial(mode='A')`` — the canonical per-skill verdict
     (``{skill_id, name, status, mode}``) the rest of teams/new already reads.
     A recording-backed fetch skill honestly shows ``simulated`` (no fetch in a
     dry-run).
  2. A CHAINED per-op preview — the interpreter is run skill-by-skill in topo
     order, threading each skill's real outputs into the downstream skills'
     inputs (the cross-skill chaining the trial runner deliberately does not do),
     capturing every op's intermediate DataFrame. This is what lets the user see
     "table after join, after group, after derive, after filter" on the SAME
     sample upload, with the precise op error if any op fails.

BOUNDED (OQ-3 — protect the API pod): each sample is row-capped + size-capped on
read, and the chained preview pass is guarded by a wall-clock deadline. A frame
that exceeds the row cap is truncated (the dry-run is a logic check, not a full
run); a pass that exceeds the deadline returns the ops completed so far + a note.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from ._intake_archive import expand_zip_single, expand_zip_uploads
# DRY_RUN_ROW_CAP + the capped readers live in ._intake_dry_run_read (LOC guardrail);
# re-exported here so existing importers (_intake_dry_run_exec via _prep.DRY_RUN_ROW_CAP,
# the tests, read_sample_frames/_compute_golden) keep importing them from this module.
from ._intake_dry_run_read import (  # noqa: F401 - re-exported for existing importers
    DRY_RUN_ROW_CAP,
    RECONCILE_DRY_RUN_ROW_CAP,
    _read_capped_frame,
    frame_row_samples,
    frame_trimmed_rows,
    frame_union_columns as _frame_union_columns,
    sample_sheet_headers,
    unresolved_sample_columns as _unresolved_sample_columns,
)
from ._intake_sampling import sanitize_sample_filename
from ._intake_dry_run_fixtures import (  # noqa: F401 - public legacy helpers
    _match_frame,
    build_sample_fixtures,
    norm_name,
    read_dry_run_uploads,
    read_sample_frames,
    template_files_for_samples,
)
# Definition-shaping + publish-gate-bridge helpers moved to ._intake_definition to
# hold this module under the 500-LOC guardrail. Re-exported here so every existing
# importer (_intake_dry_run_exec, _intake_activate_bridge, the gate tests, routes_intake)
# keeps importing them from ._intake_dry_run UNCHANGED.
from ._intake_definition import (  # noqa: F401 - re-exported for existing importers
    definition_has_recording_fetch,
    dry_run_row_cap,
    definition_to_proposal_and_graph,
    dry_run_gate_signature,
    build_gate_persist_updates,
    gate_trial_status_from_dry_run,
    resolve_definition,
)

logger = logging.getLogger("agentos.api.routes_intake")

# ── Sandbox bounds (OQ-3 — the dry-run runs the interpreter on USER data, so it
#    must be bounded to protect the API pod; cf. the 490MB export eviction gotcha).
#    These are literal constants, not env reads (config guardrail: no os.environ
#    outside config.py) — they cap a per-request, in-process logic check.
DRY_RUN_MAX_FILE_SIZE = 64 * 1024 * 1024   # 64 MB per sample file (== the column-sampler cap;
# real reconcile sources like the ALEPAY bravo sheet run ~40 MB — the read is calamine-streamed
# + nrows-capped below so the file size never translates into proportional heap on the 2 Gi pod)
DRY_RUN_MAX_TOTAL_FILES = 12       # a hard fan-out cap on the number of uploads
DRY_RUN_WALL_CLOCK_S = 20.0        # wall-clock deadline for the chained per-op preview pass
DRY_RUN_PREVIEW_ROWS = 20          # sample rows surfaced per op-table in the preview


# ── 0a. Org-hierarchy facet (R-5): persona · Tổ (skill_type) · Phòng (category) ──


def skill_type_and_category(spec: dict | None) -> dict[str, str]:
    """ADDITIVE R-5 facet: ``skill_type`` (Tổ) + ``category`` (Phòng) ids PLUS their
    EDITABLE display LABELS (R-7, SoT getters, locale ``vi``) — so the preview shows the
    renameable "An Lọc · Tổ Chuẩn hoá dữ liệu · Phòng Chuẩn hoá", not a raw English id. A
    label edit re-words the line with no FE build. Returns ``{}`` when the spec has no
    skill_type (backward-compatible — absent keys, never null); an unknown skill_type
    degrades to id-only, never raising (a logic check must not 500 on a registry miss)."""
    if not isinstance(spec, dict):
        return {}
    skill_type = spec.get("skill_type")
    if not skill_type:
        return {}
    aid = str(skill_type)
    facet: dict[str, str] = {"skill_type": aid}
    try:
        from services.runtime.skill_types import get_skill_type_label, get_category
        from services.runtime.skill_types.category_labels import get_category_label

        # R-7 Tổ label (falls back to the id inside the getter on an unknown locale).
        facet["skill_type_label"] = get_skill_type_label(aid, "vi")
        category = get_category(aid)
        if category:
            facet["category"] = str(category)
            facet["category_label"] = get_category_label(str(category), "vi")
    except Exception:  # noqa: BLE001 - an unknown/stale skill_type degrades to id-only
        pass
    return facet


def _skill_type_facet_by_step(definition: dict[str, Any]) -> dict[str, dict[str, str]]:
    """Map each spec-backed step id → its ``{skill_type, category?}`` facet (R-5). The
    trial skill id == the step id, so this keys the per-skill overlay back to its step."""
    by_step: dict[str, dict[str, str]] = {}
    for step in definition.get("steps") or []:
        if not isinstance(step, dict):
            continue
        sid = step.get("id")
        spec = (step.get("config") or {}).get("skill_spec")
        facet = skill_type_and_category(spec)
        if sid and facet:
            by_step[sid] = facet
    return by_step


# ── 0. Public orchestrators ───────────────────────────────────────────────────


def dry_run_for_session(
    spec: dict | None,
    tenant_id: str,
    name: str,
    files: list[tuple[str | None, bytes]],
    expected: tuple[str | None, bytes] | None = None,
    golden_keys: list[str] | None = None,
    golden_tolerance: float | None = None,
) -> dict[str, Any]:
    """End-to-end dry-run for a session's persisted IntakeSpec (the route's one call).

    Resolves the buildable definition (or returns the readiness ``issues`` when the
    build correctly REFUSES on missing params), then runs the sample dry-run. When an
    ``expected`` known-good output is supplied (R-10), the actual terminal frame is
    diffed against it (keyed-tolerant) and the result attached under ``preview.golden``.
    Returns the ``data`` payload the route wraps: ``{ok: False, issues: [...]}`` (not ready) or
    ``{ok: True, per_skill, preview, …}`` — BOTH carry ``healed_row_samples`` (T-2b channel the
    route persists then strips). Pure compute (no request/store) — safe under ``to_thread``."""
    # RC-1: read the sample frame(s) ONCE up front so the op-chain's column refs are grounded
    # (Excel-letters + fuzzy names) against the REAL uploaded header BEFORE the build + the
    # column gate — the dry-run and the build then agree on the column set, instead of the
    # build resolving vs the (possibly empty/stale) sampled columns while the gate checks vs
    # the real frame. The frames are reused by run_dry_run (no double read of a 35MB upload).
    expanded = expand_zip_uploads(files)
    # RC (real-UI composable reconciliation): a reconciliation's golden match is over ALL
    # rows — a 5k slice of the BI side (the real FAF001 export is ~48k rows) turns every
    # dropped invoice's CQT counterpart into a SPURIOUS one-side discrepancy and false-fails
    # the golden LOUD. So for a reconciliation definition read the FULL (still 64MB size-
    # capped) sample; a non-reconciliation dry-run keeps the 5k slice cap unchanged.
    row_cap = dry_run_row_cap(spec)
    frames = read_sample_frames(expanded, row_cap=row_cap)
    header = _frame_union_columns(frames)
    # spec excel-multi-sheet-selection T-6: a chosen non-first sheet's columns ground too.
    header += [c for c in sample_sheet_headers(spec, expanded) if c not in header]
    healed = {"healed_row_samples": frame_row_samples(frames)}  # T-2b: the ROUTE writes these
    resolved = resolve_definition(spec, tenant_id, name, sample_header=header)
    if not resolved.get("ok"):
        return {"ok": False, "issues": list(resolved.get("issues") or []), **healed}
    # A join key that REPEATS on one side makes an outer-join reconciliation fabricate
    # discrepancies (each row of one side compared against EVERY row of the other), so
    # entries that actually MATCH are reported as differences and the report no longer
    # reconciles to either system's own total. Refuse LOUD before running: a plausible-
    # looking but wrong report is worse than none, and ``ok=False`` also stops this dry-run
    # from satisfying the publish gate. The issue names the key, the inflation and the fix.
    from ._intake_join_uniqueness import non_unique_join_key_issues, non_unique_join_keys

    dup_findings = non_unique_join_keys(resolved["definition"], frames)
    if dup_findings:
        return {"ok": False, "issues": non_unique_join_key_issues(dup_findings),
                "join_key_duplicates": dup_findings, **healed}
    # TD-0207: arithmetic on a column the REAL sample holds as text dies mid-chain — refuse
    # it up front, naming the column + the convert step (deterministic, no LLM token needed).
    from ._intake_derive_operand_types import text_arithmetic_derives, text_arithmetic_issues

    text_math = text_arithmetic_derives(resolved["definition"], frames)
    if text_math:
        return {"ok": False, "issues": text_arithmetic_issues(text_math),
                "text_arithmetic": text_math, **healed}
    return {**run_dry_run(
        resolved["definition"], expanded,
        expected=expected, golden_keys=golden_keys, golden_tolerance=golden_tolerance,
        frames=frames, row_cap=row_cap,
    ), **healed}


def run_dry_run(
    definition: dict[str, Any], files: list[tuple[str | None, bytes]],
    expected: tuple[str | None, bytes] | None = None,
    golden_keys: list[str] | None = None,
    golden_tolerance: float | None = None,
    frames: dict[str, "Any"] | None = None,
    row_cap: int | None = None,
    bound_samples: "Any" = None,
) -> dict[str, Any]:
    """R-06 entry: run the CONFIRMED op-chain (``definition``) over the uploaded
    sample ``files`` and return the honest per-skill verdict + per-op preview.

    Steps (all bounded, OQ-3):
      1. read the sample file(s) into row-capped DataFrames (keyed by stem);
      2. map them to per-skill fixture inputs by run-input name;
      3. run ``trial_runner.run_real_trial(mode='A', sample_fixtures=…)`` for the
         base per-skill ``{skill_id, name, status, mode}`` verdict (a
         recording-backed fetch skill honestly shows ``simulated`` — no fetch);
      4. run the CHAINED per-op preview (table after each op) on the SAME sample;
      5. RECONCILE the per-skill verdict with the chained truth — ``run_real_trial``
         runs each skill on a SYNTHESIZED stand-in for its upstream input (it does NOT
         chain), so it can report a false GREEN for a skill whose op only fails on the
         REAL upstream frame (e.g. a join whose key is absent in the actual file). The
         chained pass is the honest oracle (logic ⟂ fetch); its per-op error/simulated
         overrides the base skill status so the verdict never lies.

    R-10: when an ``expected`` known-good output is uploaded, the actual TERMINAL frame
    is diffed against it (keyed-tolerant, ``_intake_golden.compute_golden_diff``) and the
    result is attached under ``preview.golden`` ({match_pct, missing, extra, value_differs,
    …}) — turning the dry-run into an objective golden test. Optional ``golden_keys`` /
    ``golden_tolerance`` override the default (the def's join keys / first column; 0.01).

    Returns ``{ok: True, overall_status, per_skill: [...], preview: {per_op, final,
    truncated, golden?, note?}, matched_inputs: [...]}``. PURE compute (no request/store/IO
    beyond reading the in-memory uploads) so it runs safely under ``asyncio.to_thread``.
    """
    # Lazy import breaks the cycle: the exec lane imports the prep helpers + constants
    # from THIS module at its top level, so we import it here (function scope) instead.
    from ._intake_dry_run_exec import run_chained_preview
    from services.runtime.ai.trial_runner import run_real_trial

    # Expand .zip uploads ONCE here so we can surface the EXTRACTED member names to the FE
    # (OQ-1 — the user sees what a zip unpacked to, not just the .zip chip). The list is all
    # plain files afterwards, so read_sample_frames' own expand pass is a no-op (no zip left).
    expanded = expand_zip_uploads(files) if bound_samples is None else files
    sample_files = [Path(n or "upload").name for n, _ in expanded]
    # RC-1: ``frames`` is read ONCE in ``dry_run_for_session`` (so the op-chain is grounded
    # vs the real header before the build) and threaded in here to avoid a second parse of a
    # large upload. A direct caller (tests) may omit it → read here as before.
    if frames is None and bound_samples is not None:
        frames = bound_samples.frames_by_source
    elif frames is None:
        frames = read_sample_frames(expanded)
    if bound_samples is None:
        fixtures, matched = build_sample_fixtures(
            definition, frames, raw_files=expanded, row_cap=row_cap,
        )
        template_files = template_files_for_samples(definition, expanded)
        standin_outputs = None
    else:
        fixtures = bound_samples.fixtures
        matched = bound_samples.matched_inputs
        template_files = bound_samples.template_files
        standin_outputs = bound_samples.standin_outputs
    proposal, graph = definition_to_proposal_and_graph(definition)

    # 3. Base per-skill verdict — the SAME honest runner the trial lane uses.
    trial = run_real_trial(proposal, graph, mode="A", sample_fixtures=fixtures)
    if not trial.get("ok"):
        raise HTTPException(
            422, {"error": trial.get("error", "DRY_RUN_FAILED"),
                  "detail": "Không chạy thử được op-chain trên dữ liệu mẫu"},
        )
    # ADDITIVE R-5: surface each step's org facet (Tổ = skill_type, Phòng = category)
    # on its per-skill row so the preview card can show persona · Tổ · Phòng before
    # /confirm. Keyed by step id (== trial skill id); a step without a skill_type simply
    # contributes no chips (backward-compatible — the keys are absent, not null).
    facet_by_step = _skill_type_facet_by_step(definition)
    per_skill = [
        {"skill_id": r.get("skill_id"), "name": r.get("skill_name"),
         "status": r.get("status"), "mode": r.get("mode"),
         **facet_by_step.get(r.get("skill_id"), {}),
         **({"error": r["error"]} if r.get("error") else {})}
        for r in (trial["data"].get("results") or [])
    ]

    # 4. The per-op intermediate preview (the cross-skill chained pass — the oracle).
    #    The raw frames are passed so an upload can STAND IN for a fetched/produced
    #    source (logic ⟂ fetch): the user verifies the transform logic on a sample for
    #    the fetched table BEFORE teaching the expensive browser-download.
    preview = run_chained_preview(
        definition, fixtures, frames,
        template_files=template_files,
        row_cap=row_cap,
        standin_outputs=standin_outputs,
    )

    # 5. Reconcile: overlay the chained per-op truth onto the per-skill verdict so a
    #    false green (synthesized-fixture pass) becomes the real error/simulated.
    _reconcile_per_skill(per_skill, preview["per_op"])
    overall = _overall_status(per_skill)

    # 6. R-10 golden-fixture diff (optional): the ``final_frame`` handle threaded out of
    #    the chained pass is diffed against the uploaded expected output. STRIP the raw
    #    frame from the payload first (a DataFrame is not JSON-safe — only ``final`` goes
    #    over the wire); attach ``preview.golden`` when an expected output was supplied.
    final_frame = preview.pop("final_frame", None)
    if expected is not None:
        preview["golden"] = _compute_golden(
            definition, final_frame, expected,
            golden_keys=golden_keys, golden_tolerance=golden_tolerance,
        )

    # P0-A: surface the column-fidelity check on the REAL sampled header so the user sees
    # WHICH columns the chain references that the uploaded file does not have (the dry-run
    # is where the real header is known). The per-op errors below ALSO show the crash, but
    # naming the phantom columns up-front is the actionable signal.
    out: dict[str, Any] = {
        "ok": True,
        "overall_status": overall,
        "per_skill": per_skill,
        "preview": preview,
        "matched_inputs": matched,
        # OQ-1: the actual sample files processed (a .zip is shown as its extracted members).
        "sample_files": sample_files,
    }
    missing_columns = _unresolved_sample_columns(definition, frames)
    if missing_columns:
        out["missing_columns"] = missing_columns
    # TD-0174: footer rows the shared excel reader trimmed per sample (additive, absent
    # when nothing was cut) — a heuristic trim must be visible, not only logged.
    trimmed = frame_trimmed_rows(frames)
    if trimmed:
        out["trimmed_rows"] = trimmed
    # P0-D: lift the auto-bound source mappings (a lone sample stood in for a lone
    # fetch-producer output) to the top level so the user sees WHICH upload fed the fetch
    # table — not a silent bind. (Also present under ``preview.bound_sources``.)
    bound_sources = preview.get("bound_sources")
    if bound_sources:
        out["bound_sources"] = bound_sources
    return out


def _compute_golden(
    definition: dict[str, Any],
    final_frame: "Any",
    expected: tuple[str | None, bytes],
    golden_keys: list[str] | None,
    golden_tolerance: float | None,
) -> dict[str, Any]:
    """R-10: diff the actual terminal frame vs the uploaded EXPECTED output. Reads the
    expected file the SAME bounded/sanitized way the samples are read (row/size caps,
    ext allowlist), then keyed-tolerant diffs via ``_intake_golden``. A read error → an
    honest ``key_error`` result (never a silent pass). The default key columns are the
    def's join keys / the first column (the user may override via ``golden_keys``)."""
    from ._intake_golden import compute_golden_diff

    raw_name, content = expected
    # RZ-05: the expected output may be a .zip wrapping exactly one tabular file.
    raw_name, content = expand_zip_single(raw_name, content)
    filename = sanitize_sample_filename(raw_name)  # 400 on traversal/hidden/bad-ext
    if len(content) > DRY_RUN_MAX_FILE_SIZE:
        raise HTTPException(
            413,
            {"error": "FILE_TOO_LARGE",
             "detail": f"File kết quả mong muốn '{filename}' vượt giới hạn 64MB"},
        )
    expected_frame = _read_capped_frame(filename, content)
    return compute_golden_diff(
        final_frame, expected_frame,
        definition=definition, keys=golden_keys, tolerance=golden_tolerance,
    )


def _reconcile_per_skill(per_skill: list[dict], per_op: list[dict]) -> None:
    """Overlay the chained per-op truth onto each skill's verdict IN PLACE. A skill
    that errored on a REAL chained op becomes ``error`` (with that op's precise message);
    one whose fetch was simulated becomes ``simulated``. A chained op that ran is
    authoritative over the synthesized-fixture base verdict (which never chains)."""
    by_skill: dict[str, list[dict]] = {}
    for op in per_op:
        by_skill.setdefault(op.get("skill_id"), []).append(op)
    for skill in per_skill:
        ops = by_skill.get(skill.get("skill_id"))
        if not ops:
            continue  # skill the chained pass didn't reach (downstream of a stop) — keep base
        err = next((o for o in ops if o.get("status") == "error"), None)
        if err is not None:
            skill["status"] = "error"
            skill["error"] = err.get("error") or "EXEC_ERROR"
            continue
        if any(o.get("status") == "simulated" for o in ops):
            skill["status"] = "simulated"
            skill["mode"] = "simulated"
            continue
        # Every chained op for this skill ran cleanly → an honest real pass.
        if all(o.get("status") == "ok" for o in ops):
            skill["status"] = "pass"
            skill["mode"] = "executed"


def _overall_status(per_skill: list[dict]) -> str:
    """Honest roll-up over the reconciled per-skill verdict (mirrors the trial runner's
    gate roll-up): any error/fail → ``fail``; any simulated → ``simulated``; all pass →
    ``pass``; else ``partial``."""
    statuses = [a.get("status") for a in per_skill]
    if any(s in ("fail", "error") for s in statuses):
        return "fail"
    if any(s == "simulated" for s in statuses):
        return "simulated"
    if statuses and all(s == "pass" for s in statuses):
        return "pass"
    return "partial"
