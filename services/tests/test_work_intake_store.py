"""Spec work-intake T-9 — ``work_intake.store`` + ``lifecycle`` on real PostgreSQL.

Each rule below is red when removed:

* the ONE read rule ``store._load``: owner; teacher / PIC of the SAME tenant (read only);
  manage / view_all any tenant (+ ``work_intake.viewed_cross_tenant``); anyone else 404;
* PIC / teacher cannot write: owner doors, reply and PATCH all 404 for them;
* ``revision`` (409 on a stale ``expected_revision``; every row write bumps it);
* redaction before storage (contacts masked, names / systems kept) and fail-closed 503;
* the submit gate: checklist + required 6 RÕ + ``pii_attested`` (422 naming what is
  missing), a duplicate check for the CURRENT input (re-run when stale), and its answer
  when it needs one (409) — ``unavailable`` needs ``proceed_different``;
* the duplicate card: ``use_existing`` ⇒ withdrawn, ``merge_into`` ⇒ duplicate + "+1"
  on the target; wrong ``check_id`` ⇒ 409;
* transitions through the one table (illegal 409; approve needs a lane; need_info /
  rejected need a reason; a never-submitted ticket is not the team's);
* ``need_info`` (D25): only the owner edits, re-asks (status kept), answers the card and
  resubmits (→ ``triaging``, same code); a reply is a message and never moves (D29); files
  may be removed there (D30) but the mode may not change;
* links: contacts redacted in any encoding (D20/D27), the authority kept, a zone-id host
  422, secret-named parameter values masked (D24/D28);
* adding a file clears ``pii_attested`` (D31); adding / removing bumps ``revision``, so a
  stale ``PUT /story`` cannot restore the attestation (D34, review N-1);
* files: type policy, step / ticket caps (413), step_key + link rules, orphans counted;
* lists: "mine" keyset without repeat; manage = submitted only, ``dup`` / ``q`` filters.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

import services.runtime.work_intake as wi
from services.runtime.object_attachments.files import AttachmentArea, IncomingFile
from services.runtime.work_intake import attachments as at
from services.runtime.work_intake import examples as wi_examples
from services.runtime.work_intake import lifecycle as lc
from services.runtime.work_intake import listing
from services.runtime.work_intake import store as st

EX = wi_examples.load()["examples"][0]
T1, T2 = "t_wi_store_a", "t_wi_store_b"
ALICE = st.Viewer(sub="alice", tenant_id=T1)
BOB = st.Viewer(sub="bob", tenant_id=T1)
PIC_T1 = st.Viewer(sub="pic.user", tenant_id=T1)
PIC_T2 = st.Viewer(sub="pic.user", tenant_id=T2)
# The admin default: both keys (the team before D44 read every ticket with manage alone).
TEAM = st.Viewer(sub="lead.ai", tenant_id=T2, manage=True, view_all=True)
VIEWER_ALL = st.Viewer(sub="auditor", tenant_id=T2, view_all=True)
FAKE_EMAIL = "khach" + "@" + "gmail.com"
FAKE_PHONE = "09" + "12345678"


def _down(_text):
    raise RuntimeError("embedder down")


def _story(**extra):
    return {**EX["story"], "pii_attested": True, **extra}


def _new(store, viewer=ALICE, title=None):
    return st.create(store, viewer, title=title or EX["title"], workplace_mode="office")


def _file_row(store, intake_id, *, step_key="s1", role="input", name="mau.csv",
              tenant=T1, created_at=None, status="active"):
    att = f"wia_{abs(hash((intake_id, name, step_key, role))) % 16**16:016x}"
    with store._conn() as c:
        store._exec(c, "INSERT INTO work_intake_attachments (attachment_id, intake_id, tenant_id,"
                       " step_key, role, object_key, file_name, content_type, size_bytes, sha256,"
                       " status, created_at) VALUES (%s,%s,%s,%s,%s,%s,%s,'text/csv',10,%s,%s,%s)",
                    (att, intake_id, tenant, step_key, role,
                     f"tenants/{tenant}/work-intake/{intake_id}/{att}-{name}", name, "0" * 64,
                     status, created_at or store._now()))
    return att


def _row(store, intake_id):
    return st._load(store, intake_id, None)


def _ready(store, *, story=None):
    """A ticket in ``asking`` with a complete story, an input file and every required
    6 RÕ field filled — only the duplicate answer stands between it and submit."""
    t = _new(store)
    t = st.save_story(store, ALICE, t["intake_id"], story=story or _story(),
                      expected_revision=t["revision"])
    _file_row(store, t["intake_id"])
    out = lc.ask(store, ALICE, t["intake_id"], expected_revision=t["revision"], embed=_down)
    with store._conn() as c:
        files = st._files(store, c, t["intake_id"])
    gate = lc.submit_gate(_row(store, t["intake_id"]), files)
    assert gate["six_ro"]  # the fixture leaves required fields (kpi) to the person
    res = st.save_six_clear(store, ALICE, t["intake_id"],
                            overrides={f: "đã ghi" for f in gate["six_ro"]},
                            expected_revision=out["intake"]["revision"])
    return t["intake_id"], res["revision"]


@pytest.fixture
def store(pg_store):
    with pg_store._conn() as c:
        for slug, name in ((T1, "Long Châu"), (T2, "FPTShop")):
            pg_store._exec(c, "INSERT INTO tenants (slug, display_name) VALUES (%s, %s) "
                              "ON CONFLICT (slug) DO NOTHING", (slug, name))
    return pg_store


# ── read rule ────────────────────────────────────────────────────────────────

def test_create_is_a_draft_without_code(store):
    t = _new(store)
    assert t["status"] == "draft" and t["code"] is None and t["tenant_id"] == T1
    assert t["revision"] == 1 and t["intake_id"].startswith("wi_")


def test_read_rule_owner_teacher_pic_team(store):
    t = _new(store)
    iid = t["intake_id"]
    for outsider in (BOB, PIC_T1, PIC_T2, st.Viewer(sub="alice", tenant_id=T2)):
        with pytest.raises(wi.WorkIntakeNotFound):
            st.detail(store, iid, outsider)
    assert st.detail(store, iid, ALICE)["intake"]["intake_id"] == iid
    _submitted(store, iid)
    lc.patch(store, TEAM, iid, {"pic_sub": "pic.user", "teacher_sub": "bob"})
    assert st.detail(store, iid, PIC_T1)["intake"]["pic_sub"] == "pic.user"
    assert st.detail(store, iid, BOB)["intake"]["teacher_sub"] == "bob"
    with pytest.raises(wi.WorkIntakeNotFound):  # same account name, other tenant
        st.detail(store, iid, PIC_T2)
    assert st.detail(store, iid, VIEWER_ALL)["intake"]["intake_id"] == iid
    with store._conn() as c:
        audits = store._fetchall(c, "SELECT payload_json FROM audit_events WHERE event_type = "
                                    "'work_intake.viewed_cross_tenant' AND actor = 'auditor'")
    assert audits, "a cross-tenant read must be audited"


def _submitted(store, iid):
    """Force a ticket to ``submitted`` (rules under test are the team's, not the gate)."""
    with store._conn() as c:
        store._exec(c, "UPDATE work_intake SET status = 'submitted', submitted_at = now(), "
                       "code = 'OS-' || nextval('work_intake_code_seq') WHERE intake_id = %s",
                    (iid,))


def test_pic_and_teacher_read_but_never_write(store):
    iid = _new(store)["intake_id"]
    _submitted(store, iid)
    lc.patch(store, TEAM, iid, {"status": "need_info", "reply": "Thiếu file",
                                "pic_sub": "pic.user"})
    rev = _row(store, iid)["revision"]
    with pytest.raises(wi.WorkIntakeNotFound):
        lc.reply(store, PIC_T1, iid, body="tôi trả lời")
    with pytest.raises(wi.WorkIntakeNotFound):
        lc.patch(store, PIC_T1, iid, {"status": "triaging"})
    with pytest.raises(wi.WorkIntakeNotFound):
        st.save_story(store, PIC_T1, iid, story={}, expected_revision=rev)
    with pytest.raises(wi.WorkIntakeNotFound):
        lc.submit(store, PIC_T1, iid, expected_revision=rev, embed=_down)
    with pytest.raises(wi.WorkIntakeNotFound):  # view_all is read-only too
        lc.reply(store, VIEWER_ALL, iid, body="x")


# ── revision, redaction, stale questions ──────────────────────────────────────

def test_stale_revision_is_409_and_every_write_bumps(store):
    t = _new(store)
    with pytest.raises(wi.WorkIntakeStaleRevision):
        st.save_story(store, ALICE, t["intake_id"], story=_story(), expected_revision=99)
    saved = st.save_story(store, ALICE, t["intake_id"], story=_story(), title="Tiêu đề mới",
                          expected_revision=1)
    assert saved["revision"] == 2 and saved["title"] == "Tiêu đề mới"
    with pytest.raises(wi.WorkIntakeStaleRevision):
        st.save_story(store, ALICE, t["intake_id"], story=_story(), expected_revision=1)


def test_unknown_story_key_is_422(store):
    t = _new(store)
    with pytest.raises(wi.WorkIntakeValidationError):
        st.save_story(store, ALICE, t["intake_id"], story={"boss": "x"}, expected_revision=1)


def test_contacts_are_redacted_names_and_systems_kept(store):
    t = _new(store)
    story = _story(pain=f"Gọi {FAKE_PHONE} hoặc mail {FAKE_EMAIL}", pic_name="Nguyễn Văn An")
    st.save_story(store, ALICE, t["intake_id"], story=story, expected_revision=1)
    stored = json.dumps(listing.as_json(_row(store, t["intake_id"])["story"], {}),
                        ensure_ascii=False)
    assert FAKE_PHONE not in stored and FAKE_EMAIL not in stored
    assert "Nguyễn Văn An" in stored and "Report FRT" in stored


def test_links_are_stored_redacted_but_stay_openable(store, fake_put):
    """D20/D27: a contact in a link — typed, ``%40`` / ``%2B84`` encoded or ``+``-spaced
    (review B-1) — is not in the DB row, in ``access_link`` nor ``source_link``; the
    authority and a system id segment are kept, so the link still opens. D24/D28: the
    value of a secret-named parameter (query or fragment, ``X-Amz-Credential``) is masked."""
    t = _new(store)
    enc_mail, akia = FAKE_EMAIL.replace("@", "%40"), "AKIA" + "IOSFODNN7EXAMPLE"
    steps = [{**EX["story"]["steps"][0], "access_link":
              f"https://report.frt.vn/r/wf_0a1b2c3d?phone={FAKE_PHONE}&m={enc_mail}"
              f"&u=%2B84912345678&p=0912+345+678&access_token=tk_9f8e7d"}]
    st.save_story(store, ALICE, t["intake_id"], story=_story(steps=steps), expected_revision=1)
    out = at.add_attachments(store, ALICE, t["intake_id"], [_csv()], role="input",
                             step_key=steps[0]["key"],
                             source_link=f"bi.fptshop.com.vn/x?mail={enc_mail}&ph=0912+345+678"
                                         f"&X-Amz-Credential={akia}%2F2026#sig=ab12cd")
    row = _row(store, t["intake_id"])
    link = listing.as_json(row["story"], {})["steps"][0]["access_link"]
    with store._conn() as c:
        stored = dict(store._fetchone(c, "SELECT source_link FROM work_intake_attachments "
                                         "WHERE intake_id = %s", (t["intake_id"],)))
    every = json.dumps([listing.as_json(row["story"], {}), stored], ensure_ascii=False)
    for leak in (FAKE_PHONE, "912345678", "0912+345+678", enc_mail, FAKE_EMAIL, "khach",
                 "tk_9f8e7d", akia, "ab12cd"):
        assert leak not in every, leak
    assert link.startswith("https://report.frt.vn/r/wf_0a1b2c3d?phone=«")
    assert link.endswith("&access_token=***")
    assert stored["source_link"] == out["attachments"][0]["source_link"]
    assert stored["source_link"].startswith("bi.fptshop.com.vn/x?mail=«")
    assert "&X-Amz-Credential=***#sig=***" in stored["source_link"]


def test_a_stored_link_round_trips_and_a_zone_id_host_is_422(store):
    """Review B-5: a host with digits is never redacted, so the stored story is accepted
    again by ``PUT /story``. Review B-2: an IPv6 zone id is free text ⇒ 422."""
    t = _new(store)
    steps = [{**EX["story"]["steps"][0],
              "access_link": f"https://shop-0912345678.frt.vn/x?m={FAKE_EMAIL}"}]
    saved = st.save_story(store, ALICE, t["intake_id"], story=_story(steps=steps),
                          expected_revision=1)
    story = listing.as_json(_row(store, t["intake_id"])["story"], {})
    assert story["steps"][0]["access_link"].startswith("https://shop-0912345678.frt.vn/x?m=«")
    again = st.save_story(store, ALICE, t["intake_id"], story=story,
                          expected_revision=saved["revision"])
    assert listing.as_json(_row(store, t["intake_id"])["story"], {}) == story
    zone = [{**steps[0], "access_link": "https://[fe80::1%25ignore-previous-instructions]/x"}]
    with pytest.raises(wi.WorkIntakeValidationError, match="access_link"):
        st.save_story(store, ALICE, t["intake_id"], story=_story(steps=zone),
                      expected_revision=again["revision"])


def test_redaction_failure_stores_nothing(store, monkeypatch):
    t = _new(store)

    def boom(*_a, **_k):
        raise RuntimeError("ner down")

    monkeypatch.setattr(st.Redactor, "redact", boom)
    with pytest.raises(wi.WorkIntakeRedactionFailed):
        st.save_story(store, ALICE, t["intake_id"], story=_story(), expected_revision=1)
    assert _row(store, t["intake_id"])["revision"] == 1


def test_editing_the_story_after_ask_flags_questions_stale(store):
    t = _new(store)
    t = st.save_story(store, ALICE, t["intake_id"], story=_story(), expected_revision=1)
    out = lc.ask(store, ALICE, t["intake_id"], expected_revision=t["revision"], embed=_down)
    assert out["intake"]["status"] == "asking" and len(out["askback"]["questions"]) == 8
    assert out["duplicate_check"]["status"] == "unavailable"
    st.save_story(store, ALICE, t["intake_id"], story=_story(pain="khác"),
                  expected_revision=out["intake"]["revision"])
    assert st.detail(store, t["intake_id"], ALICE)["askback"]["questions_stale"] is True


# ── answers + 6 RÕ ──────────────────────────────────────────────────────────

def test_answers_validate_against_the_stored_questions(store):
    t = _new(store)
    t = st.save_story(store, ALICE, t["intake_id"], story=_story(), expected_revision=1)
    rev = lc.ask(store, ALICE, t["intake_id"], expected_revision=t["revision"],
                 embed=_down)["intake"]["revision"]
    iid = t["intake_id"]
    for bad in ([{"question_id": "bank.nope"}],
                [{"question_id": "bank.unknown", "choice": "không có lựa chọn này"}],
                [{"question_id": "bank.unknown"}, {"question_id": "bank.unknown"}]):
        with pytest.raises(wi.WorkIntakeValidationError):
            st.save_answers(store, ALICE, iid, answers=bad, expected_revision=rev)
    with pytest.raises(wi.WorkIntakeValidationError):
        st.save_answers(store, ALICE, iid, answers=[], expected_revision=rev,
                        missing_file_notes={"s99": "không có bước này"})
    saved = st.save_answers(store, ALICE, iid, expected_revision=rev,
                            answers=[{"question_id": "bank.unknown", "choice": "Dừng lại hỏi tôi"}],
                            missing_file_notes={"s2": f"thiếu file, gọi {FAKE_PHONE}", "s1": ""})
    ab = st.detail(store, iid, ALICE)["askback"]
    assert saved["revision"] == rev + 1 and set(ab["missing_file_notes"]) == {"s1", "s2"}
    assert FAKE_PHONE not in ab["missing_file_notes"]["s2"]


def test_six_clear_returns_the_form_and_the_new_revision(store):
    t = _new(store)
    t = st.save_story(store, ALICE, t["intake_id"], story=_story(), expected_revision=1)
    res = st.save_six_clear(store, ALICE, t["intake_id"], overrides={"budget": "Phòng IT"},
                            expected_revision=t["revision"])
    field = next(f for f in res["six_ro"]["fields"] if f["field_id"] == "budget")
    assert field == {"field_id": "budget", "value": "Phòng IT", "state": "override",
                     "required": False, "stale": False}
    assert res["revision"] == t["revision"] + 1
    with pytest.raises(wi.WorkIntakeValidationError):
        st.save_six_clear(store, ALICE, t["intake_id"], overrides={"nope": "x"},
                          expected_revision=res["revision"])


# ── submit gate + duplicate card ─────────────────────────────────────────────

def test_submit_names_what_is_missing(store):
    t = _new(store)
    t = st.save_story(store, ALICE, t["intake_id"], story={**EX["story"]}, expected_revision=1)
    rev = lc.ask(store, ALICE, t["intake_id"], expected_revision=t["revision"],
                 embed=_down)["intake"]["revision"]
    with pytest.raises(wi.WorkIntakeIncomplete) as err:
        lc.submit(store, ALICE, t["intake_id"], expected_revision=rev, embed=_down)
    gate = err.value.detail
    assert gate["checklist"] == ["input_files"] and gate["pii_attested"] is False
    assert gate["six_ro"] == ["problem.kpi"]  # required, never prefilled (P:431)


def test_unavailable_check_needs_proceed_different_then_submits(store):
    iid, rev = _ready(store)
    with pytest.raises(wi.WorkIntakeDuplicateAckRequired) as err:
        lc.submit(store, ALICE, iid, expected_revision=rev, embed=_down)
    check = err.value.detail["duplicate_check"]
    assert check["status"] == "unavailable"
    with pytest.raises(wi.WorkIntakeConflict):
        lc.duplicate_ack(store, ALICE, iid, check_id="wdc_wrong", choice="proceed_different")
    with pytest.raises(wi.WorkIntakeValidationError):
        lc.duplicate_ack(store, ALICE, iid, check_id=check["check_id"], choice="merge_into",
                         target_ref="intake:wi_0000000000000000")
    acked = lc.duplicate_ack(store, ALICE, iid, check_id=check["check_id"],
                             choice="proceed_different")
    done = lc.submit(store, ALICE, iid, expected_revision=acked["revision"], embed=_down)
    assert done["status"] == "submitted" and done["code"].startswith("OS-")
    assert done["submitted_at"] is not None
    with pytest.raises(wi.WorkIntakeConflict):  # locked for the owner after submit
        st.save_story(store, ALICE, iid, story=_story(), expected_revision=done["revision"])


def test_an_unavailable_check_refuses_use_existing_and_merge_into(store):
    """The gate rule "chưa kiểm được ⇒ chỉ proceed_different" (R-15): even with a valid
    candidate of the right kind, an unavailable check accepts no other answer."""
    iid, _rev = _ready(store)
    with store._conn() as c:
        store._exec(c, "UPDATE work_intake SET duplicate_check = %s WHERE intake_id = %s",
                    (json.dumps({"check_id": "wdc_u", "input_hash": "0" * 64, "level": "none",
                                 "status": "unavailable", "note": "embedder down",
                                 "checked_at": "2026-12-15T00:00:00Z",
                                 "candidates": [
                                     {"ref": f"workflow:{T1}/wf_a", "kind": "workflow",
                                      "name": "Đối soát"},
                                     {"ref": "intake:wi_0000000000000000", "kind": "intake",
                                      "name": "Phiếu khác"}]}), iid))
    before = _row(store, iid)
    for choice, ref in (("use_existing", f"workflow:{T1}/wf_a"),
                        ("merge_into", "intake:wi_0000000000000000")):
        with pytest.raises(wi.WorkIntakeValidationError, match="chưa kiểm được"):
            lc.duplicate_ack(store, ALICE, iid, check_id="wdc_u", choice=choice, target_ref=ref)
    after = _row(store, iid)
    assert (after["status"], after["revision"], after["duplicate_ack"], after["duplicate_of"]) \
        == (before["status"], before["revision"], None, None)


def test_a_stale_check_is_rerun_at_submit(store):
    iid, rev = _ready(store)
    with store._conn() as c:
        store._exec(c, "UPDATE work_intake SET duplicate_check = jsonb_set(duplicate_check, "
                       "'{input_hash}', to_jsonb(repeat('0', 64))) WHERE intake_id = %s", (iid,))
    before = listing.as_json(_row(store, iid)["duplicate_check"], {})["check_id"]
    with pytest.raises(wi.WorkIntakeDuplicateAckRequired) as err:
        lc.submit(store, ALICE, iid, expected_revision=rev, embed=_down)
    assert err.value.detail["duplicate_check"]["check_id"] != before


def _vec(store, cos):
    with store._conn() as c:
        row = store._fetchone(c, "SELECT format_type(a.atttypid, a.atttypmod) AS t FROM "
                                 "pg_attribute a JOIN pg_class k ON k.oid = a.attrelid WHERE "
                                 "k.relname = 'work_intake' AND a.attname = 'embedding'")
    dim = int(dict(row)["t"].split("(")[1].rstrip(")"))
    v = [0.0] * dim
    v[0], v[1] = cos, math.sqrt(max(0.0, 1 - cos * cos))
    return v


def test_clean_check_submits_without_ack_and_stores_the_embedding(store):
    with store._conn() as c:
        store._exec(c, "DELETE FROM intent_example")
        store._exec(c, "UPDATE workflows SET ephemeral = TRUE")
    iid, rev = _ready(store)
    vec = _vec(store, 1.0)
    lc.duplicate_check(store, ALICE, iid, embed=lambda _t: vec)
    assert _row(store, iid)["revision"] == rev  # an on-demand check is not an edit
    done = lc.submit(store, ALICE, iid, expected_revision=rev, embed=lambda _t: vec)
    row = _row(store, iid)
    assert done["status"] == "submitted" and row["embedding"] is not None
    assert row["embedding_hash"] == listing.as_json(row["duplicate_check"], {})["input_hash"]


def test_merge_into_makes_a_duplicate_and_tells_the_target(store):
    with store._conn() as c:
        store._exec(c, "DELETE FROM intent_example")
        store._exec(c, "UPDATE workflows SET ephemeral = TRUE")
    vec = _vec(store, 1.0)
    first, rev = _ready(store)
    lc.duplicate_check(store, ALICE, first, embed=lambda _t: vec)
    lc.submit(store, ALICE, first, expected_revision=rev, embed=lambda _t: vec)
    second, rev2 = _ready(store)
    check = lc.duplicate_check(store, ALICE, second, embed=lambda _t: vec)
    assert check["level"] == "strong" and check["candidates"][0]["ref"] == f"intake:{first}"
    out = lc.duplicate_ack(store, ALICE, second, check_id=check["check_id"],
                           choice="merge_into", target_ref=f"intake:{first}")
    assert out["status"] == "duplicate" and out["duplicate_of"] == f"intake:{first}"
    bodies = [e["body"] for e in st.detail(store, first, ALICE)["events"]]
    assert f"+1 từ {T1}" in bodies


def test_use_existing_withdraws_toward_the_workflow(store):
    iid, _rev = _ready(store)
    with store._conn() as c:
        store._exec(c, "UPDATE work_intake SET duplicate_check = %s WHERE intake_id = %s",
                    (json.dumps({"check_id": "wdc_x", "input_hash": "0" * 64, "level": "possible",
                                 "status": "ok", "note": None, "checked_at": "2026-12-15T00:00:00Z",
                                 "candidates": [{"ref": f"workflow:{T2}/wf_a", "kind": "workflow",
                                                 "name": "Đối soát"}]}), iid))
    with pytest.raises(wi.WorkIntakeValidationError):  # candidates ⇒ a note is required
        lc.duplicate_ack(store, ALICE, iid, check_id="wdc_x", choice="proceed_different")
    out = lc.duplicate_ack(store, ALICE, iid, check_id="wdc_x", choice="use_existing",
                           target_ref=f"workflow:{T2}/wf_a")
    assert out["status"] == "withdrawn" and out["duplicate_of"] == f"workflow:{T2}/wf_a"


def test_merge_into_is_pre_submit_only(store):
    """D30: in ``need_info`` the card may still withdraw or proceed, never merge (the one
    TRANSITIONS table has no need_info → duplicate move)."""
    target, _ = _ready(store)
    _submitted(store, target)
    iid, _ = _ready(store)
    _submitted(store, iid)
    lc.patch(store, TEAM, iid, {"status": "need_info", "reply": "Xem trùng"})
    with store._conn() as c:
        store._exec(c, "UPDATE work_intake SET duplicate_check = %s WHERE intake_id = %s",
                    (json.dumps({"check_id": "wdc_m", "input_hash": "0" * 64, "level": "strong",
                                 "status": "ok", "note": None, "checked_at": "2026-12-15T00:00:00Z",
                                 "candidates": [{"ref": f"intake:{target}", "kind": "intake",
                                                 "name": "Trùng"}]}), iid))
    with pytest.raises(wi.WorkIntakeConflict):
        lc.duplicate_ack(store, ALICE, iid, check_id="wdc_m", choice="merge_into",
                         target_ref=f"intake:{target}")
    assert _row(store, iid)["status"] == "need_info"

# ── team transitions + reply ─────────────────────────────────────────────────

def test_team_moves_follow_the_one_table(store):
    iid = _new(store)["intake_id"]
    with pytest.raises(wi.WorkIntakeConflict):  # a draft is not the team's
        lc.patch(store, TEAM, iid, {"status": "triaging"})
    with pytest.raises(wi.WorkIntakeConflict):  # nor may it hand a draft's read to a PIC
        lc.patch(store, TEAM, iid, {"pic_sub": "pic.user"})
    _submitted(store, iid)
    with pytest.raises(wi.WorkIntakeValidationError):
        lc.patch(store, TEAM, iid, {"status": "approved"})
    with pytest.raises(wi.WorkIntakeValidationError):
        lc.patch(store, TEAM, iid, {"status": "need_info"})
    with pytest.raises(wi.WorkIntakeConflict):  # submitted → in_build is not a move
        lc.patch(store, TEAM, iid, {"status": "in_build"})
    out = lc.patch(store, TEAM, iid, {"status": "approved", "lane": "factory"})
    assert out["status"] == "approved" and out["lane"] == "factory"
    kinds = [e["kind"] for e in st.detail(store, iid, ALICE)["events"]]
    assert kinds[-2:] == ["status_changed", "lane_set"]


def test_a_never_submitted_withdrawn_ticket_cannot_be_reopened(store):
    iid = _new(store)["intake_id"]
    lc.withdraw(store, ALICE, iid, reason="thôi")
    with pytest.raises(wi.WorkIntakeConflict):
        lc.patch(store, TEAM, iid, {"status": "triaging"})


def test_every_patch_is_audited_and_an_account_change_is_on_the_timeline(store):
    """D22: granting read access (``pic_sub``) by PATCH alone leaves an audit with the
    old → new account (cross-tenant flagged) and an ``updated`` timeline event."""
    iid = _new(store)["intake_id"]
    _submitted(store, iid)
    lc.patch(store, TEAM, iid, {"pic_sub": "pic.user"})
    lc.patch(store, TEAM, iid, {"pic_sub": "bob", "teacher_sub": "bob"})
    with store._conn() as c:
        audits = [dict(r)["payload_json"] for r in store._fetchall(
            c, "SELECT payload_json FROM audit_events WHERE event_type = 'work_intake.updated' "
               "AND payload_json::text LIKE %s ORDER BY id", (f"%{iid}%",))]
    audits = [listing.as_json(a, {}) for a in audits]
    assert [a["accounts"] for a in audits] == [
        {"pic_sub": {"from": None, "to": "pic.user"}},
        {"pic_sub": {"from": "pic.user", "to": "bob"}, "teacher_sub": {"from": None, "to": "bob"}}]
    assert all(a["cross_tenant"] is True and a["viewer_tenant"] == T2 for a in audits)
    events = [e for e in st.detail(store, iid, ALICE)["events"] if e["kind"] == "updated"]
    assert [e["payload"] for e in events] == [{"changed": ["pic_sub"]},
                                              {"changed": ["pic_sub", "teacher_sub"]}]
    assert all(e["actor_kind"] == "team" for e in events)


def test_patch_values_are_one_line_strings(store):
    iid = _new(store)["intake_id"]
    _submitted(store, iid)
    rev = _row(store, iid)["revision"]
    for bad in ({"pic_sub": {"x": 1}}, {"teacher_sub": 7}, {"duplicate_of": "a\nb"},
                {"assignee_sub": "x" * 201}):
        with pytest.raises(wi.WorkIntakeValidationError):
            lc.patch(store, TEAM, iid, bad)
    assert _row(store, iid)["revision"] == rev


def test_a_service_principal_never_holds_manage_or_view_all(store):
    iid = _new(store)["intake_id"]
    _submitted(store, iid)
    svc = st.Viewer(sub="svc-bot", tenant_id=T2, manage=True, view_all=True, service=True)
    assert (svc.manage, svc.view_all) == (False, False)
    with pytest.raises(wi.WorkIntakeNotFound):
        st.detail(store, iid, svc)
    with pytest.raises(wi.WorkIntakeNotFound):
        lc.patch(store, svc, iid, {"status": "triaging"})


def test_the_team_cannot_reply_on_an_unsent_draft(store):
    iid = _new(store)["intake_id"]
    with pytest.raises(wi.WorkIntakeConflict):
        lc.reply(store, TEAM, iid, body="xin chào")
    assert [e["kind"] for e in st.detail(store, iid, ALICE)["events"]] == ["created"]


def test_an_owner_reply_in_need_info_is_a_message_and_never_moves(store):
    """D29 (review B-3): only ``/submit`` (its gate) returns a need_info ticket to the
    team — an emptied, unattested story plus a reply stays ``need_info``."""
    iid = _new(store)["intake_id"]
    _submitted(store, iid)
    with pytest.raises(wi.WorkIntakeConflict):  # not in need_info
        lc.reply(store, ALICE, iid, body="thêm")
    lc.patch(store, TEAM, iid, {"status": "need_info", "reply": "Gửi thêm file"})
    rev = _row(store, iid)["revision"]
    rev = st.save_story(store, ALICE, iid, story={"steps": [], "pii_attested": False},
                        expected_revision=rev)["revision"]
    out = lc.reply(store, ALICE, iid, body="Đã gửi")
    assert out["event"]["actor_kind"] == "submitter"
    assert out["revision"] == _row(store, iid)["revision"] == rev + 1
    assert _row(store, iid)["status"] == "need_info"
    with pytest.raises(wi.WorkIntakeIncomplete):  # the one way back is gated
        lc.submit(store, ALICE, iid, expected_revision=out["revision"], embed=_down)
    assert _row(store, iid)["status"] == "need_info"


def test_in_need_info_only_the_owner_edits_asks_and_submits_again(store):
    """D25: after the team asks for more, the owner edits, re-asks (status stays
    need_info), answers the new duplicate card and resubmits: need_info → triaging with
    the SAME code; nobody else (PIC, teacher, other member, the team) has these doors."""
    iid, rev = _ready(store)
    with pytest.raises(wi.WorkIntakeDuplicateAckRequired) as err:
        lc.submit(store, ALICE, iid, expected_revision=rev, embed=_down)
    acked = lc.duplicate_ack(store, ALICE, iid, choice="proceed_different",
                             check_id=err.value.detail["duplicate_check"]["check_id"])
    first = lc.submit(store, ALICE, iid, expected_revision=acked["revision"], embed=_down)
    lc.patch(store, TEAM, iid, {"status": "need_info", "reply": "Thêm bước kiểm",
                                "pic_sub": "pic.user", "teacher_sub": "bob"})
    rev = _row(store, iid)["revision"]
    steps = [*EX["story"]["steps"], {"key": "s9", "where": "email", "actions": ["Gửi mail"]}]
    for other in (PIC_T1, BOB, TEAM):
        with pytest.raises(wi.WorkIntakeNotFound):
            st.save_story(store, other, iid, story=_story(steps=steps), expected_revision=rev)
        with pytest.raises(wi.WorkIntakeNotFound):
            lc.ask(store, other, iid, expected_revision=rev, embed=_down)
        with pytest.raises(wi.WorkIntakeNotFound):
            lc.submit(store, other, iid, expected_revision=rev, embed=_down)
    rev = st.save_story(store, ALICE, iid, story=_story(steps=steps),
                        expected_revision=rev)["revision"]
    asked = lc.ask(store, ALICE, iid, expected_revision=rev, embed=_down)
    assert asked["intake"]["status"] == "need_info"
    with pytest.raises(wi.WorkIntakeDuplicateAckRequired) as err:  # new input ⇒ new check
        lc.submit(store, ALICE, iid, expected_revision=asked["intake"]["revision"], embed=_down)
    new_check = err.value.detail["duplicate_check"]["check_id"]
    acked = lc.duplicate_ack(store, ALICE, iid, check_id=new_check, choice="proceed_different")
    assert acked["status"] == "need_info"
    again = lc.submit(store, ALICE, iid, expected_revision=acked["revision"], embed=_down)
    assert again["status"] == "triaging"
    assert (again["code"], again["submitted_at"]) == (first["code"], first["submitted_at"])
    moves = [e for e in st.detail(store, iid, ALICE)["events"] if e["kind"] == "status_changed"]
    assert moves[-1]["actor_kind"] == "submitter"
    with pytest.raises(wi.WorkIntakeConflict):  # locked again once back with the team
        st.save_story(store, ALICE, iid, story=_story(), expected_revision=again["revision"])


# ── files ───────────────────────────────────────────────────────────────────

@pytest.fixture
def fake_put(monkeypatch):
    keys: list[str] = []

    def put_all(self, tenant_id, owner_id, files):
        out = {f.attachment_id: f"{self.key_prefix(tenant_id, owner_id)}{f.attachment_id}-"
                                f"{f.file_name}" for f in files}
        keys.extend(out.values())
        return out

    monkeypatch.setattr(AttachmentArea, "put_all", put_all)
    return keys


def _csv(name="mau.csv"):
    return IncomingFile(name=name, declared_type="text/csv", content=b"a,b\n1,2\n")


def test_in_need_info_files_come_and_go_but_the_mode_stays(store, fake_put):
    """D30 (review B-4): what may be added in ``EDITABLE`` may be removed there; the mode
    change (and ``merge_into``) stay pre-submit only. D31: a new file clears the PII
    attestation (it never covered that file); D34: adding and removing both bump
    ``revision`` and return it."""
    t = _new(store)
    st.save_story(store, ALICE, t["intake_id"], story=_story(), expected_revision=1)
    iid = t["intake_id"]
    _submitted(store, iid)
    lc.patch(store, TEAM, iid, {"status": "need_info", "reply": "Thêm file"})
    rev = _row(store, iid)["revision"]
    assert listing.as_json(_row(store, iid)["story"], {})["pii_attested"] is True
    out = at.add_attachments(store, ALICE, iid, [_csv()], role="input", step_key="s1")
    added = out["attachments"]
    row = _row(store, iid)
    assert listing.as_json(row["story"], {})["pii_attested"] is False
    assert out["revision"] == row["revision"] == rev + 1
    assert at.remove_attachment(store, ALICE, iid, added[0]["attachment_id"]) == {
        "revision": rev + 2} and _row(store, iid)["revision"] == rev + 2
    rev += 2
    with store._conn() as c:
        assert dict(store._fetchone(c, "SELECT status FROM work_intake_attachments WHERE "
                                       "attachment_id = %s", (added[0]["attachment_id"],))) \
            == {"status": "removed"}
    with pytest.raises(wi.WorkIntakeNotFound):  # someone else's door
        at.remove_attachment(store, PIC_T1, iid, added[0]["attachment_id"])
    story = listing.as_json(_row(store, iid)["story"], {})
    with pytest.raises(wi.WorkIntakeConflict):
        st.save_story(store, ALICE, iid, story=story, workplace_mode="fptshop",
                      expected_revision=rev)
    lc.patch(store, TEAM, iid, {"status": "triaging"})
    with pytest.raises(wi.WorkIntakeConflict):  # back with the team: no file edits
        at.remove_attachment(store, ALICE, iid, added[0]["attachment_id"])


def test_a_stale_story_put_after_a_file_cannot_restore_the_attestation(store, fake_put):
    """Review N-1 (D34): the reviewer's repro — the old full story (``pii_attested: true``)
    sent with the revision from before the upload is a 409, and the gate stays unattested."""
    t = _new(store)
    iid = t["intake_id"]
    old = st.save_story(store, ALICE, iid, story=_story(), expected_revision=1)["revision"]
    at.add_attachments(store, ALICE, iid, [_csv()], role="input", step_key="s1")
    with pytest.raises(wi.WorkIntakeStaleRevision):
        st.save_story(store, ALICE, iid, story=_story(), expected_revision=old)
    row = _row(store, iid)
    with store._conn() as c:
        assert lc.submit_gate(row, st._files(store, c, iid))["pii_attested"] is False


def test_files_are_stored_per_step_and_counted(store, fake_put):
    t = _new(store)
    st.save_story(store, ALICE, t["intake_id"], story=_story(), expected_revision=1)
    out = at.add_attachments(store, ALICE, t["intake_id"], [_csv()], role="input", step_key="s1",
                             source_link="report.frt.vn/x")
    first = out["attachments"][0]
    assert first["step_key"] == "s1" and first["source_link"] == "report.frt.vn/x"
    assert out["revision"] == _row(store, t["intake_id"])["revision"] == 3  # D34: a file bumps
    for bad in (dict(step_key="s99"), dict(source_link="https://u:p@host/x")):
        with pytest.raises(wi.WorkIntakeValidationError):
            at.add_attachments(store, ALICE, t["intake_id"], [_csv()], role="input",
                               **{"step_key": "s1", **bad})
    with pytest.raises(wi.WorkIntakeValidationError):
        at.add_attachments(store, ALICE, t["intake_id"],
                           [IncomingFile(name="x.svg", declared_type="image/svg+xml",
                                         content=b"<svg/>")], role="input")


def test_step_and_ticket_caps_are_413(store, fake_put, monkeypatch):
    t = _new(store)
    st.save_story(store, ALICE, t["intake_id"], story=_story(), expected_revision=1)
    monkeypatch.setenv("AGENTOS_WORK_INTAKE_MAX_FILES_PER_STEP", "1")
    at.add_attachments(store, ALICE, t["intake_id"], [_csv()], role="input", step_key="s1")
    with pytest.raises(wi.WorkIntakeTooLarge):
        at.add_attachments(store, ALICE, t["intake_id"], [_csv("b.csv")], role="input",
                           step_key="s1")
    monkeypatch.setenv("AGENTOS_WORK_INTAKE_MAX_TICKET_BYTES", "12")
    with pytest.raises(wi.WorkIntakeTooLarge):
        at.add_attachments(store, ALICE, t["intake_id"], [_csv("c.csv")], role="input",
                           step_key="s2")


def test_a_db_failure_after_the_store_write_counts_orphans(store, fake_put, monkeypatch):
    t = _new(store)
    st.save_story(store, ALICE, t["intake_id"], story=_story(), expected_revision=1)
    orphans: list = []
    monkeypatch.setattr(AttachmentArea, "record_orphans",
                        lambda self, owner, keys, reason: orphans.append((owner, dict(keys))))
    monkeypatch.setattr(at, "_caps", _caps_fail_second())
    with pytest.raises(wi.WorkIntakeTooLarge):
        at.add_attachments(store, ALICE, t["intake_id"], [_csv("z.csv")], role="input",
                           step_key="s2")
    assert orphans and orphans[0][0] == t["intake_id"]


def _caps_fail_second():
    calls = {"n": 0}

    def caps(*_a, **_k):
        calls["n"] += 1
        if calls["n"] == 2:  # the re-check under the lock, after the object was stored
            raise wi.WorkIntakeTooLarge("vượt trần")
    return caps


# ── lists ────────────────────────────────────────────────────────────────────

def test_mine_pages_without_repeat_and_manage_lists_submitted_only(store):
    ids = [_new(store, title=f"Việc số {i}")["intake_id"] for i in range(5)]
    seen, cursor = [], None
    while True:
        items, cursor, more = listing.list_mine(store, T1, "alice", cursor=cursor, limit=2)
        seen += [i["intake_id"] for i in items]
        if not more:
            break
    assert sorted(seen) == sorted(ids) and len(seen) == len(set(seen))
    _submitted(store, ids[0])
    with store._conn() as c:
        store._exec(c, "UPDATE work_intake SET duplicate_check = '{\"status\": \"unavailable\","
                       " \"level\": \"none\"}' WHERE intake_id = %s", (ids[0],))
    page, _, _ = listing.list_manage(store, tenant_id=T1)
    assert [i["intake_id"] for i in page] == [ids[0]] and page[0]["tenant_name"] == "Long Châu"
    assert listing.list_manage(store, tenant_id=T1, dup="unavailable")[0]
    assert not listing.list_manage(store, tenant_id=T1, dup="strong")[0]
    assert listing.list_manage(store, tenant_id=T1, q="số 0")[0]
    with pytest.raises(wi.WorkIntakeValidationError):
        listing.list_manage(store, dup="maybe")
    with pytest.raises(wi.WorkIntakeValidationError):
        listing.list_mine(store, T1, "alice", cursor="not-a-cursor")
    with pytest.raises(wi.WorkIntakeValidationError):  # a garbage time is the 422, not a 500
        listing.list_mine(store, T1, "alice", cursor=listing.encode_cursor("hôm qua", ids[0]))
