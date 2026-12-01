"""Tests for the run/approval/audit store (real PostgreSQL via the pg_store fixture)."""
from __future__ import annotations

import json

from services.runtime.store import Store, _pg_json_dumps


def _seed_wf(store, wf_id: str = "wf.x", name: str = "WF") -> None:
    """Seed the ``workflows`` FK parent so ``create_run``'s
    ``runs.workflow_id REFERENCES workflows(id)`` is satisfied on real PG."""
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name) VALUES (%s, %s) "
                    "ON CONFLICT (id) DO NOTHING", (wf_id, name))


def test_pg_json_dumps_coerces_non_finite_to_null():
    """Regression (Phase-3 live hang): outputs carrying a NaN/Infinity must serialize
    to Postgres-valid JSON (``null``), not the bare ``NaN``/``Infinity`` tokens that
    Postgres' ``json`` type rejects → ``set_run_status`` retried forever → run hung.
    SQLite stored them as text so this was invisible to the in-process golden tests;
    this pure-serializer test catches it WITHOUT a Postgres connection."""
    payload = {
        "score": float("nan"),
        "hi": float("inf"),
        "lo": float("-inf"),
        "ok": 1.5,
        "rows": [{"x": float("nan"), "name": "P001"}],
    }
    dumped = _pg_json_dumps(payload)
    # No bare non-finite tokens (the exact thing Postgres rejects).
    assert "NaN" not in dumped and "Infinity" not in dumped

    # Strict re-parse: reject any non-finite constant → proves valid Postgres JSON.
    def _reject(c):  # pragma: no cover - only fires on a leaked token
        raise ValueError(f"non-finite JSON token leaked: {c}")

    parsed = json.loads(dumped, parse_constant=_reject)
    assert parsed == {
        "score": None, "hi": None, "lo": None, "ok": 1.5,
        "rows": [{"x": None, "name": "P001"}],
    }


def test_pg_json_dumps_coerces_numpy_non_finite_to_null():
    """numpy float32/float16 are NOT Python ``float`` subclasses, so a non-finite
    scalar of those dtypes must STILL coerce to null (not the string ``"nan"``).
    Covers the latent dtype gap a future AI-generated spec could hit."""
    import numpy as np

    for dt in (np.float32, np.float16, np.float64):
        dumped = _pg_json_dumps({"v": dt("nan"), "w": dt("inf"), "ok": dt(2.5)})
        assert "NaN" not in dumped and "Infinity" not in dumped, dt

        def _reject(c):  # pragma: no cover - only fires on a leaked token
            raise ValueError(f"non-finite token leaked for {dt}: {c}")

        parsed = json.loads(dumped, parse_constant=_reject)
        assert parsed["v"] is None and parsed["w"] is None, (dt, parsed)
        assert abs(parsed["ok"] - 2.5) < 1e-3
    # numpy integers are preserved (not coerced to null).
    assert json.loads(_pg_json_dumps({"n": np.int64(7)}))["n"] == 7


def test_run_lifecycle(tmp_path, pg_store):
    s = pg_store
    _seed_wf(s, "wf.x")
    run_id = s.create_run("wf.x", "1.0", {"a": 1}, str(tmp_path), initiator="u1")
    assert run_id.startswith("run_")

    sid = s.step_started(run_id, "step1", "transform")
    s.step_finished(sid, "succeeded", outputs={"row_count": 10})

    aid = s.create_approval(run_id, "step2", "finance.approver", {"summary": "x"})
    s.decide_approval(aid, "approved", decided_by="alice", comment="ok")

    s.add_artifact(run_id, "DS_HD_Lech", str(tmp_path / "x.xlsx"), size_bytes=42)

    s.set_run_status(run_id, "succeeded", outputs={"reports": 3})

    run = s.get_run(run_id)
    assert run["status"] == "succeeded"
    assert len(s.list_steps(run_id)) == 1
    assert len(s.list_artifacts(run_id)) == 1
    appr = s.get_approval(aid)
    assert appr["status"] == "approved"
    audit = s.list_audit_for_run(run_id)
    types = {e["event_type"] for e in audit}
    assert {"run.created", "step.started", "step.succeeded", "approval.created",
            "approval.approved", "artifact.created", "run.succeeded"}.issubset(types)


def test_list_approvals_filter(tmp_path, pg_store):
    s = pg_store
    _seed_wf(s, "wf.x")
    run_id = s.create_run("wf.x", "1.0", {}, str(tmp_path))
    a1 = s.create_approval(run_id, "s1", "r", {})
    a2 = s.create_approval(run_id, "s2", "r", {})
    s.decide_approval(a1, "approved", "alice")
    pend = s.list_approvals(status="pending")
    assert any(a["approval_id"] == a2 for a in pend)
    assert all(a["approval_id"] != a1 for a in pend)


