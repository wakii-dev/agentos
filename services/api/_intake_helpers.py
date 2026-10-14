"""Non-endpoint helpers for the structured-intake door (routes_intake).

Source-text resolution (session fallback + doc re-parse), the R-04 readiness
checklist re-validation, and the Issue-1 user-facing readiness scrub live here so
``routes_intake.py`` stays the thin endpoint lane under the 400-LOC guardrail
(mirrors ``_teams_session`` / ``_teams_contract`` splitting ``routes_teams``).
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger("agentops.api.routes_intake")


def user_facing_readiness(readiness: Any) -> Any:
    """Issue-1 boundary scrub: strip the TECHNICAL ``where`` (step/op/agent id path, e.g.
    ``step:transform_2_reconcile:op:op_rec``) off each structured readiness issue BEFORE it
    reaches the FE — the IntakePanel appends ``(where)`` to the friendly message, which would
    re-leak the very op/agent ids the contract validator humanized away. The friendly
    ``message`` already locates the step in plain Vietnamese; the technical ``where`` is
    folded onto ``detail`` so devs keep the locator (logs / a dev panel). Plain-string issues
    (mapper/builder lanes) pass through unchanged (they carry no ``where``). Returns a NEW
    dict — never mutates the input (the persisted SoT scrub must be deterministic)."""
    if not isinstance(readiness, dict):
        return readiness
    issues = readiness.get("issues")
    if not isinstance(issues, list):
        return readiness
    scrubbed: list[Any] = []
    for issue in issues:
        if not isinstance(issue, dict):
            scrubbed.append(issue)  # a plain friendly string — no where to leak
            continue
        row = dict(issue)
        where = row.pop("where", None)
        if where:
            existing = str(row.get("detail") or "").strip()
            row["detail"] = f"{existing} [{where}]".strip() if existing else f"[{where}]"
        scrubbed.append(row)
    out = dict(readiness)
    out["issues"] = scrubbed
    # ``blocking`` mirrors a subset of ``issues`` — scrub it the same way for consistency.
    blocking = readiness.get("blocking")
    if isinstance(blocking, list):
        out["blocking"] = [
            {k: v for k, v in b.items() if k != "where"} if isinstance(b, dict) else b
            for b in blocking
        ]
    return out


@dataclass(frozen=True)
class SessionSource:
    """Resolved raw source plus bounded provenance for intake persistence."""

    text: str
    mode: str
    fallback_reason: str | None = None

    def provenance(self) -> dict[str, str | None]:
        return {"mode": self.mode, "fallback_reason": self.fallback_reason}


def resolve_session_source(sess: dict) -> SessionSource:
    """The intake source text already on the session — the typed description
    captured by ``from-requirement`` and/or the uploaded requirement doc. Lets a
    user run intake on an already-uploaded requirement without re-sending it.

    Durable storage is authoritative.  The pod-local path is tried only for old
    sessions/backends, then the existing analysis-summary UX fallback remains.
    """
    parts: list[str] = []
    typed = sess.get("typed_description")
    typed_text = typed.strip() if isinstance(typed, str) else ""
    if typed_text:
        parts.append(typed_text)

    legacy_path = sess.get("uploaded_file_path")
    raw_filename = sess.get("uploaded_file_name")
    if not raw_filename and isinstance(legacy_path, str) and legacy_path.strip():
        raw_filename = legacy_path
    from .teams_storage import teams_sanitize_filename

    filename = teams_sanitize_filename(raw_filename)
    if filename in {"", ".", ".."} or filename.startswith("."):
        filename = ""

    doc_text = ""
    has_upload = bool(filename or (isinstance(legacy_path, str) and legacy_path.strip()))
    if filename:
        from .teams_storage import TeamsFileStorage
        from services.runtime.onboarding.doc_parser import parse_document_bytes

        try:
            content = TeamsFileStorage().get(
                str(sess.get("tenant_id") or ""),
                str(sess.get("session_id") or ""),
                filename,
            )
            if content is not None:
                result = parse_document_bytes(content, filename)
                if result.get("ok"):
                    doc_text = flatten_doc_content(result.get("content"))
        except Exception:  # noqa: BLE001 - source fallback is the route boundary
            # Storage/client/parser failures all follow the same UX contract below:
            # try the legacy source, then warn + fall back without returning 500.
            doc_text = ""

    # Legacy/local compatibility.  This also covers a durable read that failed
    # while the original local-backend object remains available.
    if not doc_text:
        doc_text = parse_uploaded_doc(legacy_path)
    if doc_text:
        parts.append(doc_text)

    fallback_reason = None
    if has_upload and not doc_text:
        fallback_reason = "uploaded_document_unavailable"
        logger.warning(
            "intake source document unavailable; falling back to remaining source "
            "tenant_id=%s session_id=%s filename=%s reason=%s",
            sess.get("tenant_id"), sess.get("session_id"), filename or "unknown",
            fallback_reason,
        )
        from .intake_source_metrics import record_intake_source_fallback
        record_intake_source_fallback(fallback_reason)

    if parts:
        mode = "typed_and_uploaded" if typed_text and doc_text else (
            "uploaded_document" if doc_text else "typed_description"
        )
        return SessionSource("\n\n".join(parts), mode, fallback_reason)

    # Fall back to the analysis goal/description if neither raw text was kept.
    summary = ""
    if not parts:
        analysis = sess.get("analysis")
        if isinstance(analysis, dict):
            for key in ("goal", "description", "summary"):
                val = analysis.get(key)
                if isinstance(val, str) and val.strip():
                    summary = val.strip()
                    break
    return SessionSource(summary, "analysis_summary_fallback", fallback_reason)


def session_source_text(sess: dict) -> str:
    """Backward-compatible string-only source resolver."""
    return resolve_session_source(sess).text


def parse_uploaded_doc(file_path: object) -> str:
    """Re-parse the session's uploaded requirement doc (docx/pdf) into text.

    Best-effort fallback: a missing/unreadable/unparsable file degrades to ``""``
    (the caller then falls back to typed text / the analysis summary) — a stale
    upload path must never 500 the intake run. The path comes from the session
    store (set by ``from-requirement`` AFTER its own filename sanitization), not
    raw user input."""
    if not isinstance(file_path, str) or not file_path.strip():
        return ""
    try:
        from services.runtime.onboarding.doc_parser import parse_document

        result = parse_document(file_path)
    except Exception:  # noqa: BLE001 - fallback text source only; never break intake
        logger.warning("intake: could not re-parse uploaded doc %s", file_path, exc_info=True)
        return ""
    if not result.get("ok"):
        logger.info("intake: uploaded doc %s did not parse (%s)", file_path, result.get("error"))
        return ""
    return flatten_doc_content(result.get("content"))


def flatten_doc_content(content: object) -> str:
    """Combine a parsed doc's paragraph ``text`` + flattened ``tables`` into ONE
    analysis string. SHARED by every doc-consuming lane (intake ``parse_uploaded_doc``
    AND the analysis lane ``routes_teams.create_from_requirement``) so BOTH always see
    table content.

    CRITICAL: most real BRDs put the actual process steps / data in a TABLE (e.g.
    FAF001's 7-step "Bước | Hành Động | Chi Tiết | Output", or a doc whose entire body
    is one table). ``doc_parser`` extracts those into ``content.tables`` but the
    paragraph-only ``content.text`` DROPS them — leaving a near-empty string that scores
    grounded-confidence 0 while the LLM still emits a plausible-looking formula (a
    dangerous false pass). Flattening here makes every lane read every cell. Generic for
    any format/UC — no per-file handling. Non-dict content degrades to ``""``."""
    if not isinstance(content, dict):
        return ""
    text = str(content.get("text") or "").strip()
    table_text = _render_doc_tables(content.get("tables"))
    if table_text:
        return f"{text}\n\n{table_text}".strip() if text else table_text
    return text


def _render_doc_tables(tables: object) -> str:
    """Flatten extracted doc tables (``list[table][row][cell]``) into pipe-delimited
    text rows the LLM can read. Empty/whitespace rows are skipped; non-list shapes
    degrade to ``""`` (never raise — this rides the best-effort intake text path).

    P0-C / hole #6: a pure COLUMN-LEGEND / data-dictionary table (the BRD's OUTPUT-schema
    table mapping single A–L letters to different names than the INPUT positions — e.g.
    ``A=MAP, B=Tỉnh/Thành…``) is SKIPPED. Injecting it CONTRADICTED the authoritative
    process-steps table (which uses INPUT positions ``AF=Ký hiệu HĐ``) and MIS-GROUNDED the
    LLM into emitting the wrong column letters. The PROCESS-STEPS table (the one that fixed
    the original 1-vague-op collapse) is KEPT — only the legend is dropped."""
    if not isinstance(tables, list):
        return ""
    blocks: list[str] = []
    for table in tables:
        if not isinstance(table, list):
            continue
        if _is_column_legend_table(table):
            # The contradictory output-schema legend (A–L → names) — do NOT inject it.
            continue
        rows: list[str] = []
        for row in table:
            if not isinstance(row, list):
                continue
            cells = [str(c).strip().replace("\n", " ") for c in row]
            if any(cells):
                rows.append(" | ".join(cells))
        if rows:
            blocks.append("\n".join(rows))
    return "\n\n".join(blocks)


#: Header-cell tokens that mark a pure column-legend / data-dictionary table (the
#: contradictory OUTPUT-schema table) — normalized (lower, diacritics-stripped, trimmed).
_LEGEND_HEADER_TOKENS: frozenset[str] = frozenset({"stt", "cot", "noi dung", "kieu du lieu"})
#: A single A–L spreadsheet letter (the legend's first data column lists these).
_LETTER_RE = re.compile(r"^[A-L]$")


def _strip_diacritics(text: str) -> str:
    """Lowercase + strip Vietnamese diacritics for a robust header-token compare."""
    import unicodedata

    norm = unicodedata.normalize("NFKD", text)
    return "".join(c for c in norm if not unicodedata.combining(c)).lower().strip()


def _is_column_legend_table(table: list) -> bool:
    """A pure column-legend / data-dictionary table (hole #6) — DETECT via EITHER signal:

      1. its HEADER row reads ``STT | Cột | Nội Dung | Kiểu Dữ Liệu`` (the data-dictionary
         shape, diacritics-insensitive) — ≥2 of those tokens present; OR
      2. its first DATA column is single A–L spreadsheet letters (``A``..``L``) for the
         majority of rows (the legend numbers columns by letter).

    The authoritative PROCESS-STEPS table (header ``Bước | Hành Động | Chi Tiết | Output``,
    first col like ``2.3``/``2.5``) matches NEITHER, so it is kept. Empty/short tables are
    not legends. Pure; never raises."""
    rows = [r for r in table if isinstance(r, list) and any(str(c).strip() for c in r)]
    if len(rows) < 2:
        return False
    header_tokens = {_strip_diacritics(str(c)) for c in rows[0]}
    if len(header_tokens & _LEGEND_HEADER_TOKENS) >= 2:
        return True
    # First-data-column single A–L letters across the body rows.
    letter_rows = sum(
        1 for r in rows[1:] if r and _LETTER_RE.match(str(r[0]).strip())
    )
    body = len(rows) - 1
    return body > 0 and letter_rows >= max(2, (body + 1) // 2)


def readiness_checklist(definition: dict, known_columns: list | None = None) -> dict:
    """R-04: re-run the contract validator on the BUILT definition to surface the
    full readiness checklist (✅/⚠️/❌). Reuses the same ``_teams_contract`` summarizer
    the ``/validate`` endpoint + the activate gate use, so the checklist never drifts
    from the gate the build itself enforced.

    Build-hard issues (MISSING_OP_PARAM / detached ORPHAN_NODE) already blocked the
    build — a successful build means none remain — but UNRESOLVED_REF / UNDECLARED_
    SESSION are reported here as non-build-hard warnings for the checklist. Fail-soft:
    any validator error degrades to an empty (already-passed-build) checklist rather
    than crashing the confirm response.

    ``known_columns`` (P0-A) is the REAL sampled header (union across uploads). When
    supplied, a present-but-absent column surfaces as a BLOCKING COLUMN_NOT_IN_SAMPLE
    contract issue here (a contract-clean build can still reference a phantom column —
    the old gate deferred that to a dry-run a fetch team never runs)."""
    try:
        from services.runtime.ai.contract_validator import contract_validate
        from services.runtime.ai.spec_workflow import derive_required_sessions
        from ._teams_contract import _summarize_contract_issues

        declared = [
            s for s in derive_required_sessions(definition) if not s.get("pending")
        ]
        issues = contract_validate(
            definition, required_sessions=declared, known_columns=known_columns,
        )
        return _summarize_contract_issues(issues, definition)
    except Exception:  # noqa: BLE001 - the build already passed the hard gate; never 500
        logger.info("readiness checklist re-validation degraded to empty (build already passed)")
        return {"ok": True, "issues": [], "blocking": [], "counts": {"total": 0, "blocking": 0, "by_code": {}}}
