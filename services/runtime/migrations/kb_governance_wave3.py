"""Migration: ONE idempotent schema change set for ``docs/specs/kb-harness-wave-3.html``.

**ONE file, ONE owner per stage** — the governance half of wave 3 lands here so no
slice adds a second migration (spec §Tasks): **T-7 (stage 1)** the role-identity
CHECK · **T-11 (stage 2)** R-13 ``kb_approval_stage.category_id`` / ``sod_mode`` +
the widened unique keys · **T-16 (stage 4)** R-14 ``kb_category.owner_contact`` /
``owner_department_slug``. Each extension appends to :data:`_EXPECTED_CONSTRAINTS` /
the DDL list so :func:`schema_complete` cannot drift from what was applied.

T-16 / **R-14** — "the owner contact is an attribute of the CATEGORY, never of
whichever document happens to have the lowest id". The reader is
``ai/kb_contact.resolve_contact``, whose second basis is
``kb_document.category_id`` → ``kb_category.owner_contact``; a tenant's own row for a
``slug`` outranks the shared seed row, which is how one chain's HR contact differs
from another's without a new table (OQ-15 ADOPT, no ``kb_owner_unit``). Both columns
are NULLABLE and that null is MEANINGFUL: "this category has not been given an owner
yet" is exactly what makes the resolver fall to the tenant's general contact and SAY
so, instead of borrowing a department's address. **No backfill** — filing the 118
``fptshop`` documents under a category and giving each category an owner is BU data
work (OQ-13), tracked by ``agentos_kb_contact_basis_total{basis}``.

T-11 / **R-13** — "the approval chain is scoped by business category, and is DATA".
``category_id IS NULL`` is the chain that applies to every category: the FLOOR R-13
keeps, so a category nobody configured still has a chain. **v3 port (spec
``kb-v2-port`` T-2 / R-26, final shape created directly):** ``kb_approval_stage`` is
CREATED by ``kb_quality_wave2`` with ``category_id`` + ``sod_mode`` and with the
per-chain unique keys already in their final form, so v2's in-place widening of
``uq_kb_approval_stage_key``/``_ord`` (and its duplicate-key pre-check) is gone. This
module owns the two CHECKs on those columns and the category owner columns.

T-7 / **R-12** — "ONE source of truth for who may decide at a step". The rule has two
halves and this file owns the **producer-side** one:

* A stage's decider is its ``kb_approval_stage.role``, and that value must be a role
  IDENTITY (``auth.VALID_ROLES`` shape). The table's existing CHECK only refuses a
  BLANK role, so a display label pasted into the column (``'Trưởng phòng HR'``) or a
  typo (``'hr.oprator'``) stores fine and creates a step **nobody can ever decide**:
  the RBAC matrix validates its writes against ``VALID_ROLES``, so such a value can
  never be granted ``kb.faq.edit`` and no admin edit can repair it.
  :data:`ROLE_ID_PATTERN` makes that a write-time refusal.
* The **detector** half is ``knowledge.approval_consistency`` (D-A2), which is
  level-triggered: it reads STATE, so a disagreement created by an RBAC edit (a path
  this CHECK cannot see) is still reported. Both are needed, exactly as
  ``faq_lifecycle``'s per-write hooks and ``faq_unservable``'s sweep are.

**No RBAC row is written here.** ``hr.operator`` / ``hr.lead`` / ``hr.approver``
already carry ``kb.faq.edit`` from the SOURCE (``permissions._KB_HR_GROUP``), and
``kb_quality_wave2._converge_kb_permissions`` already lifts never-edited seed rows to
it — so OQ-1(b)'s "grant the HR roles the default" needs no new seed (verified on CI:
``rbac_permissions['kb.faq.edit'].updated_by = 'seed'`` and the row already lists all
three). Writing that row from here would also FIGHT wave 2: it owns the row and its
``schema_complete`` re-converges anything that differs, so two migrations would
flip-flop it on every boot. ``_stale_kb_permissions`` is deliberately untouched —
"admin edit WINS" has a test pinning it (``test_kb_quality_wave2_schema.py``), and
overriding it would erase a deliberate revocation.

Shape follows ``kb_quality_wave2``: :func:`schema_complete` is a LOCK-FREE catalog
probe and :func:`apply_postgres` returns at once when it holds — ``migrations.apply``
runs on EVERY ``Store()`` construction, and a re-issued ``ALTER TABLE`` takes
AccessExclusiveLock even when it changes nothing. Idempotent throughout: safe on every
boot.
"""
from __future__ import annotations

