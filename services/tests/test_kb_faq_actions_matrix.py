"""Spec kb-doc-faq-lifecycle R-12 / R-25 (S3-H): the FAQ buttons ARE the endpoints.

Table-driven over (caller × FAQ state × action) on the real 2-level chain, the real
department rule and the real HTTP surface:

* ``GET /kb/faq`` gives the caller's ``allowed_actions`` for the row, which must equal
  :data:`EXPECTED` (the rule table of the spec, written down once);
* every action is then really sent: an OFFERED action answers 200, a WITHHELD one is
  refused (4xx) — so a button can never lead to a refusal and no permitted move is
  hidden. Each parametrised case runs on its own per-test database clone.
"""
from __future__ import annotations

import pytest

from services.api._kb_db import kb_connection
from services.runtime.knowledge import faq_approval, faq_delete, faq_store
from services.runtime.knowledge.faq_lifecycle_store import set_lifecycle_fields
from services.runtime.migrations._kb_vocab import ORIGIN_LEAD

from ._kb_identity import claims, fake_idp  # noqa: F401 - autouse fixture
from .test_kb_faq_approval import TENANT, seeded  # noqa: F401 - `seeded` is a fixture
from .test_kb_faq_governance import BAD, GOOD, _client, _department, _member, _row

AUTHOR = ("an", "kb.author")
LEAD = ("binh", "kb.lead")
OTHER_LEAD = ("chi", "kb.lead")          # a lead of ANOTHER department
ADMIN = ("root", "platform.admin")       # platform admin, member of nothing
CALLERS = {"author": AUTHOR, "lead": LEAD, "other_lead": OTHER_LEAD, "admin": ADMIN}

#: The spec's rule table (R-3, R-4, R-7, R-8, BR-04, D-4, D-14, D-15) as data.
_L2_PENDING = ["edit", "approve", "override_gate", "cancel"]
_L2_PUBLISHED = ["edit", "override_gate", "remove"]
EXPECTED: dict[tuple[str, str], list[str]] = {
    ("author", "mo"): ["edit", "approve", "cancel"],
    ("lead", "mo"): _L2_PENDING,
    ("author", "mo_locked"): [],            # owner-lock: level 2 only
    ("lead", "mo_locked"): _L2_PENDING,
    ("author", "cho_duyet"): [],
    ("lead", "cho_duyet"): _L2_PENDING,
    ("author", "da_duyet"): [],
    ("lead", "da_duyet"): _L2_PUBLISHED,
    # spec v2 R-34 / D-20: under a chain the historical doors (restore, acknowledge…)
    # are never offered and answer 409 — a lifecycle FAQ is edited or removed.
    ("lead", "needs_review"): _L2_PUBLISHED,
    ("lead", "pre_retracted"): [],           # a pre-lifecycle retraction (no code)
}
STATES = ("mo", "mo_locked", "cho_duyet", "da_duyet", "needs_review", "pre_retracted",
          "huy", "da_go")
ACTIONS = ("edit", "approve", "cancel", "remove", "restore", "acknowledge", "override_gate")


def _expected(caller: str, state: str) -> list[str]:
    return EXPECTED.get((caller, state), [])


def _engine(fn, *args, **kwargs):
    if "actor" in kwargs and isinstance(kwargs.get("roles"), (list, tuple)):
        kwargs["roles"] = claims(kwargs["actor"], *kwargs["roles"])   # the actor's token
    with kb_connection() as conn:
        out = fn(conn, TENANT, *args, **kwargs)
        conn.commit()
    return out


def _prepare(seeded: dict, state: str) -> int:  # noqa: F811
    """Put ``faq_ids[0]`` into ``state`` through the real engine (not raw SQL)."""
    from services.api import _kb_faq_db

    faq_id = seeded["faq_ids"][0]
    _department(seeded["document_id"], "hr")
    _member("an", "hr", "kb.author")
    _member("binh", "hr", "kb.lead")
    _member("chi", "finance", "kb.lead")
    if state == "mo_locked":
        _engine(set_lifecycle_fields, faq_id, origin_kind=ORIGIN_LEAD)
    if state in ("cho_duyet", "da_duyet", "needs_review", "pre_retracted", "da_go"):
        _engine(faq_approval.approve, faq_id, actor="an", roles=("kb.author",))
    if state in ("da_duyet", "needs_review", "pre_retracted", "da_go"):
        _engine(faq_approval.approve, faq_id, actor="binh", roles=("kb.lead",))
    if state == "needs_review":
        _engine(faq_store.update_faq, faq_id, needs_review=True,
                needs_review_reason="source_changed")
    if state == "pre_retracted":     # the internal soft retract leaves no removal code
        _engine(_kb_faq_db.retract, faq_id, actor="system", reason="nguồn đổi")
    if state == "huy":
        _engine(faq_delete.cancel_faq, faq_id, actor="an", roles=("kb.author",),
                reason_code="THIEU_Y")
    if state == "da_go":
        _engine(faq_delete.remove_faq, faq_id, actor="binh", roles=("kb.lead",),
                reason="hết áp dụng")
    return faq_id


