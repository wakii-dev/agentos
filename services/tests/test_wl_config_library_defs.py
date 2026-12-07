"""Factory Wave L, family "configuration / access systems" — the shared definitions the AMS
W6 workflows (INC-17.x, SR-05.1, SR-10.1, SR-12.1, SR-17.1) and W4's CMS read lacked.

Generic only (rules §3.2): one MCP definition per tool, ``mcp_<server>_<tool>``, the tool
contract = ``tools/mcp_mock/fixtures/<server>.json`` (ePayment, Uservices, DSMS, Tailieu
``doc-library``, Outside, MRP, CMS; Jira/Confluence access + page tools). Writes are L3
``tool_call`` and every generated W6 write runs after an approval step. Tool 87333 is a
person's tool: no definition calls it.

Lifecycle (PG): install as the maintainer → maintainer CLI ``trial`` → ``tested`` →
maintainer review publishes in BOTH tenants with one ``definition_hash`` per id.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

from services.runtime.skills.contract_trial import ContractTrialError, trial
from services.runtime.skills.versioning import definition_hash, gate_signature
from services.runtime.workforce_seed import load_pack, seed_worker_pack
from services.runtime.workforce_seed.skill_library import library_row_id, resolve_step

ROOT = Path(__file__).resolve().parents[2]
PACK_DIR = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
DRAFT_DIR = PACK_DIR / "drafts"
sys.path[:0] = [str(ROOT / "scripts")]
import _pack_from_template_build as build  # noqa: E402

TENANTS = ("fptshop", "long_chau")
MAINTAINER = "maint.sub-wl-config"

#: pack → the Wave L definitions it ships (jira-confluence keeps its earlier entries).
WL_DEFS = {
    "library-epayment": ("mcp_epayment_get_approver", "mcp_epayment_list_user_groups"),
    "library-uservices": ("mcp_uservices_create_fim_ticket",),
    "library-dsms": ("mcp_dsms_get_shop", "mcp_dsms_get_region", "mcp_dsms_create_warehouses",
                     "mcp_dsms_upsert_shop"),
    "library-doc-library": ("mcp_doc_library_get_user_access",
                            "mcp_doc_library_grant_user_access"),
    "library-outside": ("mcp_outside_get_supplier_account",),
    "library-mrp": ("mcp_mrp_classify_skus",),
    "library-cms": ("mcp_cms_get_product_config",),
    "library-jira-confluence": ("mcp_jira_confluence_get_user_access",
                                "mcp_jira_confluence_grant_user_access",
                                "mcp_jira_confluence_update_page"),
}
WL_IDS = tuple(i for ids in WL_DEFS.values() for i in ids)
NEW_PACKS = tuple(p for p in WL_DEFS if p != "library-jira-confluence")
WRITES = {"mcp_uservices_create_fim_ticket", "mcp_dsms_create_warehouses", "mcp_dsms_upsert_shop",
          "mcp_doc_library_grant_user_access", "mcp_jira_confluence_grant_user_access",
          "mcp_jira_confluence_update_page"}
#: the family's servers (Tool 87333 has no definition on purpose)
SERVERS = {"epayment", "uservices", "dsms", "doc-library", "outside", "mrp", "cms",
           "jira-confluence", "iam"}
W6 = "ams-w6-access-config-admin"


@pytest.fixture(scope="module")
def mock():
    import tools.mcp_mock as pkg

    return pkg


def entry(skill_id: str) -> dict:
    for pack_id, ids in WL_DEFS.items():
        if skill_id in ids:
            return next(e for e in load_pack(pack_id)["skills"]
                        if e["skill_id"] == skill_id and e["version"] == "1.0.0")
    raise KeyError(skill_id)


def _tool(server: str, tool: str) -> dict:
    doc = json.loads((ROOT / "tools" / "mcp_mock" / "fixtures" / f"{server}.json").read_text(
        encoding="utf-8"))
    return next(t for t in doc["tools"] if t["name"] == tool)


# ── offline: shape, keys, contract ───────────────────────────────────────────


def test_every_definition_is_one_generic_tool_with_its_key():
    for skill_id in WL_IDS:
        e = entry(skill_id)
        server, tool = e["mcp_server"], e["tools"][0]
        assert len(e["tools"]) == 1 and len(e["spec"]["operations"]) == 1
        assert skill_id == f"mcp_{server.replace('-', '_')}_{tool}"
        assert e["spec"]["provenance"] == {"library_key": f"mcp:{server}.{tool}"}
        assert "owner" not in e and e["status"] == "published"
        assert e["credential"] == "required"
        t = _tool(server, tool)
        assert e["delegation_level"] == t["delegation_level"]
        assert (skill_id in WRITES) == (t["effects"] == "write")
        op = e["spec"]["operations"][0]
        if skill_id in WRITES:
            assert (op["kind"], e["spec"]["skill_type"], e["delegation_level"]) == \
                ("tool_call", "action", "L3")
        else:
            assert (op["kind"], op["params"]["source"], e["delegation_level"]) == \
                ("fetch", "mcp", "L0")
        # every tool argument is a declared input; required exactly where the tool requires it
        props = set(t["input_schema"]["properties"])
        assert set(op["params"]["arguments"]) == props == {i["name"] for i in e["spec"]["inputs"]}
        must = set(t["input_schema"].get("required") or [])
        assert {i["name"] for i in e["spec"]["inputs"] if i["required"]} == must, skill_id


def test_new_packs_are_ho_shared_in_both_tenants():
    for pack_id in NEW_PACKS:
        assert load_pack(pack_id)["deployment"] == {"kind": "ho_shared", "tenants": list(TENANTS)}
    assert load_pack("library-jira-confluence")["pack_version"] == "1.3.0"


@pytest.mark.parametrize("skill_id", WL_IDS)
def test_definition_contract_on_the_mock(mock, skill_id):
    e = entry(skill_id)
    assert trial(mock, e) == gate_signature(e["spec"])


def test_a_one_of_tool_is_trialled_on_one_branch_only(mock):
    """``get_user_access`` takes a Jira project OR a Confluence space (``oneOf``). The trial
    calls it like a usage that binds one of them; the optional other stays out."""
    e = entry("mcp_jira_confluence_get_user_access")
    assert {i["name"]: i["required"] for i in e["spec"]["inputs"]} == \
        {"username": True, "project_key": False, "space_key": False}
    assert trial(mock, e)
    both = copy.deepcopy(e)  # declaring BOTH branches required is a contract break
    for i in both["spec"]["inputs"]:
        i["required"] = True
    with pytest.raises(Exception, match="valid under each of"):
        trial(mock, both)


def test_a_write_at_the_wrong_level_fails_the_trial(mock):
    e = copy.deepcopy(entry("mcp_dsms_create_warehouses"))
    e["delegation_level"] = "L2"
    with pytest.raises(ContractTrialError, match="delegation_level"):
        trial(mock, e)


def test_tool_87333_stays_a_person_tool():
    """Catalog: the tool is run by a person, never by a digital worker — no library
    definition calls it and no draft lets a worker reach it (its rows are person steps)."""
    for path in PACK_DIR.glob("library-*.json"):
        assert all(e.get("mcp_server") != "tool-87333" for e in load_pack(str(path))["skills"])
    for path in DRAFT_DIR.glob("ams-*.json"):
        doc = json.loads(path.read_text(encoding="utf-8"))
        assert "tool-87333" not in {s["server_key"] for s in doc.get("mcp_servers") or []}
        for wf in doc["workflows"]:
            for s in wf["definition"]["steps"]:
                if "tool-87333" in json.dumps(s.get("params") or {}):
                    assert s["type"] == "approval", (path.stem, s["id"])


# ── the W6 workflows: every config-system step resolves; writes after approval ──


def _w6_steps():
    doc = json.loads((DRAFT_DIR / f"{W6}.json").read_text(encoding="utf-8"))
    for wf in doc["workflows"]:
        yield wf["id"], {s["id"]: s for s in wf["definition"]["steps"]}


def _resolved(step: dict, library: list) -> str | None:
    """The library definition a step runs: its skill_ref, or (still a TODO in a draft that
    predates this library) the one the generator's matcher picks for its keys."""
    todo = (step.get("params") or {}).get("TODO_NEW_SKILL")
    if todo:
        status, found, _ = build.match(list(todo["definition_keys"]), library)
        return found.skill_id if status == build.MAPPED and found else None
    return (step.get("skill_ref") or {}).get("skill_id")


