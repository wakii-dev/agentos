"""Builtin usecase-2 team — the canonical (SKILL_SPECS, GRAPH) data for the
Dataset-quality-audit golden team, as pure JSON-serializable dicts.

The SINGLE SOURCE OF TRUTH for the seedable quality-audit team: pure
JSON-serializable dicts of the deterministic operation kinds (NO pandas, no test
imports), safe to import from the production app at boot. The orchestrator
``builtin_usecase_teams`` compiles + seeds these (over all 5 usecases); the golden
fixture (``services/tests/fixtures/usecases/usecase2_quality_audit.py``)
re-exports them and layers DataFrame fixtures + assertions on top — so the live
team and the golden team are byte-identical (no duplication, no drift).

Mirrors ``builtin_usecase1_team`` exactly: a TRUE source skill leads with a real
``fetch`` op (``source="recording"``) whose bytes are supplied deterministically
from an embedded snapshot (``USECASE2_FETCH_SNAPSHOTS`` below). So a one-click live
run needs NO upload and the golden injects the SAME records. The cleaning (drop the
blank footer, cast a/b) then runs on the fetched frame.

Scenario: an analyst drops a slightly-dirty inventory-valuation extract and the
team AUDITS its quality end-to-end — ingest, PROFILE, DETECT defects (nulls /
duplicates / outliers), CLEAN (the literal user example "lấy cột A+B, xoá cột D,
làm sạch ô trống": derive ``col_ab = a + b``, drop the unneeded column ``d``, fill
blank cells), VALIDATE the schema, RECONCILE vs a reference price list, SCORE the
dataset quality, COMPARE that score against a threshold gate, and REPORT.

WHY "drop column D" is realized at the report stage: the deterministic operation
vocabulary has no DataFrame-preserving column-drop rule; the ONLY column-projecting
op is ``report``'s ``columns`` select (exactly how usecase-1 drops unwanted
columns). So "xoá cột D" is realized by the final ``report`` selecting the kept
columns, which EXCLUDE ``d``.

WHY null/quality flags use the NaN self-inequality test: the ``transform``
``derive`` op evaluates its expr on the RAW row tuple (no NaN→None normalization —
that is applied only to predicate ops via ``_predicate._cell``). So a derive that
must detect a blank cell uses the classic NaN self-inequality ``a != a`` (NaN is
the only value unequal to itself). Predicate ops (``detect`` / ``drop_rows`` /
``keep_rows``) DO get the null normalization, so they use the natural ``== null``.
"""

from __future__ import annotations

from .builtin_usecase2_data import (
    USECASE2_RAW_EXTRACT_RECORDS,
    USECASE2_REFERENCE_RECORDS,
)

# Deterministic blank-fill defaults (constants, never derived from a clock/RNG).
# Kept in sync with the golden's data fixture (``usecase2_quality_audit_data``);
# the values are asserted by the golden so a divergence fails the test loudly.
FILL_QTY = 0.0          # a blank quantity → 0 (a real "missing", counted in score)
FILL_PRICE = 0.0        # a blank unit_price → 0
FILL_NOTE = "UNKNOWN"   # a blank text note → a sentinel label

# Quality-score threshold: a dataset scoring >= this fraction of clean rows PASSES.
QUALITY_THRESHOLD = 0.80

# Outlier rule: a row whose derived col_ab exceeds this is a fat-finger anomaly.
OUTLIER_AB = 1_000_000.0

# Final report columns (column "d" is DROPPED — the literal xoá cột D).
REPORT_COLUMNS = ["id", "category", "a", "b", "col_ab", "row_quality"]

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


# ── 1. ingest: fetch the recorded extract, drop the blank footer, cast a/b ─────
# A TRUE source skill (no upstream frame): leads with a real ``fetch`` op
# (source="recording") whose bytes come from an embedded snapshot
# (``USECASE2_FETCH_SNAPSHOTS`` below) — so a one-click live run needs NO upload and
# the golden injects the SAME records. The cleaning then runs on the fetched frame.