import logging
from typing import Any

from .knowledge_policy_kb import _check

logger = logging.getLogger(__name__)

#: ``kb_approval_stage.role`` must look like a role identity: ``<domain>.<name>``,
#: ASCII lowercase (``auth.VALID_ROLES`` shape — verified against all 26 of them).
#: Deliberately a SHAPE check, not an enumeration: role identities live in CODE
#: (``auth.VALID_ROLES``) and a DB copy would drift the day a role is added. What this
#: refuses is the class that cannot be repaired by any later edit — a label or a typo
#: where a role id belongs.
ROLE_ID_PATTERN = "^[a-z][a-z0-9_]*\\.[a-z][a-z0-9_]*$"

#: ``kb_approval_stage.sod_mode`` vocabulary (T-11 / R-13). ``off`` = today's
#: behaviour, the DEFAULT by decision (OQ-16): switching it on is a DATA edit a
#: tenant makes when it has enough people, never a deploy. ``no_prev_actor`` =
#: whoever moved the FAQ through the PREVIOUS step may not also give this step's
#: verdict. The vocabulary is owned here (the CHECK) and asserted by
#: ``knowledge.approval_chain``, so a rename fails the boot instead of silently
#: matching nothing.
SOD_OFF = "off"
SOD_NO_PREV_ACTOR = "no_prev_actor"
SOD_MODES: tuple[str, ...] = (SOD_OFF, SOD_NO_PREV_ACTOR)

#: ``(table, column-definition)`` — T-11 / R-13. ONE list feeds both the
#: ``ALTER TABLE`` statements and the :func:`schema_complete` probe, so the probe
#: cannot drift from what was applied (``kb_quality_wave2``'s shape).
#:
#: ``category_id`` is NULLABLE and that null is MEANINGFUL: it is the chain that
#: applies to every category — the floor R-13 keeps so a category nobody configured
#: still has a chain instead of self-publishing.
#:
#: v3: ``kb_approval_stage.category_id`` / ``sod_mode`` are declared in the table's
#: CREATE (``kb_quality_wave2``, default ``'off'`` = :data:`SOD_OFF`); only the
#: category owner columns are added here.
_NEW_COLUMNS: tuple[tuple[str, str], ...] = (
    # ── T-16 / R-14: the owner contact is an attribute of the CATEGORY ──────────
    #
    # Why ``kb_category`` and not a new ``kb_owner_unit`` table (OQ-15, ADOPT): the
    # category catalogue already has the tenant-override shape this needs — a shared
    # seed row plus a tenant's own row for the same ``slug`` — so "HR's contact at
    # FPTShop differs from HR's contact at Long Châu" costs zero new schema.
    # ``owner_department_slug`` is a SOFT reference to ``departments.slug`` with **no
    # FK**: ``departments`` has no ``tenant_id``, so a hard reference would let one
    # tenant's row pin a global row and block its deletion. (v2 ``departments`` is
    # ``org_units`` in v3 — naming-map; ``org_units.slug`` is unique per tenant.)
    ("kb_category", "owner_contact TEXT"),
    ("kb_category", "owner_department_slug TEXT"),
)
_EXPECTED_COLUMNS = tuple((t, c.split()[0]) for t, c in _NEW_COLUMNS)

#: Named CHECKs this wave installs (T-11's two, then T-16's two).
_EXPECTED_CONSTRAINTS: tuple[str, ...] = ("kb_approval_stage_role_id_chk",
                                          "kb_approval_stage_sod_mode_chk",
                                          "kb_category_owner_contact_chk",
                                          "kb_category_owner_department_chk")

