"""The 25 most-used shared skill definitions (factory T-0c, R-19/R-20, Design §Thư viện).

The ranking is the factory spec's "Top 25" table, produced by
``docs/specs/_tools/gen-dwf-inventory.py`` (``definition_keys`` over the AMS + HR
templates, re-run 2026-10-24: same 25 keys, same counts). Each key is one of:

* **MCP definition** (17) — LIBRARY pack ``packs/library-<family>.json``; ``skill_id`` =
  ``mcp_<server family>_<tool>`` (deterministic, so the pack generator T-2 maps a
  template row without a lookup table). Contract trial on the generic MCP mock →
  ``mark_tested`` (gate signature) → maintainer publish.
* **rule-table definition** (both ``detect`` keys → ONE ``rule_table_decision``) — the
  rule table is the usage parameter ``rules``, schema-checked when a usage binds it;
  trial = given rules + facts, the decision.
* **platform step** — ``approval`` / ``notify`` / ``form_upload`` / ``mapping`` run no
  interpreter op (empty op-family ⇒ no gate signature): a workflow uses the platform
  step type with params, never a library row.
* **deferred** — Cowork-extension ``action`` / ``fetch`` on an external site: one
  definition per external key, built once its recording exists.

Owner: a library pack carries none; the installing maintainer (``owner_sub`` /
``maintainer_sub`` of the install call) owns every row, and an install without one is
refused. Generic definitions only (rules §3.2): no use-case name in any production id.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from services.runtime.skill_types import op_family
from services.runtime.skills.versioning import definition_hash, gate_signature
from services.runtime.workforce_seed import PackValidationError, load_pack, seed_worker_pack
from services.runtime.workforce_seed.skill_library import (
    LibraryError, library_row_id, resolve_step,
)
from services.tests._dwf_library_support import (
    LIBRARY_PACKS, MAINTAINER, TENANTS, TRIAL_DECISIONS, TRIAL_FACTS, TRIAL_RULES,
    ContractTrialError, bind_usage, contract_trial, decide, entry_by_id, library_entries,
    mark_tested_everywhere, rule_trial,
)

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_DIR = ROOT / "contracts" / "schemas"
PACK_DIR = ROOT / "services" / "runtime" / "workforce_seed" / "packs"

MCP, RULES, PLATFORM, DEFERRED = "mcp", "rules", "platform", "deferred"
RULE_ID = "rule_table_decision"

#: (rank, inventory key, usages, kind, skill_id or step type) — spec Top-25 table.
TOP25 = (
    (1, "mcp:jira-confluence.jira_add_comment", 41, MCP, "mcp_jira_confluence_jira_add_comment"),
    (2, "approval:role", 28, PLATFORM, "approval"),
    (3, "detect:kết luận pl/label/hướng xử", 28, RULES, RULE_ID),
    (4, "mcp:rsa.get_order", 27, MCP, "mcp_rsa_get_order"),
    (5, "mcp:jira-confluence.add_attachment", 24, MCP, "mcp_jira_confluence_add_attachment"),
    (6, "mcp:jira-confluence.jira_get_attachment", 13, MCP,
     "mcp_jira_confluence_jira_get_attachment"),
    (7, "mcp:jira-confluence.jira_get_issue", 13, MCP, "mcp_jira_confluence_jira_get_issue"),
    (8, "action:thực hiện", 9, DEFERRED, "action"),
    (9, "mcp:mail.send_mail", 9, MCP, "mcp_mail_send_mail"),
    (10, "mcp:rsa.get_customer", 8, MCP, "mcp_rsa_get_customer"),
    (11, "fetch:tra web/app fptshop", 6, DEFERRED, "fetch"),
    (12, "detect:quyết định", 5, RULES, RULE_ID),
    (13, "mcp:fund-report.list_fund_lines", 5, MCP, "mcp_fund_report_list_fund_lines"),
    (14, "mcp:promotion.get_voucher_status", 5, MCP, "mcp_promotion_get_voucher_status"),
    (15, "form_upload:file", 4, PLATFORM, "form_upload"),
    (16, "mapping:gắn", 4, PLATFORM, "mapping"),
    (17, "mcp:mail.search_messages", 4, MCP, "mcp_mail_search_messages"),
    (18, "mcp:ssc.search_tickets", 4, MCP, "mcp_ssc_search_tickets"),
    (19, "notify:fpt-chat", 4, PLATFORM, "notify"),
    (20, "mcp:data-warehouse.export_by_template", 3, MCP,
     "mcp_data_warehouse_export_by_template"),
    (21, "mcp:ptt-notify.list_messages", 3, MCP, "mcp_ptt_notify_list_messages"),
    (22, "mcp:rsa.get_order_lines", 3, MCP, "mcp_rsa_get_order_lines"),
    (23, "mcp:rsa.get_return_order", 3, MCP, "mcp_rsa_get_return_order"),
    (24, "mcp:rsa.get_vaccination_history", 3, MCP, "mcp_rsa_get_vaccination_history"),
    (25, "mcp:ssc.get_ticket", 3, MCP, "mcp_ssc_get_ticket"),
)
MCP_IDS = tuple(row[4] for row in TOP25 if row[3] == MCP)
LIB_IDS = MCP_IDS + (RULE_ID,)
N_ROWS = len(LIB_IDS) * len(TENANTS)


@pytest.fixture(scope="module")
def mock():
    import tools.mcp_mock as pkg

    return pkg


def _key_to_id(key: str) -> str:
    family, tool = key.removeprefix("mcp:").split(".", 1)
    return "mcp_" + family.replace("-", "_") + "_" + tool


# ── offline: ranking ↔ shipped packs ─────────────────────────────────────────


def test_the_top25_table_is_complete_and_ranked():
    assert [r[0] for r in TOP25] == list(range(1, 26))
    counts = [r[2] for r in TOP25]
    assert counts == sorted(counts, reverse=True)
    assert (len(MCP_IDS), len(LIB_IDS)) == (17, 18)


def test_every_library_key_has_exactly_one_shipped_definition():
    shipped = [entry["skill_id"] for _, entry in library_entries()]
    # one entry per (skill_id, version): a pack may ship a newer COMPATIBLE version next to
    # the pinned one (S1c I-1, jira_create_issue@1.1.0)
    pairs = [(entry["skill_id"], entry["version"]) for _, entry in library_entries()]
    assert len(pairs) == len(set(pairs))
    # the library grows after T-0c (factory Stage 1+); the 18 stay shipped
    assert set(LIB_IDS) <= set(shipped)
    for _, key, _, kind, skill_id in TOP25:
        if kind == MCP:
            assert _key_to_id(key) == skill_id  # the deterministic naming rule (T-2)


def test_every_definition_declares_its_inventory_keys():
    """``spec.provenance.library_key(s)`` = the ``definition_keys`` key(s) it serves — what
    the template→pack generator (T-2) matches a template row on."""
    want: dict[str, list[str]] = {}
    for _, key, _, kind, skill_id in TOP25:
        if kind in (MCP, RULES):
            want.setdefault(skill_id, []).append(key)
    for _, entry in library_entries():
        if entry["skill_id"] not in want:  # a later stage's definition (own test)
            continue
        prov = entry["spec"]["provenance"]
        keys = prov.get("library_keys") or [prov["library_key"]]
        assert prov["library_key"] == keys[0]
        assert keys == want[entry["skill_id"]], entry["skill_id"]


def test_the_library_directory_holds_only_the_t0c_packs():
    # later stages add packs (pinned by their own tests); the T-0c packs stay
    assert set(LIBRARY_PACKS) <= {p.stem for p in PACK_DIR.glob("library-*.json")}


@pytest.fixture(scope="module")
def pack_validator() -> Draft202012Validator:
    docs = [json.loads((SCHEMA_DIR / n).read_text(encoding="utf-8"))
            for n in ("worker-pack.schema.json", "skill-spec.schema.json")]
    registry = Registry().with_resources(
        (d["$id"], Resource.from_contents(d)) for d in docs)
    return Draft202012Validator(docs[0], registry=registry)


@pytest.mark.parametrize("name", LIBRARY_PACKS)
def test_library_pack_validates_against_the_worker_pack_contract(pack_validator, name):
    doc = json.loads((PACK_DIR / f"{name}.json").read_text(encoding="utf-8"))
    assert [e.message for e in pack_validator.iter_errors(doc)] == []
    assert doc["deployment"] == {"kind": "ho_shared", "tenants": list(TENANTS)}
    assert "built_by" not in doc and all("owner" not in s for s in doc["skills"])
    for s in doc["skills"]:  # never a secret; credential only where an MCP tool is called
        assert s["credential"] == ("required" if s.get("mcp_server") else "none")


def test_platform_steps_have_no_op_and_deferred_keys_are_external():
    """A platform step type runs no interpreter op ⇒ no gate signature ⇒ never a library
    row (``mark_tested`` would refuse it). Pins the classification."""
    for _, key, _, kind, step_type in TOP25:
        if kind == PLATFORM:
            assert op_family(step_type) == frozenset(), key
        elif kind == DEFERRED:
            assert op_family(step_type), key  # expressible once a recording exists
    assert gate_signature({"operations": []}) is None


# ── contract trials (no DB) ──────────────────────────────────────────────────


@pytest.mark.parametrize("skill_id", MCP_IDS)
def test_definition_contract_on_the_mcp_mock(mock, skill_id):
    entry = entry_by_id(skill_id)
    assert contract_trial(mock, entry) == gate_signature(entry["spec"])


def test_the_trial_catches_a_definition_that_drifts_from_the_tool(mock):
    """A promised output the tool does not return, or a level below the tool's, fails."""
    entry = copy.deepcopy(entry_by_id("mcp_jira_confluence_jira_get_issue"))
    entry["spec"]["outputs"].append({"name": "not_in_the_tool", "type": "string"})
    with pytest.raises(ContractTrialError, match="not_in_the_tool"):
        contract_trial(mock, entry)
    entry = copy.deepcopy(entry_by_id("mcp_jira_confluence_jira_add_comment"))
    entry["delegation_level"] = "L0"
    with pytest.raises(ContractTrialError, match="delegation_level"):
        contract_trial(mock, entry)


