"""The typed ``ProbeOutcome`` contract and the keyed producer (MR394 package 2B).

Three things are pinned here:

1. **The record** — six required non-null fields, four closed enums, closed ``none``
   sentinels instead of ``null``/``""``, and a status↔reason↔evidence coherence rule that
   rejects an incoherent triple at construction (fail-loud, never silent-wrong).
2. **The metadata gate** — what can be decided WITHOUT a browser (revoked / expired /
   absent row / never captured) and what is deliberately inconclusive (a captured row
   whose TTL still looks fine: only the portal knows).
3. **The keyed producer** — every requested key gets an outcome, a dead verdict converges
   stored status, an ``unknown`` never writes status, and no absence maps to ``alive``.
"""
from __future__ import annotations

import asyncio
import logging
import time

import pytest
from pydantic import ValidationError

from services.runtime.session_outcome import (
    metadata_outcome,
    policy_outcome,
    probe_session_outcome_for_key,
    probe_session_outcomes,
)
from services.runtime.session_probe_types import (
    EvidenceKind,
    ProbeOutcome,
    ProbeReason,
    ProbeStatus,
    TargetSource,
    iso_now,
    make_outcome,
)
from services.runtime.session_vault_probe import ProbeContext

_PATTERN = "dashboard|home"
_TARGET = "https://portal.example.test/"


def _ctx(**over) -> ProbeContext:
    base = dict(
        session_key="sess_1",
        actor="owner.a",
        revoked=False,
        status="captured",
        expires_at=time.time() + 3600,
        target_url=_TARGET,
        success_pattern=_PATTERN,
        target_source="catalog",
        storage_state={"cookies": [{"name": "SSO", "value": "x"}]},
        blob_decoded=True,
        credential_generation=0,
    )
    base.update(over)
    return ProbeContext(**base)


class FakeVault:
    """Vault double exposing exactly the surface the producer uses."""

    def __init__(self, contexts: dict[str, ProbeContext | None], *, boom: bool = False):
        self._contexts = contexts
        self._boom = boom
        self.expired: list[str] = []
        self.expired_generations: list[tuple[str, int | None]] = []
        self.metas: dict[str, dict] = {}

    def probe_context(self, key, *, tenant_id=None):
        if self._boom:
            raise RuntimeError("decrypt boom")
        return self._contexts.get(key)

    def mark_expired(self, key, *, tenant_id=None, expected_generation=None):
        self.expired.append(key)
        self.expired_generations.append((key, expected_generation))
        return True

    def read_meta(self, key, *, tenant_id=None):
        return self.metas.get(key, {"actor": "owner.a"})

    def record_auth_gate(self, key, side, target, *, tenant_id=None):
        # R-10 / D-5 write-back seam — record the observed side + target so tests can assert.
        self.metas.setdefault(key, {}).update(
            {"observed_auth_gate": side, "observed_auth_gate_target": target})

    def mark_probe_alive(self, key, *, tenant_id=None, expected_generation=None):
        # R-11 / D-6 write-back seam — record the ALIVE stamp (+ generation guard) so the
        # producer's ALIVE path exercises a real method rather than a swallowed AttributeError.
        self.metas.setdefault(key, {}).update(
            {"last_probe_alive_at": time.time(), "probe_alive_generation": expected_generation})


