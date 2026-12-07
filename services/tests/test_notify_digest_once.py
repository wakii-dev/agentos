"""HR-07b T-7 (spec hr-07b-econtract-signing-reminder R-6, R-7, AD-10): ``notify_send``
digest with ``once_key`` / ``per_item`` / ``run_link``, the length check before the send
and ``on_failure: report``.

Offline part: the digest runs for real; its edges are fakes — ``send_text`` (records
every message), the per-run ``notify_sends`` ledger and the ``notify_once`` table (both
in-memory dicts with the same claim semantics), the owner lookup, the tenant policy and
the pinned definition. PG part (class ``TestNotifyOncePg``, real ``pg_store``): the
``notify_once`` claim / settle / already_sent SQL, a concurrent claim and the migration
run twice."""
from __future__ import annotations

import asyncio
import copy
import hashlib
import threading
from contextlib import contextmanager
from typing import Any

import pytest

STEP = "s07a"
TENANT = "t-hr"
WF = "wf_hr_07b"
RUN = "run-hr07b-1"
LINK = f"https://portal.test/runs/{RUN}"
APPROVED = {"steps": [{"id": "ap", "type": "approval", "guard": {"kind": "human"}},
                      {"id": STEP, "type": "activity", "depends_on": ["ap"]}]}
BASE = {"recipient_field": "email", "title": "Có {count} hồ sơ chờ ký",
        "line": "• {envelope_id} — {ten_tai_lieu}"}
ROWS = [
    {"envelope_id": "E1", "ten_tai_lieu": "HĐLĐ A", "email": "a@corp.test"},
    {"envelope_id": "E2", "ten_tai_lieu": "HĐLĐ B", "email": "b@corp.test"},
]


def _h12(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:12]


class _Store:
    """Only ``audit`` (and ``get_run`` for the ``notify_send`` entry) is reached: every
    DB edge of the digest is replaced by the in-memory fakes of ``env``."""

    def __init__(self) -> None:
        self.audits: list[tuple[str, dict]] = []

    def audit(self, *, event_type: str, run_id: str, tenant_id: str, payload: dict) -> None:
        self.audits.append((event_type, payload))

    def get_run(self, run_id: str) -> dict:
        return {"run_id": run_id, "tenant_id": TENANT, "workflow_id": WF}


