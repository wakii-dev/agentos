"""Builtin usecase-1 team — the canonical (SKILL_SPECS, GRAPH) data (AC-4).

The SINGLE SOURCE OF TRUTH for the seedable retail price-intelligence team: pure
JSON-serializable dicts of the 7 deterministic operation kinds (NO pandas, no test
imports), safe to import from the production app at boot. The orchestrator
``builtin_usecase_teams`` compiles + seeds these; the golden test fixture
(``services/tests/fixtures/usecases/usecase1_price_intel.py``) re-exports them and
layers DataFrame fixtures + assertions on top — so the live team and the golden
team are byte-identical (no duplication, no drift).

Split from ``builtin_usecase_teams`` purely to keep each file under the 500-LOC
guardrail: this module is the verbose hand-authored skill-spec DATA; the sibling
module is the build/seed BEHAVIOUR.

Reserved-name foot-gun (see the detect node): the Executor hard-codes three
activity names (``detect_anomalies``, ``reconcile_bi_cqt``, ``write_reports``) as
tax-pipeline LLM-narrative triggers. A compiled step's ``activity`` is ``None`` so
its ``activity_name`` falls through to the NODE ID — naming a skill one of those
three would silently re-arm the LLM narrative path and break the NO-LLM contract.
This team deliberately uses ``detect_price_spike``.
"""

from __future__ import annotations

# Fixed FX rate (USD → VND): a constant, never a live quote — determinism. Kept in
# sync with the golden's data fixture (``usecase1_price_intel_data/fixtures.py``);
# the value is asserted by the golden so a divergence fails the test loudly.
USD_TO_VND = 25_000.0

