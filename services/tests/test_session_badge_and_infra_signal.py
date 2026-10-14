"""The badge must agree with the gate, and infrastructure refusals must be visible.

Three 2026-07-27 audit findings:

* **TD-0129** — only a positive DEAD probe ever wrote a session status, so a session with no
  usable probe policy (the shape every legacy row had) listed as ``active`` while
  ``POST /runs`` refused every run needing it. ``list_sessions`` now DERIVES the readiness
  through the same producer the gate uses. Deliberately derived, not stored: it needs no
  probe, so persisting it would add a write path and a staleness question for nothing.
* **TD-0131** — an ``unknown`` outcome blocks even when the CAUSE is infrastructure (pool
  acquisition, navigation, settle cap). Fail-closed is unchanged; what was missing is the
  operator's side of the signal, since owner alerts are deliberately suppressed for rows the
  owner cannot fix.
* **TD-0130** — the two trial-state faults had no HTTP identity and would have surfaced as
  bare 500s.
"""
from __future__ import annotations

import psycopg
import pytest

from services.tests._vault_real import real_vault

try:
    from cryptography.fernet import Fernet
    _HAS_CRYPTO = True
except ImportError:  # pragma: no cover
    _HAS_CRYPTO = False

_TENANT = "fptshop"


@pytest.fixture
def vault(pg_store, monkeypatch):
    if not _HAS_CRYPTO:
        pytest.skip("cryptography (Fernet) not available")
    return real_vault(
        dsn=pg_store.dsn, key=Fernet.generate_key().decode(), monkeypatch=monkeypatch
    )


def _sql(pg_store, sql, params=()):
    with psycopg.connect(pg_store.dsn) as conn:
        conn.execute(sql, params)
        conn.commit()


def _seed(pg_store, key, source_system, *, pattern=None, url=None):
    _sql(
        pg_store,
        # TD-0140: the catalog is per-tenant, so the row is seeded INTO the tenant under
        # test and the conflict target is the full PRIMARY KEY.
        "INSERT INTO portal_catalog(source_system, tenant_id, display_name, login_url, "
        "success_pattern) VALUES (%s, %s, %s, %s, %s) "
        "ON CONFLICT (tenant_id, source_system) DO UPDATE "
        "SET success_pattern = EXCLUDED.success_pattern, login_url = EXCLUDED.login_url",
        (source_system, _TENANT, source_system, f"https://{source_system}.test/login", pattern),
    )
    _sql(
        pg_store,
        "INSERT INTO sessions(key, actor, encrypted, status, source_system, success_pattern, "
        "target_url, target_source, tenant_id) "
        "VALUES (%s, 'someone', %s, 'captured', %s, NULL, %s, NULL, %s)",
        (key, b"blob", source_system, url, _TENANT),
    )


def _row(vault, key):
    rows = {r["key"]: r for r in vault.list_sessions(tenant_id=_TENANT, is_admin=True)}
    return rows[key]


# ── TD-0129 ───────────────────────────────────────────────────────────────────


def test_a_navigable_session_without_a_pattern_is_verifiable_not_notconfigured(pg_store, vault):
    """D-1/D-4: a pattern-null but navigable session is NO LONGER ``INVALID_POLICY``. It
    is the neutral 3-state ``verifiable`` (only the probe/differential can decide) — NOT
    the red ``not_configured``, and NOT green ``ready``. ``policy_ready`` stays False
    (not runnable-proven) and ``policy_reason`` is None (nothing convicted at policy tier)."""
    _seed(pg_store, "badge_nopolicy", "badgenopat", pattern=None)
    row = _row(vault, "badge_nopolicy")
    assert row["policy_state"] == "verifiable"
    assert row["policy_ready"] is False
    assert row["policy_reason"] is None


def test_a_session_whose_portal_supplies_the_policy_is_ready(pg_store, vault):
    _seed(pg_store, "badge_ok", "badgeok", pattern="home|dashboard")
    row = _row(vault, "badge_ok")
    assert row["policy_state"] == "ready"
    assert row["policy_ready"] is True
    assert row["policy_reason"] is None


