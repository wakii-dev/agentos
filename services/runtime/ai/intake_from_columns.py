"""Two-pass SETUP-from-data engine (spec T-E6/T-E7).

Pass 1 asks a constrained, lightweight tool only for human-readable output-column
descriptions and source references.  Pass 2 feeds the user-confirmed descriptions
through the canonical intake extractor, then deterministically maps, builds, and
verifies the resulting team.  The LLM never emits agents, edges, or a graph.
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from services.runtime.report_delivery.capabilities import (
    normalize_output_config,
    normalize_output_format,
    output_format_options,
)

from ._intake_from_columns_fix import apply_suggested_fix as _apply_suggested_fix
from ._intake_from_example_verify import (
    expected_frame_from_samples,
    frames_from_input_samples,
    verify_on_expected,
)
from .injection_defense import defended_prompt
from .intake_builder import build_from_mapped
from .intake_extractor import _apply_redaction, extract_intake
from .intake_from_example import (
    _annotate_verified,
    _column_source_index,
    _match_fraction,
    project_columns,
)
from .intake_mapper import map_intake
from .intake_schema import validate_intake
from .job_analyzer import LLM_UNAVAILABLE_MESSAGE_VI, RedactionStrictError, llm_unavailable_message
from .llm_service import LLMService, LLMUnavailableError
from .redactor import Redactor

_DEFAULT_WORKFLOW_NAME = "Quy trình từ dữ liệu mẫu"

DESCRIBE_COLUMNS_TOOL_SCHEMA: dict[str, Any] = {
    "name": "submit_column_descriptions",
    "description": "Describe each expected output column in plain language and cite its inputs.",
    "input_schema": {
        "type": "object",
        "additionalProperties": False,
        "required": ["columns"],
        "properties": {
            "columns": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["output_col", "sources", "description"],
                    "properties": {
                        "output_col": {"type": "string"},
                        "sources": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "additionalProperties": False,
                                "required": ["file", "col"],
                                "properties": {
                                    "file": {"type": "string"},
                                    "col": {"type": "string"},
                                },
                            },
                        },
                        "description": {"type": "string"},
                    },
                },
            }
        },
    },
}


def _feature_disabled(tenant_id: str) -> dict[str, Any] | None:
    from services.api.config_flags import intake_from_example_enabled

    if intake_from_example_enabled(tenant_id=tenant_id):
        return None
    return {"ok": False, "error": "FEATURE_DISABLED",
            "message_vi": "Tính năng dựng đội từ dữ liệu chưa được bật cho đơn vị này."}


def _validate_args(expected: Any, tenant_id: str) -> None:
    if not isinstance(tenant_id, str) or not tenant_id.strip():
        raise ValueError("tenant_id is required (tenant-scoped intake artifact)")
    if not isinstance(expected, dict):
        raise TypeError("expected_columns_samples must be a dict {columns, sample_rows}")


def _apply_output_config(intake: dict[str, Any], output_config: dict[str, Any] | None) -> dict[str, Any]:
    """Canonicalize model delivery or replace its sole deliverable with the user's choice."""
    outputs = intake.get("output")
    if not isinstance(outputs, list) or not all(isinstance(item, dict) for item in outputs):
        raise ValueError("intake output must be a list of output objects")
    patched = deepcopy(intake)
    if output_config is not None:
        if len(outputs) != 1:
            raise ValueError("a single output config requires exactly one intake output")
        output = patched["output"][0]
        effective = normalize_output_config(
            output_config, default_filename=output.get("filename") or output.get("name") or "report",
        )
        output.update({**effective, "channel": "download"})
        return patched
    for output in patched["output"]:
        fmt = normalize_output_format(output.get("format") or "xlsx")
        output["format"] = fmt
        if output.get("filename"):
            output["filename"] = normalize_output_config(
                {"format": fmt, "filename": output["filename"]},
            )["filename"]
    return patched


def _output_format_blockers(intake: dict[str, Any]) -> list[dict[str, Any]]:
    """Offer generic supported-format choices when a persisted legacy intake is invalid."""
    blockers = []
    for index, output in enumerate(intake.get("output") or []):
        if not isinstance(output, dict):
            continue
        try:
            normalize_output_format(output.get("format") or "xlsx")
        except ValueError as exc:
            filename = output.get("filename") or output.get("name")
            params = {"filename": filename} if isinstance(filename, str) and filename else {}
            blockers.append({"cluster_id": f"report_format_needed:{index:03d}", "kind": "blocker",
                "reason_code": "report_format_needed", "affected_columns": list(output.get("columns") or []),
                "message": str(exc), "evidence": {"output_index": index, "requested_format": output.get("format")},
                "rows": [], "suggested_fix": {"op": "set_report_format", "params": params,
                "requires_user_input": True, "input_hint": "Chọn định dạng đầu ra hỗ trợ.",
                "options": [{"label": item["label"], "params": {"format": item["format"]}}
                            for item in output_format_options()]}})
    return blockers


