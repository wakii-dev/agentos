"""Issue #2048: a ``notify_send`` step reads ``config.recipients`` to choose who it addresses.

Runs on the real migrated PostgreSQL (``pg_store``) and the real FPT Chat client — only the
HTTP transport is a stub (same harness as ``test_teach_rec_notify.py``). Each test is red
when the rule it names is removed:

* no ``recipients`` ⇒ the run owner, exactly as before (default ``["owner"]``);
* ``initiator`` ⇒ ONLY the person who pressed run — a handoff / scheduler / ticket-poll run
  yields nobody and never falls back to the workflow owner;
* ``input:<field>`` ⇒ the run input's address (or a Keycloak username), as an EXTRA: the
  tenant's recipient-domain policy and the guarded-approval proof both apply;
* an unknown token ⇒ ``NOTIFY_RECIPIENT_INVALID`` (permanent, nothing sent);
* nobody ⇒ the existing ``no_recipient`` path (``on_failure=report`` ⇒ failed receipt).
"""
from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from services.runtime.activities import notify_targets as nt

TENANT = "fptshop"
OWNER = "finance.lead"
OWNER_EMAIL = "owner@corp.test"
PERSON = "chat.user"
PERSON_EMAIL = "chat.user@corp.test"
MONITOR_EMAIL = "monitor@corp.test"
OUTSIDER = "someone@other.test"
WF = "wf_notify_targets"
STEP = "notify_0"
TOKENS = ["initiator", "input:monitor"]


def _definition(*, approval: bool) -> dict:
    steps = [{"id": "work_0", "type": "ai_generated", "title": "Việc"}]
    if approval:
        steps.append({"id": "gate_0", "type": "approval", "title": "Duyệt", "guard": "True",
                      "depends_on": ["work_0"]})
    steps.append({"id": STEP, "type": "activity", "activity": "notify_send", "title": "Báo",
                  "inputs": {}, "config": {}, "depends_on": ["gate_0" if approval else "work_0"]})
    return {"steps": steps}


def _seed(store, *, run_id: str, initiator: str, inputs: dict | None = None,
          approval: bool = True, person_row: str | None = None) -> str:
    """A workflow owned by ``OWNER`` (who has a stored ``owner`` address row) and one run."""
    from services.runtime import notify_recipient_policy as rp

    now = store._now()
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name, domain, status, tenant_id, owner_sub, "
                       "created_by, definition_json, created_at, updated_at) VALUES "
                       "(?,?,?,?,?,?,?,?,?,?) ON CONFLICT (id) DO UPDATE SET "
                       "definition_json=EXCLUDED.definition_json",
                    (WF, "Quy trình mẫu", "ams", "published", TENANT, OWNER, OWNER,
                     store._json(_definition(approval=approval)), now, now))
        store._exec(c, "INSERT INTO runs (run_id, tenant_id, workflow_id, status, initiator, "
                       "inputs_json, started_at) VALUES (?,?,?,?,?,?,?)",
                    (run_id, TENANT, WF, "running", initiator, store._json(inputs or {}), now))
        store._exec(c, "INSERT INTO notify_recipients (tenant_id, workflow_id, step_id, "
                       "email, role, added_by) VALUES (?,?,?,?,'owner',?) ON CONFLICT DO NOTHING",
                    (TENANT, WF, STEP, OWNER_EMAIL, OWNER))
        if person_row:
            store._exec(c, "INSERT INTO notify_recipients (tenant_id, workflow_id, step_id, "
                           "email, role, added_by) VALUES (?,?,?,?,'owner',?) "
                           "ON CONFLICT DO NOTHING", (TENANT, WF, STEP, person_row, PERSON))
    rp.set_domains(store, TENANT, ["corp.test"])  # the tenant's recipient-domain policy
    return run_id