def _send(client, faq_id: int, action: str, status: str):
    version = {"row_version": _row(faq_id)["row_version"]}
    published = status == "published"
    if action == "edit":
        return client.patch(f"/kb/faq/{faq_id}", json={**version, "answer": GOOD})
    if action == "override_gate":
        override = {"override_gate": True, "override_reason": "OCR sai số"}
        if published:
            return client.patch(f"/kb/faq/{faq_id}",
                                json={**version, **override, "answer": BAD})
        return client.post(f"/kb/approval/faq/{faq_id}/approve", json={**version, **override})
    if action == "approve":
        return client.post(f"/kb/approval/faq/{faq_id}/approve", json=version)
    if action == "cancel":
        return client.post(f"/kb/faq/{faq_id}/cancel",
                           json={**version, "reason_code": "THIEU_Y"})
    if action == "remove":
        return client.post(f"/kb/faq/{faq_id}/remove", json={**version, "reason": "hết hạn"})
    return client.post(f"/kb/faq/{faq_id}/{action}", json=version)   # restore · acknowledge


@pytest.mark.parametrize("action", ACTIONS)
@pytest.mark.parametrize("state", STATES)
@pytest.mark.parametrize("caller", sorted(CALLERS))
def test_an_offered_action_is_accepted_and_a_withheld_one_refused(
        seeded, caller, state, action):  # noqa: F811
    faq_id = _prepare(seeded, state)
    user, role = CALLERS[caller]
    client = _client(role, user=user)
    listed = client.get("/kb/faq", params={"q": str(faq_id)})
    assert listed.status_code == 200, listed.text
    row = next(r for r in listed.json()["faq"] if r["id"] == faq_id)
    assert row["allowed_actions"] == _expected(caller, state), (caller, state)
    assert row["row_version"] == _row(faq_id)["row_version"], "the list carries the version"

    res = _send(client, faq_id, action, str(row["status"]))
    if action in row["allowed_actions"]:
        assert res.status_code == 200, f"{caller}/{state}/{action} offered but: {res.text}"
    else:
        assert 400 <= res.status_code < 500, f"{caller}/{state}/{action} withheld but 2xx"


def test_the_approval_queue_rows_carry_the_same_verdict(seeded):  # noqa: F811
    faq_id = _prepare(seeded, "mo")
    res = _client("kb.author", user="an").get("/kb/approval/queue",
                                              params={"stage": "author-review"})
    assert res.status_code == 200, res.text
    row = next(r for r in res.json()["faq"] if r["id"] == faq_id)
    assert row["allowed_actions"] == EXPECTED[("author", "mo")]
    assert row["row_version"] >= 1


def test_a_write_without_row_version_is_422_in_the_shared_envelope(seeded):  # noqa: F811
    faq_id = _prepare(seeded, "mo")
    lead = _client("kb.lead", user="binh")
    for method, path, body in (
            ("patch", f"/kb/faq/{faq_id}", {"answer": GOOD}),
            ("post", f"/kb/approval/faq/{faq_id}/approve", {}),
            ("post", f"/kb/approval/faq/{faq_id}/reject", {"reason_code": "THIEU_Y"}),
            ("post", f"/kb/approval/faq/{faq_id}/submit", {}),
            ("post", f"/kb/faq/{faq_id}/retract", {"reason": "x"}),
            ("post", f"/kb/faq/{faq_id}/restore", {}),
            ("post", f"/kb/faq/{faq_id}/acknowledge", {}),
            ("post", f"/kb/faq/{faq_id}/request-changes", {"note": "x"}),
            ("post", f"/kb/faq/{faq_id}/cancel", {"reason_code": "THIEU_Y"}),
            ("post", f"/kb/faq/{faq_id}/remove", {"reason": "x"}),
            ("post", f"/kb/approval/documents/{seeded['document_id']}/approve", {})):
        res = getattr(lead, method)(path, json=body)
        assert res.status_code == 422, (path, res.text)
        detail = res.json()["detail"]
        assert detail["error"] == "VALIDATION_ERROR" and detail["message_vi"], path
        assert set(detail["fields"]) & {"row_version", "row_versions"}, path
    assert _row(faq_id)["status"] == "candidate", "a refused write must not move the row"
