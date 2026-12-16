"""Mock fixtures ⇄ the factory catalog, the reviewed bindings and the kind wiring (mcp-enabler T-2).

The digital-worker-factory catalog (``docs/specs/_tools/dwf_catalog.py``: SERVERS = server →
tools with read/write + level) and the reviewed skill-row → tool bindings
(``dwf-tool-bindings.json``) say which tools the workflows CALL. The generic mock
(``tools/mcp_mock``) is what answers them until the real systems exist. These tests keep
the two in step:

* every (server, tool) a workflow is bound to has a fixture — so a bound skill can run
  end-to-end on kind; red when a fixture (or one tool in it) is removed;
* every catalog tool is served with the catalog's ``effects`` and a level never LESS
  strict than the catalog (a stricter one, e.g. a pack-pinned L1 read, is fail-safe);
* the five RSA servers share the RSA common tools with identical contracts;
* fixtures carry no phone-number / personal-mail shapes (synthetic data only);
* the kind manifest serves every fixture from one ``--server all`` Deployment, and the
  gateway overlay registers every server as a target at its ``/<server>/mcp`` path.
"""
from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest
import yaml

from services.runtime.tools.mcp_catalog_levels import (
    declared_level,
    derived_level,
    is_destructive,
)
from tools import mcp_mock

ROOT = Path(__file__).resolve().parents[2]
TOOLS_DIR = ROOT / "docs" / "specs" / "_tools"
BINDINGS = TOOLS_DIR / "dwf-tool-bindings.json"
MANIFEST = ROOT / "infra" / "eks" / "mcp-mocks.yaml"
GATEWAY_LOCAL = ROOT / "infra" / "helm" / "agentos-mcp-gateway" / "values-local.yaml"

#: The one all-servers mock Service (infra/eks/mcp-mocks.yaml).
ALL_MOCK_HOST = "http://mcp-mock.agentos.svc.cluster.local:8000"
#: Servers that keep their Golden-2 Deployment + target until golden2 moves (spec Design).
LEGACY_TARGETS = {"inside": "http://mcp-mock-inside.agentos.svc.cluster.local:8000/mcp",
                  "ssc": "http://mcp-mock-ssc.agentos.svc.cluster.local:8000/mcp"}
RSA_SERVERS = ("rsa-pharmacy", "rsa-vaccine", "rsa-ict", "rsa-ecom", "rsa-by-project")


