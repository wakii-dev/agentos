"""SETUP-from-data engine — infer an IntakeSchema from an input→output EXAMPLE (show-me).

Spec: ``docs/specs/portal_v2/portal-v2-setup-from-data.html`` (Track ENGINE, T-E1..T-E4;
Contract-1 §b). Portal v2 "Tạo quy trình" moves from *tell-me* (typed description → classic-lane
``compose_team_from_analysis``) to *show-me*: the user gives REAL data (input columns+samples +
EXPECTED result columns+samples) and the platform infers what the team must do. This ONE new
producer closes that gap; downstream (``map_intake`` → ``build_from_mapped`` → dry-run) is reused.

HARNESS-FIRST (rules.md §0): **Context** — the LLM is grounded on REAL headers + sample
values, never prose. **Validation** — the inferred op-chain is RUN on samples + golden-diffed vs
expected (``_intake_from_example_verify``), so trust is verify-on-expected, not "the LLM said so" (R-4).

R-01 INVARIANT (never composed by the LLM): inference REUSES ``extract_intake`` — the CONSTRAINED
extractor whose LLM call can ONLY fill the fixed ``INTAKE_TOOL_SCHEMA`` (never a graph/agents/edges),
so we inherit its R-10 PII redaction, injection defense, fail-loud ``validate_intake`` gate +
retry-on-miss for free. We ADD only: (1) a deterministic grounded-text builder, (2) a per-output-
column projection (understanding table, R-3), (3) the verify-on-expected wiring.

ADDITIVE + behind the opt-in per-tenant flag ``intake.from_example`` (DEFAULT OFF). While OFF the
engine is never invoked and the v1 tell-me path is byte-for-byte unchanged (R-8). We DO NOT modify
``intake_extractor`` / ``intake_mapper`` / ``intake_builder`` / the classic lane (spec §d).

Deterministic except the single reused LLM extraction; safe to import from the BFF lane + tests.
"""
from __future__ import annotations

import logging
import re
from typing import Any

from .intake_builder import build_from_mapped
from .intake_extractor import extract_intake
from .intake_mapper import map_intake
from .intake_schema import validate_intake
from ._intake_from_example_verify import (
    expected_frame_from_samples,
    frames_from_input_samples,
    verify_on_expected,
)

logger = logging.getLogger("agentops.runtime.intake_from_example")

_DEFAULT_WORKFLOW_NAME = "Quy trình từ dữ liệu mẫu"
_MAX_SAMPLE_VALUES = 8  # sample values echoed per column in the grounded text (bounded prompt)

# Free-expression column references — ``col['Ký hiệu HĐ']`` / ``col["x"]`` (the derive expr
# form). Used to trace an expr-derived output column back to the input columns it reads.
_COL_REF_RE = re.compile(r"col\[\s*['\"]([^'\"]+)['\"]\s*\]")


# ── Grounded-text builder (Context: real columns + samples → extractor input) ────────────────


def _norm(value: Any) -> str:
    """Lowercase alnum-only key for forgiving column-name matching (accent-insensitive-ish)."""
    return "".join(ch for ch in str(value).lower() if ch.isalnum())


def _sample_values(rows: list[dict[str, Any]] | None, col: str) -> list[str]:
    """Up to ``_MAX_SAMPLE_VALUES`` distinct non-empty sample values for ``col`` (bounded)."""
    out: list[str] = []
    seen: set[str] = set()
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        v = r.get(col)
        s = "" if v is None else str(v).strip()
        if s and s not in seen:
            seen.add(s)
            out.append(s)
        if len(out) >= _MAX_SAMPLE_VALUES:
            break
    return out


def _row_count(rows: list[dict[str, Any]] | None) -> int:
    """Count of usable (dict) sample rows — the cardinality signal (output has FEWER/MORE
    rows than an input) so the LLM never guesses shape from a handful of values."""
    return sum(1 for r in (rows or []) if isinstance(r, dict))


