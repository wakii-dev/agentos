"""Factory Wave L, family "orders" — order & payment system definitions the remaining AMS
workers lacked (W2 order/payment investigation, W4 channel integration, W5 customer /
vaccination data; W3's leftover reads ride along).

Servers: rsa-* (one ``rsa`` family), promotion, outbound-fsell, omni, pos, pim, ar.
Generic only (rules §3.2): ``mcp_<family>_<tool>`` = one tool, its contract is
``tools/mcp_mock/fixtures/<server>.json``. Reads and the ``check_*`` dry runs are ``fetch``
L0 (a dry run never writes); the ONE write (``rsa-vaccine.update_customer``, L3) is used
only right after an approval in the template.

Lifecycle (PG): install as the maintainer → maintainer CLI ``trial`` → ``tested`` →
maintainer review publishes, in BOTH tenants, same ``definition_hash``.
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
from services.tests._pack_hand_edits import HAND_EDITED_PACKS
from services.runtime.workforce_seed.skill_library import (
    LibraryError, library_row_id, resolve_step,
)

ROOT = Path(__file__).resolve().parents[2]
PACK_DIR = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
DRAFT_DIR = PACK_DIR / "drafts"
sys.path[:0] = [str(ROOT / "scripts")]
TENANTS = ("fptshop", "long_chau")
MAINTAINER = "maint.sub-wl-orders"

#: pack → the Wave L definitions it ships (extended packs keep their earlier entries).
WL_DEFS = {
    "library-rsa": ("mcp_rsa_get_voucher_state", "mcp_rsa_check_order_payment",
                    "mcp_rsa_check_return", "mcp_rsa_list_user_actions",
                    "mcp_rsa_list_bill_payments", "mcp_rsa_get_shop", "mcp_rsa_list_calls",
                    "mcp_rsa_update_customer"),
    "library-promotion": ("mcp_promotion_get_promotion",),
    "library-outbound-fsell": ("mcp_outbound_fsell_list_points_history",),
    "library-omni": ("mcp_omni_search_comments",),
    "library-pos": ("mcp_pos_get_order",),
    "library-pim": ("mcp_pim_get_transaction",),
    "library-ar": ("mcp_ar_get_deposit_refund",),
}
WL_IDS = tuple(i for ids in WL_DEFS.values() for i in ids)
NEW_PACKS = ("library-outbound-fsell", "library-omni", "library-pos", "library-pim", "library-ar")
#: earlier (T-0c) entries of the extended packs — unchanged, pack version bumped once.
EARLIER = {"library-rsa": {"mcp_rsa_get_order", "mcp_rsa_get_order_lines",
                           "mcp_rsa_get_return_order", "mcp_rsa_get_customer",
                           "mcp_rsa_get_vaccination_history"},
           "library-promotion": {"mcp_promotion_get_voucher_status"}}
#: skills added after Wave L (S3i-gen): a changed input contract is a NEW skill_id (R-20).
LATER = {"library-promotion": {"mcp_promotion_find_vouchers_by_phone"}}
DRY_RUNS = ("mcp_rsa_check_order_payment", "mcp_rsa_check_return")
WRITES = {"mcp_rsa_update_customer": "L3"}
FAMILY_SERVERS = {"rsa-pharmacy", "rsa-vaccine", "rsa-ict", "rsa-ecom", "rsa-by-project",
                  "promotion", "ptt-notify", "pos", "pim", "ar", "outbound-fsell", "omni"}
WORKERS = ("ams-w2-order-payment-investigation", "ams-w3-finance-reconciliation",
           "ams-w4-channel-integration-check", "ams-w5-customer-vaccination-data")
#: template rows this family answers (source ref → definition) — the Wave L backlog.
PILOT_ROWS = {
    "INC-03.2#4.2": "mcp_rsa_get_voucher_state", "INC-10.1#2": "mcp_promotion_get_promotion",
    "INC-15.1#3": "mcp_outbound_fsell_list_points_history",
    "INC-15.2#3": "mcp_outbound_fsell_list_points_history",
    "SR-02.1#1.2": "mcp_rsa_list_user_actions",                                    # W2
    "INC-04.1#1": "mcp_omni_search_comments",
    "INC-04.2#1": "mcp_omni_search_comments", "INC-09.1#5.2": "mcp_rsa_check_return",
    "INC-18.1#2.1": "mcp_pos_get_order",                                           # W4
    "SR-01.1#4.1": "mcp_rsa_update_customer", "SR-01.1#4.2": "mcp_rsa_update_customer",
    "SR-01.2#4": "mcp_rsa_update_customer",
    "SR-15.1#2.2": "mcp_rsa_list_calls", "SR-16.1#1": "mcp_rsa_get_shop",          # W5
    "INC-12.1#1": "mcp_rsa_list_bill_payments", "INC-12.1#2": "mcp_pim_get_transaction",
    "INC-19.1#2": "mcp_ar_get_deposit_refund",                                     # W3
}
#: #2480: rows the hand-edited drafts moved off this family onto aegis read flows (the
#: template still maps them here, so a regeneration answers PILOT_ROWS in full)
MOVED_TO_AEGIS = {
    "INC-03.2#4.2": "909d8219", "SR-02.1#1.2": "dce62b09", "INC-12.1#1": "03b998a8",
    "INC-12.1#2": "03b998a8", "INC-15.1#3": "b3592d9d", "INC-15.2#3": "892c637c",
    "INC-19.1#2": "66d6946e", "INC-18.1#2.1": "2056d223", "INC-09.1#5.2": "b831e4af",
}
TEMPLATES = next((d for d in (ROOT / "tmp", ROOT.parent) if (d / "ams").is_dir()), ROOT / "tmp")
AMS_XLSX = TEMPLATES / "ams" / "AMS-Top20-usecase-v02-template.xlsx"
HR_XLSX = TEMPLATES / "hr" / "HR-Workflow-AI-v02-template.xlsx"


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


def _tool(mock, e: dict) -> dict:
    return next(t for t in mock.load_fixture(e["mcp_server"])["tools"]
                if t["name"] == e["tools"][0])


# ── offline: shape + keys ────────────────────────────────────────────────────


def test_every_definition_is_one_generic_tool_with_its_key(mock):
    from _pack_from_template_build import mcp_key

    for skill_id in WL_IDS:
        e = entry(skill_id)
        server, tool = e["mcp_server"], e["tools"][0]
        family = mcp_key(server, tool)[4:].split(".", 1)[0]
        assert server in FAMILY_SERVERS and len(e["tools"]) == 1
        assert e["spec"]["provenance"] == {"library_key": mcp_key(server, tool)}
        assert skill_id == f"mcp_{family.replace('-', '_')}_{tool}"
        assert "owner" not in e and e["status"] == "published"
        assert e["credential"] == "required" and len(e["spec"]["operations"]) == 1
        assert e["delegation_level"] == _tool(mock, e)["delegation_level"]
        # a required tool argument is a required parameter; nothing outside the tool
        schema = _tool(mock, e)["input_schema"]
        args = e["spec"]["operations"][0]["params"]["arguments"]
        assert set(args) <= set(schema["properties"])
        required = {p["name"] for p in e["parameters"] if p["required"]}
        assert set(schema.get("required") or []) <= {a for a, v in args.items()
                                                     if v[2:-1] in required}


def test_new_packs_are_ho_shared_and_extended_packs_keep_their_entries():
    for pack_id in NEW_PACKS:
        pack = load_pack(pack_id)
        assert pack["deployment"] == {"kind": "ho_shared", "tenants": list(TENANTS)}
        assert pack["pack_version"] == "1.0.0"
    for pack_id, earlier in EARLIER.items():
        pack = load_pack(pack_id)
        # S3i-gen bumped both again (1.2.0): new versions / a new skill only, see LATER
        assert pack["pack_version"] == "1.2.0"
        assert {e["skill_id"] for e in pack["skills"]} == (earlier | set(WL_DEFS[pack_id])
                                                           | LATER.get(pack_id, set()))


@pytest.mark.parametrize("skill_id", WL_IDS)
def test_definition_contract_on_the_mock(mock, skill_id):
    e = entry(skill_id)
    assert trial(mock, e) == gate_signature(e["spec"])


def test_a_dry_run_is_a_read_that_never_writes(mock):
    """``check_*`` answers what WOULD fail (error message) — the definition is a fetch at L0
    and the mock records no write while answering."""
    for skill_id in DRY_RUNS:
        e = entry(skill_id)
        op = e["spec"]["operations"][0]
        assert (e["spec"]["skill_type"], op["kind"], op["params"]["source"],
                e["delegation_level"]) == ("fetch", "fetch", "mcp", "L0")
        state = mock.MockState(e["mcp_server"])
        args = {"order_code": "ORD-MOCK-0001"}
        if "lines" in op["params"]["arguments"]:
            args["lines"] = [{"sku": "SKU-MOCK-1", "qty": 1}]
        out = mock.run_call(state, e["mcp_server"], e["tools"][0], args,
                             idempotency_key=None).output
        assert set(out) == {"would_fail", "error_message"}
        assert state.stats()["writes"] == []


def test_the_only_write_is_the_approved_l3_profile_update():
    for skill_id in WL_IDS:
        e = entry(skill_id)
        op = e["spec"]["operations"][0]
        if skill_id in WRITES:
            assert (e["spec"]["skill_type"], op["kind"], op["params"]["idempotency"],
                    e["delegation_level"]) == ("action", "tool_call", "run_step",
                                               WRITES[skill_id])
        else:
            assert op["kind"] == "fetch" and e["delegation_level"] == "L0", skill_id


def test_the_trial_refuses_a_dry_run_declared_as_a_write(mock):
    e = copy.deepcopy(entry("mcp_rsa_check_return"))
    op = e["spec"]["operations"][0]
    e["spec"]["skill_type"] = "action"
    op["kind"] = "tool_call"
    op["params"].pop("source")
    op["params"]["idempotency"] = "run_step"
    with pytest.raises(ContractTrialError, match="effects|idempotency"):
        trial(mock, e)


def test_the_trial_refuses_a_write_below_its_tool_level(mock):
    e = copy.deepcopy(entry("mcp_rsa_update_customer"))
    e["delegation_level"] = "L0"
    with pytest.raises(ContractTrialError, match="delegation_level"):
        trial(mock, e)


def test_the_trial_refuses_a_promise_the_tool_does_not_keep(mock):
    e = copy.deepcopy(entry("mcp_omni_search_comments"))
    e["spec"]["outputs"].append({"name": "author_name", "type": "string"})
    with pytest.raises(ContractTrialError, match="author_name"):
        trial(mock, e)


# ── pilot: every family row of the remaining workers has its definition ─────


def _rows(pack: dict):
    for wf in pack["workflows"]:
        steps = {s["id"]: s for s in wf["definition"]["steps"]}
        for s in steps.values():
            if "source_ref" not in s:  # #2480: a hand-added step answers no template row
                assert pack["pack_id"] in HAND_EDITED_PACKS, (pack["pack_id"], s["id"])
                continue
            yield s["source_ref"].rsplit(":", 1)[1], s, steps


def test_every_family_row_is_answered_by_a_definition_on_its_server():
    """Checked-in drafts, before or after regeneration: a row still waiting for a
    definition (``TODO_NEW_SKILL``) of a family server now matches exactly one published
    definition ON THAT server, through the generator's own matcher; a regenerated row
    uses it already."""
    from _pack_from_template_build import MAPPED, load_library, match

    library = load_library(PACK_DIR)
    seen = {}
    for stem in WORKERS:
        pack = json.loads((DRAFT_DIR / f"{stem}.json").read_text(encoding="utf-8"))
        for ref, step, _ in _rows(pack):
            todo = (step.get("params") or {}).get("TODO_NEW_SKILL")
            if todo and set(todo["mcp"]) & FAMILY_SERVERS:
                status, d, _ = match(todo["definition_keys"], library)
                assert status == MAPPED and d.mcp_server in todo["mcp"], ref
                assert d.tools == tuple(todo["mcp"][d.mcp_server]), ref
                seen[ref] = d.skill_id
            elif step.get("skill_ref", {}).get("skill_id") in WL_IDS:
                seen[ref] = step["skill_ref"]["skill_id"]
    assert set(WORKERS) <= set(HAND_EDITED_PACKS) and set(MOVED_TO_AEGIS) <= set(PILOT_ROWS)
    assert seen == {r: d for r, d in PILOT_ROWS.items() if r not in MOVED_TO_AEGIS}


def test_the_profile_update_always_follows_an_approval():
    for stem in WORKERS:
        pack = json.loads((DRAFT_DIR / f"{stem}.json").read_text(encoding="utf-8"))
        for ref, step, steps in _rows(pack):
            if PILOT_ROWS.get(ref) in WRITES:  # an approval ancestor (S3i: a 2nd write follows the 1st)
                seen, todo = set(), list(step["depends_on"])
                while todo:
                    d = todo.pop()
                    seen.add(steps[d]["type"])
                    todo += [] if steps[d]["type"] == "approval" else steps[d]["depends_on"]
                assert "approval" in seen, ref


@pytest.mark.skipif(not (AMS_XLSX.is_file() and HR_XLSX.is_file()),
                    reason="use-case xlsx templates are local-only (gitignored tmp/)")
def test_regenerated_workers_need_no_new_definition_of_this_family():
    import pack_from_template as cli

    files = cli.generate({"ams": AMS_XLSX, "hr": HR_XLSX})
    got = {}
    for stem in WORKERS:
        pack = json.loads(files[cli.DRAFT_DIR / f"{stem}.json"])
        assert not [ref for ref, s, _ in _rows(pack)
                    if set(((s.get("params") or {}).get("TODO_NEW_SKILL") or {})
                           .get("mcp") or {}) & FAMILY_SERVERS], stem
        got.update({ref: s["skill_ref"]["skill_id"] for ref, s, _ in _rows(pack)
                    if s.get("skill_ref", {}).get("skill_id") in WL_IDS})
    assert got == PILOT_ROWS


# ── install → maintainer CLI trial → mark_tested → publish, both tenants (PG) ──


@pytest.fixture
def db(pg_store, monkeypatch):
    from services.api import config
    from services.runtime import store as store_mod

    monkeypatch.setattr(config, "get_db_url", lambda: "postgresql://test/agentos")
    monkeypatch.setattr(store_mod, "Store", lambda: pg_store)
    return pg_store


def _db_rows(store) -> list[dict]:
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
    assert {r["status"] for r in _db_rows(db)} == {"draft"}
    for pack_id in WL_DEFS:
        assert maintainer_cli(["trial", "--pack", pack_id, "--maintainer-sub", MAINTAINER]) == 0
    assert {r["status"] for r in _db_rows(db)} == {"tested"}
    for pack_id in WL_DEFS:
        seed_worker_pack(db, pack_id, maintainer_sub=MAINTAINER)
    every = _db_rows(db)
    # S3i-gen: a later patch version (check_return@1.0.1, declared projection) is current
    newest = {"mcp_rsa_check_return": "1.0.1"}
    assert {(r["id"].rsplit(".", 1)[0], r["current"]) for r in every} == {
        (i, newest.get(i, "1.0.0")) for i in WL_IDS}
    rows = [r for r in every if r["version"] == "1.0.0"]
    assert len(rows) == len(WL_IDS) * len(TENANTS)
    assert {(r["status"], r["visibility"], r["owner_sub"], r["version"])
            for r in rows} == {("published", "ho", MAINTAINER, "1.0.0")}
    by_id: dict[str, set] = {}
    for r in rows:
        by_id.setdefault(r["id"].rsplit(".", 1)[0], set()).add(r["definition_hash"])
    assert by_id == {i: {definition_hash(entry(i)["spec"])} for i in WL_IDS}

    def usage(skill_id: str, params: dict) -> dict:
        return {"id": "use", "type": "ai_generated", "depends_on": [],
                "skill_ref": {"skill_id": skill_id, "version": "1.0.0"}, "params": params}

    with db._conn() as conn:
        write, ref, status = resolve_step(db, conn, usage(
            "mcp_rsa_update_customer",
            {"customer_code": "${customer_code}", "changes": {"tcqg_code": None}}), "long_chau")
        read, _, _ = resolve_step(db, conn, usage(
            "mcp_omni_search_comments",
            {"omni_link": "${omni_link}", "from": "${from}", "to": "${to}"}), "fptshop")
        with pytest.raises(LibraryError, match="not inputs declared"):
            resolve_step(db, conn, usage("mcp_pos_get_order",
                                         {"order_code": "X", "shop": "Y"}), "fptshop")
    assert status == "published" and ref["ref"] == "mcp_rsa_update_customer@1.0.0"
    op = write["config"]["skill_spec"]["operations"][0]
    assert (op["kind"], op["params"]["tool"], op["params"]["arguments"]["changes"]) == \
        ("tool_call", "update_customer", {"tcqg_code": None})
    args = read["config"]["skill_spec"]["operations"][0]["params"]["arguments"]
    assert set(args) == {"omni_link", "from", "to"}  # unbound optional slots are left out
