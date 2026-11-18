"""prod-data-relay R-12..R-18 (issue #2276) — the transform phase of relay_import, pure.

No database: option parsing, the rules as data, the plan lines, the executor's skip /
resume rules on a recording fake connection, the relay-only exclusion set (the CI → dev
mirror plan is unchanged) and the additive-column matrix. The SQL itself runs on real
Postgres in ``test_relay_transform_pg.py``.
"""
from __future__ import annotations

import importlib
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import psycopg
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "data"))

from services.tests.test_relay_import import TxConn  # noqa: E402

cat = importlib.import_module("_mirror_catalog")
cp = importlib.import_module("_mirror_copy")
imp = importlib.import_module("relay_import")
rb = importlib.import_module("_relay_bundle")
tf = importlib.import_module("_relay_transform")
ph = importlib.import_module("_relay_phase")
mirror_config = importlib.import_module("mirror_config")

OPTS = tf.Options((("mcp.ci.example", "mcp.prod.example"),), ("old.ci.example",))
TABLES = ("public.session_worker_binding", "public.sessions", "public.skill_recordings",
          "public.workflow_session_bindings", "public.mcp_servers", "public.runs",
          "public.approvals", "public.human_tasks", "public.run_steps",
          "public.workflow_schedules", "public.trigger_cursor", "public.workflows",
          "public.workflow_versions", "public.workflow_drafts", "public.workflow_param_sets",
          "public.skill_versions", "public.workers")


def _db(tables=TABLES, excluded=None) -> dict:
    return {"tables": [{"table": name, "rows": 10 + i} for i, name in enumerate(tables)],
            "excluded": excluded or {}}


def _rules(monkeypatch, opts=OPTS, db=None, fks=()):
    monkeypatch.setattr(cat, "fk_into_excluded", lambda conn: list(fks))
    return tf.build(object(), db or _db(), opts)


# ── options ──────────────────────────────────────────────────────────────────

def _opts(*argv):
    return tf.options(imp._parse(["--plan", *argv]))


def test_options_are_validated_normalised_and_repeatable():
    opts = _opts("--map-host", "MCP.ci.example=mcp.prod.example", "--map-host",
                 "b.example=c.example", "--source-only-host", "Old.CI.example",
                 "--source-only-host", "old.ci.example", "--source-only-host", "b.example")
    assert opts.map_hosts == (("b.example", "c.example"), ("mcp.ci.example",
                                                           "mcp.prod.example"))
    assert opts.source_only_hosts == ("old.ci.example", "b.example")  # de-duplicated
    assert _opts() == tf.Options()
    assert opts.record() == {"map_hosts": [["b.example", "c.example"],
                                           ["mcp.ci.example", "mcp.prod.example"]],
                             "source_only_hosts": ["old.ci.example", "b.example"]}


@pytest.mark.parametrize(("argv", "error"), [
    (["--map-host", "a.example"], "expects SOURCE=TARGET"),
    (["--map-host", "a.example=b.example=c.example"], "expects SOURCE=TARGET"),
    (["--map-host", "https://a.example=b.example"], "is not a host name"),
    (["--map-host", "a.example=b.example:8443"], "is not a host name"),
    (["--map-host", "a.example=b_x.example"], "is not a host name"),
    (["--map-host", "=b.example"], "is not a host name"),
    (["--map-host", "a.example=a.example"], "maps a host to itself"),
    (["--map-host", "a.example=b.example", "--map-host", "a.example=c.example"],
     "twice with different targets"),
    (["--map-host", "a.example=b.example", "--map-host", "b.example=c.example"],
     "both a source and a target"),
    (["--source-only-host", "a.example/x"], "is not a host name"),
    (["--source-only-host", "a..example"], "is not a host name"),
    (["--map-host", "a.example=b.example", "--source-only-host", "b.example"],
     "is a --map-host target"),
])
def test_bad_options_are_refused_before_anything_connects(argv, error):
    with pytest.raises(mirror_config.ConfigError, match=error):
        _opts(*argv)


