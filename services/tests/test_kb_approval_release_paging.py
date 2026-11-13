"""T-22 review — the approval queue reads every row of a step, and a per-document
release moves every waiting question.

* ``approve_document`` read the waiting rows ONCE with the store's 500-row cap, so a
  bigger document was released in part — exactly what its docstring promises cannot
  happen. It now drains the step page by page inside the one transaction. Red when
  it goes back to a single read (the page size is shrunk to 1 here to prove it).
* the queue read (``pending_for_stage``) and the ``pending_total`` badge filtered on
  the WINNING row id only, so FAQ still waiting on a superseded row of the same step
  (``Stage.alias_ids``) vanished from the queue. Red when ``stage.ids`` goes back to
  ``stage.id``.
"""
from __future__ import annotations

from services.api._kb_db import kb_connection
from services.runtime.knowledge import faq_approval, faq_store

from .test_kb_faq_approval import (  # noqa: F401 - `seeded` is a fixture
    LEAD, OPERATOR, TENANT, _advance_once, _as, _chain, _client, _faq, _override_stage,
    seeded,
)


def test_a_document_release_moves_every_question_even_past_one_page(
        seeded, monkeypatch):  # noqa: F811
    """The tenant makes its final step a per-document release (granularity is DATA)."""
    _override_stage("lead-review", granularity="per_document")
    faq_ids = seeded["faq_ids"]
    assert len(faq_ids) >= 2, "the fixture must yield several questions for one document"
    for faq_id in faq_ids:
        _advance_once(faq_id)
    real = faq_store.list_faq
    monkeypatch.setattr(faq_store, "list_faq",
                        lambda *a, **k: real(*a, **{**k, "limit": 1}))

    with kb_connection() as conn:
        result = faq_approval.approve_document(
            conn, TENANT, seeded["document_id"], actor="lead", roles=_as(LEAD),
            stage_key="lead-review")
        conn.commit()

    assert sorted(result["published_faq_ids"]) == sorted(faq_ids)
    assert all(_faq(i)["status"] == faq_store.STATUS_PUBLISHED for i in faq_ids)


def test_rows_waiting_on_a_superseded_row_of_the_step_stay_in_its_queue(seeded):  # noqa: F811
    faq_id = seeded["faq_ids"][0]
    floor_first = _chain()[0]
    assert _faq(faq_id)["approval_stage_id"] == floor_first.id

    # The tenant overrides the first step: a NEW row wins, the floor row is its alias.
    _override_stage(floor_first.stage_key, can_edit=False)
    step = _chain()[0]
    assert step.id != floor_first.id and floor_first.id in step.alias_ids

    with kb_connection() as conn:
        waiting = faq_approval.pending_for_stage(conn, TENANT, step)
    assert faq_id in [int(r["id"]) for r in waiting]

    res = _client(OPERATOR).get("/kb/approval/chain")
    assert res.status_code == 200, res.text
    first = next(s for s in res.json()["stages"] if s["stage_key"] == step.stage_key)
    assert first["pending_total"] == len(seeded["faq_ids"])
