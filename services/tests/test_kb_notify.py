"""T-6 (spec kb-doc-faq-lifecycle R-16, BR-15, OQ-5): every BR-15 event reaches the right
people (Cấp 2 of the department from the IDENTITY DIRECTORY — ADR-0097, T-12), and a
broken channel or an unreachable directory is recorded loud — never raised, never silent
(TD-2060: FPT Chat on CI is broken).

Real Postgres for the outbox / recipients; the sender, the address lookup and the
level-holder directory (``department_access.level_holders``, faked from the test IdP
``_kb_identity``) are the injected seams (no network in tests).
"""
from __future__ import annotations

import logging
from types import SimpleNamespace

import pytest

from services.api._kb_db import kb_connection
from services.runtime.knowledge import kb_notify as kn
from services.runtime.knowledge.kb_claims import group_path
from services.runtime.keycloak_client import DirectoryUnavailableError
from services.tests._kb_doc_fixtures import TENANT
from services.tests._kb_identity import GROUPS, fake_idp  # noqa: F401 - autouse fixture
from services.tests.test_kb_warnings import FIN, HR, lifecycle_doc, member, outbox, setting

UPLOADER, LEAD, AUTHOR, FIN_LEAD = "nv.soan", "hr.lead1", "hr.author1", "fin.lead1"


def fake_directory(tenant_id: str, department: str, level: str) -> list[str]:
    """``department_access.level_holders`` answered from the test IdP's groups."""
    assert tenant_id == TENANT
    return sorted(u for u, groups in GROUPS.items() if group_path(department, level) in groups)


@pytest.fixture(autouse=True)
def directory(monkeypatch):
    """The default level-holder lookup of ``kb_notify`` → the fake directory."""
    calls: list[tuple[str, str, str]] = []

    def lookup(tenant_id, department, level):
        calls.append((tenant_id, department, level))
        return fake_directory(tenant_id, department, level)

    monkeypatch.setattr(kn, "_default_holders", lookup)
    return calls


@pytest.fixture()
def world() -> int:
    document_id = lifecycle_doc("effective", uploader=UPLOADER)
    member(LEAD, HR, "kb.lead")
    member(AUTHOR, HR, "kb.author")
    member(FIN_LEAD, FIN, "kb.lead")
    member("old.lead", HR, "kb.lead")
    GROUPS.pop("old.lead")      # the IdP removed the group: no longer a recipient
    setting(kn.SETTING_AI_RECIPIENTS, ["ai.team1", "ai.team2"])
    return document_id


EXPECTED = {
    kn.EVENT_FAQ_WAITING_AUTHOR: [UPLOADER],
    kn.EVENT_FAQ_WAITING_LEAD: [LEAD],
    kn.EVENT_FAQ_CHANGED_BY_LEAD: [AUTHOR],
    kn.EVENT_EMPTY_FAQ_SERVING: [LEAD],
    kn.EVENT_EMPTY_FAQ_DIGEST: [LEAD],
    kn.EVENT_AI_NO_FAQ: [LEAD, UPLOADER],
    kn.EVENT_PROCESSING_ERROR: [LEAD, UPLOADER],
    kn.EVENT_CUTOVER_OVERDUE: [LEAD],
    kn.EVENT_EXPIRING_SOON: [LEAD],
    kn.EVENT_OCR_OVER_SLA: [UPLOADER],
    kn.EVENT_QUALITY_BREACH: ["ai.team1", "ai.team2"],
    kn.EVENT_FAQ_OVER_SLA: [LEAD, UPLOADER],
}


def test_every_br15_event_has_a_recipient_rule_and_a_template():
    assert set(EXPECTED) == set(kn.EVENT_KINDS)


@pytest.mark.parametrize("event", sorted(EXPECTED))
def test_each_event_reaches_the_right_people(world, event):
    payload = {"author": AUTHOR} if event == kn.EVENT_FAQ_CHANGED_BY_LEAD else {}
    with kb_connection() as conn:
        got = kn.resolve_recipients(conn, TENANT, event, document_id=world, payload=payload)
    assert got == EXPECTED[event]  # removed group and other departments excluded