@pytest.fixture
def env(monkeypatch):
    from services.notifications import service
    from services.runtime import notify_recipient_policy as rp
    from services.runtime import run_summary
    from services.runtime.activities import notify_digest as nd
    from services.runtime.activities import notify_once as no
    from services.runtime.activities import notify_send as ns
    from services.runtime.workflow_versions import runtime_load

    state: dict[str, Any] = {"sends": [], "outcomes": [], "ledger": {}, "once": {},
                             "metrics": [], "last_attempt": True}

    def send_text(recipients, text, *, tenant_id=None, trace_id="", channel="fptchat",
                  bot_token=None):  # d873a989 (#2319): the step's own FChat bot
        state["sends"].append({"to": list(recipients), "text": text, "trace": trace_id})
        outcome = state["outcomes"].pop(0) if state["outcomes"] else "sent"
        return service.NotificationResult(
            sent=outcome == "sent", outcome=outcome, trace_id=trace_id,
            message_id="m-1" if outcome == "sent" else None,
            error="" if outcome == "sent" else "http_500")

    monkeypatch.setattr(service, "send_text", send_text)
    monkeypatch.setattr(service, "channel_enabled", lambda tenant_id=None: True)
    monkeypatch.setattr(service, "count_send",
                        lambda channel, outcome: state["metrics"].append(outcome))
    monkeypatch.setattr(rp, "for_tenant", lambda store, tenant_id, owner_emails=():
                        rp.RecipientPolicy.of(["corp.test"]))
    monkeypatch.setattr(run_summary, "portal_run_link",
                        lambda run_id, tenant_id: f"https://portal.test/runs/{run_id}")
    monkeypatch.setattr(runtime_load, "definition_for_activity",
                        lambda store, workflow_id, run_id=None: (APPROVED, None))
    monkeypatch.setattr(nd, "_owner_email", lambda store, run, **kw: "owner@corp.test")
    monkeypatch.setattr(ns, "_last_attempt", lambda: state["last_attempt"])

    ledger, once = state["ledger"], state["once"]
    state.update(tx=0, claim_fault_at=None, held_elsewhere={})

    @contextmanager
    def _conn(self):
        """One fake transaction over both in-memory ledgers: rolled back on error."""
        state["tx"] += 1
        snap = copy.deepcopy((ledger, once))
        try:
            yield object()
        except BaseException:
            ledger.clear()
            ledger.update(snap[0])
            once.clear()
            once.update(snap[1])
            raise

    monkeypatch.setattr(_Store, "_conn", _conn, raising=False)
    monkeypatch.setattr(ns, "PREPARE_BASE_DELAY_S", 0.0)

    def _claim(store, *, run_id, step_id, tenant_id, channel):
        prev = ledger.get((run_id, step_id))
        if prev not in ("sent", "sending"):
            ledger[(run_id, step_id)] = "sending"
        return prev

    def _settle(store, *, run_id, step_id, status, count, message_id, error):
        ledger[(run_id, step_id)] = status

    monkeypatch.setattr(ns, "_claim", _claim)
    monkeypatch.setattr(ns, "_settle", _settle)

    def claim_many(store, *, tenant_id, workflow_id, once_keys, run_id, step_id):
        """Row by row (so a fault on key N leaves keys < N written in the fake
        transaction — the caller's rollback must undo them)."""
        prevs, held = {}, {}
        for n, k in enumerate(once_keys, start=1):
            if state["claim_fault_at"] == n:
                raise ConnectionError("db down")
            key = (tenant_id, workflow_id, no.key_hash(k))
            prev = state["held_elsewhere"].get(k) or once.get(key, {}).get("status")
            if prev in ("sent", "sending"):
                held[k] = prev
            else:
                once[key] = {"status": "sending", "error": None}
                prevs[k] = prev
        if held:
            raise no.OnceKeyHeld(held)
        return prevs

    def settle_many(store, *, tenant_id, workflow_id, once_keys, status, message_id, error):
        for k in once_keys:
            once[(tenant_id, workflow_id, no.key_hash(k))] = {"status": status,
                                                              "error": error}

    def already_sent(store, *, tenant_id, workflow_id, once_keys):
        out = {k: once.get((tenant_id, workflow_id, no.key_hash(k)), {}).get("status")
               for k in once_keys}
        return {k: s for k, s in out.items() if s in ("sent", "sending")}

    def record_failed(store, *, tenant_id, workflow_id, once_key, run_id, step_id, error):
        key = (tenant_id, workflow_id, no.key_hash(once_key))
        if once.get(key, {}).get("status") not in ("sent", "sending"):
            once[key] = {"status": "failed", "error": error}

    for name, fn in (("claim_many", claim_many), ("settle_many", settle_many),
                     ("already_sent", already_sent), ("record_failed", record_failed)):
        monkeypatch.setattr(no, name, fn)
    return state


def _digest(store, items, *, run_id: str = RUN, on_failure: str | None = None,
            **digest: Any) -> dict:
    from services.runtime.activities.notify_digest import run_digest

    config = {"channel": "fptchat", "digest": {**BASE, **digest}}
    kwargs = {} if on_failure is None else {"on_failure": on_failure}
    run = {"run_id": run_id, "tenant_id": TENANT, "workflow_id": WF}
    out = asyncio.run(run_digest({"run_id": run_id, "task_id": STEP}, store=store, run=run,
                                 config=config, channel="fptchat", items=items, **kwargs))
    return out["notify_receipt"]


# ── offline ──────────────────────────────────────────────────────────────────

