"""#2574 — the output contract of dsms-master-data.getDsmsMasterData accepts every DSMS list.

``GET /api/Data/{TenantName}/{TemplateCode}`` is ONE endpoint for every DSMS reference list,
and a list's reference fields take the shape of that list: Region / Area carry an ARRAY of
``{code, name}``, the mapping lists (``MapProvince``, ``MapDistrict``, ``ProvinceInside`` …)
carry ONE ``{code, name}`` (read on DSMS CI 2026-11-30). The contract only knew the array, so
the hub refused the whole answer and the SR-05.1 card showed «Không tải được danh sách: …
is not of type 'array'» (TADS-67850). The rows below have the shapes read on CI; every
value is synthetic except the public administrative names.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.tools.mcp_arg_validate import validate_schema

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tools/mcp_mock/fixtures/dsms-master-data.json"


def _schema() -> dict:
    doc = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return next(t for t in doc["tools"] if t["name"] == "getDsmsMasterData")["output_schema"]


ROWS = {
    "Region": {"code": "00527", "name": "Miền Tây", "status": True,
               "province": [{"code": "13", "name": "Tỉnh Cà Mau"}],
               "regulatedProvince": [{"code": "13", "name": "Tỉnh Cà Mau"}]},
    "Area": {"code": "01216", "name": "Miền Tây Nam Bộ - KV22", "status": True,
             "region": {"code": "00527", "name": "Miền Tây"},
             "provinceInside": [{"code": "10000", "name": "Default"}, {"code": "01560", "name": "Cần Thơ"}]},
    "MapProvince": {"code": "7", "name": "Tỉnh Bắc Ninh", "status": True,
                    "regulatedProvince": {"code": "24", "name": "Tỉnh Bắc Ninh"}},
    "MapDistrict": {"code": "57", "name": "Thị xã Quế Võ", "status": True,
                    "province": {"code": "7", "name": "Tỉnh Bắc Ninh"}},
    "MapRegulatedWard": {"code": "27439", "name": "Phường Bình Hưng Hòa", "status": True,
                         "regulatedProvince": {"code": "23", "name": "Hồ Chí Minh"}},
    "ProvinceInside": {"code": "01560", "name": "Cần Thơ", "status": True,
                       "province": {"code": "13", "name": "Tỉnh Cà Mau"}},
    "LegalEntity": {"code": "090800", "name": "CÔNG TY CỔ PHẦN DƯỢC PHẨM FPT LONG CHÂU", "status": True},
    "NullParent": {"code": "1", "name": "x", "status": True, "province": None},
}


@pytest.mark.parametrize("template", sorted(ROWS))
def test_every_dsms_list_shape_passes_the_contract(template):
    validate_schema({"items": [ROWS[template]]}, _schema(), what="Kết quả trả về")


@pytest.mark.parametrize("bad", ["7", 7, True, [{"code": 7}]])
def test_a_reference_field_that_is_neither_list_nor_object_is_still_refused(bad):
    from services.runtime.tools.mcp_client_hub import McpCallError

    with pytest.raises(McpCallError):
        validate_schema({"items": [{"code": "57", "name": "Q", "province": bad}]}, _schema(),
                        what="Kết quả trả về")