def test_write_back_failures_do_not_log_exception_messages(caplog):
    caplog.set_level(logging.WARNING, logger="agentos.runtime.session_outcome")
    sensitive_url = (
        "https://userinfo-secret@portal.example.test/report?query-secret=1#fragment-secret"
    )

    class FailingWriteVault(FakeVault):
        def mark_probe_alive(self, key, *, tenant_id=None, expected_generation=None):
            raise RuntimeError(f"alive write failed at {sensitive_url}")

        def mark_expired(self, key, *, tenant_id=None, expected_generation=None):
            raise ValueError(f"expired write failed at {sensitive_url}")

    from services.tests._probe_fakes import (
        FakeProbeClock,
        Phase,
        ScriptedBrowser,
        ScriptedPage,
    )

    clock = FakeProbeClock()
    alive_vault = FailingWriteVault({"sess_alive": _ctx(session_key="sess_alive")})
    alive = asyncio.run(
        probe_session_outcomes(
            alive_vault,
            ["sess_alive"],
            tenant_id="t1",
            browser=ScriptedBrowser(
                ScriptedPage(clock, [Phase(0, "https://portal.example.test/dashboard")]),
                clock=clock,
            ),
        )
    )
    assert alive["sess_alive"].status is ProbeStatus.ALIVE

    dead_vault = FailingWriteVault({
        "sess_dead": _ctx(session_key="sess_dead", expires_at=time.time() - 5),
    })
    dead = asyncio.run(
        probe_session_outcomes(dead_vault, ["sess_dead"], tenant_id="t1")
    )
    assert dead["sess_dead"].status is ProbeStatus.DEAD

    for secret in ("userinfo-secret", "query-secret", "fragment-secret"):
        assert secret not in caplog.text
    assert "mark_probe_alive failed for sess_alive (exception_type=RuntimeError)" in caplog.text
    assert "mark_expired failed for sess_dead (exception_type=ValueError)" in caplog.text


# ── 1. the record ────────────────────────────────────────────────────────────

def test_outcome_has_exactly_the_six_required_fields():
    outcome = make_outcome(
        "sess_1", reason=ProbeReason.VERIFIED, target_source=TargetSource.CATALOG,
        evidence_kind=EvidenceKind.SUCCESS_PATTERN,
    )
    payload = outcome.model_dump(mode="json")
    assert set(payload) == {
        "session_key", "status", "reason", "checked_at", "target_source", "evidence_kind",
    }
    assert all(value is not None for value in payload.values())
    assert payload["status"] == "alive" and payload["reason"] == "VERIFIED"
    assert payload["target_source"] == "catalog"
    assert payload["evidence_kind"] == "success_pattern"


def test_closed_enum_values():
    assert [s.value for s in ProbeStatus] == ["alive", "dead", "unknown"]
    assert [r.value for r in ProbeReason] == [
        "VERIFIED", "REVOKED", "EXPIRED", "AUTH_REQUIRED", "TIMEOUT", "PROBE_UNAVAILABLE",
        "NAVIGATION_ERROR", "SETTLE_CAP_EXHAUSTED", "INVALID_POLICY", "UNPROBEABLE",
        # Tier-4 differential: the target answered anonymously, so the auth-delta oracle
        # cannot separate alive from dead. UNKNOWN + CONFIGURE, never a silent alive.
        "NOT_AUTH_GATED",
    ]
    assert [t.value for t in TargetSource] == ["catalog", "explicit", "captured", "none"]
    assert [e.value for e in EvidenceKind] == [
        "success_pattern", "metadata", "auth_url", "auth_dom", "infra",
        # Tier-4: proof of life from the CONTRAST with an anonymous open, not from a
        # curated URL pattern. Only ever evidences VERIFIED (coherence rule enforces it).
        "auth_delta",
        "none",
    ]


def test_none_sentinels_instead_of_null_or_empty():
    outcome = make_outcome(
        "sess_1", reason=ProbeReason.UNPROBEABLE, target_source=TargetSource.NONE,
        evidence_kind=EvidenceKind.NONE,
    )
    payload = outcome.model_dump(mode="json")
    assert payload["target_source"] == "none" and payload["evidence_kind"] == "none"


@pytest.mark.parametrize("field", ["target_source", "evidence_kind", "status", "reason"])
def test_null_is_rejected_for_every_enum_field(field):
    kwargs = dict(
        session_key="sess_1", status=ProbeStatus.ALIVE, reason=ProbeReason.VERIFIED,
        checked_at=iso_now(), target_source=TargetSource.CATALOG,
        evidence_kind=EvidenceKind.SUCCESS_PATTERN,
    )
    kwargs[field] = None
    with pytest.raises(ValidationError):
        ProbeOutcome(**kwargs)


