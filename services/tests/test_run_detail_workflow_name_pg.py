"""#1827 — the run detail (``GET /v2/runs/{id}``) carries the workflow's display NAME.

``PgStore.get_run`` used to ``SELECT * FROM runs`` (runs has no name column) while
``list_runs`` LEFT JOINs ``workflows`` for ``workflow_name``; ``_v2_shapes.run_detail``
read ``run["workflow_name"]`` and always got ``None``, so ``/runs/<id>`` titled every run
"Quy trình chưa đặt tên (<id>)" — pack-seeded workflows included. The run page and the
run list must show the same name from the same source (``workflows.name``).
"""
from __future__ import annotations

from services.api._v2_shapes import run_detail

WF_ID = "wf_pack_demo.fptshop"  # pack-style id (dotted chain suffix)
WF_NAME = "Đơn hoàn tất báo lỗi thanh toán"


def _seed(store, wf_id: str, name: str) -> None:
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name, status) VALUES (?, ?, ?) "
                       "ON CONFLICT (id) DO NOTHING", (wf_id, name, "published"))


def test_get_run_carries_workflow_name_like_list_runs(pg_store):
    _seed(pg_store, WF_ID, WF_NAME)
    rid = pg_store.create_run(WF_ID, "1.4.0", {"chain": "fptshop"}, "ws", "u")

    run = pg_store.get_run(rid)
    assert run["workflow_name"] == WF_NAME
    listed, _ = pg_store.list_runs(tenant_id="fptshop")
    assert {r["run_id"]: r["workflow_name"] for r in listed}[rid] == run["workflow_name"]
    # Existing run columns are still there (r.* kept, no shadowing).
    assert run["workflow_id"] == WF_ID and run["run_id"] == rid


def test_run_detail_frame_exposes_name(pg_store):
    _seed(pg_store, WF_ID, WF_NAME)
    rid = pg_store.create_run(WF_ID, "1.4.0", {"chain": "fptshop"}, "ws", "u")

    frame = run_detail(pg_store.get_run(rid), [])
    assert frame["workflow_name"] == WF_NAME
    assert frame["workflow_id"] == WF_ID


def test_get_run_unknown_is_none(pg_store):
    assert pg_store.get_run("run_does_not_exist") is None
