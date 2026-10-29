"""A machine's policy pack is re-signed before it expires (spec edge-policy-pack-renewal).

The incident (2026-10-29): every active pack on CI had expired, because
`policy_pack.publish` signs once with a 24 h TTL and nothing signed again — the
Cowork host fails closed with `policy_invalid:expired`. No test had ever let time
pass the TTL. These do, by handing `now` to `policy_renewal.fresh_pack` (no
sleeps), or by ageing the stored row when the real route reads the real clock.

| Test | Red when… |
|---|---|
| `test_r1_a_pack_is_renewed_once_half_its_ttl_is_gone` | `fresh_pack` stops renewing (returns `active_pack`) |
| `test_r2_renewal_changes_only_version_times_and_signature` | the body is rebuilt instead of copied |
| `test_r3_concurrent_hand_outs_renew_exactly_once` | the advisory lock or the re-read under it goes |
| `test_r4_a_retired_pack_is_not_renewed` | renewal resurrects a retired scope |
| `test_r4_revoked_or_denylisted_machines_cause_no_renewal` | the route renews before the status/denylist check |
| `test_r5_a_signing_failure_hands_out_the_current_pack` | the SAVEPOINT / error path goes |
| `test_r6_the_renewal_is_counted` | the metric goes |
| `test_presence_reports_the_renewed_version` | presence keeps reading `active_pack` |
"""
from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone

import pytest
from prometheus_client import REGISTRY

from services.runtime.devices import config as device_config
from services.runtime.devices import credentials as credentials_module
from services.runtime.devices import denylist as denylist_module
from services.runtime.devices import policy_pack as policy
from services.runtime.devices import policy_renewal
from services.runtime.devices import registry as registry_module
from services.tests._de_support import (
    OWNER, TENANT, device_client, device_env, seed_device,
)

INTERNAL_TOKEN = "test-internal-token"  # noqa: S105 - test fixture, not a secret
AUTH = {"Authorization": f"Bearer {INTERNAL_TOKEN}"}

GRANTS = [{"id": "g_reports_rw", "root": "C:/Users/kế toán/Báo cáo", "mode": "read_write"}]
CAPS = ["replay_web", "file.read", "file.write"]


@pytest.fixture()
def env(monkeypatch):
    device_env(monkeypatch)


@pytest.fixture()
def client(pg_store, monkeypatch):
    device_env(monkeypatch)
    monkeypatch.setenv("AGENTOS_EDGE_INTERNAL_TOKEN", INTERNAL_TOKEN)
    yield from device_client(pg_store)


def _publish(pg_store, device_id: str) -> dict:
    """A device-scoped pack with a folder grant, read origins and write=grant (R-2)."""
    with pg_store._conn() as c:
        return policy.publish(
            pg_store, c, tenant_id=TENANT, scope_kind=policy.SCOPE_DEVICE,
            scope_ref=device_id, capabilities=CAPS, user_sub=OWNER, device_id=device_id,
            grants=GRANTS, origins=["https://portal.example.test"],
            read_origins=["https://sheet.example.test"])


def _issued(pack: dict) -> datetime:
    return datetime.fromisoformat(pack["issued_at"].replace("Z", "+00:00"))


def _ttl() -> timedelta:
    return timedelta(hours=device_config.policy_ttl_hours())


def _fresh(pg_store, device_id: str, now: datetime) -> dict | None:
    with pg_store._conn() as c:
        return policy_renewal.fresh_pack(pg_store, c, tenant_id=TENANT,
                                         device_id=device_id, user_sub=OWNER, now=now)


def _rows(pg_store, device_id: str) -> list[dict]:
    with pg_store._conn() as c:
        return [dict(r) for r in pg_store._fetchall(
            c, "SELECT version, status, created_by FROM edge_policy_packs "
               "WHERE tenant_id = ? AND scope_kind = 'device' AND scope_ref = ? "
               "ORDER BY version", (TENANT, device_id))]