def _describe_grounded_text(
    inputs: list[dict[str, Any]], expected: dict[str, Any], portals: list[dict[str, Any]]
) -> str:
    from .intake_from_example import build_grounded_text

    grounded = build_grounded_text(inputs, expected, portals)
    return grounded + (
        "\n\nChỉ mô tả BẰNG LỜI cách tạo từng cột đầu ra và dẫn nguồn bằng đúng "
        "{file, col} có trong dữ liệu trên. Không sinh công thức, IntakeSchema, agent hoặc graph."
    )


def _mock_descriptions(
    inputs: list[dict[str, Any]], expected: dict[str, Any], portals: list[dict[str, Any]]
) -> dict[str, Any]:
    index = _column_source_index(inputs, portals)
    columns = []
    for col in expected.get("columns") or []:
        sources = index.get("".join(ch for ch in str(col).lower() if ch.isalnum()), [])
        columns.append({"output_col": str(col), "sources": sources,
                        "description": f"Tạo cột '{col}' từ dữ liệu đầu vào."})
    return {"columns": columns}


def _column_errors(
    candidate: Any, inputs: list[dict[str, Any]], expected: dict[str, Any], portals: list[dict[str, Any]]
) -> list[str]:
    if not isinstance(candidate, dict) or not isinstance(candidate.get("columns"), list):
        return ["columns: tool output must be an object containing an array"]
    expected_cols = [str(c) for c in expected.get("columns") or []]
    actual_sources = {
        (str(src.get("name") or ""), str(col))
        for src in [*inputs, *portals] if isinstance(src, dict)
        for col in src.get("columns") or []
    }
    errors: list[str] = []
    seen: list[str] = []
    for i, item in enumerate(candidate["columns"]):
        if not isinstance(item, dict):
            errors.append(f"columns[{i}]: must be an object")
            continue
        unexpected = set(item) - {"output_col", "sources", "description"}
        if unexpected:
            errors.append(
                f"columns[{i}]: unexpected fields: {', '.join(sorted(unexpected))}"
            )
        output_col = item.get("output_col")
        if not isinstance(output_col, str) or output_col not in expected_cols:
            errors.append(f"columns[{i}].output_col: must name an expected column")
        else:
            seen.append(output_col)
        if not isinstance(item.get("description"), str) or not item["description"].strip():
            errors.append(f"columns[{i}].description: required")
        if not isinstance(item.get("sources"), list):
            errors.append(f"columns[{i}].sources: must be an array")
            continue
        for j, source in enumerate(item["sources"]):
            if isinstance(source, dict):
                unexpected_source = set(source) - {"file", "col"}
                if unexpected_source:
                    errors.append(
                        f"columns[{i}].sources[{j}]: unexpected fields: "
                        f"{', '.join(sorted(unexpected_source))}"
                    )
            key = (str(source.get("file") or ""), str(source.get("col") or "")) \
                if isinstance(source, dict) else ("", "")
            if key not in actual_sources:
                errors.append(f"columns[{i}].sources[{j}]: source is not grounded in input data")
    if seen != expected_cols:
        errors.append("columns: must contain every expected column exactly once and in order")
    return errors


