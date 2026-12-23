"""Migration: ``worker_members`` — who a digital worker is ASSIGNED TO (O-3 / O-4).

Spec ``docs/specs/v3-teach-byot.html`` O-3: a manager opens a worker's profile and
adds members (manager · user · approver) or hands the worker to a whole org unit;
everybody else can neither SEE nor RUN that worker's workflows. O-4: an L3+ step of
that worker goes to its **assigned approver**, not to whoever holds the approver
role.

One table carries both, because they are the same fact ("this person stands in this
relation to this worker") and splitting them would mean two rosters to keep in sync:

    worker_members(worker_id, member_kind user|org_unit|role, member_ref,
                   role owner|user|approver, granted_by, granted_at, revoked_at)

Why the shape is what it is
---------------------------
* ``member_kind`` + ``member_ref`` instead of two nullable FK columns: an assignment
  targets EITHER a person or an org unit, never both, and ``member_ref`` for a person
  is a Keycloak sub (no table to point at). A CHECK pins the vocabulary so a typo is
  a write error, not a row nobody matches.
* ``member_kind = 'role'`` (spec ``kb-chat-intent-access`` R-1): ``member_ref`` is an
  app role name (``hr.operator``) matched against the principal's roles — "everyone
  holding role X", without listing people. Added after the table shipped, so the
  named CHECK is relaxed in place by :data:`STATEMENTS` (idempotent DO block).
* ``member_ref`` for an org unit accepts ``org_units.id`` OR its ``slug``: the roster
  UI knows slugs, the ETL knows ids, and resolving both on READ
  (:mod:`services.runtime.workers.membership`) is cheaper than forcing one side to
  translate — getting it wrong would silently grant nobody.
* **Soft-delete** via ``revoked_at`` (rules §5.3: no hard delete). Revoking an
  assignment is an audit fact — "X could run this until 14:02" has to stay readable.
  Every authorisation read therefore filters ``revoked_at IS NULL``.
* The uniqueness guard is a PARTIAL unique index on the live rows only, so the same
  (worker, member, role) can be granted → revoked → granted again without colliding
  with its own history.

Idempotent: every statement is ``IF NOT EXISTS`` (verified by applying twice to a
blank database — the migrate-twice gate). ``worker_id`` carries an FK to
``workers(worker_id)``, so this step must run AFTER ``agentos_core`` (which owns
``workers`` + ``org_units``); the registry's ``_apply_all`` order places it there.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

TABLE = "worker_members"

#: Vocabulary, rendered into NAMED CHECK constraints (rules §5.3 + the
#: ``_core_ddl_*`` convention: every CHECK is named so a violation says which rule
#: was broken). Kept here as data so :mod:`services.runtime.workers.membership`
#: validates writes against the SAME tuples the DB enforces — one vocabulary.
MEMBER_KINDS: tuple[str, ...] = ("user", "org_unit", "role")
MEMBER_ROLES: tuple[str, ...] = ("owner", "user", "approver")


def _in_clause(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


STATEMENTS: tuple[str, ...] = (
    f"""
    CREATE TABLE IF NOT EXISTS {TABLE} (
        id          TEXT PRIMARY KEY,                       -- 'wm_' + hex
        worker_id   TEXT NOT NULL REFERENCES workers(worker_id),
        tenant_id   TEXT NOT NULL DEFAULT '',               -- stamped from the worker row
        member_kind TEXT NOT NULL
                    CONSTRAINT chk_worker_members_kind
                    CHECK (member_kind IN ({_in_clause(MEMBER_KINDS)})),
        member_ref  TEXT NOT NULL
                    CONSTRAINT chk_worker_members_ref_nonempty
                    CHECK (member_ref <> ''),
        role        TEXT NOT NULL DEFAULT 'user'
                    CONSTRAINT chk_worker_members_role
                    CHECK (role IN ({_in_clause(MEMBER_ROLES)})),
        granted_by  TEXT NOT NULL DEFAULT '',
        granted_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        revoked_at  TIMESTAMPTZ
    )
    """,
    # A table created before ``role`` joined MEMBER_KINDS still carries the old named
    # CHECK: re-create it only when its definition lacks a kind (idempotent, no lock
    # on the second pass).
    f"""
    DO $$
    BEGIN
        IF NOT EXISTS (
            SELECT 1 FROM pg_constraint
            WHERE conname = 'chk_worker_members_kind'
              AND conrelid = '{TABLE}'::regclass
              AND {" AND ".join(f"pg_get_constraintdef(oid) LIKE '%''{k}''%'" for k in MEMBER_KINDS)}
        ) THEN
            ALTER TABLE {TABLE} DROP CONSTRAINT IF EXISTS chk_worker_members_kind;
            ALTER TABLE {TABLE} ADD CONSTRAINT chk_worker_members_kind
                CHECK (member_kind IN ({_in_clause(MEMBER_KINDS)}));
        END IF;
    END $$
    """,
    # One LIVE row per (worker, member, role); history may repeat.
    f"CREATE UNIQUE INDEX IF NOT EXISTS uq_{TABLE}_live "
    f"ON {TABLE} (worker_id, member_kind, member_ref, role) "
    "WHERE revoked_at IS NULL",
    # "May this principal run this worker's workflows?" → by worker, live rows only.
    f"CREATE INDEX IF NOT EXISTS idx_{TABLE}_worker_live "
    f"ON {TABLE} (worker_id) WHERE revoked_at IS NULL",
    # "Which workers is this person/unit assigned to?" → the label-set + inbox reads.
    f"CREATE INDEX IF NOT EXISTS idx_{TABLE}_member_live "
    f"ON {TABLE} (member_kind, member_ref) WHERE revoked_at IS NULL",
    # "Who approves for this worker?" → the O-4 approval routing read.
    f"CREATE INDEX IF NOT EXISTS idx_{TABLE}_approver_live "
    f"ON {TABLE} (worker_id, role) WHERE revoked_at IS NULL",
    f"CREATE INDEX IF NOT EXISTS idx_{TABLE}_tenant ON {TABLE} (tenant_id)",
)


def statements() -> tuple[str, ...]:
    """The DDL, in dependency order (one list, one owner — mirrors ``mcp_hub``)."""
    return STATEMENTS


def apply_postgres(conn) -> None:
    """Apply ``worker_members`` to PostgreSQL. Idempotent."""
    sqls = statements()
    with conn.cursor() as cur:
        for sql in sqls:
            cur.execute(sql)
    conn.commit()
    logger.info("worker_members schema applied (%d statements)", len(sqls))


__all__ = [
    "MEMBER_KINDS", "MEMBER_ROLES", "STATEMENTS", "TABLE", "apply_postgres",
    "statements",
]