def test_the_digest_goes_to_the_department_named_in_its_payload(world):
    with kb_connection() as conn:
        got = kn.resolve_recipients(conn, TENANT, kn.EVENT_EMPTY_FAQ_DIGEST,
                                    payload={"department_slug": FIN})
    assert got == [FIN_LEAD]


# ── delivery ─────────────────────────────────────────────────────────────────


class Sender:
    def __init__(self, outcome: str = "sent", *, boom: bool = False) -> None:
        self.outcome, self.boom, self.calls = outcome, boom, []

    def __call__(self, emails, text, *, tenant_id):
        self.calls.append((sorted(emails), text, tenant_id))
        if self.boom:
            raise RuntimeError("socket closed")
        return SimpleNamespace(outcome=self.outcome, error="" if self.outcome == "sent"
                               else "http_401")


def _email(user: str) -> str | None:
    return f"{user}@fpt.example"


def _emit(event: str, document_id: int | None, **payload) -> int:
    with kb_connection() as conn:
        row_id = kn.emit(conn, TENANT, event, document_id=document_id, **payload)
        conn.commit()
    return row_id


def _deliver(send, email_of=_email) -> dict:
    with kb_connection() as conn:
        result = kn.deliver_pending(conn, TENANT, send=send, email_of=email_of)
        conn.commit()
    return result


def _metric(event: str, outcome: str) -> float:
    return kn.KB_NOTIFY_TOTAL.labels(event, outcome)._value.get()


def test_a_sent_message_closes_its_row_with_the_recipients(world):
    _emit(kn.EVENT_AI_NO_FAQ, world)
    send = Sender()
    assert _deliver(send) == {"delivered": 1, "outcomes": {"ok": 1}}
    (emails, text, tenant), = send.calls
    assert emails == [f"{LEAD}@fpt.example", f"{UPLOADER}@fpt.example"] and tenant == TENANT
    assert "VB-2026-" in text and "/kb-admin" in text and "không sinh được FAQ" in text
    row, = outbox(kn.EVENT_AI_NO_FAQ)
    assert row["outcome"] == "ok" and row["detail"]["delivery"]["recipients"] == [LEAD,
                                                                                    UPLOADER]
    assert _deliver(Sender()) == {"delivered": 0, "outcomes": {}}  # at-most-once


def test_a_broken_channel_is_recorded_loud_and_never_raised(world, caplog):
    _emit(kn.EVENT_EXPIRING_SOON, world, date="2026-11-03")
    _emit(kn.EVENT_OCR_OVER_SLA, world, sla=2)
    before = _metric(kn.EVENT_EXPIRING_SOON, "failed")
    with caplog.at_level(logging.ERROR):
        result = _deliver(Sender("failed"))
    assert result == {"delivered": 2, "outcomes": {"failed": 2}}
    assert _metric(kn.EVENT_EXPIRING_SOON, "failed") == before + 1
    rows = outbox()
    assert {r["outcome"] for r in rows} == {"failed"}
    assert rows[0]["detail"]["delivery"]["channel"] == "failed"
    assert rows[0]["detail"]["delivery"]["error"] == "http_401"
    assert any("FAILED" in r.message for r in caplog.records)


def test_a_sender_that_raises_fails_only_its_own_row(world):
    _emit(kn.EVENT_FAQ_WAITING_LEAD, world, count=3)
    result = _deliver(Sender(boom=True))
    assert result["outcomes"] == {"failed": 1}
    row, = outbox()
    assert row["detail"]["delivery"]["reason"] == "error:RuntimeError"


def test_a_recipient_without_address_makes_it_partial(world):
    _emit(kn.EVENT_PROCESSING_ERROR, world, reason="file hỏng")

    def email_of(user):
        return None if user == UPLOADER else _email(user)

    assert _deliver(Sender(), email_of)["outcomes"] == {"partial": 1}
    row, = outbox()
    assert row["detail"]["delivery"]["missing"] == {UPLOADER: "no_address"}


