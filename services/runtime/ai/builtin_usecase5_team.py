"""Builtin usecase-5 team — the canonical (SKILL_SPECS, GRAPH) data.

The SINGLE SOURCE OF TRUTH for the seedable web-export competitor-price-watch
team: pure JSON-serializable dicts of the 7 deterministic operation kinds (NO
pandas, no test imports), safe to import from the production app at boot. The
orchestrator ``builtin_usecase_teams`` compiles + seeds these; the golden test
fixture (``services/tests/fixtures/usecases/usecase5_web_export.py``) re-exports
them and layers DataFrame fixtures + assertions on top — so the live team and the
golden team are byte-identical (no duplication, no drift).

THE record → fetch → replay PATH, REPRODUCIBLY
----------------------------------------------
The first skill (``fetch_export``) is a TRUE source (``inputs=[]``): it leads with
a real ``fetch`` op (``source="recording"``) whose bytes are supplied
deterministically from an embedded snapshot (``USECASE5_FETCH_SNAPSHOTS`` below) —
so a one-click live run needs NO upload and the golden injects the SAME records.
The two reference tables (internal catalog, prior snapshot) are pulled the same
deterministic ``fetch`` way, so the team exercises the I/O boundary THREE times.

Reserved-name foot-gun (see the detect node): the Executor hard-codes three
activity names (``detect_anomalies``, ``reconcile_bi_cqt``, ``write_reports``) as
tax-pipeline LLM-narrative triggers. A compiled step's ``activity`` is ``None`` so
its ``activity_name`` falls through to the NODE ID — naming a skill one of those
three would silently re-arm the LLM narrative path and break the NO-LLM contract.
This team deliberately uses ``detect_undercut`` / ``reconcile_prices`` /
``report``.

Split from ``builtin_usecase_teams`` purely to keep each file under the 500-LOC
guardrail: this module is the verbose hand-authored skill-spec DATA; the sibling
module is the build/seed BEHAVIOUR.
"""

from __future__ import annotations

# Competitor undercuts us when their price is more than 10 % BELOW our price.
UNDERCUT_RATIO = 0.90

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


# ── 1. fetch_export: replay the recorded portal session → raw export table ────
# A TRUE source node (no upstream frame): its real ``fetch`` op returns the
# recorded export snapshot deterministically (no live portal). This is the headline
# record→fetch→replay step; its bytes come from USECASE5_FETCH_SNAPSHOTS so a
# one-click run needs no upload.

_fetch_export = _spec(
    "fetch_export", "An Tải Xuất", "fetch",
    "Phát lại phiên ghi để tải bảng giá đối thủ đã export (record→fetch→replay).",
    [],
    "raw_export",
    [{
        "id": "raw_export", "kind": "fetch",
        "params": {"source": "recording", "recording_id": "competitor_export_2026_06"},
    }],
)

# ── 2. parse_export: rename portal columns + cast the string price to float ───

_parse_export = _spec(
    "parse_export", "An Bóc Tách", "transform",
    "Bóc tách export thô: đổi tên cột cổng + ép giá chuỗi về số thực.",
    [{"name": "raw_export", "type": "table", "source": "skill"}],
    "parsed_export",
    [{
        "id": "parsed_export", "kind": "transform", "input_ref": "raw_export",
        "params": {"rules": [
            {"type": "rename", "map": {"prod_name": "name", "cat": "category"}},
            {"type": "cast", "field": "comp_price_str", "to_type": "float"},
            {"type": "rename", "map": {"comp_price_str": "comp_price"}},
        ]},
    }],
)

# ── 3. drop_blanks: remove the all-null export-footer row ──────────────────────

_drop_blanks = _spec(
    "drop_blanks", "An Lọc Trống", "transform",
    "Loại bỏ dòng footer trống (sku rỗng) mà cổng export sinh ra.",
    [{"name": "parsed_export", "type": "table", "source": "skill"}],
    "deblanked",
    [{
        "id": "deblanked", "kind": "transform", "input_ref": "parsed_export",
        "params": {"rules": [
            {"type": "drop_rows", "predicate": "expr: sku == null"},
        ]},
    }],
)