def test_default_mode_unchanged(env):
    """No new key ⇒ the old message text, the old ledger keys, the old receipt shape
    (pinned literally — RED if render / grouping / keys drift)."""
    store = _Store()
    items = ROWS + [{"envelope_id": "E3", "email": " A@corp.test "}]
    out = _digest(store, items)
    assert out == {"status": "sent", "channel": "fptchat", "groups": 2,
                   "recipients_count": 2, "refused_count": 0, "duplicate_count": 0,
                   "ambiguous_count": 0}
    texts = {s["to"][0]: s["text"] for s in env["sends"]}
    assert texts["a@corp.test"] == ("Có 2 hồ sơ chờ ký\n• E1 — HĐLĐ A\n• E3 — —\n" + LINK)
    assert texts["b@corp.test"] == "Có 1 hồ sơ chờ ký\n• E2 — HĐLĐ B\n" + LINK
    assert set(env["ledger"]) == {(RUN, f"{STEP}#{_h12('a@corp.test')}"),
                                  (RUN, f"{STEP}#{_h12('b@corp.test')}")}
    assert env["once"] == {}


def test_render_without_link_has_no_link_line():
    from services.runtime.activities.notify_digest import render

    assert render(BASE, ROWS[:1], None) == "Có 1 hồ sơ chờ ký\n• E1 — HĐLĐ A"
    assert render(BASE, ROWS[:1], LINK).endswith("\n" + LINK)


def test_run_link_false_has_no_runs_path(env):
    _digest(_Store(), ROWS, run_link=False)
    assert len(env["sends"]) == 2
    assert all("/runs/" not in s["text"] for s in env["sends"])


def test_per_item_two_rows_same_email_two_messages(env):
    items = [ROWS[0], {**ROWS[1], "email": "a@corp.test"}]
    out = _digest(_Store(), items, per_item=True, once_key="{envelope_id}:lan1")
    assert out["status"] == "sent" and out["recipients_count"] == 2
    assert [s["to"] for s in env["sends"]] == [["a@corp.test"], ["a@corp.test"]]
    assert ["E1" in env["sends"][0]["text"], "E2" in env["sends"][0]["text"]] == [True, False]
    assert set(env["ledger"]) == {(RUN, f"{STEP}#{_h12('E1:lan1')}"),
                                  (RUN, f"{STEP}#{_h12('E2:lan1')}")}
    assert all(v["status"] == "sent" for v in env["once"].values()) and len(env["once"]) == 2


def test_once_key_skips_already_sent_across_runs(env):
    from services.runtime.activities import notify_once as no

    env["once"][(TENANT, WF, no.key_hash("E1:lan1"))] = {"status": "sent", "error": None}
    out = _digest(_Store(), ROWS, run_id="run-day-2", once_key="{envelope_id}:lan1")
    assert [s["to"] for s in env["sends"]] == [["b@corp.test"]]
    assert out["status"] == "sent" and out["duplicate_count"] == 1
    assert "duplicate" in env["metrics"]


def test_second_run_same_data_sends_nothing(env):
    """R-6: two runs over the same rows ⇒ the second sends 0 and counts duplicates."""
    _digest(_Store(), ROWS, per_item=True, once_key="{envelope_id}:lan1")
    out = _digest(_Store(), ROWS, run_id="run-day-2", per_item=True,
                  once_key="{envelope_id}:lan1")
    assert len(env["sends"]) == 2
    assert out["status"] == "already_sent" and out["recipients_count"] == 0
    assert out["duplicate_count"] == 2


def test_grouped_once_key_message_holds_only_unsent_rows(env):
    """AD-10, ``per_item: false``: the e-mail's message lists only its unsent rows."""
    from services.runtime.activities import notify_once as no

    items = [ROWS[0], {**ROWS[1], "email": "a@corp.test"}]
    env["once"][(TENANT, WF, no.key_hash("E1:lan1"))] = {"status": "sent", "error": None}
    _digest(_Store(), items, run_id="run-day-2", once_key="{envelope_id}:lan1")
    (msg,) = env["sends"]
    assert "E2" in msg["text"] and "E1" not in msg["text"] and "Có 1 hồ sơ" in msg["text"]
    assert env["once"][(TENANT, WF, no.key_hash("E2:lan1"))]["status"] == "sent"


