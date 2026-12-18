"""Worker Type Config Schema Registry.

Platform-defined skill types with config_schema for dynamic UI form generation.
Skill types are platform code; worker instances are user config.

CASAN WS 1.5: AI Delegation L0-L5 explicit mapping.
"""
from __future__ import annotations

from enum import IntEnum
from typing import Any

from ._schemas import FETCH_RECORDED_CONFIG_SCHEMA

# ── Delegation Level (CASAN L0-L5) ──────────────────────────────────────────


class DelegationLevel(IntEnum):
    """CASAN AI Delegation levels.

    L0: AI observes/summarizes (read-only)
    L1: AI drafts, human reviews all
    L2: AI suggests, human decides
    L3: AI executes low-risk tasks autonomously
    L4: AI operates workflows with governance guardrails
    L5: AI fully autonomous within governed domain (not yet active for finance)
    """

    L0 = 0
    L1 = 1
    L2 = 2
    L3 = 3
    L4 = 4
    L5 = 5


# ── Registry ─────────────────────────────────────────────────────────────────

_SKILL_TYPES: dict[str, dict[str, Any]] = {}


#: ``execution_mode`` facet (spec persona-inherits-skill_type R-9) — the
#: machine-readable form of the choreographed↔agentic spectrum. Drives cost
#: rollup, the flow trust badge, and the I-trust HITL invariant:
#:   ``deterministic`` — never calls an LLM; byte-reproducible on stable input.
#:   ``llm``           — always calls an LLM; non-deterministic, billed, may need HITL.
#:   ``conditional``   — depends on the worker's config (resolve per-worker at build).
EXECUTION_MODES: tuple[str, ...] = ("deterministic", "llm", "conditional")

#: ``category`` facet (R-10) — the functional stage a skill_type occupies in a
#: pipeline. Drives the builder palette grouping + pipeline-position sanity. A
#: facet ON the skill_type, NOT a separate enum (the SkillFamily lesson).
CATEGORIES: tuple[str, ...] = (
    "ingest", "transform", "assess", "decide", "output", "govern", "monitor",
)


#: Sentinel for the now-REQUIRED ``execution_mode`` / ``category`` kwargs. Using a
#: sentinel (not a Python default value) lets ``register_skill_type`` raise a domain
#: ``ValueError`` ("facet required") instead of Python's ``TypeError`` when a call
#: site forgets a facet — the fail-closed contract: a new skill_type CANNOT register
#: without declaring both R-9/R-10 facets inline at its call site (single source).
_REQUIRED = object()


def register_skill_type(type_id: str, *, display_name: str, description: str,
                  config_schema: dict,
                  execution_mode: str = _REQUIRED,  # type: ignore[assignment]
                  category: str = _REQUIRED,  # type: ignore[assignment]
                  input_schema: dict | None = None,
                  output_schema: dict | None = None,
                  delegation_level: DelegationLevel = DelegationLevel.L0,
                  default_tools: list[str] | None = None) -> None:
    # R-9/R-10 facets are the SINGLE SOURCE at registration — every call site MUST
    # declare both inline (no post-hoc side-dict mutation). Missing OR invalid →
    # ValueError at import (fail-closed): an unlabelled skill_type crashes, never drifts.
    if execution_mode is _REQUIRED:
        raise ValueError(f"skill type {type_id!r}: execution_mode is required")
    if execution_mode not in EXECUTION_MODES:
        raise ValueError(
            f"skill type {type_id!r}: execution_mode {execution_mode!r} not in {EXECUTION_MODES}")
    if category is _REQUIRED:
        raise ValueError(f"skill type {type_id!r}: category is required")
    if category not in CATEGORIES:
        raise ValueError(
            f"skill type {type_id!r}: category {category!r} not in {CATEGORIES}")
    _SKILL_TYPES[type_id] = {
        "type_id": type_id,
        "display_name": display_name,
        # R-7 bilingual skill_type (Tổ/Team) label. ``display_name`` is the VN label;
        # ``display_name_en`` defaults to it and is overlaid with the real EN label by
        # ``_apply_en_labels`` (code seed) or the DB SoT (admin edit) — never empty.
        "display_name_en": display_name,
        "description": description,
        "config_schema": config_schema,
        "input_schema": input_schema or {"type": "object"},
        "output_schema": output_schema or {"type": "object"},
        "delegation_level": delegation_level,
        # MCP tool allow-list a worker of this skill_type inherits when its spec
        # omits an explicit `allowed_tools` (authoring-loop R-A2). Deny-by-default:
        # a skill_type with no default_tools grants no tools.
        "default_tools": list(default_tools or []),
        # R-9/R-10 facets — declared inline at this call site (single source of truth).
        "execution_mode": execution_mode,
        "category": category,
    }