@pytest.mark.parametrize("value", ["", "   "])
def test_blank_session_key_and_checked_at_are_rejected(value):
    for field in ("session_key", "checked_at"):
        kwargs = dict(
            session_key="sess_1", status=ProbeStatus.ALIVE, reason=ProbeReason.VERIFIED,
            checked_at=iso_now(), target_source=TargetSource.CATALOG,
            evidence_kind=EvidenceKind.SUCCESS_PATTERN,
        )
        kwargs[field] = value
        with pytest.raises(ValidationError):
            ProbeOutcome(**kwargs)


def test_checked_at_must_be_an_aware_iso_instant():
    with pytest.raises(ValidationError):
        ProbeOutcome(
            session_key="s", status=ProbeStatus.ALIVE, reason=ProbeReason.VERIFIED,
            checked_at="2026-07-26T00:00:00", target_source=TargetSource.CATALOG,
            evidence_kind=EvidenceKind.SUCCESS_PATTERN,
        )
    with pytest.raises(ValidationError):
        ProbeOutcome(
            session_key="s", status=ProbeStatus.ALIVE, reason=ProbeReason.VERIFIED,
            checked_at="not-a-timestamp", target_source=TargetSource.CATALOG,
            evidence_kind=EvidenceKind.SUCCESS_PATTERN,
        )


def test_unknown_enum_value_and_extra_field_are_rejected():
    with pytest.raises(ValidationError):
        ProbeOutcome(
            session_key="s", status="maybe", reason=ProbeReason.VERIFIED,
            checked_at=iso_now(), target_source=TargetSource.CATALOG,
            evidence_kind=EvidenceKind.SUCCESS_PATTERN,
        )
    with pytest.raises(ValidationError):
        ProbeOutcome(
            session_key="s", status=ProbeStatus.ALIVE, reason=ProbeReason.VERIFIED,
            checked_at=iso_now(), target_source=TargetSource.CATALOG,
            evidence_kind=EvidenceKind.SUCCESS_PATTERN, alive=True,
        )


def test_incoherent_status_reason_or_evidence_is_rejected():
    """The exact silent-wrong shapes the record exists to prevent."""
    with pytest.raises(ValidationError):  # "alive because the probe timed out"
        ProbeOutcome(
            session_key="s", status=ProbeStatus.ALIVE, reason=ProbeReason.TIMEOUT,
            checked_at=iso_now(), target_source=TargetSource.CATALOG,
            evidence_kind=EvidenceKind.INFRA,
        )
    with pytest.raises(ValidationError):  # "dead with no evidence"
        ProbeOutcome(
            session_key="s", status=ProbeStatus.DEAD, reason=ProbeReason.AUTH_REQUIRED,
            checked_at=iso_now(), target_source=TargetSource.CATALOG,
            evidence_kind=EvidenceKind.NONE,
        )
    with pytest.raises(ValidationError):  # "verified by an auth URL"
        ProbeOutcome(
            session_key="s", status=ProbeStatus.ALIVE, reason=ProbeReason.VERIFIED,
            checked_at=iso_now(), target_source=TargetSource.CATALOG,
            evidence_kind=EvidenceKind.AUTH_URL,
        )


def test_outcome_is_immutable_and_blocks_unless_alive():
    outcome = make_outcome(
        "s", reason=ProbeReason.VERIFIED, target_source=TargetSource.CATALOG,
        evidence_kind=EvidenceKind.SUCCESS_PATTERN,
    )
    with pytest.raises(ValidationError):
        outcome.status = ProbeStatus.DEAD
    assert outcome.blocks_run is False and outcome.is_alive is True
    for reason, evidence in (
        (ProbeReason.REVOKED, EvidenceKind.METADATA),
        (ProbeReason.TIMEOUT, EvidenceKind.INFRA),
        (ProbeReason.SETTLE_CAP_EXHAUSTED, EvidenceKind.NONE),
    ):
        blocking = make_outcome(
            "s", reason=reason, target_source=TargetSource.NONE, evidence_kind=evidence,
        )
        assert blocking.blocks_run is True and blocking.is_alive is False


