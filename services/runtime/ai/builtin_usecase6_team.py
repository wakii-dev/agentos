"""Builtin usecase-6 team — browser-download demo (record → replay → process).

Unlike usecases 1-5 (one-click, fixture-embedded data), usecase-6's source data is
fetched LIVE: the first skill's ``fetch`` op replays a TAUGHT browser recording
(``access_method='browser_recording'``) to download a real CSV from a portal, and the
run-path wiring (``recording_fetch.resolve_browser_recording_fetch_data``) parses it
into the fetch op's DataFrame. The rest of the team then cleans + prices + reports it.

The fetch skill id is a REGISTERED skill (``an_tai_xuat_portal``) so the recording
(``skill_recordings.skill_id`` FK → ``skills``) and the login-session binding resolve.
The recording + a login session are bound at CAPTURE (seed: scripts/seed_browser_
download_demo.py); at run-start the binding is threaded into ``_session_worker_map`` by
``session_preflight.browser_recording_bindings`` so the replay reads its session.

Plain JSON dicts only (no pandas, no test imports) — safe to import at app boot.
"""
from __future__ import annotations

# The registered fetch skill + its taught recording (seeded with a stable id so the
# team spec can reference it). See scripts/seed_browser_download_demo.py.
USECASE6_FETCH_SKILL_ID = "an_tai_xuat_portal"
USECASE6_RECORDING_ID = "rec_uc6portaldemo"

_NO_CODE_GEN = {"escape_hatch": False, "custom_python": None}


def _spec(skill_id, name, skill_type, mission, inputs, output, operations):
    return {
        "skill_id": skill_id, "name": name, "skill_type": skill_type, "mission": mission,
        "inputs": inputs, "outputs": [{"name": output, "type": "table"}],
        "operations": operations, "acceptance_criteria": [],
        "code_gen": dict(_NO_CODE_GEN),
        "provenance": {"source_br": [], "generated_by": "hand_authored_demo", "confidence": 1.0},
        "version": 1,
    }


# 1. fetch_portal: replay the taught recording → download the portal CSV (sku,price,qty)
_fetch_portal = _spec(
    USECASE6_FETCH_SKILL_ID, "An Tải Xuất (Cổng NCC)", "fetch",
    "Phát lại phiên ghi để đăng nhập cổng nhà cung cấp và tải báo cáo giá (CSV).",
    [],
    "portal_raw",
    [{
        "id": "op_portal_fetch", "kind": "fetch",
        "params": {"source": "recording", "access_method": "browser_recording",
                   "recording_id": USECASE6_RECORDING_ID},
    }],
)

# 2. clean: drop blank rows, cast price/qty to numbers
_clean = _spec(
    "clean_portal", "An Làm Sạch", "transform",
    "Bỏ dòng trống, ép kiểu giá và số lượng về số.",
    [{"name": "portal_raw", "type": "table", "source": "skill"}],
    "portal_clean",
    [{
        "id": "portal_clean", "kind": "transform", "input_ref": "portal_raw",
        "params": {"rules": [
            {"type": "drop_rows", "predicate": "expr: sku == null"},
            {"type": "cast", "field": "price", "to_type": "float"},
            {"type": "cast", "field": "qty", "to_type": "float"},
        ]},
    }],
)

# 3. price_total: derive line total = price * qty
_total = _spec(
    "price_total", "An Tính Thành Tiền", "transform",
    "Tính thành tiền mỗi dòng = giá × số lượng.",
    [{"name": "portal_clean", "type": "table", "source": "skill"}],
    "priced",
    [{
        "id": "priced", "kind": "transform", "input_ref": "portal_clean",
        "params": {"rules": [
            {"type": "derive", "field": "total", "value": "expr: price * qty"},
        ]},
    }],
)

# 4. report: select the report columns
_report = _spec(
    "report_portal", "An Báo Cáo", "report",
    "Xuất báo cáo giá hàng từ cổng: SKU, giá, số lượng, thành tiền.",
    [{"name": "priced", "type": "table", "source": "skill"}],
    "portal_report",
    [{
        "id": "portal_report", "kind": "report", "input_ref": "priced",
        "params": {"columns": ["sku", "price", "qty", "total"], "format": "csv",
                   "filename": "supplier_price_report.csv"},
    }],
)

USECASE6_SKILL_SPECS = [_fetch_portal, _clean, _total, _report]


def _node(skill_id, label):
    return {"id": skill_id, "data": {"label": label}, "type": "fetch"}


USECASE6_GRAPH = {
    "nodes": [_node(s["skill_id"], s["name"]) for s in USECASE6_SKILL_SPECS],
    "edges": [
        {"source": USECASE6_FETCH_SKILL_ID, "target": "clean_portal"},
        {"source": "clean_portal", "target": "price_total"},
        {"source": "price_total", "target": "report_portal"},
    ],
}

# No fixture snapshots — the data is fetched LIVE via the recording replay at run time.
USECASE6_FETCH_SNAPSHOTS: dict = {}

USECASE6_WORKFLOW_ID = "usecase6_browser_download"
USECASE6_WORKFLOW_NAME = "Usecase 6 — Tải báo cáo qua trình duyệt (record→replay)"
USECASE6_DOMAIN = "finance"
USECASE6_OWNER_ROLE = "finance.analyst"
USECASE6_TENANT_ID = "fptshop"

__all__ = [
    "USECASE6_SKILL_SPECS", "USECASE6_GRAPH", "USECASE6_FETCH_SNAPSHOTS",
    "USECASE6_WORKFLOW_ID", "USECASE6_WORKFLOW_NAME", "USECASE6_DOMAIN",
    "USECASE6_OWNER_ROLE", "USECASE6_TENANT_ID",
    "USECASE6_FETCH_SKILL_ID", "USECASE6_RECORDING_ID",
]
