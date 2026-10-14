"""The pre-deploy diagnostic must name the right fix for each shape (TD-0138).

The 19 live sessions that still refuse after the catalog fallback are not a defect — they are
fail-closed working — but they are invisible until a user tries to run something. This script
is the one command that makes them visible, so its ADVICE has to be specific: "curate the
portal" and "re-capture this login" are different jobs, and telling an operator the wrong one
wastes the deploy window.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import psycopg
import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "diagnose_session_policy", ROOT / "scripts" / "diagnose_session_policy.py"
)
assert SPEC and SPEC.loader
diagnose = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(diagnose)


def _sql(pg_store, sql, params=()):
    with psycopg.connect(pg_store.dsn) as conn:
        conn.execute(sql, params)
        conn.commit()


def _session(pg_store, key, source_system, **cols):
    fields = {"success_pattern": None, "target_url": None, "target_source": None}
    fields.update(cols)
    _sql(
        pg_store,
        "INSERT INTO sessions(key, actor, encrypted, status, source_system, success_pattern, "
        "target_url, target_source, tenant_id) "
        "VALUES (%s,'someone',%s,'captured',%s,%s,%s,%s,'fptshop')",
        (key, b"blob", source_system, fields["success_pattern"], fields["target_url"],
         fields["target_source"]),
    )


def _report(pg_store) -> dict:
    with psycopg.connect(pg_store.dsn) as conn:
        return diagnose.collect(conn)


def test_a_clean_database_reports_nothing_to_do(pg_store):
    report = _report(pg_store)
    assert report["blocked_sessions"] == 0
    assert "Nothing to do" in diagnose.render(report)


def test_a_session_on_an_uncatalogued_portal_is_told_to_curate_the_portal(pg_store):
    _session(pg_store, "diag_nocat", "portal_nobody_curated")
    report = _report(pg_store)
    assert report["blocked_sessions"] == 1
    text = diagnose.render(report)
    assert "NO portal_catalog row" in text
    assert "no re-capture" in text


def test_a_session_without_a_portal_is_told_to_re_capture(pg_store):
    _session(pg_store, "diag_nosrc", None)
    text = diagnose.render(_report(pg_store))
    assert "no source_system at all" in text
    assert "Re-capture" in text


def test_a_catalogued_portal_with_no_pattern_is_told_to_set_the_pattern(pg_store):
    _sql(
        pg_store,
        "INSERT INTO portal_catalog(source_system, tenant_id, display_name, login_url, "
        "success_pattern) "
        "VALUES ('diagnopat','fptshop','Diag','https://diag.test/login',NULL) "
        "ON CONFLICT (tenant_id, source_system) DO UPDATE SET success_pattern = NULL",
    )
    _session(pg_store, "diag_nopat", "diagnopat")
    text = diagnose.render(_report(pg_store))
    assert "success_pattern" in text and "empty" in text


def test_a_resolvable_session_is_not_reported(pg_store):
    _sql(
        pg_store,
        "INSERT INTO portal_catalog(source_system, tenant_id, display_name, login_url, "
        "success_pattern) "
        "VALUES ('diagok','fptshop','Diag OK','https://diagok.test/login','home|ok') "
        "ON CONFLICT (tenant_id, source_system) DO UPDATE SET success_pattern = 'home|ok'",
    )
    _session(pg_store, "diag_ok", "diagok")
    assert _report(pg_store)["blocked_sessions"] == 0


def test_a_revoked_session_is_not_an_operational_problem(pg_store):
    """The metadata gate refuses it before the policy gate — nothing for an operator to fix."""
    _session(pg_store, "diag_revoked", "portal_nobody_curated")
    _sql(pg_store, "UPDATE sessions SET revoked = TRUE WHERE key = 'diag_revoked'")
    assert _report(pg_store)["blocked_sessions"] == 0


def test_the_exit_status_gates_a_deploy_step(pg_store):
    _session(pg_store, "diag_exit", "portal_nobody_curated")
    assert diagnose.main(["--dsn", pg_store.dsn]) == 1, (
        "a blocked session must be a non-zero exit"
    )


def test_a_never_captured_session_is_reported_and_gates_the_deploy(pg_store):
    """Reviewed 2026-07-27: the metadata gate refuses a live row that was never CAPTURED,
    so it never reaches the policy queries — the command used to print "Nothing to do" and
    exit 0 while those sessions could not run."""
    _session(pg_store, "diag_uncaptured", "portal_nobody_curated",
             success_pattern="dash", target_url="https://portal.example/login")
    _sql(pg_store, "UPDATE sessions SET status = 'active' WHERE key = 'diag_uncaptured'")
    report = _report(pg_store)
    assert report["blocked_sessions"] == 0, "its policy resolves; the capture is what is missing"
    assert report["not_captured_sessions"] >= 1
    text = diagnose.render(report)
    assert "never captured" in text.lower()
    assert "Nothing to do." not in text
    assert diagnose.main(["--dsn", pg_store.dsn]) == 1


def test_the_dsn_must_be_passed_explicitly(pg_store):
    """The repo's config guardrail owns env access; an ops command takes an explicit target."""
    source = (ROOT / "scripts" / "diagnose_session_policy.py").read_text(encoding="utf-8")
    assert "os.environ" not in source


def test_a_missing_dsn_is_a_usage_error_not_a_traceback():
    assert diagnose.main([]) == 2
    assert diagnose.main(["--dsn", ""]) == 2


def test_the_script_never_writes(pg_store):
    """Read-only by construction: no INSERT/UPDATE/DELETE anywhere in its SQL."""
    source = (ROOT / "scripts" / "diagnose_session_policy.py").read_text(encoding="utf-8")
    for verb in (" insert into", " update ", " delete from", " drop ", " alter "):
        assert verb not in source.lower().replace("\n", " "), verb


@pytest.mark.parametrize("field", ("active_sessions", "blocked_sessions", "revoke_would_refuse"))
def test_the_json_report_carries_the_operational_counters(pg_store, field):
    assert field in _report(pg_store)