def describe_columns_from_example(
    input_columns_samples: list[dict[str, Any]],
    expected_columns_samples: dict[str, Any],
    portal_sources: list[dict[str, Any]] | None = None,
    *, tenant_id: str, locale: str = "vi",
) -> dict[str, Any]:
    """Return plain-language per-output-column descriptions; never build or verify."""
    _validate_args(expected_columns_samples, tenant_id)
    if disabled := _feature_disabled(tenant_id):
        return disabled
    inputs, portals = list(input_columns_samples or []), list(portal_sources or [])
    text = _describe_grounded_text(inputs, expected_columns_samples, portals)
    try:
        llm_text, redaction_report, token_map = _apply_redaction(text, tenant_id)
    except RedactionStrictError as exc:
        return {"ok": False, "error": "REDACTION_FAILED", "message": str(exc)}

    from services.api.config import llm_mock_enabled

    use_mock = llm_mock_enabled(None)
    if use_mock:
        candidate = _mock_descriptions(inputs, expected_columns_samples, portals)
    else:
        language = "Vietnamese" if locale.startswith("vi") else "English"
        system, user, security_events = defended_prompt(
            "You describe data lineage in plain language. Use only the forced tool; do not "
            f"emit formulas, intake schemas, agents, or graphs. Write descriptions in {language}.",
            llm_text,
        )
        try:
            response = LLMService().complete_with_tool(
                feature="map_columns", system_prompt=system, user_prompt=user,
                tools=[DESCRIBE_COLUMNS_TOOL_SCHEMA],
                tool_choice={"type": "tool", "name": "submit_column_descriptions"},
                metadata={"tenant_id": tenant_id, "dataset_kind": "synthetic"},
                max_tokens=2048,
            )
            candidate = response.tool_input
        except LLMUnavailableError:
            return {"ok": False, "error": "LLM_UNAVAILABLE",
                    "message": llm_unavailable_message(locale),
                    "message_vi": LLM_UNAVAILABLE_MESSAGE_VI}
        if token_map is not None and isinstance(candidate, dict):
            candidate = Redactor().unredact_obj(candidate, token_map)
    errors = _column_errors(candidate, inputs, expected_columns_samples, portals)
    if errors:
        return {"ok": False, "error": "INVALID_INTAKE_OUTPUT", "validation_errors": errors,
                "redaction_report": redaction_report}
    return {"ok": True, "data": {"columns": candidate["columns"]},
            "security_events": security_events if not use_mock else [],
            "redaction_report": redaction_report}


def _confirmed_grounded_text(
    inputs: list[dict[str, Any]], expected: dict[str, Any], portals: list[dict[str, Any]],
    columns: list[dict[str, Any]],
) -> str:
    # Pass 2 must not inherit pass 1's "do not emit IntakeSchema" instruction. Reuse
    # only the sample grounding, then give the canonical extractor one clear objective.
    from .intake_from_example import build_grounded_text

    base = build_grounded_text(inputs, expected, portals)
    lines = [base, "", "Các mô tả và nguồn dưới đây đã được người dùng xác nhận:"]
    for item in columns:
        refs = ", ".join(f"{s['file']}.{s['col']}" for s in item.get("sources") or [])
        lines.append(f"- {item['output_col']}: {item['description']} Nguồn: {refs or '(không có)' }.")
    lines.append("Hãy điền IntakeSchema đầy đủ để thực hiện chính xác các mô tả đã xác nhận.")
    return "\n".join(lines)


def _project_cluster(cluster: Any) -> dict[str, Any] | None:
    """Project the internal ER-1 result to the stable, friendly portal §h.1 shape."""
    if not isinstance(cluster, dict):
        return None
    reason = str(cluster.get("reason_code") or "")
    evidence = cluster.get("evidence") if isinstance(cluster.get("evidence"), dict) else {}
    suggested = cluster.get("suggested_fix")
    if not reason or not isinstance(suggested, dict):
        return None
    column = str(evidence.get("column") or "cột kết quả")
    if reason == "systematic_ratio":
        ratio = evidence.get("ratio")
        ratio_text = f"{float(ratio) * 100:.2f}%" if isinstance(ratio, (int, float)) else "chưa rõ"
        message = f"Cột {column}: các dòng lệch đều theo tỉ lệ ≈ {ratio_text}."
    elif reason == "unmatched_key":
        message = (
            f"Thiếu {int(evidence.get('missing_count') or 0)} dòng, dư "
            f"{int(evidence.get('extra_count') or 0)} dòng — chưa ghép được khóa."
        )
    elif reason == "tolerance":
        message = f"Cột {column}: lệch nhỏ vượt ngưỡng."
    else:
        message = "Có một nhóm sai lệch cần kiểm tra lại cách xử lý dữ liệu."
    fix = {
        "op": str(suggested.get("op") or ""),
        "params": dict(suggested.get("params") or {}),
        "requires_user_input": bool(suggested.get("requires_user_input")),
    }
    if fix["requires_user_input"]:
        if fix["op"] == "derive":
            fix["params"] = {"field": str(evidence.get("column") or ""), "expr": "",
                             **fix["params"]}
        fix["input_hint"] = (
            "Nhập ngưỡng sai số."
            if reason == "tolerance" else "Nhập biểu thức/tỉ lệ cần áp."
        )
    return {
        "cluster_id": str(cluster.get("cluster_id") or ""),
        "reason_code": reason,
        "rows": list(cluster.get("rows") or []),
        "evidence": dict(evidence),
        "message": message,
        "suggested_fix": fix,
    }


