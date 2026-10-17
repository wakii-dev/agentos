"""P-7 / TD-0372 residue — the carried ``/admin/workers`` surface must not accept a
``skill_type`` it cannot store.

CONTEXT. v3 dropped the ``workers`` skill-type column (OQ-22 / ADR-0058 §6). The
contract surface ``/workers`` already moved on: ``routes_workers.py`` takes
``job_role_id`` and carries no ``skill_type`` at all (that half of the TD-0372
proposed fix is done). The CARRIED admin surface still accepts ``skill_type`` to pick
a config-schema and then DERIVES the value back from the capability links
(``skill_type_for_worker``) on read.

THE BUG these tests pin: a request whose ``skill_type`` disagrees with its
capabilities used to be accepted with 201/200 and then read back carrying a
DIFFERENT value — silent-wrong at the boundary (rules.md §0 invariant 4). The guard
(``_validate_skill_type_matches_capabilities``) makes that 422.

What deliberately stays ACCEPTED: capabilities that derive nothing ("" — a custom
capability outside the prefix table, or none at all). There is no derived value to
contradict there, so rejecting would break the legitimate "custom worker" case the
carried surface exists for.

Red-when-reverted: delete the two ``_validate_skill_type_matches_capabilities``
call sites (or the function body's ``raise``) and
``test_create_mismatched_skill_type_422`` / ``test_update_mismatched_skill_type_422``
fail — they would get 201/200 plus a response whose ``skill_type`` is not what was
sent.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from services.api.app import app, get_store
from services.api.auth import make_dev_token
from services.runtime.workers.worker_seed import seed_workers_to_db

_ADMIN = "admin.platform"

# Worker ids this module creates on the SHARED app store; purged before+after each
# test so the file is order-independent and re-runnable (same contract as
# test_worker_sot_seed.py::_purge_test_workers).
_TEST_WORKER_IDS = (
    "p7_mismatch_worker", "p7_honest_worker", "p7_custom_cap_worker",
    "p7_upd_mismatch_worker",
)


@pytest.fixture
def client():
    return TestClient(app, raise_server_exceptions=False)


def _hdr(username: str) -> dict:
    return {"Authorization": f"Bearer {make_dev_token(username)}"}


def _purge() -> None:
    store = get_store()
    # The per-test clone is migrated but carries no worker seed (boot seeding ran
    # against a different DB); the admin routes need the canonical roster present.
    seed_workers_to_db(store)
    with store._conn() as c:
        for wid in _TEST_WORKER_IDS:
            store._exec(c, "DELETE FROM worker_capabilities WHERE worker_id=?", (wid,))
            store._exec(c, "DELETE FROM workers WHERE worker_id=?", (wid,))


@pytest.fixture(autouse=True)
def _clean():
    _purge()
    yield
    _purge()


class TestCreateGuard:
    def test_create_mismatched_skill_type_422(self, client):
        """``report`` against a ``fetch.*`` capability derives ``fetch`` → reject."""
        resp = client.post("/admin/workers", json={
            "worker_id": "p7_mismatch_worker",
            "display_name": "An Lệch Loại",
            "skill_type": "report",
            "capabilities": ["fetch.p7_invoice"],
            "owner_role": "finance.tax_lead",
        }, headers=_hdr(_ADMIN))
        assert resp.status_code == 422, resp.text
        body = resp.json()["detail"]
        assert body["error"] == "SKILL_TYPE_CAPABILITY_MISMATCH"
        # The message must name BOTH sides so the caller can resolve it.
        assert "'report'" in body["message"] and "'fetch'" in body["message"]

    def test_create_mismatch_persists_nothing(self, client):
        """The rejected create must not leave a half-written worker behind."""
        client.post("/admin/workers", json={
            "worker_id": "p7_mismatch_worker",
            "display_name": "An Lệch Loại",
            "skill_type": "report",
            "capabilities": ["fetch.p7_invoice"],
            "owner_role": "finance.tax_lead",
        }, headers=_hdr(_ADMIN))
        store = get_store()
        with store._conn() as c:
            row = store._fetchone(
                c, "SELECT worker_id FROM workers WHERE worker_id=?",
                ("p7_mismatch_worker",))
        assert row is None

    def test_create_consistent_skill_type_201_and_round_trips(self, client):
        """The honest case still works AND reads back the value that was sent."""
        resp = client.post("/admin/workers", json={
            "worker_id": "p7_honest_worker",
            "display_name": "An Trung Thực",
            "skill_type": "fetch",
            "capabilities": ["fetch.p7_invoice"],
            "owner_role": "finance.tax_lead",
        }, headers=_hdr(_ADMIN))
        assert resp.status_code == 201, resp.text
        assert resp.json()["skill_type"] == "fetch"

    def test_create_underivable_capability_still_accepted(self, client):
        """No derived value ⇒ nothing to contradict ⇒ keep accepting (the carried
        'custom worker' case; also what test_worker_sot_seed.py relies on)."""
        resp = client.post("/admin/workers", json={
            "worker_id": "p7_custom_cap_worker",
            "display_name": "An Tuỳ Biến",
            "skill_type": "transform",
            "capabilities": ["p7custom.cap"],
            "owner_role": "finance.tax_lead",
        }, headers=_hdr(_ADMIN))
        assert resp.status_code == 201, resp.text
        # Honest about what it actually stored: the derivation, which is empty here.
        assert resp.json()["skill_type"] == ""


class TestUpdateGuard:
    def _create_base(self, client) -> None:
        resp = client.post("/admin/workers", json={
            "worker_id": "p7_upd_mismatch_worker",
            "display_name": "An Cập Nhật P7",
            "skill_type": "",
            "capabilities": [],
            "owner_role": "finance.tax_lead",
        }, headers=_hdr(_ADMIN))
        assert resp.status_code == 201, resp.text

    def test_update_mismatched_skill_type_422(self, client):
        """An explicit skill_type is validated against the RESULTING capabilities."""
        self._create_base(client)
        resp = client.put("/admin/workers/p7_upd_mismatch_worker", json={
            "skill_type": "report",
            "capabilities": ["reconcile.p7_bi_cqt"],
        }, headers=_hdr(_ADMIN))
        assert resp.status_code == 422, resp.text
        assert resp.json()["detail"]["error"] == "SKILL_TYPE_CAPABILITY_MISMATCH"

    def test_update_without_skill_type_unaffected(self, client):
        """Omitting skill_type carries the row's derived value — never a 422, even
        when the new capabilities change what it derives."""
        self._create_base(client)
        resp = client.put("/admin/workers/p7_upd_mismatch_worker", json={
            "capabilities": ["reconcile.p7_bi_cqt"],
        }, headers=_hdr(_ADMIN))
        assert resp.status_code == 200, resp.text
        assert resp.json()["skill_type"] == "reconcile"

    def test_update_consistent_skill_type_200(self, client):
        self._create_base(client)
        resp = client.put("/admin/workers/p7_upd_mismatch_worker", json={
            "skill_type": "reconcile",
            "capabilities": ["reconcile.p7_bi_cqt"],
        }, headers=_hdr(_ADMIN))
        assert resp.status_code == 200, resp.text
        assert resp.json()["skill_type"] == "reconcile"
