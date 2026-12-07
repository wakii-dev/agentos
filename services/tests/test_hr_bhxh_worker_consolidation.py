"""One BHXH worker (spec ``hr-bhxh-worker-consolidation`` R-1/R-3/R-8/R-11) on PostgreSQL.

A database in the state BEFORE the change — the old H6 pack 1.0.0 (``wf_hr_12`` in both
tenants) and the old hand-written pack ``hr-bhxh-decrease`` 2.4.0 (its own worker
``wk_hr_bhxh_decrease``, HR-12a ``wf_hr_bhxh_decrease`` in both tenants, HR-12b
``wf_hr_bhxh_decrease_maternity`` in long_chau), members on the old worker, a stored
template and a run of the long_chau HR-12a — is brought to the shipped state by ONE
pack-sync pass with the shipped manifest shape (``retired: hr-bhxh-decrease → hr-h6``):

* ``wk_hr_h6.<tenant>`` is "An Xử Lý BHXH" in its tenant's ``hr-operations`` unit;
* fptshop: ``wf_hr_12.fptshop`` (R-8b) and
  ``wf_hr_bhxh_decrease.fptshop`` (R-8a) are archived, never deleted;
* both tenants run WF-HR-08 and HR-12a..f (since hr-12-fptshop-tenant, #2540); in long_chau
  the HR-12a..e instances ``wf_hr_12a`` … ``wf_hr_12e`` (new ids
  since R-13, owned by ``wk_hr_h6.long_chau``; 12c / 12d / 12e have no old row); ``wf_hr_12.long_chau`` (held, R-13) and
  the old HR-12a / 12b ids are archived; the old worker's members are on ``wk_hr_h6`` of the
  SAME tenant;
* the stored template and the run of ``wf_hr_bhxh_decrease.long_chau`` stay on that archived
  row (history is never rewritten); the new ``wf_hr_12a.long_chau`` starts with no stored
  template (HR saves it again once);
* a second pass changes nothing.

The old packs are the files shipped before the change, kept verbatim as fixtures
(``fixtures/retired_packs/``, ``git show`` of the pre-change ``ci``). Synthetic people only.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from services.runtime.workers.membership_store import add_member, list_members
from services.runtime.workforce_seed import pack_sync, seed_worker_pack
from services.tests._golden_fake_engine import (
    MAINTAINER, PACKS, ROOT, install_libraries, seed_cli, workflow_row,
)

H6, OLD = "hr-h6-social-insurance", "hr-bhxh-decrease"
AEGIS = "lc-inside-hr"  # HR-12a/12b read server (spec hr-12 R-14)
OLD_WORKER, NEW_WORKER = "wk_hr_bhxh_decrease", "wk_hr_h6"
PERSONA, UNIT = "An Xử Lý BHXH", "hr-operations"
TENANTS = ("fptshop", "long_chau")
WF_A, WF_B = "wf_hr_12a", "wf_hr_12b"  # R-13 ids
WF_C, WF_D = "wf_hr_12c", "wf_hr_12d"  # new fragments of pack 1.3.0 (no old row to retire)
WF_E = "wf_hr_12e"  # new fragment of pack 1.4.0 (no old row to retire)
WF_F = "wf_hr_12f"  # new fragment of pack 1.5.0 (no old row to retire)
OLD_A, OLD_B = "wf_hr_bhxh_decrease", "wf_hr_bhxh_decrease_maternity"  # ids of the retired pack
OLD_PACKS = ROOT / "services" / "tests" / "fixtures" / "retired_packs"
LIBRARIES = ("library-ssc", "library-inside", "library-text", "library-table",
             "library-reconcile", "library-report", "library-rules", "library-long-chill")
TEMPLATE_ID, RUN_ID = "wst_00000000000000c1", "run_consolidation_c1"
MEMBERS = {t: ("user", f"hr.sub-{t}", "user") for t in TENANTS}  # synthetic subs


def _h6() -> dict:
    return json.loads((PACKS / f"{H6}.json").read_text(encoding="utf-8"))

def _old(name: str) -> dict:
    return json.loads((OLD_PACKS / name).read_text(encoding="utf-8"))


def _fetch(store, sql: str, params: tuple = ()) -> list[dict]:
    with store._conn() as conn:
        return [dict(r) for r in store._fetchall(conn, sql, params)]


def _no_trial(*_args) -> None:
    raise AssertionError("no library is in this manifest — nothing to trial")


@pytest.fixture
def db(pg_store, monkeypatch):
    from services.api import config
    from services.runtime import store as store_mod
    from services.runtime.workers import org_seed

    org_seed.seed_organisation(pg_store)  # wk_hr_h6's org_unit (hr-operations) must exist
    monkeypatch.setattr(config, "get_db_url", lambda: "postgresql://test/agentos")
    monkeypatch.setattr(store_mod, "Store", lambda: pg_store)
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", "http://gw.svc.cluster.local:8080/mcp")
    monkeypatch.delenv("AGENTOS_MCP_AEGIS_BASE_URL", raising=False)
    return pg_store


@pytest.fixture
def before(db, tmp_path):
    """The pre-change database + a pack dir / manifest of the change (H6 1.1.0 ships,
    ``hr-bhxh-decrease`` does not and is retired)."""
    install_libraries(LIBRARIES)
    seed_worker_pack(db, _old(f"{H6}-1.0.0.json"))
    seed_worker_pack(db, _old(f"{OLD}-2.4.0.json"))
    for tenant, (kind, ref, role) in MEMBERS.items():
        add_member(db, worker_id=f"{OLD_WORKER}.{tenant}", member_kind=kind, member_ref=ref,
                   role=role, granted_by="owner.sub-c1", tenant_id=tenant)
    wf = f"{OLD_A}.long_chau"
    with db._conn() as conn:
        db._exec(conn, "INSERT INTO workflow_stored_templates (template_id, tenant_id, "
                       "workflow_id, input_name, version, object_key, filename, size_bytes, "
                       "content_sha256, header_digest, uploaded_by) "
                       "VALUES (%s,%s,%s,%s,1,%s,%s,%s,%s,%s,%s)",
                 (TEMPLATE_ID, "long_chau", wf, "bhxh_template", "templates/c1.xlsx",
                  "mau-d02lt.xlsx", 10, "0" * 64, "d" * 64, "owner.sub-c1"))
        db._exec(conn, "INSERT INTO runs (run_id, tenant_id, workflow_id, worker_id, status, "
                       "initiator, inputs_json) VALUES (%s,%s,%s,%s,'succeeded',%s,%s)",
                 (RUN_ID, "long_chau", wf, f"{OLD_WORKER}.long_chau", "user:owner.sub-c1",
                  db._json({"from_date": "2026-09-01", "to_date": "2026-09-30"})))
    packs = tmp_path / "packs"
    packs.mkdir()
    shutil.copy(PACKS / f"{H6}.json", packs / f"{H6}.json")
    shipped = json.loads((PACKS / "sync" / "manifest.json").read_text(encoding="utf-8"))
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"libraries": [], "workers": [H6], "excluded": [],
                                    "retired": {OLD: shipped["retired"][OLD]}}),
                        encoding="utf-8")
    return {"store": db, "packs": packs, "manifest": manifest}


def _sync(env) -> dict[str, dict]:
    results = pack_sync.run(env["store"], mode="auto", maintainer_sub=MAINTAINER,
                            manifest_path=env["manifest"], pack_dir=env["packs"],
                            trial=_no_trial)
    return {r["pack_id"]: r for r in results}


def _workflows(store) -> dict[str, tuple[str, str]]:
    return {r["id"]: (r["worker_id"], r["status"]) for r in _fetch(
        store, "SELECT id, worker_id, status FROM workflows WHERE id LIKE 'wf_hr_%%'")}


def _members(store, worker_id: str) -> set[tuple]:
    return {(m["member_kind"], m["member_ref"], m["role"]) for m in list_members(store, worker_id)
            if not m.get("revoked_at")}


def test_the_shipped_manifest_retires_the_old_pack_into_h6():
    manifest = pack_sync.load_manifest(PACKS / "sync" / "manifest.json")
    assert manifest["retired"] == {OLD: {"worker_id": OLD_WORKER, "successor": H6}}
    assert H6 in manifest["workers"] and not (PACKS / f"{OLD}.json").exists()


@pytest.mark.usefixtures("self_hosted_llm")
def test_one_pass_consolidates_the_old_state(before):
    store = before["store"]
    old_rows = _workflows(store)  # the pre-change state
    assert old_rows["wf_hr_12.fptshop"][1] != "archived"
    assert old_rows[f"{OLD_A}.fptshop"][0] == f"{OLD_WORKER}.fptshop"

    results = _sync(before)

    # an install refusal shows here (detail). Known risk from reading pack_tables._install:
    # hr_bhxh_insurance_rate_codes was installed under pack_id 'hr-bhxh-decrease' and "a
    # name belongs to one pack" — H6 must be allowed to take over its retired pack's table
    assert results[H6]["status"] == "synced", results[H6]["detail"]
    assert (results[OLD]["status"], results[OLD]["kind"]) == ("synced", "retired"), \
        results[OLD]["detail"]
    units = {r["tenant_id"]: r["id"] for r in _fetch(
        store, "SELECT tenant_id, id FROM org_units WHERE slug = %s", (UNIT,))}
    workers = {r["worker_id"]: r for r in _fetch(
        store, "SELECT worker_id, tenant_id, status, display_name, org_unit_id FROM workers "
               "WHERE worker_id LIKE %s OR worker_id LIKE %s",
        (f"{OLD_WORKER}.%", f"{NEW_WORKER}.%"))}
    for tenant in TENANTS:
        new = workers[f"{NEW_WORKER}.{tenant}"]
        assert (new["tenant_id"], new["status"], new["display_name"]) == (
            tenant, "active", PERSONA)
        assert str(new["org_unit_id"]) == str(units[tenant])
        assert workers[f"{OLD_WORKER}.{tenant}"]["status"] == "archived"  # kept, not deleted
        assert _members(store, f"{NEW_WORKER}.{tenant}") >= {MEMBERS[tenant]}

    rows = _workflows(store)
    assert rows["wf_hr_08.fptshop"][0] == f"{NEW_WORKER}.fptshop"
    assert rows["wf_hr_08.fptshop"][1] != "archived"
    assert rows["wf_hr_12.fptshop"][1] == "archived"  # R-8b: H6 no longer installs it
    assert rows[f"{OLD_A}.fptshop"][1] == "archived"  # R-8a: the old worker's own
    for wf, tenant in [(w, t) for w in ("wf_hr_08", WF_A, WF_B, WF_C, WF_D, WF_E, WF_F)
                       for t in TENANTS]:  # hr-12-fptshop-tenant R-1/R-8: one worker each
        worker, status = rows[f"{wf}.{tenant}"]
        assert (worker, status != "archived") == (f"{NEW_WORKER}.{tenant}", True), wf
    for wf in ("wf_hr_12", OLD_A, OLD_B):  # R-13: held / renamed ⇒ archived, never deleted
        assert rows[f"{wf}.long_chau"][1] == "archived", wf
    assert {i for i, (_, s) in rows.items() if s != "archived"} == {
        f"{w}.{t}" for w in ("wf_hr_08", WF_A, WF_B, WF_C, WF_D, WF_E, WF_F) for t in TENANTS}
    versions = {r["id"]: r["version"] for r in _fetch(
        store, "SELECT w.id, v.version FROM workflows w JOIN workflow_versions v "
               "ON v.id = w.current_version_id WHERE w.id = ANY(%s)",
        ([f"{WF_A}.long_chau", f"{WF_B}.long_chau"],))}
    # The shipped pack's versions: 12a 2.4.0 → 2.5.0 / 12b → 1.2.0 (ac9db2f1, #1981),
    # 12b → 1.3.0 (d559d5e9, #2003).
    assert versions == {f"{WF_A}.long_chau": "2.5.1", f"{WF_B}.long_chau": "1.3.1"}

    [template] = _fetch(store, "SELECT workflow_id, status FROM workflow_stored_templates "
                               "WHERE template_id = %s", (TEMPLATE_ID,))
    assert template == {"workflow_id": f"{OLD_A}.long_chau", "status": "active"}
    [run] = _fetch(store, "SELECT workflow_id, worker_id, status FROM runs WHERE run_id = %s",
                   (RUN_ID,))
    assert run == {"workflow_id": f"{OLD_A}.long_chau", "worker_id": f"{OLD_WORKER}.long_chau",
                   "status": "succeeded"}  # history is never rewritten
    assert _fetch(store, "SELECT 1 FROM workflow_stored_templates WHERE workflow_id = %s",
                  (f"{WF_A}.long_chau",)) == []  # keyed by instance id: HR saves it again


@pytest.mark.usefixtures("self_hosted_llm")
def test_a_second_pass_changes_nothing(before):
    store = before["store"]
    _sync(before)
    snapshot = (_workflows(store),
                _fetch(store, "SELECT worker_id, status FROM workers ORDER BY worker_id"),
                _fetch(store, "SELECT COUNT(*) AS n FROM worker_members")[0]["n"])
    again = _sync(before)
    assert {p: r["status"] for p, r in again.items()} == {H6: "skipped", OLD: "skipped"}
    assert snapshot == (_workflows(store),
                        _fetch(store, "SELECT worker_id, status FROM workers ORDER BY worker_id"),
                        _fetch(store, "SELECT COUNT(*) AS n FROM worker_members")[0]["n"])

# ── PG: HR-12a installs into long_chau and publishes with no owner credential ──

@pytest.mark.usefixtures("self_hosted_llm")
def test_installs_into_long_chau_and_publishes_without_an_owner_credential(db, pg_conn):
    """R-14: the aegis call carries the requester's token (``user``), so no owner PAT gates
    publish; the seeded server row is the aegis one at the kind mock URL. Consolidation
    R-3: fptshop gets no HR-12a instance."""
    install_libraries(LIBRARIES)
    assert seed_cli(["--pack", H6]) == 0  # the canonical install path
    with pg_conn.cursor() as cur:
        cur.execute("SELECT id FROM workflows WHERE id = %s", (f"{WF_A}.fptshop",))
        assert cur.fetchone() is not None
    for tenant in ("long_chau",):
        with pg_conn.cursor() as cur:
            cur.execute("SELECT transport, token_strategy, base_url FROM mcp_servers "
                        "WHERE tenant_id = %s AND server_key = %s", (tenant, AEGIS))
            row = dict(cur.fetchone())
        assert row == {"transport": "aegis", "token_strategy": "user", "base_url":
                       f"http://mcp-mock-{AEGIS}.agentos.svc.cluster.local:8000/mcp/{AEGIS}"}
        wf_id = f"{WF_A}.{tenant}"
        # this test binds no owner credential: the install's own publish door (loader
        # ``set_published``, every hook incl. mcp_credential) already published it
        assert workflow_row(pg_conn, wf_id)["status"] == "published"
