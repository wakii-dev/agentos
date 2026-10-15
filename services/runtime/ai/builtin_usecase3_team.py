"""Builtin usecase-3 team — the canonical (SKILL_SPECS, GRAPH) data.

The SINGLE SOURCE OF TRUTH for the seedable FX-rate-reconciliation team: pure
JSON-serializable dicts of the deterministic operation kinds (NO pandas, no test
imports), safe to import from the production app at boot. The orchestrator
``builtin_usecase_teams`` compiles + seeds these; the golden test fixture
(``services/tests/fixtures/usecases/usecase3_fx_reconciliation.py``) re-exports them
and layers DataFrame fixtures + assertions on top — so the live team and the golden
team are byte-identical (no duplication, no drift).

Split from ``builtin_usecase_teams`` purely to keep each file under the 500-LOC
guardrail: this module is the verbose hand-authored skill-spec DATA; the sibling
module is the build/seed BEHAVIOUR. The verbose demo RECORDS live in the sibling
``builtin_usecase3_data`` (same reason).

Business scenario (a TEAM of 13 skills): ingest two slightly-dirty FX-rate sources
for the same value date — the internal **Treasury rate sheet** and the external
**Market/bank feed** — and reconcile them before the day's marks are booked. The
team MANIPULATES the data (drop blank footers, cast rates to float, fill a missing
source tag, normalize the pair key, dedupe a pair the bank double-sent), COMPARES
the two sources (``reconcile`` on the pair key with ``key_normalize`` folding the
cosmetic case/whitespace skew), computes the disagreement in basis points,
AGGREGATES by base currency, DETECTS the pairs whose disagreement BREACHES the
desk's tolerance band, ENRICHES each pair with an exposure-weighted impact (a
``merge`` join against a fetched exposure table), NARRATES a per-pair summary, and
REPORTS. NO LLM, NO web, NO Anthropic key.

ONE-CLICK CONTRACT (mirrors usecase-1): the two source skills are TRUE sources —
each declares ``inputs=[]`` and leads with a real ``fetch`` op (source="recording")
whose bytes are supplied deterministically from an embedded snapshot
(``USECASE3_FETCH_SNAPSHOTS`` below). So a one-click live run needs NO upload, and
the golden injects the SAME records. The cleaning (drop the blank footer, cast the
rate) then runs on the fetched frame.

Reserved-name foot-gun (see the detect node): the Executor hard-codes three activity
names (``detect_anomalies``, ``reconcile_bi_cqt``, ``write_reports``) as tax-pipeline
LLM-narrative triggers. A compiled step's ``activity`` is ``None`` so its
``activity_name`` falls through to the NODE ID — naming a skill one of those three
would silently re-arm the LLM narrative path and break the NO-LLM contract. This
team deliberately uses ``detect_breaches`` / ``reconcile_rates`` / ``report``.
"""

from __future__ import annotations

from .builtin_usecase3_data import (
    USECASE3_EXPOSURE_RECORDS,
    USECASE3_MARKET_RECORDS,
    USECASE3_TREASURY_RECORDS,
)

# ── Tolerance band (the desk's reconciliation policy) ─────────────────────────
# A pair whose two sources disagree by MORE than this many basis points is a breach
# the desk must investigate before booking. A fixed constant — never a live/threshold-
# of-the-day value, so the team is deterministic. Kept in sync with the golden's data
# fixture (``usecase3_fx_reconciliation_data/fixtures.py``), which asserts on it.
TOLERANCE_BPS = 50.0

# One basis point = 1/100th of a percent. delta_bps = |a - b| / treasury * 10000.
BPS_PER_UNIT = 10_000.0

# Default source tag the ``fill`` rule stamps onto the un-tagged treasury row.
DEFAULT_TREASURY_SOURCE = "treasury"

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


# ── 1. ingest_treasury: fetch the recorded sheet, drop blank footer, cast rate ─
# TRUE source (no upstream frame, no user upload): leads with a real ``fetch`` op
# (source="recording") whose bytes come from an embedded snapshot, then the cleaning
# (drop the blank footer, cast the rate) runs on the fetched frame.

