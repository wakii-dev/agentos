"""prod-data-relay R-12..R-18 (issue #2276) — the transform phase on real Postgres.

Needs the test PG (AGENTOPS_TEST_PG_URL, ``scripts/test-eks.sh``). Two throwaway databases
play CI and prod with the SAME small schema: the tables the rules touch, with the columns
and CHECK vocabularies of the migrations. Pins per rule the rows changed and the rows left
alone, idempotency, the tables the relay does not carry, the full-column ref scan, an
additive target column and a source with an empty migration ledger. The last test runs every statement on the REAL migrated schema,
so a renamed table or column turns it red.
"""
from __future__ import annotations

import asyncio
import importlib
import json
import sys
from pathlib import Path

import psycopg
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "data"))

from services.tests.test_ci_to_eks_mirror import (  # noqa: E402,F401 — fixtures
    _test_pg_counts_as_the_port_forward, throwaway_dbs)
from services.tests.test_ci_to_eks_mirror_relay import (  # noqa: E402,F401 — fixture + helpers
    ROW_QUERIES,
    _bundle,
    _exec,
    _import,
    _rows,
    pair,
)

from services.tests._dwf_wire_support import (  # noqa: E402,F401 — fixtures
    TENANT,
    FakeTemporal,
    store,
    temporal,
    wire_pack,
)
from services.tests._dwf_wire_support import rows as wire_rows  # noqa: E402

cat = importlib.import_module("_mirror_catalog")
cp = importlib.import_module("_mirror_copy")
rb = importlib.import_module("_relay_bundle")
tf = importlib.import_module("_relay_transform")
ph = importlib.import_module("_relay_phase")

RUN_STATUS = ("'pending','running','awaiting_approval','awaiting_login','degraded',"
              "'succeeded','partially_failed','failed','cancelled'")