# ── 2. the metadata gate ─────────────────────────────────────────────────────

def test_absent_row_is_unprobeable_with_none_sentinels():
    outcome = metadata_outcome(None, session_key="sess_gone")
    assert (outcome.status, outcome.reason) == (ProbeStatus.UNKNOWN, ProbeReason.UNPROBEABLE)
    assert outcome.target_source is TargetSource.NONE
    assert outcome.evidence_kind is EvidenceKind.NONE


def test_revoked_row_is_dead_from_metadata():
    outcome = metadata_outcome(_ctx(revoked=True), session_key="sess_1")
    assert (outcome.status, outcome.reason, outcome.evidence_kind) == (
        ProbeStatus.DEAD, ProbeReason.REVOKED, EvidenceKind.METADATA,
    )
    assert outcome.target_source is TargetSource.CATALOG


def test_elapsed_expiry_is_dead_from_metadata():
    outcome = metadata_outcome(_ctx(expires_at=time.time() - 1), session_key="sess_1")
    assert (outcome.status, outcome.reason) == (ProbeStatus.DEAD, ProbeReason.EXPIRED)


def test_revoked_wins_over_expired():
    outcome = metadata_outcome(
        _ctx(revoked=True, expires_at=time.time() - 1), session_key="sess_1"
    )
    assert outcome.reason is ProbeReason.REVOKED


@pytest.mark.parametrize("over", [
    {"status": "active"},          # started, never captured
    {"blob_decoded": False},       # nothing decodable to probe with
])
def test_never_captured_or_undecodable_is_unprobeable(over):
    outcome = metadata_outcome(_ctx(**over), session_key="sess_1")
    assert (outcome.status, outcome.reason) == (ProbeStatus.UNKNOWN, ProbeReason.UNPROBEABLE)
    assert outcome.evidence_kind is EvidenceKind.METADATA


@pytest.mark.parametrize("expires_at", [None, "future"])
def test_captured_row_with_plausible_ttl_is_inconclusive(expires_at):
    """Metadata may only convict. A captured row whose TTL still looks fine — including
    one with NO expiry at all — must fall through to the browser probe instead of being
    trusted (the portal can invalidate server-side at any time)."""
    ctx = _ctx(expires_at=None if expires_at is None else time.time() + 60)
    assert metadata_outcome(ctx, session_key="sess_1") is None


def test_unknown_persisted_target_source_degrades_to_the_none_sentinel():
    outcome = metadata_outcome(_ctx(revoked=True, target_source="wat"), session_key="sess_1")
    assert outcome.target_source is TargetSource.NONE


def test_legacy_null_target_source_is_the_none_sentinel():
    outcome = metadata_outcome(_ctx(revoked=True, target_source=None), session_key="sess_1")
    assert outcome.target_source is TargetSource.NONE


# ── 3. the policy gate ───────────────────────────────────────────────────────

@pytest.mark.parametrize("target", [None, "", "cqt_portal"])
def test_missing_or_non_navigable_target_is_unprobeable(target):
    outcome = policy_outcome(_ctx(target_url=target), session_key="sess_1")
    assert (outcome.status, outcome.reason) == (ProbeStatus.UNKNOWN, ProbeReason.UNPROBEABLE)


@pytest.mark.parametrize("pattern", [None, "", "   ", "(bad[regex"])
def test_missing_or_uncompilable_pattern_is_not_a_policy_block(pattern):
    """D-1: a missing/uncompilable ``success_pattern`` is NO LONGER an ``INVALID_POLICY``
    block at the policy tier. The pattern is a fast-path, not a hard pre-requisite — so a
    navigable target with no usable pattern returns ``None`` here and flows on to the
    browser probe, where the differential (tier 4) decides by the portal's auth-gate."""
    assert policy_outcome(_ctx(success_pattern=pattern), session_key="sess_1") is None