#: Tables this migration alters. Absent ⇒ the KB layer was never created on this
#: database (no pgvector) ⇒ the whole change set self-skips, as in wave 2.
#: ``kb_category`` is here because ``category_id`` REFERENCES it.
_TABLES: tuple[str, ...] = ("kb_approval_stage", "kb_category")


def _cursor(conn: Any):
    """A ``dict_row`` cursor whatever the connection's factory is — ``migrate.py`` (the
    DEPLOY GATE) uses psycopg's DEFAULT tuple factory, every app path ``dict_row``."""
    from psycopg.rows import dict_row

    return conn.cursor(row_factory=dict_row)


def _stage_ddl() -> list[str]:
    """R-12 producer-side guard: a stage's ``role`` must be a role identity."""
    return [
        _check("kb_approval_stage", "kb_approval_stage_role_id_chk",
               f"role ~ '{ROLE_ID_PATTERN}'"),
    ]


#: ``kb_category.owner_department_slug`` shape — the SAME English ASCII kebab-case
#: rule ``kb_category_slug_chk`` puts on ``slug`` (rules.md §13.1: a machine
#: identifier that can travel on a URL is English kebab-case), so a display name
#: ("Phòng Nhân sự") pasted where a ``departments.slug`` belongs is refused at the
#: WRITE instead of silently never matching a department.
DEPARTMENT_SLUG_PATTERN = "^[a-z0-9]+(-[a-z0-9]+)*$"


def _column_ddl() -> list[str]:
    """The category owner columns + the shape/vocabulary CHECKs of this wave.

    The two ``UPDATE``s are a NORMALISATION, not a backfill (OQ-14 forbids backfilling
    business data and this writes no business data): they fold ``''`` to ``NULL`` in
    the columns about to gain a non-blank CHECK. ``ALTER TABLE ADD CONSTRAINT``
    VALIDATES existing rows, so a single blank left behind by an earlier partial apply
    would make this statement raise on every boot — the crash-loop class
    :func:`_offending_roles` has to pre-check and skip for. Here the fix is cheaper and
    complete: make the data satisfy the rule rather than drop the rule. ``''`` and
    ``NULL`` already mean the same thing to every reader ("no contact declared", see
    ``kb_contact._RESOLVE_SQL``), so nothing observable changes.
    """
    return [
        *(f"ALTER TABLE {t} ADD COLUMN IF NOT EXISTS {c}" for t, c in _NEW_COLUMNS),
        _check("kb_approval_stage", "kb_approval_stage_sod_mode_chk",
               "sod_mode IN ({})".format(", ".join(f"'{m}'" for m in SOD_MODES))),
        "UPDATE kb_category SET owner_contact = NULL "
        "WHERE owner_contact IS NOT NULL AND btrim(owner_contact) = ''",
        "UPDATE kb_category SET owner_department_slug = NULL "
        "WHERE owner_department_slug IS NOT NULL AND btrim(owner_department_slug) = ''",
        _check("kb_category", "kb_category_owner_contact_chk",
               "owner_contact IS NULL OR btrim(owner_contact) <> ''"),
        _check("kb_category", "kb_category_owner_department_chk",
               f"owner_department_slug IS NULL OR owner_department_slug ~ "
               f"'{DEPARTMENT_SLUG_PATTERN}'"),
    ]


def _offending_roles(conn: Any) -> list[str]:
    """Existing ``role`` values the new CHECK would refuse — read BEFORE adding it.

    ``ALTER TABLE ADD CONSTRAINT`` validates existing rows, so a single bad legacy
    value would make the migration raise on every boot. Reported (and the CHECK
    skipped) instead: a stage with an unusable role is a data defect for an admin to
    fix, and D-A2 already counts it as unactionable — crashing the whole boot over it
    would be the opposite of degrade-to-resolvable. Parameterised; read-only.
    """
    with _cursor(conn) as cur:
        cur.execute("SELECT DISTINCT role FROM kb_approval_stage "
                    "WHERE role !~ %s ORDER BY 1", (ROLE_ID_PATTERN,))
        return [str(r["role"]) for r in cur.fetchall()]


