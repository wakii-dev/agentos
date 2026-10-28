"""Migration: spec ``kb-doc-faq-lifecycle`` **v2** T-13 — ONE idempotent change set.

Applied AFTER ``kb_doc_faq_lifecycle`` (registry). Safe on a fresh database and on one
that already holds v1-shape rows (local kind); no business data is migrated (CI resets
the KB, R-23). Requirement → object:

* **R-40 / D-18** kill switch: ``kb_chat_switch`` (one row per tenant: ``state``,
  ``message`` NOT NULL non-blank, ``contact``, ``reason``, ``changed_by``,
  ``changed_at``, ``row_version``) + append-only ``kb_chat_switch_log`` (``action``
  off / on / message, ``actor``, ``created_at``, ``reason`` / ``note``). Every tenant in
  ``tenants`` gets an ``on`` row with :data:`DEFAULT_PAUSE_MESSAGE`; the lock-free probe
  counts tenants without a row, so a tenant added later is seeded on the next boot too
  (the kill-switch module, T-15, also seeds at tenant creation). No row ⇒ OFF for the
  reader (fail-closed) — never a silent "on".
* **R-36 / D-22** ``HR_GO_LE`` → ``GO_LE``: the stored ``kb_faq.removal_code`` /
  ``kb_gate_log.reason_code`` rows are rewritten and ``kb_faq_removal_code_chk`` is
  re-created from its ONE writer's DDL (``kb_doc_faq_lifecycle._faq_ddl``, vocabulary
  ``_kb_vocab.FAQ_REMOVAL_CODES``) — this module never spells that CHECK itself.
* **R-40** ``paused`` in ``kb_message_outcome_chk``: an old CHECK (probed by DEFINITION)
  is re-created from its ONE writer's DDL (``kb_quality_wave2._message_ddl``).
* **R-25 / D-17** ``kb_category_owner_department_chk`` becomes REQUIRED
  (``owner_department_slug IS NOT NULL AND ~ slug``) and ``NOT VALID``: every new write
  is checked, old rows are not scanned (the replacement of ``kb_governance_wave3``'s
  permissive form, like ``kb_harness_hardening`` replaces its verdict CHECK). The golden
  category (``_kb_vocab.EVAL_CATEGORY_SLUG``) is assigned ``_kb_vocab.EVAL_DEPARTMENT``,
  and every SHARED seed category (``kb_feedback_wave.SEED_CATEGORIES``) still without
  one gets :func:`seed_category_department` (T-14) — an UPDATE of a NOT VALID row
  re-checks it, so an owner-less shared row would make every later write a 500.
* **R-27 / R-32 / D-16** new ``kb_lifecycle_setting`` keys (:data:`SEED_V2_SETTINGS`).
* **R-31** ``kb_ingest_job.file_sha256`` (T-14): SHA-256 of the uploaded FILE bytes, so
  the pre-upload duplicate check (the browser hashes the file, Web Crypto) can find a
  document that came from the same file (``kb_document.hash`` hashes parsed text).
* **R-42 / D-19 / ADR-0098 §5** a tenant ``kb_shorthand`` row that overrides an ACTIVE
  shared row (old AD-5) → ``rejected`` (Đã bỏ), note + one ``audit_events`` row each,
  never deleted — ONCE per database, journalled with the counts as a ``kb_job_run`` row
  (:data:`MIGRATION_JOB`), together with the Verification-v2 counts (categories still
  without a department, synonym sets above 10 terms) for an operator to fix by hand.

Soft-delete only, ``TIMESTAMPTZ`` everywhere, psycopg, no ORM.
"""
from __future__ import annotations

import json
import logging
from typing import Any