def _age(pg_store, device_id: str, *, hours_left: float) -> dict:
    """Move the stored active pack's clock back so it has ``hours_left`` (real clock)."""
    with pg_store._conn() as c:
        current = policy.scope_pack(pg_store, c, tenant_id=TENANT,
                                    scope_kind=policy.SCOPE_DEVICE, scope_ref=device_id)
        expires = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(
            hours=hours_left)
        aged = policy.sign_pack({
            **current,
            "issued_at": (expires - _ttl()).isoformat().replace("+00:00", "Z"),
            "expires_at": expires.isoformat().replace("+00:00", "Z")})
        pg_store._exec(
            c, "UPDATE edge_policy_packs SET policy = ? WHERE tenant_id = ? "
               "AND scope_kind = 'device' AND scope_ref = ? AND status = 'active'",
            (pg_store._json(aged), TENANT, device_id))
    return aged


def _metric(scope_kind: str, outcome: str) -> float:
    return REGISTRY.get_sample_value(
        "agentos_edge_policy_renewed_total",
        {"scope_kind": scope_kind, "outcome": outcome}) or 0.0


def _without_renewed_fields(pack: dict) -> str:
    return policy.canonical_json({k: v for k, v in pack.items() if k not in (
        "policy_version", "issued_at", "expires_at", "signature")})


# ── R-1: time passes, the pack does not expire ──────────────────────────────

def test_r1_a_pack_is_renewed_once_half_its_ttl_is_gone(pg_store, env):
    device_id = seed_device(pg_store)
    original = _publish(pg_store, device_id)
    t0, ttl, v1 = _issued(original), _ttl(), original["policy_version"]

    early = _fresh(pg_store, device_id, t0 + ttl * 0.4)
    assert early["policy_version"] == v1
    assert early == original

    for factor, expected_version in ((0.6, v1 + 1), (10, v1 + 2)):
        now = t0 + ttl * factor
        renewed = _fresh(pg_store, device_id, now)
        assert renewed["policy_version"] == expected_version
        expires = datetime.fromisoformat(renewed["expires_at"].replace("Z", "+00:00"))
        assert expires > now
        assert policy.verify_pack(renewed) is True
        # What the next hand-out reads is the renewed row, not a recomputation.
        assert _fresh(pg_store, device_id, now) == renewed

    rows = _rows(pg_store, device_id)
    assert [r["version"] for r in rows] == [v1, v1 + 1, v1 + 2]
    assert [r["status"] for r in rows] == ["retired", "retired", "active"]
    assert [r["created_by"] for r in rows] == ["server", "renewal", "renewal"]


# ── R-2: renewal extends, it never re-issues ────────────────────────────────

def test_r2_renewal_changes_only_version_times_and_signature(pg_store, env):
    device_id = seed_device(pg_store)
    original = _publish(pg_store, device_id)
    assert original["grants"] == GRANTS
    assert original["allowlist"]["read_origins"] == ["https://sheet.example.test"]
    assert original["approval"]["write_effects"] == policy.APPROVAL_GRANT

    renewed = _fresh(pg_store, device_id, _issued(original) + _ttl() * 2)

    assert renewed["policy_version"] == original["policy_version"] + 1
    assert renewed["signature"]["sig"] != original["signature"]["sig"]
    assert _without_renewed_fields(renewed) == _without_renewed_fields(original)


# ── R-3: many replicas, many machines, one renewal ──────────────────────────

def test_r3_concurrent_hand_outs_renew_exactly_once(pg_store, env):
    import psycopg
    from psycopg.rows import dict_row

    device_id = seed_device(pg_store)
    original = _publish(pg_store, device_id)
    now = _issued(original) + _ttl() * 0.9
    workers = 8
    barrier = threading.Barrier(workers)
    results: list[dict | None] = []
    errors: list[BaseException] = []
    lock = threading.Lock()

    def hand_out() -> None:
        try:
            with psycopg.connect(pg_store.dsn, row_factory=dict_row) as conn:
                barrier.wait(timeout=30)
                pack = policy_renewal.fresh_pack(pg_store, conn, tenant_id=TENANT,
                                                 device_id=device_id, user_sub=OWNER,
                                                 now=now)
                conn.commit()
            with lock:
                results.append(pack)
        except BaseException as exc:  # noqa: BLE001 - surfaced by the assert below
            with lock:
                errors.append(exc)

    threads = [threading.Thread(target=hand_out) for _ in range(workers)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)

    assert errors == []
    rows = _rows(pg_store, device_id)
    assert [r["version"] for r in rows] == [original["policy_version"],
                                           original["policy_version"] + 1]
    assert sum(1 for r in rows if r["status"] == "active") == 1
    # Every caller handed out the one renewed pack.
    assert len(results) == workers
    assert {p["policy_version"] for p in results} == {original["policy_version"] + 1}