SCHEMA = f"""
CREATE TABLE schema_migrations (id BIGSERIAL PRIMARY KEY, version TEXT NOT NULL);
INSERT INTO schema_migrations (version) VALUES ('dev-abc123');
CREATE TABLE sessions (key TEXT PRIMARY KEY, encrypted BYTEA NOT NULL,
                       expires_at TIMESTAMPTZ, supersedes_session_key TEXT);
CREATE TABLE session_worker_binding (session_key TEXT NOT NULL, worker_id TEXT NOT NULL,
                                     PRIMARY KEY (session_key, worker_id));
CREATE TABLE skill_recordings (id TEXT PRIMARY KEY, session_ref TEXT);
CREATE TABLE workflow_session_bindings (
    id BIGSERIAL PRIMARY KEY, scope TEXT NOT NULL, workflow_id TEXT, team_session_id TEXT,
    worker_id TEXT, source_key TEXT, recording_id TEXT, session_key TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT wsb_scope_identity_check CHECK (
        (scope = 'published' AND workflow_id IS NOT NULL AND worker_id IS NOT NULL
         AND session_key IS NOT NULL)
        OR (scope = 'draft' AND team_session_id IS NOT NULL
            AND (worker_id IS NOT NULL OR source_key IS NOT NULL))));
CREATE TABLE session_remediations (remediation_id TEXT PRIMARY KEY,
                                   source_session_key TEXT NOT NULL);
CREATE TABLE mcp_servers (id TEXT PRIMARY KEY, base_url TEXT NOT NULL,
                          enabled BOOLEAN NOT NULL DEFAULT TRUE,
                          updated_by TEXT NOT NULL DEFAULT 'seed',
                          updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW());
CREATE TABLE runs (run_id TEXT PRIMARY KEY,
                   status TEXT NOT NULL CHECK (status IN ({RUN_STATUS})),
                   outputs_json JSONB, error TEXT, finished_at TIMESTAMPTZ);
CREATE TABLE approvals (approval_id TEXT PRIMARY KEY,
                        run_id TEXT NOT NULL REFERENCES runs(run_id),
                        status TEXT NOT NULL CHECK (status IN
                            ('pending','approved','rejected','cancelled')),
                        decided_by TEXT, decided_at TIMESTAMPTZ);
CREATE TABLE human_tasks (id TEXT PRIMARY KEY, run_id TEXT,
                          status TEXT NOT NULL CHECK (status IN
                              ('pending','completed','expired','cancelled')),
                          response_data JSONB, completed_at TIMESTAMPTZ);
CREATE TABLE run_steps (id BIGSERIAL PRIMARY KEY,
                        run_id TEXT NOT NULL REFERENCES runs(run_id),
                        status TEXT NOT NULL CHECK (status IN
                            ('running','succeeded','failed','skipped','degraded')),
                        error TEXT, finished_at TIMESTAMPTZ);
CREATE TABLE workflow_schedules (id TEXT PRIMARY KEY, enabled BOOLEAN NOT NULL DEFAULT TRUE,
                                 schedule_mode TEXT NOT NULL DEFAULT 'auto',
                                 cron_expression TEXT NOT NULL DEFAULT '',
                                 temporal_schedule_id TEXT, default_inputs JSONB DEFAULT '{{}}');
CREATE TABLE workflow_versions (id TEXT PRIMARY KEY, definition_json JSONB NOT NULL);
CREATE TABLE workflow_drafts (id TEXT PRIMARY KEY, definition_json JSONB NOT NULL);
CREATE TABLE workflow_param_sets (id TEXT PRIMARY KEY, rows JSONB NOT NULL DEFAULT '[]');
CREATE TABLE skill_versions (id TEXT PRIMARY KEY, spec_json JSONB NOT NULL);
CREATE TABLE workers (id TEXT PRIMARY KEY, config_json JSONB DEFAULT '{{}}');
CREATE TABLE edge_devices (device_id TEXT PRIMARY KEY);
CREATE TABLE edge_jobs (job_id TEXT PRIMARY KEY,
                        device_id TEXT REFERENCES edge_devices(device_id));
CREATE TABLE edge_test_replays (test_replay_id TEXT PRIMARY KEY, verdict TEXT,
                                job_id TEXT REFERENCES edge_jobs(job_id),
                                device_id TEXT REFERENCES edge_devices(device_id));
CREATE TABLE workflows (id TEXT PRIMARY KEY,
                        status TEXT NOT NULL CHECK (status IN
                            ('draft','tested','published','deprecated','archived')),
                        definition_json JSONB NOT NULL DEFAULT '{{}}',
                        current_version_id TEXT, published_at TIMESTAMPTZ,
                        updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW());
CREATE TABLE trigger_cursor (tenant_id TEXT NOT NULL, trigger_key TEXT NOT NULL,
                             workflow_id TEXT NOT NULL,
                             status TEXT NOT NULL DEFAULT 'active'
                                 CHECK (status IN ('active', 'disabled')),
                             updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                             PRIMARY KEY (tenant_id, trigger_key));
CREATE TABLE edge_policy_packs (pack_id TEXT PRIMARY KEY, policy JSONB NOT NULL);
CREATE TABLE device_site_grants (grant_id TEXT PRIMARY KEY, origin TEXT NOT NULL);
CREATE FUNCTION no_app_event() RETURNS trigger LANGUAGE plpgsql AS
  $$ BEGIN RAISE EXCEPTION 'user trigger fired during the transform phase'; END $$;
CREATE TRIGGER runs_no_update BEFORE UPDATE ON runs FOR EACH ROW
  EXECUTE FUNCTION no_app_event();
CREATE TRIGGER sessions_no_delete BEFORE DELETE ON sessions FOR EACH ROW
  EXECUTE FUNCTION no_app_event();
"""
SOURCE_ROWS = """
INSERT INTO sessions VALUES
  ('s_live', '\\x01', now() + interval '1 day', NULL), ('s_open', '\\x01', NULL, NULL),
  ('s_dead', '\\x01', now() - interval '1 day', NULL),
  ('s_dead2', '\\x01', now() - interval '1 second', 's_dead'),
  ('s_next', '\\x01', NULL, 's_dead2'), ('s_keep', '\\x01', NULL, 's_live'),
  ('s_gone', '\\x01', now() - interval '1 hour', NULL),
  ('s_old', '\\x01', now() - interval '2 days', NULL),
  ('s_old2', '\\x01', now() - interval '1 day', 's_old'),
  ('s_def', '\\x01', now() - interval '3 days', NULL),
  ('s_param', '\\x01', now() - interval '3 days', NULL);
INSERT INTO session_worker_binding VALUES ('s_dead', 'w1'), ('s_live', 'w1'), ('s_open', 'w2');
INSERT INTO skill_recordings VALUES ('r1', 's_dead'), ('r2', 's_live'), ('r3', NULL);
INSERT INTO workflow_session_bindings
  (scope, workflow_id, team_session_id, worker_id, recording_id, session_key) VALUES
  ('draft', NULL, 'ts1', 'w1', 'r1', 's_dead'), ('draft', NULL, 'ts2', 'w1', 'r2', 's_live'),
  ('published', 'wf1', NULL, 'w1', 'r1', 's_dead2'),
  ('published', 'wf2', NULL, 'w1', 'r2', 's_live');
INSERT INTO session_remediations VALUES ('rem1', 's_dead'), ('rem2', 's_gone');
INSERT INTO workflows (id, status, definition_json, current_version_id, published_at) VALUES
  ('wf1', 'published', '{"triggers": [{"kind": "schedule", "cron": "0 8 * * *"}]}', 'v1',
   '2026-11-01T00:00:00Z'),
  ('wf2', 'published', '{"steps": []}', 'v2', '2026-11-01T00:00:00Z'),
  ('wf3', 'published', '{"triggers": [{"kind": "chat"}]}', 'v3', NULL),
  ('wf4', 'tested', '{"triggers": [{"kind": "ticket"}]}', 'v4', NULL),
  ('wf5', 'published', '{"triggers": [{"kind": "chat"}, {"kind": "ticket"}]}', 'v5',
   '2026-11-02T00:00:00Z'),
  ('wf6', 'published', '{"triggers": {"kind": "schedule"}}', 'v6', NULL),
  ('wf7', 'published', '{"triggers": ["schedule"]}', 'v7', NULL),
  ('wf8', 'deprecated', '{"triggers": [{"kind": "schedule"}]}', 'v8', NULL),
  ('wf9', 'draft', '{"steps": [{"capability": "fetch.cqt",
                                "inputs": {"cqt_session_key": "s_def"}}]}', NULL, NULL);
INSERT INTO workflow_param_sets VALUES ('ps1', '[{"inputs": {"bi_session_keys": ["s_param"]}}]');
INSERT INTO workflow_versions VALUES ('v1', '{"steps": []}');
INSERT INTO skill_versions VALUES ('sv1', '{"operations": [{"params": {"note": "s_gone is a word"}}]}');
INSERT INTO trigger_cursor (tenant_id, trigger_key, workflow_id, status) VALUES
  ('t', 'wf5#ticket0', 'wf5', 'active'), ('t', 'wf4#ticket0', 'wf4', 'active'),
  ('t', 'wf2#ticket0', 'wf2', 'active'), ('t', 'wf1#ticket0', 'wf1', 'disabled');
INSERT INTO mcp_servers (id, base_url, enabled) VALUES
  ('m1', 'https://mcp.ci.example:8443/mcp/a?x=1', TRUE),
  ('m2', 'http://MCP.ci.example/', TRUE),
  ('m3', 'https://mcp.ci.example.evil.example/x', TRUE),
  ('m4', 'https://other.example/mcp.ci.example', FALSE),
  ('m5', 'https://svc@mcp.ci.example/z', FALSE),
  ('m6', 'https://old.ci.example/x', TRUE), ('m7', 'https://old.ci.example/y', FALSE),
  ('m8', 'https://xold.ci.example/x', TRUE),
  ('m9', 'HTTPS://MCP.CI.EXAMPLE:9443/u', TRUE),
  ('m10', 'http://[fd00::1]:8080/mcp', TRUE);
INSERT INTO runs (run_id, status, error, outputs_json) VALUES
  ('r_ok', 'succeeded', NULL, '{"n": 1}'),
  ('r_fail', 'failed', 'boom at https://mcp.ci.example/x', NULL),
  ('r_deg', 'degraded', NULL, NULL), ('r_part', 'partially_failed', NULL, NULL),
  ('r_can', 'cancelled', 'Cancelled by user', NULL), ('r_run', 'running', NULL, '{"k": 2}'),
  ('r_wait', 'awaiting_approval', NULL, NULL), ('r_login', 'awaiting_login', NULL, NULL),
  ('r_pend', 'pending', NULL, NULL),
  ('r_reaped', 'failed', 'Run timed out — orphaned (no terminal result after 6h)', NULL);
INSERT INTO approvals (approval_id, run_id, status, decided_by) VALUES
  ('a1', 'r_wait', 'pending', NULL), ('a2', 'r_wait', 'approved', 'lead'),
  ('a3', 'r_ok', 'pending', NULL), ('a4', 'r_reaped', 'pending', NULL);
INSERT INTO human_tasks (id, run_id, status) VALUES
  ('h1', 'r_login', 'pending'), ('h2', NULL, 'pending'), ('h3', 'r_run', 'completed'),
  ('h4', 'r_ok', 'pending'), ('h5', 'r_reaped', 'pending');
INSERT INTO run_steps (run_id, status) VALUES
  ('r_run', 'running'), ('r_run', 'succeeded'), ('r_ok', 'running');
INSERT INTO workflow_schedules (id, enabled, cron_expression, temporal_schedule_id) VALUES
  ('sc1', TRUE, '0 8 * * *', 'agentos-sc1'), ('sc2', FALSE, '', NULL),
  ('sc3', FALSE, '0 9 * * 1', 'agentos-sc3');
INSERT INTO edge_devices VALUES ('dev_ci');
INSERT INTO edge_jobs VALUES ('ej_ci', 'dev_ci');
INSERT INTO edge_test_replays VALUES ('etr1', 'pass', 'ej_ci', 'dev_ci'),
                                     ('etr2', 'fail', NULL, NULL);
INSERT INTO edge_policy_packs VALUES ('pp1', '{"rules": []}');
INSERT INTO device_site_grants VALUES ('dsg1', 'https://portal.example');
"""
TARGET_ROWS = "INSERT INTO edge_devices VALUES ('dev_prod');"
HOSTS = ("--map-host", "mcp.ci.example=mcp.prod.example", "--source-only-host",
         "old.ci.example", "--source-only-host", "mcp.ci.example")