def test_run_validates_the_options_before_connecting(tmp_path, monkeypatch):
    from services.tests.test_relay_bundle import make_bundle
    from services.tests.test_relay_import import ZONES
    root = make_bundle(tmp_path)
    monkeypatch.setattr(cp, "Link", lambda *a, **k: pytest.fail("connected"))
    args = imp._parse(["--plan", "--db", "--bundle", str(root), "--map-host", "nope"])
    with pytest.raises(mirror_config.ConfigError, match="SOURCE=TARGET"):
        imp.run(args, rb.verify(root), ZONES, interactive=False)


# ── the rules as data ────────────────────────────────────────────────────────

def test_rules_and_their_statements(monkeypatch):
    rules = _rules(monkeypatch)
    assert [r.id for r in rules] == ["T1", "T2", "T3", "T4", "T5"]
    by_id = {sid: step for sid, step, _ in ph._steps(rules, set(TABLES))}
    # T1: ONE delete (no dependant is rewritten) + the count of what was kept
    assert [(s.action, s.table, s.repeat) for k, s in by_id.items() if k.startswith("T1.")] \
        == [("delete", "public.sessions", True), ("count", "public.sessions", False)]
    delete = ph.statement(by_id["T1.1"]).as_string(None)
    cutoff = "NULLIF(current_setting('relay.cutoff', true), '')::timestamptz"
    assert delete.startswith('DELETE FROM ONLY "public"."sessions" WHERE expires_at IS NOT '
                             f'NULL AND expires_at < {cutoff} AND NOT EXISTS (')
    for table, column in (("session_worker_binding", "session_key"),
                          ("skill_recordings", "session_ref"),
                          ("workflow_session_bindings", "session_key"),
                          ("sessions", "supersedes_session_key")):
        assert (f"NOT EXISTS (SELECT 1 FROM ONLY public.{table} d WHERE d.{column} = "
                "sessions.key)") in delete
    # …and no string of a definition / saved input / spec names it (any field name)
    for table, column in tf.SESSION_KEY_JSON:
        assert (f"SELECT v #>> '{{}}' FROM ONLY {table} d, jsonb_path_query(d.{column}"
                "::jsonb, 'strict $.** ? (@.type() == \"string\")') v") in delete
    assert set(by_id["T1.1"].needs) == {t for t, _ in (*tf.SESSION_KEY_COLUMNS,
                                                         *tf.SESSION_KEY_JSON)} - {
        "public.sessions"}
    assert ph.statement(by_id["T1.2"]).as_string(None) == (
        'SELECT count(*) FROM ONLY "public"."sessions" WHERE expires_at IS NOT NULL '
        f'AND expires_at < {cutoff}')
    assert not [s for s in by_id.values() if s.action != "count" and s.table in (
        "public.session_worker_binding", "public.skill_recordings",
        "public.workflow_session_bindings")]
    # T2: the host is matched whole and the new one goes in as a parameter
    host = by_id["T2.1"]
    assert "mcp.prod.example" not in ph.statement(host).as_string(None)
    assert host.set_params == (tf._URL_HEAD, "\\1mcp.prod.example", tf.ACTOR)
    assert host.params == ("mcp.ci.example",)  # the WHERE's own: re-counted by --verify
    assert (by_id["T2.2"].set_params, by_id["T2.2"].params) == ((tf.ACTOR,),
                                                                 (["old.ci.example"],))
    check, = rules[1].checks  # any ENABLED row still naming a source host, whole token
    assert ph.statement(check).as_string(None).endswith("WHERE enabled AND base_url ~* "
                                                        "ANY(%s)")
    assert check.params == ([tf.host_token("mcp.ci.example"),
                             tf.host_token("old.ci.example")],)
    assert "enabled = FALSE" in ph.statement(by_id["T2.2"]).as_string(None)
    # T3: waits and steps close BEFORE the run, every one with the app's own literals
    assert [by_id[f"T3.{n}"].table for n in (1, 2, 3, 4)] == [
        "public.approvals", "public.human_tasks", "public.run_steps", "public.runs"]
    assert ph.params(by_id["T3.1"]) == ["system:run_ended", tf.RUN_TERMINAL,
                                        "Run timed out — orphaned%"]  # reaped = still live
    assert ph.params(by_id["T3.3"]) == [tf.RUN_CANCEL_REASON, tf.RUN_TERMINAL]  # in flight
    assert json.loads(by_id["T3.2"].set_params[0]) == {"reason": "data_migration"}
    assert ph.params(by_id["T3.4"]) == [tf.RUN_CANCEL_REASON, tf.RUN_TERMINAL]
    # what stays pending afterwards is only COUNTED (its run had ended): nothing changes
    assert [(by_id[k].action, by_id[k].table, by_id[k].where) for k in ("T3.5", "T3.6")] == [
        ("count", "public.approvals", "status = 'pending'"),
        ("count", "public.human_tasks", "status = 'pending'")]
    # checks read the TARGET state the phase leaves: nothing open on a run it cancelled,
    # no active cursor on a workflow it held, no definition JSON it could not read
    t1, _, t3, t4, _ = rules
    assert [(c.table, c.params) for c in t3.checks] == [
        (t, (tf.RUN_CANCEL_REASON,)) for t in ("public.approvals", "public.human_tasks",
                                               "public.run_steps")]
    assert "updated_at = NULLIF(current_setting('relay.cutoff', true), '')::timestamptz" in \
        ph.statement(t4.checks[0]).as_string(None)
    assert [(c.table, c.where) for c in t1.checks] == [
        (t, f"jsonb_typeof({c}::jsonb) = 'string'") for t, c in tf.SESSION_KEY_JSON]
    assert tf.RUN_TERMINAL == ["succeeded", "partially_failed", "failed", "cancelled",
                               "degraded"]
    assert ph.statement(by_id["T4.1"]).as_string(None) == (
        'UPDATE ONLY "public"."workflow_schedules" SET enabled = FALSE, '
        'temporal_schedule_id = NULL WHERE enabled OR temporal_schedule_id IS NOT NULL')
    # T4: the cursors go first (their WHERE reads the still-published workflow), then the
    # workflow itself goes back to ``tested`` — status + updated_at only, ids returned
    cursor, hold = by_id["T4.2"], by_id["T4.3"]
    assert (cursor.table, hold.table, hold.returning) == (
        "public.trigger_cursor", "public.workflows", "id")
    assert "SET status = 'disabled', updated_at = now() WHERE status <> 'disabled'" in \
        ph.statement(cursor).as_string(None)
    held = ph.statement(hold).as_string(None)
    assert held.startswith('UPDATE ONLY "public"."workflows" SET status = \'tested\', '
                           "updated_at = now() WHERE status = 'published' AND ")
    assert held.endswith('RETURNING "id"')
    assert hold.params == cursor.params == ("triggers", "triggers", ["schedule", "ticket"])