# ── 4. fill_stock: default a missing stock cell to "unknown" ───────────────────

_fill_stock = _spec(
    "fill_stock", "An Điền Khuyết", "transform",
    "Điền giá trị mặc định 'unknown' cho ô tồn kho bị thiếu.",
    [{"name": "deblanked", "type": "table", "source": "skill"}],
    "filled",
    [{
        "id": "filled", "kind": "transform", "input_ref": "deblanked",
        "params": {"rules": [
            {"type": "fill", "field": "stock", "value": "unknown"},
        ]},
    }],
)

# ── 5. dedupe_sku: collapse the double-listed flash-sale SKU ───────────────────

_dedupe_sku = _spec(
    "dedupe_sku", "An Khử Trùng", "transform",
    "Khử trùng theo SKU (giữ bản ghi đầu) — gộp dòng flash-sale bị liệt kê hai lần.",
    [{"name": "filled", "type": "table", "source": "skill"}],
    "unique_export",
    [{
        "id": "unique_export", "kind": "transform", "input_ref": "filled",
        "params": {"rules": [
            {"type": "dedupe", "key": ["sku"], "strategy": "keep_first"},
        ]},
    }],
    acceptance=[{
        "id": "AC-EXPORT-SKU-UNIQUE", "kind": "invariant",
        "expect": "expr: max_count(unique_export.sku) == 1",
        "source_br": ["BR-EXPORT-DEDUPE"],
    }],
)

# ── 6. merge_catalog: join the export with our internal catalog (fetched) ─────
# The catalog (our SKU → our_price) is pulled via a deterministic fixture-snapshot
# ``fetch`` op, then JOINED onto the cleaned export by SKU (left join keeps every
# exported SKU even if it were absent from the catalog).

_merge_catalog = _spec(
    "merge_catalog", "An Ghép Catalog", "transform",
    "Ghép export đã làm sạch với catalog nội bộ (giá của ta) theo SKU.",
    [{"name": "unique_export", "type": "table", "source": "skill"}],
    "enriched",
    [
        {
            "id": "op_fetch_catalog", "kind": "fetch", "input_ref": "unique_export",
            "params": {"source": "recording", "recording_id": "internal_catalog_2026_06"},
        },
        {
            "id": "enriched", "kind": "merge",
            "input_ref": ["unique_export", "op_fetch_catalog.output"],
            "params": {"mode": "join", "join_key": ["sku"], "join_how": "left"},
        },
    ],
)

# ── 7. derive_margin: margin = our_price - comp_price + an undercut flag ───────
# ``margin`` derives a new column from two others (col A − col B). ``undercut_flag``
# is 1 when the competitor price is more than 10 % below our price, else 0 — an
# aggregable numeric the category aggregate sums.

_derive_margin = _spec(
    "derive_margin", "An Tính Biên", "transform",
    "Tính biên lợi nhuận (our_price − comp_price) và cờ phá giá (>10% dưới giá ta).",
    [{"name": "enriched", "type": "table", "source": "skill"}],
    "priced",
    [{
        "id": "priced", "kind": "transform", "input_ref": "enriched",
        "params": {"rules": [
            {
                "type": "derive", "field": "margin",
                "value": "expr: our_price - comp_price",
            },
            {
                "type": "derive", "field": "undercut_flag",
                "value": f"expr: 1 if comp_price < our_price * {UNDERCUT_RATIO} else 0",
            },
        ]},
    }],
)

# ── 8. reconcile_prices: reconcile current export vs the prior snapshot ────────
# The prior snapshot (last pull's competitor prices) is fetched the same
# deterministic way, then reconciled against the current ``comp_price`` by SKU.
# Rows where the price moved are flagged ``mismatch``.

