"""T-26 / R-21 — biên API ``POST /runs`` + seed bản mẫu không ghi đè.

Hai nhóm bất biến mà test đơn vị ở ``test_version_pin_pg.py`` KHÔNG phủ được:

1. **Biên API ↔ hợp đồng** (§8.5): một ca làm tạo qua HTTP thật phải (a) trả
   ``workflow_version_id`` trong response (hợp đồng ``Run.workflow_version_id``
   — "never null"), (b) ghi đúng id đó vào ``runs``, (c) từ chối 404 khi caller
   nêu một phiên bản không tồn tại — KHÔNG âm thầm chạy bản mới nhất.
2. **Seed bản mẫu**: khởi động lại KHÔNG ghi đè quy trình người dùng đã sửa
   (gap ``ON CONFLICT DO UPDATE`` trong ``migrations_phase3``).

Dùng app THẬT trên PostgreSQL THẬT (không Temporal ⇒ chạy đường in-process dev),
theo đúng khuôn fixture của ``test_routes_sessions_runs_characterization.py``.
"""
from __future__ import annotations

import pytest
from _pytest.monkeypatch import MonkeyPatch
from fastapi.testclient import TestClient

from services.runtime.workflow_versions import (
    SEED_PUBLISHED_BY,
    definition_hash,
    publish_version,
)
from services.runtime.workflow_versions.seed import seed_one_template

WF = "finance.pin_api_probe"
TENANT = "fptshop"


def _definition(marker: str = "a", *, wf_id: str = WF) -> dict:
    return {
        "id": wf_id,
        "name": f"Pin API probe {marker}",
        "version": "1.0.0",
        "marker": marker,
        "steps": [{"id": "s0", "type": "noop", "title": "S0"}],
    }


def _seed_workflow(store, definition: dict, *, wf_id: str = WF,
                   status: str = "published", created_by: str = "finance.lead") -> str:
    ts = store._now()
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO workflows (id, name, description, version, domain, owner_role, "
            "definition_json, status, created_by, created_at, updated_at, tenant_id) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (wf_id, definition.get("name", "WF"), "", "1.0.0", "finance",
             "finance.tax_lead", store._json(definition), status, created_by, ts, ts,
             TENANT),
        )
    return wf_id


@pytest.fixture
def runs_client(pg_store):
    """App trên DB clone thật; không Temporal ⇒ đường in-process dev."""
    with MonkeyPatch.context() as mp:
        mp.setenv("AGENTOS_DB_URL", pg_store.dsn)
        mp.setenv("AGENTOS_DEV_AUTH", "1")
        mp.delenv("AGENTOS_TEMPORAL_HOST", raising=False)
        mp.delenv("AGENTOS_REQUIRE_TEMPORAL", raising=False)
        import importlib

        import services.api.app as app_mod

        importlib.reload(app_mod)
        app_mod._store = pg_store
        try:
            yield TestClient(app_mod.app, raise_server_exceptions=False), pg_store
        finally:
            importlib.reload(app_mod)