_ingest_treasury = _spec(
    "ingest_treasury", "An Nhập Treasury", "fetch",
    "Nạp bảng tỷ giá Treasury từ bản ghi đã thu, bỏ dòng footer trống, ép kiểu tỷ giá về số.",
    [],
    "treasury_clean",
    [
        {"id": "op_src_treasury", "kind": "fetch",
         "params": {"source": "recording", "recording_id": "treasury_rate_sheet_2026_06"}},
        {"id": "treasury_clean", "kind": "transform", "input_ref": "op_src_treasury.output",
         "params": {"rules": [
             {"type": "drop_rows", "predicate": "expr: pair == null"},
             {"type": "cast", "field": "rate", "to_type": "float"},
         ]}},
    ],
)

# ── 2. ingest_market: fetch the recorded feed, drop blank footer, cast rate ────

_ingest_market = _spec(
    "ingest_market", "An Nhập Market", "fetch",
    "Nạp feed tỷ giá Market từ bản ghi đã thu, bỏ dòng footer trống, ép kiểu tỷ giá về số.",
    [],
    "market_clean",
    [
        {"id": "op_src_market", "kind": "fetch",
         "params": {"source": "recording", "recording_id": "market_bank_feed_2026_06"}},
        {"id": "market_clean", "kind": "transform", "input_ref": "op_src_market.output",
         "params": {"rules": [
             {"type": "drop_rows", "predicate": "expr: pair == null"},
             {"type": "cast", "field": "market_rate", "to_type": "float"},
         ]}},
    ],
)

# ── 3. fill_source: stamp the default source tag onto the un-tagged row ────────

_fill_source = _spec(
    "fill_source", "An Điền Nguồn", "transform",
    "Điền nhãn nguồn mặc định cho dòng Treasury thiếu cột source.",
    [{"name": "treasury_clean", "type": "table", "source": "skill"}],
    "treasury_filled",
    [{
        "id": "treasury_filled", "kind": "transform", "input_ref": "treasury_clean",
        "params": {"rules": [
            {"type": "fill", "field": "source", "value": DEFAULT_TREASURY_SOURCE},
        ]},
    }],
    acceptance=[{
        "id": "AC-TREASURY-SOURCE-FILLED", "kind": "no_nulls",
        "expect": "expr: min_count(treasury_filled.source) >= 1",
        "source_br": ["BR-FX-SOURCE-TAG"],
    }],
)

# ── 4. normalize_treasury: defensive base-key normalize for downstream group-by ─
# Derive a trimmed/upper ``base`` mirror so a later aggregate on base stays clean
# even if source casing drifts (defensive normalize).

_normalize_treasury = _spec(
    "normalize_treasury", "An Chuẩn Hoá Treasury", "transform",
    "Chuẩn hoá phía Treasury: chuẩn khoá base cho bước tổng hợp.",
    [{"name": "treasury_filled", "type": "table", "source": "skill"}],
    "treasury_norm",
    [{
        "id": "treasury_norm", "kind": "transform", "input_ref": "treasury_filled",
        "params": {"rules": [
            {"type": "derive", "field": "base", "value": "expr: base.strip().upper()"},
        ]},
    }],
)

# ── 5. dedupe_market: collapse the pair the bank double-sent ───────────────────
# Dedup must run on the NORMALIZED key, but the raw market pair is mixed-case +
# padded, so first derive a canonical key, THEN dedupe on it.

_dedupe_market = _spec(
    "dedupe_market", "An Khử Trùng Market", "transform",
    "Khử trùng phía Market: chuẩn hoá pair rồi bỏ bản ghi bị gửi trùng.",
    [{"name": "market_clean", "type": "table", "source": "skill"}],
    "market_deduped",
    [{
        "id": "market_deduped", "kind": "transform", "input_ref": "market_clean",
        "params": {"rules": [
            {"type": "derive", "field": "pair", "value": "expr: pair.strip().upper()"},
            {"type": "dedupe", "key": ["pair"], "strategy": "keep_first"},
        ]},
    }],
    acceptance=[{
        "id": "AC-MARKET-PAIR-UNIQUE", "kind": "invariant",
        "expect": "expr: max_count(market_deduped.pair) == 1",
        "source_br": ["BR-FX-DEDUPE"],
    }],
)

