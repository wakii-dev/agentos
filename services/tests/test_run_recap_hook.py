"""Spec ``kb-chat-run-recap`` R-1, R-5, R-6, R-7, R-8: the recap reaches the KB chat.

The run's end writes its ``run_result`` message, then exactly ONE ``run_recap`` message in the
same conversation, however often the end signal fires; only the writer that CREATED the
``run_result`` row asks for it (worker hook inline, API relay through ``run_recap.schedule``).

Real ``Store`` + per-test PostgreSQL clone + real ``kb_message`` writes; doubled: the recap
model and the guard endpoint (``run_recap`` seams), the ``run_result`` output guard
(``surface_cowork.guard_answer``) — each at the seam the code already exposes.

Red when removed:
* the ``post_result`` → ``run_recap.post`` wiring → no recap row;
* the ``created`` check → a second hook (or the relay after the hook) calls the model again;
* ``recap_expected`` in the envelope / its R-1 + R-6 gate → the Portal waits for nothing;
* the tenant switch / the provider check → a recap for a tenant that turned it off.
"""
from __future__ import annotations

import json

import pytest
from prometheus_client import REGISTRY

from services.api._kb_db import kb_connection
from services.api.app import get_store
from services.api.auth import Principal
from services.runtime.ai import kb_answer_store, kb_run_message, run_recap, surface_cowork
from services.runtime.ai.chat_run_followup import KIND_FOLLOW, KIND_RECAP, RunMessage

USER = "finance.lead"
TENANT = "fptshop"
WF = "wf_run_recap_hook"
WF_NAME = "Đối chiếu bảng kê"
DEFINITION = {"steps": [{"id": "s1", "title": "Đọc bảng kê"}]}
RECAP = "Anh chị ơi, em đã chạy xong quy trình rồi nha."


@pytest.fixture()
def model(monkeypatch):
    """The recap model + guards (``run_recap`` seams) and the result-message guard."""
    calls: dict = {"model": 0, "text": json.dumps({"recap": RECAP, "action": "open_run"},
                                                  ensure_ascii=False)}

    def complete(prompt, *, tenant_id, run_id):
        calls["model"] += 1
        return calls["text"]

    monkeypatch.setenv("LLM_PROVIDER_LIGHT", "openai_compat")
    monkeypatch.setattr(run_recap, "_complete", complete)
    monkeypatch.setattr(run_recap, "_guard_input", lambda *a, **k: True)
    monkeypatch.setattr(run_recap, "_guard_output", lambda *a, **k: True)
    monkeypatch.setattr(surface_cowork, "guard_answer", lambda conn, **kw: None)
    return calls


@pytest.fixture()
def workflow():
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO workflows (id, tenant_id, name, description, owner_sub,"
                " visibility, status, definition_json) VALUES (%s, %s, %s, %s, %s,"
                " 'tenant', 'published', %s::jsonb) ON CONFLICT (id) DO NOTHING",
                (WF, TENANT, WF_NAME, "Đối chiếu bảng kê cuối ngày.", USER,
                 json.dumps(DEFINITION)))
        conn.commit()
    return WF


def _chat_run() -> tuple[str, str]:
    """A run started from a Portal conversation: its ``run_follow`` row is the link."""
    store = get_store()
    run_id = store.create_run(WF, "", {"chain": TENANT, "initiator": USER}, "", initiator=USER)
    with kb_connection() as conn:
        conversation_id = kb_answer_store.create_conversation(conn, TENANT, USER, title=WF_NAME)
        kb_run_message.write(conn, tenant_id=TENANT, conversation_id=conversation_id,
                             message=RunMessage(kind=KIND_FOLLOW, run_id=run_id,
                                                phase="running", text="Em đang chạy."))
    return run_id, conversation_id


def _end(run_id: str, status: str, error: str | None = None) -> None:
    get_store().set_run_status(run_id, status, error=error)


def _messages(conversation_id: str) -> list[dict]:
    with kb_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, content, intent, next_step FROM kb_message "
                        "WHERE conversation_id = %s ORDER BY created_at, id", (conversation_id,))
            return [dict(r) for r in cur.fetchall()]


def _metric(group: str, outcome: str) -> float:
    return REGISTRY.get_sample_value("agentos_run_recap_total",
                                     {"group": group, "outcome": outcome}) or 0.0


# ── R-5: worker hook ─────────────────────────────────────────────────────────

def test_the_run_end_writes_the_result_then_exactly_one_recap(workflow, model):
    run_id, conversation_id = _chat_run()
    before = _metric("success", "verified")
    _end(run_id, "succeeded")
    first = kb_run_message.post_result(run_id, store=get_store())
    second = kb_run_message.post_result(run_id, store=get_store())     # signalled twice
    assert first is not None and first == second
    rows = _messages(conversation_id)
    assert [r["intent"] for r in rows] == ["run_follow", "run_result", KIND_RECAP]
    result, recap = rows[1], rows[2]
    assert result["next_step"]["recap_expected"] is True
    assert recap["next_step"] == {"run_id": run_id, "kind": KIND_RECAP, "phase": "succeeded",
                                  "cards": []}
    assert recap["content"].startswith(RECAP + "\nAnh chị xem chi tiết ở trang lượt chạy: ")
    assert recap["content"].endswith(f"/runs/{run_id}")
    assert model["model"] == 1                                       # never called again
    assert _metric("success", "verified") == before + 1
    # post() itself is idempotent: the recap row is found, the model is not called.
    assert run_recap.post(run_id, conversation_id, tenant_id=TENANT,
                          store=get_store()) == recap["id"]
    assert model["model"] == 1


