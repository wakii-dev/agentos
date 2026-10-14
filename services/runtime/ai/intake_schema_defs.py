"""Static schema dicts + frozen example fixtures for the intake layer.

Split out of ``intake_schema.py`` to keep that module under the 500-LOC code
guardrail (mirrors the ``agent_types/_schemas.py`` convention). This module is
pure DATA. The public API (validators, helpers, primitive
catalogs, and re-exports of everything here) lives in ``intake_schema.py``; import
from THERE, not from this private companion.

The schema dicts reference the primitive vocabularies (source kinds, op verbs,
…) via small ``build_*`` factories so the single source of truth for those enums
stays in ``intake_schema.py``.
"""
from __future__ import annotations
from typing import Any
from ._intake_document_schema import DOCUMENT_CONTENT_KIND_SCHEMA
from ._intake_retention import RETENTIONS_SCHEMA
from ._intake_schema_extras import (
    CHECKS_APPROVER_SCHEMA, CHECKS_SCHEMA, OUTPUT_COLUMN_ITEM_SCHEMA, OUTPUT_COLUMNS_DESCRIPTION,
)

def build_intake_schema(
    *,
    source_kinds: tuple[str, ...],
    source_auth: tuple[str, ...],
    source_roles: tuple[str, ...],
    session_login_kinds: tuple[str, ...],
    transform_ops: tuple[str, ...],
    schedule_modes: tuple[str, ...],
    expression_vocabulary: str,
) -> dict[str, Any]:
    """Build the IntakeSchema JSON Schema (Draft-07 compatible).

    Shape (per spec R-01): ``{ goal, sources[], sessions[], transforms[],
    output[], schedule }``.

    Back-compat / forward-compat policy (verified by tests):
      * ``additionalProperties`` is permissive at the top level and inside list
        items so a NEWER extractor that adds a field does not break an OLDER
        validator (additive evolution). Required keys are the stable contract.
      * ``source.match`` (glob), ``sessions``, ``schedule.cron`` are OPTIONAL —
        older/simpler extractions omit them and still validate.
    """
    return {
        "$schema": "http://json-schema.org/draft-07/schema#",
        "title": "IntakeSchema",
        "type": "object",
        "required": ["goal", "sources", "transforms", "output", "schedule"],
        "additionalProperties": True,
        "properties": {
            "goal": {
                "type": "string",
                "description": "One-line statement of what the workflow must achieve.",
            },
            "sources": {
                "type": "array",
                "description": "Every data source the process reads or writes.",
                "items": {
                    "type": "object",
                    "required": ["name", "kind", "auth", "role", "description"],
                    "additionalProperties": True,
                    "properties": {
                        "name": {"type": "string"},
                        "kind": {"type": "string", "enum": list(source_kinds)},
                        "auth": {"type": "string", "enum": list(source_auth)},
                        # OPTIONAL: glob for folder/multi-file sources (e.g. "*.xlsx").
                        "match": {"type": "string"},
                        "role": {
                            "type": "string",
                            "enum": list(source_roles),
                            "description": ("input = data the process CONSUMES (a portal it logs into / a "
                                            "file uploaded); output = a deliverable the process PRODUCES "
                                            "(never fetched or uploaded as an input)."),
                        },
                        "description": {"type": "string"},
                        "content_kind": DOCUMENT_CONTENT_KIND_SCHEMA,
                        # OPTIONAL (spec excel-multi-sheet-selection R-2): the sheet name(s)
                        # the user NAMED for this workbook, verbatim. A hint only — bound
                        # deterministically against the file's real sheets; unmatched ⇒
                        # sheet_choice resolvable, never a guess.
                        "sheets": {
                            "type": "array",
                            "items": {"type": "string", "minLength": 1},
                            "uniqueItems": True,
                            "description": (
                                "Excel sheet name(s) the user explicitly named for this source, "
                                "copied verbatim. Omit when no sheet is named."
                            ),
                        },
                        "sheet_patterns": {
                            "type": "object",
                            "additionalProperties": {"type": "string"},
                            "description": (
                                "Confirmed period pattern per chosen sheet ('*' = one digit run), "
                                "set by the user's sheet pick — not by extraction."
                            ),
                        },
                    },
                },
            },
            "sessions": {
                "type": "array",
                "description": (
                    "Teach-once sessions: one per portal that needs a login. OPTIONAL "
                    "(an intake with only file/folder sources has none)."
                ),
                "items": {
                    "type": "object",
                    "required": ["portal", "login_kind"],
                    "additionalProperties": True,
                    "properties": {
                        "portal": {"type": "string"},
                        "login_kind": {"type": "string", "enum": list(session_login_kinds)},
                    },
                },
            },
            "transforms": {
                "type": "array",
                "description": (
                    "Ordered data operations the work requires, each as an intake VERB "
                    "(join/group/filter/normalize/derive/pivot/unpivot/reconcile/merge) + params "
                    "+ a human description. The mapper translates each verb to a run-time "
                    "primitive; an unbuildable verb is refused, not silently emitted."
                ),
                "items": {
                    "type": "object",
                    "required": ["op", "params", "description"],
                    "additionalProperties": True,
                    "properties": {
                        "op": {"type": "string", "enum": list(transform_ops)},
                        "params": {
                            "type": "object",
                            "additionalProperties": True,
                            "description": (
                                "Concrete params for the verb: join{on,how,mark_unmatched}, group{by,agg}, "
                                "filter{mode,match,conditions}, "
                                "derive{as,kind,left,right,sep} (PREFERRED no-expression form), "
                                "normalize{field, ops:[date|number|strip_apostrophe|trim|upper|lower|lstrip_zeros|alnum], date_format}, "
                                "pivot{index,columns,values,aggfunc}, "
                                "unpivot{id_vars,value_vars,var_name,value_name,dropna}, "
                                "reconcile{left,right,key}, merge{mode}. For normalize, set "
                                "`field` to the column the doc cleans and `ops` to what it does "
                                "(a date reformat → ops:['date'], date_format e.g. 'dd/MM/yyyy'; an Excel "
                                "apostrophe strip → ops:['strip_apostrophe']; a TEXT AMOUNT the doc says "
                                "to convert to a number → ops:['strip_apostrophe','number']). For "
                                "derive, PREFER the no-expression {as, kind, left, right, sep} "
                                "form where kind is 'concat' (Excel '=A&B' string join), 'add', "
                                "'sub', 'mul' or 'div', and left/right are the EXACT original "
                                "column headers; e.g. the đối-soát MAP key 'Ký hiệu HĐ & Số Hóa "
                                "Đơn Đỏ' → {as:'MAP', kind:'concat', left:'Ký hiệu HĐ', "
                                "right:'Số Hóa Đơn Đỏ', sep:''} — this builds even when the "
                                "headers contain SPACES/accents. For time-of-day boundaries preserve "
                                "seconds and inclusivity with dt_time_in_window; never lower them to "
                                "dt_hour/dt_minute arithmetic. Only if a formula needs more "
                                "than one binary op, use the free {field, expr} form, and there "
                                "the expression language is CLOSED: use only "
                                f"{expression_vocabulary}. NEVER use attribute/method access, "
                                "pandas, __import__, eval, or Python library calls. "
                                "you MUST wrap every spaced/accented/punctuated column as "
                                "col['<exact header>'] (a bare spaced name is not a valid "
                                "identifier and the engine REFUSES it): {field:'MAP', "
                                "expr:\"col['Ký hiệu HĐ'] & col['Số Hóa Đơn Đỏ']\"}. NEVER write "
                                "a bare unquoted spaced column name in a derive expr. When a "
                                "derive computes with TIME (a duration between two moments, a "
                                "shift/hour classification, a deadline comparison), ALSO set "
                                "`date_columns` to the EXACT headers of the date/time columns "
                                "that derive reads — e.g. {field:'SoPhut', expr:'…', "
                                "date_columns:['Thời gian vào','Thời gian ra']}. List ONLY "
                                "columns the expression actually reads, and NEVER a date FORMAT "
                                "there (the format is supplied by the file or by the user, not "
                                "by you). For "
                                "filter, ALWAYS use the STRUCTURED condition list — NEVER a "
                                "prose/boolean predicate string: mode='keep'|'drop', "
                                "match='all'(AND)|'any'(OR), conditions=[{column, op, value, "
                                "ci?}] where op is a SYMBOL '=='|'!='|'>'|'>='|'<'|'<=' or a "
                                "text test 'contains'|'not_contains'|'startswith'|'in' (use "
                                "'==' not 'equals', '>' not 'gt'). Each AND/OR/NOT clause is one "
                                "conditions[] entry (express NOT via mode='drop' or "
                                "op='not_contains'); e.g. 'xóa dòng có TenSP chứa CẢ X VÀ Y' → "
                                "{mode:'drop', match:'all', conditions:[{column:'TenSP', "
                                "op:'contains', value:'X'}, {column:'TenSP', op:'contains', "
                                "value:'Y'}]}. A 'chênh lệch ≠ 0' filter → {mode:'keep', "
                                "match:'all', conditions:[{column:'CL', op:'!=', value:'0'}]}."
                            ),
                        },
                        "description": {"type": "string"},
                        # Dataflow refs (intake-dag-wiring R-1): name the data each transform
                        # READS so a BRANCHED multi-source chain wires correctly. Each value
                        # is a SOURCE display-name OR a prior transform step id ("T1".."Tn",
                        # 1-based intake order). OPTIONAL + backward-compatible: omit them and
                        # the builder linear-wires (first transform = all sources) as before.
                        # The builder already consumes these via _multi_input_refs; the mapper
                        # resolves them and refuses an unresolvable ref (no silent mis-wire).
                        "from_ref": {
                            "type": "string",
                            "description": (
                                "Single-input ops (filter/group/derive/pivot): the source "
                                "display-name or prior step id this op reads (e.g. 'Báo cáo "
                                "nội bộ' or 'T3'). Omit to read the previous step's output."
                            ),
                        },
                        "left_ref": {
                            "type": "string",
                            "description": (
                                "Two-input ops (join/reconcile): the LEFT input — a source "
                                "display-name or prior step id."
                            ),
                        },
                        "right_ref": {
                            "type": "string",
                            "description": (
                                "Two-input ops (join/reconcile): the RIGHT input — a source "
                                "display-name or prior step id (must differ from left_ref)."
                            ),
                        },
                    },
                },
            },
            "retentions": RETENTIONS_SCHEMA,
            "output": {
                "type": "array",
                "description": "The deliverable(s) the process produces.",
                "items": {
                    "type": "object",
                    "required": ["name", "format", "description"],
                    "additionalProperties": True,
                    "properties": {
                        "name": {"type": "string"},
                        "format": {"type": "string"},
                        "description": {"type": "string"},
                        # OPTIONAL (spec excel-multi-sheet-selection R-9): write this xlsx
                        # deliverable INTO a sheet of an input source's workbook (a copy —
                        # the input file is never overwritten) instead of a new workbook.
                        "template": {
                            "type": "object",
                            "required": ["source", "sheet"],
                            "additionalProperties": False,
                            "properties": {
                                "source": {"type": "string", "minLength": 1},
                                "sheet": {"type": "string", "minLength": 1},
                            },
                            "description": (
                                "Target sheet of an existing workbook: source = the INPUT source "
                                "display-name holding the workbook, sheet = the sheet to fill."
                            ),
                        },
                        "columns": {
                            "type": "array",
                            "items": OUTPUT_COLUMN_ITEM_SCHEMA,
                            "minItems": 1,
                            "uniqueItems": True,
                            "description": OUTPUT_COLUMNS_DESCRIPTION,
                        },
                        # Dataflow ref (intake-dag-wiring, output branch): name the data this
                        # deliverable READS so a BRANCHED process wires each report to the RIGHT
                        # producer instead of all reports collapsing onto the last transform.
                        # Value is a SOURCE display-name OR a prior transform step id
                        # ("T1".."Tn", 1-based intake order) — the SAME vocabulary transform
                        # from_ref uses. OPTIONAL + backward-compatible: omit it and the report
                        # reads the terminal (last) transform output, as before. CRITICAL when a
                        # workflow has a MAIN report + a side-branch QC/anomaly report: the main
                        # summary must read the main lineage (e.g. an aggregate step), NOT the QC
                        # subset — without from_ref both collapse onto the last (QC) step and the
                        # main report comes out EMPTY.
                        "from_ref": {
                            "type": "string",
                            "description": (
                                "The data this deliverable reads — a source display-name or a "
                                "prior step id (e.g. 'T2' for the aggregate step). Omit to read "
                                "the LAST transform's output. Set it when the process BRANCHES "
                                "(e.g. a main 'summary by shop' report reads the aggregate step "
                                "T-agg, while a 'rows with null cost' QC report reads the QC "
                                "filter step) so each report reads its OWN producer."
                            ),
                        },
                    },
                },
            },
            "checks": CHECKS_SCHEMA,
            "checks_approver": CHECKS_APPROVER_SCHEMA,
            "schedule": {
                "type": "object",
                "required": ["mode"],
                "additionalProperties": True,
                "properties": {
                    "mode": {"type": "string", "enum": list(schedule_modes)},
                    # OPTIONAL: present only when mode == "cron" (cross-validated in code).
                    "cron": {"type": "string"},
                },
            },
        },
    }