STEPS = {"T1.1": 3, "T2.1": 4, "T2.2": 1, "T3.1": 2, "T3.2": 2, "T3.3": 1, "T3.4": 4,
         "T4.1": 2, "T4.2": 1, "T4.3": 2}
SESSION_DEPENDANTS = ("SELECT * FROM session_worker_binding ORDER BY 1, 2",
                      "SELECT * FROM skill_recordings ORDER BY 1",
                      "SELECT scope, recording_id, session_key FROM "
                      "workflow_session_bindings ORDER BY id",
                      "SELECT * FROM session_remediations ORDER BY 1")


@pytest.fixture
def dbs(throwaway_dbs):  # noqa: F811
    src, dst = throwaway_dbs
    for dsn in (src, dst):
        _exec(dsn, SCHEMA)
    _exec(src, SOURCE_ROWS)
    _exec(dst, TARGET_ROWS)
    return src, dst


def _apply(root, dst, *extra):
    return _import(root, dst, "--apply", "--allow-nonempty-target", *HOSTS, *extra)


def _progress(root: Path) -> dict:
    return json.loads(root.with_name(root.name + ".progress.json").read_text())


def _col(dsn, query):
    return [row[0] for row in _rows(dsn, query)]


def test_export_leaves_the_device_tables_out_and_keeps_policy_grants_and_evidence(
        dbs, tmp_path):
    src, _ = dbs
    db = json.loads((_bundle(src, tmp_path) / rb.MANIFEST).read_text())["db"]
    names = {t["table"] for t in db["tables"]}
    gone = {"public.edge_devices", "public.edge_jobs", "public.edge_test_replays"}
    assert gone <= set(db["excluded"]) and not names & gone
    assert {"public.edge_policy_packs", "public.device_site_grants",
            "public.sessions"} <= names


def test_plan_lists_every_rule_and_writes_nothing(dbs, tmp_path, capsys):
    src, dst = dbs
    root = _bundle(src, tmp_path)
    assert _import(root, dst, "--plan", *HOSTS) == 0
    out = capsys.readouterr().out
    assert "T1.1 DELETE public.sessions" in out and "(up to 11 row(s) in the bundle)" in out
    assert "--map-host mcp.ci.example → mcp.prod.example" in out
    assert "NOT CARRIED public.edge_devices — linked machines" in out
    assert "NOT CARRIED public.edge_test_replays — trial replays" in out
    assert _rows(dst, "SELECT count(*) FROM runs") == [(0,)]