def _ancestors(steps: dict, sid: str) -> set[str]:
    seen, todo = set(), list(steps[sid].get("depends_on") or [])
    while todo:
        cur = todo.pop()
        if cur not in seen:
            seen.add(cur)
            todo += steps[cur].get("depends_on") or []
    return seen


def test_every_w6_system_step_resolves_and_writes_follow_an_approval():
    library = build.load_library(PACK_DIR)
    used, unresolved = set(), []
    for wf_id, steps in _w6_steps():
        for sid, s in steps.items():
            todo = (s.get("params") or {}).get("TODO_NEW_SKILL") or {}
            servers = set(todo.get("mcp") or {})
            platform = s["type"] == "activity" and s.get("activity") != "mcp_call"
            if s["type"] == "approval" or platform or (todo and not servers):
                # person step / a platform activity (notify_send: no library definition,
                # no system tool) / a row with no system tool (generator request)
                continue
            skill = _resolved(s, library)
            if skill is None:
                unresolved.append((wf_id, sid))
                continue
            used.add(skill)
            if skill in WRITES or skill == "mcp_iam_grant_permission":
                assert any(steps[a]["type"] == "approval" for a in _ancestors(steps, sid)), \
                    (wf_id, sid, "an L3 write must run after an approval")
    assert unresolved == []
    assert set(WL_IDS) - used == {"mcp_cms_get_product_config",  # W4 (INC-02.x)
                                  "mcp_jira_confluence_update_page",  # no W6 row yet
                                  # SR-10.1 moved to the aegis servers (spec
                                  # mcp-aegis-jira-confluence R-4); kept for other users
                                  "mcp_jira_confluence_get_user_access",
                                  "mcp_jira_confluence_grant_user_access",
                                  # SR-10.1 dropped Tailieu (#2551); the definitions stay published.
                                  "mcp_doc_library_get_user_access",
                                  "mcp_doc_library_grant_user_access",
                                  # SR-05.1 / SR-17.1 moved to the aegis dsms-* servers (spec
                                  # ams-dsms-aegis): the four mock-contract definitions stay published
                                  "mcp_dsms_create_warehouses", "mcp_dsms_get_region",
                                  "mcp_dsms_get_shop", "mcp_dsms_upsert_shop"}


