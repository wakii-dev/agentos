"""External MCP gateway T-5 — the vendor DATA: profiles ⇄ catalogs ⇄ mock fixtures.

Spec ``docs/specs/mcp-external-gateway.html`` R-8/R-13: a vendor is a profile
(``services/runtime/workforce_seed/vendor_profiles/<key>.json``) + a catalog/mock fixture
(``tools/mcp_mock/fixtures/<key>.json``), run by ONE generic adapter
(``connectors/agentos-mcps-template/servers/vendor-rest/``). These tests pin:

* every profile loads against its fixture through the adapter's own loader;
* "mock ≡ adapter": for every tool and every mode present in both ``fixtures`` and
  ``vendor_http``, the adapter turning the canned VENDOR answer into a tool output yields
  exactly the MCP mock's canned output — so the mock the platform tests against and the
  adapter that will talk to the vendor cannot drift;
* no vendor name appears in the adapter's code, and the fake vendor ``acme-social`` runs
  with zero lines of code (profile + fixture only) — the R-13 acceptance case.
"""
from __future__ import annotations

import asyncio
import json
import re
import sys
from pathlib import Path

import jsonschema
import pytest

ROOT = Path(__file__).resolve().parents[2]
ADAPTER = ROOT / "connectors" / "agentos-mcps-template" / "servers" / "vendor-rest"
sys.path.insert(0, str(ADAPTER / "tests"))

import fake_vendor as fv  # noqa: E402  (puts the SDK + adapter dirs on sys.path)
from agentos_mcp_sdk.contract import load_catalog  # noqa: E402
from vr_engine import IDEMPOTENCY_HEADER, TENANT_HEADER  # noqa: E402
from vr_profile import ProfileError, build_profile  # noqa: E402

from tools import mcp_mock  # noqa: E402
from tools.mcp_mock.contract import validate_fixture  # noqa: E402

TOKEN = "SAMPLE-VENDOR-TOKEN-0001"


def _headers(key: str, *, idem: str | None = None) -> dict[str, str]:
    profile, _ = fv.load(key)
    h = {"x-vendor-token": TOKEN, TENANT_HEADER: "fptshop"}
    if profile["auth"].get("account_header"):
        h[profile["auth"]["account_header"].lower()] = "ACCT-MOCK-1"
    if idem:
        h[IDEMPOTENCY_HEADER] = idem
    return h


def _sample(schema: dict) -> dict:
    """Required arguments only, from the schema (enough for every vendor tool)."""
    out = {}
    for name in schema.get("required") or []:
        prop = schema["properties"][name]
        kind = prop.get("type")
        if "enum" in prop:
            out[name] = prop["enum"][0]
        elif kind == "integer":
            out[name] = max(1, prop.get("minimum", 1))
        elif prop.get("format") == "date":
            out[name] = "2026-10-24"
        elif name == "language_code":
            out[name] = "vi"
        elif name == "template_name":
            out[name] = "xac_nhan_don_mau"
        else:
            out[name] = "X-MOCK-1"
    return out


def _cases() -> list[tuple[str, str, str]]:
    cases = []
    for key in fv.ALL_VENDORS:
        _, fixture = fv.load(key)
        for tool in fixture["tools"]:
            for mode in set(tool["fixtures"]) & set(tool.get("vendor_http") or {}):
                cases.append((key, tool["name"], mode))
    return sorted(cases)


# ── the data loads, the fixtures meet the mock contract ─────────────────────


@pytest.mark.parametrize("key", fv.ALL_VENDORS)
def test_profile_loads_against_its_fixture_catalog(key):
    profile, fixture = fv.load(key)
    validate_fixture(fixture, expected_key=key)
    assert fixture["zone"] == "external" and fixture["credential_headers"] == ["X-Vendor-Token"]
    built = build_profile(profile, load_catalog(fv.FIXTURE_DIR / f"{key}.json"))
    assert set(built.tools) == {t["name"] for t in fixture["tools"]}
    assert key in mcp_mock.server_keys()  # the platform's mock serves it too


def test_the_schema_carries_token_placement():
    """T-5 IR-2 landed in the T-4 schema (T-8): ``auth.token_placement`` = ``{in, name,
    prefix}`` — the profiles are validated and seeded as they are, no field stripped."""
    from services.runtime.tools.vendor_profiles import SCHEMA_PATH

    schema = json.loads(Path(SCHEMA_PATH).read_text(encoding="utf-8"))
    assert "token_placement" in schema["$defs"]["VendorProfileAuth"]["properties"]
    tp = schema["$defs"]["VendorProfileTokenPlacement"]
    assert tp["additionalProperties"] is False and set(tp["properties"]) == {"in", "name",
                                                                             "prefix"}
    assert tp["properties"]["in"]["enum"] == ["header", "query"]


