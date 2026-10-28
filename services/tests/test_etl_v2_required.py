"""kb-doc-faq-lifecycle v2 (D-17 / R-25) — a v2 row v3 refuses without a value v2 lacks.

v3 requires ``kb_category.owner_department_slug`` (CHECK
``kb_category_owner_department_chk``). B decided there is no KB data migration, so the
ETL rule is: carry the v2 department when it is there; otherwise SKIP the category with
everything that hangs off it (documents → sections / chunks / FAQs, unanswered,
messages …) and COUNT it as a report warning — never invent a department, never die on
a raw CHECK violation. Pinned here, each red when its mechanism is reverted:

(a) NULL / blank department ⇒ the category and its whole subtree are skipped, counted,
    reported as a warning; the pass PASSES, reconciles, and a re-run is a no-op
    (revert ``EntitySpec.required`` on ``kb_category`` ⇒ CheckViolation);
(b) a v2 table without the column ⇒ every category skipped, nothing invented;
(c) the dry run reports the same skips and writes nothing;
(d) a category WITH a department carries it (the mapping is real, not a default).
"""
from __future__ import annotations

import pathlib

import pytest

from services.runtime.etl_v2 import job
from services.runtime.etl_v2.plan import PLAN
from services.runtime.etl_v2.required import OWN_SUFFIX, affected_entities
from services.tests.test_etl_v2_kb_port import (  # noqa: F401 — pytest fixtures
    _dst,
    _dst_id,
    _one,
    _recon,
    _src,
    env,
    source,
)

_OWN = "owner_department_slug" + OWN_SUFFIX


def _entity(body, entity):
    return next(e for e in body["entities"] if e["entity"] == entity)


def _skipped(body, entity) -> dict[str, int]:
    return _entity(body, entity)["skipped_v3_requirement"]


def _set_department(env, category: int, value) -> None:
    with _src(env) as conn:
        conn.execute("UPDATE kb_category SET owner_department_slug = %s WHERE id = %s",
                     (value, category))
        conn.commit()


def _count(env, sql: str) -> int:
    with _dst(env) as conn:
        return _one(conn, sql)[0]


def test_the_plan_declares_the_requirement_and_its_subtree():
    specs = {s.entity: s for s in PLAN}
    assert "owner_department_slug" in specs["kb_category"].required
    affected = affected_entities(specs)
    for entity in ("kb_category", "kb_document", "kb_section", "kb_chunk", "kb_faq",
                   "kb_unanswered", "kb_message"):
        assert entity in affected, entity
    assert "tenants" not in affected


# ── (a) category without a department ────────────────────────────────────────


@pytest.mark.parametrize("value", [None, "   "])
def test_category_without_department_is_skipped_with_its_subtree(env, value):
    _set_department(env, 11, value)
    out = job.run()
    body = out.body
    assert body["verdict"]["ok"], body["verdict"]
    assert _skipped(body, "kb_category") == {_OWN: 1}
    assert _skipped(body, "kb_document") == {"category_id": 1}
    assert _skipped(body, "kb_chunk") == {"document_id": 2}
    assert sum(_skipped(body, "kb_faq").values()) == 1
    assert _skipped(body, "kb_unanswered") == {"category_id": 1}
    assert _skipped(body, "kb_message") == {"category_id": 1}
    # Nothing invented, nothing half-carried: no category, no orphaned document.
    assert _count(env, "SELECT count(*) FROM kb_category WHERE slug = 'leave-policy'") == 0
    assert _count(env, "SELECT count(*) FROM kb_document WHERE doc_code = 'HR-01'") == 0
    assert _count(env, "SELECT count(*) FROM kb_category "
                       "WHERE owner_department_slug IS NULL AND tenant_id = 'frt'") == 0
    # The reconciliation agrees with the writer (skipped rows are not a mismatch).
    for entity in ("kb_category", "kb_document", "kb_chunk", "kb_faq"):
        assert _recon(body, entity)["ok"], _recon(body, entity)
    text = pathlib.Path(out.markdown_path).read_text(encoding="utf-8")
    assert "v3 requires a value v2 does not hold" in text and "**kb_category**: 1" in text

    again = job.run().body
    assert again["verdict"]["ok"], again["verdict"]
    assert _entity(again, "kb_category")["inserted"] == 0
    assert _skipped(again, "kb_category") == {_OWN: 1}


# ── (b) the v2 table has no department column at all ─────────────────────────


def test_source_without_the_column_skips_every_category(env):
    with _src(env) as conn:
        conn.execute("ALTER TABLE kb_category DROP COLUMN owner_department_slug")
        conn.commit()
    body = job.run().body
    assert body["verdict"]["ok"], body["verdict"]
    assert _skipped(body, "kb_category") == {_OWN: 2}
    assert _skipped(body, "kb_document") == {"category_id": 1}
    assert _count(env, "SELECT count(*) FROM kb_category WHERE tenant_id = 'frt'") == 0


# ── (c) dry run ──────────────────────────────────────────────────────────────


def test_dry_run_reports_the_same_skips_and_writes_nothing(env):
    _set_department(env, 11, None)
    body = job.run(dry_run=True).body
    assert body["verdict"]["ok"], body["verdict"]
    assert _skipped(body, "kb_category") == {_OWN: 1}
    assert _skipped(body, "kb_document") == {"category_id": 1}
    assert _count(env, "SELECT count(*) FROM kb_document WHERE doc_code = 'HR-01'") == 0


# ── (d) the department is carried when v2 has it ─────────────────────────────


def test_category_with_department_carries_it(env):
    _set_department(env, 11, "finance")
    body = job.run().body
    assert body["verdict"]["ok"], body["verdict"]
    assert _skipped(body, "kb_category") == {}
    with _dst(env) as conn:
        assert _one(conn, "SELECT owner_department_slug FROM kb_category WHERE id = %s",
                    (_dst_id(env, "kb_category", 11),))[0] == "finance"
