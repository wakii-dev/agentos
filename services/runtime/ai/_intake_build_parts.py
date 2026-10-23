"""Private constructor helpers for the deterministic intake builder.

Split out of ``intake_builder.py`` to keep that public module under the 500-LOC code
guardrail (mirrors the ``intake_schema.py`` / ``intake_schema_defs.py`` split). This
module is the pure, deterministic SKILL/OP/NODE factories the builder assembles; the
ORCHESTRATION (which sources/transforms/output to build + the wiring + the contract
gate) + the public API (``build_from_mapped``) live in ``intake_builder.py``. Import
from THERE, not from this private companion.

Deterministic, no I/O. Every factory returns plain JSON-able dicts (skill_specs,
graph nodes, sessions) — no pandas, no registry calls, no LLM.
"""
from __future__ import annotations

import re
from typing import Any, Callable

from services.runtime.report_delivery.capabilities import (
    default_format_for_channel,
    normalize_report_format,
)

from ._intake_personas import persona_name
from ._intake_filter_rules import (
    filter_rules as _filter_rules,  # re-export: a back-compat alias for existing callers
    filter_rules_or_issue,  # re-export: existing test imports it from this module
)

# ── Primitive constants (kept in lock-step with the live registries via the
# intake_schema SoT) ──────────────────────────────────────────────────────────────

#: A not-yet-taught recording sentinel prefix (lock-step with
#: ``spec_inputs._REC_PENDING_PREFIX`` / ``operation_synthesizer._REC_PENDING_PREFIX``).
#: A portal-source fetch op starts pending; a later teach binds the real recording.
_REC_PENDING_PREFIX = "rec_pending"
_RECORDING_ACCESS_METHOD = "browser_recording"
_DOCUMENT_CUES = ("tài liệu", "document", "pdf", "docx", "markdown", "html", "đọc nguyên văn")


def _is_document_source(source: dict[str, Any]) -> bool:
    explicit = str(source.get("content_kind") or "").strip().lower()
    if explicit:
        return explicit == "document"
    text = f"{source.get('name') or ''} {source.get('description') or ''} {source.get('match') or ''}".lower()
    return any(cue in text for cue in _DOCUMENT_CUES)

#: code_gen OFF by default — the builder only emits declared, registered ops. The SINGLE
#: definition now lives in ``_skill_factory`` (shared with the classic op→skill composer,
#: teams-wizard-coherence P2b); aliased here so existing importers (``_intake_build_transforms``)
#: keep reading ``_NO_CODE_GEN`` from this module unchanged.
from ._skill_factory import NO_CODE_GEN as _NO_CODE_GEN  # noqa: E402


def slugify(text: str, *, fallback: str) -> str:
    """Stable ASCII lower-snake id from a (possibly Vietnamese) name; deterministic +
    idempotent (strip diacritics, collapse non-word runs). Empty → ``fallback`` (every
    graph key / skill_id must be a unique, non-empty string)."""
    import unicodedata

    norm = unicodedata.normalize("NFKD", str(text or ""))
    ascii_only = norm.encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", ascii_only).strip("_").lower()
    return slug or fallback


def confirmed_refs(mapped: list[dict[str, Any]]) -> set[str]:
    """Element refs (``sources[i]`` / ``transforms[i]``) the user CONFIRMED as buildable.
    An ``unknown`` entry is a map-or-refuse seed (Phase 6) → NOT confirmed; only
    ``unknown == False`` entries enter the build."""
    refs: set[str] = set()
    for m in mapped or []:
        if not isinstance(m, dict):
            continue
        ref = m.get("element_ref")
        if ref and not m.get("unknown"):
            refs.add(str(ref))
    return refs


# ── Source building (R-02) ──────────────────────────────────────────────────────