def test_rule_table_decision_decides_deterministically():
    """Given rules + facts: each fact gets the id of the rule it matches; a fact no rule
    matches gets no decision. Same input ⇒ same output (no model)."""
    entry = entry_by_id(RULE_ID)
    assert rule_trial(entry) == gate_signature(entry["spec"])
    spec = bind_usage(entry, {"rules": TRIAL_RULES})
    assert decide(spec, TRIAL_FACTS) == TRIAL_DECISIONS == decide(spec, TRIAL_FACTS)
    first_only = bind_usage(entry, {"rules": TRIAL_RULES[:1]})
    assert decide(first_only, TRIAL_FACTS) == {"A": "refund"}


@pytest.mark.parametrize("rules, path", [
    ("not-a-table", "operations/0/params/checks"),
    ([], "operations/0/params/checks"),
    ([{"conditions": [{"column": "status", "op": "==", "value": "x"}]}],
     "operations/0/params/checks/0"),
    ([{"id": "r", "conditions": [{"column": "status", "op": "~~", "value": "x"}]}],
     "operations/0/params/checks/0/conditions/0/op"),
    ([{"id": "r", "predicate": "expr: a > 1",
       "conditions": [{"column": "a", "op": "==", "value": 1}]}], "operations/0/params/checks/0"),
])
def test_a_malformed_rule_table_fails_loud(rules, path):
    with pytest.raises(LibraryError, match=path):
        bind_usage(entry_by_id(RULE_ID), {"rules": rules})


