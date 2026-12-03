"""#2698 (CI 03/12, TADS-68152) — a ticket key + its complaint with «không» mid-turn.

«TADS-… KH phản ánh nhận được OTP dù không thao tác đăng nhập, nhờ team kiểm tra giúp»: the
#2507 branch found the ticket and asked the gateway again with the intake as the turn's context,
but ``turn_context._asks_something_else`` read the negation «không» as a question
(``grounding.is_question``) and dropped the intake ⇒ the same clarify card again.

Red when reverted:
  * ``grounding.asks_question`` reads «không»/«chưa» as a question only at the end of a turn;
  * ``_asks_something_else`` keeps a complaint with a mid-turn negation as the request, while a
    real question about the ticket still asks something else;
  * ``gateway_turn`` calls the context's ``propose`` for such a turn (the intake is offered).
Synthetic keys and text only.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services.runtime.intent import gateway as intent_gateway
from services.runtime.intent.grounding import asks_question, is_question
from services.runtime.intent.turn_context import _asks_something_else

COMPLAINT = "TADS-1 KH phản ánh nhận được OTP dù không thao tác đăng nhập, nhờ team kiểm tra giúp"
NOT_YET = "TADS-1 phiếu thu chưa lên Bravo, nhờ team kiểm tra giúp"


@pytest.mark.parametrize(("text", "asks"), [
    (COMPLAINT, False),
    (NOT_YET, False),
    ("TADS-1 hoá đơn không khớp", False),
    ("TADS-1 đã xử lý chưa", True),                  # yes/no particle at the end
    ("TADS-1 khách có nhận được OTP không ạ", True),
    ("TADS-1 kiểm tra được không?", True),
    ("TADS-1 vì sao khách không nhận OTP", True),     # a WH word anywhere
    ("TADS-1 mấy giờ khách nhận OTP", True),
    ("TADS-1 xử lý thế nào", True),
])
def test_asks_question_reads_khong_chua_as_a_question_only_at_the_end(text, asks):
    assert asks_question(text) is asks


def test_asks_question_only_narrows_is_question():
    # The broad check still flags the complaint; only the negation reading changes
    # Bản rộng vẫn coi là hỏi; bản hẹp chỉ bỏ cách đọc phủ định giữa câu
    assert is_question(COMPLAINT) is True and asks_question(COMPLAINT) is False


@pytest.mark.parametrize(("request_text", "other"), [
    (COMPLAINT, False),
    (NOT_YET, False),
    ("TADS-1 cách kiểm tra OTP như thế nào?", True),
    ("TADS-1 ticket này của ai", True),
    ("TADS-1 đã có ai nhận chưa", True),
])
def test_a_ticket_complaint_is_the_request_a_question_is_not(request_text, other):
    assert _asks_something_else(request_text) is other


class _Proposed(Exception):
    """Raised by the test context's ``propose`` to prove the gateway offered it."""


@pytest.fixture
def intent_db(pg_conn):
    from services.api.config_flags import get_embedding_dim
    from services.runtime.intent.schema_ddl import apply_to

    apply_to(pg_conn, get_embedding_dim())
    return pg_conn


def test_the_gateway_offers_the_ticket_context_for_a_complaint(intent_db, monkeypatch):
    from services.api.auth import Principal
    from services.runtime.ai import guard as ai_guard

    # Guard allows / Guard cho qua (no model call in this test)
    monkeypatch.setattr(ai_guard, "check_input",
                        lambda text, **kw: SimpleNamespace(action="allow", category=""))

    def propose():
        raise _Proposed

    principal = Principal(username="u1", email="", name="u1", roles=["finance.operator"],
                          groups=[], kind="human", tenant_id="t1")
    with pytest.raises(_Proposed):
        intent_gateway.gateway_turn(
            intent_db, principal=principal, surface="kb_chat", text=COMPLAINT, tenant_id="t1",
            context=intent_gateway.TurnContext(propose, request=COMPLAINT), audit=False)
