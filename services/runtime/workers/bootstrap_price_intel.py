"""Bootstrap the W5 price-intelligence personas (spec: teams-new-ai-native-redesign T-5.2).

Two personas that together form a one-click price-intel team — a *competitor price
crawler* feeding a *price comparator*:

* **An Dò Giá** (``fetch.competitor_prices``)  — skill_type ``fetch``. Its single
  default step is a ``fetch`` op whose runtime data comes from the Temporal activity
  ``fetch_competitor_prices`` (the crawler lane owns the activity + the real HTTP
  crawler; this lane only references it by name). The activity yields the SHARED
  contract columns ``{sku, competitor, price, currency, url, fetched_at}`` and runs on
  a SEPARATE task-queue so a slow/blocked crawl never starves the finance fetch queue.
  Public competitor sites need no captured session, so an HTTP crawl is the right
  affordance (NOT a browser record→replay).

* **An So Giá** (``compare.prices``) — skill_type ``reconcile``. A *quick win* that
  COMPOSES the existing deterministic op kinds (no new op): ``reconcile`` our price
  vs the competitor price by ``sku`` → ``detect`` undercuts/anomalies → ``report``.
  The narrative summary MAY use the W4 ``llm_generate`` op (feature ``narrative``,
  tier ``light``) — gateway-routed, fail-closed to a deterministic mock in trial.

Both personas reference each other through a stable shape: An Dò Giá's output table
``competitor_prices`` carries the contract columns; An So Giá takes that table plus
our own ``our_prices`` table and reconciles them. The price-intel SPEC TEMPLATE
(:data:`PRICE_INTEL_SKILL_SPECS` / :data:`PRICE_INTEL_GRAPH`) wires fetch → compare so
``teams/new`` can one-click compose the team (pattern: ``builtin_usecase*``).

Registration follows the roster pattern of ``bootstrap_pure_llm`` / ``bootstrap_finance``:
``register`` into an :class:`WorkerRegistry` (write-through to ``workers`` +
``worker_capabilities`` via ``save_to_db``) so ``find_by_capability`` resolves these
personas at run time and ``GET /workers`` surfaces their Vietnamese ``display_name``.
Idempotent — ``WorkerRegistry.register`` upserts. Per corrections ②③ the roster path
(NOT a bare ``POST /workers``) is what writes ``worker_capabilities``; the Temporal
worker loads the registry once at boot, so a restart is required after a fresh seed.

The crawler lane owns the ``fetch_competitor_prices`` activity, its column contract,
the connector interface + deterministic mock adapter, and the ``price_crawler_live``
feature flag (OFF by default). This module does NOT implement the crawler; it only
names the activity + columns the compose pipeline depends on.
"""
from __future__ import annotations

import logging
from typing import Any

from services.runtime.workers.registry import WorkerRegistry, Worker, Capability

logger = logging.getLogger("agentos.bootstrap_price_intel")

_NO_CODE_GEN: dict[str, Any] = {"escape_hatch": False, "custom_python": None}

# ── Capability ids (English identifiers; verb.noun convention, correction ⑧) ──
FETCH_COMPETITOR_PRICES_CAPABILITY = "fetch.competitor_prices"
COMPARE_PRICES_CAPABILITY = "compare.prices"

# ── Shared contract (the crawler lane OWNS these — referenced here by name) ────
#: The Temporal activity An Dò Giá's fetch op resolves its data from. The crawler
#: lane @register-s it on a SEPARATE task-queue; this lane only references the name.
FETCH_COMPETITOR_PRICES_ACTIVITY = "fetch_competitor_prices"
#: Columns the activity yields (the price-record contract). An So Giá reconciles on
#: ``sku`` and compares ``price``; the rest are provenance/audit columns.
COMPETITOR_PRICE_COLUMNS: tuple[str, ...] = (
    "sku", "competitor", "price", "currency", "url", "fetched_at",
)

# Undercut threshold: a competitor priced at or below this fraction of OUR price is
# flagged as a genuine undercut (5 % below). A constant — never a clock/RNG value.
UNDERCUT_RATIO = 0.95

