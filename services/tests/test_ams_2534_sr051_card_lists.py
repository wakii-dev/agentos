"""#2534: the SR-05.1 approval card's DSMS lists (shop type / area / region) load.

TADS-67760: the card showed «Không tải được danh sách: x-agentos-options-from.arguments.
TenantName phải là đúng một ${…}» — the pack declared FIXED tool arguments, while
``mcp_options.bound_arguments`` (#1831) takes each argument as exactly one ``${ref}``. The
fixed values now live as derived columns of ``s01c_lookup``; every list source of SR-05.1
(card entries + the ``shop_type`` input) must parse AND resolve to the DSMS template.
"""
from __future__ import annotations

import ast
import json
from pathlib import Path

from services.runtime.tools.mcp_options import ARGUMENTS_KEY, OPTIONS_FROM_KEY, bound_arguments

ROOT = Path(__file__).resolve().parents[2]
PACK = ROOT / "services/runtime/workforce_seed/packs/ams-w6-access-config-admin.json"
WF = "wf_ams_sr_05_1"
WANT = {"shop_type": "ShopType", "area": "Area", "region": "Region",
        # #2566 (bản 4, R-13); #2792: the standard catalogs, not the Map* old ↔ new mapping tables
        # (DSMS CI 08/12/2026: MapRegulatedProvince 7 rows, RegulatedProvince 34)
        # #3036 (aegis#554): province / regulated_province read the province lists OF the chosen
        # region (one Region row, Region?code=), so their source binds the Region template
        "legal_entity": "LegalEntity", "province": "Region", "district": "District",
        "ward": "Ward", "regulated_province": "Region",
        "regulated_ward": "RegulatedWard", "province_inside": "ProvinceInside"}
#: #2580 (aegis#465), #3036 (aegis#554): card input → (filter tool argument, parent run input)
PARENT = {"district": ("province", "province"), "ward": ("district", "district"),
          "regulated_ward": ("regulatedProvince", "regulated_province"),
          "area": ("region", "region"), "province_inside": ("area", "area"),
          "province": ("code", "region"), "regulated_province": ("code", "region")}


def _workflow() -> dict:
    doc = json.loads(PACK.read_text(encoding="utf-8"))
    return next(w for w in doc["workflows"] if w["id"] == WF)


def _steps(wf: dict) -> list[dict]:
    return wf["definition"]["steps"]


def _board(wf: dict) -> dict:
    """The lookup step's derived constants, as the card's blackboard holds them."""
    lookup = next(s for s in _steps(wf) if s["id"] == "s01c_lookup")
    row = {d["as"]: ast.literal_eval(d["expr"]) for d in lookup["params"]["derivations"]
           if d["as"].startswith("opt_")}
    return {"s01c_lookup": {"rows_derived": [row]}}


def _sources(wf: dict) -> dict[str, dict]:
    """The DSMS-tool list sources (a pack-table source, #2597, is pinned by test_ams_2597)."""
    out = {}
    for step in _steps(wf):
        for entry in step.get("editable_inputs") or []:
            if OPTIONS_FROM_KEY in entry and "table" not in entry[OPTIONS_FROM_KEY]:
                # bản 7 (#2610): shop 1 of the repeat reads the plain names (`{s}` is empty there)
                out[f"{step['id']}.{entry['name']}"] = json.loads(
                    json.dumps(entry[OPTIONS_FROM_KEY]).replace("{s}", ""))
    for spec in wf["definition"]["inputs"]:
        if OPTIONS_FROM_KEY in spec and "table" not in spec[OPTIONS_FROM_KEY]:
            out[f"input.{spec['name']}"] = spec[OPTIONS_FROM_KEY]
    return out


def test_every_list_of_sr_05_1_binds_its_arguments_to_the_dsms_template():
    wf = _workflow()
    board = _board(wf)
    sources = _sources(wf)
    assert {k.split(".")[-1] for k in sources} == set(WANT)
    for where, source in sources.items():
        assert ARGUMENTS_KEY in source, where
        name = where.split(".")[-1]
        want = {"TenantName": "flc", "TemplateCode": WANT[name]}
        values = dict(board)
        if name in PARENT:  # the parent's code from the card (a synthetic value)
            arg, parent = PARENT[name]
            values[parent] = "P-1"
            want[arg] = "P-1"
        bound, missing = bound_arguments(source, values)  # raises on a fixed value
        assert missing == [], (where, missing)
        assert bound == want, where


def test_sr_05_1_is_bumped_for_the_list_fix():
    assert _workflow()["version"] == "1.11.2"  # 1.10.0: #2924 issue_type_to; 1.5.5: #2580, 1.5.6: #2585, 1.5.7: #2597, 1.7.0: #2610, 1.7.1: #2644, 1.7.2: #2648, 1.8.0: #2651, 1.8.1: #2654, 1.9.0: #2672, 1.9.1: #2672 tóm tắt từng dòng