def get_default_tools(type_id: str) -> list[str]:
    """Return the MCP tool allow-list inherited by this skill_type (may be empty)."""
    return list(get_skill_type(type_id).get("default_tools", []))


def get_skill_type(type_id: str) -> dict[str, Any]:
    if type_id not in _SKILL_TYPES:
        raise KeyError(f"Skill type '{type_id}' not registered. Known: {sorted(_SKILL_TYPES)}")
    return _SKILL_TYPES[type_id]


def list_skill_types() -> list[dict[str, Any]]:
    return list(_SKILL_TYPES.values())


def get_config_schema(type_id: str) -> dict:
    return get_skill_type(type_id)["config_schema"]


def get_delegation_level(type_id: str) -> DelegationLevel:
    """Return the CASAN delegation level for a registered skill type."""
    return get_skill_type(type_id)["delegation_level"]


#: skill_type → the op-kinds it may run (op-FAMILY, spec R-6). The forward, authoritative view.
#: It MIRRORS the inverse of the canonical ``intake_mapper._OP_KIND_TO_SKILL_TYPE`` map; a
#: consistency test (``test_op_family.py``) pins the two so they can NEVER drift (agentic_enrich
#: debt). Only skill_types that run an op appear; form_upload/approval/notify/sentinel/mapping/
#: evaluator have an EMPTY family. ``action`` owns ``tool_call`` (an MCP write → ``mcp_call``,
#: ADR-0073) and ``workflow_call`` (handoff, ADR-0093).
SKILL_TYPE_OP_FAMILY: dict[str, frozenset[str]] = {
    "transform": frozenset({"merge", "aggregate", "transform", "derive_column", "pivot", "unpivot",
                            "interval_continuity", "comment_staleness", "requester_version", "actor_readiness", "path_template_lookup", "plan_time_slices", "target_readiness", "file_protection", "clock_now"}),  # + read_ref in fetch: factory S2b · clock_now: #3343
    "reconcile": frozenset({"reconcile"}),
    "fetch": frozenset({"fetch", "read_ref", "write_ref"}),  # write_ref: ams-w7-mail-send T-2
    "report": frozenset({"report"}),
    "narrative": frozenset({"llm_generate"}),
    "extractor": frozenset({"extract", "ui_issue_check"}),  # + ui_issue_check: vision verdict on a page screenshot (AMS INC-02.3)
    "detect": frozenset({"detect"}),
    "action": frozenset({"tool_call", "workflow_call"}),
}


def op_family(type_id: str) -> frozenset[str]:
    """The op-kinds a skill_type may legitimately run (empty for non-op skill_types).

    I-op (spec R-6/T-5) enforces ``every op in skill_spec.operations[] ∈ op_family``.
    An empty family means the skill_type runs NO interpreter op (e.g. ``approval`` is a
    human gate, ``form_upload`` is an upload node) — a worker of that skill_type carrying
    an op is itself an I-op violation.
    """
    return SKILL_TYPE_OP_FAMILY.get(type_id, frozenset())


def skill_type_for_op(op_kind: str) -> str | None:
    """The skill_type whose op-family contains ``op_kind`` (inverse lookup, or None).

    None ⇒ no skill_type legitimately runs this op-kind — which is precisely the
    structural statement of "an op without a faithful skill_type" (the agentic_enrich
    debt, task #19).
    """
    for arch, fam in SKILL_TYPE_OP_FAMILY.items():
        if op_kind in fam:
            return arch
    return None


def get_execution_mode(type_id: str) -> str:
    """Return the skill_type's ``execution_mode`` facet (deterministic/llm/conditional).

    This is the skill_type-declared default. For a ``conditional`` skill_type the
    EFFECTIVE mode of a concrete worker depends on its config — resolve that with
    :func:`resolve_execution_mode`.
    """
    return get_skill_type(type_id).get("execution_mode", "deterministic")