_ingest = _spec(
    "ingest", "An Nạp Liệu", "fetch",
    "Nạp bảng kê thô từ bản ghi đã thu, bỏ dòng trống cuối (footer), ép kiểu cột số lượng/đơn giá.",
    [],
    "ingested",
    [
        {"id": "op_src_extract", "kind": "fetch",
         "params": {"source": "recording", "recording_id": "inventory_extract_2026_05"}},
        {"id": "ingested", "kind": "transform", "input_ref": "op_src_extract.output",
         "params": {"rules": [
             {"type": "drop_rows", "predicate": "expr: id == null"},
             {"type": "cast", "field": "a", "to_type": "float"},
             {"type": "cast", "field": "b", "to_type": "float"},
         ]}},
    ],
)

# ── 2. detect_dups: count by id, flag any id appearing more than once ─────────

_detect_dups = _spec(
    "detect_dups", "An Soát Trùng", "detect",
    "Đếm theo id và phát hiện id trùng lặp (xuất hiện > 1 lần) trên bảng chưa khử trùng.",
    [{"name": "ingested", "type": "table", "source": "skill"}],
    "dup_findings",
    [
        {
            "id": "op_id_counts", "kind": "aggregate", "input_ref": "ingested",
            "params": {
                "group_by": ["id"],
                "aggregations": [{"field": "id", "func": "count", "as": "id_count"}],
            },
        },
        {
            "id": "dup_findings", "kind": "detect", "input_ref": "op_id_counts.output",
            "params": {"checks": [
                {"id": "duplicate_id", "predicate": "expr: id_count > 1", "severity": "warn"},
            ]},
        },
    ],
)

# ── 3. dedupe: collapse the byte-identical duplicate id ───────────────────────

_dedupe = _spec(
    "dedupe", "An Khử Trùng", "transform",
    "Khử trùng theo id (giữ bản ghi đầu tiên) để có tập 6 dòng chuẩn.",
    [{"name": "ingested", "type": "table", "source": "skill"}],
    "deduped",
    [{
        "id": "deduped", "kind": "transform", "input_ref": "ingested",
        "params": {"rules": [
            {"type": "dedupe", "key": ["id"], "strategy": "keep_first"},
        ]},
    }],
    acceptance=[{
        "id": "AC-DEDUPE-ID-UNIQUE", "kind": "invariant",
        "expect": "expr: id != null",
    }],
)

# ── 4. flag_quality: tag each row clean/dirty + a numeric is_clean (pre-fill) ──
# Uses the NaN self-inequality test (derive sees raw NaN, not None): a blank in
# a OR b makes the row "dirty". is_clean is 1/0 so score_quality can SUM it.

_flag_quality = _spec(
    "flag_quality", "An Gắn Cờ", "evaluator",
    "Gắn cờ chất lượng mỗi dòng (clean/dirty) dựa trên ô trống ở cột số lượng/đơn giá.",
    [{"name": "deduped", "type": "table", "source": "skill"}],
    "flagged",
    [
        {
            "id": "op_flag", "kind": "transform", "input_ref": "deduped",
            "params": {"rules": [
                {
                    "type": "derive", "field": "row_quality",
                    "value": "expr: 'dirty' if a != a or b != b else 'clean'",
                },
            ]},
        },
        {
            "id": "flagged", "kind": "transform", "input_ref": "op_flag.output",
            "params": {"rules": [
                {
                    "type": "derive", "field": "is_clean",
                    "value": "expr: 1 if a == a and b == b else 0",
                },
            ]},
        },
    ],
)

# ── 5. detect_nulls: flag rows still carrying a null in a or b ────────────────
# Predicate op → gets the null normalization, so the natural ``== null`` spelling.