def _describe_source(src: dict[str, Any]) -> str:
    """One grounded line for a source: name, kind, sample ROW COUNT, columns + sample values."""
    name = str(src.get("name") or "nguồn")
    kind = str(src.get("kind") or "file")
    cols = [str(c) for c in (src.get("columns") or [])]
    rows = src.get("sample_rows") if isinstance(src.get("sample_rows"), list) else []
    n_rows = _row_count(rows)
    parts: list[str] = []
    for c in cols:
        vals = _sample_values(rows, c)
        parts.append(f"{c}" + (f" (ví dụ: {', '.join(vals)})" if vals else ""))
    cols_txt = "; ".join(parts) if parts else "(chưa rõ cột)"
    count_txt = f", {n_rows} dòng mẫu" if n_rows else ""
    return f'- Nguồn "{name}" ({kind}{count_txt}): các cột: {cols_txt}.'


def build_grounded_text(
    input_columns_samples: list[dict[str, Any]],
    expected_columns_samples: dict[str, Any],
    portal_sources: list[dict[str, Any]] | None,
) -> str:
    """Turn the input→output EXAMPLE into the grounded requirement text the extractor consumes.

    The text lists every INPUT source (columns + real sample values) and the EXPECTED output
    columns (+ samples), then asks the extractor to infer the transform chain that maps inputs
    to exactly those output columns. Column HEADERS are the primary grounding (structural, not
    PII); sample VALUES are bounded and are redacted by ``extract_intake`` before the LLM (R-10).
    Deterministic, no I/O.
    """
    lines: list[str] = [
        "Dựng quy trình xử lý dữ liệu TỪ VÍ DỤ: dữ liệu đầu vào và kết quả mong muốn dưới đây.",
        "",
        "Dữ liệu đầu vào:",
    ]
    for src in input_columns_samples or []:
        if isinstance(src, dict):
            lines.append(_describe_source(src))
    for src in portal_sources or []:
        if isinstance(src, dict):
            s = dict(src)
            s.setdefault("kind", "portal")
            lines.append(_describe_source(s))

    exp_cols = [str(c) for c in (expected_columns_samples.get("columns") or [])]
    exp_rows = expected_columns_samples.get("sample_rows") if isinstance(
        expected_columns_samples.get("sample_rows"), list
    ) else []
    exp_n = _row_count(exp_rows)
    exp_parts: list[str] = []
    for c in exp_cols:
        vals = _sample_values(exp_rows, c)
        exp_parts.append(f"{c}" + (f" (ví dụ: {', '.join(vals)})" if vals else ""))
    exp_count_txt = f" ({exp_n} dòng mẫu)" if exp_n else ""
    lines += [
        "",
        "Kết quả mong muốn (đầu ra):",
        f"- Các cột{exp_count_txt}: {'; '.join(exp_parts) if exp_parts else '(chưa rõ cột)'}.",
        "",
        "Yêu cầu: Dựa trên TÊN CỘT và GIÁ TRỊ MẪU thật ở trên, suy ra các bước xử lý dữ liệu "
        "(join/group/derive/filter/reconcile/normalize/pivot) cần thiết để biến đổi các nguồn "
        "đầu vào thành ĐÚNG các cột kết quả mong muốn. Xác định khóa nối, phép tính và điều kiện "
        "lọc từ dữ liệu mẫu; mỗi cột kết quả phải truy được về nguồn hoặc bước tạo ra nó.",
    ]
    if exp_cols:
        lines.append("Đầu ra cuối cùng gồm đúng các cột: " + ", ".join(exp_cols) + ".")
    return "\n".join(lines)


# ── Per-output-column projection (understanding table, R-3 — deterministic) ──────────────────