def test_an_unnavigable_target_is_reported_not_configured(pg_store, vault):
    _seed(pg_store, "badge_badurl", "badgebadurl", pattern="ok", url="not-a-url")
    row = _row(vault, "badge_badurl")
    assert row["policy_state"] == "not_configured"
    assert row["policy_ready"] is False
    assert row["policy_reason"] == "UNPROBEABLE"


def test_the_projection_never_exposes_the_policy_itself(pg_store, vault):
    """The pattern is server-side matching material, not something a client needs."""
    _seed(pg_store, "badge_leak", "badgeleak", pattern="secret_marker_pattern")
    row = _row(vault, "badge_leak")
    assert "success_pattern" not in row
    assert "_resolved_pattern" not in row
    assert "_target_source" not in row
    assert "secret_marker_pattern" not in str(row)


def test_the_existing_projection_keys_are_unchanged(pg_store, vault):
    """Only the readiness keys are ADDED — the rest of the wire contract must not move.
    ``policy_state`` (D-4) joins ``policy_ready``/``policy_reason`` as a derived field;
    ``observed_auth_gate`` is internal and MUST NOT be projected to the client."""
    _seed(pg_store, "badge_keys", "badgekeys", pattern="ok")
    row = _row(vault, "badge_keys")
    for expected in ("key", "actor", "source_system", "entity", "name", "target_url",
                     "status", "created_at", "expires_at", "revoked"):
        assert expected in row, expected
    assert set(row) - {
        "key", "actor", "source_system", "entity", "name", "target_url", "status",
        "created_at", "expires_at", "revoked",
        "policy_ready", "policy_reason", "policy_state",
    } == set()
    # The internal differential cache is never projected to the client.
    assert "observed_auth_gate" not in row


def test_owner_scoping_still_applies_after_the_join(pg_store, vault):
    """The readiness join must not widen who can see a row."""
    _seed(pg_store, "badge_mine", "badgescope", pattern="ok")
    visible = vault.list_sessions(tenant_id=_TENANT, actor="someone_else", is_admin=False)
    assert all(r["key"] != "badge_mine" for r in visible)


# ── R-11 / D-6: probe-alive evidence drives the badge ─────────────────────────


def test_probe_alive_makes_pattern_null_session_ready(pg_store, vault):
    """R-11 (D-6): when a probe stamps ``last_probe_alive_at``, a pattern-null navigable
    session graduates from ``verifiable`` to ``ready`` — same as having a compiled pattern.
    The badge shows green without requiring the user to configure a pattern."""
    _seed(pg_store, "probe_alive_ready", "probealive", pattern=None)
    # Before marking: still verifiable
    row = _row(vault, "probe_alive_ready")
    assert row["policy_state"] == "verifiable"
    assert row["policy_ready"] is False
    # Mark probe alive
    vault.mark_probe_alive("probe_alive_ready", tenant_id=_TENANT)
    # After marking: ready
    row = _row(vault, "probe_alive_ready")
    assert row["policy_state"] == "ready"
    assert row["policy_ready"] is True


def test_probe_alive_cleared_on_recapture(pg_store, vault):
    """R-11 (D-6): a (re)capture clears ``last_probe_alive_at`` because a new credential
    invalidates old probe evidence. The session reverts to ``verifiable``."""
    _seed(pg_store, "probe_recapture", "proberecap", pattern=None)
    vault.mark_probe_alive("probe_recapture", tenant_id=_TENANT)
    # Confirm ready
    row = _row(vault, "probe_recapture")
    assert row["policy_state"] == "ready"
    # Re-capture: _write_meta clears last_probe_alive_at
    vault._write_meta(
        "probe_recapture",
        {"name": "recaptured", "status": "captured", "target_url": "https://proberecap.test/login",
         "success_pattern": None},
        tenant_id=_TENANT,
    )
    row = _row(vault, "probe_recapture")
    assert row["policy_state"] == "verifiable"
    assert row["policy_ready"] is False