@pytest.fixture
def fptchat(monkeypatch):
    """Records every bot-API request; the directory (Keycloak) answers from ``directory``."""
    from services.integrations.fptchat import client as fc
    from services.notifications import service
    from services.runtime.activities import notify_send as ns

    sent: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append({"path": request.url.path, "body": json.loads(request.content)})
        return httpx.Response(200, json={"result": {"messageId": 42}})

    monkeypatch.setattr(fc.httpx, "HTTPTransport", lambda **_: httpx.MockTransport(handler))
    monkeypatch.setattr(service, "_is_enabled", lambda tenant_id=None: True)
    monkeypatch.setattr(fc, "_cb_failure_count", 0)
    monkeypatch.setattr(fc, "_rate_buckets", {})
    directory: dict[str, str] = {}
    asked: list[str] = []

    def lookup(username: str):
        asked.append(username)
        return directory.get(username)

    monkeypatch.setattr(ns, "_keycloak_email", lookup)
    return sent, directory, asked


def _run(store, run_id: str, *, initiator: str, **config) -> dict:
    from services.runtime.activities.notify_send import notify_send

    ctx = {"run_id": run_id, "task_id": STEP, "store": store, "initiator": initiator,
           "inputs": {}, "vars": {"chain": TENANT}}
    return asyncio.run(notify_send(ctx, _step_config={"channel": "fptchat", **config}))


def _events(store, run_id: str) -> list[str]:
    with store._conn() as c:
        rows = store._fetchall(c, "SELECT event_type FROM audit_events WHERE run_id=%s "
                                  "AND event_type LIKE 'notify.send.%%' ORDER BY id", (run_id,))
    return [dict(r)["event_type"] for r in rows]


# ── (a) default = owner, unchanged ───────────────────────────────────────────

@pytest.mark.parametrize("config", [{}, {"recipients": []}, {"recipients": ["owner"]}])
def test_without_recipients_the_run_owner_is_addressed_as_before(pg_store, fptchat, config):
    sent, _, _ = fptchat
    run_id = _seed(pg_store, run_id="r_a", initiator=OWNER)
    assert _run(pg_store, run_id, initiator=OWNER, **config)["notify_receipt"]["status"] == "sent"
    assert [m["body"]["userEmails"] for m in sent] == [[OWNER_EMAIL]]


def test_a_scheduled_run_still_addresses_the_workflow_owner_by_default(pg_store, fptchat):
    sent, _, _ = fptchat
    run_id = _seed(pg_store, run_id="r_a2", initiator="scheduler")
    _run(pg_store, run_id, initiator="scheduler")
    assert sent[0]["body"]["userEmails"] == [OWNER_EMAIL]


# ── (b) the person who pressed run ───────────────────────────────────────────

def test_initiator_token_addresses_the_person_who_pressed_run(pg_store, fptchat):
    sent, directory, asked = fptchat
    directory[PERSON] = PERSON_EMAIL
    run_id = _seed(pg_store, run_id="r_b", initiator=PERSON)
    receipt = _run(pg_store, run_id, initiator=PERSON, recipients=TOKENS)["notify_receipt"]
    assert receipt["status"] == "sent"
    assert [m["body"]["userEmails"] for m in sent] == [[PERSON_EMAIL]]  # not the owner
    assert asked == [PERSON]


def test_initiator_address_comes_from_its_stored_owner_row_first(pg_store, fptchat):
    sent, _, asked = fptchat
    run_id = _seed(pg_store, run_id="r_b2", initiator=PERSON, person_row="Chat.User@corp.test")
    _run(pg_store, run_id, initiator=PERSON, recipients=["initiator"])
    assert sent[0]["body"]["userEmails"] == [PERSON_EMAIL] and asked == []


def test_initiator_and_monitor_both_get_it_behind_an_approval(pg_store, fptchat):
    sent, directory, _ = fptchat
    directory[PERSON] = PERSON_EMAIL
    run_id = _seed(pg_store, run_id="r_b3", initiator=PERSON, inputs={"monitor": MONITOR_EMAIL})
    _run(pg_store, run_id, initiator=PERSON, recipients=TOKENS)
    assert sent[0]["body"]["userEmails"] == [PERSON_EMAIL, MONITOR_EMAIL]


# ── (c) a run no person started: the ticket's Monitor, never the workflow owner ───

@pytest.mark.parametrize("initiator", ["handoff", "scheduler", "ticket_poll"])
def test_non_person_run_goes_to_the_monitor_and_never_the_workflow_owner(
        pg_store, fptchat, initiator):
    sent, _, _ = fptchat
    run_id = _seed(pg_store, run_id="r_c", initiator=initiator,
                   inputs={"monitor": "  Monitor@Corp.test "})
    _run(pg_store, run_id, initiator=initiator, recipients=TOKENS)
    assert [m["body"]["userEmails"] for m in sent] == [[MONITOR_EMAIL]]


