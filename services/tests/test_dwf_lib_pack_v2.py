"""Factory T-1 (loader) / registry T-2 — pack v2 through the ONE loader.

``workflows[]`` in one transaction, ``intent_labels`` read, authored intent
examples written (origin seed, source_ref pack:<id>), ``owner_sub`` stamped, and
the shapes the loader refuses loudly. Real PostgreSQL.
"""
from __future__ import annotations

import pytest

from services.runtime.workforce_seed import PackValidationError, seed_worker_pack
from services.tests._dwf_lib_support import (  # noqa: F401 — store is a fixture
    EXAMPLES, NEGATIVES, TENANT, fetch, install_library, store,
    worker_pack_v2,
)


@pytest.fixture
def library(store):
    install_library(store)
    return store


def test_every_workflow_of_a_v2_pack_installs_and_is_published(library):
    summary = seed_worker_pack(library, worker_pack_v2(), tenant_id=TENANT)
    assert summary["workflow_ids"] == ["wf_dwf_lib_main", "wf_dwf_lib_second"]
    assert summary["published"] == summary["workflow_ids"]
    assert summary["unpublished"] == {}
    rows = fetch(library, "SELECT id, status, current_version_id FROM workflows "
                          "WHERE worker_id = %s ORDER BY id", ("wk_dwf_lib_demo",))
    assert [(r["id"], r["status"]) for r in rows] == [
        ("wf_dwf_lib_main", "published"), ("wf_dwf_lib_second", "published")]
    assert all(r["current_version_id"] for r in rows)


def test_the_pack_owner_sub_lands_on_the_worker(library):
    seed_worker_pack(library, worker_pack_v2(), tenant_id=TENANT)
    row = fetch(library, "SELECT owner_sub FROM workers WHERE worker_id=%s",
                ("wk_dwf_lib_demo",))[0]
    assert row["owner_sub"] == "owner.sub-0001"


def test_a_failing_second_workflow_rolls_back_the_whole_pack(library):
    pack = worker_pack_v2()
    pack["workflows"][1]["definition"]["steps"][0]["params"] = {"nope": "x"}
    with pytest.raises(PackValidationError):
        seed_worker_pack(library, pack, tenant_id=TENANT)
    assert fetch(library, "SELECT id FROM workflows WHERE worker_id=%s",
                 ("wk_dwf_lib_demo",)) == []


def test_authored_examples_are_written_and_an_edited_phrase_is_replaced(library):
    seed_worker_pack(library, worker_pack_v2(), tenant_id=TENANT)
    sql = ("SELECT text, origin FROM intent_example WHERE tenant_id=%s AND label=%s "
           "AND source_ref=%s ORDER BY text")
    args = (TENANT, "workflow:wf_dwf_lib_main", "pack:dwf-lib-demo")
    rows = fetch(library, sql, args)
    assert sorted(r["text"] for r in rows) == sorted(EXAMPLES)
    assert {r["origin"] for r in rows} == {"seed"}
    edited = worker_pack_v2()
    edited["workflows"][0]["intent"]["examples"] = EXAMPLES[1:] + ["một câu mới hoàn toàn"]
    seed_worker_pack(library, edited, tenant_id=TENANT)
    texts = {r["text"] for r in fetch(library, sql, args)}
    assert EXAMPLES[0] not in texts and "một câu mới hoàn toàn" in texts


def test_negative_examples_never_become_examples(library):
    seed_worker_pack(library, worker_pack_v2(), tenant_id=TENANT)
    rows = fetch(library, "SELECT 1 FROM intent_example WHERE text = ANY(%s)",
                 (NEGATIVES,))
    assert rows == []


def test_a_published_workflow_has_generated_examples(library):
    """Registry R-2: published ⇒ the corpus can route to it."""
    seed_worker_pack(library, worker_pack_v2(), tenant_id=TENANT)
    rows = fetch(library, "SELECT COUNT(*) AS n FROM intent_example WHERE tenant_id=%s "
                          "AND label=%s AND origin='generated'",
                 (TENANT, "workflow:wf_dwf_lib_second"))
    assert rows[0]["n"] > 0


def test_an_intent_label_outside_the_pack_is_refused(library):
    pack = worker_pack_v2()
    pack["intent_labels"].append("workflow:wf_someone_else")
    with pytest.raises(PackValidationError, match="does not name a workflow"):
        seed_worker_pack(library, pack, tenant_id=TENANT)


def test_workflow_and_workflows_together_are_refused(library):
    pack = worker_pack_v2()
    pack["workflow"] = pack["workflows"][0]
    with pytest.raises(PackValidationError, match="not both"):
        seed_worker_pack(library, pack, tenant_id=TENANT)


def test_an_unknown_trigger_kind_is_refused(library):
    pack = worker_pack_v2()
    pack["workflows"][0]["triggers"] = [{"kind": "webhook"}]
    with pytest.raises(PackValidationError, match="trigger kind"):
        seed_worker_pack(library, pack, tenant_id=TENANT)


def test_a_declared_tested_workflow_is_not_promoted(library):
    pack = worker_pack_v2()
    pack["workflows"][1]["status"] = "tested"
    summary = seed_worker_pack(library, pack, tenant_id=TENANT)
    assert summary["published"] == ["wf_dwf_lib_main"]
    assert fetch(library, "SELECT status FROM workflows WHERE id=%s",
                 ("wf_dwf_lib_second",))[0]["status"] == "tested"
