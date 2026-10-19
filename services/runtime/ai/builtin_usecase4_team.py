"""Builtin usecase-4 team — Inventory / stock-movement audit (AC-4).

The SINGLE SOURCE OF TRUTH for the seedable warehouse stock-audit team: pure
JSON-serializable dicts of the deterministic operation kinds (NO pandas, no test
imports), safe to import from the production app at boot. The orchestrator
``builtin_usecase_teams`` compiles + seeds these; the golden test fixture
(``services/tests/fixtures/usecases/usecase4_inventory_audit.py``) re-exports them
and layers DataFrame fixtures + assertions on top — so the live team and the golden
team are byte-identical (no duplication, no drift).

Split from ``builtin_usecase_teams`` purely to keep each file under the 500-LOC
guardrail (and the verbose demo records live in the sibling
``builtin_usecase4_data`` module): this module is the hand-authored skill-spec DATA;
the orchestrator module is the build/seed BEHAVIOUR.

Team graph (producer → consumer):

    ingest_a ─┐
              ├─ merge_feeds ─ clean_movements ─ derive_sign ─ aggregate_by_sku ─┐
    ingest_b ─┘                                                                  │
                                                                                 ├─ derive_expected ─┬─ detect_negative
    ingest_balance ──────────────────────────────────────────────────────────  ┘                   │
                                                                                                     └─ reconcile_closing ─ compute_variance ─ score_severity ─┬─ report_audit
                                                                                                                                                               └─ approval_summary

Source skills are TRUE sources (no user upload): ``ingest_a`` / ``ingest_b`` each
lead with a real ``fetch`` op (source="recording") whose bytes are supplied
deterministically from an embedded snapshot (``USECASE4_FETCH_SNAPSHOTS`` below),
then clean the fetched frame. ``ingest_balance`` already fetches the balance table.
So a one-click live run needs NO upload, and the golden injects the SAME records.

Operation-kind coverage (7 distinct kinds): ``fetch`` (the two scan feeds + the
balance table via deterministic snapshots — the I/O boundary kind, no live portal),
``transform`` (drop_rows / fill / cast / derive / rename / keep_rows), ``merge``
(concat + join), ``aggregate`` (group-by SKU + a global approval roll-up),
``reconcile`` (expected vs reported closing), ``detect`` (negative-stock oversell),
``report`` (column-select).

RESERVED-NAME FOOT-GUN: the Executor hard-codes three activity names
(``detect_anomalies``, ``reconcile_bi_cqt``, ``write_reports``) as tax-pipeline
LLM-narrative triggers. A compiled step's ``activity`` is None so its
``activity_name`` falls through to the NODE ID — naming a skill one of those three
would silently re-arm the LLM narrative path and break the NO-LLM contract. This
team uses ``detect_negative`` / ``report_audit`` (non-colliding).
"""

from __future__ import annotations

from .builtin_usecase4_data import (
    USECASE4_BALANCE_RECORDS,
    USECASE4_SOURCE_A_RECORDS,
    USECASE4_SOURCE_B_RECORDS,
)

# The default movement type a blank ``movement_type`` cell is filled with. A
# scanner that fails to tag a scan is treated as a receipt (``in``) — the
# conservative default for a goods-received line. Deterministic constant; the
# golden asserts the filled S004 receipt nets +75, so a divergence fails loudly.
DEFAULT_MOVEMENT_TYPE = "in"

_NO_CODE_GEN = {"escape_hatch": False, "custom_python": None}


def _spec(
    skill_id: str,
    name: str,
    skill_type: str,
    mission: str,
    inputs: list[dict],
    output: str,
    operations: list[dict],
    *,
    acceptance: list[dict] | None = None,
) -> dict:
    """Assemble one skill_spec with the common boilerplate filled in."""
    return {
        "skill_id": skill_id,
        "name": name,
        "skill_type": skill_type,
        "mission": mission,
        "inputs": inputs,
        "outputs": [{"name": output, "type": "table"}],
        "operations": operations,
        "acceptance_criteria": acceptance or [],
        "code_gen": dict(_NO_CODE_GEN),
        "provenance": {
            "source_br": [],
            "generated_by": "hand_authored_golden",
            "confidence": 1.0,
        },
        "version": 1,
    }


