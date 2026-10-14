"""PgBouncer must APPLY the app's session safety timeouts, not swallow them (TD-0345).

Boundary test (§8.5) across a producer/consumer pair that no single-sided test can
cover: the producer is ``db_pool.session_options()`` — the ONE builder of the libpq
``options`` startup parameter — and the consumer is the committed PgBouncer
ConfigMap. Behind ``pool_mode = transaction`` PgBouncer honours only the parameters
inside ``options`` that it TRACKS; anything merely listed in
``ignore_startup_parameters`` is accepted and then discarded. So if the two sides
name different GUCs, the app sets a guard that never reaches Postgres and nothing
fails — the exact silent-wrong TD-0345 reported.

Pure/unit: parses the manifest + calls the builder. No cluster, no DB, no network.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from services.runtime import db_pool

REPO_ROOT = Path(__file__).resolve().parents[2]
PGBOUNCER_MANIFEST = REPO_ROOT / "infra" / "k8s" / "local" / "pgbouncer.yaml"


def _pgbouncer_ini_settings() -> dict[str, str]:
    """The ``[pgbouncer]`` section of the committed ini, as key → raw value."""
    ini = None
    for doc in yaml.safe_load_all(PGBOUNCER_MANIFEST.read_text(encoding="utf-8")):
        if (doc or {}).get("kind") == "ConfigMap" and "pgbouncer.ini" in (
            doc.get("data") or {}
        ):
            ini = doc["data"]["pgbouncer.ini"]
            break
    if ini is None:  # pragma: no cover - manifest shape changed
        pytest.fail(f"no ConfigMap carrying pgbouncer.ini in {PGBOUNCER_MANIFEST}")

    settings: dict[str, str] = {}
    in_pgbouncer_section = False
    for raw in ini.splitlines():
        line = raw.strip()
        if not line or line.startswith((";", "#")):
            continue
        if line.startswith("["):
            in_pgbouncer_section = line == "[pgbouncer]"
            continue
        if in_pgbouncer_section and "=" in line:
            key, _, val = line.partition("=")
            settings[key.strip()] = val.strip()
    return settings


def _csv_set(value: str) -> set[str]:
    return {part.strip() for part in value.split(",") if part.strip()}


def _gucs_the_app_sends(monkeypatch) -> set[str]:
    """GUC names the app puts in ``options`` with every timeout ENABLED.

    Both are switched on so the full surface is enumerated: ``statement_timeout``
    ships disabled (``0`` ⇒ flag omitted), and it is precisely that opt-in that a
    pooler-dropped ``options`` would silently void. Values here only make the flags
    appear — the deployed values stay owned by ``config_flags_extra``."""
    monkeypatch.setenv("AGENTOPS_DB_IDLE_IN_TXN_TIMEOUT_MS", "60000")
    monkeypatch.setenv("AGENTOPS_DB_STATEMENT_TIMEOUT_MS", "30000")
    options = db_pool.session_options()
    return set(re.findall(r"-c\s+([A-Za-z_][A-Za-z0-9_.]*)=", options))


class TestPgBouncerTracksTheAppSessionTimeouts:
    def test_the_app_emits_both_session_timeout_gucs(self, monkeypatch):
        """Guards the premise of the boundary assertion below: if the builder stops
        emitting these, the ConfigMap comparison would pass trivially."""
        assert _gucs_the_app_sends(monkeypatch) == {
            "idle_in_transaction_session_timeout",
            "statement_timeout",
        }

    def test_pgbouncer_tracks_exactly_the_gucs_the_app_sends(self, monkeypatch):
        """THE regression: every GUC in ``options`` must be in
        ``track_extra_parameters``, or PgBouncer drops it (TD-0345).

        Equality, not a subset, in both directions on purpose — a stale extra entry
        means PgBouncer is SETting something the app no longer controls, and a
        missing entry means a silently-ineffective timeout."""
        settings = _pgbouncer_ini_settings()
        tracked = _csv_set(settings.get("track_extra_parameters", ""))
        assert tracked == _gucs_the_app_sends(monkeypatch), (
            "track_extra_parameters in infra/k8s/local/pgbouncer.yaml must name the "
            "same GUCs as db_pool.session_options(); otherwise the pooler accepts "
            "the libpq `options` startup parameter and discards it."
        )

    def test_options_is_ignorable_but_never_tracked_itself(self):
        """``options`` stays in ``ignore_startup_parameters`` so an UNKNOWN parameter
        inside it cannot reject the connection, while the tracked ones still apply.
        It must not appear in ``track_extra_parameters``: PgBouncer supports only the
        parameters CONTAINED in ``options`` there, never ``options`` itself."""
        settings = _pgbouncer_ini_settings()
        assert "options" in _csv_set(settings.get("ignore_startup_parameters", ""))
        assert "options" not in _csv_set(settings.get("track_extra_parameters", ""))

    def test_transaction_pooling_is_the_premise_of_this_fix(self):
        """Why the fix is server-side tracking and not a client-side session ``SET``:
        in transaction pooling each transaction may land on a different server
        connection, so a session-level ``SET`` guards only whichever backend served
        it. Flipping this to ``session`` would change which fix is correct — fail
        here rather than let the rationale rot silently."""
        assert _pgbouncer_ini_settings().get("pool_mode") == "transaction"


class TestAppStillSendsTimeoutsThroughThePooler:
    """The infra fix is worthless if the app stops putting the GUCs on the wire, so
    pin the connect kwargs for a pooler DSN too (both sides of the contract)."""

    _PGB_DSN = "postgresql://u:p@pgbouncer:6432/agentops?pgbouncer=true"

    def test_pooler_dsn_still_carries_options_and_disables_prepares(self, monkeypatch):
        monkeypatch.delenv("AGENTOPS_DB_IDLE_IN_TXN_TIMEOUT_MS", raising=False)
        monkeypatch.setenv("AGENTOPS_DB_STATEMENT_TIMEOUT_MS", "30000")
        kwargs = db_pool._connect_kwargs(self._PGB_DSN)
        assert "-c idle_in_transaction_session_timeout=60000" in kwargs["options"]
        assert "-c statement_timeout=30000" in kwargs["options"]
        # T-3: psycopg server-side prepares stay off behind a transaction pooler.
        assert kwargs["prepare_threshold"] is None

    def test_direct_dsn_is_unchanged_by_the_pooler_path(self, monkeypatch):
        monkeypatch.delenv("AGENTOPS_DB_IDLE_IN_TXN_TIMEOUT_MS", raising=False)
        kwargs = db_pool._connect_kwargs("postgresql://u:p@postgres:5432/agentops")
        assert kwargs["options"] == "-c idle_in_transaction_session_timeout=60000"
        assert "prepare_threshold" not in kwargs