def test_an_unavailable_directory_is_named_not_reported_as_no_address(world):
    _emit(kn.EVENT_FAQ_WAITING_AUTHOR, world, count=2)

    def email_of(user):
        raise RuntimeError("directory down")

    send = Sender()
    assert _deliver(send, email_of)["outcomes"] == {"failed": 1}
    assert send.calls == []
    row, = outbox()
    assert row["detail"]["delivery"]["missing"] == {
        UPLOADER: "directory_unavailable:RuntimeError"}


def test_lead_recipients_come_from_the_directory_and_its_outage_is_recorded(
        world, monkeypatch, caplog):
    """ADR-0097: "Cấp 2 of hr" is asked of the identity directory at delivery time; when
    it cannot answer, the row ends ``failed`` / ``directory_unavailable`` (counted, ERROR
    log) — never "no recipient", never a send to a partial list."""
    _emit(kn.EVENT_FAQ_WAITING_LEAD, world, count=1)
    send = Sender()
    assert _deliver(send)["outcomes"] == {"ok": 1}
    assert send.calls[0][0] == [f"{LEAD}@fpt.example"]

    def down(tenant_id, department, level):
        raise DirectoryUnavailableError("keycloak directory not reachable (ConnectError)")

    monkeypatch.setattr(kn, "_default_holders", down)
    _emit(kn.EVENT_FAQ_WAITING_LEAD, world, count=2)
    before = _metric(kn.EVENT_FAQ_WAITING_LEAD, "failed")
    send = Sender()
    with caplog.at_level(logging.ERROR, logger=kn.logger.name):
        assert _deliver(send)["outcomes"] == {"failed": 1}
    assert send.calls == []
    row = outbox()[-1]
    assert row["outcome"] == "failed"
    assert row["detail"]["delivery"]["reason"] == "directory_unavailable"
    assert _metric(kn.EVENT_FAQ_WAITING_LEAD, "failed") == before + 1
    assert "FAILED" in caplog.text


def test_a_channel_switched_off_by_configuration_leaves_the_portal_only(world):
    _emit(kn.EVENT_EMPTY_FAQ_SERVING, world)
    assert _deliver(Sender("disabled"))["outcomes"] == {"ok": 1}
    assert outbox()[0]["detail"]["delivery"]["channel"] == "disabled"


def test_quality_breach_without_configured_recipients_is_skipped_loudly(caplog):
    with caplog.at_level(logging.ERROR):
        _emit(kn.EVENT_QUALITY_BREACH, None, breaches=[{"metric": "M1", "value": 0.4,
                                                       "threshold": 0.25}])
        assert _deliver(Sender())["outcomes"] == {"failed": 1}
    row, = outbox()
    assert row["detail"]["delivery"]["reason"] == "ai_quality_recipients_not_configured"
    assert any("quality_breach FAILED" in r.message for r in caplog.records)


def test_quality_breach_reaches_the_recipients_set_on_the_portal():
    """TD-2160: the list saved through the lifecycle-settings API (validated, lower-cased)
    is the one the AI-quality notice is delivered to."""
    from services.api import _kb_lifecycle_admin_db as cfg

    with kb_connection() as conn:
        cfg.put_setting(conn, TENANT, key=kn.SETTING_AI_RECIPIENTS,
                        value=["AI.Team1", "ai.team2"], actor="root")
        conn.commit()
    _emit(kn.EVENT_QUALITY_BREACH, None, breaches=[{"metric": "M1", "value": 0.4,
                                                   "threshold": 0.25}])
    send = Sender()
    assert _deliver(send)["outcomes"] == {"ok": 1}
    row, = outbox()
    assert row["detail"]["delivery"]["recipients"] == ["ai.team1", "ai.team2"]
    assert send.calls and len(send.calls[0][0]) == 2