from ._kb_vocab import (
    CHAT_SWITCH_LOG_ACTIONS,
    CHAT_SWITCH_OFF,
    CHAT_SWITCH_ON,
    CHAT_SWITCH_STATES,
    EVAL_CATEGORY_SLUG,
    EVAL_DEPARTMENT,
    FAQ_REMOVAL_CODES,
    REMOVAL_LEAD_SINGLE,
    TURN_PAUSED,
    constraint_admits,
)
from .kb_doc_faq_lifecycle import NOTE_MAX_CHARS
from .kb_governance_wave3 import DEPARTMENT_SLUG_PATTERN
from .knowledge_policy_kb import _check, _in

logger = logging.getLogger(__name__)

#: ``kb_job_run.job`` of this migration's one-shot (marker + the printed counts).
MIGRATION_JOB = "migration.kb_lifecycle_v2"
#: The pre-v2 spelling of ``REMOVAL_LEAD_SINGLE`` — lives ONLY here (R-36 grep rule).
LEGACY_REMOVAL_LEAD_SINGLE = "HR_GO_LE"
#: Seeded notice of a paused chatbot (spec R-40; editable by ``kb.config``, never empty).
#: Autonomous decision: the requirement doc §10.4 wording was not available to this
#: stage — admins replace it on the Kill switch tab.
DEFAULT_PAUSE_MESSAGE = ("Chatbot đang tạm dừng trả lời. Anh chị vui lòng liên hệ đầu mối "
                         "bên dưới để được hỗ trợ.")
#: The department of the kind/demo seed whose labels are HR's own (R-27).
HR_DEPARTMENT = "hr"

#: Shared seed categories owned by HR (the HR-domain rows of
#: ``kb_feedback_wave.SEED_CATEGORIES``; the same mapping ``scripts/seed_db.py`` gives
#: the kind demo). Every other seed row is owned by the department whose SSO id equals
#: its own slug (e.g. ``finance-accounting``) — see :func:`seed_category_department`.
HR_SEED_CATEGORIES = ("human-resources", "payroll-benefits")


def seed_category_department(slug: str) -> str:
    """Owner department of a SHARED seed category (spec v2 R-25, T-14 autonomous
    decision): HR for :data:`HR_SEED_CATEGORIES`, otherwise the category's own slug (a
    valid department id by construction). A department nobody holds a level in is
    fail-closed (read-only) until ``kb.config`` re-points the category."""
    return HR_DEPARTMENT if slug in HR_SEED_CATEGORIES else slug


#: ``kb_lifecycle_setting`` keys added by v2 (R-27 / R-32 / D-16).
SETTING_FAQ_REVIEW_SLA = "faq_review_sla_business_days"
SETTING_ROLE_LABEL_AUTHOR = "role_label_author"
SETTING_ROLE_LABEL_LEAD = "role_label_lead"
#: Shared (``tenant_id IS NULL``) seed rows: ``(department_slug, key, value)``; ``None``
#: department = the default every department reads unless it has its own row.
SEED_V2_SETTINGS: tuple[tuple[str | None, str, Any], ...] = (
    (None, SETTING_FAQ_REVIEW_SLA, 2),
    (None, SETTING_ROLE_LABEL_AUTHOR, "Nhân viên soạn"),
    (None, SETTING_ROLE_LABEL_LEAD, "Trưởng bộ phận"),
    (HR_DEPARTMENT, SETTING_ROLE_LABEL_AUTHOR, "NV"),
    (HR_DEPARTMENT, SETTING_ROLE_LABEL_LEAD, "HR Lead"),
)
#: ADR-0098 §2: a synonym set holds 2–10 terms (reported, not enforced, here).
SYNONYM_SET_MAX = 10
#: Note appended to an old tenant override when it is moved to ``rejected``.
OVERRIDE_NOTE = "ADR-0098: ghi đè mục dùng chung — chuyển Đã bỏ (migration v2)"
#: ``audit_events.event_type`` of that move — the dictionary's own review event.
AUDIT_SHORTHAND_REVIEW = "kb.shorthand.review"