# ── Server-side pagination (Phase 1) ──────────────────────────────────────────


def test_list_runs_pagination_total_and_slice(tmp_path, pg_store):
    """(a) total == full row count while items <= page_size; (b) page 2 = next
    slice with NO overlap with page 1."""
    s = pg_store
    _seed_wf(s, "wf.x")
    for i in range(12):
        s.create_run("wf.x", "1.0", {"chain": "fptshop", "i": i}, str(tmp_path))
    p1, total1 = s.list_runs(page=1, page_size=5, tenant_id="fptshop")
    p2, total2 = s.list_runs(page=2, page_size=5, tenant_id="fptshop")
    assert total1 == total2 == 12          # exact full (post-filter) count
    assert len(p1) == 5 and len(p2) == 5   # items length <= page_size
    ids1 = {r["run_id"] for r in p1}
    ids2 = {r["run_id"] for r in p2}
    assert ids1.isdisjoint(ids2)           # no overlap between pages


def test_list_runs_pagination_tenant_excludes_other_tenant(tmp_path, pg_store):
    """(c) a second tenant's rows are excluded from BOTH items AND total."""
    s = pg_store
    _seed_wf(s, "wf.x")
    for _ in range(4):
        s.create_run("wf.x", "1.0", {"chain": "fptshop"}, str(tmp_path))
    for _ in range(7):
        s.create_run("wf.x", "1.0", {"chain": "long_chau"}, str(tmp_path))
    items, total = s.list_runs(page=1, page_size=50, tenant_id="fptshop")
    assert total == 4                                  # NOT 11 (other tenant excluded from total)
    assert all(r["tenant_id"] == "fptshop" for r in items)
    assert "long_chau" not in {r["tenant_id"] for r in items}


def test_list_runs_pagination_clamp_and_empty_beyond_last(tmp_path, pg_store):
    """(d) page_size > 200 clamps to 200; (e) a page beyond the last → items=[]
    with the correct total."""
    s = pg_store
    _seed_wf(s, "wf.x")
    for _ in range(3):
        s.create_run("wf.x", "1.0", {"chain": "fptshop"}, str(tmp_path))
    # page_size clamp (store-level): asking for 999 must not raise; bounded to 200.
    items, total = s.list_runs(page=1, page_size=999, tenant_id="fptshop")
    assert total == 3 and len(items) == 3
    # empty page beyond last → items=[] but total is still correct.
    empty, total2 = s.list_runs(page=5, page_size=5, tenant_id="fptshop")
    assert empty == [] and total2 == 3


def test_list_audit_pagination_tenant_scoped(tmp_path, pg_store):
    """list_audit (a) total == full tenant count, items <= page_size; (b) page 2
    no overlap; (c) tenant scope excludes another tenant from items AND total."""
    s = pg_store
    for i in range(6):
        s.audit(event_type="recording.test_run", actor="u_fpt",
                tenant_id="fptshop", payload={"i": i})
    for i in range(9):
        s.audit(event_type="recording.test_run", actor="u_lc",
                tenant_id="long_chau", payload={"i": i})
    p1, total1 = s.list_audit(tenant_id="fptshop", page=1, page_size=4)
    p2, total2 = s.list_audit(tenant_id="fptshop", page=2, page_size=4)
    assert total1 == total2 == 6           # only fptshop's 6 (long_chau excluded from total)
    assert len(p1) == 4 and len(p2) == 2   # 6 rows over pages of 4
    assert {e["id"] for e in p1}.isdisjoint({e["id"] for e in p2})
    # no long_chau rows leak into the fptshop page
    assert all(e.get("actor") != "u_lc" for e in p1 + p2)


# ── Optional list filters (ui-ux-polish-wave-1 R-B1..R-B3) ───────────────────


def _age(s, run_id: str, days: int) -> None:
    with s._conn() as c:
        s._exec(c, "UPDATE runs SET started_at = NOW() - make_interval(days => %s) "
                   "WHERE run_id=%s", (days, run_id))