def test_emit_is_part_of_the_callers_transaction_and_deduplicates(world):
    with kb_connection() as conn:
        kn.emit(conn, TENANT, kn.EVENT_AI_NO_FAQ, document_id=world)
        conn.rollback()  # the event was rolled back ⇒ no message
    assert outbox() == []
    assert _emit(kn.EVENT_EXPIRING_SOON, world, dedupe_key="k1") is not None
    with kb_connection() as conn:
        assert kn.emit(conn, TENANT, kn.EVENT_EXPIRING_SOON, document_id=world,
                       dedupe_key="k1") is None
    with kb_connection() as conn, pytest.raises(ValueError):
        kn.emit(conn, TENANT, "made_up_event")


def test_templates_render_vietnamese_with_the_payload():
    text = kn.render(kn.EVENT_CUTOVER_OVERDUE, {"display_code": "VB-2026-00001",
                                               "title": "Quy chế lương"},
                     {"date": "2026-10-27", "pending_faq": [
                         {"display_seq": 3, "question": "Lương tháng 13?"}]},
                     link="https://portal/kb-admin")
    assert "VB-2026-00001" in text and "F3: Lương tháng 13?" in text
    assert text.endswith("https://portal/kb-admin")


def test_a_quality_breach_names_metric_value_threshold_and_scope():
    text = kn.render(kn.EVENT_QUALITY_BREACH, {}, {"breaches": [
        {"kind": "breach", "metric": "M8", "value": 0.5, "max_ratio": 0.4,
         "scope": {"document_id": 7, "display_code": "VB-2026-00007"}},
        {"kind": "breach", "metric": "REASON_SHARE", "reason_code": "SAI_NOI_DUNG",
         "value": 0.6, "max_ratio": 0.5, "scope": {"since": "2026-10-19",
                                                   "until": "2026-10-26"}}]},
        link="https://portal/kb-admin")
    assert "M8 0.5 > 0.4 (VB-2026-00007)" in text
    assert "REASON_SHARE [SAI_NOI_DUNG] 0.6 > 0.5 (2026-10-19–2026-10-26)" in text


# ── review pass 1: "báo ngay" + at-most-once ─────────────────────────────────


def test_a_delivered_row_stays_delivered_when_the_caller_rolls_back(world):
    """Each outcome is committed right after its send: a later failure / retry of the
    caller (job step timeout) can no longer put a sent row back to pending."""
    _emit(kn.EVENT_AI_NO_FAQ, world)
    _emit(kn.EVENT_EXPIRING_SOON, world, date="2026-11-03")
    send = Sender()
    with kb_connection() as conn:
        assert kn.deliver_pending(conn, TENANT, send=send, email_of=_email)["delivered"] == 2
        conn.rollback()                     # the caller failed after delivery
    assert [r["outcome"] for r in outbox(kn.EVENT_AI_NO_FAQ)] == ["ok"]
    assert _deliver(Sender()) == {"delivered": 0, "outcomes": {}}
    assert len(send.calls) == 2


def test_a_committed_write_flushes_its_events_at_once(world, monkeypatch):
    """R-16 "báo ngay": the FAQ / document write wrappers deliver what the request's
    events enqueued (off-thread), not only the next 00:05 run."""
    from services.api._kb_faq_http import faq_errors
    from services.api.routes_kb_doc_lifecycle import doc_errors

    started: list[str] = []
    monkeypatch.setattr(kn, "_start_thread", lambda target, tenant: started.append(tenant))
    kn.flush_emitted(start=lambda *a: None)        # a clean context for this test
    assert faq_errors(lambda: "no event") == "no event" and started == []
    assert faq_errors(lambda: _emit(kn.EVENT_AI_NO_FAQ, world)) and started == [TENANT]
    assert doc_errors(lambda: _emit(kn.EVENT_EXPIRING_SOON, world, date="x"))
    assert started == [TENANT, TENANT]
    assert kn.flush_emitted() == []                # flushed once, then cleared