def test_failed_once_row_is_resent_next_run(env):
    env["outcomes"] = ["sent", "http_error"]
    with pytest.raises(RuntimeError, match="NOTIFY_SEND_FAILED"):
        _digest(_Store(), ROWS, per_item=True, once_key="{envelope_id}:lan1")
    out = _digest(_Store(), ROWS, run_id="run-day-2", per_item=True,
                  once_key="{envelope_id}:lan1")
    assert [s["to"] for s in env["sends"]] == [["a@corp.test"], ["b@corp.test"],
                                               ["b@corp.test"]]
    assert out["status"] == "sent" and out["duplicate_count"] == 1


def test_too_long_not_sent_reported(env):
    from services.integrations.fptchat.client import _MAX_MESSAGE_LEN
    from services.runtime.activities import notify_once as no

    store = _Store()
    title_len = len("Có 1 hồ sơ chờ ký\n• E1 — ")
    long_row = {**ROWS[0], "ten_tai_lieu": "x" * (_MAX_MESSAGE_LEN + 1 - title_len)}
    out = _digest(store, [long_row], on_failure="report", per_item=True, run_link=False,
                  once_key="{envelope_id}:lan1")
    assert env["sends"] == []
    assert out["status"] == "failed" and out["failed_keys"] == [f"{STEP}#{_h12('E1:lan1')}"]
    assert out["errors"] == {f"{STEP}#{_h12('E1:lan1')}":
                             f"NOTIFY_MESSAGE_TOO_LONG:{_MAX_MESSAGE_LEN + 1}"}
    assert env["once"][(TENANT, WF, no.key_hash("E1:lan1"))] == {
        "status": "failed", "error": f"NOTIFY_MESSAGE_TOO_LONG:{_MAX_MESSAGE_LEN + 1}"}
    assert "reported" in env["metrics"]
    failed = [p for e, p in store.audits if e == "notify.send.failed"]
    assert failed and "E1" not in str(failed) and "a@corp.test" not in str(failed)


def _three_with_long_middle() -> tuple[list[dict], int]:
    """a, b, c — b's message one character over the limit (``run_link`` off)."""
    from services.integrations.fptchat.client import _MAX_MESSAGE_LEN

    title_len = len("Có 1 hồ sơ chờ ký\n• E2 — ")
    rows = [ROWS[0], {**ROWS[1], "ten_tai_lieu": "x" * (_MAX_MESSAGE_LEN + 1 - title_len)},
            {"envelope_id": "E3", "ten_tai_lieu": "HĐLĐ C", "email": "c@corp.test"}]
    return rows, _MAX_MESSAGE_LEN + 1


def test_too_long_fail_mode_sends_the_others_then_raises(env):
    """I-2: the over-long message is neither sent nor cut, the two others still go out,
    then the step fails loud (non-retryable ``ValueError``) with the length."""
    from services.runtime.activities import notify_once as no

    rows, n = _three_with_long_middle()
    with pytest.raises(ValueError, match=f"^NOTIFY_MESSAGE_TOO_LONG:{n}:"):
        _digest(_Store(), rows, run_link=False, per_item=True, once_key="{envelope_id}:lan1")
    assert [s["to"] for s in env["sends"]] == [["a@corp.test"], ["c@corp.test"]]
    assert env["once"][(TENANT, WF, no.key_hash("E2:lan1"))]["status"] == "failed"
    assert {v["status"] for k, v in env["once"].items()
            if k[2] != no.key_hash("E2:lan1")} == {"sent"}


def test_too_long_report_mode_partial_receipt(env):
    rows, n = _three_with_long_middle()
    out = _digest(_Store(), rows, run_link=False, on_failure="report")
    assert [s["to"] for s in env["sends"]] == [["a@corp.test"], ["c@corp.test"]]
    assert out["status"] == "partial" and out["recipients_count"] == 2
    assert out["errors"] == {f"{STEP}#{_h12('b@corp.test')}": f"NOTIFY_MESSAGE_TOO_LONG:{n}"}
    assert "b@corp.test" not in str(out)