def test_an_unbound_rule_table_fails_loud():
    with pytest.raises(LibraryError, match="operations/0/params/checks"):
        bind_usage(entry_by_id(RULE_ID), {})


def test_only_a_declared_parameter_slot_escapes_definition_validation():
    """The deferral is exactly the declared whole-token slot: an undeclared placeholder
    (or a malformed literal elsewhere) still fails the definition at load time."""
    from services.runtime.workforce_seed.skill_library import validate_library_entries

    pack = load_pack("library-rules")
    broken = copy.deepcopy(pack)
    broken["skills"][0]["parameters"] = []
    with pytest.raises(LibraryError, match="operations/0/params/checks"):
        validate_library_entries(broken)
    broken = copy.deepcopy(pack)
    broken["skills"][0]["spec"]["operations"][0]["params"]["emit"] = "everything"
    with pytest.raises(LibraryError, match="operations/0/params/emit"):
        validate_library_entries(broken)


# ── install → trial → mark_tested → maintainer publish (PG) ──────────────────


def _install_all(store, maintainer: str | None = None) -> list[dict]:
    return [seed_worker_pack(store, name, owner_sub=MAINTAINER, maintainer_sub=maintainer)
            for name in LIBRARY_PACKS]


def _rows(store) -> list[dict]:
    with store._conn() as conn:
        return [dict(r) for r in store._fetchall(
            conn, "SELECT s.id, s.tenant_id, s.status, s.visibility, s.owner_sub, v.version, "
                  "v.definition_hash, v.gate_signature, cv.version AS current "
                  "FROM skills s JOIN skill_versions v ON v.skill_id = s.id "
                  "LEFT JOIN skill_versions cv ON cv.id = s.current_version_id "
                  # the T-0c versions (later stages add versions, e.g. S1e 1.1.0)
                  "WHERE s.id = ANY(%s) AND v.version = '1.0.0' ORDER BY s.id, v.version",
            ([library_row_id(i, t) for i in LIB_IDS for t in TENANTS],))]