_NEW_TABLES = ("kb_chat_switch", "kb_chat_switch_log")
_CATEGORY_CHK = "kb_category_owner_department_chk"
_REMOVAL_CHK = "kb_faq_removal_code_chk"
_OUTCOME_CHK = "kb_message_outcome_chk"
#: KB-layer tables the conversion half needs; absent (no pgvector) ⇒ half skipped.
_KB_TABLES = ("kb_faq", "kb_gate_log", "kb_message", "kb_ingest_job")
#: R-31 (T-14): the file hash column + its lookup index (KB half); R-25 (S11): the
#: category chosen at upload, applied to the new row by ``classify_after_ingest``.
_FILE_HASH_DDL = (
    "ALTER TABLE kb_ingest_job ADD COLUMN IF NOT EXISTS file_sha256 TEXT",
    "ALTER TABLE kb_ingest_job ADD COLUMN IF NOT EXISTS category_id BIGINT",
    "CREATE INDEX IF NOT EXISTS idx_kb_ingest_job_file_sha256 "
    "ON kb_ingest_job (tenant_id, file_sha256) WHERE file_sha256 IS NOT NULL",
)


def _cursor(conn: Any):
    """A ``dict_row`` cursor whatever the connection's factory is."""
    from psycopg.rows import dict_row

    return conn.cursor(row_factory=dict_row)


def _rls(table: str) -> list[str]:
    """Own-tenant RLS (the ``kb_display_seq`` shape of ``kb_doc_faq_lifecycle``)."""
    own = "tenant_id = current_setting('app.tenant', true)"
    return [
        f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY",
        f"DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE tablename = "
        f"'{table}' AND policyname = '{table}_tenant') THEN "
        f"CREATE POLICY {table}_tenant ON {table} USING ({own}) WITH CHECK ({own}); "
        "END IF; END $$",
    ]


def _switch_ddl() -> list[str]:
    """D-18: the two kill-switch tables, their CHECKs, index and RLS."""
    off_needs_reason = (f"state = '{CHAT_SWITCH_ON}' OR "
                        "btrim(coalesce(reason, '')) <> ''")
    return [
        "CREATE TABLE IF NOT EXISTS kb_chat_switch ("
        " tenant_id TEXT PRIMARY KEY, state TEXT NOT NULL DEFAULT 'on',"
        " message TEXT NOT NULL, contact TEXT NOT NULL DEFAULT '', reason TEXT,"
        " changed_by TEXT NOT NULL DEFAULT 'seed',"
        " changed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),"
        " row_version BIGINT NOT NULL DEFAULT 1)",
        _check("kb_chat_switch", "kb_chat_switch_state_chk",
               f"state IN ({_in(CHAT_SWITCH_STATES)})"),
        _check("kb_chat_switch", "kb_chat_switch_message_chk", "btrim(message) <> ''"),
        _check("kb_chat_switch", "kb_chat_switch_off_reason_chk", off_needs_reason),
        _check("kb_chat_switch", "kb_chat_switch_reason_len_chk",
               f"reason IS NULL OR char_length(reason) <= {NOTE_MAX_CHARS}"),
        _check("kb_chat_switch", "kb_chat_switch_row_version_chk", "row_version >= 1"),
        *_rls("kb_chat_switch"),
        # Append-only journal (the writer, ``knowledge.kb_chat_switch``, only INSERTs).
        "CREATE TABLE IF NOT EXISTS kb_chat_switch_log ("
        " id BIGSERIAL PRIMARY KEY, tenant_id TEXT NOT NULL, action TEXT NOT NULL,"
        " actor TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),"
        " reason TEXT, note TEXT)",
        _check("kb_chat_switch_log", "kb_chat_switch_log_action_chk",
               f"action IN ({_in(CHAT_SWITCH_LOG_ACTIONS)})"),
        _check("kb_chat_switch_log", "kb_chat_switch_log_actor_chk", "btrim(actor) <> ''"),
        _check("kb_chat_switch_log", "kb_chat_switch_log_off_reason_chk",
               f"action <> '{CHAT_SWITCH_OFF}' OR btrim(coalesce(reason, '')) <> ''"),
        _check("kb_chat_switch_log", "kb_chat_switch_log_len_chk",
               f"(reason IS NULL OR char_length(reason) <= {NOTE_MAX_CHARS}) AND "
               f"(note IS NULL OR char_length(note) <= {NOTE_MAX_CHARS})"),
        "CREATE INDEX IF NOT EXISTS idx_kb_chat_switch_log_recent "
        "ON kb_chat_switch_log (tenant_id, id DESC)",
        *_rls("kb_chat_switch_log"),
    ]