def test_claim_fault_on_second_key_leaves_no_sending_row(env):
    """I-1: one message, two once keys; the claim fails on key 2 ⇒ the whole claim
    (its ``notify_sends`` row and key 1) is rolled back — nothing ``sending``, no send."""
    items = [ROWS[0], {**ROWS[1], "email": "a@corp.test"}]
    env["claim_fault_at"] = 2
    with pytest.raises(RuntimeError, match="NOTIFY_RETRY_EXHAUSTED"):
        _digest(_Store(), items, once_key="{envelope_id}:lan1")
    assert env["sends"] == []
    assert env["once"] == {} and env["ledger"] == {}
    env["claim_fault_at"] = None  # the fault clears ⇒ the next run tells both rows
    out = _digest(_Store(), items, run_id="run-day-2", once_key="{envelope_id}:lan1")
    assert out["status"] == "sent" and len(env["sends"]) == 1
    assert {v["status"] for v in env["once"].values()} == {"sent"} and len(env["once"]) == 2


def test_key_held_by_another_run_rolls_back_the_message(env):
    """A concurrent run holds key 2 (``sending``): key 1 is not left ``sending``, the
    ``notify_sends`` row is not left behind, nothing is sent, counted ambiguous."""
    items = [ROWS[0], {**ROWS[1], "email": "a@corp.test"}]
    env["held_elsewhere"] = {"E2:lan1": "sending"}
    out = _digest(_Store(), items, once_key="{envelope_id}:lan1")
    assert env["sends"] == [] and env["once"] == {} and env["ledger"] == {}
    assert out["status"] == "ambiguous" and out["ambiguous_count"] == 1
    assert out["duplicate_count"] == 0


def test_stuck_sending_rows_count_ambiguous_not_duplicate(env):
    from services.runtime.activities import notify_once as no

    env["once"][(TENANT, WF, no.key_hash("E1:lan1"))] = {"status": "sent", "error": None}
    env["once"][(TENANT, WF, no.key_hash("E2:lan1"))] = {"status": "sending", "error": None}
    items = ROWS + [{"envelope_id": "E3", "ten_tai_lieu": "HĐLĐ C", "email": "c@corp.test"}]
    store = _Store()
    out = _digest(store, items, run_id="run-day-2", once_key="{envelope_id}:lan1")
    assert [s["to"] for s in env["sends"]] == [["c@corp.test"]]
    assert out["duplicate_count"] == 1 and out["ambiguous_count"] == 1
    assert out["status"] == "partial"
    dups = sorted((p["previous"], p["rows_count"]) for e, p in store.audits
                  if e == "notify.send.duplicate")
    assert dups == [("sending", 1), ("sent", 1)]


def test_claim_and_settle_are_one_transaction_each(env):
    _digest(_Store(), ROWS[:1], per_item=True, once_key="{envelope_id}:lan1")
    assert env["tx"] == 2  # claim (notify_sends + notify_once) · settle (both)


def test_exactly_limit_sent(env):
    from services.integrations.fptchat.client import _MAX_MESSAGE_LEN

    title_len = len("Có 1 hồ sơ chờ ký\n• E1 — ")
    row = {**ROWS[0], "ten_tai_lieu": "x" * (_MAX_MESSAGE_LEN - title_len)}
    out = _digest(_Store(), [row], run_link=False)
    assert out["status"] == "sent"
    assert len(env["sends"][0]["text"]) == _MAX_MESSAGE_LEN


def test_report_mode_failure_does_not_raise(env):
    store = _Store()
    env["outcomes"] = ["sent", "http_error"]
    out = _digest(store, ROWS, on_failure="report", per_item=True,
                  once_key="{envelope_id}:lan1")
    assert out["status"] == "partial" and out["recipients_count"] == 1
    assert out["failed_keys"] == [f"{STEP}#{_h12('E2:lan1')}"]
    assert "reported" in env["metrics"]
    payloads = [p for e, p in store.audits if e == "notify.send.failed"]
    assert payloads and all(p.get("on_failure") == "report" for p in payloads)


def test_report_mode_not_last_attempt_still_raises(env):
    env["outcomes"] = ["http_error"]
    env["last_attempt"] = False
    with pytest.raises(RuntimeError, match="NOTIFY_SEND_FAILED"):
        _digest(_Store(), ROWS[:1], on_failure="report")


