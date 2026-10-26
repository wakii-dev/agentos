"""Page read per sheet row — the workflow's owning digital worker (spec
cowork-sheet-row-enrich O1; B decision 2026-10-25: chosen for the person, never asked).

``page_read_plan.start`` activates through the ONE owner-binding door
(``routes_teach.activate_taught_workflow``) with the caller's own active personal worker,
created through the roster writer when they have none. Real PostgreSQL, real teach-session
store, real activate gates; MinIO read + Temporal client are the doubles of
``test_page_read_plan``.

Red when removed:
* the owner binding (``start`` back on the inner ``routes_teams_activate.activate``) —
  the published workflow has ``worker_id IS NULL`` (every ``_owner_of`` assertion);
* the advisory lock of ``roster_store.ensure_personal_worker`` — two simultaneous first
  starts mint two workers (``test_two_simultaneous_first_starts_share_one_worker``);
* the ``owner_sub`` / ``visibility`` / ``status`` filter — someone else's, a shared or an
  archived worker is picked.
"""
from __future__ import annotations

import threading
import time

import pytest

from services.runtime.ai import page_read_plan as prp
from services.runtime.ai import page_read_plan_owner as owner_mod
from services.runtime.workers import roster_store
from services.tests.test_page_read_plan import (  # noqa: F401 — fixtures
    OWNER, TENANT, _env, _start, attachment, client, files, grant_read, principal, propose,
    session, signer, store, temporal,
)


def _owner_of(workflow_id: str) -> str | None:
    s = store()
    with s._conn() as c:
        row = s._fetchone(c, "SELECT worker_id, status FROM workflows WHERE id = ?",
                          (workflow_id,))
    assert dict(row)["status"] == "published"
    return dict(row)["worker_id"]


def _workers_of(owner_sub: str) -> list[dict]:
    s = store()
    with s._conn() as c:
        rows = s._fetchall(c, "SELECT worker_id, display_name, owner_sub, visibility, "
                              "status, tenant_id FROM workers WHERE owner_sub = ? "
                              "ORDER BY created_at, worker_id", (owner_sub,))
    return [dict(r) for r in rows]


def _ownerless_published() -> int:
    s = store()
    with s._conn() as c:
        row = s._fetchone(c, "SELECT count(*) AS n FROM workflows WHERE status = 'published' "
                             "AND worker_id IS NULL AND tenant_id = ?", (TENANT,))
    return int(dict(row)["n"])


def _worker(name: str, *, owner: str = OWNER, visibility: str = "personal",
            status: str | None = None) -> str:
    s = store()
    wid = roster_store.create_worker(s, tenant_id=TENANT, owner_sub=owner, display_name=name,
                                     visibility=visibility)
    if status:
        roster_store.patch_worker(s, wid, {"status": status})
    return wid


def test_start_binds_the_callers_oldest_active_personal_worker(files, temporal):
    _worker("An Đã Lưu", status="archived")          # archived — never picked
    _worker("An Dùng Chung", visibility="tenant")      # shared — not the person's own
    _worker("An Của Người", owner="someone.else")      # someone else's personal worker
    mine = _worker("An Sẵn Có")
    time.sleep(0.01)
    _worker("An Sau Này")                              # younger — the oldest wins
    p = propose()
    grant_read()
    out = _start(p)
    assert _owner_of(out["workflow_id"]) == mine
    assert len(_workers_of(OWNER)) == 4                # nothing new was created
    assert _ownerless_published() == 0


def test_start_creates_one_personal_worker_when_the_caller_has_none(files, temporal):
    _worker("An Của Người", owner="someone.else")      # never picked for OWNER
    p = propose()
    grant_read()
    out = _start(p)
    (made,) = _workers_of(OWNER)
    assert made["worker_id"] == _owner_of(out["workflow_id"])
    assert (made["visibility"], made["status"], made["tenant_id"]) == (
        "personal", "active", TENANT)
    assert made["display_name"] == owner_mod.owner_name(principal()) == \
        "An Trợ Lý Finance"
    assert session(p)["activation"]["workflow_id"] == out["workflow_id"]
    assert _ownerless_published() == 0