def test_apply_runs_every_transform_once(dbs, tmp_path, capsys):
    src, dst = dbs
    root = _bundle(src, tmp_path)
    assert _apply(root, dst) == 0
    out = capsys.readouterr().out
    assert _progress(root)["transform"]["steps"] == STEPS
    assert "T3.4 UPDATE public.runs — runs in a non-terminal status: 4 row(s)" in out
    assert f"transform: {sum(STEPS.values())} row(s) changed in {len(STEPS)} step(s)" in out

    assert _progress(root)["transform"]["counted"] == {"T1.2": 4, "T3.5": 1, "T3.6": 2}
    assert "T1.2 COUNT public.sessions — expired sessions KEPT because a binding, " \
           "recording, successor or definition names them: 4 row(s)" in out
    assert "T3.6 COUNT public.human_tasks — pending human tasks LEFT (run ended or no run) " \
           "— not changed, review: 2 row(s)" in out
    assert _progress(root)["transform"]["listed"] == {"T4.3": ["wf1", "wf5"]}
    assert "T4.3 public.workflows id = wf1" in out and "T4.3 public.workflows id = wf5" in out
    # every column is scanned for the source hosts: history keeps naming them (NOTE only)
    assert "hosts scan: every non-bytea column of" in out
    assert "NOTE host public.runs.error: 1 row(s)" in out  # r_fail's history
    # m4 (host in the path) + m6, m7 (disabled rows still on the source-only host)
    assert "NOTE host public.mcp_servers.base_url: 3 row(s)" in out

    # T1 — only the expired sessions NOTHING names go (s_old once its successor went);
    # a referenced one stays with every binding, so the next login can inherit them —
    # named by a column, or only by a string in a definition (s_def, nested in a step)
    # or a saved input set (s_param, in an array); a mere substring (s_gone) is no name
    assert _col(dst, "SELECT key FROM sessions ORDER BY 1") == [
        "s_dead", "s_dead2", "s_def", "s_keep", "s_live", "s_next", "s_open", "s_param"]
    assert _rows(dst, "SELECT key, supersedes_session_key FROM sessions ORDER BY 1") == \
        _rows(src, "SELECT key, supersedes_session_key FROM sessions "
                   "WHERE key NOT IN ('s_gone', 's_old', 's_old2') ORDER BY 1")
    for query in SESSION_DEPENDANTS:
        assert _rows(dst, query) == _rows(src, query)

    # T2 — only the host, matched whole; a source-only host left enabled is disabled
    assert _rows(dst, "SELECT id, base_url, enabled, updated_by FROM mcp_servers "
                      "ORDER BY length(id), id") == [
        ("m1", "https://mcp.prod.example:8443/mcp/a?x=1", True, tf.ACTOR),
        ("m2", "http://mcp.prod.example/", True, tf.ACTOR),
        ("m3", "https://mcp.ci.example.evil.example/x", True, "seed"),
        ("m4", "https://other.example/mcp.ci.example", False, "seed"),
        ("m5", "https://svc@mcp.prod.example/z", False, tf.ACTOR),
        ("m6", "https://old.ci.example/x", False, tf.ACTOR),
        ("m7", "https://old.ci.example/y", False, "seed"),
        ("m8", "https://xold.ci.example/x", True, "seed"),
        ("m9", "HTTPS://mcp.prod.example:9443/u", True, tf.ACTOR),  # upper case + port
        ("m10", "http://[fd00::1]:8080/mcp", True, "seed")]  # IPv6 literal: not a host

    # T3 — in-flight runs and their waits; terminal runs and history untouched
    runs = {r[0]: r[1:] for r in _rows(
        dst, "SELECT run_id, status, error, outputs_json, finished_at IS NOT NULL FROM runs")}
    for run_id in ("r_run", "r_wait", "r_login", "r_pend"):
        assert runs[run_id][:2] == ("cancelled", tf.RUN_CANCEL_REASON) and runs[run_id][3]
    assert runs["r_run"][2] == {"k": 2}  # outputs are history: not rewritten
    assert {k: v[:2] for k, v in runs.items() if k not in
            ("r_run", "r_wait", "r_login", "r_pend")} == {
        "r_ok": ("succeeded", None), "r_fail": ("failed", "boom at https://mcp.ci.example/x"),
        "r_reaped": ("failed", "Run timed out — orphaned (no terminal result after 6h)"),
        "r_deg": ("degraded", None),
        "r_part": ("partially_failed", None), "r_can": ("cancelled", "Cancelled by user")}
    assert _rows(dst, "SELECT approval_id, status, decided_by, decided_at IS NOT NULL "
                      "FROM approvals ORDER BY 1") == [
        ("a1", "cancelled", "system:run_ended", True), ("a2", "approved", "lead", False),
        ("a3", "pending", None, False),
        ("a4", "cancelled", "system:run_ended", True)]  # reaped run: the app keeps it live
    assert _rows(dst, "SELECT id, status, response_data FROM human_tasks ORDER BY 1") == [
        ("h1", "cancelled", {"reason": "data_migration"}), ("h2", "pending", None),
        ("h3", "completed", None), ("h4", "pending", None),
        ("h5", "cancelled", {"reason": "data_migration"})]
    assert _rows(dst, "SELECT run_id, status, error FROM run_steps ORDER BY id") == [
        ("r_run", "failed", tf.RUN_CANCEL_REASON), ("r_run", "succeeded", None),
        ("r_ok", "running", None)]

    # T4 — disarmed, Temporal id cleared, cron and mode kept
    assert _rows(dst, "SELECT id, enabled, schedule_mode, cron_expression, "
                      "temporal_schedule_id FROM workflow_schedules ORDER BY 1") == [
        ("sc1", False, "auto", "0 8 * * *", None), ("sc2", False, "auto", "", None),
        ("sc3", False, "auto", "0 9 * * 1", None)]

    # T4 — only a PUBLISHED workflow declaring a schedule/ticket trigger is held; only
    # its status moves (version pointer and published_at stay); its cursor is disabled
    assert _col(dst, "SELECT id FROM workflows WHERE status = 'tested' ORDER BY 1") == [
        "wf1", "wf4", "wf5"]
    assert _col(dst, "SELECT id FROM workflows WHERE status = 'published' ORDER BY 1") == [
        "wf2", "wf3", "wf6", "wf7"]
    held = "SELECT id, current_version_id, published_at, definition_json FROM workflows " \
           "ORDER BY 1"
    assert _rows(dst, held) == _rows(src, held)
    assert _rows(dst, "SELECT workflow_id, status FROM trigger_cursor ORDER BY 1") == [
        ("wf1", "disabled"), ("wf2", "active"), ("wf4", "active"), ("wf5", "disabled")]

    # T5 — the target keeps its own devices; nothing device-bound came over
    assert _col(dst, "SELECT device_id FROM edge_devices") == ["dev_prod"]
    assert _rows(dst, "SELECT (SELECT count(*) FROM edge_jobs), "
                      "(SELECT count(*) FROM edge_test_replays)") == [(0, 0)]
    assert _rows(dst, "SELECT count(*) FROM edge_policy_packs") == [(1,)]
    assert _rows(dst, "SELECT count(*) FROM device_site_grants") == [(1,)]