def test_the_app_literals_the_rules_copy_are_still_the_apps():
    """T3 writes what the application writes: red when the app renames a literal."""
    from services.runtime.run_waits import RUN_ENDED_DECIDER
    from services.runtime.store import _RUN_TERMINAL_STATUSES
    assert list(_RUN_TERMINAL_STATUSES) == tf.RUN_TERMINAL
    assert RUN_ENDED_DECIDER == tf.RUN_ENDED_DECIDER
    from services.runtime.store import REAPED_ERROR_PREFIX
    assert REAPED_ERROR_PREFIX == tf.REAPED_ERROR_PREFIX
    # T4 mirrors ``definition_triggers``: red when the app adds a kind or moves the key
    from services.runtime.triggers import pack_triggers
    assert pack_triggers.DEFINITION_KEY == tf.TRIGGER_KEY
    assert list(pack_triggers.ARMABLE_KINDS) == tf.ARMABLE_KINDS


def test_no_host_option_leaves_mcp_servers_untouched(monkeypatch, capsys):
    rules = _rules(monkeypatch, opts=tf.Options())
    assert rules[1].steps == () and rules[1].checks == ()
    ph.print_plan(rules, _db(), tf.Options())
    assert "T2 MCP hub host of mcp_servers.base_url — no --map-host / --source-only-host " \
           "given — mcp_servers untouched" in capsys.readouterr().out