#: D-17: the REQUIRED form. ``NOT VALID`` — new writes checked, old rows not scanned.
_CATEGORY_REQUIRED = (f"owner_department_slug IS NOT NULL AND owner_department_slug ~ "
                      f"'{DEPARTMENT_SLUG_PATTERN}'")


def _seed_slugs() -> list[str]:
    from .kb_feedback_wave import SEED_CATEGORIES

    return [slug for slug, _label, _ord in SEED_CATEGORIES]


def _own_seed_categories(conn: Any) -> int:
    """T-14: owner department for every SHARED seed row still without one (an admin's
    choice is never overwritten). Caller owns the transaction. Returns rows updated."""
    slugs = _seed_slugs()
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE kb_category c SET owner_department_slug = m.dept, updated_at = NOW() "
            "FROM unnest(%s::text[], %s::text[]) AS m(slug, dept) WHERE c.tenant_id IS NULL "
            "AND c.slug = m.slug AND (c.owner_department_slug IS NULL "
            "OR btrim(c.owner_department_slug) = '')",
            (slugs, [seed_category_department(s) for s in slugs]))
        return int(cur.rowcount or 0)


def _require_category_department(conn: Any) -> tuple[int, int]:
    """D-17: golden category → ``eval``, shared seed rows → their owner, then the
    REQUIRED CHECK. One transaction. Returns (golden rows, seed rows) re-pointed."""
    with conn.cursor() as cur:
        cur.execute("UPDATE kb_category SET owner_department_slug = %s, updated_at = NOW() "
                    "WHERE slug = %s AND owner_department_slug IS DISTINCT FROM %s",
                    (EVAL_DEPARTMENT, EVAL_CATEGORY_SLUG, EVAL_DEPARTMENT))
        assigned = int(cur.rowcount or 0)
        seeded = _own_seed_categories(conn)
        if not _category_required(conn):
            cur.execute(f"ALTER TABLE kb_category DROP CONSTRAINT IF EXISTS {_CATEGORY_CHK}")
            cur.execute(f"ALTER TABLE kb_category ADD CONSTRAINT {_CATEGORY_CHK} "
                        f"CHECK ({_CATEGORY_REQUIRED}) NOT VALID")
    conn.commit()
    return assigned, seeded


def _expected_constraints() -> tuple[str, ...]:
    """Named CHECKs of :func:`_switch_ddl` — derived, so they cannot drift."""
    import re

    pat = re.compile(r"conname = '([a-z0-9_]+)'")
    return tuple(dict.fromkeys(m.group(1) for d in _switch_ddl() for m in pat.finditer(d)))


def _present(conn: Any, tables: tuple[str, ...]) -> bool:
    with _cursor(conn) as cur:
        cur.execute("SELECT count(*) AS n FROM unnest(%s::text[]) t(name) "
                    "WHERE to_regclass('public.' || t.name) IS NOT NULL", (list(tables),))
        return int(cur.fetchone()["n"]) == len(tables)


def _condef(conn: Any, name: str) -> str | None:
    with _cursor(conn) as cur:
        cur.execute("SELECT pg_get_constraintdef(oid) AS d FROM pg_constraint "
                    "WHERE contype = 'c' AND conname = %s", (name,))
        row = cur.fetchone()
    return None if row is None else str(row["d"])