def _project_clusters(raw: Any) -> list[dict[str, Any]]:
    return [projected for item in (raw if isinstance(raw, list) else [])
            if (projected := _project_cluster(item)) is not None]


def _build_verify_contract(
    intake: dict[str, Any], inputs: list[dict[str, Any]], expected: dict[str, Any],
    portals: list[dict[str, Any]], *, tenant_id: str, name: str,
    confirmed_columns: list[dict[str, Any]] | None = None,
    security_events: list[Any] | None = None,
    redaction_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Shared deterministic intake→build→verify tail for build and verify-only fixes."""
    mapped = map_intake(intake, tenant_id=tenant_id).as_dict()
    source_columns = {
        str(source.get("name")): [str(col) for col in source.get("columns") or []]
        for source in [*inputs, *portals] if isinstance(source, dict) and source.get("name")
    }
    # An unsupported output format is a USER-RESOLVABLE choice, not a hard build failure. Surface
    # the actionable format chooser BEFORE build_from_mapped: ci's operation_kinds schema enum on
    # ``deliverables[].format`` would otherwise reject a legacy format (e.g. "pages") as
    # INVALID_INTAKE_OUTPUT and hide the picker (degrade-to-resolvable, not silent hard-fail).
    # Once the user picks a supported format via apply_fix_on_team, the build+verify tail below
    # runs normally (delivery_blockers is then empty).
    delivery_blockers = _output_format_blockers(intake)
    if delivery_blockers:
        projected = project_columns(intake, expected, _column_source_index(inputs, portals))
        if confirmed_columns is None:
            columns = projected
        else:
            projection_by_col = {item["output_col"]: item for item in projected}
            columns = []
            for confirmed in confirmed_columns:
                entry = dict(confirmed)
                formula = projection_by_col.get(entry["output_col"], {}).get("formula")
                if formula:
                    entry["formula"] = formula
                columns.append(entry)
        readiness = mapped.get("readiness") if isinstance(mapped.get("readiness"), dict) else {}
        return {"ok": True, "data": {
            "intake": intake, "mapped": mapped, "columns": columns,
            "verify": {"match_pct": _match_fraction(None), "checked_columns": 0,
                       "mismatch_columns": 0, "ran": False, "issues": [],
                       "clusters": [], "blockers": delivery_blockers},
            "readiness": {"ok": bool(readiness.get("ok")),
                          "issues": list(readiness.get("issues") or []),
                          "op_issues": list(readiness.get("op_issues") or [])},
            "definition": {},
        }, "security_events": list(security_events or []),
           "redaction_report": dict(redaction_report or {})}
    built = build_from_mapped(
        intake, mapped, tenant_id=tenant_id, name=name, source_columns=source_columns,
    )
    if not built.get("ok") or not isinstance(built.get("definition"), dict):
        return {"ok": False, "error": "INVALID_INTAKE_OUTPUT",
                "validation_errors": list(built.get("issues") or ["workflow build failed"])}
    definition = built["definition"]
    verify = verify_on_expected(
        definition, frames_from_input_samples(inputs, portals),
        expected_frame_from_samples(expected),
        intake,
    )
    projected = project_columns(intake, expected, _column_source_index(inputs, portals))
    if confirmed_columns is None:
        columns = projected
    else:
        projection_by_col = {item["output_col"]: item for item in projected}
        columns = []
        for confirmed in confirmed_columns:
            entry = dict(confirmed)
            formula = projection_by_col.get(entry["output_col"], {}).get("formula")
            if formula:
                entry["formula"] = formula
            columns.append(entry)
    _annotate_verified(columns, verify)
    readiness = mapped.get("readiness") if isinstance(mapped.get("readiness"), dict) else {}
    delivery_blockers = _output_format_blockers(intake)
    # A legacy invalid output format surfaces once as the actionable output chooser, not also
    # as its downstream generic report-op error (one root cause → one user decision).
    runtime_blockers = list(verify.get("blockers") or [])
    if delivery_blockers:
        runtime_blockers = [item for item in runtime_blockers if not (
            isinstance(item, dict) and item.get("reason_code") == "op_error"
            and (item.get("evidence") or {}).get("agent_id") == "report_output"
        )]
    return {"ok": True, "data": {
        "intake": intake, "mapped": mapped, "columns": columns,
        "verify": {"match_pct": _match_fraction(verify.get("match_pct")),
                   "checked_columns": verify.get("checked_columns", 0),
                   "mismatch_columns": verify.get("mismatch_columns", 0),
                   "ran": verify.get("ran", False), "issues": verify.get("issues", []),
                   "clusters": _project_clusters(verify.get("clusters")),
                   "blockers": [*runtime_blockers, *delivery_blockers]},
        "readiness": {"ok": bool(readiness.get("ok")),
                      "issues": list(readiness.get("issues") or []),
                      "op_issues": list(readiness.get("op_issues") or [])},
        "definition": definition,
    }, "security_events": list(security_events or []),
       "redaction_report": dict(redaction_report or {})}


def apply_fix_on_team(
    input_columns_samples: list[dict[str, Any]],
    expected_columns_samples: dict[str, Any],
    portal_sources: list[dict[str, Any]] | None,
    intake: dict[str, Any], cluster_id: str, *, params: dict[str, Any] | None = None,
    tenant_id: str, locale: str = "vi",
) -> dict[str, Any]:
    """Apply one current verify cluster to a persisted intake, without invoking the LLM."""
    del locale  # reserved for future localized validation; this path is deterministic.
    _validate_args(expected_columns_samples, tenant_id)
    if disabled := _feature_disabled(tenant_id):
        return disabled
    errors = validate_intake(intake)
    if errors:
        return {"ok": False, "error": "INVALID_INTAKE_OUTPUT",
                "validation_errors": errors}
    inputs, portals = list(input_columns_samples or []), list(portal_sources or [])
    name = str(expected_columns_samples.get("name") or "").strip() or _DEFAULT_WORKFLOW_NAME
    current = _build_verify_contract(
        intake, inputs, expected_columns_samples, portals, tenant_id=tenant_id, name=name,
    )
    if not current.get("ok"):
        return current
    clusters = [*(current["data"]["verify"].get("clusters") or []),
                *(current["data"]["verify"].get("blockers") or [])]
    cluster = next((item for item in clusters if item.get("cluster_id") == cluster_id), None)
    if cluster is None:
        return {"ok": False, "error": "CLUSTER_NOT_FOUND",
                "message_vi": "Nhóm sai lệch không còn tồn tại. Hãy kiểm chứng lại dữ liệu."}
    try:
        patched = _apply_suggested_fix(intake, cluster, params)
    except (TypeError, ValueError) as exc:
        return {"ok": False, "error": "INVALID_FIX_PARAMS", "message_vi": str(exc)}
    errors = validate_intake(patched)
    if errors:
        return {"ok": False, "error": "INVALID_INTAKE_OUTPUT",
                "validation_errors": errors}
    return _build_verify_contract(
        patched, inputs, expected_columns_samples, portals, tenant_id=tenant_id, name=name,
    )


def build_team_from_columns(
    input_columns_samples: list[dict[str, Any]],
    expected_columns_samples: dict[str, Any],
    portal_sources: list[dict[str, Any]] | None,
    confirmed_columns: list[dict[str, Any]],
    *, tenant_id: str, locale: str = "vi", output_config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Extract a full intake from confirmed columns, build deterministically, then verify."""
    _validate_args(expected_columns_samples, tenant_id)
    if disabled := _feature_disabled(tenant_id):
        return disabled
    inputs, portals = list(input_columns_samples or []), list(portal_sources or [])
    candidate = {"columns": confirmed_columns}
    errors = _column_errors(candidate, inputs, expected_columns_samples, portals)
    if errors:
        return {"ok": False, "error": "INVALID_INTAKE_OUTPUT", "validation_errors": errors}
    extracted = extract_intake(
        _confirmed_grounded_text(inputs, expected_columns_samples, portals, confirmed_columns),
        tenant_id=tenant_id, locale=locale,
    )
    if not extracted.get("ok"):
        return extracted
    intake = extracted["data"]["intake"]
    try:
        intake = _apply_output_config(intake, output_config)
    except ValueError as exc:
        return {"ok": False, "error": "INVALID_INTAKE_OUTPUT", "validation_errors": [str(exc)]}
    validation_errors = validate_intake(intake)
    if validation_errors:
        return {"ok": False, "error": "INVALID_INTAKE_OUTPUT",
                "validation_errors": validation_errors}
    name = str(expected_columns_samples.get("name") or "").strip() or _DEFAULT_WORKFLOW_NAME
    return _build_verify_contract(
        intake, inputs, expected_columns_samples, portals, tenant_id=tenant_id, name=name,
        confirmed_columns=confirmed_columns,
        security_events=extracted.get("security_events", []),
        redaction_report=extracted.get("redaction_report", {}),
    )


__all__ = ["DESCRIBE_COLUMNS_TOOL_SCHEMA", "apply_fix_on_team",
           "describe_columns_from_example", "build_team_from_columns"]
