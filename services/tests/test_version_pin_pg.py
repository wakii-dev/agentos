"""T-26 / R-21 — ghim phiên bản cho ca làm: contract test trên PostgreSQL THẬT.

Mỗi test ở đây là một bất biến ĐỎ-khi-gỡ-bản-sửa:

* ``create_run`` LUÔN ghim (``runs.workflow_version_id`` không NULL) — đo bằng
  chính câu SQL mà §Done của Chặng 1 dùng ("0 ca làm không ghim version").
* Worker nạp định nghĩa từ BẢN GHIM, không phải ``workflows.definition_json``
  sống (gỡ bản sửa ⇒ test thấy định nghĩa owner sửa giữa ca làm lọt vào run).
* ``publish`` tăng semver theo thứ tự SỐ và CHẶN khi chữ ký cổng / hash không khớp.
* Bản đã ghi là bất biến (trigger DB).
* Lịch chạy ghim theo ``pin_policy``.

PG-only (không có đường SQLite): fixture ``pg_store`` là DB clone từ template đã
migrate, nên UNIQUE / FK / trigger / JSONB đều là thật.
"""
from __future__ import annotations

import pytest

from services.runtime.workflow_versions import (
    SNAPSHOT_PUBLISHED_BY,
    PublishRefused,
    definition_hash,
    ensure_pin,
    load_pinned_definition,
    pin_for_request,
    pinned_definition_for_run,
    publish_version,
    resolve_pin,
    resolve_pin_for_schedule,
    sign_gate,
)
from services.runtime.workflow_versions import semver
from services.runtime.workflow_versions.store import VersionNotFound

WF = "finance.pin_probe"


# ── helpers ──────────────────────────────────────────────────────────────────

def _definition(marker: str = "a", *, steps: int = 1) -> dict:
    """Định nghĩa hợp lệ tối thiểu; ``marker`` làm nội dung khác nhau ⇒ hash khác."""
    return {
        "id": WF,
        "name": f"Pin probe {marker}",
        "version": "1.0.0",
        "marker": marker,
        "steps": [{"id": f"s{i}", "type": "noop", "title": f"S{i}"} for i in range(steps)],
    }


def _seed_workflow(store, definition: dict, *, wf_id: str = WF, status: str = "draft",
                   version: str = "1.0.0", tenant_id: str = "fptshop") -> str:
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO workflows (id, name, description, version, domain, owner_role, "
            "definition_json, status, created_by, tenant_id) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (wf_id, definition.get("name", "WF"), "", version, "finance", "finance.lead",
             store._json(definition), status, "finance.lead", tenant_id),
        )
    return wf_id


def _set_live_definition(store, definition: dict, *, wf_id: str = WF) -> None:
    """Owner sửa quy trình tại chỗ (đúng hành vi của wizard/publish hiện tại)."""
    with store._conn() as c:
        store._exec(c, "UPDATE workflows SET definition_json=%s WHERE id=%s",
                    (store._json(definition), wf_id))


def _run_row(store, run_id: str) -> dict:
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT workflow_version_id, workflow_version FROM runs WHERE run_id=%s",
            (run_id,))
    return dict(row)


def _unpinned_run_count(store) -> int:
    """ĐÚNG phép đo của §Done Chặng 1: "0 ca làm không ghim version"."""
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT COUNT(*) AS n FROM runs WHERE workflow_version_id IS NULL")
    return int(row["n"])


def _version_row(store, version_id: str) -> dict:
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT version, definition_hash, published_by, definition_json "
               "FROM workflow_versions WHERE id=%s", (version_id,))
    return dict(row)


# ── 1. Mọi ca làm đều ghim phiên bản ────────────────────────────────────────

def test_create_run_pins_a_real_version_row(pg_store):
    """Ca làm của một quy trình CHƯA publish vẫn ghim: snapshot bất biến + FK thật."""
    _seed_workflow(pg_store, _definition())
    run_id = pg_store.create_run(workflow_id=WF, workflow_version="", inputs={},
                                 workspace="/tmp/t26", initiator="finance.lead")
    row = _run_row(pg_store, run_id)
    assert row["workflow_version_id"], "ca làm KHÔNG ghim phiên bản"
    ver = _version_row(pg_store, row["workflow_version_id"])
    # Hai cột của run phải nói CÙNG một điều (bug cũ: "1.0.0" hardcode).
    assert row["workflow_version"] == ver["version"]
    assert ver["published_by"] == SNAPSHOT_PUBLISHED_BY
    assert ver["definition_hash"] == definition_hash(_definition())


