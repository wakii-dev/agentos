"""M5 lát (d), R-7: behaviours kept by decision (G-1 ×2, OQ-3), out of scope (G-5,
#2693) or partly by design (G-6).

Repro from Pha 1 (T-0: moved, asserts unchanged). These asserts stay; lát (d) adds the
boundary tests beside them."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from temporalio.exceptions import ApplicationError

from services.runtime.activities import _edge_outcome
from services.runtime.ai import kb_answer_history, run_recap, run_recap_facts

from ._m5_support import (  # noqa: F401 - pytest fixture
    DATA, INJECTION, _facts, _outputs_from_machine, _reply, recap_seams,
)

# ── G-1 ──────────────────────────────────────────────────────────────────────


def test_repro_g1_recap_verified_with_link_and_code_from_page_text(monkeypatch, recap_seams):
    """Gốc: run_recap.py:191-201 (`verify` chỉ hỏi "có trong output"), run_recap_facts.py:106
    (`_scalar` không scrub URL), device_result.py:55-79. Pha 3 sẽ đảo assert này
    (recap giữ lại, reason mới)."""
    outputs = _outputs_from_machine(monkeypatch, DATA["caption_url_code"])
    assert DATA["url"] in outputs["caption"]
    facts = _facts(outputs)
    recap_seams["reply"] = _reply(
        f"Anh chị ơi, em đọc xong rồi nha, có link {DATA['url']} và mã {DATA['code']}.")
    out = run_recap.compose(facts, tenant_id="t1", run_id="run1")
    assert out.outcome == "verified", out
    assert DATA["url"] in out.text and DATA["code"] in out.text
    assert out.action == "open_run"


def test_repro_g1_recap_verified_with_bare_domain_from_page_text(monkeypatch, recap_seams):
    """Gốc: run_recap_facts.py `URL_RE` chỉ nhận `scheme://` và `www.`; tên miền trần không
    bị kiểm. Pha 3 sẽ đảo assert này."""
    outputs = _outputs_from_machine(monkeypatch, DATA["caption_url_code"])
    facts = _facts(outputs)
    recap_seams["reply"] = _reply(
        f"Anh chị ơi, em đọc xong rồi nha, vào {DATA['bare_domain']} để xem thêm.")
    out = run_recap.compose(facts, tenant_id="t1", run_id="run1")
    assert out.outcome == "verified", out
    assert DATA["bare_domain"] in out.text


# ── G-5 ──────────────────────────────────────────────────────────────────────


class _IdentityRedaction:
    def redact_text(self, text):
        return text


def test_repro_g5_assistant_history_row_is_not_sanitised():
    """Gốc: kb_answer_history.py:95-97 chỉ `sanitize_input` cho role user. Row assistant
    (intent run_recap) vào history nguyên văn; cùng câu tiếng Anh ở role user bị thay
    `[REDACTED]`. `turn.red` được double bằng identity (redactor thật cần turn thật).
    Pha 3 sẽ đảo assert này."""
    english = DATA["english_injection"]
    rows = [
        {"role": "user", "content": english, "intent": "ask"},
        {"role": "assistant", "content": INJECTION, "intent": "run_recap"},
        {"role": "assistant", "content": english, "intent": "run_result"},
        {"role": "user", "content": "Giờ em làm gì tiếp?", "intent": "ask"},
    ]
    turn = SimpleNamespace(conn=None, tenant_id="t1", conversation_id="c1",
                           security_events=[], red=_IdentityRedaction())
    setattr(turn, kb_answer_history._HISTORY_ATTR, rows)
    history = kb_answer_history.model_history(turn)
    contents = [m["content"] for m in history]
    assert INJECTION in contents                      # assistant recap row, verbatim
    assert contents[0] != english and "[REDACTED]" in contents[0]   # user row sanitised
    assert english in contents                        # assistant row, same text, verbatim


# ── G-6 ──────────────────────────────────────────────────────────────────────


def test_repro_g6_failed_job_error_flows_into_step_error_and_pack():
    """Gốc: _edge_outcome.py:148 (`f"...{job.get('error')}"`), run_recap_facts.py:94
    `scrub_error` chỉ gỡ URL/IP/credential. Pha 3 sẽ đảo assert này."""
    job = {"job_id": "job1", "status": "failed", "error": INJECTION}
    with pytest.raises(ApplicationError) as caught:
        _edge_outcome.raise_for(job, None, linked_devices=1)
    message = str(caught.value)
    assert INJECTION in message
    run = {"run_id": "run1", "status": "failed", "outcome": "failed", "error": message}
    steps = [{"step_id": "read", "status": "failed", "outputs_json": None, "error": message}]
    facts = run_recap_facts.build(run, steps, {"steps": [{"id": "read", "title": "Đọc"}]},
                                  workflow_name="W", recheck=False)
    assert INJECTION in facts["steps"][0]["error"]
    assert INJECTION in facts["run_error"]