# ── 1. ingest_a / ingest_b: fetch the recorded scan feed, drop blanks, cast qty ─
# TRUE source skills (no upstream frame): each leads with a real ``fetch`` op
# (source="recording") whose bytes are supplied deterministically from an embedded
# snapshot (``USECASE4_FETCH_SNAPSHOTS``) — so a one-click live run needs NO upload
# and the golden injects the SAME records. The cleaning (drop the blank footer, cast
# qty) then runs on the fetched frame.

_ingest_a = _spec(
    "ingest_a", "An Nhập A", "fetch",
    "Nạp feed quét kho A (máy quét cầm tay) từ bản ghi đã thu, bỏ dòng trống, ép kiểu số lượng.",
    [],
    "feed_a",
    [
        {"id": "op_src_a", "kind": "fetch",
         "params": {"source": "recording", "recording_id": "scan_feed_a_2026_05"}},
        {"id": "feed_a", "kind": "transform", "input_ref": "op_src_a.output",
         "params": {"rules": [
             {"type": "drop_rows", "predicate": "expr: sku == null"},
             {"type": "cast", "field": "qty", "to_type": "float"},
         ]}},
    ],
)

_ingest_b = _spec(
    "ingest_b", "An Nhập B", "fetch",
    "Nạp feed WMS B (API dump) từ bản ghi đã thu, bỏ dòng trống, ép kiểu số lượng.",
    [],
    "feed_b",
    [
        {"id": "op_src_b", "kind": "fetch",
         "params": {"source": "recording", "recording_id": "wms_feed_b_2026_05"}},
        {"id": "feed_b", "kind": "transform", "input_ref": "op_src_b.output",
         "params": {"rules": [
             {"type": "drop_rows", "predicate": "expr: sku == null"},
             {"type": "cast", "field": "qty", "to_type": "float"},
         ]}},
    ],
)

# ── 2. merge_feeds: concat-merge the two scan feeds into one stream ───────────

_merge_feeds = _spec(
    "merge_feeds", "An Gộp Nguồn", "transform",
    "Gộp hai feed quét kho A+B thành một luồng (concat), kỳ vọng đúng 2 phần.",
    [
        {"name": "feed_a", "type": "table", "source": "skill"},
        {"name": "feed_b", "type": "table", "source": "skill"},
    ],
    "movements_raw",
    [{
        "id": "movements_raw", "kind": "merge", "input_ref": ["feed_a", "feed_b"],
        "params": {"mode": "concat", "expected_parts": 2, "on_missing_part": "fail"},
    }],
)

# ── 3. clean_movements: drop null-SKU rows, fill the missing movement_type ────

_clean_movements = _spec(
    "clean_movements", "An Làm Sạch", "transform",
    "Làm sạch luồng nhập/xuất: bỏ dòng thiếu SKU, điền loại di chuyển còn trống.",
    [{"name": "movements_raw", "type": "table", "source": "skill"}],
    "movements_clean",
    [{
        "id": "movements_clean", "kind": "transform", "input_ref": "movements_raw",
        "params": {"rules": [
            {"type": "drop_rows", "predicate": "expr: sku == null"},
            {"type": "fill", "field": "movement_type", "value": DEFAULT_MOVEMENT_TYPE},
        ]},
    }],
    acceptance=[{
        "id": "AC-MOVEMENT-TYPE-NO-NULLS", "kind": "no_nulls",
        "expect": "movement_type",
        "source_br": ["BR-INV-FILL-TYPE"],
    }],
)

# ── 4. derive_sign: derive a signed quantity (in = +qty, out = -qty) ──────────