_reconcile_prices = _spec(
    "reconcile_prices", "An Đối Chiếu", "reconcile",
    "Đối chiếu giá đối thủ kỳ này với snapshot kỳ trước, đánh dấu thay đổi giá.",
    [{"name": "priced", "type": "table", "source": "skill"}],
    "recon",
    [
        {
            "id": "op_fetch_prior", "kind": "fetch", "input_ref": "priced",
            "params": {"source": "recording", "recording_id": "prior_snapshot_2026_05"},
        },
        {
            "id": "recon", "kind": "reconcile",
            "params": {
                "left_ref": "priced",
                "right_ref": "op_fetch_prior.output",
                "key": ["sku"],
                "compare_fields": ["comp_price"],
                "tolerance": 0,
                "on_mismatch": "flag",
            },
        },
    ],
)

# ── 9. detect_undercut: flag where the competitor undercuts us ─────────────────
# Terminal evaluator (no downstream consumer): emits a findings row per undercut.
# RESERVED-NAME FOOT-GUN: the skill_id must NOT be "detect_anomalies" (the Executor
# hard-codes that exact name as an LLM-narrative trigger). "detect_undercut" is safe.

_detect_undercut = _spec(
    "detect_undercut", "An Cảnh Báo", "detect",
    "Phát hiện đối thủ phá giá: giá đối thủ thấp hơn giá ta quá 10%.",
    [{"name": "priced", "type": "table", "source": "skill"}],
    "undercuts",
    [{
        "id": "undercuts", "kind": "detect", "input_ref": "priced",
        "params": {"checks": [
            {
                "id": "competitor_undercut",
                "predicate": (
                    "expr: comp_price != null and our_price != null and "
                    f"comp_price < our_price * {UNDERCUT_RATIO}"
                ),
                "severity": "warn",
            },
        ]},
    }],
)

# ── 10. aggregate_category: per-category competitive pressure stats ────────────

_aggregate_category = _spec(
    "aggregate_category", "An Tổng Hợp", "transform",
    "Tổng hợp áp lực cạnh tranh theo nhóm: số SKU, giá đối thủ TB, số lần phá giá.",
    [{"name": "priced", "type": "table", "source": "skill"}],
    "cat_agg",
    [{
        "id": "cat_agg", "kind": "aggregate", "input_ref": "priced",
        "params": {
            "group_by": ["category"],
            "aggregations": [
                {"field": "sku", "func": "count", "as": "sku_count"},
                {"field": "comp_price", "func": "mean", "as": "mean_comp_price"},
                {"field": "undercut_flag", "func": "sum", "as": "undercut_count"},
            ],
        },
    }],
)

# ── 11. score_category: derive a 0..1 competitive-pressure score ──────────────
# pressure = round(undercut_count / sku_count, 2) — the share of a category's SKUs
# the competitor is undercutting.

_score_category = _spec(
    "score_category", "An Chấm Điểm", "evaluator",
    "Chấm điểm áp lực giá mỗi nhóm theo tỷ lệ SKU bị đối thủ phá giá.",
    [{"name": "cat_agg", "type": "table", "source": "skill"}],
    "cat_scored",
    [{
        "id": "cat_scored", "kind": "transform", "input_ref": "cat_agg",
        "params": {"rules": [
            {
                "type": "derive", "field": "pressure_score",
                "value": "expr: round(undercut_count / sku_count, 2)",
            },
        ]},
    }],
)

# ── 12. report: select the final report columns ────────────────────────────────

_report = _spec(
    "report", "An Báo Cáo", "report",
    "Lập báo cáo áp lực cạnh tranh: nhóm, giá đối thủ TB, số phá giá, điểm áp lực.",
    [{"name": "cat_scored", "type": "table", "source": "skill"}],
    "pressure_report",
    [{
        "id": "pressure_report", "kind": "report", "input_ref": "cat_scored",
        "params": {
            "format": "csv",
            "columns": ["category", "mean_comp_price", "undercut_count", "pressure_score"],
            "filename": "competitor_pressure_report.csv",
        },
    }],
)