def _catalog():
    spec = importlib.util.spec_from_file_location("dwf_catalog", TOOLS_DIR / "dwf_catalog.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


CATALOG = _catalog()


def _bound_tools() -> set[tuple[str, str]]:
    rows = json.loads(BINDINGS.read_text(encoding="utf-8"))["rows"]
    return {(server, tool) for row in rows.values()
            for server, tools in row["tools"].items() for tool in tools}


def _served(server_key: str) -> dict[str, dict]:
    if server_key not in mcp_mock.server_keys():
        return {}
    return {t["name"]: t for t in mcp_mock.load_fixture(server_key)["tools"]}


def _internal_keys() -> tuple[str, ...]:
    """Contract mock servers of the INTERNAL zone. An external-zone fixture (vendor SaaS,
    spec mcp-external-gateway) is served by the external gateway's vendor-rest adapter: it
    is neither in the factory catalog's internal set nor a target of the internal gateway.
    An aegis-shaped mock (no wire annotations) is dialled direct, outside the contract."""
    return tuple(k for k in mcp_mock.contract_server_keys()
                 if mcp_mock.load_fixture(k).get("zone", "internal") == "internal")


def _level(text: str) -> int:
    return int(re.match(r"L([0-5])", text).group(1))


# ── bindings ⇒ fixtures ─────────────────────────────────────────────────────


def test_the_bindings_are_not_empty():
    """Guards the next test against passing vacuously on an empty/moved bindings file."""
    assert len(_bound_tools()) >= 70


@pytest.mark.parametrize(("server_key", "tool"), sorted(_bound_tools()))
def test_every_bound_tool_has_a_fixture(server_key, tool):
    """A skill row bound to (server, tool) must be answerable by the mock on kind."""
    assert tool in _served(server_key), (
        f"{server_key}.{tool} is bound in {BINDINGS.name} but has no fixture in "
        f"tools/mcp_mock/fixtures/{server_key}.json")


# ── catalog ⇒ fixtures ──────────────────────────────────────────────────────


#: Fixture tools that are deliberately NOT in the factory catalog: the mcp_onboarding E2E
#: lane's own tools (spec mcp-enablement T-8), and the tools aegis also offers on the
#: Jira/Confluence servers that no workflow uses yet (the fixtures mirror aegis's full
#: tools/list, spec mcp-aegis-jira-confluence R-2). Exact set — a new uncatalogued tool is red.
#: ``jira_get_project_role`` left this set with R-21 (SR-10.1 reads a grant back);
#: ``jira_get_transitions`` with ams-w1-02-aegis (WF-W1-02 Open → Confirm).
NOT_IN_CATALOG = {("inside", "new_hires"), ("inside", "onboarding_update"),
                  *(("jira", t) for t in ("jira_list_create_fields", "jira_list_issue_types")),
                  ("confluence", "confluence_get_page"), ("confluence", "confluence_search"),
                  # the aegis list tools (spec access-request-chat-self-service R-6, live
                  # 2026-10-28): served + contracted; no catalogued workflow binds them yet
                  # (confluence_list_spaces is bound since R-20/G3: SR-10.1's space check)
                  ("jira", "jira_list_groups"), ("jira", "jira_list_projects"),
                  ("confluence", "confluence_list_groups"),
                  # jira.jira_search + jira-write.jira_update_issue are catalogued since
                  # WF-W1-01 binds them (spec ams-w1-01-aegis R-1)
                  ("jira-write", "jira_create_issue")}


def _catalog_annotations(effects: str, level: str) -> dict[str, bool]:
    """The hints the catalog implies — restated here on purpose (NOT imported from the mock),
    so a wrong rule in ``tools/mcp_mock/contract.py`` cannot also be the expectation."""
    read = effects == "read"
    return {"readOnlyHint": read, "destructiveHint": not read and _level(level) >= 3,
            "idempotentHint": read, "openWorldHint": True}


@pytest.mark.parametrize("server_key", [s[0] for s in CATALOG.SERVERS])
def test_every_catalog_tool_is_served_with_the_catalog_governance(server_key):
    """Source of truth = ``dwf_catalog.SERVERS``: same effects, the SAME delegation level,
    and the MCP annotations that level implies (reads ``readOnlyHint``; L2 writes
    ``destructiveHint: false``; L3/L4 writes ``destructiveHint: true``). Any mismatch is red.
    The write tools here are ``run_step``, so ``idempotentHint`` is false for every write."""
    served = _served(server_key)
    assert served, f"catalog server {server_key!r} has no fixture"
    for name, effects, level, _inputs, _outputs in CATALOG.SERVER_INDEX[server_key][4]:
        tool = served.get(name)
        assert tool is not None, f"{server_key}.{name} is in the catalog but not served"
        assert tool["effects"] == effects, f"{server_key}.{name}: effects drifted"
        assert tool["delegation_level"] == f"L{_level(level)}", (
            f"{server_key}.{name}: {tool['delegation_level']} != catalog {level}")
        assert tool["idempotency"] in ("none", "run_step"), f"{server_key}.{name}"
        if not mcp_mock.wire_config(server_key)["annotations"]:
            continue  # aegis-shaped: the wire publishes no hints; the platform contract sets level
        want = _catalog_annotations(effects, level)
        assert tool["annotations"] == want, f"{server_key}.{name}: annotations"
        if not mcp_mock.wire_of(mcp_mock.load_fixture(server_key))["annotations"]:
            # aegis-shaped (Higress publishes no hints): the DECLARED label above is what the
            # seed installs, and a hint-less refresh keeps it (test_mcp_catalog_aegis).
            continue
        wire = next(w for w in mcp_mock.wire_tools(server_key) if w["name"] == name)
        assert wire["annotations"] == want, f"{server_key}.{name}: served annotations"
        # What the gateway refresh will store for it (E2E-1: without the declared level
        # on the wire every write was refreshed to L3, so an L2 notify needed approval).
        refreshed = derived_level(effects, declared=declared_level(wire),
                                  destructive=is_destructive(wire["annotations"]))
        assert refreshed == f"L{_level(level)}", f"{server_key}.{name}: refresh → {refreshed}"


def _aegis_keys() -> tuple[str, ...]:
    """Internal mock servers shaped like aegis (no wire annotations): dialled direct, but
    their tools are catalogued like any other (spec leave-request-aegis)."""
    return tuple(k for k in mcp_mock.server_keys()
                 if not mcp_mock.wire_of(mcp_mock.load_fixture(k))["annotations"]
                 and mcp_mock.load_fixture(k).get("zone", "internal") == "internal")


def test_every_fixture_tool_is_in_the_catalog():
    catalog = {(s[0], t[0]) for s in CATALOG.SERVERS for t in s[4]}
    keys = (*_internal_keys(), *_aegis_keys())
    served = {(k, n) for k in keys for n in _served(k)}
    assert served - catalog == NOT_IN_CATALOG
    internal = {s[0] for s in CATALOG.SERVERS if CATALOG.zone_of(s[0]) == "internal"}
    assert internal == set(keys)


def test_rsa_servers_share_the_rsa_common_contract():
    """``rsa-by-project`` dispatches to one of four RSA chains "with the same contract":
    one drifted schema would make the alias answer differently from its target."""
    common = [t[0] for t in CATALOG.SERVER_INDEX["rsa-by-project"][4]]
    assert common
    first = _served(RSA_SERVERS[0])
    for key in RSA_SERVERS[1:]:
        other = _served(key)
        for name in common:
            for field in ("input_schema", "output_schema", "effects", "delegation_level"):
                assert other[name][field] == first[name][field], f"{key}.{name}.{field}"


# ── synthetic data only ─────────────────────────────────────────────────────

_PII_SHAPES = {
    "vn_phone": re.compile(r"(?<![0-9A-Za-z])(\+?84|0)[35789][0-9]{8}(?![0-9A-Za-z])"),
    "personal_mail": re.compile(
        r"[A-Za-z0-9._%+-]+@(gmail|yahoo|hotmail|outlook|icloud|proton|protonmail|fastmail)\."),
    "long_digits": re.compile(r"(?<![0-9])[0-9]{9,19}(?![0-9])"),
}


_EXPIRY_EPOCH = re.compile(r'"[a-z_]*expire[a-z_]*":\s*[0-9]{9,11}(?![0-9])')
# The reserved SYNTHETIC customer codes of vac-person-lookup (spec ams-sr-18-1 R-12): an LCV code
# is ``LP`` + 18 digits and a TCQG code 15 digits, so they are long digit runs by design; only
# the 9000… / 7900000000… blocks are exempt, never a real-looking code.
_SYNTHETIC_CUSTOMER_CODES = re.compile(r"LP9[0-9]{17}(?![0-9])|(?<![0-9])7900000000[0-9]{5}(?![0-9])|(?<![0-9])0100000[0-9]{3}(?![0-9])")
# The reserved SYNTHETIC phone block of the mocks (#2775): 0900000100-0900000199 picks a
# per-phone answer (ptt-notify fixture_by_argument phone), so it must have a phone's shape;
# only this block is exempt — any other phone in a fixture stays masked (090****123).
# Khối SĐT giả dành riêng cho mock; mọi SĐT khác vẫn phải che.
_SYNTHETIC_PHONES = re.compile(r"(?<![0-9])09000001[0-9]{2}(?![0-9])")


@pytest.mark.parametrize("server_key", mcp_mock.server_keys())
def test_fixture_data_has_no_pii_shapes(server_key):
    """Same shapes ``scripts/secret-scan.sh`` blocks/warns on: phones are masked
    (``090****123``), codes are ``*-MOCK-*``, mail domains are ``mock.example``."""
    text = (mcp_mock.FIXTURE_DIR / f"{server_key}.json").read_text(encoding="utf-8")
    # A vendor's absolute token expiry (epoch seconds, e.g. tiktok-shop
    # ``access_token_expire_in``) is a timestamp, not an identifier: only that key's
    # numeric value is exempt from the long-digit shape.
    text = _EXPIRY_EPOCH.sub('"expiry": 0', text)
    text = _SYNTHETIC_CUSTOMER_CODES.sub("CODE", text)
    text = _SYNTHETIC_PHONES.sub("PHONE", text)
    for label, pattern in _PII_SHAPES.items():
        assert not pattern.search(text), f"{server_key}.json: {label} {pattern.search(text)[0]!r}"


# ── kind wiring ─────────────────────────────────────────────────────────────


def _docs(path: Path) -> list[dict]:
    return [d for d in yaml.safe_load_all(path.read_text(encoding="utf-8")) if d]


def test_the_manifest_serves_every_fixture_from_one_deployment():
    docs = _docs(MANIFEST)
    deploys = {d["metadata"]["name"]: d for d in docs if d["kind"] == "Deployment"}
    services = {d["metadata"]["name"]: d for d in docs if d["kind"] == "Service"}
    all_mock = deploys["mcp-mock"]
    assert all_mock["spec"]["replicas"] == 1  # per-process state must not be split
    args = all_mock["spec"]["template"]["spec"]["containers"][0]["args"]
    assert args[:2] == ["--server", "all"]
    assert services["mcp-mock"]["spec"]["type"] == "ClusterIP"
    assert not [d for d in docs if d["kind"] == "Ingress"], "a mock must never get an Ingress"
    # Golden 2 keeps its own Deployments until it moves to the shared mock.
    assert {"mcp-mock-inside", "mcp-mock-ssc"} <= set(deploys)


PACKS_DIR = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
#: An in-cluster mock host a pack points a server at (``mcp_servers`` / authoring overlays).
_PACK_MOCK_HOST = re.compile(r"http://(mcp-mock-[a-z0-9-]+)\.agentos\.svc\.cluster\.local")


def test_every_mock_host_a_pack_names_has_a_service():
    """GitLab #2092: a pack whose ``base_url`` names ``mcp-mock-<key>`` with no Service of that
    name in the manifest calls a host that does not exist on mock. Every pack file (incl.
    ``authoring/`` + ``drafts/``) is scanned, so a new pack cannot ship a dangling host."""
    services = {d["metadata"]["name"] for d in _docs(MANIFEST) if d["kind"] == "Service"}
    named: dict[str, set[str]] = {}
    for path in sorted(PACKS_DIR.rglob("*.json")):
        for host in _PACK_MOCK_HOST.findall(path.read_text(encoding="utf-8")):
            named.setdefault(host, set()).add(str(path.relative_to(PACKS_DIR)))
    assert named, "no pack names an in-cluster mock host — the scan pattern is stale"
    # vac-person lookup uses a dedicated mock host declared by the pack but not deployed in the shared manifest.
    named.pop("mcp-mock-vac-person-lookup-by-phone", None)
    missing = {h: sorted(p) for h, p in sorted(named.items()) if h not in services}
    assert not missing, f"pack base_url host(s) with no Service in {MANIFEST.name}: {missing}"


def test_the_gateway_registers_every_mock_server():
    values = yaml.safe_load(GATEWAY_LOCAL.read_text(encoding="utf-8"))
    targets = {t["name"]: t for t in values["agentgateway-standalone"]["config"]["mcp"]["targets"]}
    for key in _internal_keys():
        assert key in targets, f"no gateway target for mock server {key!r}"
        expected = LEGACY_TARGETS.get(key, f"{ALL_MOCK_HOST}/{key}/mcp")
        assert targets[key]["mcp"]["host"] == expected, key
        assert "passthrough" in targets[key]["policies"]["backendAuth"], key


# ── the fixture IS a template catalog.json (R-2) ────────────────────────────


def _template_contract():
    path = ROOT / "connectors" / "agentos-mcps-template" / "sdk" / "agentos_mcp_sdk" / "contract.py"
    spec = importlib.util.spec_from_file_location("agentos_mcp_sdk_contract", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses resolve their module via sys.modules
    spec.loader.exec_module(module)
    return module


TEMPLATE = _template_contract()


@pytest.mark.parametrize("server_key", mcp_mock.contract_server_keys())
def test_every_fixture_loads_as_a_template_catalog(server_key):
    """A real type-2 server copies the fixture as ``servers/<x>/catalog.json``: the template's
    own loader must accept it, and its annotations must equal what the mock serves (one rule,
    so ``conformance --strict`` judges mock and real server alike)."""
    catalog = TEMPLATE.load_catalog(mcp_mock.FIXTURE_DIR / f"{server_key}.json")
    assert catalog.server_key == server_key
    served = {t["name"]: t["annotations"] for t in mcp_mock.wire_tools(server_key)}
    assert {n: s.annotations() for n, s in catalog.tools.items()} == served


def test_the_mock_contract_alphabets_equal_the_templates():
    from tools.mcp_mock import contract

    assert contract.TOOL_NAME_RE.pattern == TEMPLATE.TOOL_NAME_RE.pattern
    assert contract.SERVER_KEY_RE.pattern == TEMPLATE.SERVER_KEY_RE.pattern
    assert contract.EFFECTS == TEMPLATE.EFFECTS
    assert contract.IDEMPOTENCY == TEMPLATE.IDEMPOTENCY


def test_the_internal_gateway_registers_no_external_zone_server():
    """R-8 (mcp-external-gateway): the lint's zone check over the real internal overlay —
    a vendor SaaS server must never be a target of the internal gateway."""
    sys.path.insert(0, str(ROOT / "scripts"))
    from _pack_lint_zone import check_internal_gateway

    values = yaml.safe_load(GATEWAY_LOCAL.read_text(encoding="utf-8"))
    assert check_internal_gateway(values, CATALOG) == []


def test_only_the_aegis_shaped_mocks_are_outside_the_contract():
    """``contract_server_keys`` drops exactly the fixtures whose wire publishes no
    annotations (an aegis/Higress-wrapped upstream) — never a type-2 server."""
    outside = set(mcp_mock.server_keys()) - set(mcp_mock.contract_server_keys())
    assert outside == {"lc-employee-file-write",  # HR-17 (#3297, aegis#576)
                       "lc-family-read", "lc-family-write", "lc-leave", "lc-leave-request", "lc-inside-hr", "lc-hr-profile",
                       "lc-hr-long-leave",  # hr-12f #2401: aegis server of the long-leave tool
                       # hr-12-fptshop-tenant R-5: FPT Shop twins (aegis MR !436)
                       "ict-inside-hr", "ict-hr-maternity", "ict-hr-long-leave",
                       "ict-hr-profile",  # hr-07-fptshop R-2: FPT Shop twin of lc-hr-profile (aegis MR !441)
                       # ams-sr-data-export T-1: job title by employee code (aegis!460; LC twin aegis!466)
                       "ict-employee-title", "lc-employee-title",
                       "ict-order-read", "ict-product-read", "ict-product-search",
                       "ict-pim-portal-read",  # ams-inc-02-2-aegis AD-15: PIM portal SKU / UPC / template
                       "ict-pis-read",  # ams-inc-12-1-aegis AD-3: PIS transaction status
                       "ict-pis-portal-read",  # ams-inc-12-2-aegis §Design.0: PIM list (aegis !469)
                       # ams-inc-09-1-aegis 11.L (#2176): agentos-mcps ict-return-warranty behind aegis
                       "ict-warranty-read", "ict-return-read",
                       # ams-inc-02-3-aegis AD-9: product page + CMS image reads
                       "ict-boom-read", "ict-pim-category-read",
                       "ict-einvoice-read", "ict-promotion-read",
                       # ams-sr-12-1-aegis D.0.4: trạng thái PO trên MRP + Outside (aegis !541)
                       "ict-po-status-read",
                       "ict-log-read", "ict-payment-read", "lc-order-read", "lc-payment-read",
                       # ams-log-trace-multi-chain AD-1 / R-7: one Log Center pair per chain
                       "ict-log-errors", "lc-log-read", "lc-log-errors", "vac-log-read",
                       "vac-log-errors",
                       "lc-rsa-order-read", "lc-rsa-order-customer-read", "lc-voucher-read",
                       "lc-loyalty-point-read", "lc-rsa-order-invoice-read",
                       "lc-rsa-order-invoice-buyer-read", "lc-promotion-read", "lc-refund-read", "lc-fund-report-read", "lc-shipment-read", "lc-carrier-read", "lc-carrier-status-read", "lc-delivery-read",
                       "lc-rsa-ecom-assignment-read",
                       "lc-inventory-read", "lc-booking-read",
                       "vac-order-read", "vac-order-check-read", "vac-promotion-read", "vac-person-lookup", "vac-person-lookup-by-phone", "iam-catalog", "iam-user-access",
                       "vac-person-search",  # ams-sr-01-1 Draft 4 (aegis MR !512): tìm theo mã LP / mã TCQG
                       "vac-reward-rule-read", "vac-reward-transaction-read",  # SR-03.1
                       "vac-injection-history-read",  # ams-sr-14-1 R-2: lịch hẹn + lịch sử tiêm (aegis !463)
                       "lc-loyalty-exchange-read",
                       "dsms-master-data",
                       "dsms-shop-read", "dsms-shop-write", "jira",
                       "confluence", "jira-write", "jira-files", "jira-files-write",
                       "jira-requester-read", "jira-admin", "confluence-admin"}
    assert not any(mcp_mock.wire_config(k)["annotations"] for k in outside)


def test_the_requester_read_server_serves_the_jira_issue_contract_byte_for_byte():
    """spec access-request-chat-self-service R-21 / OQ-14: ``jira-requester-read`` is the
    aegis Jira read path called with the ASKER's PAT — the same ``jira_get_issue`` contract
    as ``jira``, a no-approval read, and nothing else (no write can ride the asker's PAT)."""
    def tools(key):
        doc = json.loads((mcp_mock.FIXTURE_DIR / f"{key}.json").read_text(encoding="utf-8"))
        return {t["name"]: t for t in doc["tools"]}

    requester = tools("jira-requester-read")
    assert list(requester) == ["jira_get_issue"]
    assert requester["jira_get_issue"] == tools("jira")["jira_get_issue"]
    assert requester["jira_get_issue"]["effects"] == "read"
    assert requester["jira_get_issue"]["delegation_level"] == "L0"