# ── 6. normalize_market: rename market_rate → rate (shared compare column) ─────

_normalize_market = _spec(
    "normalize_market", "An Chuẩn Hoá Market", "transform",
    "Chuẩn hoá phía Market: đổi tên market_rate → rate để đối chiếu cùng cột.",
    [{"name": "market_deduped", "type": "table", "source": "skill"}],
    "market_norm",
    [{
        "id": "market_norm", "kind": "transform", "input_ref": "market_deduped",
        "params": {"rules": [
            {"type": "rename", "map": {"market_rate": "rate"}},
        ]},
    }],
)

# ── 7. reconcile_rates: treasury vs market on the pair key (key_normalize) ─────
# key_normalize [trim, upper] folds the cosmetic skew (" usd/vnd " ↔ "USD/VND").
# compare_fields=["rate"] makes the op compare rate_left (treasury) vs rate_right
# (market); tolerance 0 ⇒ any difference is a "mismatch". The output carries
# pair, base, quote, source (treasury-only), rate_left, rate_right, _match.

_reconcile = _spec(
    "reconcile_rates", "An Đối Chiếu", "reconcile",
    "Đối chiếu tỷ giá Treasury vs Market theo cặp tiền (chuẩn hoá khoá).",
    [
        {"name": "treasury_norm", "type": "table", "source": "skill"},
        {"name": "market_norm", "type": "table", "source": "skill"},
    ],
    "recon",
    [{
        "id": "recon", "kind": "reconcile",
        "params": {
            "left_ref": "treasury_norm",
            "right_ref": "market_norm",
            "key": ["pair"],
            "key_normalize": ["trim", "upper"],
            "compare_fields": ["rate"],
            "tolerance": 0,
            "on_mismatch": "flag",
        },
    }],
)

# ── 8. compute_deltas: abs delta + delta_bps + tolerance flag ─────────────────
# rate_left = treasury, rate_right = market. abs_delta = |market - treasury|.
# delta_bps = abs_delta / treasury * 10000. over_tolerance is a boolean column.

_compute_deltas = _spec(
    "compute_deltas", "An Tính Lệch", "transform",
    "Tính chênh lệch tỷ giá: tuyệt đối, quy ra điểm cơ bản (bps), cờ vượt ngưỡng.",
    [{"name": "recon", "type": "table", "source": "skill"}],
    "deltas",
    [{
        "id": "deltas", "kind": "transform", "input_ref": "recon",
        "params": {"rules": [
            {
                "type": "derive", "field": "abs_delta",
                "value": "expr: abs(rate_right - rate_left)",
            },
            {
                "type": "derive", "field": "delta_bps",
                "value": f"expr: abs(rate_right - rate_left) / rate_left * {BPS_PER_UNIT}",
            },
            {
                "type": "derive", "field": "over_tolerance",
                "value": f"expr: abs(rate_right - rate_left) / rate_left * {BPS_PER_UNIT} > {TOLERANCE_BPS}",
            },
        ]},
    }],
)

# ── 9. aggregate_by_base: group-by base currency (pair count + worst bps) ──────

_aggregate = _spec(
    "aggregate_by_base", "An Tổng Hợp", "transform",
    "Tổng hợp theo đồng tiền gốc: số cặp, bps lệch lớn nhất, tổng |chênh lệch|.",
    [{"name": "deltas", "type": "table", "source": "skill"}],
    "base_agg",
    [{
        "id": "base_agg", "kind": "aggregate", "input_ref": "deltas",
        "params": {
            "group_by": ["base"],
            "aggregations": [
                {"field": "pair", "func": "count", "as": "pair_count"},
                {"field": "delta_bps", "func": "max", "as": "max_bps"},
                {"field": "abs_delta", "func": "sum", "as": "total_abs_delta"},
            ],
        },
    }],
)

# ── 10. detect_breaches: flag pairs whose bps disagreement breaches tolerance ──