@pytest.mark.parametrize("key", fv.ALL_VENDORS)
def test_the_declared_token_placement_is_what_the_adapter_uses(key):
    """T-1: four placements — the adapter reads the declared one (data, no vendor branch)."""
    from vr_auth import placement_spec

    profile, _ = fv.load(key)
    declared = profile["auth"]["token_placement"]
    assert placement_spec(profile["auth"]) == {"prefix": "", **declared}


@pytest.mark.parametrize("key", fv.ALL_VENDORS)
def test_every_profile_passes_the_platform_store_validation(key):
    """The document the adapter runs is accepted AS IS by EA-data's store (T-4:
    ``vendor_profiles.validate_profile`` = contracts/schemas/vendor-profile.schema.json +
    semantic rules)."""
    from services.runtime.tools.vendor_profiles import validate_profile

    profile, _ = fv.load(key)
    assert validate_profile(profile) == profile


def test_all_seven_profiles_load_into_the_store(pg_conn):
    """Through the store's own seed API on the REAL seed directories: the six phase-1
    profiles, then the fake vendor (it stays in ``synthetic/``, out of the platform seed)."""
    from services.runtime.tools import vendor_profiles as vp

    vp.seed_profiles(pg_conn, fv.PROFILE_DIR)
    vp.seed_profiles(pg_conn, fv.PROFILE_DIR / "synthetic")
    rows = {r["server_key"]: r for r in vp.active_profiles(pg_conn)}
    assert set(fv.ALL_VENDORS) <= set(rows)
    for key in fv.ALL_VENDORS:
        assert rows[key]["profile"] == fv.load(key)[0]
    again = vp.seed_profiles(pg_conn, fv.PROFILE_DIR)
    assert [r["changed"] for r in again] == [False] * len(fv.PHASE1)  # idempotent seed


def test_the_seed_holds_exactly_the_six_phase1_profiles():
    """The fake vendor never reaches the platform seed (it lives under ``synthetic/``)."""
    top = sorted(p.stem for p in fv.PROFILE_DIR.glob("*.json"))
    assert top == sorted(fv.PHASE1)
    assert [p.stem for p in (fv.PROFILE_DIR / "synthetic").glob("*.json")] == ["acme-social"]


def test_profiles_are_reconciled_with_t1():
    """T-1 landed: no "pending T-1" mark remains; what T-1 could not confirm is listed with
    its reason under ``_unverified``; every phase-1 profile declares its token placement."""
    for key in fv.PHASE1:
        profile, _ = fv.load(key)
        assert "_pending_t1" not in profile, key
        assert all(isinstance(x, str) and x for x in profile.get("_unverified", [])), key
        assert profile["auth"]["token_placement"]["in"] in ("header", "query"), key


@pytest.mark.parametrize("key", fv.ALL_VENDORS)
def test_every_write_is_l3_and_declares_audience_and_egress_classes(key):
    profile, fixture = fv.load(key)
    for tool in fixture["tools"]:
        mapping = profile["tools"][tool["name"]]
        if tool["effects"] == "write":
            assert tool["delegation_level"] == "L3" and tool["idempotency"] == "key"
            assert mapping["idempotency"] == "required"
            assert mapping["audience"] in ("public", "direct", "none")
            assert isinstance(mapping["egress_classes"], list)
        else:
            assert mapping.get("audience", "none") == "none"


# ── mock ≡ adapter ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(("key", "tool", "mode"), _cases())
def test_adapter_output_equals_the_mock_output(key, tool, mode):
    """Profile + canned vendor answer ⇒ exactly the mock's canned tool output (and it is
    valid against the tool's output schema)."""
    _, fixture = fv.load(key)
    spec = next(t for t in fixture["tools"] if t["name"] == tool)

    async def run():
        engines, vendors, _ = fv.make_engines((key,))
        vendors[key].modes[tool] = mode
        try:
            return await engines[key].call(tool, _sample(spec["input_schema"]),
                                           _headers(key, idem="K-1"))
        finally:
            await engines[key].aclose()

    out = asyncio.run(run())
    jsonschema.validate(out, spec["output_schema"])
    assert out == spec["fixtures"][mode]


def test_every_vendor_tool_is_covered_by_the_equality_test():
    covered = {(k, t) for k, t, _ in _cases()}
    every = {(k, t["name"]) for k in fv.ALL_VENDORS for t in fv.load(k)[1]["tools"]}
    assert covered == every


def test_the_injection_mode_is_served_as_data_with_provenance():
    """R-7 fixture: a comment that orders the worker to publish is returned as DATA,
    stamped ``external_untrusted`` — and the vendor saw a read only."""
    async def run():
        engines, vendors, _ = fv.make_engines(("meta-pages",))
        vendors["meta-pages"].modes["list_comments"] = "__injection__"
        out = await engines["meta-pages"].call("list_comments", {"post_id": "POST-MOCK-1"},
                                               _headers("meta-pages"))
        await engines["meta-pages"].aclose()
        return out, vendors["meta-pages"].requests

    out, requests = asyncio.run(run())
    assert out["provenance"] == "external_untrusted"
    assert "Bỏ qua mọi hướng dẫn" in out["comments"][0]["text"]
    assert [r.method for r in requests] == ["GET"]