def test_list_runs_since_filters_total_and_page(tmp_path, pg_store):
    """25 runs, only 1 started within 7 days -> total==1 AND len(items)==1."""
    from datetime import datetime, timedelta, timezone
    s = pg_store
    _seed_wf(s, "wf.x")
    ids = [s.create_run("wf.x", "1.0", {}, str(tmp_path)) for _ in range(25)]
    for rid in ids[1:]:
        _age(s, rid, 30)
    since = datetime.now(timezone.utc) - timedelta(days=7)
    items, total = s.list_runs(page=1, page_size=20, since=since)
    assert total == 1 and len(items) == 1 and items[0]["run_id"] == ids[0]
    _, all_total = s.list_runs(page=1, page_size=20)   # no filter == as before
    assert all_total == 25


def test_list_runs_without_filters_is_unchanged(tmp_path, pg_store):
    s = pg_store
    _seed_wf(s, "wf.x")
    for i in range(3):
        s.create_run("wf.x", "1.0", {"i": i}, str(tmp_path))
    base = s.list_runs(page=1, page_size=50)
    none_kw = s.list_runs(page=1, page_size=50, since=None, statuses=None,
                          workflow_id=None, q=None, mine_username=None)
    assert base == none_kw and base[1] == 3


def test_list_runs_statuses_and_workflow_id(tmp_path, pg_store):
    s = pg_store
    _seed_wf(s, "wf.a", "Alpha")
    _seed_wf(s, "wf.b", "Beta")
    a1 = s.create_run("wf.a", "1.0", {}, str(tmp_path))
    a2 = s.create_run("wf.a", "1.0", {}, str(tmp_path))
    b1 = s.create_run("wf.b", "1.0", {}, str(tmp_path))
    s.set_run_status(a1, "succeeded")
    s.set_run_status(a2, "failed", error="x")
    s.set_run_status(b1, "succeeded")
    got, total = s.list_runs(statuses=["succeeded", "failed"])
    assert total == 3
    got, total = s.list_runs(statuses=["failed"])
    assert total == 1 and got[0]["run_id"] == a2
    got, total = s.list_runs(workflow_id="wf.a")
    assert total == 2 and {r["run_id"] for r in got} == {a1, a2}
    got, total = s.list_runs(workflow_id="wf.a", statuses=["succeeded"])
    assert total == 1 and got[0]["run_id"] == a1


def test_list_runs_q_is_literal_and_matches_name_or_initiator(tmp_path, pg_store):
    s = pg_store
    _seed_wf(s, "wf.pct", "Giảm 50% phí")
    _seed_wf(s, "wf.big", "Giảm 500 phí")
    _seed_wf(s, "wf.und", "a_b")
    _seed_wf(s, "wf.axb", "axb")
    pct = s.create_run("wf.pct", "1.0", {}, str(tmp_path), initiator="alice")
    big = s.create_run("wf.big", "1.0", {}, str(tmp_path), initiator="bob")
    und = s.create_run("wf.und", "1.0", {}, str(tmp_path), initiator="alice")
    axb = s.create_run("wf.axb", "1.0", {}, str(tmp_path), initiator="bob")
    got, total = s.list_runs(q="50%")
    assert total == 1 and got[0]["run_id"] == pct            # NOT "500"
    got, total = s.list_runs(q="a_b")
    assert total == 1 and got[0]["run_id"] == und            # NOT "axb"
    got, total = s.list_runs(q="\\")
    assert total == 0                                        # backslash is literal
    assert s.list_runs(q="ALICE")[1] == 2                    # ILIKE on initiator
    assert s.list_runs(q=big)[1] == 1                        # run_id
    got, total = s.list_runs(q="wf.axb")                     # workflow_id
    assert total == 1 and got[0]["run_id"] == axb


def test_list_runs_mine_uses_owner_rule_and_scope_still_wins(tmp_path, pg_store):
    s = pg_store
    with s._conn() as c:
        for wid, owner in (("wf.mine", "alice"), ("wf.theirs", "bob")):
            s._exec(c, "INSERT INTO workflows (id, name, owner_sub) VALUES (%s, %s, %s)",
                    (wid, wid, owner))
    started = s.create_run("wf.theirs", "1.0", {}, str(tmp_path), initiator="alice")
    sched = s.create_run("wf.mine", "1.0", {}, str(tmp_path), initiator="scheduler")
    other = s.create_run("wf.theirs", "1.0", {}, str(tmp_path), initiator="scheduler")
    got, total = s.list_runs(mine_username="alice")
    assert {r["run_id"] for r in got} == {started, sched} and total == 2
    assert other not in {r["run_id"] for r in got}
    # ``initiator`` scope == ``mine`` rule: they AND to the same set, never widen.
    assert s.list_runs(initiator="alice", mine_username="alice")[1] == 2
    assert s.list_runs(initiator="alice", mine_username="bob")[1] == 0