_detect = _spec(
    # RESERVED-NAME FOOT-GUN: the skill_id must NOT be "detect_anomalies" — the
    # Executor hard-codes that exact activity name (alongside "reconcile_bi_cqt" /
    # "write_reports") as a tax-pipeline LLM-narrative trigger. A compiled step's
    # ``activity`` is None, so its ``activity_name`` falls through to this NODE ID;
    # naming it "detect_anomalies" would make every run invoke the LLM service and
    # break the NO-LLM contract. Use the non-colliding "detect_breaches".
    "detect_breaches", "An Cảnh Báo", "detect",
    "Phát hiện cặp tiền lệch vượt ngưỡng dung sai (bps) — cần điều tra.",
    [{"name": "deltas", "type": "table", "source": "skill"}],
    "breaches",
    [{
        "id": "breaches", "kind": "detect", "input_ref": "deltas",
        "params": {"checks": [
            {
                "id": "tolerance_breach",
                "predicate": (
                    f"expr: delta_bps != null and delta_bps > {TOLERANCE_BPS}"
                ),
                "severity": "error",
            },
        ]},
    }],
)

# ── 11. enrich_exposure: join the exposure table + weight impact ──────────────
# The exposure table (notional per base currency) is pulled via a deterministic
# fixture-snapshot ``fetch`` op, joined onto the deltas on ``base`` (a real ``merge``
# join), then each pair's bps disagreement is weighted by notional.

_enrich = _spec(
    "enrich_exposure", "An Gắn Rủi Ro", "mapping",
    "Gắn dư nợ (notional) theo đồng tiền gốc và tính tác động trọng số rủi ro.",
    [{"name": "deltas", "type": "table", "source": "skill"}],
    "enriched",
    [
        {
            "id": "op_fetch_exposure", "kind": "fetch", "input_ref": "deltas",
            "params": {"source": "recording", "recording_id": "fx_exposure_2026_06"},
        },
        {
            "id": "op_join_exposure", "kind": "merge",
            "input_ref": ["deltas", "op_fetch_exposure.output"],
            "params": {"mode": "join", "join_key": ["base"], "join_how": "left"},
        },
        {
            "id": "enriched", "kind": "transform",
            "input_ref": "op_join_exposure.output",
            "params": {"rules": [
                {
                    "type": "derive", "field": "weighted_impact",
                    "value": "expr: delta_bps * notional_m",
                },
            ]},
        },
    ],
)

# ── 12. narrate: derive a per-pair human summary string ───────────────────────

_narrate = _spec(
    "narrate", "An Diễn Giải", "narrative",
    "Diễn giải mỗi cặp tiền: trạng thái khớp/lệch + mức bps cho báo cáo.",
    [{"name": "enriched", "type": "table", "source": "skill"}],
    "narrated",
    [{
        "id": "narrated", "kind": "transform", "input_ref": "enriched",
        "params": {"rules": [
            {
                "type": "derive", "field": "status",
                "value": f"expr: 'BREACH' if delta_bps > {TOLERANCE_BPS} else ('OK' if delta_bps == 0 else 'WITHIN')",
            },
            {
                "type": "derive", "field": "summary",
                "value": (
                    "expr: pair + ': ' + status + ' (' + "
                    "str(round(delta_bps, 2)) + ' bps)'"
                ),
            },
        ]},
    }],
)

# ── 13/REPORT: select the final FX reconciliation report columns ──────────────

_report = _spec(
    "report", "An Báo Cáo", "report",
    "Lập báo cáo đối chiếu FX: cặp tiền, tỷ giá hai nguồn, bps lệch, tác động, tóm tắt.",
    [{"name": "narrated", "type": "table", "source": "skill"}],
    "fx_report",
    [{
        "id": "fx_report", "kind": "report", "input_ref": "narrated",
        "params": {
            "format": "csv",
            "columns": [
                "pair", "rate_left", "rate_right", "abs_delta",
                "delta_bps", "weighted_impact", "status", "summary",
            ],
            "filename": "fx_reconciliation_report.csv",
        },
    }],
)


#: The canonical >=10-skill usecase-3 team (single source of truth). The golden
#: fixture re-exports this exact list; the live seed compiles it.
USECASE3_SKILL_SPECS: list[dict] = [
    _ingest_treasury, _ingest_market, _fill_source, _normalize_treasury,
    _dedupe_market, _normalize_market, _reconcile, _compute_deltas,
    _aggregate, _detect, _enrich, _narrate, _report,
]