# ── R-4: only what is in force, only for a machine entitled to it ──────────

def test_r4_a_retired_pack_is_not_renewed(pg_store, env):
    device_id = seed_device(pg_store)
    original = _publish(pg_store, device_id)
    with pg_store._conn() as c:
        policy.retire_for_device(pg_store, c, tenant_id=TENANT, device_id=device_id)

    assert _fresh(pg_store, device_id, _issued(original) + _ttl() * 2) is None
    assert [r["status"] for r in _rows(pg_store, device_id)] == ["retired"]


def test_r4_revoked_or_denylisted_machines_cause_no_renewal(client, pg_store):
    c, _ = client
    revoked = seed_device(pg_store, pubkey="2" * 43)
    denied = seed_device(pg_store, pubkey="3" * 43)
    for device_id in (revoked, denied):
        _publish(pg_store, device_id)
        _age(pg_store, device_id, hours_left=1)
    with pg_store._conn() as conn:
        pg_store._exec(conn, "UPDATE edge_devices SET status = 'revoked' "
                             "WHERE device_id = ?", (revoked,))
        registry_module.set_credential_kid(pg_store, conn, device_id=denied,
                                           credential_kid="dck_0123456789abcdef")
        denylist_module.deny(pg_store, conn, device_id=denied,
                             credential_kid="dck_0123456789abcdef")

    for device_id in (revoked, denied):
        hello = c.get(f"/internal/edge/devices/{device_id}", headers=AUTH)
        presence = c.post(f"/internal/edge/devices/{device_id}/presence", headers=AUTH)
        assert hello.status_code == 200 and presence.status_code == 200
        assert presence.json()["active"] is (device_id == denied)
        assert len(_rows(pg_store, device_id)) == 1, device_id

    assert c.get(f"/internal/edge/devices/{denied}", headers=AUTH).json() == {
        "device_id": denied, "status": "revoked"}


# ── R-5: a failed renewal is loud, and the machine keeps its current pack ──

def test_r5_a_signing_failure_hands_out_the_current_pack(pg_store, env, monkeypatch):
    device_id = seed_device(pg_store)
    original = _publish(pg_store, device_id)
    before = _metric("device", "error")

    def broken(_document):
        raise credentials_module.DeviceCredentialError("signing key unavailable")

    monkeypatch.setattr(policy, "sign_pack", broken)
    with pg_store._conn() as conn:
        pack = policy_renewal.fresh_pack(pg_store, conn, tenant_id=TENANT,
                                         device_id=device_id, user_sub=OWNER,
                                         now=_issued(original) + _ttl() * 2)
        # The caller's transaction is still usable after the SAVEPOINT rollback.
        assert pg_store._fetchone(conn, "SELECT 1 AS ok")["ok"] == 1

    assert pack == original
    assert _metric("device", "error") == before + 1
    assert [r["version"] for r in _rows(pg_store, device_id)] == [
        original["policy_version"]]


# ── R-6: observable ─────────────────────────────────────────────────────────

def test_r6_the_renewal_is_counted(pg_store, env):
    device_id = seed_device(pg_store)
    original = _publish(pg_store, device_id)
    before = _metric("device", "renewed")

    _fresh(pg_store, device_id, _issued(original) + _ttl() * 0.4)
    assert _metric("device", "renewed") == before
    _fresh(pg_store, device_id, _issued(original) + _ttl() * 0.7)
    assert _metric("device", "renewed") == before + 1


# ── The routes the gateway calls ────────────────────────────────────────────

def test_presence_reports_the_renewed_version(client, pg_store):
    c, _ = client
    device_id = seed_device(pg_store)
    original = _publish(pg_store, device_id)
    assert c.post(f"/internal/edge/devices/{device_id}/presence",
                  headers=AUTH).json()["policy_version"] == original["policy_version"]

    _age(pg_store, device_id, hours_left=1)
    beat = c.post(f"/internal/edge/devices/{device_id}/presence", headers=AUTH).json()
    assert beat == {"device_id": device_id, "active": True,
                    "policy_version": original["policy_version"] + 1}

    hello = c.get(f"/internal/edge/devices/{device_id}", headers=AUTH).json()
    assert hello["policy_pack"]["policy_version"] == original["policy_version"] + 1
    assert policy.verify_pack(hello["policy_pack"]) is True
    assert _without_renewed_fields(hello["policy_pack"]) == _without_renewed_fields(original)


