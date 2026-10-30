"""spec kb-learning-loop R-4 / T-4: conflict re-evaluation after a gate-rules change.

Ports the 2026-10-29 one-off (``kb_close_fake_conflicts``: 101 closed, 61 restored on CI)
into product code and pins it:

* the dry-run writes nothing but its stored report, and classifies exactly like
  ``fact_normalize.rescan_conflicts`` (one predicate);
* apply closes the fake conflicts, restores only the facts the gate demoted for them,
  journals each restore as the human, leaves real conflicts open; applying twice is
  idempotent and a fresh plan afterwards finds nothing to do;
* the keyed-conflict guard rolls back a conflict whose restores would form a NEW conflict
  under the registry key (red when the guard is removed);
* the API is ``kb.admin``-only, stale plans are refused, and the daily job plans only
  when the rules version changed.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api._kb_db import kb_connection
from services.api.app import app
from services.api.auth import make_dev_token
from services.runtime.activities import kb_lifecycle as job
from services.runtime.knowledge import fact_conflict_reconcile as rec
from services.runtime.knowledge import fact_normalize as fn
from services.runtime.knowledge import faq_gen, faq_publish
from services.tests.test_kb_faq_gate import TENANT, _ingest, _scope, _sections

#: finance.lead → kb.admin; finance.approver → kb.read only (see test_kb_faq_routes).
ADMIN = "finance.lead"
READER = "finance.approver"


def _md(value: str) -> str:
    return f"Quy định thưởng.\n\nĐiều 1. Mức thưởng\nMức thưởng mỗi đơn là {value}.\n"


def _gate_fact(conn, doc: int, attribute: str, value: str):
    sec = _sections(conn, doc)[-1]
    proposals = faq_gen.DerivedProposals(facts=(faq_gen.FactProposal(
        section_ord=int(sec.ord), attribute=attribute, value=value, value_type="text",
        evidence_span=f"Mức thưởng mỗi đơn là {value}."),))
    report = faq_publish.publish_derived(conn, TENANT, doc, proposals, actor="test")
    conn.commit()
    return report


def _code(conn, doc: int, code: str) -> None:
    with conn.cursor() as cur:
        cur.execute("UPDATE kb_document SET doc_code = %s WHERE id = %s", (code, doc))
    conn.commit()


def _pair(conn, attribute: str, va: str, vb: str, tag: str):
    """The OLD gate filed a conflict: doc B was in doc A's lineage at publish time."""
    scope = _scope(conn)
    a = _ingest(conn, markdown=_md(va), scope_ids=[scope], code=f"QD-{tag}-A", title=f"{tag} A")
    fa = _gate_fact(conn, a, attribute, va).published_fact_ids[0]
    b = _ingest(conn, markdown=_md(vb), scope_ids=[scope], code=f"QD-{tag}-B", title=f"{tag} B")
    _code(conn, b, f"QD-{tag}-A")
    report = _gate_fact(conn, b, attribute, vb)
    assert report.conflict_ids and report.rejected_fact_ids, report.as_dict()
    return a, b, fa, report.rejected_fact_ids[0], report.conflict_ids[0]


def _status(conn, table: str, ident: int) -> str:
    with conn.cursor() as cur:
        cur.execute(f"SELECT status FROM {table} WHERE id = %s", (ident,))  # noqa: S608 - fixed names
        return cur.fetchone()["status"]


def _count(conn, sql: str, params=()) -> int:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return int(cur.fetchone()["n"])


def _world(conn) -> dict[str, int]:
    """1 fake (different_subject), 1 real, 1 fake-by-class whose values truly disagree."""
    _, fb_doc, f1a, f1b, c1 = _pair(conn, "ngay_hieu_luc", "01/01/2026", "01/02/2026", "FK")
    _code(conn, fb_doc, "QD-FK-B")  # unrelated now (the old category/attr-name rule)
    _, _, r_a, r_b, c2 = _pair(conn, "muc_phu_cap", "50.000 đồng", "80.000 đồng", "RL")
    _, _, u_a, u_b, c3 = _pair(conn, "muc_thuong", "12 đồng", "20 đồng", "UM")
    return {"f1a": f1a, "f1b": f1b, "c1": c1, "r_a": r_a, "r_b": r_b, "c2": c2,
            "u_a": u_a, "u_b": u_b, "c3": c3}