def test_zero_unpinned_runs_is_measurable_by_sql(pg_store):
    """Phép đo §Done: sau nhiều ca làm (kể cả nhiều quy trình), COUNT = 0."""
    _seed_workflow(pg_store, _definition())
    _seed_workflow(pg_store, _definition("b"), wf_id="finance.pin_probe_2")
    for wf in (WF, "finance.pin_probe_2"):
        for _ in range(3):
            pg_store.create_run(workflow_id=wf, workflow_version="", inputs={},
                                workspace="/tmp/t26", initiator="finance.lead")
    assert _unpinned_run_count(pg_store) == 0


def test_repeated_runs_of_unchanged_workflow_reuse_one_pin(pg_store):
    """Snapshot idempotent: cùng định nghĩa ⇒ CÙNG hàng version (không phình bảng)."""
    _seed_workflow(pg_store, _definition())
    ids = {
        _run_row(pg_store, pg_store.create_run(
            workflow_id=WF, workflow_version="", inputs={}, workspace="/tmp/t26",
            initiator="finance.lead"))["workflow_version_id"]
        for _ in range(3)
    }
    assert len(ids) == 1, f"mỗi ca làm sinh một hàng version mới: {ids}"


def test_changed_definition_pins_a_different_version(pg_store):
    """Owner sửa draft ⇒ ca làm sau ghim bản mới, hash khớp ĐÚNG thứ sẽ chạy."""
    _seed_workflow(pg_store, _definition("a"))
    first = _run_row(pg_store, pg_store.create_run(
        workflow_id=WF, workflow_version="", inputs={}, workspace="/tmp/t26",
        initiator="finance.lead"))["workflow_version_id"]
    _set_live_definition(pg_store, _definition("b"))
    second = _run_row(pg_store, pg_store.create_run(
        workflow_id=WF, workflow_version="", inputs={}, workspace="/tmp/t26",
        initiator="finance.lead"))["workflow_version_id"]
    assert first != second
    assert _version_row(pg_store, first)["definition_hash"] == definition_hash(_definition("a"))
    assert _version_row(pg_store, second)["definition_hash"] == definition_hash(_definition("b"))


def test_published_workflow_pins_latest_published_not_a_snapshot(pg_store):
    """Quy trình đã publish ⇒ ghim bản PUBLISH mới nhất, bỏ qua snapshot tự động."""
    _seed_workflow(pg_store, _definition("v1"), status="published")
    with pg_store._conn() as c:
        cur = c.cursor()
        publish_version(cur, WF, _definition("v1"), published_by="finance.lead")
        latest = publish_version(cur, WF, _definition("v2"), published_by="finance.lead")
    run_id = pg_store.create_run(workflow_id=WF, workflow_version="", inputs={},
                                 workspace="/tmp/t26", initiator="finance.lead")
    row = _run_row(pg_store, run_id)
    assert row["workflow_version_id"] == latest["version_id"]
    assert row["workflow_version"] == "1.1.0"


def test_explicit_version_is_honoured_and_unknown_one_is_refused(pg_store):
    """Chạy lại ĐÚNG bản vN; id lạ ⇒ fail-loud, KHÔNG âm thầm rơi về 'latest'."""
    _seed_workflow(pg_store, _definition("v1"), status="published")
    with pg_store._conn() as c:
        cur = c.cursor()
        old = publish_version(cur, WF, _definition("v1"), published_by="finance.lead")
        publish_version(cur, WF, _definition("v2"), published_by="finance.lead")
    with pg_store._conn() as c:
        pinned, version = pin_for_request(c.cursor(), WF, old["version_id"])
    assert (pinned, version) == (old["version_id"], "1.0.0")

    with pytest.raises(VersionNotFound):
        with pg_store._conn() as c:
            pin_for_request(c.cursor(), WF, "wfv_does_not_exist")


def test_pin_for_request_refuses_a_version_of_another_workflow(pg_store):
    """Cô lập: bản của quy trình KHÁC không ghim được (chống cross-workflow pin)."""
    _seed_workflow(pg_store, _definition("a"), status="published")
    other = _seed_workflow(pg_store, _definition("b"), wf_id="finance.other",
                           status="published")
    with pg_store._conn() as c:
        foreign = publish_version(c.cursor(), other, _definition("b"),
                                  published_by="finance.lead")
    with pytest.raises(VersionNotFound):
        with pg_store._conn() as c:
            pin_for_request(c.cursor(), WF, foreign["version_id"])


def test_ensure_pin_returns_none_for_unknown_workflow(pg_store):
    """Quy trình không tồn tại ⇒ không ghim rác (FK của runs sẽ chặn ngay sau)."""
    with pg_store._conn() as c:
        assert ensure_pin(c.cursor(), "finance.nope") is None


