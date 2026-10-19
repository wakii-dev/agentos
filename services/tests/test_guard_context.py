"""T-15 — the input guard judges a message IN CONTEXT on the teams_chat (builder)
surface too (spec ``llm-guardrails`` R-1/R-3). Pure/unit lane: no DB, no model.

The KB surface's context wiring is pinned in ``test_kb_guard_wiring`` (the real
cascade); here we pin the SHARED pieces for the builder adapter
(``chat_worker_guard``):

* :func:`chat_worker_guard._context_from_history` extracts the preceding
  (question, answer) from the raw chat-store history and REDACTS it the same way
  the model history is (so raw PII never reaches the guard model);
* :func:`chat_worker_guard.guard_input_frame` forwards that context into
  ``check_input`` (so a follow-up on the builder is judged in context, not
  stripped) — proven with a ``check_input`` spy + a fake pool, no Postgres.
"""
from __future__ import annotations

import contextlib

from services.runtime.ai import chat_worker_guard as cag
from services.runtime.ai.guard import GuardVerdict

TENANT = "fptshop"
_PRIOR = [
    {"role": "user", "content": "nghỉ phép năm được mấy ngày"},
    {"role": "assistant", "content": "Nhân viên được nghỉ 12 ngày phép mỗi năm."},
]


# ── _context_from_history (pure) ──────────────────────────────────────────────
def test_context_from_history_builds_preceding_turn():
    ctx = cag._context_from_history(TENANT, _PRIOR)
    assert ctx is not None
    assert ctx.startswith("Câu hỏi trước:")
    assert "nghỉ phép năm được mấy ngày" in ctx
    assert "12 ngày phép" in ctx


def test_context_from_history_none_when_empty():
    assert cag._context_from_history(TENANT, None) is None
    assert cag._context_from_history(TENANT, []) is None
    assert cag._context_from_history(TENANT, [{"role": "user", "content": "  "}]) is None


def test_context_from_history_uses_the_latest_pair():
    """Two prior exchanges → the context is the LATEST question + answer (a
    follow-up refers to the most recent turn, not the start of the thread)."""
    history = [
        {"role": "user", "content": "câu hỏi cũ"},
        {"role": "assistant", "content": "trả lời cũ"},
        {"role": "user", "content": "câu hỏi mới nhất"},
        {"role": "assistant", "content": "trả lời mới nhất"},
    ]
    ctx = cag._context_from_history(TENANT, history)
    assert "câu hỏi mới nhất" in ctx and "trả lời mới nhất" in ctx
    assert "câu hỏi cũ" not in ctx and "trả lời cũ" not in ctx


def test_context_from_history_redacts_pii():
    """Raw PII in the preceding turn is masked before it can reach the guard model
    (same redaction as the model history)."""
    history = [
        {"role": "user", "content": "Nguyễn Văn An số 0901234567 hỏi nghỉ phép"},
        {"role": "assistant", "content": "12 ngày"},
    ]
    ctx = cag._context_from_history(TENANT, history)
    assert ctx is not None
    assert "Nguyễn Văn An" not in ctx
    assert "0901234567" not in ctx
    assert "«" in ctx  # a redaction sentinel took the PII's place


# ── guard_input_frame forwards the context (spy, no DB/model) ────────────────
def _spy_check_input(captured: dict):
    def spy(text, *, conn, surface, tenant_id, turn_id, context=None):
        captured.update(text=text, surface=surface, tenant_id=tenant_id,
                        turn_id=turn_id, context=context)
        return GuardVerdict("allow", "none", "input", "model", 1)
    return spy


def _patch_db(monkeypatch):
    """Replace the pooled connection + db-url lookup so no Postgres is touched."""
    import services.api.config as api_config
    import services.runtime.db_pool as db_pool

    @contextlib.contextmanager
    def fake_pool(_url):
        yield object()

    monkeypatch.setattr(db_pool, "pooled_connection", fake_pool, raising=False)
    monkeypatch.setattr(api_config, "get_db_url", lambda: "postgresql://x/y", raising=False)


def test_guard_input_frame_passes_context_from_history(monkeypatch):
    captured: dict = {}
    monkeypatch.setattr(cag, "check_input", _spy_check_input(captured))
    _patch_db(monkeypatch)

    frame = cag.guard_input_frame(
        TENANT, "thế còn thai sản thì sao", "trn_1", history=_PRIOR)

    assert frame is None  # allow ⇒ the turn continues
    assert captured["text"] == "thế còn thai sản thì sao"
    assert captured["surface"] == "teams_chat"
    assert captured["context"] and "nghỉ phép năm được mấy ngày" in captured["context"]


def test_guard_input_frame_without_history_sends_no_context(monkeypatch):
    captured: dict = {}
    monkeypatch.setattr(cag, "check_input", _spy_check_input(captured))
    _patch_db(monkeypatch)

    cag.guard_input_frame(TENANT, "xin chào", "trn_2")  # no history kwarg

    assert captured["context"] is None