def build_portal_skill(
    index: int, source: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """A PORTAL input source → (skill_spec, node, session).

    The skill's ``fetch`` op replays a browser recording; ``recording_id`` is the
    ``rec_pending_<skill>`` sentinel until taught (honest "Cần dạy" — a pending recording
    is NOT a build-hard issue, so the build succeeds; a later teach binds the real one).
    A session is DECLARED so the gate's UNDECLARED_SESSION never trips for the replay."""
    name = str(source.get("name") or f"source {index}")
    skill_id = slugify(name, fallback=f"src_portal_{index}")
    out_name = f"{skill_id}_data"
    recording_id = f"{_REC_PENDING_PREFIX}_{skill_id}"
    source_key = str(source.get("source_key") or source.get("key") or skill_id)
    target_url = source.get("target_url") or source.get("url")
    persona = persona_name("fetch", context=name)
    spec = {
        "skill_id": skill_id,
        "name": persona,
        "skill_type": "fetch",
        "mission": f"Đăng nhập cổng '{name}' (dạy 1 lần) và tải dữ liệu.",
        "inputs": [],
        "outputs": [{"name": out_name, "type": "table"}],
        "operations": [{
            "id": f"op_fetch_{skill_id}",
            "kind": "fetch",
            "params": {
                "source": "recording",
                "access_method": _RECORDING_ACCESS_METHOD,
                "recording_id": recording_id,
                "source_key": source_key,
                **({"target_url": str(target_url)} if target_url else {}),
            },
        }],
        "acceptance_criteria": [],
        "code_gen": dict(_NO_CODE_GEN),
        "version": 1,
    }
    node = {"id": skill_id, "data": {"label": persona, "desc": name}, "type": "fetch"}
    session = {
        "source_system": "browser_recording",
        "kind": "browser_replay",
        "skill_id": skill_id,
        "recording_id": recording_id,
        "pending": True,
        "source_key": source_key,
    }
    if target_url:
        session["target_url"] = str(target_url)
    return spec, node, session


def build_ingest_skill(
    index: int, source: dict[str, Any], *, sheet_suffix: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """A FILE / FOLDER input source → a WIRED ingest skill (skill_spec, node).

    R-02 option (b): the upload binds to this ingest skill's input (a run-level UPLOAD
    surfaced on the run form via ``${ref}``) and its identity-pass-through output is
    ``${ref}``'d into the consuming transform — so the upload is an INPUT to a real,
    edge-wired step, never a standalone/orphan receiver. ``file`` → one ``table``;
    ``folder`` → ``file[]``. ``accept`` carries the source's glob for the run form.

    WHY a wired ingest node (not R-02 option a — direct bind): when an upload co-feeds a
    transform ALONGSIDE another producer (portal-output + file → join), the consumer has
    exactly one spec'd dependency with one output, which trips
    ``spec_workflow._wire_inputs``'s name-divergence heuristic (it mis-binds the upload to
    that single upstream output). A dedicated ingest node fans the consumer in from ≥2
    producers so the heuristic never fires + every input resolves by convention."""
    name = str(source.get("name") or f"file {index}")
    base_id = slugify(name, fallback=f"file_{index}")
    upload_name = f"{base_id}_upload"   # the run-form upload field name
    # ``sheet_suffix`` (spec excel-multi-sheet-selection OQ-1): one ingest skill per chosen
    # sheet of ONE workbook — distinct skill/output ids, the SAME run-form upload.
    skill_id = f"{base_id}_{slugify(sheet_suffix, fallback='sheet')}" if sheet_suffix else base_id
    label = f"{name} · {sheet_suffix}" if sheet_suffix else name
    out_name = f"{skill_id}_data"        # the ingest output the consumer ${ref}'s
    is_folder = source.get("kind") == "folder"
    is_document = _is_document_source(source)
    upload_type = "file[]" if is_folder else ("document" if is_document else "table")

    # Render facets (required/description/accept) are read by spec_workflow.derive_run_inputs
    # and surfaced onto the run form (accept → FileDrop extension filter). The skill_spec
    # schema explicitly allows these input facets (see skill_spec.schema.json inputs items).
    upload_decl: dict[str, Any] = {
        "name": upload_name,
        "type": upload_type,
        "source": "upload",
        "required": True,
        "description": str(source.get("description") or name),
    }
    match = source.get("match")
    if isinstance(match, str) and match.strip():
        upload_decl["accept"] = match.strip()

    # Identity pass-through: concat the upload's part(s) into one table. A single file
    # is a concat of one frame (a `transform` with empty `rules` is schema-invalid),
    # a folder concats its like-shaped parts.
    op = (
        {"id": f"op_fetch_{skill_id}", "kind": "fetch",
         "params": {"source": "upload", "name": upload_name, "content_kind": "document"}}
        if is_document else
        {"id": f"op_ingest_{skill_id}", "kind": "merge",
         "input_ref": upload_name, "params": {"mode": "concat"}}
    )

    persona = persona_name("form_upload", context=label)
    spec = {
        "skill_id": skill_id,
        "name": persona,
        "skill_type": "form_upload",
        "mission": f"Nhận tệp '{label}' do người dùng tải lên.",
        "inputs": [upload_decl],
        "outputs": [{"name": out_name, "type": "document" if is_document else "table"}],
        "operations": [op],
        "acceptance_criteria": [],
        "code_gen": dict(_NO_CODE_GEN),
        "version": 1,
    }
    node = {"id": skill_id, "data": {"label": persona, "desc": label}, "type": "form_upload"}
    return spec, node


def build_api_skill(
    index: int, source: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    """An API input source → (skill_spec, node). Mirrors :func:`build_portal_skill` but the
    ``fetch`` op uses ``source="api"``. The user configures url/method/auth via the
    fetch-config route (the secret rides the vault; the spec carries only
    ``auth.secret_ref``). The url may start EMPTY (filled after build via fetch-config);
    an empty url is NOT caught by a build/validate gate today — it fails at RUN time when
    ``api_fetch.ssrf_check_url`` raises "URL trống". Run-time data is threaded by
    ``activities.api_fetch.resolve_api_fetch_data`` (SSRF-pinned + auth-injected)."""
    name = str(source.get("name") or f"api {index}")
    skill_id = slugify(name, fallback=f"src_api_{index}")
    out_name = f"{skill_id}_data"
    persona = persona_name("fetch", context=name)
    is_document = _is_document_source(source)
    source_url = str(source.get("url") or "").strip()
    url_input_name = f"{skill_id}_url"
    params: dict[str, Any] = (
        {"source": "url", "url": source_url or f"${{{url_input_name}}}", "content_kind": "document"}
        if is_document else
        {"source": "api", "url": source_url, "method": "GET"}
    )
    inputs = ([{
        "name": url_input_name, "type": "string", "source": "user",
        "required": True, "format": "uri",
        "description": f"URL HTTPS công khai của tài liệu '{name}'",
    }] if is_document and not source_url else [])
    spec = {
        "skill_id": skill_id,
        "name": persona,
        "skill_type": "fetch",
        "mission": f"Gọi API '{name}' để lấy dữ liệu.",
        "inputs": inputs,
        "outputs": [{"name": out_name, "type": "document" if is_document else "table"}],
        "operations": [{
            "id": f"op_fetch_{skill_id}",
            "kind": "fetch",
            "params": params,
        }],
        "acceptance_criteria": [],
        "code_gen": dict(_NO_CODE_GEN),
        "version": 1,
    }
    node = {"id": skill_id, "data": {"label": persona, "desc": name}, "type": "fetch"}
    return spec, node


# ── Output building (R-02) ───────────────────────────────────────────────────────


def _report_format(output: dict[str, Any]) -> str:
    """Preserve the requested format for the proposal-time resolution surface.

    Missing format takes the default for the output's CHANNEL (``xlsx`` for a download or
    no channel — the established default; a channel-compatible one for ``inline``). An
    explicit value — known, unknown or channel-incompatible — is preserved as-is so it
    stays visible for the shared validator and user resolution surface.
    """
    return normalize_report_format(
        output.get("format"), default=default_format_for_channel(output.get("channel")),
    )


def _output_template(output: dict[str, Any]) -> dict[str, str] | None:
    """``output.template {source, sheet}`` → the deliverable template naming the source's
    run-form upload field (spec excel-multi-sheet-selection R-9/R-14) — the same
    ``<slug>_upload`` name :func:`build_ingest_skill` gives that source."""
    raw = output.get("template")
    if not isinstance(raw, dict):
        return None
    source, sheet = raw.get("source"), raw.get("sheet")
    if not (isinstance(source, str) and source.strip() and isinstance(sheet, str) and sheet.strip()):
        return None
    return {"input": f"{slugify(source.strip(), fallback='file')}_upload", "sheet": sheet.strip()}


def build_report_skill(
    outputs: list[dict[str, Any]], input_ref: str
) -> tuple[dict[str, Any], dict[str, Any]]:
    """The SINGLE OUTPUT deliverable → one ``report`` skill consuming ``input_ref`` (the
    terminal transform output). An explicit ``output.columns`` is preserved as the report
    projection; when omitted the report keeps every terminal column for backward compatibility.

    Back-compat shim: this is the SINGLE-output factory (skill_id ``report_output``,
    op/output ``report_file``). When the intake declares MULTIPLE outputs the orchestrator
    calls :func:`build_report_skill_for` per output instead — see that factory + the
    Pass-3 fan-out in ``intake_builder``. A 1-output build is byte-identical to before."""
    first = outputs[0] if outputs else {}
    return build_report_skill_for(first, input_ref, index=None)


def build_report_skill_for(
    output: dict[str, Any], input_ref: str, *, index: int | None,
    input_type: str = "table",
) -> tuple[dict[str, Any], dict[str, Any]]:
    """ONE OUTPUT deliverable → ONE ``report`` skill consuming ``input_ref`` (the terminal
    transform output) and writing a DISTINCT filename — the multi-output (e.g. ALEPAY's 7
    files) per-deliverable factory. Deterministic.

    ``index`` selects the id scheme so multiple report skills never collide AND a SINGLE
    output stays byte-identical to the pre-multi-output build:

      * ``index is None`` (the lone/back-compat output) → skill_id/node ``report_output``,
        op/output ``report_file`` (the historic ids the existing tests + callers expect).
      * ``index`` is an int (≥0, the i-th of N outputs) → skill_id/node ``report_output_<i>``,
        op/output ``report_file_<i>`` so each is a unique, schema-valid graph key.

    Each report has exactly ONE input (``input_ref`` = the terminal transform output) and
    ONE incoming edge from the terminal node (a fan-out: the terminal feeds every report),
    so no report is ever an orphan and the contract gate's UNRESOLVED_REF never trips.

    The file name is the output's slugified name + its (schema-normalized) format
    extension — DISTINCT per output as long as the declared names differ (the extractor
    gives each ALEPAY deliverable its own name); a ``_<i>`` disambiguator is appended for a
    multi-output build so two same-named/blank outputs still get distinct files."""
    out_name = slugify(str(output.get("name") or "report"), fallback="report")
    template = _output_template(output)
    fmt = "xlsx" if template else _report_format(output)
    if index is None:
        skill_id = "report_output"
        op_id = "report_file"
        filename = str(output.get("filename") or f"{out_name}.{fmt}")
    else:
        skill_id = f"report_output_{index}"
        op_id = f"report_file_{index}"
        # Append the index so two outputs with the same (or blank) declared name still
        # produce DISTINCT files (the per-deliverable distinct-filename invariant).
        filename = str(output.get("filename") or f"{out_name}_{index}.{fmt}")
    deliverable = str(output.get("name") or "Báo cáo")
    persona = persona_name("report", op_kind="report", context=deliverable)
    language = "en" if output.get("language") == "en" else "vi"
    if output.get("implicit_extraction_default"):
        report_params: dict[str, Any] = {
            "deliverables": [
                {"channel": "inline", "format": "text"},
                {"channel": "download", "format": "pdf", "filename": "report.pdf"},
            ],
            "language": language,
        }
    else:
        channel = str(output.get("channel") or ("inline" if fmt in ("text", "md") else "download"))
        report_params = {
            "deliverables": [{
                "channel": channel, "format": fmt,
                **({"filename": filename} if channel == "download" else {}),
                **({"template": template} if template and channel == "download" else {}),
            }],
            "language": language,
        }
    selected, column_map = _output_projection(output.get("columns"))
    if selected:
        report_params["columns"] = selected
    if column_map:
        report_params["column_map"] = column_map

    spec = {
        "skill_id": skill_id,
        "name": persona,
        "skill_type": "report",
        "mission": str(output.get("description") or f"Xuất báo cáo '{deliverable}'."),
        "inputs": [{"name": input_ref, "type": input_type, "source": "skill"}],
        "outputs": [{"name": op_id, "type": "table"}],
        "operations": [{
            "id": op_id,
            "kind": "report",
            "input_ref": input_ref,
            "params": report_params,
        }],
        "acceptance_criteria": [],
        "code_gen": dict(_NO_CODE_GEN),
        "version": 1,
    }
    node = {"id": skill_id, "data": {"label": persona, "desc": deliverable}, "type": "report"}
    return spec, node


def build_report_skills(
    outputs: list[dict[str, Any]],
    input_ref: str,
    terminal_node: str | None = None,
    *,
    ref_for: "Callable[[dict[str, Any]], tuple[str | None, str | None]] | None" = None,
    input_type: str = "table",
) -> list[tuple[dict[str, Any], dict[str, Any], str | None]]:
    """The OUTPUT deliverable(s) → ONE ``report`` skill PER declared output. Returns
    ``[(spec, node, producer_node), …]`` in declared order — ``producer_node`` is the node
    the CALLER must wire the incoming edge FROM (so a per-output ``from_ref`` routes the edge
    to the RIGHT producer, not always the terminal). Deterministic.

    Routing (intake-dag-wiring, output branch):
      * ``ref_for`` ABSENT (analysis lane / ALEPAY fan-out) → every report reads ``input_ref``
        (the terminal transform output), wired from ``terminal_node`` — byte-identical to the
        historic single-terminal fan-out.
      * ``ref_for`` PRESENT (intake lane) → returns ``(ref, node)`` from each output's
        resolved ``from_ref`` (or ``(None, None)`` to fall back to the terminal). This lets a
        MAIN "summary BY X" report read the aggregate step while a side-branch QC report reads
        the QC step — without it both collapse onto the last transform and the main report
        comes out EMPTY.

    Back-compat: a SINGLE output uses ``index=None`` ⇒ the historic ``report_output`` /
    ``report_file`` ids (byte-identical to before); N outputs become ``report_output_<i>``.
    Non-dict outputs are skipped (defensive). Every report has exactly one incoming edge (its
    producer), never an orphan."""
    valid = [o for o in outputs if isinstance(o, dict)]
    single = len(valid) == 1
    result: list[tuple[dict[str, Any], dict[str, Any], str | None]] = []
    for i, out in enumerate(valid):
        ref, src_node = input_ref, terminal_node
        if ref_for is not None:
            r, n = ref_for(out)
            if r:  # a resolved per-output producer overrides the terminal default
                ref, src_node = r, n
        spec, node = build_report_skill_for(
            out, ref, index=None if single else i, input_type=input_type,
        )
        result.append((spec, node, src_node))
    return result


# ── Transform group re-export (back-compat) ──────────────────────────────────────
# The TRANSFORM factories moved to ``_intake_build_transforms.py`` (this module under
# the 500-LOC guardrail). Re-export them HERE, at the module END, so every existing
# importer — ``intake_builder`` (``build_transform_skill``) + the tests
# (``_build_transform_op``) — keeps working UNCHANGED. Importing at the END (after
# ``_NO_CODE_GEN`` and every factory above are already bound) keeps the import direction
# one-way new→parts and avoids a circular import (``_intake_build_transforms`` imports
# ``_NO_CODE_GEN`` from this already-populated module namespace).
from ._intake_build_transforms import (  # noqa: E402  (deliberate end-of-module re-export)
    build_transform_skill,
    _build_transform_op,
    transform_param_issues,
    transform_param_op_issues,
    _as_list,
    _normalize_derivations,
    _normalize_aggregations,
    _OP_KIND_TO_SKILL_TYPE,
)

def _output_projection(columns: Any) -> tuple[list[str], list[dict[str, Any]]]:
    """``output.columns`` → ``(ordered names, report column_map)``. A plain string selects a
    column as-is; ``{name, from|value|row_number}`` builds it at the report (rename / constant /
    running number — the deliverable's own schema, e.g. ``Mã nhân viên`` ← ``Inside Thuốc``)."""
    names: list[str] = []
    column_map: list[dict[str, Any]] = []
    for c in columns if isinstance(columns, (list, tuple)) else []:
        name = (c.get("name") or c.get("as")) if isinstance(c, dict) else c
        if not isinstance(name, str) or not name.strip() or name.strip() in names:
            continue
        names.append(name.strip())
        source = next((k for k in ("from", "value", "row_number") if isinstance(c, dict) and k in c), None)
        if source is not None:
            words = c.get("map") if source == "from" else None  # value wording (report step)
            column_map.append({"as": name.strip(), source: c[source],
                               **({"map": words} if words else {})})
    return names, column_map


__all__ = [
    "slugify",
    "confirmed_refs",
    "build_portal_skill",
    "build_ingest_skill",
    "build_api_skill",
    "build_transform_skill",
    "transform_param_issues",
    "transform_param_op_issues",
    "build_report_skill",
    "build_report_skill_for",
    "build_report_skills",
    # Back-compat re-exports (facade): existing callers + tests import these FROM this
    # module — keep them re-exported (do not delete) so those imports stay unchanged.
    "_filter_rules",
    "filter_rules_or_issue",
    "_build_transform_op",
    "_as_list",
    "_normalize_derivations",
    "_normalize_aggregations",
    "_OP_KIND_TO_SKILL_TYPE",
]