def test_two_starts_of_the_same_person_share_one_worker(files, temporal):
    first = propose()
    second = propose(att={**attachment(), "attachment_id": "att_" + "b" * 16},
                     text="cập nhật lượt reaction")
    assert first.teach_session_id != second.teach_session_id
    grant_read()
    a, b = _start(first), _start(second)
    assert a["workflow_id"] != b["workflow_id"]
    (made,) = _workers_of(OWNER)
    assert _owner_of(a["workflow_id"]) == _owner_of(b["workflow_id"]) == made["worker_id"]
    assert _ownerless_published() == 0


def test_two_simultaneous_first_starts_share_one_worker(monkeypatch):
    """The lookup + insert hold the store's advisory lock: the second caller waits, then
    finds the first one's row (the delay widens the race window the lock closes)."""
    real = roster_store.create_worker

    def slow(*args, **kwargs):
        time.sleep(0.3)
        return real(*args, **kwargs)

    monkeypatch.setattr(roster_store, "create_worker", slow)
    got: list[str] = []
    errors: list[BaseException] = []
    gate = threading.Barrier(2)

    def one() -> None:
        try:
            gate.wait()
            got.append(owner_mod.personal_owner(principal()))
        except BaseException as exc:  # noqa: BLE001 — surfaced by the assertion below
            errors.append(exc)

    threads = [threading.Thread(target=one) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert not errors and len(got) == 2 and got[0] == got[1]
    assert [w["worker_id"] for w in _workers_of(OWNER)] == [got[0]]


def test_a_name_another_person_holds_is_disambiguated():
    taken = owner_mod.owner_name(principal())
    _worker(taken, owner="someone.else")
    wid = owner_mod.personal_owner(principal())
    (made,) = _workers_of(OWNER)
    assert made["worker_id"] == wid and made["display_name"] != taken
    assert made["display_name"].startswith(taken)


def test_an_activation_without_its_run_gets_the_owner_on_the_next_start(files, temporal,
                                                                        monkeypatch):
    """Activated, then the run start failed: the next ``start`` reuses that workflow and
    binds the owner (``assign_workflow_owner``) instead of trusting whatever it holds."""
    from services.api import routes_runs

    p = propose()
    grant_read()
    calls = {"n": 0}
    real_client = routes_runs._get_temporal_client

    async def flaky():
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("temporal down")
        return await real_client()

    monkeypatch.setattr(routes_runs, "_get_temporal_client", flaky)
    with pytest.raises(Exception):  # noqa: B017 — the canonical run-start refusal
        _start(p)
    workflow_id = session(p)["activation"]["workflow_id"]
    s = store()
    with s._conn() as c:  # a workflow left ownerless by the pre-fix code path
        s._exec(c, "UPDATE workflows SET worker_id = NULL WHERE id = ?", (workflow_id,))
    out = _start(p)
    assert out["workflow_id"] == workflow_id
    assert _owner_of(workflow_id) == _workers_of(OWNER)[0]["worker_id"]
    assert _ownerless_published() == 0


def test_a_caller_who_may_not_hold_a_worker_activates_nothing(files, temporal, monkeypatch):
    from types import SimpleNamespace

    from services.api import authz_evaluator
    from services.api.errors import AppException

    monkeypatch.setattr(authz_evaluator, "authorize",
                        lambda p, key, *a, **k: SimpleNamespace(allow=key != "workers.write"))
    p = propose()
    grant_read()
    with pytest.raises(AppException) as exc:
        _start(p)
    assert exc.value.definition.code == "PERMISSION_DENIED"
    assert not session(p).get("activation") and temporal.started == []
    assert _workers_of(OWNER) == []


def test_start_never_reaches_the_ownerless_inner_door(files, temporal, monkeypatch):
    """``start`` goes through the teach door, never straight to the inner implementation
    (the source of the ownerless published workflows this fix removes)."""
    from services.api import routes_teach

    seen: list[str] = []
    real = routes_teach.activate_taught_workflow

    async def spy(session_id, body, p):
        seen.append(body.worker_id)
        return await real(session_id, body, p)

    monkeypatch.setattr(routes_teach, "activate_taught_workflow", spy)
    p = propose()
    grant_read()
    out = _start(p)
    assert seen == [_owner_of(out["workflow_id"])]
    assert prp.PROPOSAL_KEY in session(p)
