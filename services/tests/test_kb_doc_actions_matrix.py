"""Spec kb-doc-faq-lifecycle R-4 / R-12 / R-20 (S4c-BE): the DOCUMENT buttons ARE the
endpoints — the document twin of ``test_kb_faq_actions_matrix``.

Table-driven over (caller × document state × action) on the real department rule, the
real lifecycle doors and the real HTTP surface:

* ``GET /kb/documents`` gives the caller's ``allowed_actions`` for the row, which must
  equal :data:`EXPECTED` (the rule table, written down once);
* the detail read carries the same verdict;
* every action is then really sent: an OFFERED action answers 2xx, a WITHHELD one is
  refused (4xx). Each parametrised case runs on its own per-test database clone.
"""
from __future__ import annotations

from datetime import timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api.auth import current_principal
from services.runtime.knowledge.doc_actions import DOC_ACTIONS
from services.tests._kb_doc_fixtures import TENANT, today
from services.tests._kb_identity import fake_idp, principal  # noqa: F401 - autouse
from services.tests.test_kb_doc_lifecycle import (  # noqa: F401 - `people` is a fixture
    ADMIN,
    AUTHOR,
    LEAD,
    OTHER_LEAD,
    faq,
    ingest,
    people,
    serving_doc,
    set_state,
    sql,
    version,
)
from services.tests.test_kb_doc_lifecycle_api import NEW_TEXT, temporal  # noqa: F401

CALLERS = {"author": (AUTHOR, "kb.author"), "lead": (LEAD, "kb.lead"),
           "other_lead": (OTHER_LEAD, "kb.lead"), "admin": (ADMIN, "platform.admin")}

_OCR = ["dates", "ocr_approve", "ocr_reject", "ocr_edit"]
_OPEN_L2 = ["dates", "remove", "reupload"]
#: The rule table (UC3–UC6, UC8, UC11–UC13, BR-04/07/13/18, D-15) as data. Missing
#: (caller, state) ⇒ no action (other department, platform admin, terminal states).
EXPECTED: dict[tuple[str, str], list[str]] = {
    ("author", "effective"): ["dates", "add_faq"],
    ("lead", "effective"): [*_OPEN_L2, "add_faq"],
    ("author", "pending"): ["dates", "add_faq"],
    ("lead", "pending"): [*_OPEN_L2, "add_faq"],
    ("author", "serving"): ["add_faq"],
    ("lead", "serving"): ["dates", "remove", "add_faq"],
    ("author", "ocr"): _OCR,
    ("lead", "ocr"): ["dates", "remove", "reupload", "ocr_approve", "ocr_reject",
                      "ocr_edit"],
    ("author", "ocr_expired"): ["dates", "ocr_reject", "ocr_edit"],
    ("lead", "ocr_expired"): ["dates", "remove", "reupload", "ocr_reject", "ocr_edit"],
    ("author", "replacement_ready"): ["dates", "add_faq"],
    ("lead", "replacement_ready"): [*_OPEN_L2, "replacement_confirm",
                                    "replacement_reject", "add_faq"],
    ("author", "replacement_waiting"): ["dates", "add_faq"],
    ("lead", "replacement_waiting"): [*_OPEN_L2, "replacement_reject", "add_faq"],
    ("author", "failed_own"): ["dates", "remove"],
    ("lead", "failed_own"): _OPEN_L2,
    ("author", "legacy"): ["add_faq"],
    ("lead", "legacy"): ["add_faq"],
}
STATES = ("effective", "pending", "serving", "ocr", "ocr_expired", "replacement_ready",
          "replacement_waiting", "failed_own", "removed", "legacy")


def client_for(user: str, *roles: str) -> TestClient:
    from services.api import routes_kb_admin, routes_kb_faq

    app = FastAPI()
    app.include_router(routes_kb_faq.router)
    app.include_router(routes_kb_admin.router)
    app.dependency_overrides[current_principal] = lambda: principal(user, roles, TENANT)
    return TestClient(app, raise_server_exceptions=False)


def prepare(state: str) -> int:
    """A document of the ``hr`` department in ``state`` (real doors, a few forced cols)."""
    if state == "effective":
        return ingest()
    if state == "pending":
        return ingest(effective_from=today() + timedelta(days=3))
    if state == "serving":
        return serving_doc()[0]
    if state in ("ocr", "ocr_expired"):
        document_id = ingest(ocr=True, effective_to=today() + timedelta(days=5))
        if state == "ocr_expired":
            sql("UPDATE kb_document SET effective_to = %s WHERE id = %s",
                (today(), document_id))
        return document_id
    if state in ("replacement_ready", "replacement_waiting"):
        old, _ = serving_doc()
        new = ingest(supersedes_id=old)
        if state == "replacement_ready":
            faq(new)
        return new
    if state == "failed_own":
        document_id = ingest()
        sql("UPDATE kb_document SET status = 'failed' WHERE id = %s", (document_id,))
        return document_id
    if state == "removed":
        document_id = ingest()
        set_state(document_id, "removed")
        return document_id
    return ingest(uploader=None)   # legacy: pre-lifecycle


def send(client: TestClient, document_id: int, action: str):
    rv = version(document_id)
    base = f"/kb/documents/{document_id}"
    if action == "dates":
        return client.patch(f"{base}/dates", json={
            "effective_to": (today() + timedelta(days=60)).isoformat(), "row_version": rv})
    if action == "remove":
        return client.post(f"{base}/remove", json={"reason": "hết áp dụng", "row_version": rv})
    if action == "reupload":   # the preview runs every precondition of the door
        return client.post(f"{base}/reupload", data={"row_version": str(rv)})
    if action == "replacement_confirm":
        return client.post(f"{base}/replacement/confirm", json={"row_version": rv})
    if action == "replacement_reject":
        return client.post(f"{base}/replacement/reject",
                           json={"reason": "sai văn bản", "row_version": rv})
    if action in ("ocr_approve", "ocr_reject"):
        return client.post(f"{base}/ocr-review", json={
            "decision": "ready" if action == "ocr_approve" else "archived",
            "row_version": rv})
    if action == "ocr_edit":
        return client.patch(f"{base}/ocr-text", json={"text": NEW_TEXT, "row_version": rv})
    return client.post("/kb/faq", json={            # add_faq
        "question": "Nghỉ phép năm được bao nhiêu ngày?",
        "answer": "Nhân viên được nghỉ 12 ngày phép mỗi năm.",
        "source_document_id": document_id})


@pytest.mark.parametrize("action", DOC_ACTIONS)
@pytest.mark.parametrize("state", STATES)
@pytest.mark.parametrize("caller", sorted(CALLERS))
def test_an_offered_document_action_is_accepted_and_a_withheld_one_refused(
        people, temporal, caller, state, action):  # noqa: F811
    document_id = prepare(state)
    client = client_for(*CALLERS[caller])
    listed = client.get("/kb/documents", params={"q": str(document_id)})
    assert listed.status_code == 200, listed.text
    row = next(r for r in listed.json()["documents"] if r["id"] == document_id)
    expected = EXPECTED.get((caller, state), [])
    assert row["allowed_actions"] == expected, (caller, state)
    detail = client.get(f"/kb/documents/{document_id}")
    assert detail.json()["allowed_actions"] == expected, "detail = list verdict"
    res = send(client, document_id, action)
    if action in expected:
        assert 200 <= res.status_code < 300, f"{caller}/{state}/{action} offered: {res.text}"
    else:
        assert 400 <= res.status_code < 500, (
            f"{caller}/{state}/{action} withheld but {res.status_code}: {res.text}")