# A BRANCHED-DAG worked example for the tool (intake-dag-wiring R-2): two independent
# branches each filtering a different source, joined by number, then a difference filter.
# Shipped as ``input_examples`` so the model has a concrete wiring pattern to imitate when
# a real reconcile reads >1 source. (We do NOT set ``strict`` on the tool: strict tool-use
# requires a CLOSED schema — additionalProperties:false + every field required — which
# conflicts with the intake schema's intentional ``additionalProperties:true`` forward-compat.
# Reliability here comes from the declared ref fields + this example + the forced tool_choice.)
_BRANCHED_DAG_EXAMPLE: dict[str, Any] = {
    "goal": "Đối soát hóa đơn CQT với Báo cáo nội bộ, xuất các dòng lệch.",
    "sources": [
        {"name": "CQT", "kind": "file", "auth": "none", "match": "*.xlsx", "role": "input",
         "description": "Hóa đơn của cơ quan thuế."},
        {"name": "Báo cáo nội bộ", "kind": "file", "auth": "none", "match": "*.csv", "role": "input",
         "description": "Báo cáo hóa đơn nội bộ (BI)."},
        {"name": "Danh sách lệch", "kind": "file", "auth": "none", "role": "output",
         "description": "Các dòng hóa đơn lệch giữa hai nguồn."},
    ],
    "sessions": [],
    "transforms": [
        # filter params = the STRUCTURED {mode, match, conditions[]} list — the SAME shape the
        # FE FilterPicker fills + filter_rules_or_issue composes into a valid expr, and the ONLY
        # filter shape we teach the LLM to imitate (NEVER a prose/boolean predicate STRING, which
        # the expr engine REFUSES). This example must itself BUILD (R-6), so it models the
        # buildable structured shape: op is a SYMBOL ('==', '!=') not a word ('equals').
        {"op": "filter",
         "params": {"mode": "keep", "match": "all",
                    "conditions": [{"column": "Trạng thái", "op": "==", "value": "Hợp lệ"}]},
         "from_ref": "CQT", "description": "Lọc hóa đơn hợp lệ từ CQT."},
        {"op": "filter",
         "params": {"mode": "keep", "match": "all",
                    "conditions": [{"column": "Đã cấp số", "op": "==", "value": "True"}]},
         "from_ref": "Báo cáo nội bộ", "description": "Lọc hóa đơn đã cấp số từ Báo cáo nội bộ."},
        # reconcile ``key`` is a LIST of column names (a scalar string is split char-by-char
        # by the builder's list() normalization — "Số HĐ" → ['S','ố',' ','H','Đ']).
        {"op": "reconcile", "params": {"key": ["Số HĐ"]}, "left_ref": "T1", "right_ref": "T2",
         "description": "Đối chiếu hai nhánh đã lọc theo số hóa đơn."},
        {"op": "filter",
         "params": {"mode": "keep", "match": "all",
                    "conditions": [{"column": "Chênh lệch", "op": "!=", "value": "0"}]},
         "from_ref": "T3", "description": "Chỉ giữ các dòng lệch."},
    ],
    "output": [{"name": "Danh sách lệch", "format": "xlsx", "description": "Các dòng hóa đơn lệch."}],
    "schedule": {"mode": "manual"},
}