# ── 2. Worker nạp định nghĩa ĐÃ GHIM ────────────────────────────────────────

def test_worker_loads_pinned_definition_even_after_owner_edits(pg_store):
    """Gap R-21 #2: owner sửa quy trình GIỮA ca làm ⇒ ca làm vẫn chạy bản đã ghim.

    Gỡ bản sửa (``load_workflow_def`` đọc lại ``workflows``) ⇒ assert cuối ĐỎ.
    """
    _seed_workflow(pg_store, _definition("as_started"))
    run_id = pg_store.create_run(workflow_id=WF, workflow_version="", inputs={},
                                 workspace="/tmp/t26", initiator="finance.lead")
    _set_live_definition(pg_store, _definition("edited_mid_run"))
    with pg_store._conn() as c:
        pinned = pinned_definition_for_run(c.cursor(), run_id)
    assert pinned["marker"] == "as_started"


def test_definition_for_activity_prefers_pin_and_degrades_to_live(pg_store):
    """Đường activity: có ghim ⇒ 'pinned'; ca làm cũ chưa ghim ⇒ 'live' (không chết)."""
    from services.runtime.workflow_versions.runtime_load import definition_for_activity

    _seed_workflow(pg_store, _definition("pinned_one"))
    run_id = pg_store.create_run(workflow_id=WF, workflow_version="", inputs={},
                                 workspace="/tmp/t26", initiator="finance.lead")
    _set_live_definition(pg_store, _definition("live_one"))

    defn, source = definition_for_activity(pg_store, WF, run_id=run_id)
    assert (source, defn["marker"]) == ("pinned", "pinned_one")

    # Ca làm cũ (trước T-26): cột ghim NULL ⇒ rơi về định nghĩa sống, có WARNING.
    with pg_store._conn() as c:
        store_cur = c.cursor()
        store_cur.execute("UPDATE runs SET workflow_version_id=NULL WHERE run_id=%s",
                          (run_id,))
    defn, source = definition_for_activity(pg_store, WF, run_id=run_id)
    assert (source, defn["marker"]) == ("live", "live_one")


def test_current_run_id_is_none_outside_an_activity(pg_store):
    """Đọc ``activity.info()`` ngoài activity context KHÔNG raise, chỉ trả None."""
    from services.runtime.workflow_versions.runtime_load import current_run_id

    assert current_run_id() is None


def test_load_pinned_definition_handles_missing_row(pg_store):
    with pg_store._conn() as c:
        assert load_pinned_definition(c.cursor(), "wfv_missing") is None
        assert load_pinned_definition(c.cursor(), None) is None


# ── 3. Semver + publish = vN+1 ──────────────────────────────────────────────

def test_semver_orders_numerically_not_lexically():
    """``"10.0.0" > "9.0.0"``: so chuỗi sẽ xếp ngược và publish thứ 10 thụt lùi."""
    assert semver.latest(["9.0.0", "10.0.0"]) == "10.0.0"
    assert semver.next_version(["9.0.0", "10.0.0"]) == "10.1.0"
    assert semver.bump_minor("1.2.5") == "1.3.0"
    assert semver.bump_minor(None) == "1.0.0"
    assert semver.bump_minor("0.0.0") == "0.1.0"
    assert semver.bump_minor("rác") == "1.0.0"
    # Dạng không đồng dạng đang có thật trong DB ("1.0", "1") vẫn xếp đúng.
    assert semver.latest(["1", "1.0", "1.0.1"]) == "1.0.1"
    # Build metadata của bản snapshot không truyền sang bản publish kế tiếp.
    assert semver.bump_minor("1.0.0+snapshot.abcdef123456") == "1.1.0"


def test_publish_increments_minor_so_activate_is_vn_plus_1(pg_store):
    """publish/activate dùng CÙNG hàm ⇒ lần hai là vN+1, không ghi đè 1.0.0."""
    _seed_workflow(pg_store, _definition("v1"), status="published")
    with pg_store._conn() as c:
        cur = c.cursor()
        first = publish_version(cur, WF, _definition("v1"), published_by="finance.lead")
        second = publish_version(cur, WF, _definition("v2"), published_by="finance.lead")
        third = publish_version(cur, WF, _definition("v3"), published_by="finance.lead")
    assert [first["version"], second["version"], third["version"]] == \
        ["1.0.0", "1.1.0", "1.2.0"]
    assert len({first["version_id"], second["version_id"], third["version_id"]}) == 3