def test_complete_policy_is_not_a_verdict():
    assert policy_outcome(_ctx(), session_key="sess_1") is None


# ── 4. the keyed producer ────────────────────────────────────────────────────

def test_producer_returns_one_outcome_per_key_and_writes_back_only_for_dead():
    vault = FakeVault({
        "sess_rev": _ctx(session_key="sess_rev", revoked=True),
        "sess_exp": _ctx(session_key="sess_exp", expires_at=time.time() - 5),
        # A non-navigable target is still decided at the policy tier (no browser) →
        # UNPROBEABLE. (A pattern-null but navigable row would now flow to the browser,
        # which this metadata/policy-only test deliberately does not exercise.)
        "sess_pol": _ctx(session_key="sess_pol", target_url="not-a-url"),
        "sess_gone": None,
    })
    outcomes = asyncio.run(
        probe_session_outcomes(vault, ["sess_rev", "sess_exp", "sess_pol", "sess_gone"],
                               tenant_id="t1")
    )
    assert set(outcomes) == {"sess_rev", "sess_exp", "sess_pol", "sess_gone"}
    assert outcomes["sess_rev"].reason is ProbeReason.REVOKED
    assert outcomes["sess_exp"].reason is ProbeReason.EXPIRED
    assert outcomes["sess_pol"].reason is ProbeReason.UNPROBEABLE
    assert outcomes["sess_gone"].reason is ProbeReason.UNPROBEABLE
    # Only a positive death signal converges stored status, and a revoked row is already
    # terminal so it is not rewritten.
    assert vault.expired == ["sess_exp"]
    assert vault.expired_generations == [("sess_exp", 0)]


def test_producer_never_returns_alive_for_a_context_read_failure():
    vault = FakeVault({"sess_1": _ctx()}, boom=True)
    outcomes = asyncio.run(probe_session_outcomes(vault, ["sess_1"]))
    outcome = outcomes["sess_1"]
    assert (outcome.status, outcome.reason, outcome.evidence_kind) == (
        ProbeStatus.UNKNOWN, ProbeReason.PROBE_UNAVAILABLE, EvidenceKind.INFRA,
    )
    assert vault.expired == []


def test_producer_deduplicates_and_ignores_blank_keys():
    vault = FakeVault({"sess_rev": _ctx(session_key="sess_rev", revoked=True)})
    outcomes = asyncio.run(
        probe_session_outcomes(vault, ["sess_rev", "sess_rev", "", None])
    )
    assert list(outcomes) == ["sess_rev"]
    assert asyncio.run(probe_session_outcomes(vault, [])) == {}
    assert asyncio.run(probe_session_outcomes(vault, None)) == {}


def test_single_key_producer_types_pool_failure_as_unknown(monkeypatch):
    """A key that needs a browser but cannot get one is unknown/PROBE_UNAVAILABLE — the
    run is blocked with a retry, never dispatched on an unverified session."""
    async def _boom(*a, **k):
        raise RuntimeError("browser pool unavailable")

    monkeypatch.setattr(
        "services.runtime.browser_pool_client.acquire_browser", _boom, raising=False
    )
    vault = FakeVault({"sess_1": _ctx()})
    outcome = asyncio.run(probe_session_outcome_for_key(vault, "sess_1", tenant_id="t1"))
    assert (outcome.status, outcome.reason, outcome.evidence_kind) == (
        ProbeStatus.UNKNOWN, ProbeReason.PROBE_UNAVAILABLE, EvidenceKind.INFRA,
    )
    assert vault.expired == []