# A worked BRANCHED-OUTPUT example (intake-dag-wiring, output branch): ONE source whose
# MAIN deliverable is an AGGREGATE summary while a SECOND deliverable is a side-branch QC
# list. This is the pattern that, WITHOUT per-output ``from_ref``, mis-builds into "both
# reports read the last (QC) transform → the main summary comes out EMPTY". It teaches the
# model to: (1) emit an explicit ``group`` (aggregate) step for a "tổng hợp/summary BY X"
# deliverable, and (2) route each output to its OWN producer via ``output[].from_ref`` — the
# summary reads the aggregate step (T2), the QC list reads the QC filter step (T3). Both
# the QC filter and the aggregate branch OFF the same cleaned data (T1) via ``from_ref``.
_BRANCH_OUTPUT_EXAMPLE: dict[str, Any] = {
    "goal": "Tổng hợp doanh thu theo vùng và liệt kê các dòng thiếu giá vốn để kiểm tra.",
    "sources": [
        {"name": "Báo cáo bán hàng", "kind": "file", "auth": "none", "match": "*.csv",
         "role": "input", "description": "Báo cáo giao dịch bán hàng theo ngày."},
        {"name": "Doanh thu theo vùng", "kind": "file", "auth": "none", "role": "output",
         "description": "Bảng tổng hợp doanh thu từng vùng."},
        {"name": "Dòng thiếu giá vốn", "kind": "file", "auth": "none", "role": "output",
         "description": "Các dòng giao dịch thiếu giá vốn để kiểm tra chất lượng."},
    ],
    "sessions": [],
    "transforms": [
        # T1 — clean the data (drop the obviously-invalid rows). The MAIN lineage tail.
        {"op": "filter",
         "params": {"mode": "keep", "match": "all",
                    "conditions": [{"column": "Doanh thu", "op": "!=", "value": "0"}]},
         "description": "Giữ các dòng có doanh thu khác 0."},
        # T2 — the AGGREGATE that the MAIN summary deliverable reads (a "summary BY region"
        # MUST be a group step, not a raw row dump). Reads the cleaned data (T1).
        {"op": "group",
         "params": {"by": ["Vùng"], "agg": {"Doanh thu": "sum", "Giá vốn": "sum"}},
         "from_ref": "T1", "description": "Tổng hợp doanh thu, giá vốn theo từng vùng."},
        # T3 — a SIDE-BRANCH QC filter (detect rows missing cost), reading the SAME cleaned
        # data (T1), NOT chained after the aggregate. It feeds ONLY the QC deliverable.
        {"op": "filter",
         "params": {"mode": "keep", "match": "all",
                    "conditions": [{"column": "Giá vốn", "op": "==", "value": "null"}]},
         "from_ref": "T1", "description": "Phát hiện các dòng thiếu giá vốn (giá vốn null)."},
    ],
    "output": [
        # The MAIN summary reads the AGGREGATE step (T2) — NOT the last transform.
        {"name": "Doanh thu theo vùng", "format": "xlsx", "from_ref": "T2",
         "description": "Bảng tổng hợp doanh thu, giá vốn theo từng vùng."},
        # The QC list reads the QC filter step (T3).
        {"name": "Dòng thiếu giá vốn", "format": "xlsx", "from_ref": "T3",
         "description": "Các dòng giao dịch thiếu giá vốn."},
    ],
    "schedule": {"mode": "manual"},
}