def test_published_version_row_is_immutable(pg_store):
    """Trigger DB chặn sửa định nghĩa của bản đã ghi ⇒ sửa = publish vN+1."""
    import psycopg

    _seed_workflow(pg_store, _definition("v1"), status="published")
    with pg_store._conn() as c:
        published = publish_version(c.cursor(), WF, _definition("v1"),
                                    published_by="finance.lead")
    with pytest.raises(psycopg.errors.RaiseException):
        with pg_store._conn() as c:
            c.cursor().execute(
                "UPDATE workflow_versions SET definition_json=%s WHERE id=%s",
                (pg_store._json(_definition("tampered")), published["version_id"]))


def test_duplicate_version_is_rejected_by_unique_key(pg_store):
    """``UNIQUE (workflow_id, version)``: không thể có hai bản cùng số."""
    import psycopg

    _seed_workflow(pg_store, _definition(), status="published")
    with pg_store._conn() as c:
        publish_version(c.cursor(), WF, _definition("a"), published_by="x", version="2.0.0")
    with pytest.raises(psycopg.errors.UniqueViolation):
        with pg_store._conn() as c:
            publish_version(c.cursor(), WF, _definition("b"), published_by="x",
                            version="2.0.0")


# ── 4. Cổng chất lượng: chữ ký buộc vào hash định nghĩa ─────────────────────

@pytest.fixture
def gate_key(monkeypatch):
    """Khoá ký gate cho test (dẫn xuất từ vault key như production)."""
    monkeypatch.setenv("AGENTOPS_VAULT_KEY", "unit-test-vault-key-not-a-secret")
    return True


def test_publish_accepts_a_gate_signed_for_the_same_definition(pg_store, gate_key):
    _seed_workflow(pg_store, _definition("v1"), status="published")
    defn = _definition("v1")
    token = sign_gate(WF, definition_hash(defn), issued_by="trial")
    with pg_store._conn() as c:
        out = publish_version(c.cursor(), WF, defn, published_by="finance.lead",
                              gate_signature=token, require_gate=True)
    assert out["version"] == "1.0.0"
    assert _version_row(pg_store, out["version_id"])["definition_hash"] == definition_hash(defn)


def test_publish_is_refused_when_definition_changed_after_the_gate(pg_store, gate_key):
    """Trial PASS bản A rồi publish bản B ⇒ CHẶN (hash_mismatch), không ghi hàng nào."""
    _seed_workflow(pg_store, _definition("A"), status="published")
    token = sign_gate(WF, definition_hash(_definition("A")), issued_by="trial")
    with pytest.raises(PublishRefused) as err:
        with pg_store._conn() as c:
            publish_version(c.cursor(), WF, _definition("B"),
                            published_by="finance.lead", gate_signature=token)
    assert err.value.reason == "hash_mismatch"
    with pg_store._conn() as c:
        row = pg_store._fetchone(
            c, "SELECT COUNT(*) AS n FROM workflow_versions WHERE workflow_id=%s", (WF,))
    assert int(row["n"]) == 0, "bản bị chặn vẫn được ghi vào bảng"


def test_publish_is_refused_when_the_gate_expired(pg_store, gate_key):
    _seed_workflow(pg_store, _definition(), status="published")
    defn = _definition()
    token = sign_gate(WF, definition_hash(defn), ttl_seconds=1, now=1_000_000)
    with pytest.raises(PublishRefused) as err:
        with pg_store._conn() as c:
            publish_version(c.cursor(), WF, defn, gate_signature=token)
    assert err.value.reason == "expired"


def test_publish_is_refused_for_a_forged_or_foreign_gate(pg_store, gate_key):
    _seed_workflow(pg_store, _definition(), status="published")
    defn = _definition()
    good = sign_gate(WF, definition_hash(defn))
    forged = good[:-4] + ("aaaa" if not good.endswith("aaaa") else "bbbb")
    with pytest.raises(PublishRefused) as err:
        with pg_store._conn() as c:
            publish_version(c.cursor(), WF, defn, gate_signature=forged)
    assert err.value.reason == "bad_signature"

    other_wf = sign_gate("finance.someone_else", definition_hash(defn))
    with pytest.raises(PublishRefused) as err:
        with pg_store._conn() as c:
            publish_version(c.cursor(), WF, defn, gate_signature=other_wf)
    assert err.value.reason == "workflow_mismatch"


def test_publish_is_refused_when_a_gate_is_required_but_absent(pg_store):
    _seed_workflow(pg_store, _definition(), status="published")
    with pytest.raises(PublishRefused) as err:
        with pg_store._conn() as c:
            publish_version(c.cursor(), WF, _definition(), require_gate=True)
    assert err.value.reason == "gate_required"


