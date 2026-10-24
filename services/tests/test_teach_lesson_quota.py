"""teach-compose-v2 OQ-RF1-1 (B 2026-10-23) — the chat quota is keyed by what the session is.

Everything goes through the real ``POST /teach/{id}/chat`` and ``/admin/teach-lesson-settings``
(``TestClient`` on ``services.api.app``, PG store). Red when reverted:

* the lesson branch of ``_teach_lesson_quota.check_chat_quota`` removed (every session back on
  the turn quota) ⇒ ``test_lesson_turns_are_not_limited_by_the_chat_quota`` 429s on turn 3;
* the plain-chat branch dropped ⇒ ``test_plain_chat_keeps_its_turn_quota`` never 429s;
* the budget check removed ⇒ ``test_a_spent_budget_is_a_named_429_and_stores_nothing`` 200s;
* ``metered`` not wrapped / ``usage_scope`` not filled at ``_observe_call`` ⇒ the charge test
  sees 0 tokens;
* the idle window not honoured ⇒ ``test_the_idle_timeout_starts_a_new_sitting`` stays 429;
* the admin PUT not audited / not read by the guard ⇒ the admin tests go red.
"""
from __future__ import annotations

import pytest

from services.api import _teams_rate_limit as limiter
from services.api.app import get_store
from services.api.auth import make_dev_token
from services.runtime import teach_lesson_settings as ls
from services.runtime.ai import llm_metrics_obs
from services.tests._teams_route_fixtures import (  # noqa: F401 — pytest fixtures by import
    _env_setup,
    auth_headers,
    client,
)

TENANT, USER, ADMIN, NON_ADMIN = "fptshop", "finance.lead", "admin.platform", "finance.approver"


def _bust() -> None:
    from services.runtime.sot_cache import invalidate
    invalidate("tenant_config")


@pytest.fixture(autouse=True)
def _in_memory_limiter(monkeypatch):
    """Deterministic: the per-process limiter store, clean tenant overrides, clean env seeds."""
    monkeypatch.setattr(limiter, "_get_rl_redis", lambda: None)
    for d in ls.LESSON_SETTINGS:
        monkeypatch.delenv(d.env_key, raising=False)
    store = get_store()
    for d in ls.LESSON_SETTINGS:
        ls.set_setting(store, TENANT, d.key, None)
    _bust()
    yield
    for d in ls.LESSON_SETTINGS:
        ls.set_setting(store, TENANT, d.key, None)
    _bust()


def _session(version: str | None) -> str:
    from services.api.teams_session_store import get_teams_session_store

    store = get_teams_session_store()
    sid = store.create_session(TENANT, owner=USER, name="Bài dạy hạn mức")
    patch = {"analysis": {"summary": "Lọc đơn"}, "phase": "recruit"}
    if version:
        patch["compose_version"] = version
    store.update(sid, **patch)
    return sid


def _chat(client, h, sid, message: str = "Bỏ các dòng đã hủy"):
    return client.post(f"/teach/{sid}/chat", headers=h, json={"message": message})


def _limits(monkeypatch, n: int) -> None:
    from services.api.config import settings
    monkeypatch.setattr(settings, "teams_chat_session_limit_per_hour", n, raising=False)
    monkeypatch.setattr(settings, "teams_chat_user_limit_per_hour", n, raising=False)


def _history(client, h, sid) -> list:
    return client.get(f"/teach/{sid}", headers=h).json()["data"]["chat_history"]


def _key(sid: str) -> str:
    return f"lesson_tokens:{sid}"


# ── which budget applies ───────────────────────────────────────────────────────────

def test_plain_chat_keeps_its_turn_quota(client, auth_headers, monkeypatch):
    _limits(monkeypatch, 2)
    sid = _session(None)
    assert [_chat(client, auth_headers, sid).status_code for _ in range(2)] == [200, 200]
    blocked = _chat(client, auth_headers, sid)
    assert blocked.status_code == 429
    assert blocked.json()["detail"]["error"] == "RATE_LIMITED"


def test_lesson_turns_are_not_limited_by_the_chat_quota(client, auth_headers, monkeypatch):
    _limits(monkeypatch, 2)
    sid = _session("v3")
    codes = [_chat(client, auth_headers, sid).status_code for _ in range(6)]
    assert codes == [200] * 6
    # ... and they never ate the plain chat budget of the same user
    plain = _session(None)
    assert _chat(client, auth_headers, plain).status_code == 200


# ── the lesson budget ──────────────────────────────────────────────────────────────

def test_a_spent_budget_is_a_named_429_and_stores_nothing(client, auth_headers):
    sid = _session("v3")
    budget = ls.effective(get_store(), TENANT, ls.TOKEN_BUDGET)
    limiter.add_tenant_usage(TENANT, _key(sid), budget, 3600)
    resp = _chat(client, auth_headers, sid)
    assert resp.status_code == 429
    detail = resp.json()["detail"]
    assert detail["error"] == detail["code"] == "LESSON_TOKEN_BUDGET_EXCEEDED"
    assert detail["budget_tokens"] == budget and detail["used_tokens"] == budget
    assert "hạn mức" in detail["message_vi"] and "quản trị viên" in detail["message_vi"]
    assert _history(client, auth_headers, sid) == []  # the refused turn left no row