def test_t5_refuses_any_key_from_a_carried_table_into_an_excluded_one(monkeypatch):
    devices, kept = ("public", "edge_devices"), ("public", "keeper")
    db = _db((*TABLES, "public.keeper"))
    other = (("public", "not_bundled"), devices, ["device_id"], ["device_id"], False)
    t5 = _rules(monkeypatch, db=db, fks=[other])[-1]
    assert t5.id == "T5" and t5.steps == ()  # nothing is rewritten to make the data fit
    for fk in ((kept, devices, ["device_id"], ["device_id"], False),   # even a nullable one
               (kept, devices, ["a", "b"], ["x", "y"], True)):
        with pytest.raises(cp.MirrorError, match=r"public\.keeper \(.*\) → "
                           r"public\.edge_devices — nothing written"):
            _rules(monkeypatch, db=db, fks=[fk])


# ── plan + executor ──────────────────────────────────────────────────────────

def test_plan_prints_options_rules_bounds_and_skips(monkeypatch, capsys):
    db = _db(TABLES[:5], excluded={"public.edge_devices": "why",
                                   "public.schema_migrations": "ledger"})
    ph.print_plan(_rules(monkeypatch, db=db), db, OPTS)
    out = capsys.readouterr().out
    assert "transform: 5 rule(s), after the tables load, one transaction" in out
    assert "--map-host mcp.ci.example → mcp.prod.example" in out
    assert "--source-only-host old.ci.example" in out
    assert "T1.1 DELETE public.sessions — expired sessions nothing references (NULL " \
           "expires_at = no expiry, kept) (skipped: public.workflows, " \
           "public.workflow_versions, public.workflow_drafts" in out  # a JSON source missing
    assert "T1.2 COUNT public.sessions — expired sessions KEPT because a binding, " \
           "recording, successor or definition names them (reported, changes nothing)" in out
    assert "T2 CHECK public.mcp_servers — enabled rows still naming mcp.ci.example, " \
           "old.ci.example: must be 0, else the phase rolls back" in out
    assert "T2.1 UPDATE public.mcp_servers — base_url host mcp.ci.example → " \
           "mcp.prod.example (up to 14 row(s) in the bundle)" in out
    assert "T3.1 UPDATE public.approvals — pending approvals of a live run (in flight, or " \
           "failed by the reaper) (skipped: public.approvals, public.runs not in the bundle)" \
        in out
    assert "NOT CARRIED public.edge_devices — why" in out
    assert "NOT CARRIED public.schema_migrations" not in out  # not a relay exclusion
    assert "T5 device-bound tables are not carried (pair the devices again) — no carried " \
           "table references one" in out


def test_no_step_to_run_opens_no_transaction(monkeypatch):
    rules = _rules(monkeypatch, db=_db(("public.parent",)))
    assert ph.apply(object(), rules, {"public.parent"}) == {
        "steps": {}, "counted": {}, "listed": {}, "deleted": {}}


T1_2 = "SELECT count(*) FROM ONLY \"public\".\"sessions\" WHERE expires_at IS NOT NULL AND " \
    "expires_at < NULLIF(current_setting('relay.cutoff', true), '')::timestamptz"


class Conn(TxConn):
    """``changed`` rows the first time a statement runs, 0 after (a ``repeat`` step ends);
    a count: ``counts[text]`` (default 0 — nothing left), T1.2 sees 7."""

    def __init__(self, changed, counts=None):
        super().__init__(changed)
        self.counts = {T1_2: 7, **(counts or {})}

    def execute(self, query, params=None):
        text = query if isinstance(query, str) else query.as_string(None)
        rows = 0 if text in self.log else self.changed
        self.log.append(text)
        one = ("2026-11-18 21:00:00+07",) if "set_config" in text else \
            ("4242",) if "pg_current_xact_id" in text else (self.counts.get(text, 0),)
        return SimpleNamespace(rowcount=rows, fetchone=lambda: one,
                               fetchall=lambda: [("wf_b",), ("wf_a",)])


