"""Spec teach-recorded-workflow-e2e D-14 — the schema half (T-1), on real Postgres.

* every new table exists with its columns, named CHECKs rendered from
  ``_status_vocab`` and the declarative tenant policy;
* each CHECK refuses a value outside its vocabulary;
* ``edge_jobs`` accepts the three run-less kinds only with the link its kind
  requires (``chk_edge_jobs_linkage``) and still refuses a run-bound kind without a
  run;
* the "one active row" / de-dup keys are unique where the spec says so;
* applying the step twice is a no-op, and a database created BEFORE the widening
  (narrow ``edge_jobs.kind`` CHECK, ``run_id NOT NULL``) converges.
"""
from __future__ import annotations

import psycopg
import pytest

from services.runtime.migrations import _status_vocab as vocab
from services.runtime.migrations._steps_platform import (
    _apply_teach_recorded_workflow_postgres as apply_step,
)

TENANT = "t_teach_mig"

NEW_TABLES: dict[str, set[str]] = {
    "workflow_param_sets": {
        "param_set_id", "tenant_id", "workflow_id", "step_id", "rows", "login_policy",
        "status", "created_by", "created_at", "updated_by", "updated_at"},
    "edge_test_replays": {
        "test_replay_id", "tenant_id", "teach_session_id", "step_key", "recording_id",
        "recording_version", "params", "verdict", "fail_reason", "step_results",
        "object_key", "diff", "job_id", "device_id", "created_by", "created_at",
        "finished_at"},
    "device_session_probes": {
        "probe_id", "tenant_id", "device_id", "origin", "profile_key", "profile_mode",
        "workflow_id", "firing_at", "result", "job_id", "notified_at", "created_at"},
    "notify_recipients": {
        "id", "tenant_id", "workflow_id", "step_id", "email", "role", "status",
        "added_by", "added_at", "removed_by", "removed_at"},
    "run_summaries": {
        "run_id", "tenant_id", "numbers", "narrative", "narrative_status",
        "object_keys", "created_at"},
    "teach_session_events": {
        "tenant_id", "teach_session_id", "seq", "kind", "payload", "created_at"},
}


def _columns(conn, table: str) -> dict[str, str]:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT column_name, is_nullable FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = %s", (table,))
        return {r["column_name"]: r["is_nullable"] for r in cur.fetchall()}


def _constraint_def(conn, name: str) -> str | None:
    with conn.cursor() as cur:
        cur.execute("SELECT pg_get_constraintdef(oid) AS d FROM pg_constraint "
                    "WHERE conname = %s", (name,))
        row = cur.fetchone()
    return row["d"] if row else None


def _signature(conn) -> dict[str, list]:
    tables = [*NEW_TABLES, "edge_jobs"]
    with conn.cursor() as cur:
        cur.execute(
            "SELECT table_name, column_name, data_type, is_nullable, column_default "
            "FROM information_schema.columns WHERE table_schema = 'public' "
            "AND table_name = ANY(%s) ORDER BY 1, 2", (tables,))
        columns = [tuple(r.values()) for r in cur.fetchall()]
        cur.execute(
            "SELECT rel.relname, con.conname, pg_get_constraintdef(con.oid) "
            "FROM pg_constraint con JOIN pg_class rel ON rel.oid = con.conrelid "
            "WHERE rel.relname = ANY(%s) ORDER BY 1, 2", (tables,))
        constraints = [tuple(r.values()) for r in cur.fetchall()]
        cur.execute("SELECT tablename, indexname, indexdef FROM pg_indexes "
                    "WHERE tablename = ANY(%s) ORDER BY 1, 2", (tables,))
        indexes = [tuple(r.values()) for r in cur.fetchall()]
        cur.execute("SELECT tablename, policyname FROM pg_policies "
                    "WHERE tablename = ANY(%s) ORDER BY 1, 2", (tables,))
        policies = [tuple(r.values()) for r in cur.fetchall()]
    return {"columns": columns, "constraints": constraints, "indexes": indexes,
            "policies": policies}


@pytest.fixture
def seeded(pg_conn):
    """One workflow, one run and one machine to hang the new rows on."""
    with pg_conn.cursor() as cur:
        cur.execute("INSERT INTO workflows (id, tenant_id, name) VALUES ('wf_m', %s, 'm')",
                    (TENANT,))
        cur.execute("INSERT INTO runs (run_id, tenant_id, workflow_id, status) "
                    "VALUES ('run_m', %s, 'wf_m', 'running')", (TENANT,))
        cur.execute(
            "INSERT INTO edge_devices (device_id, tenant_id, user_sub, pubkey_ed25519, "
            "pubkey_fp, status) VALUES ('dev_00000000000000aa', %s, 'owner', 'pk', "
            "'fp_teach_mig', 'active')", (TENANT,))
    pg_conn.commit()
    return pg_conn