def test_notify_send_passes_on_failure_to_digest(env):
    from services.runtime.activities.notify_send import notify_send

    env["outcomes"] = ["http_error"]
    cfg = {"channel": "fptchat", "on_failure": "report", "digest": dict(BASE)}
    ctx = {"run_id": RUN, "task_id": STEP, "store": _Store(), "initiator": "hr.lead"}
    out = asyncio.run(notify_send(ctx, _step_config=cfg, items=ROWS[:1]))["notify_receipt"]
    assert out["status"] == "failed"
    assert out["failed_keys"] == [f"{STEP}#{_h12('a@corp.test')}"]


def test_empty_once_key_row_is_an_error(env):
    rows = [ROWS[0], {**ROWS[1], "envelope_id": " "}]
    with pytest.raises(ValueError, match="NOTIFY_ONCE_KEY_EMPTY"):
        _digest(_Store(), rows, per_item=True, once_key="{envelope_id}:lan1")
    assert env["sends"] == []
    out = _digest(_Store(), [ROWS[0], {"email": "b@corp.test"}], on_failure="report",
                  per_item=True, once_key="{envelope_id}:lan1")
    assert out["status"] == "partial" and out["failed_keys"] == [f"{STEP}#row1"]
    assert out["errors"] == {f"{STEP}#row1": "NOTIFY_ONCE_KEY_EMPTY"}
    assert [s["to"] for s in env["sends"]] == [["a@corp.test"]]


def test_bad_config_types_listed():
    from services.runtime.activities.notify_digest import digest_config_problems

    step = {"id": "n", "inputs": {"items": "${s.rows}"},
            "config": {"digest": {"recipient_field": "email", "once_key": 5,
                                  "per_item": "yes", "run_link": 1}}}
    problems = digest_config_problems(step)
    assert len(problems) == 3
    assert any("once_key" in p for p in problems)
    assert any("per_item" in p for p in problems)
    assert any("run_link" in p for p in problems)
    lonely = {**step, "config": {"digest": {"recipient_field": "email", "per_item": True}}}
    assert any("per_item" in p and "once_key" in p for p in digest_config_problems(lonely))
    good = {**step, "config": {"digest": {"recipient_field": "email", "per_item": True,
                                          "once_key": "{envelope_id}:lan1",
                                          "run_link": False}}}
    assert digest_config_problems(good) == []


def test_report_field_lists_every_row_not_told(env):
    """B 2026-11-23: ``report_field`` ⇒ ``failed_rows`` names the rows NOT told (refused
    send, over-long, domain refused, empty key) by that column, never the address."""
    from services.integrations.fptchat.client import _MAX_MESSAGE_LEN

    env["outcomes"] = ["sent", "http_error"]
    title_len = len("Có 1 hồ sơ chờ ký\n• E4 — ")
    rows = ROWS + [
        {"envelope_id": "E3", "ten_tai_lieu": "HĐLĐ C", "email": "c@other.test"},
        {"envelope_id": "E4", "ten_tai_lieu": "x" * (_MAX_MESSAGE_LEN + 1 - title_len),
         "email": "d@corp.test"},
        {"ten_tai_lieu": "HĐLĐ E", "email": "e@corp.test"}]
    out = _digest(_Store(), rows, on_failure="report", per_item=True, run_link=False,
                  once_key="{envelope_id}:lan1", report_field="envelope_id")
    got = {(r["envelope_id"], r["error"].split(":")[0]) for r in out["failed_rows"]}
    assert got == {("E2", "NOTIFY_SEND_FAILED"), ("E3", "NOTIFY_RECIPIENT_REFUSED"),
                   ("E4", "NOTIFY_MESSAGE_TOO_LONG"), (None, "NOTIFY_ONCE_KEY_EMPTY")}
    assert "@" not in str(out["failed_rows"])
    assert [s["to"] for s in env["sends"]] == [["a@corp.test"], ["b@corp.test"]]