_derive_sign = _spec(
    "derive_sign", "An Gắn Dấu", "transform",
    "Gắn dấu số lượng: nhập (+qty), xuất (-qty), để tổng hợp ra biến động ròng.",
    [{"name": "movements_clean", "type": "table", "source": "skill"}],
    "movements_signed",
    [{
        "id": "movements_signed", "kind": "transform", "input_ref": "movements_clean",
        "params": {"rules": [
            {
                "type": "derive", "field": "signed_qty",
                "value": "expr: qty if movement_type == 'in' else -qty",
            },
        ]},
    }],
)

# ── 5. aggregate_by_sku: net movement + line count per SKU ────────────────────

_aggregate_by_sku = _spec(
    "aggregate_by_sku", "An Tổng Hợp", "transform",
    "Tổng hợp theo SKU: biến động ròng (tổng số lượng có dấu) và số dòng di chuyển.",
    [{"name": "movements_signed", "type": "table", "source": "skill"}],
    "sku_net",
    [{
        "id": "sku_net", "kind": "aggregate", "input_ref": "movements_signed",
        "params": {
            "group_by": ["sku"],
            "aggregations": [
                {"field": "signed_qty", "func": "sum", "as": "net_movement"},
                {"field": "sku", "func": "count", "as": "line_count"},
            ],
        },
    }],
)

# ── 6. ingest_balance: bring in the opening/closing balance via a fetch snapshot

_ingest_balance = _spec(
    "ingest_balance", "An Số Dư", "fetch",
    "Nạp bảng số dư đầu kỳ + số dư cuối kỳ đã khai báo (qua bản ghi cố định).",
    [],
    "balance",
    [{
        "id": "op_fetch_balance", "kind": "fetch",
        "params": {"source": "recording", "recording_id": "stock_balance_2026_05"},
    }],
)

# ── 7. derive_expected: join net movement to balances, derive expected closing ─
# expected_closing = opening_balance + net_movement.

_derive_expected = _spec(
    "derive_expected", "An Dự Tính", "transform",
    "Ghép biến động ròng với số dư đầu kỳ, tính số dư cuối kỳ kỳ vọng.",
    [
        {"name": "sku_net", "type": "table", "source": "skill"},
        {"name": "balance", "type": "table", "source": "skill"},
    ],
    "expected_table",
    [
        {
            "id": "op_join_balance", "kind": "merge",
            "input_ref": ["sku_net", "balance"],
            "params": {"mode": "join", "join_key": ["sku"], "join_how": "left"},
        },
        {
            "id": "expected_table", "kind": "transform",
            "input_ref": "op_join_balance.output",
            "params": {"rules": [
                {
                    "type": "derive", "field": "expected_closing",
                    "value": "expr: opening_balance + net_movement",
                },
            ]},
        },
    ],
)

# ── 8. detect_negative: flag SKUs that end with negative stock (oversell) ──────
# Terminal evaluator (no downstream consumer) — its findings are asserted directly.

_detect_negative = _spec(
    "detect_negative", "An Cảnh Báo", "detect",
    "Phát hiện tồn kho âm: số dư cuối kỳ kỳ vọng nhỏ hơn 0 (xuất vượt tồn).",
    [{"name": "expected_table", "type": "table", "source": "skill"}],
    "negative_findings",
    [{
        "id": "negative_findings", "kind": "detect", "input_ref": "expected_table",
        "params": {"checks": [
            {
                "id": "negative_stock",
                "predicate": "expr: expected_closing < 0",
                "severity": "error",
            },
        ]},
    }],
)

# ── 9. reconcile_closing: reconcile expected vs reported closing per SKU ───────
# Build a left view (sku, closing = expected) and a right view (sku, closing =
# reported) by renaming, then reconcile on sku comparing ``closing``. The op emits
# ``closing_left`` (expected) / ``closing_right`` (reported) + a ``_match`` status.