def test_hello_renews_a_pack_that_expired_while_the_machine_was_offline(client, pg_store):
    c, _ = client
    device_id = seed_device(pg_store)
    original = _publish(pg_store, device_id)
    _age(pg_store, device_id, hours_left=-48)

    hello = c.get(f"/internal/edge/devices/{device_id}", headers=AUTH).json()
    pack = hello["policy_pack"]
    assert pack["policy_version"] == original["policy_version"] + 1
    assert datetime.fromisoformat(pack["expires_at"].replace("Z", "+00:00")) > \
        datetime.now(timezone.utc)
    assert policy.verify_pack(pack) is True


# ── Review pass 2: renewal vs the other writers of the same scope ───────────

def _renewal_held_open(pg_store, device_id: str, original: dict):
    """A renewal that has written v+1 but not committed: the scope lock is held."""
    import psycopg
    from psycopg.rows import dict_row

    conn = psycopg.connect(pg_store.dsn, row_factory=dict_row)
    renewed = policy_renewal.renew_scope(
        pg_store, conn, tenant_id=TENANT, scope_kind=policy.SCOPE_DEVICE,
        scope_ref=device_id, now=_issued(original) + _ttl() * 2)
    assert renewed["policy_version"] == original["policy_version"] + 1
    return conn


def _in_thread(target) -> tuple[threading.Thread, list[BaseException]]:
    errors: list[BaseException] = []

    def run() -> None:
        try:
            target()
        except BaseException as exc:  # noqa: BLE001 - surfaced by the caller's assert
            errors.append(exc)

    thread = threading.Thread(target=run)
    thread.start()
    return thread, errors


def test_a_grant_change_during_a_renewal_is_neither_lost_nor_refused(pg_store, env):
    """Red when `publish` stops taking the scope lock: it then computes the same
    MAX+1 as the renewal in flight and dies on uq_edge_policy_packs_scope_version
    (or, a beat later, the renewal copies the old grants over the new ones)."""
    device_id = seed_device(pg_store)
    original = _publish(pg_store, device_id)
    held = _renewal_held_open(pg_store, device_id, original)
    new_grants = [{"id": "g_new", "root": "D:/Xuất", "mode": "read"}]

    def change_grants() -> None:
        with pg_store._conn() as c:
            policy.publish(pg_store, c, tenant_id=TENANT, scope_kind=policy.SCOPE_DEVICE,
                           scope_ref=device_id, capabilities=CAPS, user_sub=OWNER,
                           device_id=device_id, grants=new_grants)

    thread, errors = _in_thread(change_grants)
    thread.join(timeout=1)
    assert thread.is_alive(), "publish must wait for the renewal holding the scope"
    held.commit()
    held.close()
    thread.join(timeout=30)

    assert errors == []
    rows = _rows(pg_store, device_id)
    assert [(r["version"], r["status"]) for r in rows] == [
        (original["policy_version"], "retired"),
        (original["policy_version"] + 1, "retired"),
        (original["policy_version"] + 2, "active")]
    with pg_store._conn() as c:
        assert policy.active_pack(pg_store, c, tenant_id=TENANT, device_id=device_id,
                                  user_sub=OWNER)["grants"] == new_grants


def test_a_revoke_during_a_renewal_leaves_no_active_pack(pg_store, env):
    """Red when `retire_for_device` stops taking the scope lock: its UPDATE's
    snapshot predates the renewal's commit, so the renewed row stays active."""
    device_id = seed_device(pg_store)
    original = _publish(pg_store, device_id)
    held = _renewal_held_open(pg_store, device_id, original)

    def retire() -> None:
        with pg_store._conn() as c:
            policy.retire_for_device(pg_store, c, tenant_id=TENANT, device_id=device_id)

    thread, errors = _in_thread(retire)
    thread.join(timeout=1)
    held.commit()
    held.close()
    thread.join(timeout=30)

    assert errors == []
    assert [r["status"] for r in _rows(pg_store, device_id)] == ["retired", "retired"]