def test_probe_alive_not_stamped_when_credential_generation_changed(pg_store, vault):
    """R-11 race guard: a probe that read ``credential_generation`` N must NOT stamp
    probe-alive if a re-capture bumped it to N+1 meanwhile — else the stale proof lands on
    the NEW credential. ``mark_probe_alive`` with a MISMATCHED ``expected_generation`` is a
    no-op; with the matching one it stamps. (Regression guard for the reviewer's P2.)"""
    _seed(pg_store, "gen_guard", "genguard", pattern=None)
    # Seeded rows start at credential_generation=0 (column DEFAULT). Simulate a re-capture
    # that bumped the row to 1 while a stale probe still holds generation 0.
    _sql(pg_store, "UPDATE sessions SET credential_generation=1 WHERE key=%s", ("gen_guard",))
    vault.mark_probe_alive("gen_guard", tenant_id=_TENANT, expected_generation=0)
    assert _row(vault, "gen_guard")["policy_state"] == "verifiable"   # stale probe: NOT stamped
    # A probe that read the CURRENT generation stamps normally.
    vault.mark_probe_alive("gen_guard", tenant_id=_TENANT, expected_generation=1)
    assert _row(vault, "gen_guard")["policy_state"] == "ready"


# ── R-5 badge↔gate parity (D-4, closes TD-0129 badge regression) ──────────────


def test_no_session_is_badge_green_while_the_policy_gate_would_refuse(pg_store, vault):
    """R-5: the tile is green ONLY for ``policy_state == 'ready'`` (a compilable fast-path
    pattern AND the policy producer does not convict). A pattern-null navigable row (shape
    B/C) is the neutral ``verifiable`` — never green — so the tile can never claim "active"
    while the run gate would still need a probe to prove liveness. A non-navigable row is
    ``not_configured`` (red). The invariant asserted: green ⇔ ready."""
    _seed(pg_store, "parity_nopat", "paritynopat", pattern=None)          # verifiable
    _seed(pg_store, "parity_pat", "paritypat", pattern="home|dashboard")  # ready
    _seed(pg_store, "parity_notgt", "paritynotgt", pattern="home", url="not-a-url")  # not_configured
    rows = {r["key"]: r for r in vault.list_sessions(tenant_id=_TENANT, is_admin=True)}

    assert rows["parity_nopat"]["policy_state"] == "verifiable"
    assert rows["parity_nopat"]["policy_ready"] is False
    assert rows["parity_pat"]["policy_state"] == "ready"
    assert rows["parity_pat"]["policy_ready"] is True
    assert rows["parity_notgt"]["policy_state"] == "not_configured"
    assert rows["parity_notgt"]["policy_ready"] is False
    # The parity invariant: a green ("ready") badge iff policy_ready — no green-but-blocked.
    for r in rows.values():
        assert (r["policy_ready"] is True) == (r.get("policy_state") == "ready")


# ── R-10 / D-5: the observed auth-gate cache columns + write-back ─────────────


def _session_column(pg_store, key, column):
    with psycopg.connect(pg_store.dsn) as conn:
        row = conn.execute(
            f"SELECT {column} FROM sessions WHERE key=%s", (key,)  # noqa: S608 - fixed literal
        ).fetchone()
    return row[0] if row else None


def test_record_auth_gate_persists_only_the_observed_columns(pg_store, vault):
    """R-10 (c): the differential cache write-back touches ONLY ``observed_auth_gate``
    (+ ``_at``). It must NEVER overwrite the user/catalog success_pattern or the target —
    the cache grounds the differential, it does not become policy."""
    _seed(pg_store, "gate_cache", "gatecache", pattern="home|dashboard")
    # Give the session its OWN pattern so we can prove the write-back leaves it intact.
    _sql(pg_store, "UPDATE sessions SET success_pattern=%s WHERE key=%s",
         ("own_marker", "gate_cache"))

    vault.record_auth_gate("gate_cache", "auth", "https://gatecache.test/app",
                           tenant_id=_TENANT)

    ctx = vault.probe_context("gate_cache", tenant_id=_TENANT)
    assert ctx.observed_auth_gate == "auth"
    assert ctx.observed_auth_gate_at is not None
    # The target the gate was measured on is persisted (R-10 hardening: cache is target-keyed).
    assert ctx.observed_auth_gate_target == "https://gatecache.test/app"
    # The session's own policy columns are untouched by the cache write.
    assert _session_column(pg_store, "gate_cache", "success_pattern") == "own_marker"
    assert _session_column(pg_store, "gate_cache", "observed_auth_gate") == "auth"