def test_one_transaction_triggers_off_counts_recorded(monkeypatch, tmp_path, capsys):
    db = _db()
    rules, conn, path = _rules(monkeypatch, db=db), Conn(2), tmp_path / "p.json"
    path.write_text(json.dumps({"tables": {"public.runs": {"done": True}}}))
    ph.run_phase(conn, rules, db, OPTS, path, skip_done=True)
    assert conn.log[:5] == ["BEGIN", "SET LOCAL session_replication_role = replica",
                            "SET LOCAL statement_timeout = 0", "SET LOCAL work_mem = '256MB'",
                            ph._SET_CUTOFF]
    assert conn.log[-1] == "COMMIT" and conn.log.count("BEGIN") == 1
    progress = json.loads(path.read_text())
    assert progress["tables"] == {"public.runs": {"done": True}}  # kept
    done = progress["transform"]
    assert done["done"] is True and done["options"] == OPTS.record()
    assert (done["cutoff"], done["xid"]) == ("2026-11-18 21:00:00+07", "4242")
    assert done["steps"] == {"T1.1": 2, "T2.1": 2, "T2.2": 2,
                             **{f"T3.{n}": 2 for n in range(1, 5)},
                             **{f"T4.{n}": 2 for n in range(1, 4)}}
    assert done["listed"] == {"T4.3": ["wf_a", "wf_b"]}
    assert done["counted"] == {"T1.2": 7, "T3.5": 0, "T3.6": 0}
    assert done["deleted"] == {"public.sessions": 2}
    # the repeat step ran until it changed nothing: twice
    assert sum("DELETE FROM ONLY" in q for q in conn.log) == 2
    assert ph.deleted_rows(done) == done["deleted"]
    # before COMMIT: every changing step's WHERE + the T2 check counted again (all 0)
    recounts = len(done["steps"]) + sum(len(r.checks) for r in rules)
    tail = conn.log[conn.log.index("SELECT pg_current_xact_id()::text") - recounts:]
    assert recounts == 10 + 7 + 1 + 3 + 1  # steps + checks of T1 T2 T3 T4
    assert sum(q.startswith("SELECT count(*)") for q in tail) == recounts
    assert tail[-1] == "COMMIT"
    out = capsys.readouterr().out
    assert "T4.1 UPDATE public.workflow_schedules — schedules: enabled = FALSE, Temporal " \
           "id cleared (cron and mode kept): 2 row(s)" in out
    assert "T1.2 COUNT public.sessions — expired sessions KEPT because a binding, " \
           "recording, successor or definition names them: 7 row(s)" in out
    assert "T3.5 COUNT public.approvals — pending approvals LEFT (their run had genuinely " \
           "ended) — not changed, review: 0 row(s)" in out
    assert "T4.3 UPDATE public.workflows — published workflows declaring a " \
           "schedule/ticket trigger → tested (their owners publish them again): 2 row(s)" \
           in out
    assert "      T4.3 public.workflows id = wf_a\n      T4.3 public.workflows id = wf_b" in out
    assert "transform: 20 row(s) changed in 10 step(s)" in out


def test_resume_does_not_run_a_finished_phase_again(monkeypatch, tmp_path, capsys):
    db = _db()
    rules, path = _rules(monkeypatch, db=db), tmp_path / "p.json"
    ph.run_phase(Conn(1), rules, db, OPTS, path, skip_done=False)
    before = path.read_text()
    conn = Conn(1)
    ph.run_phase(conn, rules, db, OPTS, path, skip_done=True)
    assert conn.log == [] and path.read_text() == before
    assert "transform: done earlier, skipped" in capsys.readouterr().out
    with pytest.raises(mirror_config.ConfigError, match="ran earlier with other --map-host"):
        ph.run_phase(conn, rules, db, tf.Options(), path, skip_done=True)
    assert conn.log == []
    ph.run_phase(conn, rules, db, OPTS, path, skip_done=False)  # a full re-apply runs it
    assert conn.log.count("COMMIT") == 1