#: The canonical >=12-skill usecase-5 team (single source of truth). The golden
#: fixture re-exports this exact list; the live seed compiles it.
USECASE5_SKILL_SPECS: list[dict] = [
    _fetch_export, _parse_export, _drop_blanks, _fill_stock, _dedupe_sku,
    _merge_catalog, _derive_margin, _reconcile_prices, _detect_undercut,
    _aggregate_category, _score_category, _report,
]


def _node(skill_id: str, label: str) -> dict:
    return {"id": skill_id, "data": {"label": label}}


#: The team graph (producer → consumer). See module docstring for the diagram.
USECASE5_GRAPH: dict = {
    "nodes": [_node(s["skill_id"], s["name"]) for s in USECASE5_SKILL_SPECS],
    "edges": [
        {"source": "fetch_export", "target": "parse_export"},
        {"source": "parse_export", "target": "drop_blanks"},
        {"source": "drop_blanks", "target": "fill_stock"},
        {"source": "fill_stock", "target": "dedupe_sku"},
        {"source": "dedupe_sku", "target": "merge_catalog"},
        {"source": "merge_catalog", "target": "derive_margin"},
        {"source": "derive_margin", "target": "reconcile_prices"},
        {"source": "derive_margin", "target": "detect_undercut"},
        {"source": "derive_margin", "target": "aggregate_category"},
        {"source": "aggregate_category", "target": "score_category"},
        {"source": "score_category", "target": "report"},
        # reconcile_prices + detect_undercut are terminal evaluator nodes: they have
        # no downstream consumer, but the golden asserts their findings (the changed
        # prices, the undercut SKUs) — like a real price-watch alert.
    ],
}

# ── Embedded demo data (records) — the SINGLE source of truth for BOTH the golden
# (which builds frames via ``records_to_frame``) and the live seed (which embeds
# these records so a one-click run needs NO upload). Slightly DIRTY on purpose so
# the parse/clean/dedupe ops have real work. NO PII: synthetic SKUs/labels/round
# prices. Plain dicts only — this module stays pandas-free (imported at app boot).

# Portal-shaped export columns, EXACTLY as the portal emits them (raw, pre-clean):
# the price is a STRING (``comp_price_str``) and the column names are the portal's
# own (``prod_name``, ``cat``). P003 has a missing stock cell; P005 is double-listed
# (a flash-sale duplicate); a trailing all-null footer row closes the export.
_EXPORT_COLS = ["sku", "prod_name", "cat", "comp_price_str", "stock"]
_BLANK_EXPORT_ROW = {c: None for c in _EXPORT_COLS}

# 6 clean rows + the verbatim flash-sale duplicate of P005 (encodes what
# ``make_dirty_df(duplicate_indices=[4])`` appended) + the all-blank export footer
# (encodes ``add_blank_row=True``). Row ORDER preserved (clean → dup → blank) so the
# frame is byte-stable and ``records_to_frame`` reproduces the golden fixture exactly.
USECASE5_EXPORT_RECORDS = [
    {"sku": "P001", "prod_name": "Phone X", "cat": "phone", "comp_price_str": "7500000", "stock": "in_stock"},
    {"sku": "P002", "prod_name": "Case A", "cat": "accessory", "comp_price_str": "180000", "stock": "in_stock"},
    # P003 has a MISSING stock cell → ``fill`` defaults it to "unknown".
    {"sku": "P003", "prod_name": "Tablet T", "cat": "tablet", "comp_price_str": "5400000", "stock": None},
    {"sku": "P004", "prod_name": "Charger C", "cat": "accessory", "comp_price_str": "150000", "stock": "in_stock"},
    {"sku": "P005", "prod_name": "Phone Z", "cat": "phone", "comp_price_str": "13000000", "stock": "low_stock"},
    {"sku": "P006", "prod_name": "Watch W", "cat": "accessory", "comp_price_str": "2700000", "stock": "in_stock"},
    # P005 double-listed (flash-sale) → ``dedupe`` collapses it. Verbatim copy.
    {"sku": "P005", "prod_name": "Phone Z", "cat": "phone", "comp_price_str": "13000000", "stock": "low_stock"},
    dict(_BLANK_EXPORT_ROW),  # blank export footer — drop_rows removes it.
]