def test_a_second_run_changes_nothing_and_verify_counts_the_deleted_rows(dbs, tmp_path,
                                                                        capsys):
    src, dst = dbs
    root = _bundle(src, tmp_path)
    assert _apply(root, dst) == 0
    snapshot = "SELECT md5(string_agg(t::text, '|' ORDER BY t::text)) FROM {} t"
    tables = ("sessions", "runs", "approvals", "human_tasks", "run_steps", "mcp_servers",
              "workflow_schedules", "workflow_session_bindings", "skill_recordings",
              "workflows", "trigger_cursor")
    before = [_rows(dst, snapshot.format(t)) for t in tables]
    capsys.readouterr()
    assert _import(root, dst, "--verify", *HOSTS) == 0  # 11 sessions = 8 + 3 deleted
    assert "verify db: 0 mismatch(es)" in capsys.readouterr().out

    assert _apply(root, dst, "--skip-done") == 0
    assert "transform: done earlier, skipped" in capsys.readouterr().out
    # the rules themselves are idempotent: run again by hand, every step changes 0 rows
    link = cp.Link(dst, target=True)
    try:
        db = rb.verify(root)["db"]
        opts = tf.Options((("mcp.ci.example", "mcp.prod.example"),),
                          ("old.ci.example", "mcp.ci.example"))
        again = ph.apply(link.conn, tf.build(link.conn, db, opts),
                         {t["table"] for t in db["tables"]})
    finally:
        link.close()
    assert again["steps"] == dict.fromkeys(STEPS, 0)
    assert again["counted"] == {"T1.2": 4, "T3.5": 1, "T3.6": 2}
    assert [_rows(dst, snapshot.format(t)) for t in tables] == before


def test_resume_with_other_host_options_is_refused_before_any_write(dbs, tmp_path):
    src, dst = dbs
    root = _bundle(src, tmp_path)
    assert _apply(root, dst) == 0
    path = root.with_name(root.name + ".progress.json")
    progress = json.loads(path.read_text())
    del progress["tables"]["public.runs"]  # a resume WOULD reload this table first
    path.write_text(json.dumps(progress))
    _exec(dst, "SET session_replication_role = replica; "
               "UPDATE runs SET error = 'marker' WHERE run_id = 'r_ok'")
    cfg = importlib.import_module("mirror_config")
    with pytest.raises(cfg.ConfigError, match="ran earlier with other --map-host"):
        _import(root, dst, "--apply", "--allow-nonempty-target", "--skip-done")
    assert _rows(dst, "SELECT error FROM runs WHERE run_id = 'r_ok'") == [("marker",)]
    # without the progress record --verify cannot account for the deleted rows: loud
    path.unlink()
    assert _import(root, dst, "--verify", *HOSTS) == 1


def test_verify_fails_from_the_target_state_when_the_transform_did_not_run(
        dbs, tmp_path, monkeypatch, capsys):
    """The tables loaded, the phase never ran (and so wrote no record): the row counts
    alone would pass — the re-counted rule WHEREs do not."""
    src, dst = dbs
    root = _bundle(src, tmp_path)
    monkeypatch.setattr(ph, "run_phase", lambda *a, **k: None)
    assert _apply(root, dst) == 0
    capsys.readouterr()
    assert _import(root, dst, "--verify", *HOSTS) == 1
    out = capsys.readouterr().out
    for line in ("transform T1.1 public.sessions: 2 row(s) still match",  # first layer
                 "transform T2.1 public.mcp_servers: 4 row(s) still match",
                 "transform T3.4 public.runs: 4 row(s) still match",
                 "transform T4.1 public.workflow_schedules: 2 row(s) still match",
                 "transform T4.3 public.workflows: 2 row(s) still match",
                 "transform T2 check public.mcp_servers: 4 row(s) — enabled rows still naming"):
        assert f"MISMATCH  {line}" in out, out
    assert "(no transform record: expiry measured at now())" in out


def test_verify_rechecks_what_the_phase_left_on_the_rows_it_changed(dbs, tmp_path, capsys):
    """A wait reopened on a run the phase cancelled, a cursor re-armed on a workflow it
    held: the step WHEREs no longer see them (their parent row changed) — the checks do."""
    src, dst = dbs
    root = _bundle(src, tmp_path)
    assert _apply(root, dst) == 0
    _exec(dst, "UPDATE approvals SET status = 'pending' WHERE approval_id = 'a1'; "
               "UPDATE trigger_cursor SET status = 'active' WHERE workflow_id = 'wf5'")
    capsys.readouterr()
    assert _import(root, dst, "--verify", *HOSTS) == 1
    out = capsys.readouterr().out
    assert "MISMATCH  transform T3 check public.approvals: 1 row(s) — approvals still open " \
           "on a run this phase cancelled" in out
    assert "MISMATCH  transform T4 check public.trigger_cursor: 1 row(s) — trigger_cursor " \
           "still active on a workflow this phase held" in out