def test_a_library_install_without_a_maintainer_is_refused(pg_store):
    for name in LIBRARY_PACKS:
        with pytest.raises(PackValidationError, match="owner_sub or maintainer_sub"):
            seed_worker_pack(pg_store, name)
    assert _rows(pg_store) == []


def test_a_pack_owner_other_than_the_installer_is_refused(pg_store):
    pack = copy.deepcopy(load_pack("library-ssc"))
    pack["skills"][0]["owner"] = "someone.else"
    with pytest.raises(PackValidationError, match="not the installing maintainer"):
        seed_worker_pack(pg_store, pack, owner_sub=MAINTAINER)


def test_an_untested_definition_is_never_published(pg_store):
    _install_all(pg_store, maintainer=MAINTAINER)
    rows = _rows(pg_store)
    assert len(rows) == N_ROWS
    assert {(r["status"], r["owner_sub"]) for r in rows} == {("draft", MAINTAINER)}
    assert all(r["gate_signature"] is None and r["current"] is None for r in rows)


def test_trial_then_maintainer_review_publishes_the_18_definitions(pg_store, mock):
    _install_all(pg_store)
    shipped_rows = len(library_entries()) * len(TENANTS)  # T-0c packs, incl. later entries
    assert mark_tested_everywhere(pg_store, mock) == shipped_rows
    assert {r["status"] for r in _rows(pg_store)} == {"tested"}
    summaries = _install_all(pg_store, maintainer=MAINTAINER)
    published = [p for s in summaries for i in s["instances"] for p in i["published"]
                 if p.split("@")[0].rsplit(".", 1)[0] in LIB_IDS and p.endswith("@1.0.0")]
    assert len(published) == N_ROWS
    rows = _rows(pg_store)
    assert {(r["status"], r["visibility"], r["owner_sub"]) for r in rows} == \
        {("published", "ho", MAINTAINER)}
    newest = {}  # current = the newest shipped version of each id (S1e adds 1.1.0s)
    for _, e in library_entries():
        v = tuple(int(x) for x in e["version"].split("."))
        newest[e["skill_id"]] = max(newest.get(e["skill_id"], v), v)
    assert all(tuple(int(x) for x in r["current"].split(".")) ==
               newest[r["id"].rsplit(".", 1)[0]] for r in rows)
    by_id: dict[str, set] = {}
    for r in rows:  # one definition, same hash in every tenant (R-19)
        by_id.setdefault(r["id"].rsplit(".", 1)[0], set()).add(r["definition_hash"])
    assert all(len(h) == 1 for h in by_id.values())
    assert {next(iter(h)) for h in by_id.values()} == \
        {definition_hash(entry_by_id(i)["spec"]) for i in LIB_IDS}

    def usage(skill_id: str, params: dict) -> dict:
        return {"id": "use", "type": "ai_generated", "depends_on": [],
                "skill_ref": {"skill_id": skill_id, "version": "1.0.0"}, "params": params}

    with pg_store._conn() as conn:
        step, ref, status = resolve_step(pg_store, conn, usage(
            "mcp_jira_confluence_jira_get_issue", {"issue_key": "${ticket_key}"}), "fptshop")
        rule_step, _, _ = resolve_step(pg_store, conn, usage(RULE_ID, {"rules": TRIAL_RULES}),
                                       "long_chau")
        with pytest.raises(LibraryError, match="conditions/0/op"):
            resolve_step(pg_store, conn, usage(RULE_ID, {"rules": [
                {"id": "r", "conditions": [{"column": "a", "op": "~~", "value": 1}]}]}),
                "long_chau")
    assert status == "published"
    assert ref == {"skill_id": library_row_id("mcp_jira_confluence_jira_get_issue", "fptshop"),
                   "version": "1.0.0", "ref": "mcp_jira_confluence_jira_get_issue@1.0.0"}
    assert step["config"]["skill_spec"]["operations"][0]["params"]["arguments"] == \
        {"issue_key": "${ticket_key}"}
    assert decide(rule_step["config"]["skill_spec"], TRIAL_FACTS) == TRIAL_DECISIONS


def test_loading_the_library_twice_is_idempotent(pg_store, mock):
    _install_all(pg_store)
    mark_tested_everywhere(pg_store, mock)
    _install_all(pg_store, maintainer=MAINTAINER)
    before = _rows(pg_store)
    again = _install_all(pg_store, maintainer=MAINTAINER)
    assert _rows(pg_store) == before
    assert all(i["published"] == [] for s in again for i in s["instances"])
