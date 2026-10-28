"""Migration: the KB entity/relation layer (spec ``kb-entity-layer`` T-1, T-2, T-5).

Lifts ``kb_fact`` out of the flat, free-named ``(attribute, value, scope)`` shape into
a verified entity/relation layer on PLAIN Postgres 16.4 (no Apache AGE — deferred,
spec R-8/OQ-5). Harness components **Context** (grounding) + **Validation** (closed
predicate vocab + span gate). Everything is idempotent (``IF NOT EXISTS`` /
``ADD COLUMN IF NOT EXISTS`` / ``ON CONFLICT`` seeds) so it runs on every boot, and
is wired into ``migrations/__init__.apply`` via ``_apply_kb_entity_layer_postgres``.

What it adds, and why:

* **``kb_entity_type``** — the OPEN, checked vocabulary for ``kb_entity.type``
  (R-1 "vocab mở có kiểm"): extend by INSERT, not by a schema change. Entity types
  are a FK, not a CHECK, precisely because the set is open (unlike predicates).
* **``kb_entity``** — platform entities (chức danh / công ty / văn bản / …). The
  identity key is a GENERATED, STORED ``name_folded`` =
  ``regexp_replace(btrim(kb_unaccent(lower(canonical_name))),'\\s+',' ','g')`` with
  ``UNIQUE(tenant_id, type, name_folded)`` — the DB mirrors
  :func:`services.runtime.ai.kb_scope.fold` byte-for-byte (verified by test), so a
  name typed without diacritics / in another case cannot create a duplicate entity.
  ``aliases_folded`` carries the folded aliases (written by ``entity_store``) for the
  diacritic-insensitive alias lookup.
* **``kb_attribute_registry``** — the controlled vocab for ``kb_fact.attribute_key``
  (seeded from ``attribute_registry.fixture.json`` via ``attribute_registry.seed_registry``).
* **``kb_relation``** — subject → predicate(CLOSED CHECK, 8 predicates) → object
  (entity OR literal), with a MANDATORY ``evidence_span`` admitted by
  ``entity_store.admit_relation`` (reuses the FAQ gate's ``verify_span``). An
  unknown predicate is rejected by the CHECK; a relation with no object is rejected
  by a CHECK; a relation whose span is not verbatim in the source is rejected by the
  gate.
* **``kb_fact.subject_entity_id`` + ``kb_fact.attribute_key``** — a subject (FK
  ``kb_entity``) and a registry key (FK ``kb_attribute_registry``) on the existing
  flat facts, so a published fact can carry WHO it is about and WHICH checked
  attribute it is (``attribute`` raw is kept for history/lineage).
* **``kb_scope.parent_id``** — the parent/child tree (TD-0263). The 2-level backfill
  links each BU scope to its tenant's whole-company scope; it is idempotent (only
  fills ``parent_id IS NULL``). Retrieval reads it as the ancestor chain
  (``kb_topic_closure.retrieval_scope_ids``, R-3 / TD-0476; B 2026-10-28 chose
  TD-0263 option A, which also appends the FRT-wide roots) — the 2026-10-11 "display
  only" choice is superseded.

RLS: ``kb_entity`` + ``kb_relation`` carry a direct ``tenant_id`` → one uniform
per-tenant policy, ENABLED not FORCED (same posture as the other KB tables). The two
vocab tables (``kb_entity_type``, ``kb_attribute_registry``) are platform metadata
with no ``tenant_id`` and therefore NO policy — identical for every tenant, like
``kb_schema_state``.
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

#: ``kb_relation.predicate`` — the CLOSED vocabulary (B 2026-10-11: "8 predicate đóng,
#: LLM không tự đặt"). Extending it is a deliberate migration (a new CHECK), never a
#: model decision. Folded ascii snake, matching spec §Design.
RELATION_PREDICATES = (
    "thuoc_ve", "ap_dung_cho", "thay_the", "sua_doi",
    "co_chuc_danh", "co_gia_tri", "co_hieu_luc_tu", "ban_hanh_boi",
)

#: Lifecycle status for an entity / relation. ``needs_review`` is the alias/name
#: clash state (OQ-3, B 2026-10-11: "trùng ⇒ người xử, không tự gộp") — never merged
#: automatically. ``candidate`` is the ingest default; the gate promotes to
#: ``published``.
ENTITY_STATUSES = ("candidate", "published", "needs_review", "rejected", "retracted", "archived")
RELATION_STATUSES = ENTITY_STATUSES

#: ``kb_attribute_registry.value_type`` — same vocab as ``kb_fact.value_type``.
ATTRIBUTE_VALUE_TYPES = ("number", "date", "duration", "money", "text")

#: Seed types for ``kb_entity_type`` (R-1). OPEN vocab: admins add more by INSERT.
ENTITY_TYPE_SEED = (
    ("chuc_danh", "Chức danh"),
    ("cong_ty", "Công ty"),
    ("van_ban", "Văn bản"),
    ("admin_area", "Địa bàn hành chính"),
    ("san_pham", "Sản phẩm"),
    ("cua_hang", "Cửa hàng"),
    ("don_vi_to_chuc", "Đơn vị tổ chức"),
)

#: ``kb_entity.name_folded`` expression over ``{v}`` (the canonical name): ONE
#: rendering for the GENERATED column below and for the ETL's natural-key adoption.
NAME_FOLD_SQL = r"regexp_replace(btrim(kb_unaccent(lower({v}))), '\s+', ' ', 'g')"

#: Entity-type ids renamed in v3 (old → new). T-14 renamed v2's Vietnamese
#: ``pham_vi`` to ``admin_area`` (the PII gazetteer, ``entity_seed_admin_area``,
#: reads ``admin_area``); a DB seeded before the rename still holds ``pham_vi`` rows,
#: which :func:`_rename_entity_types` moves. The ETL applies the same map to v2 rows
#: (``etl_v2.plan_knowledge_derived``).
ENTITY_TYPE_RENAMES = (("pham_vi", "admin_area"),)

#: New tenant-scoped tables → one uniform RLS policy each. The vocab tables carry no
#: tenant_id and get no policy (platform metadata).
ENTITY_RLS_TABLES = ("kb_entity", "kb_relation")


def _in(values: tuple[str, ...]) -> str:
    """SQL ``IN (...)`` literal list from FIXED vocabulary constants (never user input)."""
    return ", ".join(f"'{v}'" for v in values)


def _layer_base_present(conn: Any) -> bool:
    """The entity layer extends the KB policy schema: it needs ``kb_fact`` /
    ``kb_scope`` / ``kb_document`` / ``kb_section`` and the ``kb_unaccent`` IMMUTABLE
    function (used by the ``name_folded`` generated column). All are created by
    ``knowledge_policy_kb`` — absent only when pgvector was unavailable and the whole
    KB layer was skipped, in which case this layer skips too (same graceful degrade).
    """
    with conn.cursor() as cur:
        cur.execute(
            "SELECT (to_regclass('public.kb_fact') IS NOT NULL "
            "        AND to_regclass('public.kb_scope') IS NOT NULL "
            "        AND to_regclass('public.kb_document') IS NOT NULL "
            "        AND to_regclass('public.kb_section') IS NOT NULL) AS ok, "
            "       (SELECT count(*) FROM pg_proc WHERE proname = 'kb_unaccent') AS fn"
        )
        row = cur.fetchone()
    ok = bool(row["ok"] if isinstance(row, dict) else row[0])
    fn = int(row["fn"] if isinstance(row, dict) else row[1])
    return ok and fn >= 1


def _entity_type_ddl() -> list[str]:
    return [
        """
        CREATE TABLE IF NOT EXISTS kb_entity_type (
            type       TEXT PRIMARY KEY,
            label      TEXT NOT NULL DEFAULT '',
            status     TEXT NOT NULL DEFAULT 'active'
                       CHECK (status IN ('active', 'deprecated')),
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
    ]