def test_a_pending_record_of_an_aborted_transaction_runs_the_phase(dbs, tmp_path,
                                                                    monkeypatch):
    src, dst = dbs
    root = _bundle(src, tmp_path)
    with monkeypatch.context() as m:  # NOT monkeypatch.undo(): that also drops the autouse
        m.setattr(ph, "run_phase", lambda *a, **k: None)  # CI-host-as-port-forward patch
        assert _apply(root, dst) == 0  # tables loaded, no phase
    with psycopg.connect(dst) as conn:  # a transaction that rolled back
        xid = conn.execute("SELECT pg_current_xact_id()::text").fetchone()[0]
        conn.rollback()
    path = root.with_name(root.name + ".progress.json")
    progress = json.loads(path.read_text())
    opts = tf.Options((("mcp.ci.example", "mcp.prod.example"),),
                      ("old.ci.example", "mcp.ci.example"))
    progress["transform"] = {"done": False, "xid": xid, "options": opts.record(),
                             "steps": {}, "deleted": {}}
    path.write_text(json.dumps(progress))
    assert _apply(root, dst, "--skip-done") == 0
    record = _progress(root)["transform"]
    assert record["done"] is True and record["steps"] == STEPS and record["xid"] != xid
    assert _import(root, dst, "--verify", *HOSTS) == 0


def test_a_resume_that_would_reload_a_table_after_the_transform_is_refused(dbs, tmp_path):
    src, dst = dbs
    root = _bundle(src, tmp_path)
    assert _apply(root, dst) == 0
    path = root.with_name(root.name + ".progress.json")
    progress = json.loads(path.read_text())
    del progress["tables"]["public.runs"]
    path.write_text(json.dumps(progress))
    cfg = importlib.import_module("mirror_config")
    with pytest.raises(cfg.ConfigError, match=r"1 table\(s\) \(public.runs\) would be loaded "
                                              "after the transform phase ran"):
        _apply(root, dst, "--skip-done")
    assert _rows(dst, "SELECT status FROM runs WHERE run_id = 'r_run'") == [("cancelled",)]


@pytest.mark.parametrize("lost", ["retried", "process died"])
def test_a_commit_whose_record_was_lost_ends_correct(dbs, tmp_path, monkeypatch, capsys, lost):
    """The phase COMMITs, then the promotion of its record fails. The pending record
    (written before the commit, with the transaction id) is settled by pg_xact_status:
    the phase does not run twice and --verify accounts for exactly the rows it deleted."""
    src, dst = dbs
    root = _bundle(src, tmp_path)
    real_save = ph.save_progress
    calls = []

    def save(path, progress):
        record = progress.get("transform") or {}
        if record.get("done") and not calls:
            calls.append(1)
            raise (psycopg.OperationalError("connection lost") if lost == "retried"
                   else RuntimeError("killed"))
        real_save(path, progress)
    monkeypatch.setattr(ph, "save_progress", save)
    monkeypatch.setattr(cp, "RETRY_BASE_S", 0.0)
    if lost == "retried":
        assert _apply(root, dst) == 0  # with_retry reopens and runs the phase again
    else:
        with pytest.raises(RuntimeError):
            _apply(root, dst)
        assert _progress(root)["transform"]["done"] is False
        assert _apply(root, dst, "--skip-done") == 0
    out = capsys.readouterr().out
    assert "transform: committed earlier (transaction " in out and "recorded now" in out
    record = _progress(root)["transform"]
    assert record["done"] is True and record["steps"] == STEPS
    assert record["deleted"] == {"public.sessions": 3}
    assert _import(root, dst, "--verify", *HOSTS) == 0
    assert "verify db: 0 mismatch(es)" in capsys.readouterr().out


def test_a_definition_stored_as_a_quoted_json_string_fails_the_phase(dbs, tmp_path):
    """The app's reader accepts a definition stored as a JSON string; T1 / T4 cannot read
    its keys or triggers, so the phase refuses (rolls back) instead of guessing."""
    src, dst = dbs
    _exec(src, "INSERT INTO workflows (id, status, definition_json) VALUES ('wf_s', "
               "'published', to_jsonb('{\"triggers\": [{\"kind\": \"schedule\"}]}'::text))")
    root = _bundle(src, tmp_path)
    with pytest.raises(cp.MirrorError, match=r"T1 check public\.workflows: 1 row\(s\) — "
                                             "definition_json stored as a quoted JSON string"):
        _apply(root, dst)
    assert _rows(dst, "SELECT count(*) FROM runs WHERE status = 'running'") == [(1,)]


def test_an_enabled_row_the_host_parser_missed_fails_the_phase(dbs, tmp_path):
    """No scheme ⇒ the host is not parsed, so T2.1 does not map it; the check finds the
    source host in the enabled row and rolls the whole phase back."""
    src, dst = dbs
    _exec(src, "INSERT INTO mcp_servers (id, base_url) VALUES ('m11', 'mcp.ci.example/x')")
    root = _bundle(src, tmp_path)
    with pytest.raises(cp.MirrorError, match=r"T2 check public\.mcp_servers: 1 row\(s\) — "
                                             "enabled rows still naming mcp.ci.example"):
        _apply(root, dst)
    assert _rows(dst, "SELECT count(*) FROM runs WHERE status = 'running'") == [(1,)]
    assert _rows(dst, "SELECT base_url FROM mcp_servers WHERE id = 'm1'") == [
        ("https://mcp.ci.example:8443/mcp/a?x=1",)]  # rolled back with it


