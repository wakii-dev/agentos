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