_reconcile_closing = _spec(
    "reconcile_closing", "An Đối Chiếu", "reconcile",
    "Đối chiếu số dư cuối kỳ kỳ vọng với số dư đã khai báo theo SKU.",
    [{"name": "expected_table", "type": "table", "source": "skill"}],
    "recon",
    [
        {
            "id": "op_expected_view", "kind": "transform", "input_ref": "expected_table",
            "params": {"rules": [
                {"type": "keep_rows", "predicate": "expr: sku != null"},
                {"type": "rename", "map": {"expected_closing": "closing"}},
            ]},
        },
        {
            "id": "op_reported_view", "kind": "transform", "input_ref": "expected_table",
            "params": {"rules": [
                {"type": "keep_rows", "predicate": "expr: sku != null"},
                {"type": "rename", "map": {"reported_closing": "closing"}},
            ]},
        },
        {
            "id": "recon", "kind": "reconcile",
            "params": {
                "left_ref": "op_expected_view.output",
                "right_ref": "op_reported_view.output",
                "key": ["sku"],
                "compare_fields": ["closing"],
                "tolerance": 0,
                "on_mismatch": "flag",
            },
        },
    ],
)

# ── 10. compute_variance: derive the closing variance (expected - reported) ────

_compute_variance = _spec(
    "compute_variance", "An Lệch", "transform",
    "Tính chênh lệch số dư: kỳ vọng (closing_left) trừ đã khai báo (closing_right).",
    [{"name": "recon", "type": "table", "source": "skill"}],
    "variance_table",
    [{
        "id": "variance_table", "kind": "transform", "input_ref": "recon",
        "params": {"rules": [
            {
                "type": "derive", "field": "variance",
                "value": "expr: closing_left - closing_right",
            },
        ]},
    }],
)

# ── 11. score_severity: derive a per-SKU severity + an attention flag ──────────
# severity = (2 if expected closing < 0 [oversell]) + (1 if |variance| > 0).
# flag = 1 if severity > 0 else 0 (drives the approval roll-up's flagged count).

_score_severity = _spec(
    "score_severity", "An Chấm Điểm", "evaluator",
    "Chấm điểm mức nghiêm trọng mỗi SKU: tồn âm (+2) và sai lệch số dư (+1).",
    [{"name": "variance_table", "type": "table", "source": "skill"}],
    "scored",
    [{
        "id": "scored", "kind": "transform", "input_ref": "variance_table",
        "params": {"rules": [
            {
                "type": "derive", "field": "severity",
                "value": (
                    "expr: (2 if closing_left < 0 else 0) + "
                    "(1 if abs(variance) > 0 else 0)"
                ),
            },
            {
                "type": "derive", "field": "flag",
                "value": (
                    "expr: 1 if ((2 if closing_left < 0 else 0) + "
                    "(1 if abs(variance) > 0 else 0)) > 0 else 0"
                ),
            },
        ]},
    }],
    acceptance=[{
        "id": "AC-SEVERITY-NON-NEGATIVE", "kind": "value_range",
        "expect": "expr: min_val(scored.severity) >= 0",
        "source_br": ["BR-INV-SEVERITY"],
    }],
)

# ── 12. report_audit: select the final audit-report columns ───────────────────

_report_audit = _spec(
    "report_audit", "An Báo Cáo", "report",
    "Lập báo cáo kiểm kê: SKU, số dư kỳ vọng/khai báo, chênh lệch, mức nghiêm trọng.",
    [{"name": "scored", "type": "table", "source": "skill"}],
    "audit_report",
    [{
        "id": "audit_report", "kind": "report", "input_ref": "scored",
        "params": {
            "format": "csv",
            "columns": ["sku", "closing_left", "closing_right", "variance", "severity"],
            "filename": "inventory_audit_report.csv",
        },
    }],
)

# ── 13. approval_summary: a single global-aggregate approval roll-up row ───────
# total_skus = count, flagged_skus = sum(flag), total_severity = sum(severity).

_approval_summary = _spec(
    "approval_summary", "An Phê Duyệt", "evaluator",
    "Tổng kết phê duyệt: số SKU kiểm, số SKU cần xử lý, tổng điểm nghiêm trọng.",
    [{"name": "scored", "type": "table", "source": "skill"}],
    "summary",
    [{
        "id": "summary", "kind": "aggregate", "input_ref": "scored",
        "params": {
            "group_by": [],
            "aggregations": [
                {"field": "sku", "func": "count", "as": "total_skus"},
                {"field": "flag", "func": "sum", "as": "flagged_skus"},
                {"field": "severity", "func": "sum", "as": "total_severity"},
            ],
        },
    }],
)


