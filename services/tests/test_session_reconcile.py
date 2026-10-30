"""session_reconcile — typed producer + the legacy dead-list adapter.

``probe_outcomes`` is the typed producer every new consumer must use: it returns a
``ProbeOutcome`` for EVERY key, so ``unknown`` is visible instead of being flattened into
"not dead". ``probe_liveness`` is the legacy adapter kept for the pre-typed route/run-gate
callers (their envelope migration is a later operation of this package); it exposes only
the POSITIVE-dead rows in the historical ``[{session_key, reason, owner}]`` shape.

These tests pin BOTH sides, because the whole point of the adapter is that today's
behaviour is unchanged while the typed contract is available underneath.
"""
import asyncio
import time

import pytest

from services.runtime import session_reconcile as sr
from services.runtime.session_probe_types import ProbeReason, ProbeStatus
from services.runtime.session_vault_probe import ProbeContext

_SENTINEL_BROWSER = object()  # non-None → no pool acquisition is attempted
_PATTERN = "dashboard|home"


def _ctx(key: str, **over) -> ProbeContext:
    base = dict(
        session_key=key,
        actor="user1",
        revoked=False,
        status="captured",
        expires_at=time.time() + 3600,
        target_url="https://portal/",
        success_pattern=_PATTERN,
        target_source="catalog",
        storage_state={"cookies": [{"n": 1}]},
        blob_decoded=True,
        credential_generation=0,
    )
    base.update(over)
    return ProbeContext(**base)


class FakeVault:
    def __init__(self, contexts: dict):
        self._contexts = contexts
        self.expired: list[str] = []

    def probe_context(self, key, *, tenant_id=None):
        return self._contexts.get(key)

    def mark_expired(self, key, *, tenant_id=None, expected_generation=None):
        self.expired.append(key)
        return True

    def read_meta(self, key, *, tenant_id=None):
        return {"actor": "user1"}

    def _read_meta(self, key, *, tenant_id=None):
        return {"actor": "user1"}


def _mock_probe(monkeypatch, reason: ProbeReason, evidence=None):
    """Replace the BROWSER producer with a scripted typed outcome."""
    from services.runtime.session_probe_types import EvidenceKind, TargetSource, make_outcome

    default_evidence = {
        ProbeReason.VERIFIED: EvidenceKind.SUCCESS_PATTERN,
        ProbeReason.AUTH_REQUIRED: EvidenceKind.AUTH_DOM,
        ProbeReason.SETTLE_CAP_EXHAUSTED: EvidenceKind.NONE,
        ProbeReason.TIMEOUT: EvidenceKind.INFRA,
    }

    async def _probe(storage_state, target_url, *, session_key, **kw):
        return make_outcome(
            session_key, reason=reason, target_source=TargetSource.CATALOG,
            evidence_kind=evidence or default_evidence[reason],
        )

    monkeypatch.setattr("services.runtime.session_probe.probe_session_outcome", _probe)


# ── legacy adapter behaviour (unchanged contract) ────────────────────────────

def test_dead_session_marked_expired_and_returned(monkeypatch):
    _mock_probe(monkeypatch, ProbeReason.AUTH_REQUIRED)  # portal bounced to login → dead
    v = FakeVault({"sess_dead": _ctx("sess_dead")})
    dead = asyncio.run(sr.probe_liveness(v, ["sess_dead"], tenant_id="t1",
                                         browser=_SENTINEL_BROWSER))
    assert v.expired == ["sess_dead"], "dead session must be marked expired (status written)"
    assert dead == [{"session_key": "sess_dead", "reason": "expired", "owner": "user1"}]


def test_alive_session_kept(monkeypatch):
    _mock_probe(monkeypatch, ProbeReason.VERIFIED)
    v = FakeVault({"s_ok": _ctx("s_ok")})
    dead = asyncio.run(sr.probe_liveness(v, ["s_ok"], tenant_id="t1", browser=_SENTINEL_BROWSER))
    assert v.expired == [] and dead == []