def build_intake_tool_schema(intake_schema: dict[str, Any]) -> dict[str, Any]:
    """Wrap ``intake_schema`` in the Anthropic tool_use envelope (``submit_intake``)."""
    return {
        "name": "submit_intake",
        "description": (
            "Submit the structured intake extracted from the requirement document. "
            "Extract ONLY — do NOT compose a workflow graph, agents, or edges."
        ),
        "input_schema": intake_schema,
        # Worked examples the model imitates:
        #  * _BRANCHED_DAG_EXAMPLE — transforms reading >1 source (from_ref/left_ref/right_ref)
        #    so a real multi-source reconcile builds.
        #  * _BRANCH_OUTPUT_EXAMPLE — a MAIN aggregate summary + a side-branch QC list, each
        #    routed to its OWN producer via output[].from_ref (the empty-main-report fix) +
        #    an explicit group step for a "summary BY X" deliverable.
        "input_examples": [_BRANCHED_DAG_EXAMPLE, _BRANCH_OUTPUT_EXAMPLE],
    }


def build_mapped_proposal_schema(primitive_kinds: tuple[str, ...]) -> dict[str, Any]:
    """Build the MappedProposal JSON Schema (element→primitive, NOT a graph)."""
    return {
        "$schema": "http://json-schema.org/draft-07/schema#",
        "title": "MappedProposal",
        "type": "object",
        "required": ["mapped", "unmapped", "readiness"],
        "additionalProperties": True,
        "properties": {
            "mapped": {
                "type": "array",
                "description": "One entry per extracted element that resolves to a primitive.",
                "items": {
                    "type": "object",
                    "required": [
                        "element_ref", "primitive_kind", "primitive",
                        "confidence", "rationale", "unknown",
                    ],
                    "additionalProperties": True,
                    "properties": {
                        "element_ref": {
                            "type": "string",
                            "description": (
                                "Stable pointer back to the IntakeSchema element, e.g. "
                                "'sources[0]', 'transforms[2]', 'output[0]'."
                            ),
                        },
                        "primitive_kind": {"type": "string", "enum": list(primitive_kinds)},
                        "primitive": {
                            "type": "string",
                            "description": (
                                "The concrete primitive id: an op kind, an agent-type id, "
                                "a tool name, or a source-primitive label. MAY be empty "
                                "when unknown is true (no primitive could be assigned)."
                            ),
                        },
                        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                        "rationale": {
                            "type": "string",
                            "description": "One-line human explanation shown in the assessment surface.",
                        },
                        "unknown": {
                            "type": "boolean",
                            "description": (
                                "True ⇒ the element could not be mapped to a supported, "
                                "buildable primitive (drives map-or-refuse). A true entry "
                                "SHOULD have a matching unmapped[] seed."
                            ),
                        },
                    },
                },
            },
            "unmapped": {
                "type": "array",
                "description": (
                    "Map-or-refuse seeds (R-07): elements with no supported capability. "
                    "Phase 6 turns each into a propose_type + a dev notification + a "
                    "user-facing #REF, and BLOCKS activation until resolved."
                ),
                "items": {
                    "type": "object",
                    "required": ["requirement", "reason", "needs_capability"],
                    "additionalProperties": True,
                    "properties": {
                        "requirement": {
                            "type": "string",
                            "description": "What the user asked for that we cannot build today.",
                        },
                        "reason": {
                            "type": "string",
                            "description": "Why it cannot be mapped (e.g. 'pivot op not built').",
                        },
                        "needs_capability": {
                            "type": "string",
                            "description": (
                                "The capability/agent-type/op that would have to exist — the "
                                "subject of the propose_type request."
                            ),
                        },
                    },
                },
            },
            "readiness": {
                "type": "object",
                "required": ["ok", "issues"],
                "additionalProperties": True,
                "properties": {
                    "ok": {
                        "type": "boolean",
                        "description": "True iff the proposal is activatable (no blocking unmapped/issues).",
                    },
                    "issues": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Named, user-facing blockers for the readiness checklist (R-04).",
                    },
                },
            },
        },
    }