#: The canonical >=10-skill usecase-4 team (single source of truth). The golden
#: fixture re-exports this exact list; the live seed compiles it.
USECASE4_SKILL_SPECS: list[dict] = [
    _ingest_a, _ingest_b, _merge_feeds, _clean_movements, _derive_sign,
    _aggregate_by_sku, _ingest_balance, _derive_expected, _detect_negative,
    _reconcile_closing, _compute_variance, _score_severity, _report_audit,
    _approval_summary,
]


def _node(skill_id: str, label: str) -> dict:
    return {"id": skill_id, "data": {"label": label}}


#: The team graph (producer → consumer). See module docstring for the diagram.
USECASE4_GRAPH: dict = {
    "nodes": [_node(s["skill_id"], s["name"]) for s in USECASE4_SKILL_SPECS],
    "edges": [
        {"source": "ingest_a", "target": "merge_feeds"},
        {"source": "ingest_b", "target": "merge_feeds"},
        {"source": "merge_feeds", "target": "clean_movements"},
        {"source": "clean_movements", "target": "derive_sign"},
        {"source": "derive_sign", "target": "aggregate_by_sku"},
        {"source": "aggregate_by_sku", "target": "derive_expected"},
        {"source": "ingest_balance", "target": "derive_expected"},
        {"source": "derive_expected", "target": "detect_negative"},
        {"source": "derive_expected", "target": "reconcile_closing"},
        {"source": "reconcile_closing", "target": "compute_variance"},
        {"source": "compute_variance", "target": "score_severity"},
        {"source": "score_severity", "target": "report_audit"},
        {"source": "score_severity", "target": "approval_summary"},
    ],
}


# Fetch snapshots keyed ``step_id → {op_id: records}`` — EVERY ``fetch`` op in the
# team is covered (the two source feeds + the balance table), so a one-click run
# (empty inputs) feeds them all deterministically. The records live in the sibling
# ``builtin_usecase4_data`` module (kept this file under the 500-LOC guardrail).
USECASE4_FETCH_SNAPSHOTS = {
    "ingest_a": {"op_src_a": USECASE4_SOURCE_A_RECORDS},
    "ingest_b": {"op_src_b": USECASE4_SOURCE_B_RECORDS},
    "ingest_balance": {"op_fetch_balance": USECASE4_BALANCE_RECORDS},
}


# Stable identity for the seeded builtin team (idempotent upsert key).
USECASE4_WORKFLOW_ID = "usecase4_inventory_audit"
USECASE4_WORKFLOW_NAME = "Usecase 4 — Kiểm kê biến động tồn kho"
USECASE4_DOMAIN = "finance"
# Tenant ownership: workflows are tenant-scoped DATA (the /workflows list filters
# strictly by tenant_id). FPTShop owns the demo team. The tenant is NOT a security
# boundary — the JWT chain still binds at request time — but a NULL tenant would be
# invisible to every tenant, so we stamp a concrete one.
USECASE4_TENANT_ID = "fptshop"
USECASE4_OWNER_ROLE = "finance.analyst"

__all__ = [
    "DEFAULT_MOVEMENT_TYPE",
    "USECASE4_SKILL_SPECS",
    "USECASE4_GRAPH",
    "USECASE4_SOURCE_A_RECORDS",
    "USECASE4_SOURCE_B_RECORDS",
    "USECASE4_BALANCE_RECORDS",
    "USECASE4_FETCH_SNAPSHOTS",
    "USECASE4_WORKFLOW_ID",
    "USECASE4_WORKFLOW_NAME",
    "USECASE4_DOMAIN",
    "USECASE4_TENANT_ID",
    "USECASE4_OWNER_ROLE",
]