# ── (d) nobody: the existing no_recipient path, no fallback ──────────────────

@pytest.mark.parametrize("inputs", [{}, {"monitor": ""}, {"monitor": "   "}, {"monitor": 90001},
                                    {"monitor": ["a@corp.test"]}])
def test_handoff_without_a_monitor_reaches_nobody_not_even_the_owner(pg_store, fptchat, inputs):
    sent, _, asked = fptchat
    run_id = _seed(pg_store, run_id="r_d", initiator="handoff", inputs=inputs)
    receipt = _run(pg_store, run_id, initiator="handoff", recipients=TOKENS,
                   on_failure="report")["notify_receipt"]
    assert (receipt["status"], receipt["error"]) == ("failed", "NOTIFY_NO_RECIPIENT")
    assert sent == [] and asked == []  # the workflow owner is never even looked up
    assert _events(pg_store, run_id) == ["notify.send.failed"]


def test_nobody_fails_the_step_in_fail_mode(pg_store, fptchat):
    sent, _, _ = fptchat
    run_id = _seed(pg_store, run_id="r_d2", initiator="handoff")
    with pytest.raises(ValueError, match="NOTIFY_NO_RECIPIENT"):
        _run(pg_store, run_id, initiator="handoff", recipients=TOKENS)
    assert sent == []


# ── (e) the monitor is an extra: the tenant domain policy applies ────────────

def test_a_monitor_outside_the_tenant_domains_is_refused(pg_store, fptchat):
    sent, directory, _ = fptchat
    directory[PERSON] = PERSON_EMAIL
    run_id = _seed(pg_store, run_id="r_e", initiator=PERSON, inputs={"monitor": OUTSIDER})
    _run(pg_store, run_id, initiator=PERSON, recipients=TOKENS)
    assert sent[0]["body"]["userEmails"] == [PERSON_EMAIL]
    assert _events(pg_store, run_id) == ["notify.send.extras_refused", "notify.send.sent"]


def test_an_outside_monitor_on_a_handoff_run_leaves_nobody(pg_store, fptchat):
    sent, _, _ = fptchat
    run_id = _seed(pg_store, run_id="r_e2", initiator="handoff", inputs={"monitor": OUTSIDER})
    receipt = _run(pg_store, run_id, initiator="handoff", recipients=TOKENS,
                   on_failure="report")["notify_receipt"]
    assert receipt["error"] == "NOTIFY_NO_RECIPIENT" and sent == []


# ── (f) the monitor is an extra: it needs a guarded approval upstream ────────

def test_without_a_guarded_approval_the_monitor_is_not_sent_to(pg_store, fptchat):
    sent, directory, _ = fptchat
    directory[PERSON] = PERSON_EMAIL
    run_id = _seed(pg_store, run_id="r_f", initiator=PERSON, approval=False,
                   inputs={"monitor": MONITOR_EMAIL})
    _run(pg_store, run_id, initiator=PERSON, recipients=TOKENS)
    assert sent[0]["body"]["userEmails"] == [PERSON_EMAIL]
    assert _events(pg_store, run_id) == ["notify.send.extras_blocked", "notify.send.sent"]


def test_a_handoff_run_without_an_approval_reaches_nobody(pg_store, fptchat):
    sent, _, _ = fptchat
    run_id = _seed(pg_store, run_id="r_f2", initiator="handoff", approval=False,
                   inputs={"monitor": MONITOR_EMAIL})
    receipt = _run(pg_store, run_id, initiator="handoff", recipients=TOKENS,
                   on_failure="report")["notify_receipt"]
    assert receipt["error"] == "NOTIFY_NO_RECIPIENT" and sent == []


# ── (g) unknown tokens ───────────────────────────────────────────────────────

@pytest.mark.parametrize("recipients", [["everyone"], ["owner", "Owner"], ["input:"],
                                        ["input:a-b"], [""], [None], [7], "owner"])