def test_a_carried_table_with_a_key_into_an_excluded_one_is_refused(dbs, tmp_path):
    src, dst = dbs
    for dsn in (src, dst):  # nullable: still refused, nothing is cleared to make it fit
        _exec(dsn, "CREATE TABLE keeper (id INT PRIMARY KEY, device_id TEXT "
                   "REFERENCES edge_devices(device_id))")
    root = _bundle(src, tmp_path)
    with pytest.raises(cp.MirrorError, match=r"public\.keeper \(device_id\) → "
                       r"public\.edge_devices — nothing written"):
        _import(root, dst, "--plan", *HOSTS)
    with pytest.raises(cp.MirrorError, match="nothing written"):
        _apply(root, dst)
    assert _rows(dst, "SELECT count(*) FROM sessions") == [(0,)]


# ── V1: refs left in ANY column ──────────────────────────────────────────────

VAULT = """
CREATE DOMAIN refpath AS TEXT;
CREATE TABLE vault (id INT PRIMARY KEY, path TEXT, dom refpath, parts JSONB[],
                    blob BYTEA, empty_blob BYTEA, doc JSON);
"""
VAULT_ROWS = """
INSERT INTO vault VALUES
  (1, 'minio://agentos-ci/a', 'minio://agentos-ci/d', ARRAY['{"u": "s3://agentos-ci/p"}'::jsonb],
   'minio://agentos-ci/in-bytes', NULL, NULL),
  (2, NULL, 'plain', NULL, NULL, NULL, '{"u": "minio:\\/\\/agentos-ci\\/j"}'),
  (3, 's3://agentos-ci/b', NULL, NULL, NULL, NULL, NULL);
"""


@pytest.fixture
def vault(pair):  # noqa: F811
    src, dst = pair
    for dsn in (src, dst):
        _exec(dsn, VAULT)
    _exec(src, VAULT_ROWS)
    return src, dst


def test_a_ref_left_in_a_column_the_export_did_not_count_fails_apply_and_verify(
        vault, tmp_path, capsys):
    src, dst = vault
    root = _bundle(src, tmp_path, "agentos-ci")
    args = ("--target-bucket", "agentos-prod", "--allow-nonempty-target")
    assert _import(root, dst, "--apply", *args) == 1
    out = capsys.readouterr().out
    assert "MISMATCH  public.vault.dom: 1 row(s) still reference bucket agentos-ci" in out
    assert "MISMATCH  public.vault.parts: 1 row(s) still reference bucket agentos-ci" in out
    # a ``json`` column keeps its text as written: "minio:\\/\\/…" is the same ref once
    # parsed, so the scan reads it as jsonb (normalised) and finds it
    assert "MISMATCH  public.vault.doc: 1 row(s) still reference bucket agentos-ci" in out
    assert "public.vault.path" not in out.split("refs scan:")[1]  # counted ⇒ rewritten
    assert "NOTE bytea is not scanned (2 column(s) holding rows): public.parent.blob, " \
           "public.vault.blob" in out
    assert _import(root, dst, "--verify", *args) == 1
    assert "public.vault.dom: 1 row(s) still reference bucket agentos-ci" in \
        capsys.readouterr().out
    _exec(dst, "UPDATE vault SET dom = 'minio://agentos-prod/d', parts = NULL WHERE id = 1; "
               "UPDATE vault SET doc = NULL WHERE id = 2")
    assert _import(root, dst, "--verify", *args) == 0
    assert "0 column(s) with refs left" in capsys.readouterr().out


def test_the_scan_is_skipped_when_the_bucket_does_not_change(vault, tmp_path, capsys):
    src, dst = vault
    root = _bundle(src, tmp_path, "agentos-ci")
    assert _import(root, dst, "--apply", "--target-bucket", "agentos-ci",
                   "--allow-nonempty-target") == 0
    assert "refs scan: skipped (no --target-bucket, or it is the bundle's bucket" in \
        capsys.readouterr().out


# ── V2: the target is one additive migration ahead ───────────────────────────

def test_a_source_without_a_nullable_or_defaulted_target_column_imports(pair, tmp_path,  # noqa: F811
                                                                        capsys):
    src, dst = pair
    _exec(dst, "ALTER TABLE child ADD COLUMN surfaced_at TIMESTAMPTZ; "
               "ALTER TABLE parent ADD COLUMN flag INT NOT NULL DEFAULT 7")
    _exec(src, "DELETE FROM schema_migrations")  # the real source ledger is empty
    root = _bundle(src, tmp_path)
    assert _import(root, dst, "--plan") == 0
    assert _import(root, dst, "--apply", "--allow-nonempty-target") == 0
    out = capsys.readouterr().out
    assert "ADDITIVE public.child.surfaced_at — target only" in out
    assert "ADDITIVE public.parent.flag — target only" in out
    assert "NOTE ledger: source empty / target dev-abc123 — catalog comparison is the " \
           "gate" in out
    assert _rows(dst, "SELECT version FROM schema_migrations") == [("dev-abc123",)]  # its own
    for query in ROW_QUERIES:
        assert _rows(src, query) == _rows(dst, query)
    assert _rows(dst, "SELECT DISTINCT flag FROM parent") == [(7,)]
    assert _rows(dst, "SELECT DISTINCT surfaced_at FROM child") == [(None,)]
    assert _import(root, dst, "--verify") == 0


# ── the real schema ──────────────────────────────────────────────────────────