def _refused(conn, sql: str, params: tuple, error: type[Exception]) -> None:
    with pytest.raises(error):
        with conn.transaction():
            with conn.cursor() as cur:
                cur.execute(sql, params)


def _job(conn, job_id: str, kind: str, *, run_id=None, test_replay_id=None,
         probe_id=None) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO edge_jobs (job_id, tenant_id, run_id, step_id, kind, payload, "
            "timeout_at, test_replay_id, probe_id, profile) VALUES "
            "(%s, %s, %s, %s, %s, '{}'::jsonb, NOW() + interval '1 hour', %s, %s, "
            "'{\"mode\": \"default\"}'::jsonb)",
            (job_id, TENANT, run_id, job_id, kind, test_replay_id, probe_id))


# ── shape ────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("table", sorted(NEW_TABLES))
def test_every_new_table_has_its_columns_and_a_tenant_policy(pg_conn, table):
    cols = _columns(pg_conn, table)
    assert NEW_TABLES[table] <= set(cols), NEW_TABLES[table] - set(cols)
    assert cols["tenant_id"] == "NO", "tenant_id must be NOT NULL"
    with pg_conn.cursor() as cur:
        cur.execute("SELECT relrowsecurity FROM pg_class WHERE relname = %s", (table,))
        assert cur.fetchone()["relrowsecurity"] is True
        cur.execute("SELECT 1 FROM pg_policies WHERE tablename = %s AND policyname = %s",
                    (table, f"{table}_tenant"))
        assert cur.fetchone() is not None


def test_every_new_check_is_the_vocabulary(pg_conn):
    for table in ("workflow_param_sets", "edge_test_replays", "device_session_probes",
                  "notify_recipients", "run_summaries", "edge_jobs"):
        for column in vocab.VOCAB[table]:
            definition = _constraint_def(pg_conn, vocab.constraint_name(table, column))
            assert definition is not None, f"{table}.{column} CHECK missing"
            for value in vocab.values(table, column):
                assert f"'{value}'" in definition, (table, column, value)


def test_edge_jobs_gained_profile_and_run_less_links(pg_conn):
    cols = _columns(pg_conn, "edge_jobs")
    assert cols["run_id"] == "YES"
    for column in ("profile", "test_replay_id", "probe_id"):
        assert cols[column] == "YES", column
    assert {"replay_test", "session_probe", "open_login"} <= set(
        vocab.values("edge_jobs", "kind"))


# ── CHECKs refuse what the vocabulary does not name ──────────────────────────

@pytest.mark.parametrize("sql,params", [
    ("INSERT INTO workflow_param_sets (param_set_id, tenant_id, workflow_id, step_id, "
     "status, created_by) VALUES ('wps_x', %s, 'wf_m', 'map_0', 'deleted', 'u')", (TENANT,)),
    ("INSERT INTO workflow_param_sets (param_set_id, tenant_id, workflow_id, step_id, "
     "login_policy, created_by) VALUES ('wps_x', %s, 'wf_m', 'map_0', 'reuse', 'u')",
     (TENANT,)),
    ("INSERT INTO workflow_param_sets (param_set_id, tenant_id, workflow_id, step_id, "
     "rows, created_by) VALUES ('wps_x', %s, 'wf_m', 'map_0', '{}'::jsonb, 'u')", (TENANT,)),
    ("INSERT INTO edge_test_replays (test_replay_id, tenant_id, teach_session_id, step_key, "
     "recording_id, recording_version, verdict, created_by) "
     "VALUES ('etr_x', %s, 'ts', 'k', 'rec', 1, 'passed', 'u')", (TENANT,)),
    ("INSERT INTO device_session_probes (probe_id, tenant_id, device_id, origin, result) "
     "VALUES ('dsp_x', %s, 'dev_00000000000000aa', 'https://a', 'expired')", (TENANT,)),
    ("INSERT INTO device_session_probes (probe_id, tenant_id, device_id, origin, "
     "profile_mode) VALUES ('dsp_x', %s, 'dev_00000000000000aa', 'https://a', 'shared')",
     (TENANT,)),
    ("INSERT INTO notify_recipients (tenant_id, workflow_id, step_id, email, role, added_by) "
     "VALUES (%s, 'wf_m', 'n', 'a@x.vn', 'admin', 'u')", (TENANT,)),
    ("INSERT INTO notify_recipients (tenant_id, workflow_id, step_id, email, status, "
     "added_by) VALUES (%s, 'wf_m', 'n', 'a@x.vn', 'deleted', 'u')", (TENANT,)),
    ("INSERT INTO run_summaries (run_id, tenant_id, narrative_status) "
     "VALUES ('run_m', %s, 'draft')", (TENANT,)),
    # unverified text is never stored: a held narrative has no text
    ("INSERT INTO run_summaries (run_id, tenant_id, narrative, narrative_status) "
     "VALUES ('run_m', %s, 'Tổng 12 dòng', 'held')", (TENANT,)),
    ("INSERT INTO teach_session_events (tenant_id, teach_session_id, seq, kind) "
     "VALUES (%s, 'ts', 0, 'chat_turn')", (TENANT,)),
])
def test_a_value_outside_the_vocabulary_is_refused(seeded, sql, params):
    _refused(seeded, sql, params, psycopg.errors.CheckViolation)