def test_record_auth_gate_ignores_a_non_cacheable_side(pg_store, vault):
    """Only ``auth`` / ``non_auth`` are cached; ``indeterminate`` (a non-answer) is never
    persisted — a cache miss beats a cached non-answer."""
    _seed(pg_store, "gate_bad", "gatebad", pattern="home")
    vault.record_auth_gate("gate_bad", "indeterminate", "https://gatebad.test/app",
                           tenant_id=_TENANT)
    assert _session_column(pg_store, "gate_bad", "observed_auth_gate") is None


def test_record_auth_gate_stores_non_auth_too(pg_store, vault):
    """A ``non_auth`` observation (shape B) is cached as well, so a later probe knows the
    target is public and need not re-open the anonymous context."""
    _seed(pg_store, "gate_public", "gatepublic", pattern="home")
    vault.record_auth_gate("gate_public", "non_auth", "https://gatepublic.test/app",
                           tenant_id=_TENANT)
    ctx = vault.probe_context("gate_public", tenant_id=_TENANT)
    assert ctx.observed_auth_gate == "non_auth"


# ── TD-0131 ───────────────────────────────────────────────────────────────────


def test_an_infrastructure_refusal_increments_its_own_counter():
    from prometheus_client import REGISTRY

    from services.runtime.session_probe_metrics import record_infra_refusal

    before = REGISTRY.get_sample_value(
        "agentops_session_gate_infra_refusals_total",
        {"lane": "interactive", "reason": "POOL_UNAVAILABLE"},
    ) or 0.0
    record_infra_refusal("interactive", "POOL_UNAVAILABLE")
    after = REGISTRY.get_sample_value(
        "agentops_session_gate_infra_refusals_total",
        {"lane": "interactive", "reason": "POOL_UNAVAILABLE"},
    )
    assert after == before + 1.0


def test_the_infra_counter_labels_are_bounded():
    """Cardinality: lane and typed reason only — never a session key or a URL."""
    from services.runtime.session_probe_metrics import SESSION_GATE_INFRA_REFUSALS

    assert SESSION_GATE_INFRA_REFUSALS._labelnames == ("lane", "reason")


def test_the_gate_only_counts_owner_unactionable_rows_as_infrastructure():
    """A `retry` action is the definition of "the owner cannot fix this"."""
    import inspect

    from services.runtime import session_run_gate

    source = inspect.getsource(session_run_gate)
    assert "RecommendedAction.RETRY" in source
    assert "record_infra_refusal" in source


# ── TD-0130 ───────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "code,slug",
    (
        ("TRIAL_STATE_CONTRADICTORY", "trial-state-contradictory"),
        ("TRIAL_STATE_MALFORMED", "trial-state-malformed"),
    ),
)
def test_the_trial_state_faults_have_a_typed_identity(code, slug):
    from services.api.error_registry import get_error_definition

    definition = get_error_definition(code)
    assert definition.status == 409
    assert definition.problem_type == f"/problems/{slug}"
    assert definition.retryable is False


def test_both_faults_are_registered_on_the_app():
    """Registered explicitly, so neither falls through to the 500 catch-all."""
    import inspect

    from services.api import error_handlers

    source = inspect.getsource(error_handlers.register_error_handlers)
    assert "ContradictoryTrialWriteError" in source
    assert "MalformedTrialStateError" in source
    assert source.index("ContradictoryTrialWriteError") < source.index(
        "unexpected_exception_handler"
    )