def test_the_w4_cms_read_resolves():
    library = build.load_library(PACK_DIR)
    status, found, _ = build.match(["mcp:cms.get_product_config"], library)
    assert status == build.MAPPED and found.skill_id == "mcp_cms_get_product_config"


# ── install → maintainer CLI trial → mark_tested → publish, both tenants (PG) ──


@pytest.fixture
def db(pg_store, monkeypatch):
    from services.api import config
    from services.runtime import store as store_mod

    monkeypatch.setattr(config, "get_db_url", lambda: "postgresql://test/agentos")
    monkeypatch.setattr(store_mod, "Store", lambda: pg_store)
    return pg_store


def _rows(store) -> list[dict]:
    with store._conn() as conn:
        return [dict(r) for r in store._fetchall(
            conn, "SELECT s.id, s.status, s.visibility, s.owner_sub, v.version, "
                  "v.definition_hash, cv.version AS current "
                  "FROM skills s JOIN skill_versions v ON v.skill_id = s.id "
                  "LEFT JOIN skill_versions cv ON cv.id = s.current_version_id "
                  "WHERE s.id = ANY(%s) ORDER BY s.id",
            ([library_row_id(i, t) for i in WL_IDS for t in TENANTS],))]


def test_definitions_are_trialled_and_published_in_both_tenants(db):
    from services.runtime.skills.maintainer_cli import main as maintainer_cli

    for pack_id in WL_DEFS:
        seed_worker_pack(db, pack_id, owner_sub=MAINTAINER)
    assert {r["status"] for r in _rows(db)} == {"draft"}
    for pack_id in WL_DEFS:
        assert maintainer_cli(["trial", "--pack", pack_id, "--maintainer-sub", MAINTAINER]) == 0
    assert {r["status"] for r in _rows(db)} == {"tested"}
    for pack_id in WL_DEFS:
        seed_worker_pack(db, pack_id, maintainer_sub=MAINTAINER)
    rows = _rows(db)
    assert len(rows) == len(WL_IDS) * len(TENANTS)
    assert {(r["status"], r["visibility"], r["owner_sub"], r["version"], r["current"])
            for r in rows} == {("published", "ho", MAINTAINER, "1.0.0", "1.0.0")}
    by_id: dict[str, set] = {}
    for r in rows:
        by_id.setdefault(r["id"].rsplit(".", 1)[0], set()).add(r["definition_hash"])
    assert by_id == {i: {definition_hash(entry(i)["spec"])} for i in WL_IDS}

    def usage(skill_id: str, params: dict) -> dict:
        return {"id": "use", "type": "ai_generated", "depends_on": [],
                "skill_ref": {"skill_id": skill_id, "version": "1.0.0"}, "params": params}

    with db._conn() as conn:
        read, ref, status = resolve_step(db, conn, usage(
            "mcp_jira_confluence_get_user_access",
            {"username": "${username}", "project_key": "${project_key}"}), "long_chau")
        write, _, _ = resolve_step(db, conn, usage(
            "mcp_dsms_create_warehouses",
            {"shop_code": "${shop_code}", "connector_code": "${connector_code}",
             "sub_warehouses": "${sub_warehouses}"}), "fptshop")
    assert status == "published" and ref["ref"] == "mcp_jira_confluence_get_user_access@1.0.0"
    args = read["config"]["skill_spec"]["operations"][0]["params"]["arguments"]
    assert args == {"username": "${username}", "project_key": "${project_key}"}  # space left out
    op = write["config"]["skill_spec"]["operations"][0]
    assert (op["kind"], op["params"]["tool"], op["params"]["idempotency"]) == \
        ("tool_call", "create_warehouses", "run_step")