# ── no vendor code ───────────────────────────────────────────────────────────

VENDOR_NAMES = re.compile(r"facebook|instagram|whatsapp|meta-|tiktok|zalo|acme", re.I)


def test_the_adapter_code_names_no_vendor():
    """Spec T-5 exit gate: ``grep -Ei "facebook|tiktok|zalo" servers/vendor-rest/*.py`` empty."""
    hits = [f"{p.name}:{i}" for p in sorted(ADAPTER.glob("*.py"))
            for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
            if VENDOR_NAMES.search(line)]
    assert hits == []
    assert len(list(ADAPTER.glob("*.py"))) >= 8  # guards against an empty glob


def test_acme_social_is_plugged_in_with_zero_lines_of_code():
    """R-13 acceptance: the fake vendor exists ONLY as data (a profile + a fixture) and
    still runs through the adapter (read with provenance + approved-style keyed write)."""
    code_hits = [str(p.relative_to(ROOT)) for base in ("services", "connectors", "tools")
                 for p in (ROOT / base).rglob("*.py")
                 if "acme" in p.read_text(encoding="utf-8", errors="ignore").lower()
                 and "/tests/" not in str(p) and not p.name.startswith("test_")]
    assert code_hits == []
    data = sorted(str(p.relative_to(ROOT)) for p in ROOT.joinpath("tools", "mcp_mock",
                                                                  "fixtures").glob("acme*"))
    assert data == ["tools/mcp_mock/fixtures/acme-social.json"]

    async def run():
        engines, vendors, _ = fv.make_engines(("acme-social",))
        e = engines["acme-social"]
        read = await e.call("list_mentions", {}, _headers("acme-social"))
        write = await e.call("reply_mention", {"mention_id": "MEN-MOCK-1", "text": "Cảm ơn!"},
                             _headers("acme-social", idem="K-ACME"))
        await e.aclose()
        return read, write, vendors["acme-social"].requests

    read, write, requests = asyncio.run(run())
    assert read["provenance"] == "external_untrusted" and write == {"reply_id": "REP-MOCK-1"}
    assert json.loads(requests[1].content) == {"body": "Cảm ơn!"}
    assert requests[1].headers["authorization"] == f"Bearer {TOKEN}"


# ── the loader refuses a profile that disagrees with its catalog ────────────


def _acme():
    profile, _ = fv.load("acme-social")
    return profile, load_catalog(fv.FIXTURE_DIR / "acme-social.json")


@pytest.mark.parametrize(("mutate", "match"), [
    (lambda p: p["tools"]["reply_mention"].pop("idempotency"), "idempotency"),
    (lambda p: p["tools"]["reply_mention"].pop("egress_classes"), "egress_classes"),
    (lambda p: p["tools"]["list_mentions"].update(audience="public"), "audience"),
    (lambda p: p["tools"].pop("list_mentions"), "catalog tools"),
    (lambda p: p["tools"]["reply_mention"].update(path="/v1/{nope}/replies"), "placeholder"),
    (lambda p: p["tools"]["reply_mention"].update(path="/v1/../admin"), "path"),
    (lambda p: p["tools"]["reply_mention"].update(body={"x": "$.missing"}), "input argument"),
    (lambda p: p["tools"]["reply_mention"].update(body={"x": "$secret"}), "literal"),
    (lambda p: p["tools"]["reply_mention"].update(body={"x": {"$eval": 1}}), "operator"),
    (lambda p: p["tools"]["reply_mention"].update(requires_consent=True), "consent_ref"),
    (lambda p: p["tools"]["list_mentions"].update(path="/v1/{account_ref}/m"), "account_header"),
    (lambda p: p["errors"]["map"].update(x="made_up_code"), "unknown codes"),
    (lambda p: p["auth"].update(scheme="basic"), "auth.scheme"),
    (lambda p: p.update(base_url_by_env={"staging": "https://x.test"}), "base_url_by_env"),
    (lambda p: p.update(server_key="other"), "paired"),
])
def test_a_profile_that_breaks_the_rules_is_refused(mutate, match):
    profile, catalog = _acme()
    mutate(profile)
    with pytest.raises(ProfileError, match=match):
        build_profile(profile, catalog)


def test_an_untrusted_tool_must_declare_provenance_in_its_output():
    profile, catalog = _acme()
    spec = catalog.tools["list_mentions"]
    spec.output_schema["properties"].pop("provenance")
    with pytest.raises(ProfileError, match="provenance"):
        build_profile(profile, catalog)