def test_report_field_absent_keeps_receipt_shape_and_empty_list_when_all_sent(env):
    out = _digest(_Store(), ROWS, per_item=True, once_key="{envelope_id}:lan1")
    assert "failed_rows" not in out
    out = _digest(_Store(), ROWS, run_id="run-2", per_item=True,
                  once_key="{envelope_id}:lan2", report_field="envelope_id")
    assert out["status"] == "sent" and out["failed_rows"] == []


def test_report_field_must_be_a_column_name():
    from services.runtime.activities.notify_digest import digest_config_problems

    step = {"id": "n", "inputs": {"items": "${s.rows}"},
            "config": {"digest": {"recipient_field": "email", "report_field": " "}}}
    assert any("report_field" in p for p in digest_config_problems(step))


# ── PG (real pg_store) ───────────────────────────────────────────────────────

class TestNotifyOncePg:
    """``notify_once`` SQL on a real cloned DB (the ``pg_store`` fixture)."""

    KW = {"tenant_id": TENANT, "workflow_id": WF, "once_key": "E1:lan1"}

    def test_claim_first_then_duplicate(self, pg_store):
        from services.runtime.activities import notify_once as no

        assert no.claim(pg_store, **self.KW, run_id="r1", step_id=STEP) is None
        assert no.claim(pg_store, **self.KW, run_id="r2", step_id=STEP) == "sending"
        no.settle(pg_store, **self.KW, status="sent", message_id="m-1", error=None)
        assert no.claim(pg_store, **self.KW, run_id="r3", step_id=STEP) == "sent"
        assert no.already_sent(pg_store, tenant_id=TENANT, workflow_id=WF,
                               once_keys=["E1:lan1", "E2:lan1"]) == {"E1:lan1": "sent"}
        with pg_store._conn() as c:
            row = dict(pg_store._fetchone(c, "SELECT * FROM notify_once"))
        assert row["once_key_hash"] == no.key_hash("E1:lan1") and "E1" not in str(row)

    def test_failed_can_retry(self, pg_store):
        from services.runtime.activities import notify_once as no

        assert no.claim(pg_store, **self.KW, run_id="r1", step_id=STEP) is None
        no.settle(pg_store, **self.KW, status="failed", message_id=None, error="http_500")
        assert no.already_sent(pg_store, tenant_id=TENANT, workflow_id=WF,
                               once_keys=["E1:lan1"]) == {}
        assert no.claim(pg_store, **self.KW, run_id="r2", step_id=STEP) == "failed"
        with pg_store._conn() as c:
            row = dict(pg_store._fetchone(c, "SELECT status, attempts, run_id, error "
                                             "FROM notify_once"))
        assert row == {"status": "sending", "attempts": 2, "run_id": "r2", "error": None}
        no.record_failed(pg_store, **self.KW, run_id="r2", step_id=STEP, error="x")
        assert no.claim(pg_store, **self.KW, run_id="r3", step_id=STEP) == "sending"

    def test_concurrent_claim_one_wins(self, pg_store):
        from services.runtime.activities import notify_once as no

        barrier = threading.Barrier(2)
        results: list[Any] = []

        def worker(run_id: str) -> None:
            barrier.wait()
            results.append(no.claim(pg_store, **self.KW, run_id=run_id, step_id=STEP))

        threads = [threading.Thread(target=worker, args=(f"r{i}",)) for i in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)
        assert sorted(results, key=str) == [None, "sending"]

    def test_tenant_inherited_from_workflow_when_blank(self, pg_store):
        from services.runtime.activities import notify_once as no
        from services.runtime.tenant_stamp import HO_TENANT

        kw = {**self.KW, "tenant_id": ""}
        assert no.claim(pg_store, **kw, run_id="r1", step_id=STEP) is None
        no.settle(pg_store, **kw, status="sent", message_id=None, error=None)
        assert no.already_sent(pg_store, tenant_id="", workflow_id=WF,
                               once_keys=["E1:lan1"]) == {"E1:lan1": "sent"}
        with pg_store._conn() as c:
            row = dict(pg_store._fetchone(c, "SELECT tenant_id, status FROM notify_once"))
        assert row == {"tenant_id": HO_TENANT, "status": "sent"}  # no workflows row

    def test_claim_many_all_or_nothing(self, pg_store):
        """I-1: one key held ⇒ OnceKeyHeld, the other keys of the message NOT claimed;
        ``sending`` rows are reported as such by ``already_sent``."""
        from services.runtime.activities import notify_once as no

        assert no.claim(pg_store, **self.KW, run_id="r1", step_id=STEP) is None
        many = {"tenant_id": TENANT, "workflow_id": WF, "run_id": "r2", "step_id": STEP}
        with pytest.raises(no.OnceKeyHeld) as held:
            no.claim_many(pg_store, **many, once_keys=["E2:lan1", "E1:lan1", "E3:lan1"])
        assert held.value.statuses == {"E1:lan1": "sending"}
        with pg_store._conn() as c:
            rows = pg_store._fetchall(c, "SELECT once_key_hash FROM notify_once")
        assert [r["once_key_hash"] for r in rows] == [no.key_hash("E1:lan1")]
        assert no.already_sent(pg_store, tenant_id=TENANT, workflow_id=WF,
                               once_keys=["E1:lan1", "E2:lan1"]) == {"E1:lan1": "sending"}
        no.settle(pg_store, **self.KW, status="failed", message_id=None, error="x")
        got = no.claim_many(pg_store, **many, once_keys=["E2:lan1", "E1:lan1"])
        assert got == {"E1:lan1": "failed", "E2:lan1": None}
        no.settle_many(pg_store, tenant_id=TENANT, workflow_id=WF,
                       once_keys=["E1:lan1", "E2:lan1"], status="sent", message_id="m",
                       error=None)
        assert set(no.already_sent(pg_store, tenant_id=TENANT, workflow_id=WF,
                                   once_keys=["E1:lan1", "E2:lan1"]).values()) == {"sent"}

    def test_claim_message_fault_rolls_back_notify_sends(self, pg_store, monkeypatch):
        """I-1: a DB fault in the once claim rolls the message's ``notify_sends`` claim
        back too (one transaction) — no ``sending`` row in either ledger."""
        from services.runtime.activities import notify_digest_send as nds
        from services.runtime.activities import notify_once as no
        from services.tests.test_teach_rec_notify import _seed

        run_id = _seed(pg_store, run_id="run_hr07b_tx")
        real = no.claim_many

        def faulty(store, **kw):
            real(store, **{**kw, "once_keys": kw["once_keys"][:1]})  # key 1 written …
            raise ConnectionError("db down")                         # … then the fault

        monkeypatch.setattr(no, "claim_many", faulty)
        args = {"run_id": run_id, "lkey": f"{STEP}#x", "tenant_id": TENANT,
                "channel": "fptchat", "workflow_id": WF, "step_id": STEP,
                "once_keys": ["E1:lan1", "E2:lan1"]}
        with pytest.raises(ConnectionError):
            nds.claim_message(pg_store, **args)
        with pg_store._conn() as c:
            assert pg_store._fetchall(c, "SELECT 1 FROM notify_once") == []
            assert pg_store._fetchall(c, "SELECT 1 FROM notify_sends WHERE run_id=%s",
                                      (run_id,)) == []
        monkeypatch.setattr(no, "claim_many", real)
        assert nds.claim_message(pg_store, **args) is None
        nds.settle_message(pg_store, **{k: v for k, v in args.items()
                                        if k not in ("channel", "step_id")},
                           status="sent", message_id="m-1", error=None)
        with pg_store._conn() as c:
            statuses = [r["status"] for r in pg_store._fetchall(
                c, "SELECT status FROM notify_once UNION ALL "
                   "SELECT status FROM notify_sends WHERE run_id=%s", (run_id,))]
        assert statuses == ["sent", "sent", "sent"]

    def test_migration_twice_ok(self, pg_conn):
        from services.runtime.migrations import notify_once as mig

        mig.apply_postgres(pg_conn)
        mig.apply_postgres(pg_conn)
        cur = pg_conn.cursor()
        cur.execute("SELECT relrowsecurity FROM pg_class WHERE relname = 'notify_once'")
        assert cur.fetchone()["relrowsecurity"] is True