def get_category(type_id: str) -> str | None:
    """Return the skill_type's functional ``category`` facet (R-10), or None."""
    return get_skill_type(type_id).get("category")


def get_skill_type_label(type_id: str, locale: str = "vi") -> str:
    """Return the skill_type's (Tổ/Team) display label in ``locale`` (R-7).

    ``vi`` → ``display_name`` (the VN label, the primary UI language); ``en`` →
    ``display_name_en`` (overlaid from the code seed / DB SoT). FAIL-SAFE: an
    unknown locale or empty EN label falls back to the VN ``display_name``; the
    parallel of :func:`category_labels.get_category_label` for the Tổ level."""
    entry = get_skill_type(type_id)
    if locale == "en":
        return entry.get("display_name_en") or entry["display_name"]
    return entry["display_name"]


def resolve_execution_mode(type_id: str, config: dict | None = None) -> str:
    """Resolve a concrete worker's effective execution mode.

    A ``conditional`` skill_type (evaluator / mapping) is ``llm`` or ``deterministic``
    depending on its config (``eval_method``); everything else is its declared
    skill_type mode. Fail-safe: an unknown ``conditional`` config resolves to ``llm``
    (the cautious choice for cost/HITL — treat as non-deterministic until proven not).
    """
    mode = get_execution_mode(type_id)
    if mode != "conditional":
        return mode
    cfg = config or {}
    # evaluator: only ``llm_judge`` calls an LLM; golden_dataset/rule_based are deterministic.
    if type_id == "evaluator":
        return "llm" if cfg.get("eval_method") == "llm_judge" else "deterministic"
    # mapping: AI mapping calls an LLM; a pure-heuristic mapping does not.
    if type_id == "mapping":
        return "deterministic" if cfg.get("method") == "heuristic" else "llm"
    return "llm"


def flow_execution_summary(skills: "list[tuple[str, dict | None]]") -> dict:
    """Roll skill_type facets up to a flow-level trust/cost summary (R-9).

    ``skills`` is a list of ``(skill_type_id, config)`` per SKILL (node) in a flow —
    the caller passes ``skill_specs`` (``ai/activate_flow``), not roster rows. Facets:
      ``determinism``   — ``"deterministic"`` iff EVERY skill resolves deterministic
                          (the flow is byte-reproducible → "100% chính xác", no
                          LLM-HITL needed); ``"llm"`` if any step calls an LLM.
      ``llm_skills``    — how many skills call an LLM (the cost driver / HITL surface).
      ``needs_llm_hitl``— True iff the flow has ≥1 LLM step (I-trust input).
    Skips skill_types not registered (e.g. graph control nodes) rather than failing —
    the summary is advisory; hard membership is the job of the invariants.
    """
    modes: list[str] = []
    for skill_type_id, config in skills:
        try:
            modes.append(resolve_execution_mode(skill_type_id, config))
        except KeyError:
            continue
    llm = [m for m in modes if m != "deterministic"]
    return {
        "determinism": "deterministic" if not llm else "llm",
        "llm_skills": len(llm),
        "total": len(modes),
        "needs_llm_hitl": bool(llm),
    }


# ── Filter Rule Schema (shared $def) ────────────────────────────────────────

_FILTER_RULE_SCHEMA = {
    "type": "object",
    "required": ["column", "match", "values", "action"],
    "properties": {
        "column": {"type": "string", "description": "Column name to filter on"},
        "match": {
            "type": "string",
            "enum": ["contains_all", "contains_any", "equals", "starts_with", "regex"],
        },
        "values": {"type": "array", "items": {"type": "string"}},
        "action": {"type": "string", "enum": ["exclude", "include"]},
    },
}

# ── Type Definitions (13 total: 9 original + detect/sentinel/evaluator/... per CASAN) ──