# Output table names (the wiring contract between the two personas + the template).
COMPETITOR_PRICES_TABLE = "competitor_prices"
OUR_PRICES_TABLE = "our_prices"


def _spec(
    skill_id: str,
    name: str,
    skill_type: str,
    mission: str,
    inputs: list[dict[str, Any]],
    output: str,
    operations: list[dict[str, Any]],
    *,
    acceptance_criteria: list[dict[str, Any]] | None = None,
    generated_by: str = "bootstrap_price_intel",
) -> dict[str, Any]:
    """Assemble one price-intel persona default spec with the common boilerplate."""
    return {
        "skill_id": skill_id,
        "name": name,
        "skill_type": skill_type,
        "mission": mission,
        "inputs": inputs,
        "outputs": [{"name": output, "type": "table"}],
        "operations": operations,
        "acceptance_criteria": acceptance_criteria or [],
        "code_gen": dict(_NO_CODE_GEN),
        "provenance": {
            "source_br": [],
            "generated_by": generated_by,
            "confidence": 1.0,
        },
        "version": 1,
    }


# ── 1. An Dò Giá — crawl competitor prices via the fetch_competitor_prices activity.
# A TRUE source worker (no upstream frame): its single step is a ``fetch`` op with
# source="live" — the executor threads the ``fetch_competitor_prices`` activity output
# (the contract columns) into ``fetch_data`` for this op. In a pre-activation trial the
# fetch fail-closes to "Mô phỏng" (no live crawl on sample data); with the
# ``price_crawler_live`` flag OFF the activity itself returns deterministic mock records.
FETCH_PRICES_SPEC: dict[str, Any] = _spec(
    "an_do_gia", "An Dò Giá", "fetch",
    "Dò giá đối thủ trên các trang công khai đã được duyệt, trả về bảng giá "
    "theo SKU (sku, đối thủ, giá, tiền tệ, URL, thời điểm thu).",
    [],
    COMPETITOR_PRICES_TABLE,
    [
        {
            "id": COMPETITOR_PRICES_TABLE,
            "kind": "fetch",
            "description": "Thu thập giá đối thủ qua activity fetch_competitor_prices "
                           "(task-queue riêng; mock khi cờ price_crawler_live tắt).",
            "source_br": [],
            "params": {
                "source": "live",
                # The activity the crawler lane registers; documents the binding for
                # the executor (live-fetch source → activity name).
                "access_method": FETCH_COMPETITOR_PRICES_ACTIVITY,
            },
        },
    ],
)


