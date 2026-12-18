"""``awaiting_login`` — the schema half of "a shift waits for ITS OWN person to log in".

Spec: ``docs/specs/v3-teach-byot.html`` O-5 — *"thiếu phiên/token ⇒ trạng thái
``awaiting_login`` (degrade-to-resolvable), thông báo Portal + Cowork, tiếp tục bằng
signal"*. Two schema changes are needed for that sentence to be true, and both are
here so one file owns the invariant.

1. ``runs.status`` gains ``awaiting_login``
------------------------------------------
Before this, a step that could not read the runner's own login session had only
TERMINAL outcomes available: ``failed`` ends the shift (the person must restart the
whole run) and ``degraded`` is ALSO terminal in the data layer —
``Store.set_run_status`` lists it in the no-clobber set
(``status NOT IN ('succeeded','failed','cancelled','degraded')``), so writing it
would WEDGE the row: no later ``running``/``succeeded`` write could ever land.

``awaiting_login`` is deliberately a NON-terminal status, so the parked run keeps
exactly the transitions it needs (``awaiting_login → running → succeeded``) while
being visibly distinct from a healthy ``running`` run on the run page, in the work
inbox and in Cowork. Writing it is also what makes the state *resolvable*: the run
is not finished, it is waiting for one named action.

The value is added to ``_status_vocab`` (the ONE vocabulary, B-P0-2) so a FRESH
database renders it inline from ``agentos_core``; the DROP/ADD below converges a
database created BEFORE the change. ``test_fresh_schema_checks_match_the_vocabulary``
compares ``pg_get_constraintdef`` against that vocabulary, so the two halves cannot
drift: forget either one and it goes red.

Idempotent + fail-loud by construction: ``DROP CONSTRAINT IF EXISTS`` then ``ADD``
the clause RENDERED FROM THE VOCABULARY (never a hand-copied value list, which is
exactly how v2's ``chk_agents_status`` drifted from the code that wrote
``archived``). Re-running is a no-op; the re-``ADD`` revalidates every existing row,
and because the vocabulary only GREW, it cannot fail on existing data.

2. ``human_tasks`` learns which shift is parked, and whose login unblocks it
---------------------------------------------------------------------------
``human_tasks`` is the EXISTING human-in-the-loop inbox (OTP / captcha / manual
entry — ``human_inbox.create_task``, surfaced by ``GET /tasks/pending``), so a
"please log in" request reuses it rather than minting a second inbox. It was however
missing the four facts a login wait needs, and every one of them has to be its OWN
column — stuffing them into ``skill_id``/``input_fields`` is precisely the
silent-wrong this table's history warns about (see ``migrations/human_tasks``: a
workflow id written into ``skill_id`` that no FK would complain about):

* ``run_id``        — WHICH shift is parked. The after-login hook signals that run's
                      durable workflow; without it the task is an orphan notice that
                      can never resume anything.
* ``step_id``       — WHERE to resume. ``step_seq`` already exists but means the
                      sequence number INSIDE a recording, not the workflow step id.
* ``assignee``      — WHO can clear it. Every other task type is "whoever holds
                      ``tasks.manage`` in the tenant"; a login can only be done by
                      ONE person (the run's ``on_behalf_of``), and that is the whole
                      point of BYOT: nobody else's login will do.
* ``source_system`` — WHICH portal to log in to. Also the lookup key: after a
                      capture we ask "which runs were waiting for THIS person on
                      THIS portal?".

* ``wait_cause``    — WHICH sign-in clears a session wait (#3070). NULL = any live bearer
                      of the assignee (every row written before the column existed);
                      ``broker_token`` = the gateway could not use the company sign-in
                      behind the person's SSO session, so only a NEW company sign-in
                      resumes it. Not folded into ``source_system``: that column is the
                      slot key both the park and the resume side match on.

All five are ``ADD COLUMN IF NOT EXISTS`` (replayable, nothing renamed, no NOT NULL
on an existing table). The partial index serves the one hot query the hook runs.
"""
from __future__ import annotations

from ._status_vocab import check_clause, constraint_name

#: The parked-but-resolvable run status this migration makes writable.
AWAITING_LOGIN_STATUS = "awaiting_login"

#: ``human_tasks.task_type`` for a login request. ``task_type`` carries no CHECK
#: (only ``status`` does), so this is a new vocabulary value, not a schema change.
LOGIN_TASK_TYPE = "login_required"

POSTGRES_RUN_AWAITING_LOGIN = [
    # ── 1. runs.status ⊕ awaiting_login ─────────────────────────────────────
    # Rendered from _status_vocab, so this text is the vocabulary BY CONSTRUCTION.
    f"ALTER TABLE runs DROP CONSTRAINT IF EXISTS {constraint_name('runs', 'status')}",
    f"ALTER TABLE runs ADD {check_clause('runs', 'status')}",
    # ── 2. human_tasks: which shift, which step, whose login, which portal ──
    "ALTER TABLE human_tasks ADD COLUMN IF NOT EXISTS run_id TEXT",
    "ALTER TABLE human_tasks ADD COLUMN IF NOT EXISTS step_id TEXT",
    "ALTER TABLE human_tasks ADD COLUMN IF NOT EXISTS assignee TEXT",
    "ALTER TABLE human_tasks ADD COLUMN IF NOT EXISTS source_system TEXT",
    "ALTER TABLE human_tasks ADD COLUMN IF NOT EXISTS wait_cause TEXT",
    # The after-login hook's only query: "pending login tasks for this person on
    # this portal, in this tenant". Partial so the index stays tiny (a parked run is
    # rare) and so it never competes with the existing tenant/status index.
    "CREATE INDEX IF NOT EXISTS idx_human_tasks_login_wait "
    "ON human_tasks(tenant_id, assignee, source_system) "
    "WHERE status = 'pending' AND assignee IS NOT NULL",
    # "Is this run parked?" — the run page + the idempotent re-park check.
    "CREATE INDEX IF NOT EXISTS idx_human_tasks_run "
    "ON human_tasks(run_id) WHERE run_id IS NOT NULL",
]


def apply_postgres(conn) -> None:
    """Apply the ``awaiting_login`` schema to PostgreSQL. Idempotent."""
    with conn.cursor() as cur:
        for ddl in POSTGRES_RUN_AWAITING_LOGIN:
            cur.execute(ddl)
    conn.commit()


__all__ = [
    "AWAITING_LOGIN_STATUS",
    "LOGIN_TASK_TYPE",
    "POSTGRES_RUN_AWAITING_LOGIN",
    "apply_postgres",
]