def test_batch_pool_failure_keeps_each_keys_persisted_target_source(monkeypatch):
    """TD-0166: the batch acquire-failure path must carry the key's persisted
    target_source exactly like the single-key path — not collapse it to NONE."""
    async def _boom(*a, **k):
        raise RuntimeError("browser pool unavailable")

    monkeypatch.setattr(
        "services.runtime.browser_pool_client.acquire_browser", _boom, raising=False
    )
    vault = FakeVault({
        "sess_cat": _ctx(session_key="sess_cat", target_source="catalog"),
        "sess_legacy": _ctx(session_key="sess_legacy", target_source=None),
    })
    outcomes = asyncio.run(
        probe_session_outcomes(vault, ["sess_cat", "sess_legacy"], tenant_id="t1")
    )
    single = asyncio.run(probe_session_outcome_for_key(vault, "sess_cat", tenant_id="t1"))
    assert outcomes["sess_cat"].reason is ProbeReason.PROBE_UNAVAILABLE
    assert outcomes["sess_cat"].target_source is TargetSource.CATALOG
    assert outcomes["sess_cat"].target_source is single.target_source
    assert outcomes["sess_legacy"].target_source is TargetSource.NONE
    assert vault.expired == []


def test_producer_reuses_a_caller_owned_browser_for_the_batch():
    """Keys decided by metadata/policy never touch the browser; the browser-needing key
    reaches the probe with the caller's browser (no acquisition)."""
    from services.tests._probe_fakes import FakeProbeClock, Phase, ScriptedBrowser, ScriptedPage

    clock = FakeProbeClock()
    page = ScriptedPage(clock, [Phase(0, "https://portal.example.test/dashboard")])
    browser = ScriptedBrowser(page, clock=clock)
    vault = FakeVault({
        "sess_live": _ctx(session_key="sess_live"),
        "sess_rev": _ctx(session_key="sess_rev", revoked=True),
    })
    outcomes = asyncio.run(
        probe_session_outcomes(vault, ["sess_live", "sess_rev"], browser=browser)
    )
    assert outcomes["sess_live"].status is ProbeStatus.ALIVE
    assert outcomes["sess_live"].reason is ProbeReason.VERIFIED
    assert outcomes["sess_live"].target_source is TargetSource.CATALOG
    assert outcomes["sess_rev"].status is ProbeStatus.DEAD
    assert len(browser.new_context_calls) == 1, "only the undecided key opens a context"


def test_producer_marks_a_browser_derived_dead_as_expired():
    from services.tests._probe_fakes import FakeProbeClock, Phase, ScriptedBrowser, ScriptedPage

    clock = FakeProbeClock()
    page = ScriptedPage(
        clock, [Phase(0, "https://identity.example.test/Account/Login", has_password=True)]
    )
    vault = FakeVault({"sess_dead": _ctx(session_key="sess_dead")})
    outcomes = asyncio.run(
        probe_session_outcomes(
            vault, ["sess_dead"], tenant_id="t1", browser=ScriptedBrowser(page, clock=clock)
        )
    )
    assert outcomes["sess_dead"].reason is ProbeReason.AUTH_REQUIRED
    assert vault.expired == ["sess_dead"]
    assert vault.expired_generations == [("sess_dead", 0)]


def test_missing_generation_refuses_browser_authorization_and_writes_nothing():
    """A context without a credential version cannot prove the blob is still current.

    Production rows are NOT NULL; ``None`` is an invalid/incomplete boundary shape. It
    must become a blocking infrastructure outcome before a browser can produce ALIVE,
    rather than inheriting the vault methods' backward-compatible unconditional write.
    """
    from services.tests._probe_fakes import FakeProbeClock, Phase, ScriptedBrowser, ScriptedPage

    clock = FakeProbeClock()
    browser = ScriptedBrowser(
        ScriptedPage(clock, [Phase(0, "https://portal.example.test/dashboard")]),
        clock=clock,
    )
    vault = FakeVault({"sess_unversioned": _ctx(
        session_key="sess_unversioned", credential_generation=None,
    )})

    outcome = asyncio.run(probe_session_outcome_for_key(
        vault, "sess_unversioned", tenant_id="t1", browser=browser, clock=clock,
    ))

    assert (outcome.status, outcome.reason, outcome.evidence_kind) == (
        ProbeStatus.UNKNOWN, ProbeReason.PROBE_UNAVAILABLE, EvidenceKind.INFRA,
    )
    assert browser.new_context_calls == []
    assert vault.expired == []
    assert vault.metas == {}


