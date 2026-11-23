"""spec hr-07b-econtract-signing-reminder R-21 / AD-16 — a worker pack declares its web portals.

Pinned (red when the rule is reverted):
  * offline (``pack_portals.check_portals``, run by ``pack_files._validate_document`` and the
    finisher): exactly the allowed keys, a catalog slug, an https ``login_url`` with a host,
    a non-empty compiling ``success_pattern`` (the ONE write-path validator), no slug and no
    host twice; a bad entry makes ``load``/``pack_lint`` fail loud;
  * the install decision (``seed_portals`` on a recording store): absent ⇒ INSERT; same
    host + same values ⇒ nothing; same host + other values ⇒ UPDATE (``entities`` only when
    declared); another host, or the host owned by another slug ⇒ refused before any write;
  * ``--finish`` copies the authored ``pack.portals`` as-is (and refuses a bad one); the HR
    pack declares eContract at ``/app/`` and the shipped file is a fresh finish;
  * ``pack_sync`` sees a changed ``portals`` (the fingerprint hashes the document);
  * PG (``test_pg_*``, need the EKS PG Job): insert + idempotent re-run, same-host update +
    one audit, another host refused with the old row and the whole instance kept out,
    a host owned by another slug refused.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest

from services.runtime.workforce_seed.pack_portals import (
    UPSERT_EVENT, audit_portal_writes, check_portals, seed_portals,
)

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services" / "runtime" / "workforce_seed" / "packs"
HR_STEM = "hr-h5-labor-contract-review"
ECONTRACT = {"source_system": "econtract_fpt_com", "display_name": "eContract FPT",
             "login_url": "https://econtract.fpt.com/app/",
             "success_pattern": r"econtract\.fpt\.com/app/(?!login)"}


def _portal(**over) -> dict:
    out = {**ECONTRACT, **over}
    return {k: v for k, v in out.items() if v is not None}


# ── offline validation ──────────────────────────────────────────────────────


def test_a_valid_entry_is_returned_with_its_canonical_host():
    [entry] = check_portals([_portal(entities=["HNI"])], "p")
    assert entry["host"] == "econtract.fpt.com"
    assert entry["success_pattern"] == ECONTRACT["success_pattern"]
    assert entry["entities"] == ["HNI"]
    assert check_portals(None, "p") == []


INVALID = {
    "http_login_url": ([_portal(login_url="http://econtract.fpt.com/app/")], "https"),
    "login_url_without_host": ([_portal(login_url="https:///app/")], "https"),
    "uncompilable_pattern": ([_portal(success_pattern="econtract(")], "not a valid regex"),
    "empty_pattern": ([_portal(success_pattern="  ")], "non-empty regex"),
    "slug_uppercase": ([_portal(source_system="Econtract_FPT")], "catalog slug"),
    "slug_hyphen": ([_portal(source_system="econtract-fpt")], "catalog slug"),
    "slug_padded": ([_portal(source_system=" econtract_fpt_com")], "catalog slug"),
    "empty_display_name": ([_portal(display_name=" ")], "display_name"),
    "unknown_key": ([_portal(base_url="https://x.vn")], "unknown \\['base_url'\\]"),
    "missing_key": ([{k: v for k, v in ECONTRACT.items() if k != "success_pattern"}],
                    "missing \\['success_pattern'\\]"),
    "bad_entities": ([_portal(entities=["HNI", ""])], "entities"),
    "not_a_list": (ECONTRACT, "must be a list"),
    "entry_not_object": (["econtract_fpt_com"], "must be an object"),
    "duplicate_slug": ([_portal(), _portal(login_url="https://other.fpt.com/")],
                       "source_system \\['econtract_fpt_com'\\]"),
    # www. is the same portal (canonical_portal_host), so a second slug cannot claim it
    "duplicate_host": ([_portal(), _portal(source_system="econtract_2",
                                           login_url="https://www.econtract.fpt.com/x")],
                       "host \\['econtract.fpt.com'\\]"),
}


@pytest.mark.parametrize("case", sorted(INVALID))
def test_a_bad_portal_declaration_is_refused(case):
    portals, match = INVALID[case]
    with pytest.raises(ValueError, match=match):
        check_portals(copy.deepcopy(portals), "p")


def test_the_refusal_takes_the_callers_error_type():
    class Boom(Exception):
        pass

    with pytest.raises(Boom, match="https"):
        check_portals([_portal(login_url="http://x.vn/")], "p", Boom)


def _hr_pack() -> dict:
    return json.loads((PACKS / f"{HR_STEM}.json").read_text(encoding="utf-8"))


def test_the_loader_validation_refuses_a_bad_portal_offline():
    from services.runtime.workforce_seed.pack_files import (
        PackValidationError, _validate_document,
    )

    pack = _hr_pack()
    _validate_document(copy.deepcopy(pack), "hr")  # the shipped declaration passes
    pack["portals"][0]["login_url"] = "http://econtract.fpt.com/app/"
    with pytest.raises(PackValidationError, match="portals\\[0\\].login_url"):
        _validate_document(pack, "hr")


# ── the install decision, on a recording store (no DB) ──────────────────────


class _Store:
    """Just the ``store`` surface ``seed_portals`` uses: a canned catalog + recorded SQL."""

    def __init__(self, rows: list[dict]):
        self.rows, self.sql, self.audits = rows, [], []

    def _fetchall(self, conn, sql, params):
        assert "WHERE tenant_id = ?" in sql and params == ("t1",)
        return [dict(r) for r in self.rows]

    def _exec(self, conn, sql, params):
        self.sql.append((sql.split()[0], params))

    @staticmethod
    def _json(value):
        return json.dumps(value)

    def audit(self, **kwargs):
        self.audits.append(kwargs)


def _seed(rows: list[dict], *portals: dict):
    store = _Store(rows)
    pack = {"pack_id": "p1", "portals": list(portals) or [_portal()]}
    return store, seed_portals(store, None, pack, "t1")


def _row(**over) -> dict:
    return {**ECONTRACT, "entities": [], **over}


def test_an_absent_portal_is_inserted():
    store, (count, written) = _seed([])
    assert count == 1 and [verb for verb, _ in store.sql] == ["INSERT"]
    assert store.sql[0][1][:5] == ("econtract_fpt_com", "t1", "eContract FPT",
                                   ECONTRACT["login_url"], ECONTRACT["success_pattern"])
    assert written == [{"source_system": "econtract_fpt_com",
                        "login_url": ECONTRACT["login_url"], "pack_id": "p1"}]
    audit_portal_writes(store, "t1", written)
    assert store.audits == [{"event_type": UPSERT_EVENT, "actor": "seed", "tenant_id": "t1",
                             "payload": written[0]}]


def test_the_same_portal_is_left_alone():
    store, (count, written) = _seed([_row(entities=["HNI"])])
    assert (count, written, store.sql) == (1, [], [])


def test_the_same_host_takes_the_packs_values_and_keeps_undeclared_entities():
    store, (_, written) = _seed([_row(login_url="https://econtract.fpt.com/app/login",
                                      display_name="eContract", entities=["HNI"])])
    assert [verb for verb, _ in store.sql] == ["UPDATE"]
    params = store.sql[0][1]
    assert params[:3] == ("eContract FPT", ECONTRACT["login_url"], ECONTRACT["success_pattern"])
    assert params[3] is None  # entities not declared ⇒ COALESCE keeps the row's
    assert [w["source_system"] for w in written] == ["econtract_fpt_com"]


def test_declared_entities_are_part_of_the_comparison():
    store, (_, written) = _seed([_row(entities=["HNI"])], _portal(entities=["HCM"]))
    assert store.sql[0][1][3] == json.dumps(["HCM"]) and len(written) == 1


@pytest.mark.parametrize("rows, match", [
    ([_row(login_url="https://other.fpt.com/app/")], "another host"),
    ([_row(source_system="econtract_manual")], "already belongs to portal 'econtract_manual'"),
])
def test_a_portal_the_pack_cannot_own_is_refused_before_any_write(rows, match):
    store = _Store(rows)
    with pytest.raises(ValueError, match=match):
        seed_portals(store, None, {"pack_id": "p1", "portals": [_portal()]}, "t1")
    assert store.sql == []


def test_a_pack_without_portals_reads_nothing():
    store = _Store([])
    store._fetchall = None  # any read would raise
    assert seed_portals(store, None, {"pack_id": "p1"}, "t1") == (0, [])


# ── finisher + the shipped HR pack ──────────────────────────────────────────


def _fin():
    import sys

    if str(ROOT / "scripts") not in sys.path:
        sys.path.insert(0, str(ROOT / "scripts"))
    import _pack_from_template_finish as fin

    return fin


def _finish_hr(overlay: dict) -> dict:
    fin = _fin()
    from _pack_from_template_build import _level, load_library
    from _pack_from_template_source import CATALOG

    draft = json.loads((PACKS / "drafts" / f"{HR_STEM}.json").read_text(encoding="utf-8"))
    return fin.finish(draft, overlay, load_library(PACKS),
                      lambda s, t: _level(CATALOG.TOOL_LEVEL[(s, t)]), HR_STEM)


def _hr_overlay() -> dict:
    return json.loads((PACKS / "authoring" / f"{HR_STEM}.json").read_text(encoding="utf-8"))


def test_the_finisher_copies_the_authored_portals_as_is():
    overlay = _hr_overlay()
    assert _finish_hr(copy.deepcopy(overlay))["portals"] == overlay["pack"]["portals"]
    del overlay["pack"]["portals"]
    assert "portals" not in _finish_hr(overlay)


def test_the_finisher_refuses_a_bad_portal():
    overlay = _hr_overlay()
    overlay["pack"]["portals"][0]["success_pattern"] = "("
    with pytest.raises(_fin().FinishError, match="success_pattern"):
        _finish_hr(overlay)


def test_the_hr_pack_declares_econtract_at_app_and_is_a_fresh_finish():
    from services.tests._dwf_finish_support import _finished

    shipped = (PACKS / f"{HR_STEM}.json").read_text(encoding="utf-8")
    assert _finished()[HR_STEM] == shipped
    [portal] = json.loads(shipped)["portals"]
    assert portal == ECONTRACT
    pattern = re.compile(portal["success_pattern"])
    assert pattern.search("https://econtract.fpt.com/app/")
    assert pattern.search("https://econtract.fpt.com/app/contracts")
    assert not pattern.search("https://econtract.fpt.com/app/login")


def test_pack_sync_sees_a_changed_portal():
    from services.runtime.workforce_seed.pack_sync import fingerprint_document

    pack = _hr_pack()
    changed = copy.deepcopy(pack)
    changed["portals"][0]["login_url"] = "https://econtract.fpt.com/app/home"
    assert fingerprint_document(pack) != fingerprint_document(changed)


# ── PG: the real install (EKS PG Job; deselected offline by ``-k "not pg_"``) ──

TENANT = "t_portal"


@pytest.fixture
def pg_seed_store(pg_store, monkeypatch):
    from services.runtime.tools import mcp_policy
    from services.runtime.tools.mcp_schema_ddl import apply_to

    monkeypatch.delenv("AGENTOS_MCP_AEGIS_BASE_URL", raising=False)
    with pg_store._conn() as conn:
        apply_to(conn)
    mcp_policy.invalidate_policy_cache()
    return pg_store


def _leave_pack(*portals: dict) -> dict:
    from services.runtime.workforce_seed import load_pack

    pack = copy.deepcopy(load_pack("hr-leave-request"))
    pack["portals"] = [copy.deepcopy(p) for p in portals] or [_portal()]
    return pack


def _catalog_rows(store) -> dict[str, dict]:
    with store._conn() as conn:
        rows = store._fetchall(conn, "SELECT source_system, display_name, login_url, "
                               "success_pattern, created_by, entities FROM portal_catalog "
                               "WHERE tenant_id = ?", (TENANT,))
    return {r["source_system"]: dict(r) for r in rows}


def _portal_audits(store) -> list[dict]:
    with store._conn() as conn:
        rows = store._fetchall(conn, "SELECT payload_json FROM audit_events "
                               "WHERE event_type = ? AND tenant_id = ?", (UPSERT_EVENT, TENANT))
    return [json.loads(r["payload_json"]) if isinstance(r["payload_json"], str)
            else r["payload_json"] for r in rows]


def _insert_row(store, **over) -> None:
    row = {**_row(display_name="eContract", login_url="https://econtract.fpt.com/app/login",
                  success_pattern="dashboard", entities=["HNI"]), **over}
    with store._conn() as conn:
        store._exec(conn, "INSERT INTO portal_catalog (source_system, tenant_id, display_name, "
                    "login_url, success_pattern, created_by, entities) "
                    "VALUES (?,?,?,?,?,'someone',?::jsonb)",
                    (row["source_system"], TENANT, row["display_name"], row["login_url"],
                     row["success_pattern"], json.dumps(row["entities"])))
        conn.commit()


def _tenant_workers(store) -> int:
    with store._conn() as conn:
        return len(store._fetchall(conn, "SELECT worker_id FROM workers WHERE tenant_id = ?",
                                   (TENANT,)))


def test_pg_install_inserts_the_portal_and_a_rerun_writes_nothing(pg_seed_store):
    from services.runtime.workforce_seed import seed_worker_pack

    summary = seed_worker_pack(pg_seed_store, _leave_pack(), tenant_id=TENANT)
    assert summary["portals"] == 1
    row = _catalog_rows(pg_seed_store)["econtract_fpt_com"]
    assert (row["login_url"], row["success_pattern"], row["created_by"]) == (
        ECONTRACT["login_url"], ECONTRACT["success_pattern"], "seed")
    assert _portal_audits(pg_seed_store) == [{"source_system": "econtract_fpt_com",
                                              "login_url": ECONTRACT["login_url"],
                                              "pack_id": "hr-leave-request"}]
    seed_worker_pack(pg_seed_store, _leave_pack(), tenant_id=TENANT)
    assert _catalog_rows(pg_seed_store)["econtract_fpt_com"] == row
    assert len(_portal_audits(pg_seed_store)) == 1


def test_pg_same_host_row_is_updated_by_the_pack_and_audited(pg_seed_store):
    from services.runtime.workforce_seed import seed_worker_pack

    _insert_row(pg_seed_store)
    seed_worker_pack(pg_seed_store, _leave_pack(), tenant_id=TENANT)
    row = _catalog_rows(pg_seed_store)["econtract_fpt_com"]
    assert (row["display_name"], row["login_url"], row["success_pattern"]) == (
        "eContract FPT", ECONTRACT["login_url"], ECONTRACT["success_pattern"])
    assert row["created_by"] == "someone" and row["entities"] == ["HNI"]  # not declared
    assert len(_portal_audits(pg_seed_store)) == 1


@pytest.mark.parametrize("existing", [
    {"login_url": "https://other.fpt.com/app/"},  # same slug, another host
    {"source_system": "econtract_manual"},  # the host belongs to another slug
])
def test_pg_a_portal_the_pack_cannot_own_keeps_the_row_and_installs_nothing(pg_seed_store,
                                                                           existing):
    from services.runtime.workforce_seed import PackValidationError, seed_worker_pack

    _insert_row(pg_seed_store, **existing)
    before = _catalog_rows(pg_seed_store)
    with pytest.raises(PackValidationError, match="portal 'econtract_fpt_com'"):
        seed_worker_pack(pg_seed_store, _leave_pack(), tenant_id=TENANT)
    assert _catalog_rows(pg_seed_store) == before
    assert _portal_audits(pg_seed_store) == []
    assert _tenant_workers(pg_seed_store) == 0  # the instance transaction rolled back
