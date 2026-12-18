"""W7 "Xuất dữ liệu" pack — SR-06.1 / SR-07.1 / SR-08.1 as a coordination flow (#2613, spec
ams-sr-data-export Phase 1; replaces the factory Stage 1 self-export pilot).

Pinned (red when the property is broken):
  * the finished pack lints clean (the RAI item supplied as in CI; only the RAI record of the
    new pack_version may be missing until A signs it, T-9);
  * the three generated draft workflows are held back (``deploy: false``) and replaced by the
    hand-written fragments of the same id, 2.0.1, all requesting publish;
  * R-2 — SR-06.1 installs only in fptshop, SR-07.1 / SR-08.1 only in long_chau (PG, after the
    W1 table ams_monitors it reads); publish refuses until the owner binds the Jira read
    credentials, then publishes.
The flow itself is pinned in test_ams_2613_w7_flow.py; the goldens in test_ams_2613_golden.py.
"""
from __future__ import annotations

import json
import sys

import pytest

from services.tests._golden_fake_engine import (
    PACKS, ROOT, bind_owner_credentials, install_libraries, publish, seed_cli, set_header_names,
    workflow_row,
)

PACK_ID = "ams-w7-data-export"
PACK_FILE = f"{PACK_ID}.json"
OVERLAY = PACKS / "authoring" / PACK_FILE
RESULT = "wf_ams_sr_data_export_mail_result"  # #2830
ALL = ("wf_ams_sr_06_1", "wf_ams_sr_07_1", "wf_ams_sr_08_1")
SCOPE = {"wf_ams_sr_06_1": {"fptshop"}, "wf_ams_sr_07_1": {"long_chau"},
         "wf_ams_sr_08_1": {"long_chau"}}
RAI_FIXTURE = ROOT / "services" / "tests" / "fixtures" / "pack_lint" / "rai-checklist.json"
TENANTS = ("fptshop", "long_chau")

sys.path.insert(0, str(ROOT / "scripts"))


def _pack() -> dict:
    return json.loads((PACKS / PACK_FILE).read_text(encoding="utf-8"))


# ── offline ──────────────────────────────────────────────────────────────────


def test_the_pack_lints_clean_but_for_the_rai_record_of_its_new_version():
    import pack_lint
    from _pack_lint_context import build_context

    assert pack_lint.main([str(PACKS / PACK_FILE), "--rai-checklist", str(RAI_FIXTURE)]) == 0
    found = pack_lint.lint_pack(_pack(), build_context(library_paths=[PACKS / PACK_FILE]))
    assert [f.check for f in found if f.check != "rai"] == []  # A signs 1.1.0 (T-9)


def test_the_drafts_are_held_back_and_the_fragments_replace_them():
    overlay = json.loads(OVERLAY.read_text(encoding="utf-8"))
    assert overlay["workflows"] == {wf: {"deploy": False} for wf in ALL}
    assert overlay["include_workflows"] == [*ALL, RESULT]
    assert [w["id"] for w in _pack()["workflows"]] == [*ALL, RESULT]
    assert [w["version"] for w in _sr()] == ["5.4.0", "4.5.0", "4.5.0"]  # #3316 (> dev 5.3.0 / 4.4.0); #3309 (> Portal 5.2.0 / 4.3.0 on dev); #3259; #3205; #3179/#3180 (> Portal 3.0.0 / 2.8.0 on dev); #3160 (> Portal 2.11.0 on dev); #3149; #3133; #3082; #3046, #3047 (#3040: SR-06.1)
    assert {w["status"] for w in _sr()} == {"published"}
    assert (_result()["version"], _result()["status"]) == ("3.0.0", "published")  # #3205 (> Portal 2.2.0); #3179 (> Portal 1.6.0); #3149, #3045, #3047
    assert _pack()["pack_version"] == "1.11.0"  # #3205; #3179/#3180; #3149, #3045, #3047, #3133

def test_the_result_flow_takes_exactly_the_mail_hand_off_inputs():
    # #2830 R-6: the 7 inputs of wf_mail_track_replies' hand-off, as the platform test target
    mail = json.loads((PACKS / "mail-worker.json").read_text(encoding="utf-8"))
    target = next(w for w in mail["workflows"] if w["id"] == "wf_mail_test_result")
    assert _result()["definition"]["inputs"] == target["definition"]["inputs"]
    assert _result()["triggers"] == []  # started only by the hand-off


def _sr() -> list[dict]:
    return [w for w in _pack()["workflows"] if w["id"] in ALL]

def _result() -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == RESULT)

def test_the_ticket_envelope_is_the_only_required_input():
    for wf in _sr():
        required = [i["name"] for i in wf["definition"]["inputs"] if i.get("required")]
        assert required == ["issue_key", "project_key", "issue_type"], wf["id"]
        monitor = next(i for i in wf["definition"]["inputs"] if i["name"] == "monitor")
        assert monitor.get("handoff_only") is True  # chat never asks: no Monitor ⇒ review (R-16)


