"""#2778 (HR feedback 3.3): the end date of a document a replacement took over.

* Cutover closes the old document the day its successor takes over (``effective_to`` is
  the first day not in force, BR-07) — unless it already ended earlier.
* A "Bị thay thế" document accepts ONE edit: its end date, by Cấp 2, a past date allowed,
  after its own effective date and not after its successor's. Nothing else moves: the
  state stays terminal, nothing is served or cascaded.
* An OPEN document keeps BR-07 (end date after today), and other terminal states still
  refuse every edit.

Real engine + per-test Postgres clone (``test_kb_doc_lifecycle`` fixtures).
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from services.runtime.knowledge import doc_actions, doc_lifecycle as lc
from services.runtime.knowledge import doc_lifecycle_actions as act
from services.tests._kb_doc_fixtures import TENANT, today
from services.tests.test_kb_doc_lifecycle import (  # noqa: F401 - `people` is a fixture
    AUTHOR,
    AUTHOR_ROLES,
    LEAD,
    LEAD_ROLES,
    doc,
    ingest,
    people,
    run,
    serving_doc,
    set_state,
    sql,
    version,
)
from services.tests.test_kb_doc_lifecycle_replacement import _confirm, _ready_replacement


def _edit(document_id: int, *, user: str = LEAD, roles=None, **dates) -> dict:
    return run(
        act.edit_dates,
        TENANT,
        document_id,
        actor=user,
        roles=roles or LEAD_ROLES,
        row_version=version(document_id),
        **dates,
    )


def _replaced(*, successor_from=None) -> tuple[int, int]:
    """An old document cut over by a confirmed replacement starting ``successor_from``."""
    old, _ = serving_doc(effective_from=today() - timedelta(days=60))
    new, _ = _ready_replacement(old, effective_from=successor_from or today() - timedelta(days=5))
    assert _confirm(new)["outcome"] == "cut_over"
    return old, new


def test_cutover_closes_the_old_document_the_day_its_successor_starts(people):
    old, new = _replaced()
    row = doc(old)
    assert row["lifecycle_status"] == "superseded"
    assert row["effective_to"] == doc(new)["effective_from"]


def test_cutover_keeps_an_earlier_end_date(people):
    old = ingest(
        effective_from=today() - timedelta(days=60), effective_to=today() + timedelta(days=3)
    )
    new, _ = _ready_replacement(old, effective_from=today() + timedelta(days=10))
    assert _confirm(new)["outcome"] == "cut_over", "old is not serving: cut at once"
    row = doc(old)
    assert (row["lifecycle_status"], row["effective_to"]) == (
        "superseded",
        today() + timedelta(days=3),
    )


def test_a_deferred_cutover_writes_the_end_date_too(people):
    old, _ = serving_doc(effective_from=today() - timedelta(days=60))
    new, _ = _ready_replacement(old, effective_from=today() + timedelta(days=2))
    assert _confirm(new)["outcome"] == "deferred"
    assert doc(old)["effective_to"] is None, "nothing moves while deferred"
    run(lc.apply_dates, TENANT, today() + timedelta(days=2))
    row = doc(old)
    assert (row["lifecycle_status"], row["effective_to"]) == (
        "superseded",
        today() + timedelta(days=2),
    )


def test_hr_backdates_the_end_of_a_replaced_document(people):
    old, new = _replaced(successor_from=today() - timedelta(days=5))
    before = doc(old)
    past = today() - timedelta(days=20)
    out = _edit(old, effective_to=past)
    assert out["transition"] is None
    after = doc(old)
    assert (after["lifecycle_status"], after["effective_to"]) == ("superseded", past)
    assert after["effective_from"] == before["effective_from"]
    assert after["row_version"] == before["row_version"] + 1
    assert doc(new)["serving"] is True, "the successor is untouched"


@pytest.mark.parametrize(
    "change,fragment",
    [
        ({"effective_to_days": -4}, "không được sau ngày hiệu lực của văn bản thay thế"),
        ({"effective_to_days": -60}, "phải sau ngày hiệu lực"),
        ({"clear_effective_to": True}, "không bỏ trống"),
        ({"effective_from_days": -50}, "chỉ sửa được ngày hết hiệu lực"),
    ],
)
def test_a_replaced_documents_end_date_is_bounded(people, change, fragment):
    old, _ = _replaced(successor_from=today() - timedelta(days=5))
    kwargs = {}
    if "effective_to_days" in change:
        kwargs["effective_to"] = today() + timedelta(days=change["effective_to_days"])
    if "effective_from_days" in change:
        kwargs["effective_from"] = today() + timedelta(days=change["effective_from_days"])
    if change.get("clear_effective_to"):
        kwargs["clear_effective_to"] = True
    with pytest.raises(ValueError, match=fragment):
        _edit(old, **kwargs)


def test_the_successors_start_day_itself_is_accepted(people):
    old, new = _replaced(successor_from=today() - timedelta(days=5))
    _edit(old, effective_to=today() - timedelta(days=10))
    _edit(old, effective_to=doc(new)["effective_from"])
    assert doc(old)["effective_to"] == doc(new)["effective_from"]


def test_only_the_lead_edits_a_replaced_document_and_the_button_says_so(people):
    old, _ = _replaced()
    with pytest.raises(PermissionError):
        _edit(old, user=AUTHOR, roles=AUTHOR_ROLES, effective_to=today() - timedelta(days=9))
    row = {**doc(old), "id": old}
    kw = {"actor": LEAD, "today": today(), "faq_active": 0, "faq_approved": 0, "may_add_faq": False}
    assert "dates" in doc_actions.allowed_actions(row, level=2, **kw)
    assert "dates" not in doc_actions.allowed_actions(row, level=1, **kw)
    assert doc_actions.allowed_actions(row, level=2, **kw) == ["dates"]


@pytest.mark.parametrize("state", ["expired", "removed"])
def test_other_terminal_states_still_refuse_every_edit(people, state):
    ended = ingest(effective_from=today() - timedelta(days=60))
    set_state(ended, state)
    with pytest.raises(lc.InvalidTransition) as err:
        _edit(ended, effective_to=today() - timedelta(days=9))
    assert err.value.code == "DOCUMENT_TERMINAL"


def test_an_open_document_still_refuses_a_past_end_date(people):
    open_doc, _ = serving_doc()
    with pytest.raises(ValueError, match="phải sau hôm nay"):
        _edit(open_doc, effective_to=today() - timedelta(days=1))


def _journal(document_id: int) -> list[dict]:
    return sql(
        "SELECT reason_code, detail FROM kb_gate_log WHERE document_id = %s "
        "AND subject_kind = 'document' ORDER BY id",
        (document_id,),
    )


def test_the_edit_is_journalled(people):
    old, _ = _replaced()
    before = len(_journal(old))
    past = today() - timedelta(days=9)
    _edit(old, effective_to=past)
    added = _journal(old)[before:]
    assert len(added) == 1, added
    assert past.isoformat() in str(added[0]["detail"]), added


def test_the_http_door_backdates_for_the_lead_and_refuses_level_one(people):
    from services.tests.test_kb_doc_lifecycle_api import _err, author, lead

    old, _ = _replaced(successor_from=today() - timedelta(days=5))
    past = (today() - timedelta(days=20)).isoformat()
    refused = author().patch(
        f"/kb/documents/{old}/dates", json={"effective_to": past, "row_version": version(old)}
    )
    assert refused.status_code == 403, refused.text
    ok = lead().patch(
        f"/kb/documents/{old}/dates", json={"effective_to": past, "row_version": version(old)}
    )
    assert ok.status_code == 200, ok.text
    body = ok.json()["document"]
    assert (body["lifecycle_status"], body["effective_to"]) == ("superseded", past)
    late = lead().patch(
        f"/kb/documents/{old}/dates",
        json={"effective_to": today().isoformat(), "row_version": version(old)},
    )
    assert late.status_code == 422 and _err(late) == "VALIDATION_ERROR", late.text


def test_moving_the_successors_date_moves_the_replaced_documents_end(people):
    old, new = _replaced(successor_from=today() - timedelta(days=5))
    before, journalled = doc(old), len(_journal(old))
    moved = today() - timedelta(days=3)
    _edit(new, effective_from=moved)
    after = doc(old)
    assert (after["lifecycle_status"], after["effective_to"]) == ("superseded", moved)
    assert after["row_version"] == before["row_version"] + 1, "a stale screen gets 409"
    added = _journal(old)[journalled:]
    assert len(added) == 1 and added[0]["reason_code"] == "document_dates_edited", added
    assert moved.isoformat() in str(added[0]["detail"]), added


def test_a_successor_date_before_the_old_documents_start_is_refused(people):
    old, new = _replaced(successor_from=today() - timedelta(days=5))
    with pytest.raises(ValueError, match="phải sau ngày hiệu lực"):
        _edit(new, effective_from=today() - timedelta(days=61))
    assert doc(old)["effective_to"] == today() - timedelta(days=5), "rolled back"
    assert doc(new)["effective_from"] == today() - timedelta(days=5)


def test_an_end_date_set_earlier_on_purpose_stays_when_the_successor_moves(people):
    old, new = _replaced(successor_from=today() - timedelta(days=5))
    _edit(old, effective_to=today() - timedelta(days=20))
    _edit(new, effective_from=today() - timedelta(days=3))
    assert doc(old)["effective_to"] == today() - timedelta(days=20)


def test_level_one_cannot_move_a_replaced_documents_end_through_its_successor(people):
    old = ingest(effective_from=today() - timedelta(days=60))
    new, _ = _ready_replacement(old, effective_from=today() + timedelta(days=10))
    assert _confirm(new)["outcome"] == "cut_over", "old is not serving: cut at once"
    assert doc(old)["effective_to"] == today() + timedelta(days=10)
    with pytest.raises(PermissionError):
        _edit(new, user=AUTHOR, roles=AUTHOR_ROLES, effective_from=today() + timedelta(days=12))
    assert doc(old)["effective_to"] == today() + timedelta(days=10)
    assert doc(new)["effective_from"] == today() + timedelta(days=10), "rolled back"