def _category_required(conn: Any) -> bool:
    d = _condef(conn, _CATEGORY_CHK)
    return d is not None and "IS NOT NULL" in d and "IS NULL OR" not in d


def _removal_converged(conn: Any) -> bool:
    d = _condef(conn, _REMOVAL_CHK)
    return (d is not None and f"'{LEGACY_REMOVAL_LEAD_SINGLE}'" not in d
            and not constraint_admits(conn, _REMOVAL_CHK, FAQ_REMOVAL_CODES))


def _outcome_converged(conn: Any) -> bool:
    return not constraint_admits(conn, _OUTCOME_CHK, (TURN_PAUSED,))


def schema_complete(conn: Any) -> bool:
    """Lock-free, read-only probe: is this whole change set in place?"""
    if not _present(conn, (*_NEW_TABLES, "kb_category", "kb_lifecycle_setting", "tenants")):
        return False
    cons = list(_expected_constraints())
    with _cursor(conn) as cur:
        cur.execute(
            "SELECT"
            " (SELECT count(*) FROM pg_constraint WHERE contype = 'c'"
            "   AND conname = ANY(%(cons)s)) AS cons,"
            " (SELECT count(*) FROM tenants t WHERE NOT EXISTS (SELECT 1 FROM"
            "   kb_chat_switch s WHERE s.tenant_id = t.slug)) AS unseeded,"
            " (SELECT count(*) FROM kb_lifecycle_setting WHERE tenant_id IS NULL"
            "   AND key = ANY(%(keys)s)) AS sets,"
            " (SELECT count(*) FROM kb_job_run WHERE job = %(job)s AND outcome = 'ok')"
            "   AS marker,"
            " (SELECT count(*) FROM kb_category WHERE tenant_id IS NULL"
            "   AND slug = ANY(%(seeds)s) AND coalesce(btrim(owner_department_slug), '') = '')"
            "   AS ownerless",
            {"cons": cons, "keys": sorted({k for _, k, _ in SEED_V2_SETTINGS}),
             "job": MIGRATION_JOB, "seeds": _seed_slugs()})
        row = cur.fetchone()
    if not (row["cons"] == len(cons) and row["unseeded"] == 0 and row["ownerless"] == 0
            and row["sets"] >= len(SEED_V2_SETTINGS) and row["marker"] >= 1
            and _category_required(conn)):
        return False
    if not _present(conn, _KB_TABLES):
        return True
    return (_removal_converged(conn) and _outcome_converged(conn)
            and _has_column(conn, "kb_ingest_job", "file_sha256")
            and _has_column(conn, "kb_ingest_job", "category_id"))


def _has_column(conn: Any, table: str, column: str) -> bool:
    with _cursor(conn) as cur:
        cur.execute("SELECT 1 FROM information_schema.columns WHERE table_schema = "
                    "current_schema() AND table_name = %s AND column_name = %s",
                    (table, column))
        return cur.fetchone() is not None


def _schema_complete_safe(conn: Any) -> bool:
    """:func:`schema_complete`, reading "relation not there yet" as incomplete."""
    import psycopg

    try:
        return schema_complete(conn)
    except (psycopg.errors.UndefinedTable, psycopg.errors.UndefinedColumn):
        conn.rollback()
        return False