# Internal catalog (our SKU → our price) — fetched for the merge join. Floats are
# explicit (1.0 not 1) so the records→frame dtype matches the golden's expectations.
USECASE5_CATALOG_RECORDS = [
    {"sku": "P001", "our_price": 9_000_000.0},
    {"sku": "P002", "our_price": 200_000.0},
    {"sku": "P003", "our_price": 6_000_000.0},
    {"sku": "P004", "our_price": 160_000.0},
    {"sku": "P005", "our_price": 16_000_000.0},
    {"sku": "P006", "our_price": 3_000_000.0},
]

# Prior snapshot (last pull's competitor prices) — fetched for the reconcile. Three
# SKUs moved since the prior pull: P001 (8.0M→7.5M), P002 (200k→180k), P005
# (14.0M→13.0M). The rest are unchanged.
USECASE5_PRIOR_SNAPSHOT_RECORDS = [
    {"sku": "P001", "comp_price": 8_000_000.0},   # changed: now 7.5M
    {"sku": "P002", "comp_price": 200_000.0},      # changed: now 180k
    {"sku": "P003", "comp_price": 5_400_000.0},     # unchanged
    {"sku": "P004", "comp_price": 150_000.0},       # unchanged
    {"sku": "P005", "comp_price": 14_000_000.0},    # changed: now 13.0M
    {"sku": "P006", "comp_price": 2_700_000.0},     # unchanged
]

# Fetch snapshots keyed ``step_id → {op_id: records}`` — EVERY ``fetch`` op in the
# team is covered (the recorded export + the two reference pulls), so a one-click run
# (empty inputs) feeds them all deterministically.
USECASE5_FETCH_SNAPSHOTS = {
    "fetch_export": {"raw_export": USECASE5_EXPORT_RECORDS},
    "merge_catalog": {"op_fetch_catalog": USECASE5_CATALOG_RECORDS},
    "reconcile_prices": {"op_fetch_prior": USECASE5_PRIOR_SNAPSHOT_RECORDS},
}


# Stable identity for the seeded builtin team (idempotent upsert key).
USECASE5_WORKFLOW_ID = "usecase5_web_export"
USECASE5_WORKFLOW_NAME = "Usecase 5 — Web-export competitor price watch"
USECASE5_DOMAIN = "finance"
# Tenant ownership: workflows are tenant-scoped DATA (the /workflows list filters
# strictly by tenant_id). FPTShop owns the finance demo team. The tenant is NOT a
# security boundary — the JWT chain still binds at request time — but a NULL tenant
# would be invisible to every tenant, so we stamp a concrete one.
USECASE5_TENANT_ID = "fptshop"
USECASE5_OWNER_ROLE = "finance.analyst"

__all__ = [
    "UNDERCUT_RATIO",
    "USECASE5_SKILL_SPECS",
    "USECASE5_GRAPH",
    "USECASE5_EXPORT_RECORDS",
    "USECASE5_CATALOG_RECORDS",
    "USECASE5_PRIOR_SNAPSHOT_RECORDS",
    "USECASE5_FETCH_SNAPSHOTS",
    "USECASE5_WORKFLOW_ID",
    "USECASE5_WORKFLOW_NAME",
    "USECASE5_DOMAIN",
    "USECASE5_TENANT_ID",
    "USECASE5_OWNER_ROLE",
]