def test_a_failed_run_gets_a_recap_with_its_failure_action(workflow, model):
    model["text"] = json.dumps({"recap": "Bước Đọc bảng kê bị quá thời gian chờ.",
                                "action": "retry_later"}, ensure_ascii=False)
    run_id, conversation_id = _chat_run()
    _end(run_id, "failed", error="TimeoutError: hết thời gian chờ")
    kb_run_message.post_result(run_id, store=get_store())
    recap = _messages(conversation_id)[-1]
    assert recap["intent"] == KIND_RECAP and recap["next_step"]["phase"] == "failed"
    assert "Anh chị thử chạy lại sau ít phút giúp em nha, chi tiết ở: " in recap["content"]


def test_a_cancelled_run_gets_no_recap_and_no_model_call(workflow, model):
    run_id, conversation_id = _chat_run()
    _end(run_id, "cancelled")
    kb_run_message.post_result(run_id, store=get_store())
    rows = _messages(conversation_id)
    assert [r["intent"] for r in rows] == ["run_follow", "run_result"]
    assert "recap_expected" not in rows[1]["next_step"]
    assert model["model"] == 0


def test_a_tenant_that_turned_it_off_gets_no_recap(workflow, model):
    from services.runtime.tenant_config_store import set_value

    set_value(get_store(), TENANT, run_recap.TENANT_KEY, "false")
    run_id, conversation_id = _chat_run()
    _end(run_id, "succeeded")
    kb_run_message.post_result(run_id, store=get_store())
    rows = _messages(conversation_id)
    assert [r["intent"] for r in rows] == ["run_follow", "run_result"]
    assert "recap_expected" not in rows[1]["next_step"]
    assert model["model"] == 0


def test_an_external_light_tier_gets_no_recap(workflow, model, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER_LIGHT", "anthropic")
    run_id, conversation_id = _chat_run()
    _end(run_id, "succeeded")
    kb_run_message.post_result(run_id, store=get_store())
    assert [r["intent"] for r in _messages(conversation_id)] == ["run_follow", "run_result"]
    assert model["model"] == 0
    before = _metric("success", "skipped_external_provider")
    assert run_recap.post(run_id, conversation_id, tenant_id=TENANT, store=get_store()) is None
    assert _metric("success", "skipped_external_provider") == before + 1


def test_a_held_recap_writes_nothing_and_leaves_the_result_as_is(workflow, model):
    model["text"] = json.dumps({"recap": "Em đã xử lý 42 dòng.", "action": "open_run"},
                               ensure_ascii=False)                    # 42 is in no fact
    run_id, conversation_id = _chat_run()
    before = _metric("success", "held")
    _end(run_id, "succeeded")
    kb_run_message.post_result(run_id, store=get_store())
    rows = _messages(conversation_id)
    assert [r["intent"] for r in rows] == ["run_follow", "run_result"]
    assert _metric("success", "held") == before + 1


def test_post_never_raises(model):
    class Broken:
        def get_run(self, run_id):
            raise RuntimeError("db down")

    assert run_recap.post("run_x", "kbc_x", tenant_id=TENANT, store=Broken()) is None


# ── R-5: the API relay ───────────────────────────────────────────────────────

def test_the_relay_that_creates_the_result_schedules_the_one_recap(workflow, model, monkeypatch):
    """The relay writes the run_result ⇒ it schedules the recap (never runs the model in the
    request thread); a second relay record or the worker hook afterwards asks for nothing."""
    from services.api import _kb_chat_follow

    scheduled: list = []
    posted: list = []
    monkeypatch.setattr(run_recap, "schedule",
                        lambda run_id, conversation_id, *, tenant_id: scheduled.append(
                            (run_id, conversation_id, tenant_id)))
    monkeypatch.setattr(run_recap, "post", lambda *a, **k: posted.append(a))
    run_id, conversation_id = _chat_run()
    _end(run_id, "succeeded")
    principal = Principal(username=USER, email="", name="", roles=[], groups=[],
                          tenant_id=TENANT)
    prepared = {"store": get_store(), "run_id": run_id}
    for _ in range(2):
        _kb_chat_follow._record(prepared, {"conversation_id": conversation_id},
                                principal=principal, tenant_id=TENANT, turn_id="t1",
                                reply=None, approval=None)
    kb_run_message.post_result(run_id, store=get_store())
    assert scheduled == [(run_id, conversation_id, TENANT)]
    assert posted == [] and model["model"] == 0


def test_the_result_envelope_says_recap_expected_only_when_expected():
    base = RunMessage(kind="run_result", run_id="r", phase="succeeded", text="x")
    assert kb_run_message.envelope(base) == {"run_id": "r", "kind": "run_result",
                                             "phase": "succeeded", "cards": []}
    expected = RunMessage(kind="run_result", run_id="r", phase="succeeded", text="x",
                          recap_expected=True)
    assert kb_run_message.envelope(expected)["recap_expected"] is True