def _seed(conn: Any) -> dict[str, int]:
    """Settings (``WHERE NOT EXISTS`` per key: an admin edit is never overwritten) and
    one ``on`` switch row per tenant (``ON CONFLICT DO NOTHING``: a tenant's own state,
    notice and contact are never reset)."""
    out = {"settings": 0, "switch_rows": 0}
    with conn.cursor() as cur:
        for dept, key, value in SEED_V2_SETTINGS:
            cur.execute(
                "INSERT INTO kb_lifecycle_setting (tenant_id, department_slug, key, value) "
                "SELECT NULL, %(d)s, %(k)s, %(v)s::jsonb WHERE NOT EXISTS (SELECT 1 FROM "
                "kb_lifecycle_setting WHERE tenant_id IS NULL AND department_slug IS NOT "
                "DISTINCT FROM %(d)s AND key = %(k)s)",
                {"d": dept, "k": key, "v": json.dumps(value)})
            out["settings"] += int(cur.rowcount or 0)
        cur.execute("INSERT INTO kb_chat_switch (tenant_id, state, message) "
                    "SELECT slug, %s, %s FROM tenants ON CONFLICT (tenant_id) DO NOTHING",
                    (CHAT_SWITCH_ON, DEFAULT_PAUSE_MESSAGE))
        out["switch_rows"] = int(cur.rowcount or 0)
    conn.commit()
    return out


def _owner_statements(ddl: list[str], conname: str) -> list[str]:
    """The ONE writer's own statements that name ``conname`` (its DROP and/or ADD)."""
    stmts = [s for s in ddl if conname in s]
    if not any("ADD CONSTRAINT" in s for s in stmts):
        raise RuntimeError(f"kb_lifecycle_v2: writer DDL of {conname} not found")
    return stmts


def _converge_vocab_checks(conn: Any) -> dict[str, int]:
    """R-36 + R-40 on a database created before v2. One transaction."""
    from .kb_doc_faq_lifecycle import _faq_ddl
    from .kb_quality_wave2 import _message_ddl

    out = {"faq_go_le": 0, "gate_log_go_le": 0, "outcome_chk": 0}
    with conn.cursor() as cur:
        if not _removal_converged(conn):
            # The old CHECK refuses GO_LE: drop it, rewrite, re-create from its writer.
            cur.execute(f"ALTER TABLE kb_faq DROP CONSTRAINT IF EXISTS {_REMOVAL_CHK}")
            cur.execute("UPDATE kb_faq SET removal_code = %s WHERE removal_code = %s",
                        (REMOVAL_LEAD_SINGLE, LEGACY_REMOVAL_LEAD_SINGLE))
            out["faq_go_le"] = int(cur.rowcount or 0)
            cur.execute("UPDATE kb_gate_log SET reason_code = %s WHERE reason_code = %s",
                        (REMOVAL_LEAD_SINGLE, LEGACY_REMOVAL_LEAD_SINGLE))
            out["gate_log_go_le"] = int(cur.rowcount or 0)
            for stmt in _owner_statements(_faq_ddl(), _REMOVAL_CHK):
                cur.execute(stmt)
        if not _outcome_converged(conn):
            for stmt in _owner_statements(_message_ddl(), _OUTCOME_CHK):
                cur.execute(stmt)
            out["outcome_chk"] = 1
    conn.commit()
    return out


def _retire_shared_overrides(conn: Any) -> int:
    """ADR-0098 §5: tenant rows overriding an ACTIVE shared row → ``rejected`` + note +
    audit. Caller owns the transaction. Returns rows moved."""
    from psycopg.types.json import Jsonb

    with _cursor(conn) as cur:
        cur.execute(
            "UPDATE kb_shorthand t SET status = 'rejected', updated_at = NOW(), "
            "note = CASE WHEN btrim(t.note) = '' THEN %(n)s ELSE t.note || ' · ' || %(n)s END "
            "FROM kb_shorthand s WHERE s.tenant_id IS NULL AND s.status = 'active' "
            "AND s.term = t.term AND t.tenant_id IS NOT NULL AND t.status = 'active' "
            "RETURNING t.id, t.tenant_id, t.term, t.kind, t.expansion",
            {"n": OVERRIDE_NOTE})
        moved = [dict(r) for r in cur.fetchall()]
        for r in moved:
            cur.execute(
                "INSERT INTO audit_events (run_id, actor, event_type, payload_json, "
                "created_at, tenant_id) VALUES (NULL, %s, %s, %s, NOW(), %s)",
                (MIGRATION_JOB, AUDIT_SHORTHAND_REVIEW,
                 Jsonb({"id": r["id"], "term": r["term"], "kind": r["kind"],
                        "expansion": r["expansion"], "from": "active", "to": "rejected",
                        "reason": OVERRIDE_NOTE}), r["tenant_id"]))
    return len(moved)