def _auth(client: TestClient, username: str = "finance.lead") -> dict:
    r = client.post("/auth/login", json={"username": username, "password": "demo"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _pinned_id_of(store, run_id: str) -> str | None:
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT workflow_version_id FROM runs WHERE run_id=%s", (run_id,))
    return row["workflow_version_id"] if row else None


# ── 1. Biên API: response ↔ hàng runs ↔ hợp đồng ────────────────────────────

def _durable_lane(monkeypatch):
    """Ép route đi đường DURABLE (Temporal) với một client giả ghi lại lời gọi.

    Bắt buộc phải tường minh: nếu để môi trường quyết (không có
    ``AGENTOS_TEMPORAL_HOST`` ⇒ rơi về executor in-process), test sẽ đo đường
    DEV chứ không phải đường production — một lần false-pass đã xảy ra đúng như
    vậy khi ``ensure_pin`` còn chọn bản theo CHUỖI version của definition.
    """
    from unittest.mock import AsyncMock

    from services.api import routes_runs as rr

    started: list[dict] = []

    class _Client:
        async def start_workflow(self, *args, **kwargs):
            started.append({"args": args, "kwargs": kwargs})
            return None

    monkeypatch.setattr(rr, "_get_temporal_client", AsyncMock(return_value=_Client()))
    return started


def test_start_run_returns_the_pinned_version_and_stores_the_same_id(runs_client,
                                                                     monkeypatch):
    """Trace MỘT giá trị xuyên biên: response → cột ``runs.workflow_version_id``."""
    client, store = runs_client
    started = _durable_lane(monkeypatch)
    _seed_workflow(store, _definition("v1"))
    with store._conn() as c:
        published = publish_version(c.cursor(), WF, _definition("v1"),
                                    published_by="finance.lead", tenant_id=TENANT)

    r = client.post("/runs", json={"workflow_id": WF, "inputs": {}},
                    headers=_auth(client))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["workflow_version_id"], "response không nêu phiên bản đã ghim"
    assert body["workflow_version_id"] == published["version_id"]
    assert _pinned_id_of(store, body["run_id"]) == body["workflow_version_id"]
    assert len(started) == 1, "đường durable không dispatch"


def test_start_run_honours_an_explicitly_requested_version(runs_client, monkeypatch):
    """Caller nêu bản CŨ ⇒ chạy đúng bản đó, không nhảy sang bản mới nhất."""
    client, store = runs_client
    _durable_lane(monkeypatch)
    _seed_workflow(store, _definition("v1"))
    with store._conn() as c:
        cur = c.cursor()
        old = publish_version(cur, WF, _definition("v1"), published_by="finance.lead",
                              tenant_id=TENANT)
        newer = publish_version(cur, WF, _definition("v2"), published_by="finance.lead",
                                tenant_id=TENANT)

    r = client.post("/runs",
                    json={"workflow_id": WF, "inputs": {},
                          "workflow_version_id": old["version_id"]},
                    headers=_auth(client))
    assert r.status_code == 200, r.text
    assert r.json()["workflow_version_id"] == old["version_id"] != newer["version_id"]
    # Biên: giá trị trong response PHẢI là giá trị đã ghi vào hàng runs.
    assert _pinned_id_of(store, r.json()["run_id"]) == old["version_id"]


def test_start_run_without_an_explicit_version_pins_latest_published(runs_client,
                                                                     monkeypatch):
    """Không nêu bản ⇒ ``latest_published`` theo thứ tự SỐ, KHÔNG theo chuỗi
    ``version`` còn ghi trong definition (vốn vẫn là "1.0.0")."""
    client, store = runs_client
    _durable_lane(monkeypatch)
    _seed_workflow(store, _definition("v1"))
    with store._conn() as c:
        cur = c.cursor()
        publish_version(cur, WF, _definition("v1"), published_by="finance.lead",
                        tenant_id=TENANT)
        newer = publish_version(cur, WF, _definition("v2"), published_by="finance.lead",
                                tenant_id=TENANT)

    r = client.post("/runs", json={"workflow_id": WF, "inputs": {}},
                    headers=_auth(client))
    assert r.status_code == 200, r.text
    assert r.json()["workflow_version_id"] == newer["version_id"]
    assert _pinned_id_of(store, r.json()["run_id"]) == newer["version_id"]


def test_start_run_refuses_an_unknown_version_without_creating_a_run(runs_client,
                                                                    monkeypatch):
    """Hợp đồng: id lạ là lỗi, KHÔNG phải "latest" âm thầm — và không ghi run nào."""
    client, store = runs_client
    started = _durable_lane(monkeypatch)
    _seed_workflow(store, _definition("v1"))
    with store._conn() as c:
        publish_version(c.cursor(), WF, _definition("v1"), published_by="finance.lead",
                        tenant_id=TENANT)

    def _run_count() -> int:
        with store._conn() as c:
            return int(store._fetchone(c, "SELECT COUNT(*) AS n FROM runs")["n"])

    before = _run_count()
    r = client.post("/runs",
                    json={"workflow_id": WF, "inputs": {},
                          "workflow_version_id": "wfv_not_a_real_version"},
                    headers=_auth(client))
    assert r.status_code == 404, r.text
    assert r.json()["code"] == "WORKFLOW_NOT_FOUND"
    assert _run_count() == before, "yêu cầu bị từ chối vẫn ghi một ca làm"
    assert started == [], "yêu cầu bị từ chối vẫn dispatch workflow"


def test_start_run_of_an_unpublished_draft_still_pins(runs_client, monkeypatch):
    """Quy trình nháp (chưa publish) vẫn ghim — "0 ca làm không ghim" áp cho mọi ca."""
    client, store = runs_client
    _durable_lane(monkeypatch)
    _seed_workflow(store, _definition("draft"), status="draft")

    r = client.post("/runs", json={"workflow_id": WF, "inputs": {}},
                    headers=_auth(client))
    assert r.status_code == 200, r.text
    pinned = r.json()["workflow_version_id"]
    assert pinned, "ca làm của bản nháp không ghim phiên bản"
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT definition_hash FROM workflow_versions WHERE id=%s", (pinned,))
    assert row["definition_hash"] == definition_hash(_definition("draft"))


def test_dev_in_process_lane_also_pins_latest_published(runs_client, monkeypatch):
    """Đường DEV (không Temporal) vẫn ghim — nhưng ghim theo CHÍNH SÁCH.

    Nó KHÔNG nhận ``workflow_version_id`` tường minh (``executor.start`` chưa
    chuyển tiếp tham số — xem INTEGRATION REQUESTS); test này chốt hành vi THẬT
    để không ai tưởng đường dev honour pin tường minh.
    """
    from unittest.mock import AsyncMock

    from services.api import routes_runs as rr

    client, store = runs_client
    monkeypatch.setattr(rr, "_get_temporal_client", AsyncMock(return_value=None))
    _seed_workflow(store, _definition("v1"))
    with store._conn() as c:
        cur = c.cursor()
        old = publish_version(cur, WF, _definition("v1"), published_by="finance.lead",
                              tenant_id=TENANT)
        newer = publish_version(cur, WF, _definition("v2"), published_by="finance.lead",
                                tenant_id=TENANT)

    r = client.post("/runs",
                    json={"workflow_id": WF, "inputs": {},
                          "workflow_version_id": old["version_id"]},
                    headers=_auth(client))
    assert r.status_code == 200, r.text
    # Ghim có thật (không NULL) nhưng là bản theo chính sách, không phải bản yêu cầu.
    assert _pinned_id_of(store, r.json()["run_id"]) == newer["version_id"]
    assert r.json()["workflow_version_id"] == newer["version_id"]


# ── 2. Seed bản mẫu: không ghi đè công việc của người dùng ──────────────────

def test_seed_creates_the_workflow_and_a_system_version_row(pg_store):
    data = _definition("seeded", wf_id="finance.seed_probe")
    with pg_store._conn() as c:
        assert seed_one_template(c.cursor(), data) == "created"
        c.commit()
    with pg_store._conn() as c:
        rows = pg_store._fetchall(
            c, "SELECT version, published_by, definition_hash FROM workflow_versions "
               "WHERE workflow_id=%s", ("finance.seed_probe",))
    assert len(rows) == 1
    assert rows[0]["published_by"] == SEED_PUBLISHED_BY
    assert rows[0]["version"] == "1.0.0"
    assert rows[0]["definition_hash"] == definition_hash(data)


def test_seed_is_idempotent_across_restarts(pg_store):
    data = _definition("seeded", wf_id="finance.seed_probe")
    with pg_store._conn() as c:
        cur = c.cursor()
        assert seed_one_template(cur, data) == "created"
        assert seed_one_template(cur, data) == "unchanged"
        assert seed_one_template(cur, data) == "unchanged"
        c.commit()
    with pg_store._conn() as c:
        n = pg_store._fetchone(
            c, "SELECT COUNT(*) AS n FROM workflow_versions WHERE workflow_id=%s",
            ("finance.seed_probe",))["n"]
    assert int(n) == 1, "mỗi lần khởi động lại sinh thêm một hàng phiên bản"


def test_seed_never_overwrites_a_definition_the_user_edited(pg_store):
    """GAP ĐANG SỬA: restart KHÔNG kéo định nghĩa về bản baked.

    Gỡ bản sửa (quay lại ``ON CONFLICT DO UPDATE SET definition_json = EXCLUDED``)
    ⇒ assert cuối ĐỎ: bản sửa của người dùng biến mất.
    """
    wf_id = "finance.seed_probe"
    baked = _definition("baked", wf_id=wf_id)
    with pg_store._conn() as c:
        seed_one_template(c.cursor(), baked)
        c.commit()
    # Người dùng sửa quy trình (wizard / publish vN+1 đều ghi vào definition_json).
    user_edit = _definition("user_edited_this", wf_id=wf_id)
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE workflows SET definition_json=%s WHERE id=%s",
                       (pg_store._json(user_edit), wf_id))
    with pg_store._conn() as c:
        assert seed_one_template(c.cursor(), baked) == "skipped_user_edited"
        c.commit()
    with pg_store._conn() as c:
        row = pg_store._row(
            pg_store._fetchone(c, "SELECT definition_json FROM workflows WHERE id=%s",
                               (wf_id,)),
            json_cols=["definition_json"])
    assert row["definition_json"]["marker"] == "user_edited_this"


def test_seed_skips_a_workflow_owned_by_a_user(pg_store):
    """Một quy trình do người dùng tạo mang cùng id ⇒ seed KHÔNG sở hữu nó."""
    wf_id = "finance.seed_probe"
    _seed_workflow(pg_store, _definition("mine", wf_id=wf_id), wf_id=wf_id,
                   created_by="finance.lead")
    with pg_store._conn() as c:
        assert seed_one_template(
            c.cursor(), _definition("baked", wf_id=wf_id)) == "skipped_user_owned"
        c.commit()
    with pg_store._conn() as c:
        row = pg_store._row(
            pg_store._fetchone(c, "SELECT definition_json FROM workflows WHERE id=%s",
                               (wf_id,)),
            json_cols=["definition_json"])
    assert row["definition_json"]["marker"] == "mine"


def test_seed_updates_when_only_the_baked_template_changed(pg_store):
    """Người dùng chưa đụng + bản baked đổi ⇒ cập nhật + publish vN+1 (bất biến)."""
    wf_id = "finance.seed_probe"
    with pg_store._conn() as c:
        seed_one_template(c.cursor(), _definition("baked_v1", wf_id=wf_id))
        c.commit()
    baked_v2 = _definition("baked_v2", wf_id=wf_id)
    with pg_store._conn() as c:
        assert seed_one_template(c.cursor(), baked_v2) == "updated"
        c.commit()
    with pg_store._conn() as c:
        rows = pg_store._fetchall(
            c, "SELECT version, definition_hash FROM workflow_versions "
               "WHERE workflow_id=%s ORDER BY version", (wf_id,))
        live = pg_store._row(
            pg_store._fetchone(c, "SELECT definition_json FROM workflows WHERE id=%s",
                               (wf_id,)),
            json_cols=["definition_json"])
    assert [r["version"] for r in rows] == ["1.0.0", "1.1.0"]
    assert rows[1]["definition_hash"] == definition_hash(baked_v2)
    assert live["definition_json"]["marker"] == "baked_v2"


def test_seed_backfills_a_version_row_for_a_legacy_seeded_workflow(pg_store):
    """Hàng seed cũ (chưa có hàng version) vẫn ghim được sau lần khởi động kế."""
    wf_id = "finance.seed_probe"
    baked = _definition("baked", wf_id=wf_id)
    _seed_workflow(pg_store, baked, wf_id=wf_id, created_by="seed")
    with pg_store._conn() as c:
        assert seed_one_template(c.cursor(), baked) == "unchanged"
        c.commit()
    with pg_store._conn() as c:
        rows = pg_store._fetchall(
            c, "SELECT version, published_by FROM workflow_versions WHERE workflow_id=%s",
            (wf_id,))
    assert [(r["version"], r["published_by"]) for r in rows] == [("1.0.0", SEED_PUBLISHED_BY)]
