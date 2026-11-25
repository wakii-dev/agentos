"""T-1 (spec ams-w1-03-sla-remind): ``notify_send`` digest mode — one FPT Chat message
per recipient, recipients + lines from ``inputs.items``. Real PG (``pg_store``), real
FPT Chat client with a stub HTTP transport (fixture reused from the T-5 tests)."""
from __future__ import annotations

import asyncio
import sys

import pytest

from services.tests.test_teach_rec_notify import STEP, TENANT, _audits, _seed, fptchat  # noqa: F401

DIGEST = {"channel": "fptchat",
          "digest": {"recipient_field": "assignee_email",
                     "title": "Có {count} ticket sắp quá hạn",
                     "line": "• {key} — {summary} (hạn {duedate})"}}
ITEMS = [
    {"key": "AMS-1", "summary": "Lỗi A", "duedate": "2026-10-30", "assignee_email": "a@corp.test"},
    {"key": "AMS-2", "summary": "Lỗi B", "assignee_email": " A@corp.test "},
    {"key": "AMS-3", "summary": "Lỗi C", "duedate": "2026-11-01", "assignee_email": "b@corp.test"},
    {"key": "AMS-4", "summary": "Không ai", "assignee_email": ""},
]


@pytest.fixture
def domains(pg_store):
    from services.runtime import notify_recipient_policy as rp

    rp.set_domains(pg_store, TENANT, ["corp.test"])


def _run(store, run_id: str, items, *, initiator: str = "finance.lead") -> dict:
    from services.runtime.activities.notify_send import notify_send

    ctx = {"run_id": run_id, "task_id": STEP, "store": store, "initiator": initiator}
    return asyncio.run(notify_send(ctx, _step_config=DIGEST, items=items))["notify_receipt"]


def _by_recipient(sent) -> dict[str, str]:
    return {s["body"]["userEmails"][0]: s["body"]["text"] for s in sent}


def test_one_message_per_recipient_with_only_their_lines(pg_store, fptchat, domains):
    sent, _ = fptchat
    run_id = _seed(pg_store, approval=True)
    out = _run(pg_store, run_id, ITEMS)
    assert out["status"] == "sent" and out["recipients_count"] == 2 and out["groups"] == 2
    msgs = _by_recipient(sent)
    assert set(msgs) == {"a@corp.test", "b@corp.test"}
    assert "Có 2 ticket" in msgs["a@corp.test"] and "AMS-1" in msgs["a@corp.test"]
    assert "• AMS-2 — Lỗi B (hạn —)" in msgs["a@corp.test"]
    assert "AMS-3" not in msgs["a@corp.test"] and f"/runs/{run_id}" in msgs["a@corp.test"]
    assert "Có 1 ticket" in msgs["b@corp.test"] and "AMS-1" not in msgs["b@corp.test"]
    with pg_store._conn() as c:
        rows = pg_store._fetchall(c, "SELECT step_id FROM notify_sends WHERE run_id=%s",
                                  (run_id,))
    assert all("@" not in r["step_id"] and r["step_id"].startswith(STEP + "#") for r in rows)


def test_retry_after_success_sends_nothing_again(pg_store, fptchat, domains):
    sent, _ = fptchat
    run_id = _seed(pg_store, approval=True)
    _run(pg_store, run_id, ITEMS)
    again = _run(pg_store, run_id, ITEMS)
    assert again["status"] == "already_sent" and again["recipients_count"] == 0
    assert len(sent) == 2


def test_failed_recipient_is_resent_alone_on_retry(pg_store, fptchat, domains):
    sent, state = fptchat
    run_id = _seed(pg_store, approval=True)
    state["status"] = 500
    with pytest.raises(RuntimeError, match="NOTIFY_SEND_FAILED"):
        _run(pg_store, run_id, ITEMS[:1])
    state["status"] = 200
    assert _run(pg_store, run_id, ITEMS)["status"] == "sent"
    assert [s["body"]["userEmails"] for s in sent] == [["a@corp.test"], ["a@corp.test"],
                                                       ["b@corp.test"]]


def test_recipient_outside_allowed_domain_is_refused_and_audited(pg_store, fptchat, domains):
    sent, _ = fptchat
    run_id = _seed(pg_store, approval=True)
    items = ITEMS[:1] + [{"key": "AMS-9", "assignee_email": "x@evil.test"}]
    out = _run(pg_store, run_id, items)
    assert out["status"] == "partial" and out["refused_count"] == 1
    assert list(_by_recipient(sent)) == ["a@corp.test"]
    (refused,) = _audits(pg_store, run_id, "notify.send.extras_refused")
    assert "evil" not in str(refused["payload_json"])


def test_no_guarded_approval_upstream_sends_nothing(pg_store, fptchat, domains):
    sent, _ = fptchat
    run_id = _seed(pg_store, approval=False)
    with pytest.raises(PermissionError, match="NOTIFY_DIGEST_NOT_APPROVED"):
        _run(pg_store, run_id, ITEMS)
    assert sent == []
    assert _audits(pg_store, run_id, "notify.send.extras_blocked")


def test_zero_items_is_skipped(pg_store, fptchat, domains):
    sent, _ = fptchat
    run_id = _seed(pg_store, approval=True)
    assert _run(pg_store, run_id, [])["status"] == "skipped"
    assert sent == []


def test_trial_is_dry_run(pg_store, fptchat, domains):
    sent, _ = fptchat
    run_id = _seed(pg_store, approval=True)
    assert _run(pg_store, run_id, ITEMS, initiator="trial")["status"] == "dry_run"
    assert sent == []


