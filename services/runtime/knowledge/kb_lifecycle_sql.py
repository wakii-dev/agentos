"""The ONE writer statement per soft-retirable KB link table (AD-S4-5).

The ETL soft-retires rows v2 no longer has (``status = 'archived'``). v3's own writers
upsert on the same natural key, so each upsert must RE-ACTIVATE a row the ETL archived;
a ``DO NOTHING`` would leave a freshly asserted scope link or conflict invisible. One
statement per table keeps every writer agreeing (rules §6.4 DRY).
"""
from __future__ import annotations

#: ``(subject_kind, subject_id, scope_id, tenant_id)`` — a scope link, re-activated.
UPSERT_APPLICABILITY = (
    "INSERT INTO kb_applicability (subject_kind, subject_id, scope_id, tenant_id) "
    "VALUES (%s, %s, %s, %s) "
    "ON CONFLICT (subject_kind, subject_id, scope_id) DO UPDATE SET status = 'active' "
    "WHERE kb_applicability.status <> 'active'"
)

#: ``(tenant_id, scope_id, attribute, subject_a, subject_b, kind, detail)`` → ``id``.
#: A re-detected conflict the ETL archived is OPEN again; open/resolved are kept.
UPSERT_CONFLICT = (
    "INSERT INTO kb_conflict (tenant_id, scope_id, attribute, subject_a, subject_b, "
    "    kind, detail) VALUES (%s, %s, %s, %s, %s, %s, %s) "
    "ON CONFLICT (tenant_id, attribute, subject_a, subject_b) DO UPDATE "
    "    SET detail = EXCLUDED.detail, kind = EXCLUDED.kind, "
    "        status = CASE kb_conflict.status WHEN 'archived' THEN 'open' "
    "                 ELSE kb_conflict.status END "
    "RETURNING id"
)

__all__ = ["UPSERT_APPLICABILITY", "UPSERT_CONFLICT"]