# ── 2. An So Giá — reconcile our price vs competitor → detect undercut → report.
# A COMPOSE persona (skill_type ``reconcile``): no new op kind. It takes two tables —
# our own price list (``our_prices``) and the crawled competitor prices
# (``competitor_prices``, the contract columns) — and:
#   (a) reconcile on ``sku`` comparing ``price`` → yields price_left (ours) /
#       price_right (competitor) + a ``_match`` status;
#   (b) detect undercut: competitor price at/below 95 % of ours (a real threat);
#   (c) report the comparison.
# The narrative summary uses the W4 ``llm_generate`` op (feature ``narrative``) —
# gateway-routed, fail-closed to a deterministic mock in trial.
COMPARE_PRICES_SPEC: dict[str, Any] = _spec(
    "an_so_gia", "An So Giá", "reconcile",
    "So giá của ta với giá đối thủ theo SKU, phát hiện trường hợp bị bán phá giá "
    "(đối thủ rẻ hơn) và bất thường, rồi lập báo cáo kèm tóm tắt.",
    [
        {"name": OUR_PRICES_TABLE, "type": "table", "source": "skill"},
        {"name": COMPETITOR_PRICES_TABLE, "type": "table", "source": "skill"},
    ],
    "price_comparison",
    [
        # (a) reconcile our price vs competitor price by sku → a joined frame with
        # price_left (ours) / price_right (competitor) + a ``_match`` status column.
        {
            "id": "op_reconcile_prices",
            "kind": "reconcile",
            "description": "Đối soát giá của ta với giá đối thủ theo SKU.",
            "source_br": [],
            "params": {
                "left_ref": OUR_PRICES_TABLE,
                "right_ref": COMPETITOR_PRICES_TABLE,
                "key": ["sku"],
                "compare_fields": ["price"],
                "tolerance": 0,
                "on_mismatch": "flag",
            },
        },
        # (b) detect undercut/anomaly: competitor (price_right) at/below 95 % of ours
        # (price_left). A ``detect`` op emits a FINDINGS table (row_index/check_id/
        # severity), so it is a TERMINAL alert branch — NOT a frame the report reads.
        # Both sides present (a matched row) is required so a missing competitor SKU is
        # not mistaken for an undercut.
        {
            "id": "undercut_findings",
            "kind": "detect",
            "input_ref": "op_reconcile_prices.output",
            "description": "Phát hiện đối thủ bán phá giá (rẻ hơn ta từ 5%).",
            "source_br": [],
            "params": {
                "checks": [
                    {
                        "id": "competitor_undercut",
                        "predicate": (
                            "expr: price_left != null and price_right != null and "
                            f"price_right <= price_left * {UNDERCUT_RATIO}"
                        ),
                        "severity": "error",
                    },
                ],
            },
        },
        # (c) narrative summary of the comparison (W4 llm_generate; mock in trial). It
        # reads the RECONCILE frame (which carries the price columns) and writes the
        # summary into a ``summary`` column — keeping the frame intact for the report.
        {
            "id": "op_summarize_comparison",
            "kind": "llm_generate",
            "input_ref": "op_reconcile_prices.output",
            "description": "Tóm tắt tình hình giá: SKU nào bị phá giá, mức chênh.",
            "source_br": [],
            "params": {
                "prompt": "Tóm tắt ngắn gọn tình hình so giá: nêu các SKU đối thủ bán "
                          "rẻ hơn ta và mức chênh lệch, bằng tiếng Việt.\n${input}",
                "system_prompt": "Bạn là trợ lý phân tích giá bán lẻ. Trả lời ngắn gọn, "
                                 "bằng tiếng Việt, không bịa số liệu.",
                "feature": "narrative",
                "model_tier": "light",
                "output": "text",
                "output_field": "summary",
                "max_tokens": 512,
            },
        },
        # (d) report the final comparison table (reconcile frame + the narrative).
        {
            "id": "price_comparison",
            "kind": "report",
            "input_ref": "op_summarize_comparison.output",
            "description": "Lập báo cáo so giá (SKU, giá ta, giá đối thủ, trạng thái).",
            "source_br": [],
            "params": {
                "format": "csv",
                "columns": ["sku", "price_left", "price_right", "_match", "summary"],
                "filename": "price_comparison_report.csv",
            },
        },
    ],
)


# ── Persona roster (display_name + kind + capability + risk) ──────────────────
# An Dò Giá is API_SERVICE (a data-acquisition worker reaching public sites through the
# crawler activity). An So Giá is AI_REASONING (pure compose + a narrative LLM step).
# Both are risk_level "normal" — read-only acquisition + analysis, no risky_action.
_PRICE_INTEL_WORKERS: list[dict[str, Any]] = [
    {
        "worker_id": FETCH_PRICES_SPEC["skill_id"],
        "display_name": FETCH_PRICES_SPEC["name"],
        "capabilities": [FETCH_COMPETITOR_PRICES_CAPABILITY],
        "owner_role": "platform.integrations",
        "risk_level": "normal",
        "default_spec": FETCH_PRICES_SPEC,
    },
    {
        "worker_id": COMPARE_PRICES_SPEC["skill_id"],
        "display_name": COMPARE_PRICES_SPEC["name"],
        "capabilities": [COMPARE_PRICES_CAPABILITY],
        "owner_role": "platform.ai",
        "risk_level": "normal",
        "default_spec": COMPARE_PRICES_SPEC,
    },
]

#: Map capability_id → the persona's default skill_spec (composer / one-click).
PRICE_INTEL_DEFAULT_SPECS: dict[str, dict[str, Any]] = {
    a["capabilities"][0]: a["default_spec"] for a in _PRICE_INTEL_WORKERS
}