def test_unprobeable_key_is_not_reported_dead(monkeypatch):
    """No session row (or nothing probeable) → the legacy list stays empty, exactly as
    before. The typed producer still reports it, as the next test shows."""
    _mock_probe(monkeypatch, ProbeReason.AUTH_REQUIRED)  # would be dead IF probed
    v = FakeVault({"s_nomat": None})
    dead = asyncio.run(sr.probe_liveness(v, ["s_nomat"], browser=_SENTINEL_BROWSER))
    assert dead == [] and v.expired == []


def test_mixed_batch(monkeypatch):
    from services.runtime.session_probe_types import EvidenceKind, TargetSource, make_outcome

    async def _probe(storage_state, target_url, *, session_key, **kw):
        dead = target_url == "https://dead/"
        return make_outcome(
            session_key,
            reason=ProbeReason.AUTH_REQUIRED if dead else ProbeReason.VERIFIED,
            target_source=TargetSource.CATALOG,
            evidence_kind=EvidenceKind.AUTH_DOM if dead else EvidenceKind.SUCCESS_PATTERN,
        )

    monkeypatch.setattr("services.runtime.session_probe.probe_session_outcome", _probe)
    v = FakeVault({
        "live": _ctx("live", target_url="https://live/"),
        "dead": _ctx("dead", target_url="https://dead/"),
    })
    dead = asyncio.run(sr.probe_liveness(v, ["live", "dead"], browser=_SENTINEL_BROWSER))
    assert v.expired == ["dead"]
    assert {d["session_key"] for d in dead} == {"dead"}


def test_empty_keys_noop():
    assert asyncio.run(sr.probe_liveness(FakeVault({}), [])) == []
    assert asyncio.run(sr.probe_liveness(FakeVault({}), None)) == []


def test_context_read_error_is_not_reported_dead(monkeypatch):
    _mock_probe(monkeypatch, ProbeReason.VERIFIED)

    class BoomVault(FakeVault):
        def probe_context(self, key, *, tenant_id=None):
            raise RuntimeError("decrypt boom")

    v = BoomVault({"s": _ctx("s")})
    dead = asyncio.run(sr.probe_liveness(v, ["s"], browser=_SENTINEL_BROWSER))
    assert dead == [] and v.expired == []


def test_metadata_dead_is_reported_with_its_own_legacy_reason(monkeypatch):
    """A revoked row keeps the legacy ``revoked`` reason (not "expired"), and its status is
    NOT rewritten — it is already terminal."""
    _mock_probe(monkeypatch, ProbeReason.VERIFIED)
    v = FakeVault({"s_rev": _ctx("s_rev", revoked=True)})
    dead = asyncio.run(sr.probe_liveness(v, ["s_rev"], browser=_SENTINEL_BROWSER))
    assert dead == [{"session_key": "s_rev", "reason": "revoked", "owner": "user1"}]
    assert v.expired == []


def test_browser_unavailable_is_not_reported_dead(monkeypatch):
    """browser=None → the producer must ACQUIRE a pooled browser; if acquisition fails the
    typed outcome is unknown/PROBE_UNAVAILABLE, so the legacy list stays empty (no session
    is false-killed on probe infrastructure)."""
    _mock_probe(monkeypatch, ProbeReason.AUTH_REQUIRED)  # would be dead if it ever ran

    async def _boom(*a, **k):
        raise RuntimeError("browser pool unavailable")

    monkeypatch.setattr("services.runtime.browser_pool_client.acquire_browser", _boom,
                        raising=False)
    v = FakeVault({"s": _ctx("s")})
    dead = asyncio.run(sr.probe_liveness(v, ["s"], tenant_id="t1"))  # browser=None
    assert dead == [] and v.expired == []


# ── typed producer (what new consumers use) ──────────────────────────────────