register_skill_type(
    "form_upload",
    display_name="Nhận file từ người dùng",
    description="Hiển thị form upload cho người dùng tải file lên — output là đường dẫn file cho worker tiếp theo xử lý",
    delegation_level=DelegationLevel.L0,
    execution_mode="deterministic",
    category="ingest",
    config_schema={
        "type": "object",
        "properties": {
            "accepted_extensions": {
                "type": "array",
                "items": {"type": "string"},
                "default": [".xlsx", ".xls", ".csv"],
                "description": "File extensions allowed for upload",
            },
            "max_file_size_mb": {"type": "integer", "default": 50, "minimum": 1, "maximum": 200},
            "prompt_text": {
                "type": "string",
                "default": "Vui lòng tải file lên để tiếp tục",
                "description": "Instruction shown to user on the upload form",
            },
            "required": {"type": "boolean", "default": True},
        },
    },
    input_schema={"type": "object", "properties": {"trigger": {"type": "string"}}},
    output_schema={
        "type": "object",
        "required": ["file_path", "file_name", "file_size_bytes"],
        "properties": {
            "file_path": {"type": "string", "description": "Storage path of uploaded file"},
            "file_name": {"type": "string"},
            "file_size_bytes": {"type": "integer"},
            "content_type": {"type": "string"},
        },
    },
)
register_skill_type(
    "fetch",
    display_name="Thu thập dữ liệu",
    description="Truy cập portal, tải file báo cáo tự động qua browser",
    delegation_level=DelegationLevel.L0,
    default_tools=["http_fetch"],
    execution_mode="deterministic",
    category="ingest",
    config_schema={
        "type": "object",
        "properties": {
            "source_url": {"type": "string", "format": "uri"},
            "page_path": {"type": "string"},
            "date_format": {"type": "string", "default": "dd/MM/yyyy"},
            "export_method": {"type": "string"},
            "timeout_ms": {"type": "integer", "default": 30000, "minimum": 1000},
            "output_format": {"type": "string", "enum": ["csv", "xlsx", "zip"], "default": "csv"},
            # Browser recording extensions (Phase A D0.3)
            **FETCH_RECORDED_CONFIG_SCHEMA["properties"],
        },
    },
)
register_skill_type(
    "detect",
    display_name="Phát hiện bất thường",
    description="Phát hiện lỗ hổng, sai logic, hoá đơn chưa phát hành",
    delegation_level=DelegationLevel.L0,
    execution_mode="deterministic",
    category="assess",
    config_schema={
        "type": "object",
        "properties": {
            "detectors": {
                "type": "array",
                "items": {"type": "string", "enum": ["gap", "logic_error", "unissued"]},
                "default": ["gap", "logic_error", "unissued"],
            },
            "gap_rules": {"type": "object", "additionalProperties": True},
            "logic_rules": {"type": "object", "additionalProperties": True},
            "severity_thresholds": {
                "type": "object",
                "properties": {
                    "warn": {"type": "number"},
                    "error": {"type": "number"},
                },
            },
        },
    },
)

register_skill_type(
    "mapping",
    display_name="Ánh xạ cột",
    description="Ánh xạ cột dữ liệu nguồn sang schema đích bằng AI/heuristic",
    delegation_level=DelegationLevel.L1,
    execution_mode="conditional",
    category="transform",
    config_schema={
        "type": "object",
        "properties": {
            "target_schema": {"type": "object", "additionalProperties": {"type": "string"}},
            "hints": {"type": "array", "items": {"type": "object"}},
            "confidence_threshold": {"type": "number", "default": 0.8, "minimum": 0, "maximum": 1},
        },
    },
)
register_skill_type(
    "narrative",
    display_name="Tường thuật AI",
    description="AI tạo bản tường thuật/tóm tắt từ dữ liệu — người duyệt toàn bộ",
    delegation_level=DelegationLevel.L1,
    default_tools=["redact_text"],
    execution_mode="llm",
    category="output",
    config_schema={
        "type": "object",
        "properties": {
            "template": {"type": "string", "description": "Narrative template name"},
            "max_tokens": {"type": "integer", "default": 2048},
            "language": {"type": "string", "enum": ["vi", "en"], "default": "vi"},
        },
    },
)
from .extractor_skill_type import register_extractor  # noqa: E402
register_extractor(register_skill_type, DelegationLevel.L1)
register_skill_type(
    "reconcile",
    display_name="Đối soát",
    description="So khớp dữ liệu giữa 2 nguồn, phát hiện chênh lệch",
    delegation_level=DelegationLevel.L2,
    default_tools=["db_query"],
    execution_mode="deterministic",
    category="assess",
    config_schema={
        "type": "object",
        "properties": {
            "join_key": {"type": "string", "default": "MAP"},
            "tolerance": {
                "type": "object",
                "properties": {
                    "CL_DT": {"type": "number", "default": 100},
                    "CL_VAT": {"type": "number", "default": 100},
                    "CL_TT": {"type": "number", "default": 100},
                },
                "additionalProperties": {"type": "number"},
            },
            "classification_rules": {
                "type": "object",
                "properties": {
                    "integrated_suffixes": {"type": "array", "items": {"type": "string"}},
                    "portal_suffixes": {"type": "array", "items": {"type": "string"}},
                },
            },
            "output_columns": {"type": "array", "items": {"type": "string"}},
        },
    },
)

