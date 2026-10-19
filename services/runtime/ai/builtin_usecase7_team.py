"""Builtin usecase-7 team — the LIVE API-fetch demo (the ``source="api"`` proof).

Unlike usecase 1–6 (deterministic, fixture-embedded ``fetch`` snapshots), usecase 7
deliberately does a REAL HTTP call at run time: its source skill's ``fetch`` op uses
``source="api"`` against a stable, open, no-key public API (Frankfurter FX rates, ECB
reference data), with NO embedded snapshot — so a one-click run exercises the full
api-fetch path end-to-end (``resolve_api_fetch_data`` → SSRF-guarded httpx → parse →
DataFrame). This is the "6+1" case the user asked for: it confirms the new API fetch
source works against a real external service.

Determinism note: FX rates change daily, so the golden asserts STRUCTURE (the expected
currency columns exist + are positive numbers), NOT exact values. The run is
network-dependent (needs worker egress + the API being up) — by design, since the point
is a live external call.

Frankfurter serves ECB reference rates (≈30 majors) — it does NOT include VND, so this
demo uses EUR/JPY/GBP/CNY (all ECB currencies). See ``USECASE7_CURRENCIES``.
"""

from __future__ import annotations

_NO_CODE_GEN = {"escape_hatch": False, "custom_python": None}

# Stable, open, no-key public API. The api fetch source calls it LIVE (no snapshot).
# Use the canonical api.frankfurter.dev/v1 host directly (the legacy api.frankfurter.app
# 301-redirects there; we intentionally do NOT follow redirects — SSRF safety — so we
# target the final 200 endpoint). Params are base/symbols on the .dev API.
USECASE7_CURRENCIES = ("EUR", "JPY", "GBP", "CNY")
USECASE7_API_URL = (
    "https://api.frankfurter.dev/v1/latest?base=USD&symbols=" + ",".join(USECASE7_CURRENCIES)
)


def _spec(
    skill_id: str, name: str, skill_type: str, mission: str,
    inputs: list[dict], output: str, operations: list[dict],
) -> dict:
    """Assemble one skill_spec with the common boilerplate (mirrors usecase-3)."""
    return {
        "skill_id": skill_id,
        "name": name,
        "skill_type": skill_type,
        "mission": mission,
        "inputs": inputs,
        "outputs": [{"name": output, "type": "table"}],
        "operations": operations,
        "acceptance_criteria": [],
        "code_gen": dict(_NO_CODE_GEN),
        "provenance": {"source_br": [], "generated_by": "hand_authored_golden", "confidence": 1.0},
        "version": 1,
    }


# ── 1. fetch_fx_rates: LIVE call to the public FX API (source="api") ───────────
# A TRUE source (inputs=[]) whose single op is a source="api" fetch. No snapshot → the
# run does a real HTTP GET (frankfurter), record_path "rates" → a 1-row table whose
# columns are the requested currency codes. The op id == the output name so the fetch op
# produces the skill output directly (the price-skill convention).
_fetch_fx = _spec(
    "fetch_fx_rates", "An Gọi API Tỷ Giá", "fetch",
    "Gọi API tỷ giá công khai (Frankfurter) lấy tỷ giá USD hiện hành — nguồn API trực tiếp.",
    [],
    "fx_rates",
    [{
        "id": "fx_rates",
        "kind": "fetch",
        "params": {
            "source": "api",
            "url": USECASE7_API_URL,
            "method": "GET",
            "response_format": "json",
            "record_path": "rates",
            "auth": {"type": "none"},
        },
    }],
)

# ── 2. label_base: stamp the base currency onto the fetched rate row ───────────
_label_base = _spec(
    "label_base", "An Gắn Nhãn", "transform",
    "Gắn nhãn đồng tiền gốc (USD) cho bảng tỷ giá lấy từ API.",
    [{"name": "fx_rates", "type": "table", "source": "skill"}],
    "fx_labeled",
    [{
        "id": "fx_labeled", "kind": "transform", "input_ref": "fx_rates",
        "params": {"rules": [{"type": "derive", "field": "base", "value": "expr: 'USD'"}]},
    }],
)

# ── 3. report: the FX-rate report (base + each currency column) ────────────────
_report = _spec(
    "report", "An Báo Cáo", "report",
    "Lập báo cáo tỷ giá USD lấy trực tiếp từ API.",
    [{"name": "fx_labeled", "type": "table", "source": "skill"}],
    "fx_api_report",
    [{
        "id": "fx_api_report", "kind": "report", "input_ref": "fx_labeled",
        "params": {
            "format": "csv",
            "columns": ["base", *USECASE7_CURRENCIES],
            "filename": "fx_api_rates.csv",
        },
    }],
)


#: The canonical usecase-7 team (single source of truth).
USECASE7_SKILL_SPECS: list[dict] = [_fetch_fx, _label_base, _report]


def _node(skill_id: str, label: str) -> dict:
    return {"id": skill_id, "data": {"label": label}}


USECASE7_GRAPH: dict = {
    "nodes": [_node(s["skill_id"], s["name"]) for s in USECASE7_SKILL_SPECS],
    "edges": [
        {"source": "fetch_fx_rates", "target": "label_base"},
        {"source": "label_base", "target": "report"},
    ],
}

# LIVE: no embedded snapshot — the source="api" fetch op runs a real HTTP call at run
# time (the whole point of usecase 7). seed → inject_fetch_snapshots({}) is a no-op.
USECASE7_FETCH_SNAPSHOTS: dict = {}

USECASE7_WORKFLOW_ID = "usecase7_api_fetch"
USECASE7_WORKFLOW_NAME = "Usecase 7 — Lấy tỷ giá qua API (nguồn API trực tiếp)"
USECASE7_DOMAIN = "finance"
USECASE7_TENANT_ID = "fptshop"
USECASE7_OWNER_ROLE = "finance.analyst"

__all__ = [
    "USECASE7_CURRENCIES",
    "USECASE7_API_URL",
    "USECASE7_SKILL_SPECS",
    "USECASE7_GRAPH",
    "USECASE7_FETCH_SNAPSHOTS",
    "USECASE7_WORKFLOW_ID",
    "USECASE7_WORKFLOW_NAME",
    "USECASE7_DOMAIN",
    "USECASE7_TENANT_ID",
    "USECASE7_OWNER_ROLE",
]