def test_a_row_left_behind_rolls_the_phase_back(monkeypatch, tmp_path):
    """The phase proves itself from the target before it commits: a step WHERE (or a
    rule check) still matching a row ⇒ rollback, nothing recorded as done."""
    db, path = _db(), tmp_path / "p.json"
    rules = _rules(monkeypatch, db=db)
    runs = ph.statement(tf.Step("public.runs", "count", "status <> ALL(%s)", "")).as_string(None)
    check = ph.statement(rules[1].checks[0]).as_string(None)
    for text, needle in ((runs, "T3.4 public.runs: 3 row(s) still match — runs in a "
                                "non-terminal status"),
                         (check, "T2 check public.mcp_servers: 3 row(s) — enabled rows "
                                 "still naming mcp.ci.example, old.ci.example")):
        conn = Conn(1, {text: 3})
        with pytest.raises(cp.MirrorError, match=re.escape(needle)):
            ph.run_phase(conn, rules, db, OPTS, path, skip_done=False)
        assert conn.log[-1] == "ROLLBACK" and not path.exists()


class Commit(Conn):
    """The phase commits, then the connection is lost before the record is promoted;
    ``pg_xact_status`` answers ``status`` for the recorded transaction."""

    def __init__(self, changed, status):
        super().__init__(changed)
        self.status = status

    def execute(self, query, params=None):
        if "pg_xact_status" in str(query):
            self.log.append(("xact", params))
            return SimpleNamespace(fetchone=lambda: (self.status,))
        return super().execute(query, params)


@pytest.mark.parametrize(("status", "runs_again"), [("committed", False), ("aborted", True)])
def test_a_commit_whose_record_was_not_promoted_is_settled_by_the_target(
        monkeypatch, tmp_path, capsys, status, runs_again):
    db, path = _db(), tmp_path / "p.json"
    rules = _rules(monkeypatch, db=db)
    saves = []

    def lost_after_commit(p, progress):
        saves.append(json.loads(json.dumps(progress)))
        if progress["transform"]["done"]:
            raise psycopg.OperationalError("connection lost")  # after COMMIT
        real_save(p, progress)
    real_save = ph.save_progress
    monkeypatch.setattr(ph, "save_progress", lost_after_commit)
    with pytest.raises(psycopg.OperationalError):
        ph.run_phase(Conn(2), rules, db, OPTS, path, skip_done=False)
    pending = json.loads(path.read_text())["transform"]
    assert pending["done"] is False and pending["xid"] == "4242"
    assert pending["deleted"] == {"public.sessions": 2}
    monkeypatch.setattr(ph, "save_progress", real_save)
    conn = Commit(5, status)  # the retry: 5 rows would change if it ran again
    ph.run_phase(conn, rules, db, OPTS, path, skip_done=False)
    assert conn.log[0] == ("xact", ["4242"])
    done = json.loads(path.read_text())["transform"]
    assert done["done"] is True and ("COMMIT" in conn.log) is runs_again
    assert done["deleted"] == {"public.sessions": 5 if runs_again else 2}
    out = capsys.readouterr().out
    assert ("committed earlier (transaction 4242), recorded now" in out) is not runs_again


@pytest.mark.parametrize(("status", "error"), [("in progress", "still in progress"),
                                                (None, "unknown to the target")])
def test_an_unsettled_transaction_is_a_loud_stop(status, error):
    record = {"transform": {"done": False, "xid": "9", "options": OPTS.record()}}
    with pytest.raises(cp.MirrorError, match=error):
        ph.resolve(Commit(0, status), record)


def test_a_failing_step_rolls_the_phase_back_and_records_nothing(monkeypatch, tmp_path):
    class Failing(Conn):
        def execute(self, query, params=None):
            if "workflow_schedules" in (query if isinstance(query, str)
                                        else query.as_string(None)):
                raise cp.MirrorError("boom")
            return super().execute(query, params)
    db, path = _db(), tmp_path / "p.json"
    conn = Failing(1)
    with pytest.raises(cp.MirrorError):
        ph.run_phase(conn, _rules(monkeypatch, db=db), db, OPTS, path, skip_done=False)
    assert conn.log[-1] == "ROLLBACK" and not path.exists()


# ── T5: relay-only exclusions (the CI → dev mirror is unchanged) ─────────────

def _tables(*names):
    out = {}
    for name in names:
        table = cat.Table("public", name)
        table.columns["id"] = cat.Column("id", "text", True, False, False, False)
        out[table.key] = table
    return out