def _entity_ddl() -> list[str]:
    # name_folded is GENERATED STORED and mirrors kb_scope.fold() exactly (lower +
    # unaccent incl. đ→d + collapse whitespace + trim); verified by
    # test_kb_entity_layer::test_db_fold_matches_python_fold. UNIQUE on it = the
    # "folded canonical" identity key (R-1 / OQ-3).
    return [
        r"""
        CREATE TABLE IF NOT EXISTS kb_entity (
            id             BIGSERIAL PRIMARY KEY,
            tenant_id      TEXT NOT NULL,
            type           TEXT NOT NULL REFERENCES kb_entity_type(type),
            canonical_name TEXT NOT NULL,
            name_folded    TEXT GENERATED ALWAYS AS
                           (""" + NAME_FOLD_SQL.format(v="canonical_name") + r""") STORED,
            aliases        TEXT[] NOT NULL DEFAULT '{}',
            aliases_folded TEXT[] NOT NULL DEFAULT '{}',
            status         TEXT NOT NULL DEFAULT 'candidate'
                           CHECK (status IN (""" + _in(ENTITY_STATUSES) + r""")),
            created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_kb_entity_canonical "
        "ON kb_entity (tenant_id, type, name_folded)",
        "CREATE INDEX IF NOT EXISTS idx_kb_entity_type ON kb_entity (tenant_id, type, status)",
        # GIN over the folded aliases → the diacritic-insensitive alias lookup in
        # entity_store.resolve_entity (``%s = ANY(aliases_folded)``) is indexable.
        "CREATE INDEX IF NOT EXISTS idx_kb_entity_aliases ON kb_entity USING gin (aliases_folded)",
    ]


def _attribute_registry_ddl() -> list[str]:
    return [
        f"""
        CREATE TABLE IF NOT EXISTS kb_attribute_registry (
            key        TEXT PRIMARY KEY,
            label      TEXT NOT NULL DEFAULT '',
            value_type TEXT NOT NULL DEFAULT 'text'
                       CHECK (value_type IN ({_in(ATTRIBUTE_VALUE_TYPES)})),
            unit_hint  TEXT NOT NULL DEFAULT '',
            status     TEXT NOT NULL DEFAULT 'active'
                       CHECK (status IN ('active', 'deprecated')),
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """,
    ]


def _relation_ddl() -> list[str]:
    return [
        f"""
        CREATE TABLE IF NOT EXISTS kb_relation (
            id                 BIGSERIAL PRIMARY KEY,
            tenant_id          TEXT NOT NULL,
            subject_entity_id  BIGINT NOT NULL REFERENCES kb_entity(id),
            predicate          TEXT NOT NULL CHECK (predicate IN ({_in(RELATION_PREDICATES)})),
            object_entity_id   BIGINT REFERENCES kb_entity(id),
            object_literal     TEXT,
            object_unit        TEXT,
            object_type        TEXT,
            source_document_id BIGINT REFERENCES kb_document(id),
            section_id         BIGINT REFERENCES kb_section(id),
            evidence_span      TEXT NOT NULL,
            status             TEXT NOT NULL DEFAULT 'candidate'
                               CHECK (status IN ({_in(RELATION_STATUSES)})),
            created_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            CONSTRAINT kb_relation_object_chk
                CHECK (object_entity_id IS NOT NULL OR object_literal IS NOT NULL)
        )
        """,
        # The 1–3 hop walk (spec R-7, Stage 2) starts from subject + status='published'.
        "CREATE INDEX IF NOT EXISTS idx_kb_relation_subject "
        "ON kb_relation (tenant_id, subject_entity_id, status)",
        "CREATE INDEX IF NOT EXISTS idx_kb_relation_object "
        "ON kb_relation (tenant_id, object_entity_id) WHERE object_entity_id IS NOT NULL",
        "CREATE INDEX IF NOT EXISTS idx_kb_relation_document "
        "ON kb_relation (source_document_id) WHERE source_document_id IS NOT NULL",
    ]


def _fact_alter_ddl() -> list[str]:
    return [
        "ALTER TABLE kb_fact ADD COLUMN IF NOT EXISTS subject_entity_id BIGINT REFERENCES kb_entity(id)",
        "ALTER TABLE kb_fact ADD COLUMN IF NOT EXISTS attribute_key TEXT REFERENCES kb_attribute_registry(key)",
        "CREATE INDEX IF NOT EXISTS idx_kb_fact_subject "
        "ON kb_fact (tenant_id, subject_entity_id) WHERE subject_entity_id IS NOT NULL",
        # The answer-time serving read (fact_store.served_facts) filters on this.
        "CREATE INDEX IF NOT EXISTS idx_kb_fact_attrkey "
        "ON kb_fact (tenant_id, attribute_key, status) WHERE attribute_key IS NOT NULL",
    ]


#: 2-level tree backfill (TD-0263): link each BU scope to its tenant's
#: whole-company scope. Idempotent: only fills a NULL ``parent_id``, so a re-run
#: updates zero rows. Whole-company / FRT-wide rows stay roots (``parent_id``
#: NULL). This is the ONE statement that establishes ``kb_scope.parent_id``; any
#: path that inserts scope rows AFTER the migration has run (e.g. the eval
#: harness seeder) must re-run it through :func:`backfill_scope_tree` rather than
#: copy the SQL, so retrieval's ancestor chain (``kb_topic_closure``) is grounded
#: in the same tree in tests as in production (R-3 / TD-0476).
SCOPE_TREE_BACKFILL_SQL = """
        UPDATE kb_scope child SET parent_id = parent.id
        FROM kb_scope parent
        WHERE child.business_unit IS NOT NULL
          AND child.parent_id IS NULL
          AND parent.business_unit IS NULL
          AND parent.tenant_id IS NOT DISTINCT FROM child.tenant_id
          AND parent.id <> child.id
        """


def backfill_scope_tree(conn: Any) -> None:
    """Fill ``kb_scope.parent_id`` for every BU scope lacking one (idempotent).

    The migration applies :data:`SCOPE_TREE_BACKFILL_SQL` ONCE, so scope rows
    inserted later (the eval harness seeds its catalogue after the schema is
    migrated) keep ``parent_id`` NULL and the ancestor-chain retrieval filter
    (``kb_topic_closure.retrieval_scope_ids``, R-3/TD-0476) can never reach a
    tenant-wide document. Re-running the same statement after such an insert is
    the canonical way to establish the tree — never a second copy of the SQL.
    """
    with conn.cursor() as cur:
        cur.execute(SCOPE_TREE_BACKFILL_SQL)


def _scope_alter_ddl() -> list[str]:
    return [
        "ALTER TABLE kb_scope ADD COLUMN IF NOT EXISTS parent_id BIGINT REFERENCES kb_scope(id)",
        "CREATE INDEX IF NOT EXISTS idx_kb_scope_parent "
        "ON kb_scope (parent_id) WHERE parent_id IS NOT NULL",
        # Option B (B 2026-10-11): display/lookup ONLY at the migration level —
        # the one-shot backfill below changes no production answer because prod
        # scopes exist before this runs. The statement is shared with
        # ``backfill_scope_tree`` so a later inserter reuses it verbatim.
        SCOPE_TREE_BACKFILL_SQL,
    ]


def _rls_ddl() -> list[str]:
    ddl: list[str] = []
    for table in ENTITY_RLS_TABLES:
        ddl += [f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY", f"""
        DO $$ BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_policies
                           WHERE tablename = '{table}' AND policyname = '{table}_tenant') THEN
                CREATE POLICY {table}_tenant ON {table}
                    USING (tenant_id = current_setting('app.tenant', true))
                    WITH CHECK (tenant_id = current_setting('app.tenant', true));
            END IF;
        END $$
        """]
    return ddl


def _seed(conn: Any) -> None:
    """Seed the entity-type vocab + the attribute registry. Idempotent."""
    with conn.cursor() as cur:
        for type_name, label in ENTITY_TYPE_SEED:
            cur.execute(
                "INSERT INTO kb_entity_type (type, label) VALUES (%s, %s) "
                "ON CONFLICT (type) DO NOTHING",
                (type_name, label),
            )
    conn.commit()
    # Registry seed is owned by attribute_registry (the single fixture authority,
    # shared with the normalize backfill) — same pattern as guard_tables → policy_store.
    from services.runtime.knowledge.attribute_registry import seed_registry

    seed_registry(conn)
    conn.commit()


def _rename_entity_types(conn: Any) -> None:
    """Move every entity of a renamed type to its new id. Idempotent, never deletes.

    ``kb_entity`` is UNIQUE on ``(tenant_id, type, name_folded)``, so an old-typed
    entity whose name already exists under the new type cannot simply change type:
    its aliases are folded into that survivor, every FK that points at it
    (``kb_relation`` subject/object, ``kb_fact.subject_entity_id``) is moved to the
    survivor, and it is archived. The rest change type in place (ids, and therefore
    every FK, unchanged). The old type row stays, ``deprecated`` (soft-delete: the
    archived duplicates still reference it). A second run matches nothing.
    """
    survivor = (
        "SELECT o.id AS old_id, n.id AS new_id FROM kb_entity o JOIN kb_entity n "
        "  ON n.tenant_id = o.tenant_id AND n.name_folded = o.name_folded "
        " AND n.type = %(new)s WHERE o.type = %(old)s"
    )
    with conn.cursor() as cur:
        for old, new in ENTITY_TYPE_RENAMES:
            p = {"old": old, "new": new}
            cur.execute(
                "UPDATE kb_entity n SET "
                "  aliases = ARRAY(SELECT DISTINCT a FROM unnest(n.aliases || o.aliases) a "
                "                  ORDER BY a), "
                "  aliases_folded = ARRAY(SELECT DISTINCT a FROM "
                "                  unnest(n.aliases_folded || o.aliases_folded) a ORDER BY a), "
                "  updated_at = NOW() "
                "FROM kb_entity o WHERE o.type = %(old)s AND n.type = %(new)s "
                "  AND n.tenant_id = o.tenant_id AND n.name_folded = o.name_folded "
                "  AND o.status <> 'archived' "
                "  AND NOT (o.aliases <@ n.aliases AND o.aliases_folded <@ n.aliases_folded)",
                p,
            )
            for table, column in (("kb_relation", "subject_entity_id"),
                                  ("kb_relation", "object_entity_id"),
                                  ("kb_fact", "subject_entity_id")):
                cur.execute(
                    f"UPDATE {table} t SET {column} = d.new_id FROM ({survivor}) d "
                    f"WHERE t.{column} = d.old_id",
                    p,
                )
            cur.execute(
                f"UPDATE kb_entity e SET status = 'archived', updated_at = NOW() "
                f"FROM ({survivor}) d WHERE e.id = d.old_id AND e.status <> 'archived'",
                p,
            )
            cur.execute(
                "UPDATE kb_entity o SET type = %(new)s, updated_at = NOW() "
                "WHERE o.type = %(old)s AND NOT EXISTS (SELECT 1 FROM kb_entity n "
                "  WHERE n.type = %(new)s AND n.tenant_id = o.tenant_id "
                "    AND n.name_folded = o.name_folded)",
                p,
            )
            cur.execute(
                "UPDATE kb_entity_type SET status = 'deprecated' "
                "WHERE type = %(old)s AND status <> 'deprecated'",
                p,
            )
    conn.commit()


def apply_postgres(conn: Any) -> None:
    """Apply the entity/relation layer. Idempotent — safe on every boot.

    Skips (with a warning) when the KB policy base is absent — the same graceful
    degrade ``knowledge_policy_kb`` applies when pgvector is unavailable.
    """
    if not _layer_base_present(conn):
        logger.warning(
            "kb_entity_layer: kb_fact/kb_scope or kb_unaccent missing (KB base not "
            "provisioned — pgvector unavailable?) — skipped")
        return
    with conn.cursor() as cur:
        for ddl in (*_entity_type_ddl(), *_entity_ddl(), *_attribute_registry_ddl(),
                    *_relation_ddl(), *_fact_alter_ddl(), *_scope_alter_ddl(), *_rls_ddl()):
            cur.execute(ddl)
    conn.commit()
    _seed(conn)
    _rename_entity_types(conn)


__all__ = [
    "ATTRIBUTE_VALUE_TYPES", "ENTITY_RLS_TABLES", "ENTITY_STATUSES", "ENTITY_TYPE_RENAMES",
    "NAME_FOLD_SQL",
    "ENTITY_TYPE_SEED",
    "RELATION_PREDICATES", "RELATION_STATUSES", "SCOPE_TREE_BACKFILL_SQL",
    "apply_postgres", "backfill_scope_tree",
]