def test_an_unknown_token_is_a_permanent_error_and_nothing_is_sent(pg_store, fptchat,
                                                                   recipients):
    sent, _, _ = fptchat
    run_id = _seed(pg_store, run_id="r_g", initiator=OWNER)
    with pytest.raises(ValueError, match="NOTIFY_RECIPIENT_INVALID"):
        _run(pg_store, run_id, initiator=OWNER, recipients=recipients)
    assert sent == []


# ── (h) a monitor given as a username is looked up in Keycloak ────────────────

def test_a_monitor_username_is_resolved_through_the_directory(pg_store, fptchat):
    sent, directory, asked = fptchat
    directory["mon.user"] = MONITOR_EMAIL
    run_id = _seed(pg_store, run_id="r_h", initiator="handoff", inputs={"monitor": "mon.user"})
    _run(pg_store, run_id, initiator="handoff", recipients=TOKENS)
    assert sent[0]["body"]["userEmails"] == [MONITOR_EMAIL] and asked == ["mon.user"]


def test_an_unknown_monitor_username_reaches_nobody(pg_store, fptchat):
    sent, _, asked = fptchat
    run_id = _seed(pg_store, run_id="r_h2", initiator="handoff", inputs={"monitor": "ghost"})
    receipt = _run(pg_store, run_id, initiator="handoff", recipients=TOKENS,
                   on_failure="report")["notify_receipt"]
    assert receipt["error"] == "NOTIFY_NO_RECIPIENT" and sent == [] and asked == ["ghost"]


# ── table extras still add on top, once ──────────────────────────────────────

def test_table_extras_are_added_once_after_the_token_recipients(pg_store, fptchat):
    sent, directory, _ = fptchat
    directory[PERSON] = PERSON_EMAIL
    run_id = _seed(pg_store, run_id="r_x", initiator=PERSON, inputs={"monitor": MONITOR_EMAIL})
    with pg_store._conn() as c:
        for email in (MONITOR_EMAIL, "mate@corp.test"):
            pg_store._exec(c, "INSERT INTO notify_recipients (tenant_id, workflow_id, step_id, "
                              "email, role, added_by) VALUES (?,?,?,?,'extra',?)",
                           (TENANT, WF, STEP, email, OWNER))
    _run(pg_store, run_id, initiator=PERSON, recipients=TOKENS)
    # send_text sends a sorted, de-duplicated list: each address exactly once
    assert sent[0]["body"]["userEmails"] == sorted(
        [PERSON_EMAIL, MONITOR_EMAIL, "mate@corp.test"])


# ── notify_targets, pure ─────────────────────────────────────────────────────

def test_parse_tokens_defaults_dedupes_and_keeps_order():
    assert nt.parse_tokens(None) == nt.parse_tokens([]) == ("owner",)
    assert nt.parse_tokens([" initiator ", "input:monitor", "initiator"]) == (
        "initiator", "input:monitor")


def test_input_value_reads_the_parsed_dict_the_raw_dict_or_a_json_string():
    assert nt.input_value({"inputs": {"m": " a "}}, "m") == "a"
    assert nt.input_value({"inputs_json": {"m": "b"}}, "m") == "b"
    assert nt.input_value({"inputs_json": '{"m": "c"}'}, "m") == "c"
    assert nt.input_value({"inputs_json": "not json"}, "m") == ""
    assert nt.input_value({"inputs": {"m": 3}}, "m") == ""
    assert nt.input_value({}, "m") == ""


def test_resolve_targets_never_falls_back_to_the_workflow_owner():
    workflow = {"owner_sub": OWNER}
    asked: list[str] = []

    def directory(name: str):
        asked.append(name)
        return f"{name}@corp.test"

    run = {"initiator": "handoff", "inputs": {"monitor": "mon"}}
    assert nt.resolve_targets(("initiator", "input:monitor"), run, workflow, stored={},
                              directory=directory) == ([], ["mon@corp.test"])
    assert asked == ["mon"]
    # owner + initiator naming the same person: one address, one directory call
    asked.clear()
    run = {"initiator": PERSON}
    assert nt.resolve_targets(("owner", "initiator"), run, workflow, stored={},
                              directory=directory) == ([f"{PERSON}@corp.test"], [])
    assert asked == [PERSON]
    assert nt.person_usernames(("owner", "initiator", "input:monitor"), run,
                               workflow) == [PERSON]