# ── Frozen example fixtures (golden, stable across both lanes) ───────────────────

#: A worked, schema-valid example — the tax-invoice reconciliation pilot (OQ-1):
#: a BI portal (login) + an uploaded CQT file → join on invoice key → group-sum →
#: derive the difference → filter non-zero → an Excel discrepancy report, monthly.
INTAKE_EXAMPLE: dict[str, Any] = {
    "goal": "Đối soát hóa đơn giữa cổng BI và file CQT, xuất các dòng chênh lệch.",
    "sources": [
        {
            "name": "Cổng BI",
            "kind": "portal",
            "auth": "login",
            "role": "input",
            "description": "Cổng báo cáo BI, đăng nhập một lần để tải dữ liệu hóa đơn.",
        },
        {
            "name": "File CQT",
            "kind": "file",
            "auth": "none",
            "match": "*.xlsx",
            "role": "input",
            "description": "File hóa đơn của cơ quan thuế do người dùng tải lên.",
        },
        {
            "name": "Báo cáo chênh lệch",
            "kind": "file",
            "auth": "none",
            "role": "output",
            "description": "File Excel các dòng hóa đơn lệch giữa hai nguồn.",
        },
    ],
    "sessions": [
        {"portal": "Cổng BI", "login_kind": "login"},
    ],
    "transforms": [
        {
            "op": "join",
            "params": {"on": ["Số HĐ", "Ký hiệu"], "how": "outer"},
            # Dataflow refs (R-1): the join fans in the two SOURCES by name.
            "left_ref": "Cổng BI",
            "right_ref": "File CQT",
            "description": "Ghép dữ liệu BI và CQT theo số + ký hiệu hóa đơn.",
        },
        {
            "op": "group",
            "params": {"by": ["Ngày", "Ký hiệu", "Số HĐ"], "agg": {"Tiền chưa VAT": "sum", "Tiền VAT": "sum"}},
            "from_ref": "T1",  # reads the join (step 1) output
            "description": "Gộp theo ngày/ký hiệu/số HĐ và cộng tiền.",
        },
        {
            "op": "derive",
            # STRUCTURED no-expression derive {as, kind, left, right} — the PREFERRED,
            # buildable shape the LLM imitates (the no-typing "Tạo cột" picker form). left/right
            # are the grouped SUM columns, whose headers carry SPACES + Vietnamese accents
            # ("sum_Tiền chưa VAT", "sum_Tiền VAT"). _normalize_derivations composes this as
            # col["sum_Tiền chưa VAT"] - col["sum_Tiền VAT"], which the expr engine ACCEPTS —
            # a BARE spaced name in a free expr would be a SyntaxError (the P1-D exposure this
            # teaching closes, mirroring the structured-filter fix).
            "params": {"as": "CL", "kind": "sub",
                       "left": "sum_Tiền chưa VAT", "right": "sum_Tiền VAT"},
            "from_ref": "T2",
            "description": "Tính chênh lệch tiền giữa hai nguồn.",
        },
        {
            "op": "filter",
            # STRUCTURED condition list (the taught + buildable shape) — never a prose
            # "expr: CL != 0" predicate STRING (the engine refuses prose).
            "params": {"mode": "keep", "match": "all",
                       "conditions": [{"column": "CL", "op": "!=", "value": "0"}]},
            "from_ref": "T3",
            "description": "Chỉ giữ các dòng có chênh lệch khác 0.",
        },
    ],
    "output": [
        {
            "name": "Báo cáo chênh lệch",
            "format": "xlsx",
            "description": "Các dòng hóa đơn lệch giữa BI và CQT.",
        },
    ],
    "schedule": {"mode": "cron", "cron": "0 9 1 * *"},
}

#: A worked, schema-valid MappedProposal for :data:`INTAKE_EXAMPLE` — buildable
#: join/group sources mapped, no unmapped seeds (a clean, ready proposal).
MAPPED_PROPOSAL_EXAMPLE: dict[str, Any] = {
    "mapped": [
        {
            "element_ref": "sources[0]",
            "primitive_kind": "source",
            "primitive": "portal-fetch",
            "confidence": 0.9,
            "rationale": "Cổng BI cần đăng nhập một lần → portal-fetch có phiên.",
            "unknown": False,
        },
        {
            "element_ref": "transforms[0]",
            "primitive_kind": "transform",
            "primitive": "merge",
            "confidence": 0.88,
            "rationale": "join theo khóa hóa đơn → op merge (mode=join).",
            "unknown": False,
        },
        {
            "element_ref": "transforms[1]",
            "primitive_kind": "transform",
            "primitive": "aggregate",
            "confidence": 0.86,
            "rationale": "group-by + cộng tiền → op aggregate.",
            "unknown": False,
        },
    ],
    "unmapped": [],
    "readiness": {"ok": True, "issues": []},
}