def _tables_present(conn: Any) -> bool:
    with _cursor(conn) as cur:
        cur.execute("SELECT count(*) AS n FROM unnest(%s::text[]) t(name) "
                    "WHERE to_regclass('public.' || t.name) IS NOT NULL",
                    (list(_TABLES),))
        return int(cur.fetchone()["n"]) == len(_TABLES)


def _missing(conn: Any) -> tuple[str, ...]:
    """Everything in this change set that is NOT in place yet (names only).

    One query, read-only and exact: columns by catalog, CHECKs by name.
    """
    with _cursor(conn) as cur:
        cur.execute(
            "SELECT"
            " (SELECT coalesce(array_agg(c.name), '{}') FROM"
            "    unnest(%(ct)s::text[], %(cc)s::text[]) c(tbl, name)"
            "   WHERE NOT EXISTS (SELECT 1 FROM information_schema.columns i"
            "     WHERE i.table_schema = 'public' AND i.table_name = c.tbl"
            "       AND i.column_name = c.name)) AS cols,"
            " (SELECT coalesce(array_agg(k.name), '{}') FROM unnest(%(cons)s::text[])"
            "    k(name) WHERE NOT EXISTS (SELECT 1 FROM pg_constraint c"
            "     WHERE c.contype = 'c' AND c.conname = k.name)) AS cons",
            {"ct": [t for t, _ in _EXPECTED_COLUMNS],
             "cc": [c for _, c in _EXPECTED_COLUMNS],
             "cons": list(_EXPECTED_CONSTRAINTS)})
        row = cur.fetchone()
    return (*row["cols"], *row["cons"])


def schema_complete(conn: Any) -> bool:
    """Lock-free catalog probe: is this whole change set already in place?

    Read-only and exact. The role-id CHECK is ATTAINABLE-ONLY-WITH-CLEAN-DATA and is
    therefore read as complete once the DATA is the only thing missing (a stage still
    holds a value it would refuse) — otherwise every boot would re-attempt (and
    re-fail) the same statement. That case is reported by :func:`apply_postgres` and
    counted by ``knowledge.approval_consistency``, so it never degrades silently.
    """
    if not _tables_present(conn):
        return True   # nothing to do on a database without the KB layer
    missing = set(_missing(conn))
    if not missing:
        return True
    if "kb_approval_stage_role_id_chk" in missing and _offending_roles(conn):
        missing.discard("kb_approval_stage_role_id_chk")
    return not missing


def _schema_complete_safe(conn: Any) -> bool:
    """:func:`schema_complete` reading "a probed relation does not exist yet" as
    incomplete (fresh DB) rather than an error; the failed probe is rolled back."""
    import psycopg

    try:
        return schema_complete(conn)
    except (psycopg.errors.UndefinedTable, psycopg.errors.UndefinedColumn):
        conn.rollback()
        return False


def apply_postgres(conn: Any) -> None:
    """Apply the ``kb-harness-wave-3`` governance schema. Idempotent — safe on every boot."""
    if _schema_complete_safe(conn):
        return
    if not _tables_present(conn):
        logger.warning("kb_governance_wave3: kb_approval_stage/kb_category missing "
                       "(pgvector unavailable) — governance schema skipped")
        return
    with conn.cursor() as cur:
        for ddl in _column_ddl():
            cur.execute(ddl)
    conn.commit()

    statements: list[str] = []
    offending = _offending_roles(conn)
    if offending:
        logger.warning(
            "kb_governance_wave3: %d kb_approval_stage role value(s) are not role "
            "identities (%s) — the role-id CHECK is NOT installed; those stages are "
            "unactionable and reported by knowledge.approval_consistency (R-12)",
            len(offending), ", ".join(offending[:5]))
    else:
        statements += _stage_ddl()
    with conn.cursor() as cur:
        for ddl in statements:
            cur.execute(ddl)
    conn.commit()
    logger.info("kb_governance_wave3: approval chain is category-scoped with SoD "
                "(R-13)%s and the category owns its contact (R-14)",
                "" if offending else ", role-id constrained (R-12),")



__all__ = ["DEPARTMENT_SLUG_PATTERN", "ROLE_ID_PATTERN", "SOD_MODES",
           "SOD_NO_PREV_ACTOR", "SOD_OFF", "apply_postgres", "schema_complete"]