def test_the_relay_excludes_the_device_tables_and_the_mirror_does_not():
    assert sorted(t for _, t in cat.RELAY_EXCLUDED) == [
        "device_session_probes", "edge_device_denylist", "edge_devices", "edge_jobs",
        "edge_pairings", "edge_standing_approvals", "edge_test_replays",
        "edge_write_confirmations"]
    kept = ("edge_policy_packs", "device_site_grants", "runs")
    tables = _tables(*(t for _, t in cat.RELAY_EXCLUDED), *kept, "schema_migrations")
    relay = cat.export_plan(tables)
    assert sorted(cat.label(t.key) for t in relay.tables) == sorted(
        f"public.{t}" for t in kept)
    assert set(relay.excluded) == {*cat.RELAY_EXCLUDED, ("public", "schema_migrations")}
    assert relay.excluded[("public", "edge_devices")].startswith("linked machines")
    # the mirror's own pairing: only its EXCLUDED, exactly as before
    assert list(cat.EXCLUDED) == [("public", "schema_migrations")]
    mirror = cat.build_plan(tables, tables)
    assert set(mirror.excluded) == {("public", "schema_migrations")}
    assert {t.key for t in mirror.tables} == set(tables) - {("public", "schema_migrations")}
    assert cat.exclusion_reason(("public", "edge_jobs")) == ""
    assert cat.exclusion_reason(("public", "edge_jobs"), cat.RELAY_EXCLUDED)


def test_the_mirror_tool_plans_without_the_relay_exclusions():
    source = (ROOT / "scripts" / "data" / "ci_to_eks_mirror.py").read_text()
    assert "RELAY_EXCLUDED" not in source and "export_plan" not in source
    assert "cat.build_plan(" in source or "build_plan(" in source


def test_a_target_holding_the_excluded_tables_equals_a_bundle_without_them():
    target = _tables("runs", "edge_devices", "edge_jobs")
    bundle = {"public.runs": [["id", "text"]]}
    assert cat.schema_mismatches(bundle, target, full=True) == []
    target.update(_tables("surprise"))
    assert cat.schema_mismatches(bundle, target, full=True) == [
        "public.surprise: table exists on the target only"]


def test_the_importer_bundle_carries_the_transform_module():
    assert "_relay_transform.py" in rb.IMPORTER_FILES


# ── V2: additive target columns ──────────────────────────────────────────────

def _target(**extra):
    table = cat.Table("public", "approvals")
    table.columns["id"] = cat.Column("id", "text", True, False, False, False)
    table.columns["status"] = cat.Column("status", "text", True, False, False, False)
    table.columns.update(extra)
    return {table.key: table}


BUNDLE = {"public.approvals": [["id", "text"], ["status", "text"]]}


@pytest.mark.parametrize(("column", "additive"), [
    (cat.Column("surfaced_at", "timestamp with time zone", False, False, False, False), True),
    (cat.Column("n", "integer", True, True, False, False), True),     # NOT NULL + default
    (cat.Column("n", "integer", False, True, False, False), True),    # nullable + default
    (cat.Column("n", "integer", True, False, False, False), False),   # NOT NULL, no default
])
def test_a_target_only_column_is_tolerated_only_when_nullable_or_defaulted(column, additive):
    target = _target(**{column.name: column})
    listed = cat.additive_columns(BUNDLE, target)
    problems = cat.schema_mismatches(BUNDLE, target, full=True)
    assert listed == ([f"public.approvals.{column.name}"] if additive else [])
    assert problems == ([] if additive else [
        f"public.approvals: column {column.name} ({column.type}) exists on the target only"])


def test_every_other_difference_still_fails():
    generated = cat.Column("g", "text", False, False, True, False)
    assert cat.additive_columns(BUNDLE, _target(g=generated)) == []  # never copied anyway
    more = {"public.approvals": [*BUNDLE["public.approvals"], ["gone", "text"]]}
    assert cat.schema_mismatches(more, _target(), full=True) == [
        "public.approvals: column gone (text) missing on the target"]
    retyped = _target(status=cat.Column("status", "integer", True, False, False, False))
    assert cat.schema_mismatches(BUNDLE, retyped, full=True) == [
        "public.approvals: column status type differs — bundle text, target integer"]
    assert cat.schema_mismatches(BUNDLE, {}, full=True) == [
        "public.approvals: table missing on the target"]