def test_every_statement_runs_on_the_migrated_schema(pg_store):
    """Tables, columns and types of every rule against the schema the migrations build:
    a rename there turns this red. The device tables exist and no carried table has a
    foreign key into them (T5 would refuse the import)."""
    with psycopg.connect(pg_store.dsn, autocommit=True) as conn:
        tables = cat.load_tables(conn)
        assert set(cat.RELAY_EXCLUDED) <= set(tables)
        assert {("public", t) for t in ("edge_policy_packs", "device_site_grants",
                                        "edge_test_replays")} <= set(tables)
        bundled = {cat.label(t.key) for t in cat.export_plan(tables).tables}
        db = {"tables": [{"table": name, "rows": 0} for name in sorted(bundled)]}
        opts = tf.Options((("mcp.ci.example", "mcp.prod.example"),), ("old.ci.example",))
        rules = tf.build(conn, db, opts)  # raises if a carried table had such a key
        assert rules[-1].steps == ()
        assert [fk for fk in cat.fk_into_excluded(conn) if cat.label(fk[0]) in bundled] == []
        for table, column in tf.SESSION_KEY_JSON:  # where T1 looks for a session key
            assert tables[tuple(table.split("."))].columns[column].type == "jsonb", table
        with conn.transaction(force_rollback=True):
            result = ph.apply(conn, rules, bundled)
            assert ph.leftovers(conn, rules, bundled) == []
    expected = {sid for sid, _, _ in ph._steps(rules, bundled)}
    assert set(result["steps"]) | set(result["counted"]) == expected  # nothing skipped
    assert {"T1.1", "T1.2", "T2.2", "T3.4", "T4.1", "T4.2", "T4.3"} <= expected


# ── T4 against the application's own arming code ─────────────────────────────

def test_a_held_workflow_is_not_armed_by_the_real_reconcile_until_published_again(
        store, temporal):  # noqa: F811
    """The real pack install publishes a workflow with a ticket + a schedule trigger and
    arms both; a second published workflow declares none. After the transform the worker's
    boot reconcile (the real function, a fresh Temporal double = the new environment) arms
    nothing; publishing through the app's one door arms it again."""
    from services.runtime.triggers import arming
    from services.runtime.workflow_versions import refresh_published_examples, set_published
    from services.runtime.workforce_seed import seed_worker_pack

    wf, plain = "wf_dwf_wire", "wf_relay_plain"
    assert seed_worker_pack(store, wire_pack())["published"] == [wf]
    assert len(temporal.schedules) == 2
    with store._conn() as conn:
        store._exec(conn, "INSERT INTO workflows (id, tenant_id, name, status, owner_sub, "
                          "worker_id, definition_json) SELECT %s, tenant_id, name, status, "
                          "owner_sub, worker_id, definition_json - 'triggers' FROM workflows "
                          "WHERE id = %s", (plain, wf))
    facts = "SELECT current_version_id, version, published_at FROM workflows WHERE id = %s"
    before = wire_rows(store, facts, (wf,))

    def transform() -> dict:
        with psycopg.connect(store.dsn, autocommit=True) as conn:
            tables = cat.load_tables(conn)
            bundled = {cat.label(t.key) for t in cat.export_plan(tables).tables}
            db = {"tables": [{"table": name, "rows": 0} for name in sorted(bundled)]}
            return ph.apply(conn, tf.build(conn, db, tf.Options()), bundled)

    first = transform()
    assert wf in first["listed"]["T4.3"] and plain not in first["listed"]["T4.3"]
    assert first["steps"]["T4.2"] >= 1
    status = "SELECT id, status FROM workflows WHERE id IN (%s, %s) ORDER BY 1"
    assert wire_rows(store, status, (wf, plain)) == [
        {"id": wf, "status": "tested"}, {"id": plain, "status": "published"}]
    assert wire_rows(store, facts, (wf,)) == before  # a held row keeps its version
    assert wire_rows(store, "SELECT status FROM trigger_cursor WHERE workflow_id = %s",
                     (wf,)) == [{"status": "disabled"}]
    assert wire_rows(store, "SELECT enabled, temporal_schedule_id FROM workflow_schedules "
                            "WHERE workflow_id = %s", (wf,)) == [
        {"enabled": False, "temporal_schedule_id": None}]

    prod = FakeTemporal()
    out = asyncio.run(arming.reconcile_all_triggers(prod, store))
    assert prod.schedules == {} and [o["armed"] for o in out if o["armed"]] == []
    assert wf in [o["workflow_id"] for o in out]  # it was looked at, and left alone

    again = transform()
    assert again["steps"]["T4.2"] == 0 and again["steps"]["T4.3"] == 0

    temporal.schedules.clear()  # nothing of the source environment's Temporal is left
    with store._conn() as conn:  # the owner publishes it again: the app's one door
        pub = set_published(conn.cursor(), wf, tenant_id=TENANT, source="test")
    refresh_published_examples(pub, store._conn)
    assert len(temporal.schedules) == 2
    assert wire_rows(store, "SELECT status FROM trigger_cursor WHERE workflow_id = %s",
                     (wf,)) == [{"status": "active"}]


def test_a_pack_install_would_publish_a_held_workflow_again(store, temporal):  # noqa: F811
    """Why runbook §12 makes AGENTOS_PACK_SYNC_MODE off / AGENTOS_SEED_DEMO_PACKS unset a
    hard precondition before the app scales up: the pack loader publishes a ``tested``
    workflow its pack wants ``published`` (``workforce_seed/loader.py``) — exactly the
    state T4 holds a workflow in — and arming then starts its triggers."""
    from services.runtime.workforce_seed import seed_worker_pack

    wf = "wf_dwf_wire"
    assert seed_worker_pack(store, wire_pack())["published"] == [wf]
    with psycopg.connect(store.dsn, autocommit=True) as conn:
        tables = cat.load_tables(conn)
        bundled = {cat.label(t.key) for t in cat.export_plan(tables).tables}
        db = {"tables": [{"table": name, "rows": 0} for name in sorted(bundled)]}
        held = ph.apply(conn, tf.build(conn, db, tf.Options()), bundled)["listed"]["T4.3"]
    assert wf in held
    status = "SELECT status FROM workflows WHERE id = %s"
    assert wire_rows(store, status, (wf,)) == [{"status": "tested"}]
    temporal.schedules.clear()
    assert seed_worker_pack(store, wire_pack())["published"] == [wf]  # the pack sync path
    assert wire_rows(store, status, (wf,)) == [{"status": "published"}]