def _verification_counts(conn: Any) -> dict[str, int]:
    """Spec Verification v2: rows that break the new rules, left for a human (read-only)."""
    with _cursor(conn) as cur:
        cur.execute(
            "SELECT (SELECT count(*) FROM kb_category WHERE slug <> %s AND "
            "  (owner_department_slug IS NULL OR btrim(owner_department_slug) = ''))"
            "  AS categories_without_department,"
            " (SELECT count(*) FROM (SELECT 1 FROM kb_shorthand WHERE kind = 'synonym' "
            "  AND status = 'active' AND group_id IS NOT NULL "
            "  GROUP BY coalesce(tenant_id, ''), group_id HAVING count(*) > %s) g)"
            "  AS synonym_sets_over_max",
            (EVAL_CATEGORY_SLUG, SYNONYM_SET_MAX))
        return {k: int(v) for k, v in dict(cur.fetchone()).items()}


def _run_one_shot(conn: Any, detail: dict[str, int]) -> dict[str, int]:
    """Dictionary clean-up ONCE per database, journalled with every count."""
    with _cursor(conn) as cur:
        cur.execute("SELECT 1 FROM kb_job_run WHERE job = %s AND outcome = 'ok' LIMIT 1",
                    (MIGRATION_JOB,))
        if cur.fetchone():
            return {}
    detail = {**detail, "shorthand_overrides_retired": _retire_shared_overrides(conn),
              **_verification_counts(conn)}
    with conn.cursor() as cur:
        cur.execute("INSERT INTO kb_job_run (tenant_id, job, finished_at, outcome, detail) "
                    "VALUES (NULL, %s, NOW(), 'ok', %s::jsonb)",
                    (MIGRATION_JOB, json.dumps(detail)))
    conn.commit()
    return detail


def apply_postgres(conn: Any) -> None:
    """Apply ``kb-doc-faq-lifecycle`` v2 T-13. Idempotent — safe on every boot."""
    if _schema_complete_safe(conn):
        return
    with conn.cursor() as cur:
        for ddl in _switch_ddl():
            cur.execute(ddl)
    conn.commit()
    detail = _seed(conn)
    (detail["eval_category_assigned"],
     detail["seed_categories_owned"]) = _require_category_department(conn)
    if _present(conn, _KB_TABLES):
        detail.update(_converge_vocab_checks(conn))
        with conn.cursor() as cur:
            for ddl in _FILE_HASH_DDL:
                cur.execute(ddl)
        conn.commit()
    else:
        logger.warning("kb_lifecycle_v2: KB tables missing (pgvector unavailable) — "
                       "removal-code / outcome CHECK conversion skipped")
    done = _run_one_shot(conn, detail)
    if done:
        logger.info("kb_lifecycle_v2: applied: %s", done)


__all__ = ["AUDIT_SHORTHAND_REVIEW", "DEFAULT_PAUSE_MESSAGE", "HR_DEPARTMENT",
           "HR_SEED_CATEGORIES", "seed_category_department",
           "LEGACY_REMOVAL_LEAD_SINGLE", "MIGRATION_JOB", "OVERRIDE_NOTE", "SEED_V2_SETTINGS",
           "SETTING_FAQ_REVIEW_SLA", "SETTING_ROLE_LABEL_AUTHOR", "SETTING_ROLE_LABEL_LEAD",
           "SYNONYM_SET_MAX", "apply_postgres", "schema_complete"]