# ── service ─────────────────────────────────────────────────────────────────


def test_plan_writes_nothing_and_classifies_like_the_rescan(pg_conn):
    w = _world(pg_conn)
    rescan = fn.rescan_conflicts(pg_conn, TENANT).as_dict()
    plan = rec.plan(pg_conn, TENANT, actor="kb.admin.a")
    pg_conn.commit()
    counts = plan["counts"]
    assert (counts["fake"], counts["real_left_open"]) == (rescan["fake"], rescan["real"])
    assert counts["closed"] == 2 and counts["restored_facts"] == 2, plan
    assert plan["real_conflict_ids"] == [w["c2"]] and plan["stale"] is False
    assert plan["applied"] is None and plan["mode"] == "dry_run"
    by_id = {i["conflict_id"]: i for i in plan["items"]}
    assert sorted(by_id[w["c1"]]["restored_fact_ids"]) == sorted([w["f1a"], w["f1b"]])
    assert {s["reason"] for s in by_id[w["c3"]]["skipped"]} == {"sides_really_conflict"}
    # dry-run: nothing changed, nothing journalled
    assert _status(pg_conn, "kb_conflict", w["c1"]) == "open"
    assert _status(pg_conn, "kb_fact", w["f1a"]) == "retracted"
    assert _count(pg_conn, "SELECT count(*) n FROM kb_gate_log WHERE decision = 'restored'") == 0
    assert rec.latest_plan(pg_conn, TENANT)["plan_id"] == plan["plan_id"]


def test_apply_closes_restores_journals_and_is_idempotent(pg_conn):
    w = _world(pg_conn)
    plan = rec.plan(pg_conn, TENANT, actor="kb.admin.a")
    pg_conn.commit()
    result = rec.apply(pg_conn, TENANT, plan["plan_id"], actor="kb.admin.b")
    pg_conn.commit()
    assert result["counts"] == plan["counts"] and result["already_applied"] is False
    assert _status(pg_conn, "kb_conflict", w["c1"]) == "resolved"
    assert _status(pg_conn, "kb_conflict", w["c3"]) == "resolved"
    assert _status(pg_conn, "kb_conflict", w["c2"]) == "open"  # real stays open
    assert _status(pg_conn, "kb_fact", w["f1a"]) == "published"
    assert _status(pg_conn, "kb_fact", w["f1b"]) == "published"
    assert _status(pg_conn, "kb_fact", w["r_a"]) == "retracted"
    assert _status(pg_conn, "kb_fact", w["u_a"]) == "retracted"
    assert _status(pg_conn, "kb_fact", w["u_b"]) == "rejected"
    assert _count(pg_conn, "SELECT count(*) n FROM kb_gate_log WHERE decision = 'restored' "
                           "AND actor = 'kb.admin.b'") == 2
    assert _count(pg_conn, "SELECT count(*) n FROM kb_conflict WHERE resolved_by = "
                           "'kb.admin.b'") == 2
    assert _count(pg_conn, "SELECT count(*) n FROM kb_applicability WHERE subject_kind = "
                           "'fact' AND subject_id = %s AND status = 'active'", (w["f1b"],)) == 1
    again = rec.apply(pg_conn, TENANT, plan["plan_id"], actor="kb.admin.b")
    pg_conn.commit()
    assert again["already_applied"] is True and again["apply_id"] == result["apply_id"]
    assert _count(pg_conn, "SELECT count(*) n FROM kb_gate_log WHERE decision = 'restored'") == 2
    assert rec.get_plan(pg_conn, TENANT, plan["plan_id"])["applied"]["actor"] == "kb.admin.b"
    fresh = rec.plan(pg_conn, TENANT, actor="kb.admin.a")
    assert fresh["counts"]["closed"] == 0 and fresh["counts"]["real_left_open"] == 1