def test_every_input_w1_01_hands_over_is_declared():
    w1 = json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text(encoding="utf-8"))
    w101 = next(w for w in w1["workflows"] if w["id"] == "wf_ams_w1_01")
    dispatch = next(s for s in w101["definition"]["steps"] if s["id"] == "s07c_action")
    keys = set(dispatch["params"]["handoff_inputs"])
    for wf in _sr():
        assert wf["id"] in dispatch["params"]["allowed_targets"]
        assert keys - {i["name"] for i in wf["definition"]["inputs"]} == set(), wf["id"]


def test_personal_data_is_declared_including_the_template_image_text():
    # review pass 2 (P3): the full OCR text of a template image (customer columns, sample rows)
    # stays in the ib_image_ocr / ib_template outputs, so the class is declared
    for wf in _sr():
        assert wf["data_classes"] == ["customer_personal_data", "employee_identifier",
                                      "employee_personal_data", "ticket", "ticket_attachment"]


# ── PG: install per tenant scope → publish refused → bind → published ────────


@pytest.fixture
def db(pg_store, monkeypatch):
    from services.api import config
    from services.runtime import store as store_mod

    monkeypatch.setattr(config, "get_db_url", lambda: "postgresql://test/agentos")
    monkeypatch.setattr(store_mod, "Store", lambda: pg_store)
    # Operator config: v2 servers get the ONE MCP gateway URL (writers._server_base_url).
    monkeypatch.setenv("AGENTOS_MCP_GATEWAY_URL", "http://gw.svc.cluster.local:8080/mcp")
    # Operator config: the vision tier (template / confirm image OCR) on a self-hosted endpoint —
    # publish refuses a personal-data workflow whose model step is not (the gate this pack meets).
    monkeypatch.setenv("LLM_PROVIDER_VISION", "openai_compat")
    monkeypatch.setenv("LLM_BASE_URL_VISION", "http://vision.test/v1")
    # #2613 option b: W7 extracts the "rule lấy data" itself (ams_use_case_detect, tier auto ⇒
    # the text tiers), so those tiers must be self-hosted too for the data-class publish gate.
    for tier in ("LIGHT", "STANDARD", "HEAVY", "DECISION"):
        monkeypatch.setenv(f"LLM_PROVIDER_{tier}", "openai_compat")
        monkeypatch.setenv(f"LLM_BASE_URL_{tier}", "http://llm.test/v1")
    return pg_store


@pytest.fixture
def vault():
    from services.tests.conftest import TestSessionVault

    return TestSessionVault()


def _install_w1_tables(store) -> None:
    """The W1 tables W7 reads (``external_tables``, one table one owning pack — review P1-1:
    ``ams_monitors``), as installing W1 first writes them, under W1's pack id."""
    from services.runtime.workforce_seed.pack_tables import install_tables

    w1 = json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text(encoding="utf-8"))
    external = set(json.loads((PACKS / "authoring" / "blocks" / "ams_data_export.json")
                              .read_text(encoding="utf-8"))["external_tables"])
    tables = [t for t in w1["tables"] if t["name"] in external]
    assert {t["name"] for t in tables} == external
    with store._conn() as conn:  # noqa: SLF001
        for tenant in TENANTS:
            install_tables(store, conn, {"pack_id": w1["pack_id"], "tables": tables}, tenant)
        conn.commit()


def test_installs_per_tenant_scope_and_publishes_only_once_bound(db, pg_conn, vault):
    from services.runtime.workflow_versions import PublishRefused

    from services.runtime.workforce_seed import pack_v2

    install_libraries(("library-ams-intake", "library-atlassian-aegis", "library-inside",
                       "library-table", "library-text", "library-workflow"))
    _install_w1_tables(db)
    owner = _pack()["worker"]["owner_sub"]
    assert seed_cli(["--pack", PACK_ID]) == 0  # the canonical install path
    for tenant in TENANTS:
        set_header_names(pg_conn, tenant, [s["server_key"] for s in _pack()["mcp_servers"]])
        scoped = [wf for wf in ALL if tenant in pack_v2.workflow_scope(_pack(), wf)]
        assert set(scoped) == {wf for wf in ALL if tenant in SCOPE[wf]}
        for wf in ALL:
            if wf not in scoped:
                assert pg_conn.execute("SELECT 1 FROM workflows WHERE id = %s",
                                       (f"{wf}.{tenant}",)).fetchone() is None
        for wf in scoped:
            wf_id = f"{wf}.{tenant}"
            assert workflow_row(pg_conn, wf_id)["status"] == "tested"
            with pytest.raises(PublishRefused) as exc:
                publish(pg_conn, wf_id, tenant, owner)
            pg_conn.rollback()
            assert exc.value.reason == "mcp_credential"
            assert bind_owner_credentials(pg_conn, vault, tenant=tenant, workflow_id=wf_id,
                                          owner=owner) >= 3  # ticket + sheet + image reads
            publish(pg_conn, wf_id, tenant, owner)
            assert workflow_row(pg_conn, wf_id)["status"] == "published"