def test_plan_and_apply_print_one_line_per_additive_column(tmp_path, monkeypatch, capsys):
    from services.tests.test_relay_bundle import make_bundle
    from services.tests.test_relay_import import TARGET_TABLES, _run, _table
    tables = {k: _table(cat.label(k), [[c.name, c.type] for c in t.columns.values()])
              for k, t in TARGET_TABLES.items()}
    tables[("public", "child")].columns["surfaced_at"] = cat.Column(
        "surfaced_at", "timestamp with time zone", False, False, False, False)
    loads = []
    monkeypatch.setattr(cat, "load_tables", lambda conn: tables)
    monkeypatch.setattr(cp, "load_table",
                        lambda conn, key, cols, *a: loads.append((key, cols)) or a[-1])
    request_db(monkeypatch)
    root = make_bundle(tmp_path)
    tables[("public", "parent")].columns["flag"] = cat.Column(
        "flag", "integer", True, True, False, False, "7")
    for mode in ("--plan", "--apply"):
        assert _run(root, mode=mode) == 0
        out = capsys.readouterr().out
        assert "ADDITIVE public.child.surfaced_at — target only; the target fills NULL" in out
        assert "ADDITIVE public.parent.flag — target only; the target fills DEFAULT 7" in out
    # the COPY names the SOURCE columns, in source order — the target fills the rest
    assert loads == [(("public", "parent"), ["id", "name"]),
                     (("public", "child"), ["id", "parent_id"])]


def test_a_resume_that_would_load_a_table_after_the_transform_is_refused(tmp_path):
    path, db = tmp_path / "p.json", _db(("public.runs", "public.sessions"))
    path.write_text(json.dumps({"tables": {"public.runs": {"done": True}},
                                "transform": {"done": True, "options": OPTS.record()}}))
    with pytest.raises(mirror_config.ConfigError, match=r"1 table\(s\) \(public.sessions\) "
                       "would be loaded after the transform phase ran"):
        ph.check_resume(path, OPTS, db["tables"])
    ph.check_resume(path, OPTS, db["tables"][:1])  # everything done: a resume is fine


def test_a_resume_with_other_host_options_is_refused_before_any_table_loads(
        tmp_path, monkeypatch):
    from services.tests.test_relay_bundle import make_bundle
    from services.tests.test_relay_import import _run
    loads = []
    monkeypatch.setattr(cp, "load_table", lambda *a: loads.append(a) or a[-1])
    request_db(monkeypatch)
    root = make_bundle(tmp_path)
    progress = root.with_name(root.name + ".progress.json")
    progress.write_text(json.dumps({"tables": {}, "transform": {
        "done": True, "options": OPTS.record()}}))
    with pytest.raises(mirror_config.ConfigError, match="ran earlier with other --map-host"):
        _run(root, "--skip-done", "--allow-nonempty-target")  # no host options this time
    assert loads == []


def request_db(monkeypatch) -> None:
    """The fake prod DB of ``test_relay_import.db`` minus what the test above replaces."""
    guard = importlib.import_module("_mirror_guard")
    rr = importlib.import_module("_relay_refs")
    monkeypatch.setattr(cat, "ledger_version", lambda conn: "dev-abc123")
    monkeypatch.setattr(cat, "server_major", lambda conn: 17)
    monkeypatch.setattr(cat, "inbound_fk_tables", lambda conn: set())
    monkeypatch.setattr(cat, "load_sequences", lambda conn: {})
    monkeypatch.setattr(cp, "analyze", lambda conn, keys: None)
    monkeypatch.setattr(cp, "apply_sequences", lambda conn, positions, seqs: [])
    monkeypatch.setattr(cat, "fk_into_excluded", lambda conn: [])
    monkeypatch.setattr(rr, "scan_refs", lambda conn, db, rewrite: [])
    monkeypatch.setattr(guard, "db_user_data", lambda conn: {})

    class FakeLink:
        def __init__(self, dsn, *, target):
            self.conn, self.secrets = object(), cp.Secrets(dsn)

        def close(self):
            pass

        def reopen(self):
            pass
    monkeypatch.setattr(cp, "Link", FakeLink)