def test_gate_fails_closed_without_a_signing_key(pg_store, monkeypatch):
    """Không có khoá ⇒ chữ ký KHÔNG kiểm được ⇒ coi như KHÔNG đạt (fail-closed)."""
    from services.runtime.workflow_versions import gate as gate_mod

    monkeypatch.setattr(gate_mod, "_gate_key", lambda: None)
    assert gate_mod.verify_gate("gate1.x.y", WF, "deadbeef").reason == "no_key"
    with pytest.raises(gate_mod.GateKeyUnavailable):
        gate_mod.sign_gate(WF, "deadbeef")


# ── 5. Lịch chạy ghim theo pin_policy ───────────────────────────────────────

def _seed_schedule(store, *, pin_policy: str, pinned_version_id: str | None = None,
                   wf_id: str = WF, sched_id: str = "sch_t26") -> None:
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO workflow_schedules (id, tenant_id, workflow_id, cron, pin_policy, "
            "pinned_version_id, cron_expression, enabled, created_by) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (sched_id, "fptshop", wf_id, "0 8 * * *", pin_policy, pinned_version_id,
             "0 8 * * *", True, "finance.lead"),
        )


def test_schedule_latest_published_follows_the_newest_version(pg_store):
    _seed_workflow(pg_store, _definition("v1"), status="published")
    with pg_store._conn() as c:
        cur = c.cursor()
        publish_version(cur, WF, _definition("v1"), published_by="finance.lead")
        newest = publish_version(cur, WF, _definition("v2"), published_by="finance.lead")
    _seed_schedule(pg_store, pin_policy="latest_published")
    with pg_store._conn() as c:
        assert resolve_pin_for_schedule(c.cursor(), WF) == newest["version_id"]


def test_schedule_pinned_policy_stays_on_its_version(pg_store):
    """``pinned`` ⇒ lịch KHÔNG tự nhảy sang bản mới (chính là điểm của policy)."""
    _seed_workflow(pg_store, _definition("v1"), status="published")
    with pg_store._conn() as c:
        cur = c.cursor()
        old = publish_version(cur, WF, _definition("v1"), published_by="finance.lead")
        publish_version(cur, WF, _definition("v2"), published_by="finance.lead")
    _seed_schedule(pg_store, pin_policy="pinned", pinned_version_id=old["version_id"])
    with pg_store._conn() as c:
        assert resolve_pin_for_schedule(c.cursor(), WF) == old["version_id"]


def test_schedule_without_rows_falls_back_to_latest_published(pg_store):
    _seed_workflow(pg_store, _definition("v1"), status="published")
    with pg_store._conn() as c:
        newest = publish_version(c.cursor(), WF, _definition("v1"),
                                 published_by="finance.lead")
    with pg_store._conn() as c:
        assert resolve_pin_for_schedule(c.cursor(), WF) == newest["version_id"]


def test_resolve_pin_ignores_snapshot_rows(pg_store):
    """Snapshot của draft KHÔNG được coi là 'bản publish mới nhất'."""
    _seed_workflow(pg_store, _definition())
    pg_store.create_run(workflow_id=WF, workflow_version="", inputs={},
                        workspace="/tmp/t26", initiator="finance.lead")
    with pg_store._conn() as c:
        assert resolve_pin(c.cursor(), WF) is None


def test_scheduled_run_pins_per_policy(pg_store, monkeypatch):
    """Đường lịch (``create_scheduled_run``) ghim bản ``pinned``, không 1.0.0 cứng.

    Theo đúng khuôn của ``test_session_gate_no_dispatch_pg.py``: ``Store()`` trong
    activity resolve DSN từ env, nên trỏ env vào DB clone của test.
    """
    import asyncio

    from services.runtime.workflow import create_scheduled_run

    _seed_workflow(pg_store, _definition("v1"), status="published")
    with pg_store._conn() as c:
        cur = c.cursor()
        old = publish_version(cur, WF, _definition("v1"), published_by="finance.lead")
        publish_version(cur, WF, _definition("v2"), published_by="finance.lead")
    _seed_schedule(pg_store, pin_policy="pinned", pinned_version_id=old["version_id"])

    monkeypatch.setenv("AGENTOS_DB_URL", pg_store.dsn)
    out = asyncio.run(create_scheduled_run(WF, {"department_scope": ["finance"]}))
    assert _run_row(pg_store, out["run_id"])["workflow_version_id"] == old["version_id"]
    assert _run_row(pg_store, out["run_id"])["workflow_version"] == "1.0.0"