def test_an_unknown_edge_job_kind_is_refused(seeded):
    with pytest.raises(psycopg.errors.CheckViolation):
        with seeded.transaction():
            _job(seeded, "ej_00000000000000b0", "op", run_id="run_m")


# ── edge_jobs: each kind carries exactly the link it needs ────────────────────

def test_run_less_kinds_need_their_own_link_and_no_run(seeded):
    with seeded.cursor() as cur:
        cur.execute(
            "INSERT INTO edge_test_replays (test_replay_id, tenant_id, teach_session_id, "
            "step_key, recording_id, recording_version, created_by) "
            "VALUES ('etr_1', %s, 'ts', 'k', 'rec', 1, 'u')", (TENANT,))
        cur.execute(
            "INSERT INTO device_session_probes (probe_id, tenant_id, device_id, origin) "
            "VALUES ('dsp_1', %s, 'dev_00000000000000aa', 'https://portal')", (TENANT,))
    _job(seeded, "ej_00000000000000c1", "replay_test", test_replay_id="etr_1")
    _job(seeded, "ej_00000000000000c2", "session_probe", probe_id="dsp_1")
    _job(seeded, "ej_00000000000000c3", "open_login", probe_id="dsp_1")
    _job(seeded, "ej_00000000000000c5", "replay_web", run_id="run_m")
    seeded.commit()

    bad = [
        ("replay_web", {}),                                       # run-bound, no run
        ("replay_test", {}),                                      # no test link
        ("replay_test", {"test_replay_id": "etr_1", "run_id": "run_m"}),
        ("session_probe", {"probe_id": "dsp_1", "run_id": "run_m"}),
        ("session_probe", {}),
        ("open_login", {}),                                       # no owner at all
        ("open_login", {"probe_id": "dsp_1", "run_id": "run_m"}),  # both owners
        ("open_login", {"run_id": "run_m"}),     # raised from a probe only (review DEV-14)
        ("file_read", {"run_id": "run_m", "probe_id": "dsp_1"}),
    ]
    for n, (kind, links) in enumerate(bad):
        with pytest.raises(psycopg.errors.CheckViolation):
            with seeded.transaction():
                _job(seeded, f"ej_00000000000000d{n}", kind, **links)


def test_a_test_replay_job_must_point_at_a_real_test_replay(seeded):
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        with seeded.transaction():
            _job(seeded, "ej_00000000000000e1", "replay_test", test_replay_id="etr_missing")


# ── uniqueness the spec relies on ────────────────────────────────────────────

def test_one_active_param_set_per_step_but_archived_rows_stay(seeded):
    insert = ("INSERT INTO workflow_param_sets (param_set_id, tenant_id, workflow_id, "
              "step_id, rows, status, created_by) VALUES (%s, %s, 'wf_m', 'map_0', "
              "'[{\"branch\": \"A\"}]'::jsonb, %s, 'u')")
    with seeded.cursor() as cur:
        cur.execute(insert, ("wps_1", TENANT, "active"))
        cur.execute(insert, ("wps_0", TENANT, "archived"))
    _refused(seeded, insert, ("wps_2", TENANT, "active"), psycopg.errors.UniqueViolation)


