"""Spec ams-inc-02-3-aegis AD-9 / R-1 / R-2 / R-3 — the FPTShop product page and CMS image reads
served by aegis (``ict-product-read``, ``ict-product-search``).

Pinned (red when the property is broken):
  * ``library-ict-product``: one definition = one tool = one job, ``mcp_<server>_<tool>`` in snake
    case, ``library_key`` ``mcp:<server>.<tool>``, read L0, credential required (the runner's own
    token), the input mapped to the aegis argument, every declared output a field of the contract;
    each passes the contract trial on the mock;
  * the fixtures are the aegis ``response.select`` of the spec §Design field table, every field
    optional (GJSON multipath omits a missing one) and nullable, and none of the fields aegis cuts
    (description HTML, price, stock, SEO, categories) exists;
  * the synthetic records the INC-02.3 golden is built on, and the not-found answers (``{}`` /
    ``items: []``);
  * the real answers of 2026-11-17 are the defaults, with the placeholder UPC code (a 12-digit code
    trips the fixture PII scan).
"""
from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest

from services.runtime.skills.contract_trial import trial
from services.runtime.workforce_seed import load_pack

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tools" / "mcp_mock" / "fixtures"
PACK_ID = "library-ict-product"
SLUG_OK = "may-tinh-xach-tay/macbook-pro-14-2023-m3-pro-11-cpu-14-gpu-36gb-512gb"
#: skill -> (server, tool, input, argument)
SKILLS = {
    "mcp_ict_product_search_get_products_by_skus": ("ict-product-search", "getProductsBySkus", "sku", "sku"),
    "mcp_ict_product_read_get_product_variant": ("ict-product-read", "getProductVariant", "slug", "slug"),
    "mcp_ict_product_read_get_product_images": ("ict-product-read", "getProductImages", "slug", "slug"),
    "mcp_ict_product_read_get_product_description": ("ict-product-read", "getProductDescription", "slug", "slug"),
    "mcp_ict_product_read_get_product_promotions": ("ict-product-read", "getProductPromotions", "code", "code"),
    "mcp_ict_product_read_get_product_attributes": ("ict-product-read", "getProductAttributes", "slug", "slug"),
}
#: Fields the aegis select must never carry: they are cut at the boundary (AD-4 / R-4).
CUT_FIELDS = ("description", "highlightfeatures", "seo", "categories", "price", "inventory",
              "colorcode", "panorama", "unbox", "video", "arModels".lower())


@pytest.fixture(scope="module")
def mock():
    import tools.mcp_mock as pkg

    return pkg


def _tool(server: str, name: str) -> dict:
    doc = json.loads((FIXTURES / f"{server}.json").read_text(encoding="utf-8"))
    (tool,) = [t for t in doc["tools"] if t["name"] == name]
    return tool


def _entries() -> dict[str, dict]:
    return {e["skill_id"]: e for e in load_pack(PACK_ID)["skills"]}


def test_the_pack_ships_exactly_the_four_reads_shared_like_every_library():
    pack = load_pack(PACK_ID)
    assert pack["pack_version"] == "1.2.0"  # #2389: + getProductAttributes
    assert pack["deployment"] == {"kind": "ho_shared", "tenants": ["fptshop", "long_chau"]}
    assert [e["skill_id"] for e in pack["skills"]] == list(SKILLS)
    assert all(e["version"] == "1.0.0" for e in pack["skills"])


@pytest.mark.parametrize("skill_id", list(SKILLS))
def test_the_definition_is_one_aegis_read_with_the_platform_labels(skill_id):
    server, tool_name, inp, arg = SKILLS[skill_id]
    e, t = _entries()[skill_id], _tool(server, tool_name)
    assert (e["mcp_server"], e["tools"]) == (server, [tool_name])
    assert (e["status"], e["credential"], e["delegation_level"]) == ("published", "required", "L0")
    assert (t["effects"], t["delegation_level"], t["idempotency"]) == ("read", "L0", "none")
    spec = e["spec"]
    assert spec["skill_id"] == skill_id and spec["skill_type"] == "fetch"
    assert spec["provenance"]["library_key"] == f"mcp:{server}.{tool_name}"
    assert [(i["name"], i["required"]) for i in spec["inputs"]] == [(inp, True)]
    assert [p["name"] for p in e["parameters"]] == [inp]
    (op,) = spec["operations"]
    assert (op["kind"], op["params"]["source"], op["params"]["server"], op["params"]["tool"],
            op["params"]["idempotency"]) == ("fetch", "mcp", server, tool_name, "none")
    assert op["params"]["arguments"] == {arg: "${" + inp + "}"}
    assert t["input_schema"]["required"] == [arg]
    assert t["input_schema"]["additionalProperties"] is False
    props = t["output_schema"]["properties"]
    assert [o["name"] for o in spec["outputs"]] == list(props)
    assert [(o["name"], o["type"]) for o in spec["outputs"]] == [
        (k, next(x for x in p["type"] if x != "null")) for k, p in props.items()]


@pytest.mark.parametrize("skill_id", list(SKILLS))
def test_definition_contract_on_the_mock(mock, skill_id):
    assert trial(mock, _entries()[skill_id])


def _names(schema: dict):
    for key, prop in (schema.get("properties") or {}).items():
        yield key
        yield from _names(prop)
    if isinstance(schema.get("items"), dict):
        yield from _names(schema["items"])