def test_frame_envelope_items_are_sent_as_their_rows(pg_store, fptchat, domains):
    """A table with column lineage crosses the activity boundary as a frame envelope
    (``perf.table_transport.frame_to_inline``), not a bare list (HR-07b on CI)."""
    from services.runtime.perf.table_transport import FRAME_ENVELOPE_KIND

    sent, _ = fptchat
    run_id = _seed(pg_store, approval=True)
    envelope = {"__kind__": FRAME_ENVELOPE_KIND, "columns": list(ITEMS[0]), "records": ITEMS,
                "_column_lineage": {"assignee_email": {"op": "derive"}}}
    out = _run(pg_store, run_id, envelope)
    assert out["status"] == "sent" and out["recipients_count"] == 2
    assert set(_by_recipient(sent)) == {"a@corp.test", "b@corp.test"}


def test_group_items_reads_a_frame_envelope_like_its_rows():
    """Pure (no PG): the one seam every digest row goes through."""
    from services.runtime.activities.notify_digest import group_items
    from services.runtime.perf.table_transport import FRAME_ENVELOPE_KIND

    envelope = {"__kind__": FRAME_ENVELOPE_KIND, "columns": list(ITEMS[0]), "records": ITEMS}
    assert group_items(envelope, "assignee_email", 10) == group_items(ITEMS, "assignee_email", 10)
    with pytest.raises(ValueError, match="NOTIFY_DIGEST_ITEMS_NOT_LIST"):
        group_items({"key": "x"}, "assignee_email", 10)


def test_empty_frame_envelope_is_skipped(pg_store, fptchat, domains):
    from services.runtime.perf.table_transport import FRAME_ENVELOPE_KIND

    sent, _ = fptchat
    run_id = _seed(pg_store, approval=True)
    empty = {"__kind__": FRAME_ENVELOPE_KIND, "columns": ["key", "assignee_email"],
             "records": []}
    assert _run(pg_store, run_id, empty)["status"] == "skipped"
    assert sent == []


def _bot_config(monkeypatch, token: str | None):
    """``DIGEST`` with ``config.bot`` and a vault double holding ``token`` (None = absent)."""
    from services.tests.test_notify_bots import _Vault
    from services.notifications import bots

    vault = _Vault()
    if token:
        bots.put_token(vault, tenant_id=TENANT, name="flc_ban_nhan_su", token=token, actor="a")
    monkeypatch.setattr("services.runtime.session_vault.SessionVault", lambda *a, **k: vault)
    monkeypatch.setattr(sys.modules[__name__], "DIGEST", {**DIGEST, "bot": "flc_ban_nhan_su"})


def test_digest_speaks_with_the_steps_named_bot(pg_store, fptchat, domains, monkeypatch):
    """R-23: the step's ``config.bot`` token is the one in the bot-API URL."""
    sent, _ = fptchat
    _bot_config(monkeypatch, "flc-tok")
    run_id = _seed(pg_store, approval=True)
    assert _run(pg_store, run_id, ITEMS)["status"] == "sent"
    assert sent and all("/bot/flc-tok/send-message" in s["path"] for s in sent)


def test_digest_with_an_unconfigured_bot_sends_nothing(pg_store, fptchat, domains, monkeypatch):
    sent, _ = fptchat
    _bot_config(monkeypatch, None)
    run_id = _seed(pg_store, approval=True)
    with pytest.raises(ValueError, match="NOTIFY_BOT_NOT_CONFIGURED"):
        _run(pg_store, run_id, ITEMS)
    assert sent == []


@pytest.mark.parametrize("items,code", [
    ({"key": "x"}, "NOTIFY_DIGEST_ITEMS_NOT_LIST"),
    (["x"], "NOTIFY_DIGEST_ITEM_NOT_OBJECT")])
def test_bad_items_fail_loud(pg_store, fptchat, domains, items, code):
    sent, _ = fptchat
    run_id = _seed(pg_store, approval=True)
    with pytest.raises(ValueError, match=code):
        _run(pg_store, run_id, items)
    assert sent == []


def test_too_many_recipients_fail_loud(pg_store, fptchat, domains):
    from services.runtime.activities.notify_digest import group_items

    items = [{"e": f"u{i}@corp.test"} for i in range(3)]
    with pytest.raises(ValueError, match="NOTIFY_DIGEST_TOO_MANY_RECIPIENTS"):
        group_items(items, "e", 2)


def test_lint_reports_bad_digest_shape():
    from services.runtime.activities.notify_digest import digest_config_problems
    from services.runtime.workforce_seed.data_flow import check_workflow

    step = {"id": "n", "type": "activity", "activity": "notify_send", "inputs": {},
            "config": {"digest": {"max_recipients": 500}}}
    problems = digest_config_problems(step)
    assert len(problems) == 3  # recipient_field, max_recipients, inputs.items
    assert any("NOTIFY_DIGEST_CONFIG" in p for p in check_workflow([], [step]))
    good = {**step, "inputs": {"items": "${s.issues}"},
            "config": {"digest": {"recipient_field": "assignee_email"}}}
    assert digest_config_problems(good) == []


def test_policy_falls_back_to_run_owner_domain_without_tenant_list(pg_store, fptchat,
                                                                   monkeypatch):
    """Review Pass 1 (P1): no tenant domain list and no stored owner row (a scheduled
    AMS run) ⇒ the run owner's directory address is the policy input, as in the summary
    path — not "refuse every assignee". RED when ``owner_emails`` is dropped."""
    from services.runtime.activities import notify_send as ns

    sent, _ = fptchat
    run_id = _seed(pg_store, approval=True, owner_email=None)
    monkeypatch.setattr(ns, "_keycloak_email", lambda username: "owner@corp.test")
    out = _run(pg_store, run_id, ITEMS)
    assert out["status"] == "sent" and out["refused_count"] == 0
    assert set(_by_recipient(sent)) == {"a@corp.test", "b@corp.test"}