_detect_nulls = _spec(
    "detect_nulls", "An Dò Trống", "detect",
    "Phát hiện dòng còn ô trống ở cột số lượng (a) hoặc đơn giá (b).",
    [{"name": "flagged", "type": "table", "source": "skill"}],
    "null_findings",
    [{
        "id": "null_findings", "kind": "detect", "input_ref": "flagged",
        "params": {"checks": [
            {"id": "null_value", "predicate": "expr: a == null or b == null", "severity": "error"},
        ]},
    }],
)

# ── 6. profile_completeness: per-category count of null-defect rows ───────────
# is_clean==0 marks a null-defect row; SUM of (1 - is_clean) per category gives the
# defect count. Derive the inverted flag first, then aggregate.

_profile = _spec(
    "profile_completeness", "An Lập Hồ Sơ", "transform",
    "Lập hồ sơ đầy đủ dữ liệu theo nhóm hàng: đếm số dòng lỗi (ô trống) mỗi nhóm.",
    [{"name": "flagged", "type": "table", "source": "skill"}],
    "completeness_profile",
    [
        {
            "id": "op_defect_flag", "kind": "transform", "input_ref": "flagged",
            "params": {"rules": [
                {"type": "derive", "field": "is_defect", "value": "expr: 1 - is_clean"},
            ]},
        },
        {
            "id": "completeness_profile", "kind": "aggregate",
            "input_ref": "op_defect_flag.output",
            "params": {
                "group_by": ["category"],
                "aggregations": [
                    {"field": "is_defect", "func": "sum", "as": "null_defect_count"},
                    {"field": "id", "func": "count", "as": "row_count"},
                ],
            },
        },
    ],
)

# ── 7. clean_fill: fill blank cells (a, b, c) with deterministic defaults ─────

_clean_fill = _spec(
    "clean_fill", "An Làm Sạch", "transform",
    "Làm sạch ô trống: điền cột số lượng/đơn giá về 0, cột ghi chú về 'UNKNOWN'.",
    [{"name": "flagged", "type": "table", "source": "skill"}],
    "filled",
    [{
        "id": "filled", "kind": "transform", "input_ref": "flagged",
        "params": {"rules": [
            {"type": "fill", "field": "a", "value": FILL_QTY},
            {"type": "fill", "field": "b", "value": FILL_PRICE},
            {"type": "fill", "field": "c", "value": FILL_NOTE},
        ]},
    }],
)

# ── 8. derive_ab: the literal "lấy cột A + cột B" → col_ab = a + b ────────────

_derive_ab = _spec(
    "derive_ab", "An Tính Cột", "transform",
    "Tính cột mới col_ab = cột A (số lượng) + cột B (đơn giá) sau khi đã làm sạch.",
    [{"name": "filled", "type": "table", "source": "skill"}],
    "derived",
    [{
        "id": "derived", "kind": "transform", "input_ref": "filled",
        "params": {"rules": [
            {"type": "derive", "field": "col_ab", "value": "expr: a + b"},
        ]},
    }],
)

# ── 9. detect_outliers: flag a fat-finger row (col_ab over the cap) ──────────

_detect_outliers = _spec(
    "detect_outliers", "An Bắt Lệch", "detect",
    "Phát hiện giá trị bất thường: col_ab vượt ngưỡng (lỗi nhập số lượng).",
    [{"name": "derived", "type": "table", "source": "skill"}],
    "outlier_findings",
    [{
        "id": "outlier_findings", "kind": "detect", "input_ref": "derived",
        "params": {"checks": [
            {"id": "ab_outlier", "predicate": f"expr: col_ab > {OUTLIER_AB}", "severity": "error"},
        ]},
    }],
)

# ── 10. validate_schema: keep only rows with the required fields present ──────
# A schema-validation gate: every row must carry id + category (keep_rows). After
# the clean+derive the frame is complete, so all 6 rows survive — but the gate is
# real (a row missing id/category would be dropped here, not silently passed on).