def test_typed_producer_exposes_unknown_that_the_legacy_list_hides(monkeypatch):
    _mock_probe(monkeypatch, ProbeReason.SETTLE_CAP_EXHAUSTED)
    v = FakeVault({"s_slow": _ctx("s_slow"), "s_gone": None})
    outcomes = asyncio.run(
        sr.probe_outcomes(v, ["s_slow", "s_gone"], browser=_SENTINEL_BROWSER)
    )
    assert outcomes["s_slow"].status is ProbeStatus.UNKNOWN
    assert outcomes["s_slow"].reason is ProbeReason.SETTLE_CAP_EXHAUSTED
    assert outcomes["s_gone"].reason is ProbeReason.UNPROBEABLE
    assert all(o.blocks_run for o in outcomes.values())
    # ... while the legacy adapter reports nothing dead for the same state.
    assert asyncio.run(sr.probe_liveness(v, ["s_slow", "s_gone"],
                                         browser=_SENTINEL_BROWSER)) == []


def test_reconcile_all_summarises_dead_and_unknown(monkeypatch):
    _mock_probe(monkeypatch, ProbeReason.AUTH_REQUIRED)

    # reconcile_all takes no ``browser`` → the producer ACQUIRES one under the 3 s
    # POOL_ACQUIRE_TIMEOUT_MS. Unstubbed, that launched a REAL Chromium: under a loaded
    # ``-n 8`` run the launch overran 3 s, ``s_dead`` became unknown/PROBE_UNAVAILABLE and
    # the summary flipped (#1578). Acquisition outcomes have their own tests (above and
    # test_session_probe_outcome); here the pool hands back a browser deterministically.
    class _PooledBrowser:
        closed = False

        async def close(self):
            _PooledBrowser.closed = True

    async def _acquire(pw, **kw):
        return _PooledBrowser(), True

    monkeypatch.setattr("services.runtime.browser_pool_client.acquire_browser", _acquire,
                        raising=False)

    class ListingVault(FakeVault):
        def list_sessions(self, *, tenant_id=None, is_admin=False):
            return [
                {"key": "s_dead", "target_url": "https://portal/", "status": "captured"},
                {"key": "s_none", "target_url": "https://portal/", "status": "captured"},
                {"key": "s_skip", "target_url": None, "status": "captured"},
                {"key": "s_rev", "target_url": "https://portal/", "status": "revoked"},
            ]

    v = ListingVault({"s_dead": _ctx("s_dead"), "s_none": None})
    summary = asyncio.run(sr.reconcile_all(v, tenant_id="t1"))
    assert summary["probed"] == 2
    assert summary["marked_expired"] == 1
    assert summary["dead"] == [{"session_key": "s_dead", "reason": "expired",
                                "owner": "user1"}]
    assert summary["unknown"] == ["s_none"]
    assert _PooledBrowser.closed, "the batch-owned browser must be released"


# ── recording-bound session resolution (unchanged, still part of this surface) ─

def test_collect_recording_session_keys_resolves_from_recordings():
    """A recording-replay fetch step's session is bound on the recording — resolve it
    so the preflight probe covers it (the report_frt_portal case)."""
    import contextlib
    from services.runtime.session_preflight import collect_recording_session_keys

    class FakeStore:
        def _conn(self):
            return contextlib.nullcontext()

        def _fetchall(self, c, sql, params):
            assert "skill_recordings" in sql and "tenant_id" in sql and params == (["rec_x"], "t1")
            return [{"session_ref": "sess_A"}, {"session_ref": None}]

        def _row(self, r):
            return r

    defn = {"steps": [{"id": "report", "config": {"skill_spec": {"operations": [
        {"kind": "fetch", "params": {"recording_id": "rec_x", "access_method": "browser_recording"}}]}}}]}
    assert collect_recording_session_keys(defn, FakeStore(), "t1") == {"sess_A"}


def test_collect_recording_session_keys_none_when_no_recording():
    from services.runtime.session_preflight import collect_recording_session_keys

    class NoStore:
        def _conn(self):
            raise AssertionError("must not query when the def has no recording_id")

    assert collect_recording_session_keys({"steps": [{"id": "s"}]}, NoStore()) == set()