def test_apply_reverifies_each_conflict_of_the_plan(pg_conn):
    w = _world(pg_conn)
    plan = rec.plan(pg_conn, TENANT, actor="a")
    with pg_conn.cursor() as cur:  # an admin closed one by hand meanwhile
        cur.execute("UPDATE kb_conflict SET status = 'resolved', resolved_by = 'x', "
                    "resolved_at = NOW() WHERE id = %s", (w["c1"],))
    pg_conn.commit()
    result = rec.apply(pg_conn, TENANT, plan["plan_id"], actor="b")
    outcome = {i["conflict_id"]: i["outcome"] for i in result["items"]}
    assert outcome[w["c1"]] == rec.OUTCOME_NOT_OPEN
    assert _status(pg_conn, "kb_fact", w["f1a"]) == "retracted"  # nothing restored for it


def test_stale_plans_are_refused(pg_conn, monkeypatch):
    _world(pg_conn)
    first = rec.plan(pg_conn, TENANT, actor="a")
    second = rec.plan(pg_conn, TENANT, actor="a")
    pg_conn.commit()
    with pytest.raises(rec.PlanStale):
        rec.apply(pg_conn, TENANT, first["plan_id"], actor="b")
    monkeypatch.setattr(rec, "rules_version", lambda: "v-next+000000000000")
    with pytest.raises(rec.PlanStale):
        rec.apply(pg_conn, TENANT, second["plan_id"], actor="b")
    with pytest.raises(rec.PlanNotFound):
        rec.apply(pg_conn, TENANT, 987654321, actor="b")


def test_restore_that_forms_a_new_keyed_conflict_is_rolled_back(pg_conn):
    """``ngay_ap_dung`` and ``ngay_hieu_luc`` map to ONE registry key: restoring the fake
    conflict's facts would put two different dates of one lineage under that key. The raw
    attribute check (condition 4) cannot see it; the keyed guard must."""
    a_doc, b_doc, fa, fb, conflict = _pair(pg_conn, "ngay_ap_dung", "01/01/2026",
                                           "01/02/2026", "KY")
    _code(pg_conn, b_doc, "QD-KY-B")  # the conflict is fake now (different_subject)
    scope = _scope(pg_conn)
    c_doc = _ingest(pg_conn, markdown=_md("01/03/2026"), scope_ids=[scope], code="QD-KY-C",
                    title="KY C")
    published = _gate_fact(pg_conn, c_doc, "ngay_hieu_luc", "01/03/2026").published_fact_ids
    assert published
    _code(pg_conn, c_doc, "QD-KY-A")  # C is in A's lineage, under the other raw name
    keyed_before = rec.keyed_conflict_count(pg_conn, TENANT)
    plan = rec.plan(pg_conn, TENANT, actor="a")
    item = {i["conflict_id"]: i for i in plan["items"]}[conflict]
    assert item["outcome"] == rec.OUTCOME_ROLLED_BACK, item
    assert plan["counts"]["rolled_back"] == 1 and plan["counts"]["restored_facts"] == 0
    rec.apply(pg_conn, TENANT, plan["plan_id"], actor="b")
    pg_conn.commit()
    assert _status(pg_conn, "kb_conflict", conflict) == "open"
    assert _status(pg_conn, "kb_fact", fa) == "retracted"
    assert _status(pg_conn, "kb_fact", fb) == "rejected"
    assert rec.keyed_conflict_count(pg_conn, TENANT) == keyed_before
    assert a_doc != c_doc


def test_rules_version_tracks_the_gate_version(monkeypatch):
    rec.rules_version.cache_clear()
    try:
        base = rec.rules_version()
        monkeypatch.setenv("AGENTOS_KB_GATE_VERSION", "v-test-next")
        rec.rules_version.cache_clear()
        assert rec.rules_version() != base and rec.rules_version().startswith("v-test-next+")
    finally:
        monkeypatch.delenv("AGENTOS_KB_GATE_VERSION", raising=False)
        rec.rules_version.cache_clear()