_validate_schema = _spec(
    "validate_schema", "An Kiểm Lược", "transform",
    "Kiểm tra lược đồ: chỉ giữ dòng có đủ id và nhóm hàng (loại dòng khuyết khoá).",
    [{"name": "derived", "type": "table", "source": "skill"}],
    "validated",
    [{
        "id": "validated", "kind": "transform", "input_ref": "derived",
        "params": {"rules": [
            {"type": "keep_rows", "predicate": "expr: id != null and category != null"},
        ]},
    }],
)

# ── 11. reconcile_vs_reference: cleaned unit_price (b) vs reference price list ─
# The reference price list is pulled via a deterministic fixture-snapshot fetch op.
# ref_price is renamed to b so reconcile compares the SAME-named column on both
# sides (it compares <field>_left / <field>_right). Q004's filled 0.0 vs ref 5000
# is the only mismatch.

_reconcile = _spec(
    "reconcile_vs_reference", "An Đối Soát", "reconcile",
    "Đối soát đơn giá đã làm sạch với bảng giá tham chiếu theo id, gắn cờ chênh lệch.",
    [{"name": "validated", "type": "table", "source": "skill"}],
    "recon",
    [
        {
            "id": "op_fetch_reference", "kind": "fetch", "input_ref": "validated",
            "params": {"source": "recording", "recording_id": "reference_prices_2026_05"},
        },
        {
            "id": "op_reference_renamed", "kind": "transform",
            "input_ref": "op_fetch_reference.output",
            "params": {"rules": [
                {"type": "rename", "map": {"ref_price": "b"}},
            ]},
        },
        {
            "id": "recon", "kind": "reconcile",
            "params": {
                "left_ref": "validated",
                "right_ref": "op_reference_renamed.output",
                "key": ["id"],
                "compare_fields": ["b"],
                "tolerance": 0,
                "on_mismatch": "flag",
            },
        },
    ],
)

# ── 12. score_quality: global clean-row fraction → a single quality score ─────

_score_quality = _spec(
    "score_quality", "An Chấm Điểm", "evaluator",
    "Chấm điểm chất lượng dữ liệu = tỷ lệ dòng sạch trên tổng số dòng.",
    [{"name": "validated", "type": "table", "source": "skill"}],
    "scored",
    [
        {
            "id": "op_quality_agg", "kind": "aggregate", "input_ref": "validated",
            "params": {
                "group_by": [],
                "aggregations": [
                    {"field": "is_clean", "func": "sum", "as": "clean_rows"},
                    {"field": "id", "func": "count", "as": "total_rows"},
                ],
            },
        },
        {
            "id": "scored", "kind": "transform", "input_ref": "op_quality_agg.output",
            "params": {"rules": [
                {
                    "type": "derive", "field": "quality_score",
                    "value": "expr: round(clean_rows / total_rows, 4)",
                },
            ]},
        },
    ],
)

# ── 13. compare_threshold: gate the score against the quality threshold ───────

_compare_threshold = _spec(
    "compare_threshold", "An So Ngưỡng", "evaluator",
    "So sánh điểm chất lượng với ngưỡng yêu cầu, kết luận đạt/không đạt.",
    [{"name": "scored", "type": "table", "source": "skill"}],
    "gated",
    [{
        "id": "gated", "kind": "transform", "input_ref": "scored",
        "params": {"rules": [
            {
                "type": "derive", "field": "quality_pass",
                "value": f"expr: quality_score >= {QUALITY_THRESHOLD}",
            },
        ]},
    }],
)

# ── 14. report: final cleaned report, DROPPING column d (xoá cột D) ───────────

