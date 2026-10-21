"""Worked intake examples — pure DATA split out of ``intake_schema_defs`` (TD-0177).

* the two tool ``input_examples`` (a branched DAG + a main/side-branch output) the
  extractor model imitates;
* the frozen golden fixtures :data:`INTAKE_EXAMPLE` / :data:`MAPPED_PROPOSAL_EXAMPLE`.

Import them through ``intake_schema`` (public API) or ``intake_schema_defs`` (re-export);
this private module exists only to keep those files under the 500-LOC guardrail.
"""
from __future__ import annotations

from typing import Any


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