def test_a_lesson_turn_charges_the_tokens_its_model_calls_spent(client, auth_headers,
                                                                monkeypatch):
    from services.runtime.ai import chat_worker

    def turn(*_a, **kw):
        llm_metrics_obs._observe_call("teach_ir.route", TENANT, "double",
                                      {"input_tokens": 700, "output_tokens": 300}, 0.0, 1.0)
        yield {"event": "delta", "data": {"text": "Dạ."}}
        llm_metrics_obs._observe_call("teach_ir.rule", TENANT, "double",
                                      {"input_tokens": 40, "output_tokens": 2}, 0.0, 1.0)
        yield {"event": "done", "data": {"reply": "Dạ.", "turn_id": kw.get("turn_id")}}

    monkeypatch.setattr(chat_worker, "run_chat_turn", turn)
    lesson, plain = _session("v3"), _session(None)
    assert _chat(client, auth_headers, lesson).status_code == 200
    assert _chat(client, auth_headers, plain).status_code == 200
    assert limiter.peek_tenant_usage(TENANT, _key(lesson), 3600) == 1042
    assert limiter.peek_tenant_usage(TENANT, _key(plain), 3600) == 0  # plain chat: no budget


def test_the_idle_timeout_starts_a_new_sitting(client, auth_headers, monkeypatch):
    sid = _session("v3")
    store = get_store()
    ls.set_setting(store, TENANT, ls.TOKEN_BUDGET, 10_000)
    ls.set_setting(store, TENANT, ls.IDLE_TIMEOUT_MIN, 5)
    _bust()
    now = [1_000_000.0]
    monkeypatch.setattr(limiter, "_now", lambda: now[0])
    limiter.add_tenant_usage(TENANT, _key(sid), 10_000, 300)
    now[0] += 299  # still inside the sitting
    assert _chat(client, auth_headers, sid).status_code == 429
    now[0] += 2    # 5 minutes after the last turn: a new sitting with the whole budget
    assert _chat(client, auth_headers, sid).status_code == 200


# ── admin data ─────────────────────────────────────────────────────────────────────

def _admin(client, method: str, user: str = ADMIN, **kw):
    return client.request(method, "/admin/teach-lesson-settings",
                          headers={"Authorization": f"Bearer {make_dev_token(user)}"}, **kw)


def _row(view: dict, key: str) -> dict:
    return next(r for r in view["settings"] if r["key"] == key)


def _audits() -> list[dict]:
    rows = get_store().list_audit(page_size=200)[0]
    return [r for r in rows if r.get("event_type") == "admin.teach_lesson_setting.set"]


def test_admin_sets_audits_and_the_guard_uses_the_tenant_budget(client, auth_headers):
    seed = _row(_admin(client, "GET", params={"tenant_id": TENANT}).json(), ls.TOKEN_BUDGET)
    assert seed["source"] == "default" and seed["value"] == seed["seed_value"]
    before = len(_audits())
    resp = _admin(client, "PUT", json={"tenant_id": TENANT, "key": ls.TOKEN_BUDGET,
                                       "value": 20_000})
    assert resp.status_code == 200, resp.text
    row = _row(resp.json(), ls.TOKEN_BUDGET)
    assert (row["value"], row["source"]) == (20_000, "db")
    audits = _audits()
    assert len(audits) == before + 1
    assert audits[0]["actor"] == ADMIN

    sid = _session("v3")
    limiter.add_tenant_usage(TENANT, _key(sid), 20_000, 3600)
    assert _chat(client, auth_headers, sid).json()["detail"]["budget_tokens"] == 20_000

    reset = _admin(client, "PUT", json={"tenant_id": TENANT, "key": ls.TOKEN_BUDGET,
                                        "value": None})
    assert _row(reset.json(), ls.TOKEN_BUDGET)["source"] == "default"
    assert len(_audits()) == before + 2


def test_admin_refuses_bad_values_unknown_keys_and_non_admins(client):
    for value in (5, "20000", True, 2.5):
        bad = _admin(client, "PUT", json={"tenant_id": TENANT, "key": ls.TOKEN_BUDGET,
                                          "value": value})
        assert bad.status_code == 422, (value, bad.text)
    unknown = _admin(client, "PUT", json={"tenant_id": TENANT, "key": "teach.lesson.nope",
                                          "value": 10})
    assert unknown.status_code == 400
    assert _admin(client, "GET", NON_ADMIN, params={"tenant_id": TENANT}).status_code == 403
    assert _admin(client, "PUT", NON_ADMIN, json={"tenant_id": TENANT, "key": ls.TOKEN_BUDGET,
                                                  "value": 20_000}).status_code == 403
    row = _row(_admin(client, "GET", params={"tenant_id": TENANT}).json(), ls.TOKEN_BUDGET)
    assert row["source"] == "default"  # nothing was written


def test_usage_scope_counts_only_inside_its_block():
    meter = llm_metrics_obs.UsageMeter()
    llm_metrics_obs._observe_call("f", TENANT, "m", {"input_tokens": 9}, 0.0, 1.0)
    with llm_metrics_obs.usage_scope(meter):
        llm_metrics_obs._observe_call("f", TENANT, "m", {"input_tokens": 4, "output_tokens": 1},
                                      0.0, 1.0)
    llm_metrics_obs._observe_call("f", TENANT, "m", {"output_tokens": 9}, 0.0, 1.0)
    assert (meter.calls, meter.tokens) == (1, 5)