# ── Spec template: An Dò Giá → An So Giá (fetch → compare) ────────────────────
#: The price-intel team's worker specs (one-click compose). An So Giá consumes An Dò
#: Giá's ``competitor_prices`` output plus an ``our_prices`` table the caller supplies.
PRICE_INTEL_SKILL_SPECS: list[dict[str, Any]] = [FETCH_PRICES_SPEC, COMPARE_PRICES_SPEC]


def _node(skill_id: str, label: str) -> dict[str, Any]:
    return {"id": skill_id, "data": {"label": label}}


#: The team graph (producer → consumer): An Dò Giá feeds An So Giá.
PRICE_INTEL_GRAPH: dict[str, Any] = {
    "nodes": [_node(s["skill_id"], s["name"]) for s in PRICE_INTEL_SKILL_SPECS],
    "edges": [
        {"source": FETCH_PRICES_SPEC["skill_id"], "target": COMPARE_PRICES_SPEC["skill_id"]},
    ],
}

# Stable identity for a seeded price-intel team (idempotent upsert key), mirroring the
# builtin_usecase* shape so teams/new + the seed path can adopt it uniformly.
PRICE_INTEL_WORKFLOW_ID = "price_intel_team"
PRICE_INTEL_WORKFLOW_NAME = "So giá đối thủ — Price intelligence"
PRICE_INTEL_DOMAIN = "finance"
# Tenant ownership: workflows are tenant-scoped DATA. FPT Shop owns the demo team
# (price intel serves both FPT Shop + Long Châu; the tenant is NOT a security
# boundary — the JWT chain still binds — but a NULL tenant is invisible to everyone).
PRICE_INTEL_TENANT_ID = "fptshop"
PRICE_INTEL_OWNER_ROLE = "finance.analyst"


def _capability_description(name: str) -> str:
    return {
        FETCH_COMPETITOR_PRICES_CAPABILITY:
            "Thu thập giá đối thủ trên trang công khai đã duyệt (qua crawler).",
        COMPARE_PRICES_CAPABILITY:
            "So giá của ta với giá đối thủ, phát hiện phá giá, lập báo cáo.",
    }.get(name, "")


def register_price_intel_workers(registry: WorkerRegistry) -> int:
    """Register the 2 price-intel personas + capabilities into ``registry``.

    Returns the count registered. Idempotent (``WorkerRegistry.register`` upserts).
    The capability is attached so ``find_by_capability`` resolves the persona, and the
    Vietnamese ``display_name`` is what ``GET /workers`` surfaces.
    """
    count = 0
    for defn in _PRICE_INTEL_WORKERS:
        spec = Worker(
            worker_id=defn["worker_id"],
            display_name=defn["display_name"],
            capabilities=[
                Capability(name=c, description=_capability_description(c))
                for c in defn["capabilities"]
            ],
            owner_role=defn["owner_role"],
            version="1.0.0",
            risk_level=defn["risk_level"],
        )
        registry.register(spec)
        from services.runtime.ai.skill_labels import register_persona
        for _cap in defn["capabilities"]:
            register_persona(_cap, defn["display_name"])  # T-1: one persona resolver
        count += 1
        logger.info(
            "Registered price-intel persona %s → %s", defn["worker_id"], defn["display_name"]
        )
    return count


__all__ = [
    "register_price_intel_workers",
    "PRICE_INTEL_DEFAULT_SPECS",
    "FETCH_PRICES_SPEC",
    "COMPARE_PRICES_SPEC",
    "FETCH_COMPETITOR_PRICES_CAPABILITY",
    "COMPARE_PRICES_CAPABILITY",
    "FETCH_COMPETITOR_PRICES_ACTIVITY",
    "COMPETITOR_PRICE_COLUMNS",
    "UNDERCUT_RATIO",
    "COMPETITOR_PRICES_TABLE",
    "OUR_PRICES_TABLE",
    "PRICE_INTEL_SKILL_SPECS",
    "PRICE_INTEL_GRAPH",
    "PRICE_INTEL_WORKFLOW_ID",
    "PRICE_INTEL_WORKFLOW_NAME",
    "PRICE_INTEL_DOMAIN",
    "PRICE_INTEL_TENANT_ID",
    "PRICE_INTEL_OWNER_ROLE",
]