# Anomaly threshold: a current price more than +20 % over baseline is flagged.
ANOMALY_RATIO = 1.20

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
    output_schema: dict | None = None,
    acceptance: list[dict] | None = None,
) -> dict:
    """Assemble one skill_spec with the common boilerplate filled in."""
    out: dict = {"name": output, "type": "table"}
    if output_schema:
        out["schema"] = output_schema
    return {
        "skill_id": skill_id,
        "name": name,
        "skill_type": skill_type,
        "mission": mission,
        "inputs": inputs,
        "outputs": [out],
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


# ── 1. ingest_a / ingest_b: fetch the recorded feed, drop blanks, cast price ──
# Source skills are TRUE sources (no upstream frame): each leads with a real
# ``fetch`` op (source="recording") whose bytes are supplied deterministically from
# an embedded snapshot (``USECASE1_FETCH_SNAPSHOTS`` below) — so a one-click live
# run needs NO upload and the golden injects the SAME records. The cleaning (drop
# the blank footer, cast price) then runs on the fetched frame.

_ingest_a = _spec(
    "ingest_a", "An Nhập A", "fetch",
    "Nạp feed giá A (POS) từ bản ghi đã thu, bỏ dòng trống, ép kiểu giá về số.",
    [],
    "feed_a",
    [
        {"id": "op_src_a", "kind": "fetch",
         "params": {"source": "recording", "recording_id": "pos_feed_a_2026_05"}},
        {"id": "feed_a", "kind": "transform", "input_ref": "op_src_a.output",
         "params": {"rules": [
             {"type": "drop_rows", "predicate": "expr: sku == null"},
             {"type": "cast", "field": "price", "to_type": "float"},
         ]}},
    ],
)

_ingest_b = _spec(
    "ingest_b", "An Nhập B", "fetch",
    "Nạp feed giá B (marketplace) từ bản ghi đã thu, bỏ dòng trống, ép kiểu giá về số.",
    [],
    "feed_b",
    [
        {"id": "op_src_b", "kind": "fetch",
         "params": {"source": "recording", "recording_id": "mkt_feed_b_2026_05"}},
        {"id": "feed_b", "kind": "transform", "input_ref": "op_src_b.output",
         "params": {"rules": [
             {"type": "drop_rows", "predicate": "expr: sku == null"},
             {"type": "cast", "field": "price", "to_type": "float"},
         ]}},
    ],
)

# ── 2. clean: concat-merge the two feeds into one stream ──────────────────────

_clean = _spec(
    "clean", "An Gộp Nguồn", "transform",
    "Gộp hai feed A+B thành một luồng (concat), kỳ vọng đúng 2 phần.",
    [
        {"name": "feed_a", "type": "table", "source": "skill"},
        {"name": "feed_b", "type": "table", "source": "skill"},
    ],
    "merged_feed",
    [{
        "id": "merged_feed", "kind": "merge", "input_ref": ["feed_a", "feed_b"],
        "params": {"mode": "concat", "expected_parts": 2, "on_missing_part": "fail"},
    }],
)

# ── 3. normalize_currency: derive a VND-normalized price ──────────────────────
# price_vnd = price * 25000 if currency == 'USD' else price.

_normalize = _spec(
    "normalize_currency", "An Quy Đổi", "transform",
    "Quy đổi giá USD sang VND (tỷ giá cố định), tạo cột price_vnd chuẩn hoá.",
    [{"name": "merged_feed", "type": "table", "source": "skill"}],
    "normalized",
    [{
        "id": "normalized", "kind": "transform", "input_ref": "merged_feed",
        "params": {"rules": [
            {
                "type": "derive", "field": "price_vnd",
                "value": f"expr: price * {USD_TO_VND} if currency == 'USD' else price",
            },
        ]},
    }],
)

# ── 4. dedupe: collapse a SKU appearing in both feeds ─────────────────────────

_dedupe = _spec(
    "dedupe", "An Khử Trùng", "transform",
    "Khử trùng theo SKU (giữ bản ghi đầu tiên) sau khi gộp nguồn.",
    [{"name": "normalized", "type": "table", "source": "skill"}],
    "deduped",
    [{
        "id": "deduped", "kind": "transform", "input_ref": "normalized",
        "params": {"rules": [
            {"type": "dedupe", "key": ["sku"], "strategy": "keep_first"},
        ]},
    }],
)

# ── 5. categorize: derive a coarse price band ─────────────────────────────────

_categorize = _spec(
    "categorize", "An Phân Loại", "transform",
    "Gắn nhãn dải giá (cao/thấp) dựa trên ngưỡng 5 triệu VND.",
    [{"name": "deduped", "type": "table", "source": "skill"}],
    "catalog",
    [{
        "id": "catalog", "kind": "transform", "input_ref": "deduped",
        "params": {"rules": [
            {
                "type": "derive", "field": "price_band",
                "value": "expr: 'high' if price_vnd >= 5000000 else 'low'",
            },
        ]},
    }],
    acceptance=[{
        "id": "AC-CATALOG-SKU-UNIQUE", "kind": "invariant",
        "expect": "expr: max_count(catalog.sku) == 1",
        "source_br": ["BR-PRICE-DEDUPE"],
    }],
)

# ── 6. aggregate_by_category: group-by category stats ─────────────────────────

_aggregate = _spec(
    "aggregate_by_category", "An Tổng Hợp", "transform",
    "Tổng hợp theo nhóm hàng: giá trung bình, số SKU, min/max.",
    [{"name": "catalog", "type": "table", "source": "skill"}],
    "cat_agg",
    [{
        "id": "cat_agg", "kind": "aggregate", "input_ref": "catalog",
        "params": {
            "group_by": ["category"],
            "aggregations": [
                {"field": "price_vnd", "func": "mean", "as": "mean_price"},
                {"field": "sku", "func": "count", "as": "sku_count"},
                {"field": "price_vnd", "func": "min", "as": "min_price"},
                {"field": "price_vnd", "func": "max", "as": "max_price"},
            ],
        },
    }],
)

# ── 7. reconcile_vs_baseline: reconcile current catalog vs baseline price ─────
# The baseline table is brought in via a deterministic fixture-snapshot ``fetch``
# op (exercising the I/O-boundary kind). Its ``baseline_price`` is renamed to
# ``price_vnd`` so the ``reconcile`` op compares the SAME-named column on both
# sides (the op compares ``<field>_left`` / ``<field>_right`` pairs), producing a
# ``_match`` status (``mismatch`` where current != baseline) and the
# ``price_vnd_left`` / ``price_vnd_right`` pair the spike detector reads.

_reconcile = _spec(
    "reconcile_vs_baseline", "An Đối Chiếu", "reconcile",
    "Đối chiếu giá hiện tại với bảng giá nền (baseline) theo SKU.",
    [{"name": "catalog", "type": "table", "source": "skill"}],
    "recon",
    [
        {
            "id": "op_fetch_baseline", "kind": "fetch", "input_ref": "catalog",
            "params": {"source": "recording", "recording_id": "baseline_prices_2026_04"},
        },
        {
            "id": "op_baseline_renamed", "kind": "transform",
            "input_ref": "op_fetch_baseline.output",
            "params": {"rules": [
                {"type": "rename", "map": {"baseline_price": "price_vnd"}},
            ]},
        },
        {
            "id": "recon", "kind": "reconcile",
            "params": {
                "left_ref": "catalog",
                "right_ref": "op_baseline_renamed.output",
                "key": ["sku"],
                "compare_fields": ["price_vnd"],
                "tolerance": 0,
                "on_mismatch": "flag",
            },
        },
    ],
)

# ── 8. detect_price_spike: flag a price spike vs baseline ─────────────────────
# Reads the reconcile output: ``price_vnd_left`` (current) vs ``price_vnd_right``
# (baseline). A spike is a current price more than +20 % over the baseline.

_detect = _spec(
    # RESERVED-NAME FOOT-GUN: the skill_id must NOT be "detect_anomalies" — the
    # Executor hard-codes that exact activity name (alongside "reconcile_bi_cqt" /
    # "write_reports") as a tax-pipeline LLM-narrative trigger
    # (executor.py → maybe_attach_narrative → generate_narrative → LLMService). A
    # compiled step's ``activity`` is None, so its ``activity_name`` falls through to
    # this NODE ID; naming it "detect_anomalies" would make every run invoke the LLM
    # service (only avoiding a live call via the no-key fallback) and crash outside
    # the pytest env (SystemExit from the DB-guarded config import is NOT caught by
    # the ``except Exception`` guard). Use a non-colliding id so the team is truly
    # LLM-free and deterministic. The output name stays "anomalies".
    "detect_price_spike", "An Cảnh Báo", "detect",
    "Phát hiện giá bất thường: giá hiện tại vượt baseline quá 20%.",
    [{"name": "recon", "type": "table", "source": "skill"}],
    "anomalies",
    [{
        "id": "anomalies", "kind": "detect", "input_ref": "recon",
        "params": {"checks": [
            {
                "id": "price_spike",
                "predicate": (
                    "expr: price_vnd_right != null and "
                    f"price_vnd_left > price_vnd_right * {ANOMALY_RATIO}"
                ),
                "severity": "error",
            },
        ]},
    }],
)

# ── 9. compare_period: join current aggregate to prior period, derive delta ───

_compare = _spec(
    "compare_period", "An So Kỳ", "transform",
    "So sánh giá trung bình theo nhóm với kỳ trước, tính chênh lệch.",
    [{"name": "cat_agg", "type": "table", "source": "skill"}],
    "period_cmp",
    [
        {
            "id": "op_fetch_prior", "kind": "fetch", "input_ref": "cat_agg",
            "params": {"source": "recording", "recording_id": "prior_period_2026_04"},
        },
        {
            "id": "op_join_prior", "kind": "merge",
            "input_ref": ["cat_agg", "op_fetch_prior.output"],
            "params": {"mode": "join", "join_key": ["category"], "join_how": "left"},
        },
        {
            "id": "period_cmp", "kind": "transform", "input_ref": "op_join_prior.output",
            "params": {"rules": [
                {
                    "type": "derive", "field": "mean_delta",
                    "value": "expr: mean_price - prior_mean_price",
                },
            ]},
        },
    ],
)

# ── 10. score: derive a per-category movement score ───────────────────────────
# score = round(mean_delta / prior_mean_price * 100, 2)  (% movement).

_score = _spec(
    "score", "An Chấm Điểm", "evaluator",
    "Chấm điểm mức biến động giá mỗi nhóm theo % chênh lệch kỳ trước.",
    [{"name": "period_cmp", "type": "table", "source": "skill"}],
    "scored",
    [{
        "id": "scored", "kind": "transform", "input_ref": "period_cmp",
        "params": {"rules": [
            {
                "type": "derive", "field": "movement_pct",
                "value": "expr: round(mean_delta / prior_mean_price * 100, 2)",
            },
        ]},
    }],
)

# ── 11. report: select the final report columns ───────────────────────────────

_report = _spec(
    "report", "An Báo Cáo", "report",
    "Lập báo cáo giá: nhóm, giá TB, chênh lệch kỳ, % biến động.",
    [{"name": "scored", "type": "table", "source": "skill"}],
    "price_report",
    [{
        "id": "price_report", "kind": "report", "input_ref": "scored",
        "params": {
            "format": "csv",
            "columns": ["category", "mean_price", "mean_delta", "movement_pct"],
            "filename": "price_intelligence_report.csv",
        },
    }],
)


#: The canonical >=12-skill usecase-1 team (single source of truth). The golden
#: fixture re-exports this exact list; the live seed compiles it.
USECASE1_SKILL_SPECS: list[dict] = [
    _ingest_a, _ingest_b, _clean, _normalize, _dedupe, _categorize,
    _aggregate, _reconcile, _detect, _compare, _score, _report,
]


def _node(skill_id: str, label: str) -> dict:
    return {"id": skill_id, "data": {"label": label}}


#: The team graph (producer → consumer). See module docstring for the diagram.
USECASE1_GRAPH: dict = {
    "nodes": [_node(s["skill_id"], s["name"]) for s in USECASE1_SKILL_SPECS],
    "edges": [
        {"source": "ingest_a", "target": "clean"},
        {"source": "ingest_b", "target": "clean"},
        {"source": "clean", "target": "normalize_currency"},
        {"source": "normalize_currency", "target": "dedupe"},
        {"source": "dedupe", "target": "categorize"},
        {"source": "categorize", "target": "aggregate_by_category"},
        {"source": "categorize", "target": "reconcile_vs_baseline"},
        {"source": "reconcile_vs_baseline", "target": "detect_price_spike"},
        {"source": "aggregate_by_category", "target": "compare_period"},
        {"source": "compare_period", "target": "score"},
        {"source": "score", "target": "report"},
        # detect_price_spike is a terminal evaluator node (a real anomaly alert):
        # its findings are asserted by the golden, it has no downstream consumer.
    ],
}

# ── Embedded demo data (records) — the SINGLE source of truth for BOTH the golden
# (which builds frames via ``records_to_frame``) and the live seed (which embeds
# these records so a one-click run needs NO upload). Slightly DIRTY on purpose so
# the clean/dedupe/normalize ops have real work: a blank footer row in each feed
# (``drop_rows`` removes it), one USD row in feed B (``normalize_currency`` converts:
# 240 × 25 000 = 6 000 000 VND), SKU P002 in BOTH feeds (``dedupe`` collapses), and
# P005 a +60 % spike vs baseline (``detect`` flags it). NO PII: synthetic SKUs/
# labels/round prices, a fixed FX constant (no live quote). Plain dicts only — this
# module stays pandas-free (imported at app boot).
_FEED_COLS = ["sku", "name", "category", "currency", "price", "period"]
_BLANK_FEED_ROW = {c: None for c in _FEED_COLS}

USECASE1_SOURCE_A_RECORDS = [
    {"sku": "P001", "name": "Phone X", "category": "phone", "currency": "VND", "price": 8_000_000.0, "period": "2026-05"},
    {"sku": "P002", "name": "Case A", "category": "accessory", "currency": "VND", "price": 200_000.0, "period": "2026-05"},
    {"sku": "P003", "name": "Tablet T", "category": "tablet", "currency": "VND", "price": 6_000_000.0, "period": "2026-05"},
    {"sku": "P005", "name": "Phone Z", "category": "phone", "currency": "VND", "price": 16_000_000.0, "period": "2026-05"},
    dict(_BLANK_FEED_ROW),  # blank footer — drop_rows removes it
]
USECASE1_SOURCE_B_RECORDS = [
    # P004 priced in USD — must be converted: 240 × 25000 = 6,000,000 VND.
    {"sku": "P004", "name": "Charger C", "category": "accessory", "currency": "USD", "price": 240.0, "period": "2026-05"},
    # P002 duplicate of feed A (same SKU + normalized price) — deduped away.
    {"sku": "P002", "name": "Case A", "category": "accessory", "currency": "VND", "price": 200_000.0, "period": "2026-05"},
    {"sku": "P006", "name": "Watch W", "category": "accessory", "currency": "VND", "price": 3_000_000.0, "period": "2026-05"},
    dict(_BLANK_FEED_ROW),  # blank footer — drop_rows removes it
]
# Baseline price table (last period's agreed price per SKU). P005 is the spike:
# current 16M vs baseline 10M (+60 %), well over the +20 % threshold.
USECASE1_BASELINE_RECORDS = [
    {"sku": "P001", "baseline_price": 8_000_000.0},
    {"sku": "P002", "baseline_price": 200_000.0},
    {"sku": "P003", "baseline_price": 6_000_000.0},
    {"sku": "P004", "baseline_price": 6_000_000.0},
    {"sku": "P005", "baseline_price": 10_000_000.0},
    {"sku": "P006", "baseline_price": 3_000_000.0},
]
# Prior-period category mean (for the period-over-period comparison).
USECASE1_PRIOR_RECORDS = [
    {"category": "phone", "prior_mean_price": 11_000_000.0},
    {"category": "tablet", "prior_mean_price": 6_000_000.0},
    {"category": "accessory", "prior_mean_price": 1_000_000.0},
]

# Fetch snapshots keyed ``step_id → {op_id: records}`` — every ``fetch`` op in the
# team is covered, so a one-click run (empty inputs) feeds them all deterministically.
USECASE1_FETCH_SNAPSHOTS = {
    "ingest_a": {"op_src_a": USECASE1_SOURCE_A_RECORDS},
    "ingest_b": {"op_src_b": USECASE1_SOURCE_B_RECORDS},
    "reconcile_vs_baseline": {"op_fetch_baseline": USECASE1_BASELINE_RECORDS},
    "compare_period": {"op_fetch_prior": USECASE1_PRIOR_RECORDS},
}


# Stable identity for the seeded builtin team (idempotent upsert key).
USECASE1_WORKFLOW_ID = "usecase1_price_intel"
USECASE1_WORKFLOW_NAME = "Usecase 1 — Retail price intelligence"
USECASE1_DOMAIN = "finance"
# Tenant ownership: workflows are tenant-scoped DATA (the /workflows list filters
# strictly by tenant_id). FPTShop owns the finance demo team. The tenant is NOT a
# security boundary — the JWT chain still binds at request time — but a NULL tenant
# would be invisible to every tenant, so we stamp a concrete one.
USECASE1_TENANT_ID = "fptshop"
USECASE1_OWNER_ROLE = "finance.analyst"

__all__ = [
    "USD_TO_VND",
    "ANOMALY_RATIO",
    "USECASE1_SKILL_SPECS",
    "USECASE1_GRAPH",
    "USECASE1_SOURCE_A_RECORDS",
    "USECASE1_SOURCE_B_RECORDS",
    "USECASE1_BASELINE_RECORDS",
    "USECASE1_PRIOR_RECORDS",
    "USECASE1_FETCH_SNAPSHOTS",
    "USECASE1_WORKFLOW_ID",
    "USECASE1_WORKFLOW_NAME",
    "USECASE1_DOMAIN",
    "USECASE1_TENANT_ID",
    "USECASE1_OWNER_ROLE",
]