@pytest.mark.parametrize("skill_id", list(SKILLS))
def test_every_field_is_optional_and_nullable_and_nothing_cut_at_aegis_exists(skill_id):
    server, tool_name, *_ = SKILLS[skill_id]
    schema = _tool(server, tool_name)["output_schema"]
    assert schema["required"] == [] and schema["additionalProperties"] is False
    assert all("null" in p["type"] for p in schema["properties"].values())
    if skill_id != "mcp_ict_product_read_get_product_promotions":
        bad = [n for n in _names(schema) if n.casefold() in CUT_FIELDS]
        assert bad == []


def _answer(mock, server: str, tool: str, **args) -> dict:
    out = mock.resolve_output(server, tool, args)
    jsonschema.validate(out, _tool(server, tool)["output_schema"])
    return out


def test_the_real_answers_of_2026_11_17_are_the_defaults(mock):
    variant = _answer(mock, "ict-product-read", "getProductVariant", slug=SLUG_OK)
    assert variant["slug"] == SLUG_OK and variant["skus"][0]["code"] == "00905860"
    assert variant["skus"][0]["slug"] == f"{SLUG_OK}?sku=00905860"
    images = _answer(mock, "ict-product-read", "getProductImages", slug=SLUG_OK)
    (attr,) = images["variant"]["variantAttributes"]
    assert attr["value"] == "Đen" and len(attr["slideImages"]) == 2 and images["isMultiVariant"] is False
    # both CMS arrays are EMPTY on the real product: they are read for presence only (AD-7)
    cms = _answer(mock, "ict-product-read", "getProductDescription", slug=SLUG_OK)
    assert (cms["isPublished"], cms["slideImages"], cms["galleryImages"]) == (True, [], [])
    found = _answer(mock, "ict-product-search", "getProductsBySkus", sku="00905860")
    assert found["items"][0]["slug"] == SLUG_OK


def test_the_synthetic_records_the_golden_leans_on(mock):
    no_image = "may-tinh-xach-tay/mock-khong-co-anh"
    no_cms = "may-tinh-xach-tay/mock-chua-co-cms"
    multi = "may-tinh-xach-tay/mock-nhieu-bien-the"
    gone = "may-tinh-xach-tay/khong-ton-tai-mock"
    # no image at all on the web: neither a primary image nor a variant
    img = _answer(mock, "ict-product-read", "getProductImages", slug=no_image)
    assert img == {"isMultiVariant": False}
    # the catalog has it, the CMS does not: id null, not published (read from the BFF code)
    cms = _answer(mock, "ict-product-read", "getProductDescription", slug=no_cms)
    assert (cms["id"], cms["isPublished"]) == (None, False)
    # images only under variants[] when isMultiVariant
    img = _answer(mock, "ict-product-read", "getProductImages", slug=multi)
    assert img["isMultiVariant"] is True and "primaryImage" not in img and "variant" not in img
    assert img["variants"][0]["variantAttributes"][0]["slideImages"]
    # no such product, measured on CI 17/11/2026: images and description answer 200 with data null (the select
    # gives {}), the variant read answers 404 BFF_APP_ERROR:00404 = a TOOL ERROR; items [] for a SKU
    for tool in ("getProductImages", "getProductDescription"):
        assert _answer(mock, "ict-product-read", tool, slug=gone) == {}
    from tools.mcp_mock.contract import tool_error_text

    for slug in (gone, "may-tinh-xach-tay"):  # an unknown slug and a bare category slug
        err = mock.resolve_output("ict-product-read", "getProductVariant", {"slug": slug})
        assert "404" in (tool_error_text(err) or ""), err
    assert _answer(mock, "ict-product-search", "getProductsBySkus", sku="99999999") == {"items": []}
    for sku, slug in (("99000002", no_image), ("99000003", no_cms), ("99000004", multi)):
        assert _answer(mock, "ict-product-search", "getProductsBySkus", sku=sku)["items"][0]["slug"] == slug


def test_a_slug_search_by_a_misspelt_argument_fails_on_the_mock(mock):
    with pytest.raises(jsonschema.ValidationError):
        mock.validate_arguments("ict-product-read", "getProductVariant", {"sku": "00905860"})
    with pytest.raises(jsonschema.ValidationError):
        mock.validate_arguments("ict-product-search", "getProductsBySkus", {"skus": ["00905860"]})


def test_only_the_variant_read_is_soft_the_others_fail_loud():
    """The variant read answers 404 for an unknown slug, so it degrades to ``tool_error`` instead of failing
    the run (tools/mcp_soft_read): the conclusion product_unresolved is reached and handed to AMS. The
    other reads keep failing loud (an auth or network error there must not read as "no product")."""
    soft = {}
    for skill_id, entry in _entries().items():
        (op,) = entry["spec"]["operations"]
        soft[skill_id] = op["params"].get("on_tool_error")
    assert soft == {
        "mcp_ict_product_search_get_products_by_skus": None,
        "mcp_ict_product_read_get_product_variant": "degrade",
        "mcp_ict_product_read_get_product_images": None,
        "mcp_ict_product_read_get_product_description": None,
        "mcp_ict_product_read_get_product_promotions": None,
        "mcp_ict_product_read_get_product_attributes": None,  # #2389: hard read ⇒ 401 = awaiting_login
    }