def _column_source_index(
    input_columns_samples: list[dict[str, Any]],
    portal_sources: list[dict[str, Any]] | None,
) -> dict[str, list[dict[str, str]]]:
    """``normalized column name → [{file, col}]`` over every input/portal source (a column
    may exist in several sources). Lets the projection trace an output column to its source(s)."""
    idx: dict[str, list[dict[str, str]]] = {}
    for src in [*(input_columns_samples or []), *(portal_sources or [])]:
        if not isinstance(src, dict):
            continue
        fname = str(src.get("name") or "")
        for c in src.get("columns") or []:
            idx.setdefault(_norm(c), []).append({"file": fname, "col": str(c)})
    return idx


def _derive_producers(intake: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """``normalized produced-column → the derive transform`` that produces it (as/field)."""
    out: dict[str, dict[str, Any]] = {}
    for tr in intake.get("transforms") or []:
        if not isinstance(tr, dict) or tr.get("op") != "derive":
            continue
        params = tr.get("params") if isinstance(tr.get("params"), dict) else {}
        produced = params.get("as") or params.get("field")
        if isinstance(produced, str) and produced.strip():
            out[_norm(produced)] = tr
    return out


def _formula_str(params: dict[str, Any]) -> str | None:
    """A friendly ``=formula`` string for a derive (structured kind form or free expr)."""
    kind = params.get("kind")
    left, right = params.get("left"), params.get("right")
    sym = {"concat": "&", "add": "+", "sub": "-", "mul": "*", "div": "/"}.get(str(kind or ""))
    if sym and left is not None and right is not None:
        return f"={left} {sym} {right}"
    expr = params.get("expr")
    if isinstance(expr, str) and expr.strip():
        return f"={expr.strip()}"
    return None


def _dep_columns(transform: dict[str, Any]) -> list[str]:
    """The INPUT columns a derive transform reads (structured left/right or expr col-refs)."""
    params = transform.get("params") if isinstance(transform.get("params"), dict) else {}
    deps: list[str] = []
    for key in ("left", "right"):
        v = params.get(key)
        if isinstance(v, str) and v.strip():
            deps.append(v)
    expr = params.get("expr")
    if isinstance(expr, str):
        deps.extend(_COL_REF_RE.findall(expr))
    return deps


def _sources_for_columns(
    cols: list[str], col_index: dict[str, list[dict[str, str]]]
) -> list[dict[str, str]]:
    """Resolve input column names → deduped ``[{file, col}]`` via the source index."""
    out: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for c in cols:
        for hit in col_index.get(_norm(c), []):
            key = (hit["file"], hit["col"])
            if key not in seen:
                seen.add(key)
                out.append(hit)
    return out


def project_columns(
    intake: dict[str, Any],
    expected_columns_samples: dict[str, Any],
    col_index: dict[str, list[dict[str, str]]],
) -> list[dict[str, Any]]:
    """Deterministic understanding table (R-3): one entry per EXPECTED output column with its
    ``{output_col, sources[], description, formula?}`` — a friendly PROJECTION of the intake's
    transforms/output, NEVER an op-chain/agent/DAG surface. ``verified``/``sample_*`` are added
    by the caller after verify-on-expected. Pure/deterministic.
    """
    producers = _derive_producers(intake)
    out_cols = [str(c) for c in (expected_columns_samples.get("columns") or [])]
    if not out_cols:
        # Fallback: the intake's declared output columns (or deliverable names).
        for o in intake.get("output") or []:
            if isinstance(o, dict):
                out_cols.extend(str(c) for c in (o.get("columns") or []))
    columns: list[dict[str, Any]] = []
    for col in out_cols:
        entry: dict[str, Any] = {"output_col": col, "sources": [], "description": ""}
        producer = producers.get(_norm(col))
        if producer is not None:
            deps = _dep_columns(producer)
            entry["sources"] = _sources_for_columns(deps, col_index)
            entry["description"] = str(
                producer.get("description") or f"Tính cột '{col}' từ dữ liệu đầu vào."
            )
            formula = _formula_str(
                producer.get("params") if isinstance(producer.get("params"), dict) else {}
            )
            if formula:
                entry["formula"] = formula
        else:
            direct = _sources_for_columns([col], col_index)
            entry["sources"] = direct
            entry["description"] = (
                f"Lấy trực tiếp từ nguồn '{direct[0]['file']}'." if direct
                else "Chưa xác định được nguồn cho cột này."
            )
        columns.append(entry)
    return columns


# ── Public API (T-E3 — the combined callable returning Contract-1 §b) ────────────────────────


def infer_intake_from_example(
    input_columns_samples: list[dict[str, Any]],
    expected_columns_samples: dict[str, Any],
    portal_sources: list[dict[str, Any]] | None = None,
    *,
    tenant_id: str,
    locale: str = "vi",
    intake_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Infer a valid IntakeSchema from an input→output EXAMPLE + verify it on the expected data.

    Args:
        input_columns_samples: one entry per INPUT source — ``{name, kind?, columns:[str],
            sample_rows:[{col:value}]}`` (``kind`` defaults to ``file``; ``sample_rows`` optional
            but REQUIRED to verify).
        expected_columns_samples: the desired OUTPUT — ``{columns:[str], sample_rows:[{col:value}],
            name?, format?}``.
        portal_sources: already-taught PORTAL sources — ``{name, kind:'portal', auth?, columns?,
            sample_rows?}`` (columns/samples optional; a portal not sampled contributes no frame).
        tenant_id: owning tenant (redaction policy + LLM routing + tenant-scoped artifact). Required.
        locale: language for the extractor's text fields ("vi" default).
        intake_override: an already user-EDITED IntakeSchema (§c.1 edited-intake verify-only). When
            provided, the LLM ``extract_intake`` is SKIPPED entirely — the given intake is validated
            fail-loud (``validate_intake``), then flows through the SAME deterministic
            ``map_intake`` → ``build_from_mapped`` → verify-on-expected tail. This re-verifies the
            user's edits WITHOUT re-inferring (never overwrites their edits) and never composes a
            graph. ``None`` (default) preserves the original show-me behaviour (LLM inference).

    Returns a dict with a STABLE shape:
      * ``{"ok": True, "data": {intake, mapped, columns, readiness, verify}, security_events,
        redaction_report}`` — ``data`` is EXACTLY Contract-1 §b. ``columns[]`` each carry
        ``verified ∈ {match, mismatch, unknown}`` + ``sample_expected``/``sample_actual`` (R-4).
      * ``{"ok": False, "error": ...}`` — ``FEATURE_DISABLED`` (flag OFF), ``INVALID_INTAKE_OUTPUT``
        (override failed ``validate_intake``, with ``validation_errors``), or the extractor's
        ``LLM_UNAVAILABLE`` / ``INVALID_INTAKE_OUTPUT`` / ``REDACTION_FAILED`` (propagated).

    NEVER composes a graph (R-01). Behind ``intake.from_example`` (default OFF): a disabled tenant
    gets ``FEATURE_DISABLED`` and the engine touches nothing else.
    """
    if not isinstance(tenant_id, str) or not tenant_id.strip():
        raise ValueError("tenant_id is required (tenant-scoped intake artifact)")
    if not isinstance(expected_columns_samples, dict):
        raise TypeError("expected_columns_samples must be a dict {columns, sample_rows}")
    input_columns_samples = list(input_columns_samples or [])
    portal_sources = list(portal_sources or [])

    # Opt-in gate (R-8 zero-impact): OFF → the engine is inert.
    from services.api.config_flags import intake_from_example_enabled

    if not intake_from_example_enabled(tenant_id=tenant_id):
        return {"ok": False, "error": "FEATURE_DISABLED",
                "message_vi": "Tính năng dựng đội từ dữ liệu chưa được bật cho đơn vị này."}

    # Choose the intake source, then reuse the SAME deterministic map→build→verify tail.
    if intake_override is not None:
        # §c.1 edited-intake verify-only: BYPASS the LLM extractor, use the user's edited intake.
        # Fail-loud validate (R-01) — an invalid edit is rejected, never silently built.
        errors = validate_intake(intake_override)
        if errors:
            return {"ok": False, "error": "INVALID_INTAKE_OUTPUT",
                    "message_vi": "IntakeSchema đã sửa không hợp lệ.",
                    "validation_errors": errors}
        intake = intake_override
        security_events: list[Any] = []
        redaction_report: dict[str, Any] = {}
    else:
        # 1) Context: ground the CONSTRAINED extractor on real columns/samples (R-01 + R-10).
        grounded = build_grounded_text(
            input_columns_samples, expected_columns_samples, portal_sources
        )
        extracted = extract_intake(grounded, tenant_id=tenant_id, locale=locale)
        if not extracted.get("ok"):
            return extracted  # propagate LLM_UNAVAILABLE / INVALID_INTAKE_OUTPUT / REDACTION_FAILED
        intake = extracted["data"]["intake"]
        security_events = extracted.get("security_events", [])
        redaction_report = extracted.get("redaction_report", {})

    return _verify_intake_contract(
        intake, input_columns_samples, expected_columns_samples, portal_sources,
        tenant_id=tenant_id, security_events=security_events, redaction_report=redaction_report,
    )


def _verify_intake_contract(
    intake: dict[str, Any],
    input_columns_samples: list[dict[str, Any]],
    expected_columns_samples: dict[str, Any],
    portal_sources: list[dict[str, Any]],
    *,
    tenant_id: str,
    security_events: list[Any],
    redaction_report: dict[str, Any],
) -> dict[str, Any]:
    """Deterministic map→build→project→verify tail shared by both the LLM-inference and the
    edited-intake (§c.1) lanes. Given a validated ``intake``, returns EXACTLY Contract-1 §b.
    No LLM here — the single reused extraction (if any) already happened in the caller."""
    # 2) Deterministic map (element→primitive) — no LLM (reuse, R-01 mapper lane).
    mapped_dict = map_intake(intake, tenant_id=tenant_id).as_dict()

    # source_columns grounds branch-source inference in the builder (spec intake-resolvable R-3).
    source_columns = {
        str(s.get("name")): [str(c) for c in (s.get("columns") or [])]
        for s in [*input_columns_samples, *portal_sources]
        if isinstance(s, dict) and s.get("name")
    }
    name = str(expected_columns_samples.get("name") or "").strip() or _DEFAULT_WORKFLOW_NAME

    # 3) Deterministic build (intake, mapped) → WorkflowDefinition (reuse; never raises for a
    #    build/contract miss — returns issues, which we fold into readiness for the UI).
    build = build_from_mapped(
        intake, mapped_dict, tenant_id=tenant_id, name=name, source_columns=source_columns,
    )
    definition = build.get("definition") if build.get("ok") else None

    # 4) Understanding table (R-3) — deterministic projection of the intake.
    col_index = _column_source_index(input_columns_samples, portal_sources)
    columns = project_columns(intake, expected_columns_samples, col_index)

    # 5) Validation: verify-on-expected (R-4) — run the chain on samples, golden-diff vs expected.
    verify = _empty_verify()
    if definition is not None:
        input_frames = frames_from_input_samples(input_columns_samples, portal_sources)
        expected_frame = expected_frame_from_samples(expected_columns_samples)
        verify = verify_on_expected(definition, input_frames, expected_frame)
    _annotate_verified(columns, verify)

    readiness = _merge_readiness(mapped_dict.get("readiness"), build)

    return {
        "ok": True,
        "data": {
            "intake": intake,
            "mapped": mapped_dict,
            "columns": columns,
            "readiness": readiness,
            "verify": {
                "match_pct": _match_fraction(verify.get("match_pct")),
                "checked_columns": verify.get("checked_columns", 0),
                "mismatch_columns": verify.get("mismatch_columns", 0),
                "ran": verify.get("ran", False),
                "issues": verify.get("issues", []),
            },
        },
        "security_events": security_events,
        "redaction_report": redaction_report,
    }


def _match_fraction(pct: Any) -> float | None:
    """Golden ``match_pct`` is a 0–100 PERCENT; Contract-1 §b (and the ui-v2 consumer, which
    renders ``match_pct * 100``) expect a 0–1 FRACTION (``1.0`` == full match). Convert here so
    the boundary value matches §b exactly; ``None`` (key_error / not-run) is preserved honestly
    (never a false ``0.0``)."""
    if pct is None:
        return None
    try:
        return round(float(pct) / 100.0, 4)
    except (TypeError, ValueError):
        return None


def _empty_verify() -> dict[str, Any]:
    return {
        "ran": False, "match_pct": None, "checked_columns": 0, "mismatch_columns": 0,
        "mismatch_cols": set(), "actual_columns": [], "actual_sample": {},
        "expected_sample": {}, "issues": [],
    }


def _annotate_verified(columns: list[dict[str, Any]], verify: dict[str, Any]) -> None:
    """Stamp ``verified`` + ``sample_expected``/``sample_actual`` on each column entry (R-4).

    ``match`` — the column was produced AND its values equal the expected (golden). ``mismatch``
    — produced but at least one value differs. ``unknown`` — not produced / verify did not run /
    a key-error blocked the diff (fail-loud honesty, never a false ``match``).
    """
    actual_cols_norm = {_norm(c) for c in verify.get("actual_columns", [])}
    mismatch_norm = {_norm(c) for c in verify.get("mismatch_cols", set())}
    actual_sample = verify.get("actual_sample", {})
    expected_sample = verify.get("expected_sample", {})
    ran = bool(verify.get("ran")) and not verify.get("key_error")
    for entry in columns:
        col = entry.get("output_col", "")
        ncol = _norm(col)
        if not ran or ncol not in actual_cols_norm:
            entry["verified"] = "unknown"
        elif ncol in mismatch_norm:
            entry["verified"] = "mismatch"
        else:
            entry["verified"] = "match"
        entry["sample_expected"] = _lookup(expected_sample, col)
        entry["sample_actual"] = _lookup(actual_sample, col)


def _lookup(sample: dict[str, Any], col: str) -> Any:
    """Value for ``col`` in a sample row, tolerant of exact then normalized column names."""
    if col in sample:
        return sample[col]
    ncol = _norm(col)
    for k, v in sample.items():
        if _norm(k) == ncol:
            return v
    return None


def _merge_readiness(map_readiness: Any, build: dict[str, Any]) -> dict[str, Any]:
    """Fold the map readiness (``{ok, issues, op_issues}``) with build refusals.

    A build refusal (``ok=False`` with ``issues``) flips ``ok`` False and appends its
    human-facing issues — so the UI's single readiness verdict never says "sẵn sàng" while the
    build blocks (SINGLE readiness SoT, mirrors ``map_intake``). Verify results are deliberately
    NOT folded here: a value mismatch is surfaced PER-COLUMN (``verified``) and in
    ``verify.issues``, not as a build-readiness blocker — the user may still build the team and
    then reconcile in the post-build dry-run (spec 3.3/3.4)."""
    base = map_readiness if isinstance(map_readiness, dict) else {}
    ok = bool(base.get("ok", False))
    issues = list(base.get("issues") or [])
    op_issues = list(base.get("op_issues") or [])
    if not build.get("ok"):
        ok = False
        for iss in build.get("issues") or []:
            if iss not in issues:
                issues.append(str(iss))
    return {"ok": ok, "issues": issues, "op_issues": op_issues}


__all__ = [
    "infer_intake_from_example",
    "build_grounded_text",
    "project_columns",
]