# ── daily job ───────────────────────────────────────────────────────────────


def test_daily_job_plans_only_when_the_rules_changed(monkeypatch):
    monkeypatch.setattr(job, "_connection", kb_connection)
    with kb_connection() as conn:
        _world(conn)
    args = {"tenant_id": TENANT, "day": "2026-10-29"}
    first = job.run_named_step("conflict_reconcile", args)
    assert first["planned"] is True and first["counts"]["closed"] == 2
    second = job.run_named_step("conflict_reconcile", args)
    assert second == {"outcome": "ok", "planned": False, "plan_id": first["plan_id"],
                      "rules_version": rec.rules_version()}
    monkeypatch.setattr(rec, "rules_version", lambda: "v-next+000000000000")
    third = job.run_named_step("conflict_reconcile", args)
    assert third["planned"] is True and third["plan_id"] != first["plan_id"]
    with kb_connection() as conn:
        assert _status(conn, "kb_conflict", rec.latest_plan(conn, TENANT)["conflict_ids"][0]) \
            == "open"  # the job never applies
        assert _count(conn, "SELECT count(*) n FROM kb_job_run WHERE job = "
                            "'kb_lifecycle.conflict_reconcile' AND outcome = 'ok'") == 3


# ── API ─────────────────────────────────────────────────────────────────────


@pytest.fixture()
def client():
    return TestClient(app, raise_server_exceptions=False)


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


ROUTES = [("get", "/kb/conflicts/reconcile"), ("post", "/kb/conflicts/reconcile/plan"),
          ("post", "/kb/conflicts/reconcile/1/apply")]


@pytest.mark.parametrize("method,path", ROUTES)
def test_routes_require_a_token(client, method, path):
    assert getattr(client, method)(path).status_code == 401


@pytest.mark.parametrize("method,path", ROUTES)
def test_routes_require_kb_admin(client, method, path):
    assert getattr(client, method)(path, headers=_hdr(READER)).status_code == 403


def test_admin_plans_and_applies_over_http(client):
    assert client.get("/kb/conflicts/reconcile", headers=_hdr(ADMIN)).json()["plan"] is None
    with kb_connection() as conn:
        w = _world(conn)
    res = client.post("/kb/conflicts/reconcile/plan", headers=_hdr(ADMIN))
    assert res.status_code == 200, res.text
    plan = res.json()["plan"]
    assert plan["counts"]["closed"] == 2 and plan["actor"] == ADMIN
    latest = client.get("/kb/conflicts/reconcile", headers=_hdr(ADMIN)).json()
    assert latest["plan"]["plan_id"] == plan["plan_id"]
    assert latest["current_rules_version"] == plan["rules_version"]
    url = f"/kb/conflicts/reconcile/{plan['plan_id']}/apply"
    applied = client.post(url, headers=_hdr(ADMIN))
    assert applied.status_code == 200, applied.text
    assert applied.json()["result"]["counts"]["restored_facts"] == 2
    assert client.post(url, headers=_hdr(ADMIN)).json()["result"]["already_applied"] is True
    with kb_connection() as conn:
        assert _status(conn, "kb_conflict", w["c1"]) == "resolved"
    assert client.post("/kb/conflicts/reconcile/999999/apply",
                       headers=_hdr(ADMIN)).status_code == 404
    older = client.post("/kb/conflicts/reconcile/plan", headers=_hdr(ADMIN)).json()["plan"]
    client.post("/kb/conflicts/reconcile/plan", headers=_hdr(ADMIN))
    stale = client.post(f"/kb/conflicts/reconcile/{older['plan_id']}/apply",
                        headers=_hdr(ADMIN))
    assert stale.status_code == 409, stale.text
    assert "RECONCILE_PLAN_STALE" in stale.text