def test_one_active_recipient_per_email_regardless_of_case(seeded):
    insert = ("INSERT INTO notify_recipients (tenant_id, workflow_id, step_id, email, "
              "role, status, added_by) VALUES (%s, 'wf_m', 'notify_0', %s, 'extra', %s, 'u')")
    with seeded.cursor() as cur:
        cur.execute(insert, (TENANT, "an@x.vn", "active"))
        cur.execute(insert, (TENANT, "an@x.vn", "removed"))
    _refused(seeded, insert, (TENANT, "AN@x.vn", "active"), psycopg.errors.UniqueViolation)


def test_one_probe_per_firing_origin_and_profile(seeded):
    insert = ("INSERT INTO device_session_probes (probe_id, tenant_id, device_id, origin, "
              "profile_key, workflow_id, firing_at) VALUES (%s, %s, "
              "'dev_00000000000000aa', 'https://portal', %s, %s, %s)")
    firing = "2026-10-21T08:00:00+07:00"
    with seeded.cursor() as cur:
        cur.execute(insert, ("dsp_a", TENANT, "", "wf_m", firing))
        cur.execute(insert, ("dsp_b", TENANT, "k_branch_b", "wf_m", firing))  # other profile
        cur.execute(insert, ("dsp_c", TENANT, "", None, None))               # manual
        cur.execute(insert, ("dsp_d", TENANT, "", None, None))               # manual again
    _refused(seeded, insert, ("dsp_e", TENANT, "", "wf_m", firing),
             psycopg.errors.UniqueViolation)


def test_one_summary_per_run_and_a_unique_event_seq(seeded):
    with seeded.cursor() as cur:
        cur.execute("INSERT INTO run_summaries (run_id, tenant_id, narrative, "
                    "narrative_status) VALUES ('run_m', %s, 'Tổng 12', 'verified')",
                    (TENANT,))
        cur.execute("INSERT INTO teach_session_events (tenant_id, teach_session_id, seq, "
                    "kind) VALUES (%s, 'ts', 1, 'chat_turn')", (TENANT,))
    _refused(seeded, "INSERT INTO run_summaries (run_id, tenant_id) VALUES ('run_m', %s)",
             (TENANT,), psycopg.errors.UniqueViolation)
    _refused(seeded, "INSERT INTO teach_session_events (tenant_id, teach_session_id, seq, "
             "kind) VALUES (%s, 'ts', 1, 'draft_patch')", (TENANT,),
             psycopg.errors.UniqueViolation)


# ── idempotency + convergence of a database created before the widening ─────

def test_applying_the_step_again_changes_nothing(pg_conn):
    before = _signature(pg_conn)
    apply_step(pg_conn)
    apply_step(pg_conn)
    pg_conn.commit()
    assert _signature(pg_conn) == before
    with pg_conn.cursor() as cur:
        cur.execute(
            "SELECT count(*) AS n FROM pg_constraint con JOIN pg_class rel "
            "ON rel.oid = con.conrelid WHERE rel.relname = 'edge_jobs' AND con.contype = 'f' "
            "AND pg_get_constraintdef(con.oid) LIKE '%%(test_replay_id)%%'")
        assert cur.fetchone()["n"] == 1, "re-apply duplicated the edge_jobs FK"


def test_a_database_created_before_the_widening_converges(pg_conn):
    narrow = "'replay_web', 'record_web', 'file_read', 'file_write', 'desktop_action'"
    with pg_conn.cursor() as cur:
        cur.execute("ALTER TABLE edge_jobs DROP CONSTRAINT chk_edge_jobs_linkage")
        cur.execute("ALTER TABLE edge_jobs DROP CONSTRAINT chk_edge_jobs_kind")
        cur.execute(f"ALTER TABLE edge_jobs ADD CONSTRAINT chk_edge_jobs_kind "
                    f"CHECK (kind IN ({narrow}))")
        cur.execute("ALTER TABLE edge_jobs ALTER COLUMN run_id SET NOT NULL")
        cur.execute("ALTER TABLE edge_jobs DROP COLUMN profile")
    pg_conn.commit()

    apply_step(pg_conn)
    pg_conn.commit()

    assert _columns(pg_conn, "edge_jobs")["run_id"] == "YES"
    assert "profile" in _columns(pg_conn, "edge_jobs")
    definition = _constraint_def(pg_conn, "chk_edge_jobs_kind")
    for value in vocab.values("edge_jobs", "kind"):
        assert f"'{value}'" in definition, value
    assert _constraint_def(pg_conn, "chk_edge_jobs_linkage") is not None