def _node(skill_id: str, label: str) -> dict:
    return {"id": skill_id, "data": {"label": label}}


#: The team graph (producer → consumer). See module docstring for the scenario.
USECASE3_GRAPH: dict = {
    "nodes": [_node(s["skill_id"], s["name"]) for s in USECASE3_SKILL_SPECS],
    "edges": [
        # treasury leg
        {"source": "ingest_treasury", "target": "fill_source"},
        {"source": "fill_source", "target": "normalize_treasury"},
        {"source": "normalize_treasury", "target": "reconcile_rates"},
        # market leg
        {"source": "ingest_market", "target": "dedupe_market"},
        {"source": "dedupe_market", "target": "normalize_market"},
        {"source": "normalize_market", "target": "reconcile_rates"},
        # reconcile → deltas → fan-out (aggregate / detect / enrich)
        {"source": "reconcile_rates", "target": "compute_deltas"},
        {"source": "compute_deltas", "target": "aggregate_by_base"},
        {"source": "compute_deltas", "target": "detect_breaches"},
        {"source": "compute_deltas", "target": "enrich_exposure"},
        # enrich → narrate → report
        {"source": "enrich_exposure", "target": "narrate"},
        {"source": "narrate", "target": "report"},
        # aggregate_by_base and detect_breaches are terminal evaluator nodes whose
        # findings the golden asserts directly (a real per-base exposure roll-up and
        # a real breach alert — no further downstream consumer).
    ],
}

# Fetch snapshots keyed ``step_id → {op_id: records}`` — every ``fetch`` op in the
# team is covered (the two NEW source fetches + the pre-existing exposure fetch), so
# a one-click run (empty inputs) feeds them all deterministically.
USECASE3_FETCH_SNAPSHOTS = {
    "ingest_treasury": {"op_src_treasury": USECASE3_TREASURY_RECORDS},
    "ingest_market": {"op_src_market": USECASE3_MARKET_RECORDS},
    "enrich_exposure": {"op_fetch_exposure": USECASE3_EXPOSURE_RECORDS},
}


# Stable identity for the seeded builtin team (idempotent upsert key).
USECASE3_WORKFLOW_ID = "usecase3_fx_reconciliation"
USECASE3_WORKFLOW_NAME = "Usecase 3 — Đối chiếu tỷ giá FX (Treasury vs Market)"
USECASE3_DOMAIN = "finance"
# Tenant ownership: workflows are tenant-scoped DATA (the /workflows list filters
# strictly by tenant_id). FPTShop owns the finance demo team. The tenant is NOT a
# security boundary — the JWT chain still binds at request time — but a NULL tenant
# would be invisible to every tenant, so we stamp a concrete one.
USECASE3_TENANT_ID = "fptshop"
USECASE3_OWNER_ROLE = "finance.analyst"

#: Hand-authored db_bulk_insert step to log FX pair results to domain.fx_reconciliation_results.
USECASE3_DB_BULK_INSERT_RESULTS_STEP = {
    "id": "log_results",
    "type": "action",
    "activity": "db_bulk_insert",
    "title": "Log FX pair results to domain.fx_reconciliation_results",
    "depends_on": ["narrate"],
    "config": {"table": "fx_reconciliation_results"},
    "inputs": {"rows": "${narrate.narrated}"},
}

__all__ = [
    "TOLERANCE_BPS",
    "BPS_PER_UNIT",
    "DEFAULT_TREASURY_SOURCE",
    "USECASE3_SKILL_SPECS",
    "USECASE3_GRAPH",
    "USECASE3_TREASURY_RECORDS",
    "USECASE3_MARKET_RECORDS",
    "USECASE3_EXPOSURE_RECORDS",
    "USECASE3_FETCH_SNAPSHOTS",
    "USECASE3_WORKFLOW_ID",
    "USECASE3_WORKFLOW_NAME",
    "USECASE3_DOMAIN",
    "USECASE3_TENANT_ID",
    "USECASE3_OWNER_ROLE",
    "USECASE3_DB_BULK_INSERT_RESULTS_STEP",
]
