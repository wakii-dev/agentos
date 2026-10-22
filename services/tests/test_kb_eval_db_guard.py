"""R-39 / T-22 — the throwaway-DB guard shared by the eval-lane CLIs.

Pure unit: the guard is DSN-string logic plus one read of the config source of
truth, so no Postgres is needed (unlike most of the ``test_kb_*`` suite). Each
test below is red if its half of ``services.runtime.ai.eval.kb_eval_db`` is
reverted:

* ``test_refuses_live_dsn``            — delete the (host,port,dbname)-match
                                         branch and a live DSN runs through
* ``test_refuses_admin_database``      — delete the ``postgres`` branch and the
                                         cluster-admin DB is accepted
* ``test_refuses_no_database_name``    — delete the empty-dbname branch
* ``test_allows_throwaway_dsn``        — a real throwaway DSN must still pass
* ``test_allows_when_no_live_dsn``     — nothing to compare against ⇒ allow
* ``test_same_name_different_host_ok`` — name ``agentos`` alone is NOT live
                                         (the :5433 test PG uses it too)
* ``test_safe_target_hides_credentials`` — the password never reaches a message
* ``test_reads_live_dsn_from_config``  — the default live DSN comes from
                                         ``config.get_db_url`` (no env read here)
* ``test_wired_into_both_cli_mains``   — both lane CLIs call the guard before
                                         ``_cli_connection`` (red if the wiring
                                         line is dropped)
"""

from __future__ import annotations

import pytest

from services.runtime.ai.eval.kb_eval_db import (
    LiveDatabaseRefused,
    assert_throwaway_dsn,
    safe_target,
)

_LIVE = "postgresql://agentos:secretpw@agentos-db.agentos.svc.cluster.local:5432/agentos"
_THROWAWAY = "postgresql://agentos:agentos@127.0.0.1:5433/agentos_test_abc123"


def test_refuses_live_dsn():
    with pytest.raises(LiveDatabaseRefused) as exc:
        assert_throwaway_dsn(_LIVE, live_dsn=_LIVE)
    assert "LIVE application database" in str(exc.value)
    # Even with different credentials in the userinfo, the same target is refused.
    other_creds = "postgresql://someone:else@agentos-db.agentos.svc.cluster.local:5432/agentos"
    with pytest.raises(LiveDatabaseRefused):
        assert_throwaway_dsn(other_creds, live_dsn=_LIVE)


def test_refuses_admin_database():
    with pytest.raises(LiveDatabaseRefused) as exc:
        assert_throwaway_dsn(
            "postgresql://agentos:agentos@127.0.0.1:5433/postgres", live_dsn=_LIVE)
    assert "admin database" in str(exc.value)


def test_refuses_no_database_name():
    with pytest.raises(LiveDatabaseRefused) as exc:
        assert_throwaway_dsn("postgresql://agentos:agentos@127.0.0.1:5433", live_dsn=_LIVE)
    assert "no database name" in str(exc.value)


def test_allows_throwaway_dsn():
    assert assert_throwaway_dsn(_THROWAWAY, live_dsn=_LIVE) == _THROWAWAY


def test_allows_when_no_live_dsn():
    # No configured live target ⇒ nothing to prove it's live ⇒ allowed.
    assert assert_throwaway_dsn(_THROWAWAY, live_dsn="") == _THROWAWAY
    assert assert_throwaway_dsn(
        "postgresql://agentos:agentos@127.0.0.1:5433/agentos", live_dsn="") is not None


def test_same_name_different_host_ok():
    # The wave's test PG is agentos:agentos@127.0.0.1:5433/agentos — same dbname
    # as a default live DSN but a different (host,port). It must NOT be refused.
    test_pg = "postgresql://agentos:agentos@127.0.0.1:5433/agentos"
    default_live = "postgresql://agentos:agentos@localhost:5432/agentos"
    assert assert_throwaway_dsn(test_pg, live_dsn=default_live) == test_pg


def test_safe_target_hides_credentials():
    rendered = safe_target(_LIVE)
    assert "secretpw" not in rendered
    assert "agentos:" not in rendered  # userinfo dropped entirely
    assert rendered == "agentos-db.agentos.svc.cluster.local:5432/agentos"


def test_reads_live_dsn_from_config(monkeypatch):
    # Default live DSN is read through config.get_db_url — not os.environ here.
    import services.api.config as config

    monkeypatch.setattr(config, "get_db_url", lambda default="": _LIVE)
    with pytest.raises(LiveDatabaseRefused):
        assert_throwaway_dsn(_LIVE)  # live_dsn omitted ⇒ pulled from config

    monkeypatch.setattr(config, "get_db_url", lambda default="": "")
    assert assert_throwaway_dsn(_THROWAWAY) == _THROWAWAY  # no live target configured


def test_wired_into_both_cli_mains(monkeypatch):
    # ONE door: both lane CLIs open their DB through kb_golden_synth._cli_connection,
    # and that door refuses the live DB BEFORE any connect (red if the call is dropped).
    import inspect

    import services.api.config as config
    from services.runtime.ai.eval import kb_feedback_lane, kb_golden_synth

    assert "_cli_connection" in inspect.getsource(kb_golden_synth.main)
    assert "_cli_connection" in inspect.getsource(kb_feedback_lane.main)
    monkeypatch.setattr(config, "get_db_url", lambda default="": _LIVE)
    with pytest.raises(LiveDatabaseRefused):
        kb_golden_synth._cli_connection(_LIVE)