register_skill_type(
    "approval",
    display_name="Phê duyệt",
    description="Cổng phê duyệt — chờ người duyệt xác nhận trước khi tiếp tục",
    delegation_level=DelegationLevel.L2,
    execution_mode="deterministic",
    category="govern",
    config_schema={
        "type": "object",
        "properties": {
            "approver_roles": {"type": "array", "items": {"type": "string"}},
            "timeout_hours": {"type": "number", "default": 24},
            "require_note": {"type": "boolean", "default": False},
            "trust_signals": {"type": "array", "items": {"type": "string"}},
            # access-request-chat-self-service R-10 (runtime/approval_amendments.py)
            "editable_inputs": {"type": "array", "items": {"type": ["string", "object"]}},
        },
    },
)
register_skill_type(
    "transform",
    display_name="Chuẩn hoá dữ liệu",
    description="Đọc file, lọc dòng, nhóm, tính toán, xuất DataFrame chuẩn",
    delegation_level=DelegationLevel.L3,
    execution_mode="deterministic",
    category="transform",
    config_schema={
        "type": "object",
        "properties": {
            "filters": {"type": "array", "items": _FILTER_RULE_SCHEMA, "default": []},
            "group_columns": {"type": "array", "items": {"type": "string"}, "default": []},
            "sum_columns": {"type": "array", "items": {"type": "string"}, "default": []},
            "column_mapping": {"type": "object", "additionalProperties": {"type": "string"}, "default": {}},
            "encoding": {"type": "string", "default": "utf-16"},
            "separator": {"type": "string", "default": "\t"},
        },
    },
)
register_skill_type(
    "report",
    display_name="Xuất báo cáo",
    description="Tạo file Excel/PDF báo cáo kết quả",
    delegation_level=DelegationLevel.L3,
    default_tools=["redact_text"],
    execution_mode="deterministic",
    category="output",
    config_schema={
        "type": "object",
        "properties": {
            "language": {"type": "string", "enum": ["vi", "en"], "default": "vi"},
            "output_files": {"type": "array", "items": {"type": "string"}},
            "sheet_config": {"type": "object", "additionalProperties": True},
            "theme": {
                "type": "object",
                "properties": {
                    "primary": {"type": "string"},
                    "on_primary": {"type": "string"},
                    "title": {"type": "string"},
                },
            },
        },
    },
)

register_skill_type(
    "action",
    display_name="Hành động",
    description="Thực thi hành động bên ngoài (gửi lại hoá đơn, gọi API)",
    delegation_level=DelegationLevel.L3,
    default_tools=["http_fetch"],
    execution_mode="deterministic",
    category="decide",
    config_schema={
        "type": "object",
        "properties": {
            "endpoint": {"type": "string", "format": "uri"},
            "method": {"type": "string", "enum": ["resubmit", "api_call", "webhook"]},
            "dry_run_default": {"type": "boolean", "default": True},
            "requires_approval": {"type": "boolean", "default": True},
        },
    },
)