def test_missing_generation_keeps_metadata_dead_but_skips_durable_write():
    """Metadata can still block safely, but cannot mutate an unversioned row."""
    vault = FakeVault({"sess_unversioned_expired": _ctx(
        session_key="sess_unversioned_expired",
        expires_at=time.time() - 5,
        credential_generation=None,
    )})

    outcomes = asyncio.run(probe_session_outcomes(
        vault, ["sess_unversioned_expired"], tenant_id="t1",
    ))

    assert outcomes["sess_unversioned_expired"].reason is ProbeReason.EXPIRED
    assert vault.expired == []
    assert vault.expired_generations == []


def test_batch_reads_each_browser_bound_context_only_once():
    """TD-0076: the batch pre-pass reads ``vault.probe_context`` once per key to decide
    metadata/policy; a browser-bound (inconclusive) key must NOT be read a SECOND time
    inside ``probe_session_outcome_for_key`` — the pre-read context is threaded through.
    A metadata-decided key is likewise read exactly once."""
    from services.tests._probe_fakes import FakeProbeClock, Phase, ScriptedBrowser, ScriptedPage

    class CountingVault(FakeVault):
        def __init__(self, contexts):
            super().__init__(contexts)
            self.reads: dict[str, int] = {}

        def probe_context(self, key, *, tenant_id=None):
            self.reads[key] = self.reads.get(key, 0) + 1
            return super().probe_context(key, tenant_id=tenant_id)

    clock = FakeProbeClock()
    browser = ScriptedBrowser(
        ScriptedPage(clock, [Phase(0, "https://portal.example.test/dashboard")]), clock=clock
    )
    vault = CountingVault({
        "sess_live": _ctx(session_key="sess_live"),               # inconclusive → browser
        "sess_rev": _ctx(session_key="sess_rev", revoked=True),   # decided by metadata
    })
    outcomes = asyncio.run(
        probe_session_outcomes(vault, ["sess_live", "sess_rev"], tenant_id="t1", browser=browser)
    )
    assert outcomes["sess_live"].status is ProbeStatus.ALIVE
    assert outcomes["sess_rev"].status is ProbeStatus.DEAD
    # The browser-bound key is read ONCE despite reaching the per-key probe (the fix).
    assert vault.reads == {"sess_live": 1, "sess_rev": 1}, vault.reads


def test_single_key_still_reads_its_own_context_when_none_threaded():
    """TD-0076 contract preservation: the single-key entry point (no ``context=``) reads
    ``probe_context`` itself, so its public behaviour is unchanged."""
    from services.tests._probe_fakes import FakeProbeClock, Phase, ScriptedBrowser, ScriptedPage

    class CountingVault(FakeVault):
        def __init__(self, contexts):
            super().__init__(contexts)
            self.reads = 0

        def probe_context(self, key, *, tenant_id=None):
            self.reads += 1
            return super().probe_context(key, tenant_id=tenant_id)

    clock = FakeProbeClock()
    browser = ScriptedBrowser(
        ScriptedPage(clock, [Phase(0, "https://portal.example.test/dashboard")]), clock=clock
    )
    vault = CountingVault({"sess_live": _ctx(session_key="sess_live")})
    outcome = asyncio.run(probe_session_outcome_for_key(
        vault, "sess_live", tenant_id="t1", browser=browser, clock=clock
    ))
    assert outcome.status is ProbeStatus.ALIVE
    assert vault.reads == 1