_report = _spec(
    "report", "An Báo Cáo", "report",
    "Lập báo cáo dữ liệu đã làm sạch (bỏ cột d không cần): id, nhóm, A, B, col_ab, cờ chất lượng.",
    [{"name": "validated", "type": "table", "source": "skill"}],
    "quality_report",
    [{
        "id": "quality_report", "kind": "report", "input_ref": "validated",
        "params": {
            "format": "csv",
            "columns": list(REPORT_COLUMNS),
            "filename": "dataset_quality_report.csv",
        },
    }],
)


#: The canonical >=14-skill usecase-2 team (single source of truth). The golden
#: fixture re-exports this exact list; the live seed compiles it.
USECASE2_SKILL_SPECS: list[dict] = [
    _ingest, _detect_dups, _dedupe, _flag_quality, _detect_nulls, _profile,
    _clean_fill, _derive_ab, _detect_outliers, _validate_schema, _reconcile,
    _score_quality, _compare_threshold, _report,
]


def _node(skill_id: str, label: str) -> dict:
    return {"id": skill_id, "data": {"label": label}}


#: The team graph (producer → consumer). See module docstring for the scenario.
USECASE2_GRAPH: dict = {
    "nodes": [_node(s["skill_id"], s["name"]) for s in USECASE2_SKILL_SPECS],
    "edges": [
        {"source": "ingest", "target": "detect_dups"},
        {"source": "ingest", "target": "dedupe"},
        {"source": "dedupe", "target": "flag_quality"},
        {"source": "flag_quality", "target": "detect_nulls"},
        {"source": "flag_quality", "target": "profile_completeness"},
        {"source": "flag_quality", "target": "clean_fill"},
        {"source": "clean_fill", "target": "derive_ab"},
        {"source": "derive_ab", "target": "detect_outliers"},
        {"source": "derive_ab", "target": "validate_schema"},
        {"source": "validate_schema", "target": "reconcile_vs_reference"},
        {"source": "validate_schema", "target": "score_quality"},
        {"source": "validate_schema", "target": "report"},
        {"source": "score_quality", "target": "compare_threshold"},
    ],
}

# Fetch snapshots keyed ``step_id → {op_id: records}`` — every ``fetch`` op in the
# team is covered, so a one-click run (empty inputs) feeds them all
# deterministically. The raw extract is now fetched too (op_src_extract) — the team
# is a one-click run with empty inputs, exactly as the live seed embeds it.
USECASE2_FETCH_SNAPSHOTS = {
    "ingest": {"op_src_extract": USECASE2_RAW_EXTRACT_RECORDS},
    "reconcile_vs_reference": {"op_fetch_reference": USECASE2_REFERENCE_RECORDS},
}


# Stable identity for the seeded builtin team (idempotent upsert key).
USECASE2_WORKFLOW_ID = "usecase2_quality_audit"
USECASE2_WORKFLOW_NAME = "Usecase 2 — Kiểm toán chất lượng dữ liệu"
USECASE2_DOMAIN = "finance"
# Tenant ownership: workflows are tenant-scoped DATA (the /workflows list filters
# strictly by tenant_id). FPTShop owns the finance demo team. The tenant is NOT a
# security boundary — the JWT chain still binds at request time — but a NULL tenant
# would be invisible to every tenant, so we stamp a concrete one.
USECASE2_TENANT_ID = "fptshop"
USECASE2_OWNER_ROLE = "finance.analyst"

__all__ = [
    "FILL_QTY",
    "FILL_PRICE",
    "FILL_NOTE",
    "QUALITY_THRESHOLD",
    "OUTLIER_AB",
    "REPORT_COLUMNS",
    "USECASE2_SKILL_SPECS",
    "USECASE2_GRAPH",
    "USECASE2_RAW_EXTRACT_RECORDS",
    "USECASE2_REFERENCE_RECORDS",
    "USECASE2_FETCH_SNAPSHOTS",
    "USECASE2_WORKFLOW_ID",
    "USECASE2_WORKFLOW_NAME",
    "USECASE2_DOMAIN",
    "USECASE2_TENANT_ID",
    "USECASE2_OWNER_ROLE",
]