register_skill_type(
    "notify",
    display_name="Thông báo",
    description="Gửi thông báo qua FPTChat / email / webhook",
    delegation_level=DelegationLevel.L3,
    default_tools=["http_fetch"],
    execution_mode="deterministic",
    category="output",
    config_schema={
        "type": "object",
        "properties": {
            "channel": {"type": "string", "enum": ["fptchat", "email", "webhook"]},
            "recipients": {"type": "array", "items": {"type": "string"}},
            "template": {"type": "string"},
            "trigger_on": {"type": "string", "enum": ["success", "failure", "always"], "default": "always"},
            "on_failure": {"type": "string", "enum": ["fail", "report"], "default": "fail"},  # definite send failure: fail the step | report it, run goes on
            "bot": {"type": "string", "pattern": "^[a-z][a-z0-9_]{1,39}$"},  # tenant FPT Chat bot (notifications.bots); absent = default
        },
    },
)
register_skill_type(
    "sentinel",
    display_name="Giám sát liên tục",
    description="Giám sát liên tục dữ liệu/hệ thống, phát cảnh báo khi vi phạm ngưỡng",
    delegation_level=DelegationLevel.L4,
    default_tools=["http_fetch"],
    execution_mode="deterministic",
    category="monitor",
    config_schema={
        "type": "object",
        "properties": {
            "watch_interval_seconds": {"type": "integer", "default": 300, "minimum": 60},
            "alert_channels": {"type": "array", "items": {"type": "string"}},
            "thresholds": {"type": "object", "additionalProperties": {"type": "number"}},
            "auto_remediate": {"type": "boolean", "default": False},
        },
    },
)
register_skill_type(
    "evaluator",
    display_name="Đánh giá chất lượng",
    description="Đánh giá chất lượng đầu ra worker khác (LLM-as-judge, golden dataset)",
    delegation_level=DelegationLevel.L4,
    execution_mode="conditional",
    category="assess",
    config_schema={
        "type": "object",
        "properties": {
            "eval_method": {"type": "string", "enum": ["llm_judge", "golden_dataset", "rule_based"], "default": "rule_based"},
            "golden_dataset_ref": {"type": "string"},
            "pass_threshold": {"type": "number", "default": 0.9, "minimum": 0, "maximum": 1},
            "sample_size": {"type": "integer", "default": 100},
        },
    },
)

register_skill_type(
    "db_insert",
    display_name="Lưu vào Database",
    description="Persist step output to a database table with schema validation",
    delegation_level=DelegationLevel.L3,
    execution_mode="deterministic",
    category="output",
    config_schema={
        "type": "object",
        "required": ["table"],
        "properties": {
            "table": {"type": "string", "description": "Table name in domain schema (unquoted)"},
        },
    },
    input_schema={
        "type": "object",
        "description": "Column name → value mappings. All ${refs} resolved before activity runs.",
    },
    output_schema={
        "type": "object",
        "properties": {
            "table": {"type": "string"},
            "count": {"type": "integer"},
        },
    },
)

# Split-out registrars (size guardrail) are called HERE — the ONE registration point, so
# importing this module alone yields the full registry (#1606: no import side effect of
# another package). Only post-registration overlay: R-7 EN labels (``_apply_en_labels``).
from .dataset_sink_skill_type import register_dataset_sink  # noqa: E402
from .dataset_source_skill_type import register_dataset_source  # noqa: E402
register_dataset_sink(register_skill_type, DelegationLevel.L3)
register_dataset_source(register_skill_type, DelegationLevel.L3)


def _apply_en_labels() -> None:
    """Overlay the code-seed EN (Tổ/Team) labels (R-7) onto the live registry, then
    re-assert fail-closed R-9/R-10 facet completeness.

    The facets themselves are declared inline at each ``register_skill_type`` call site and
    validated there (missing/invalid → ValueError). This assertion is a belt-and-braces
    guard: every registered skill_type MUST carry a valid ``execution_mode`` ∈
    ``EXECUTION_MODES`` and ``category`` ∈ ``CATEGORIES`` — a new skill_type that somehow
    lands without them crashes import rather than drifting in unlabelled."""
    # R-7: ``display_name_en`` becomes the real English label, not just the VN fallback.
    # Fail-closed (#1620): a type without an EN label raises — never shows VN on EN.
    from .skill_type_seed import require_en_labels  # noqa: PLC0415 - avoid import cycle
    for tid, en in require_en_labels(_SKILL_TYPES).items():
        _SKILL_TYPES[tid]["display_name_en"] = en
    # Fail-closed completeness re-check across the whole registry.
    missing = [t for t, d in _SKILL_TYPES.items()
               if d.get("category") not in CATEGORIES
               or d.get("execution_mode") not in EXECUTION_MODES]
    if missing:
        raise RuntimeError(f"skill types missing R-9/R-10 facets: {sorted(missing)}")


_apply_en_labels()
