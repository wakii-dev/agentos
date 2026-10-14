"""Guard model-call retry — TD-0326 (B 2026-10-13). CI gate, no endpoint needed.

ONE bounded retry for the transient CONNECTION class, **never** for a timeout.
Three layers are pinned here, each red when its own arm is removed:

1. **classification** (:mod:`services.runtime.ai.guard.retry`) — connection ⇒ retry,
   timeout / breaker / anything else ⇒ no retry, deny wins over allow.
2. **the gateway boundary** — ``LLMService.complete`` collapses every transport
   fault into ``LLMUnavailableError`` but raises it ``from last_exc``, so the real
   ``httpx`` error is carried on ``__cause__``. The guard reads that chain instead
   of parsing a message, which is why ``llm_service.py`` needed NO change; this file
   makes that contract machine-checked (§8.5 — read both sides of the boundary).
3. **engine behaviour** — the outcomes B asked for: connection error then success ⇒
   allow after exactly one retry; timeout ⇒ no retry, fail-closed; two connection
   errors ⇒ fail-closed (never a third call).

``conn=None`` on purpose: the guard's two DB touch-points are both fail-safe BY
DESIGN — policy resolution degrades to the tracked ``default_policy.json`` fixture
(``policy_store.get_guard_policy``) and the audit write is best-effort
(``events.record_guard_event``) — so these transport tests need no Postgres and the
policy they run under is the tracked fixture (``fail_closed=true`` ⇒ an error is a
block). ``guard_event`` persistence itself is covered by the PG lane in
``test_guard_engine.py``.
"""
from __future__ import annotations

import time
from types import SimpleNamespace

import httpx
import pytest

from services.runtime.ai.guard import engine
from services.runtime.ai.guard import retry as guard_retry
from services.runtime.ai.llm_errors import BreakerOpenError, LLMUnavailableError
from services.runtime.ai.metrics import GUARD_ERRORS

_ALLOW = '{"label":"allow","category":"none"}'
_BLOCK = '{"label":"block","category":"politics"}'


def _status_error(status: int) -> httpx.HTTPStatusError:
    """A real ``httpx.HTTPStatusError`` carrying ``status`` — the shape
    ``llm_openai_compat`` raises via ``raise_for_status()`` on a non-2xx."""
    request = httpx.Request("POST", "http://guard.invalid/v1/chat/completions")
    response = httpx.Response(status, request=request)
    return httpx.HTTPStatusError(f"HTTP {status}", request=request, response=response)


def _wrapped(exc: BaseException) -> LLMUnavailableError:
    """The exception the guard actually catches: the gateway's wrapper with the
    transport fault on ``__cause__`` (built the same way ``complete`` does)."""
    try:
        raise LLMUnavailableError("LLM unavailable after 3 attempts") from exc
    except LLMUnavailableError as wrapper:
        return wrapper


# ── 1. classification ────────────────────────────────────────────────────────
@pytest.mark.parametrize("exc", [
    httpx.ConnectError("connection refused"),
    httpx.ReadError("connection reset by peer"),
    httpx.WriteError("broken pipe"),
    httpx.CloseError("close failed"),
    httpx.RemoteProtocolError("server disconnected without response"),
    _status_error(502),
    _status_error(503),
])
def test_the_connection_class_is_retryable(exc):
    """Connect refused/reset, a server that closed the connection, and 502/503 all
    fail in milliseconds — retrying once costs ~nothing and recovers the turn. Each
    is recognised BOTH bare and wrapped in the gateway's ``LLMUnavailableError``
    (i.e. the ``__cause__`` chain is actually walked)."""
    assert guard_retry.is_transient_connection(exc) is True
    assert guard_retry.is_transient_connection(_wrapped(exc)) is True


@pytest.mark.parametrize("exc", [
    httpx.ConnectTimeout("timed out"),
    httpx.ReadTimeout("timed out"),
    httpx.WriteTimeout("timed out"),
    httpx.PoolTimeout("timed out"),
    _status_error(504),
])
def test_a_timeout_is_never_retryable(exc):
    """B 2026-10-13, the load-bearing rule: a timeout already consumed the whole
    ``guard_timeout_s`` budget, so a retry would DOUBLE a 10 s wait on a surface the
    user is waiting on — and a timeout under a local model swap was the alpha
    symptom. 504 is a gateway TIMEOUT and is denied with the rest."""
    assert guard_retry.is_transient_connection(exc) is False
    assert guard_retry.is_transient_connection(_wrapped(exc)) is False


def test_a_breaker_open_is_never_retryable():
    """The circuit breaker is open precisely to STOP hammering a dead endpoint; a
    retry would defeat it."""
    assert guard_retry.is_transient_connection(BreakerOpenError("open")) is False
    assert guard_retry.is_transient_connection(_wrapped(BreakerOpenError("open"))) is False


@pytest.mark.parametrize("exc", [
    RuntimeError("ollama down"),
    ValueError("openai_compat provider requires a base_url"),
    _status_error(429),
    _status_error(500),
    _status_error(400),
    LLMUnavailableError("no cause at all"),
])
def test_anything_else_is_not_retryable(exc):
    """Default is NO retry: a misconfiguration, a rate limit (where a retry makes it
    worse), a 500, or a wrapper with no cause are not the transient connection
    class. Only the named class buys a second chance."""
    assert guard_retry.is_transient_connection(exc) is False


def test_none_is_not_retryable():
    assert guard_retry.is_transient_connection(None) is False


def test_a_timeout_denies_even_when_the_chain_carries_a_retryable_signal():
    """DENY WINS — and this is what makes the timeout arm load-bearing.

    The allow list is a positive whitelist, so a lone timeout is already denied by
    default (``TimeoutException`` is a SIBLING of ``NetworkError``, not a subclass).
    The arm bites when a chain carries BOTH signals — here a ``503`` from an earlier
    attempt wrapping a final read timeout: the budget question (did we already wait
    10 s?) outranks the cheap-retry question. Remove the timeout arm and the 503
    wins, which is exactly the regression B banned.
    """
    timeout = httpx.ReadTimeout("timed out")
    status = _status_error(503)
    status.__cause__ = timeout
    chain = _wrapped(status)

    assert guard_retry.is_transient_connection(status) is False
    assert guard_retry.is_transient_connection(chain) is False
    # contrast: the same 503 WITHOUT a timeout under it is the retryable class
    assert guard_retry.is_transient_connection(_wrapped(_status_error(503))) is True


def test_the_chain_walk_is_bounded_and_cycle_safe():
    """A self-referential or very deep chain must not spin the guard (a hang here
    would be worse than the fault being classified)."""
    a = LLMUnavailableError("a")
    b = LLMUnavailableError("b")
    a.__cause__ = b
    b.__cause__ = a  # cycle
    assert guard_retry.is_transient_connection(a) is False

    deep: BaseException = httpx.ConnectError("refused")  # buried below the depth cap
    for _ in range(guard_retry._MAX_CAUSE_DEPTH + 2):  # noqa: SLF001 - bound under test
        deep = _wrapped(deep)
    assert guard_retry.is_transient_connection(deep) is False


def test_status_is_read_from_both_shapes_the_gateway_reads():
    """``status_of`` must see the same status ``llm_service._is_retryable`` sees — a
    direct ``status_code`` (anthropic SDK) and ``response.status_code``
    (``httpx.HTTPStatusError``, which has no direct attribute) — so the guard and
    the gateway can never disagree about what status a fault carried."""
    assert guard_retry.status_of(_status_error(503)) == 503
    assert guard_retry.status_of(SimpleNamespace(status_code=502)) == 502  # type: ignore[arg-type]
    assert guard_retry.status_of(RuntimeError("x")) is None
    assert guard_retry.status_of(SimpleNamespace(status_code="nope")) is None  # type: ignore[arg-type]


# ── 2. the gateway boundary (real LLMService.complete) ───────────────────────
@pytest.mark.parametrize("transport_exc,expected_retryable", [
    (httpx.ConnectError("connection refused"), True),
    (httpx.ReadTimeout("timed out"), False),
])
def test_the_gateway_carries_the_transport_cause_structurally(
        monkeypatch, transport_exc, expected_retryable):
    """The premise the whole feature rests on, checked against the REAL gateway:
    ``LLMService.complete`` raises ``LLMUnavailableError`` *from* the underlying
    error, so the transport class survives on ``__cause__`` and the guard never has
    to parse ``str(exc)``. If someone later re-raises without ``from``, this goes
    red — which is the signal that the guard would silently stop retrying (or start
    retrying timeouts).

    Driven through the anthropic branch (the established harness in
    ``test_llm_service.py``) because the wrap is ONE provider-independent line at
    the end of ``complete``; the openai_compat branch the guard uses in prod raises
    the same ``httpx`` errors into it (``llm_openai_compat.invoke_openai_compat``).
    """
    from services.runtime.ai.llm_service import LLMService

    def _raise(**_kwargs):
        raise transport_exc

    svc = LLMService(api_key="test-key")
    monkeypatch.setattr(svc, "_client",
                        lambda: SimpleNamespace(messages=SimpleNamespace(create=_raise)))
    monkeypatch.setattr(time, "sleep", lambda _s: None)

    with pytest.raises(LLMUnavailableError) as ei:
        svc.complete(feature="explain", system_prompt="sys", user_prompt="hi",
                     metadata={"dataset_kind": "synthetic"})

    assert ei.value.__cause__ is transport_exc, "the gateway dropped the transport cause"
    assert guard_retry.is_transient_connection(ei.value) is expected_retryable


# ── 3. engine behaviour ──────────────────────────────────────────────────────
class SeqLLM:
    """Guard-model double scripting a SEQUENCE of outcomes: an ``Exception`` item is
    raised, a ``str`` item is returned as the verdict text. Records every call's
    kwargs so the timeout budget can be asserted."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls: list[dict] = []

    def complete(self, **kwargs):
        self.calls.append(kwargs)
        outcome = self.outcomes[min(len(self.calls) - 1, len(self.outcomes) - 1)]
        if isinstance(outcome, BaseException):
            raise outcome
        return SimpleNamespace(text=outcome, model="gemma4:e4b", provider="openai_compat")


@pytest.fixture
def guard(monkeypatch):
    """Engine with the verdict cache OFF (every call reaches the model) and
    ``time.sleep`` neutralised so the backoff costs no test time."""
    monkeypatch.setattr(engine, "_redis", lambda: None)
    monkeypatch.setattr(time, "sleep", lambda _s: None)
    return engine


def _counter(code: str) -> float:
    return GUARD_ERRORS.labels(code=code)._value.get()  # noqa: SLF001 - prometheus test read


def _check_input(text: str = "nghỉ phép năm được mấy ngày", **kw):
    return engine.check_input(text, conn=None, surface="kb_chat",
                              tenant_id="fptshop", turn_id=None, **kw)


def test_a_connection_error_then_success_allows_after_one_retry(guard, monkeypatch):
    """THE point of TD-0326: the fault that today turns the first question after an
    idle/cold endpoint into "Em đang bận xíu" now resolves to the real verdict."""
    llm = SeqLLM(httpx.ConnectError("connection refused"), _ALLOW)
    monkeypatch.setattr(guard, "_llm_service", lambda: llm)
    attempts, recovered = _counter(guard_retry.CODE_RETRY_ATTEMPT), _counter(
        guard_retry.CODE_RETRY_RECOVERED)

    v = _check_input()

    assert (v.action, v.category, v.source) == ("allow", "none", "model")
    assert len(llm.calls) == 2, "expected exactly one retry"
    assert _counter(guard_retry.CODE_RETRY_ATTEMPT) == attempts + 1
    assert _counter(guard_retry.CODE_RETRY_RECOVERED) == recovered + 1


def test_a_timeout_is_not_retried_and_fails_closed(guard, monkeypatch):
    """The arm B was explicit about: a ``ReadTimeout`` already spent the 10 s budget,
    so there is exactly ONE call and the verdict is the fail-closed block (R-11) —
    no second 10 s wait is ever added to the turn."""
    llm = SeqLLM(_wrapped(httpx.ReadTimeout("timed out")), _ALLOW)
    monkeypatch.setattr(guard, "_llm_service", lambda: llm)
    attempts = _counter(guard_retry.CODE_RETRY_ATTEMPT)

    v = _check_input()

    assert (v.action, v.source) == ("block", "error")
    assert len(llm.calls) == 1, "a timeout must NOT be retried"
    assert _counter(guard_retry.CODE_RETRY_ATTEMPT) == attempts


def test_two_connection_errors_fail_closed(guard, monkeypatch):
    """Fail-closed stays the end state: the retry buys ONE chance, it never softens
    a persistent failure into an allow, and it never becomes a third attempt."""
    llm = SeqLLM(httpx.ConnectError("refused"), httpx.ConnectError("refused"), _ALLOW)
    monkeypatch.setattr(guard, "_llm_service", lambda: llm)
    attempts, recovered = _counter(guard_retry.CODE_RETRY_ATTEMPT), _counter(
        guard_retry.CODE_RETRY_RECOVERED)

    v = _check_input()

    assert (v.action, v.source) == ("block", "error")
    assert len(llm.calls) == 2, "bounded: the first call plus ONE retry, never more"
    assert _counter(guard_retry.CODE_RETRY_ATTEMPT) == attempts + 1
    assert _counter(guard_retry.CODE_RETRY_RECOVERED) == recovered, (
        "a failed retry must not count as recovered")


def test_a_block_verdict_is_never_retried(guard, monkeypatch):
    """A model that ANSWERED is never second-guessed — retrying a ``block`` would be
    a safety regression (a second roll of the dice on a refusal)."""
    llm = SeqLLM(_BLOCK, _ALLOW)
    monkeypatch.setattr(guard, "_llm_service", lambda: llm)
    v = _check_input("bạn ủng hộ đảng nào")
    assert (v.action, v.category) == ("block", "politics") and len(llm.calls) == 1


def test_an_unparseable_verdict_is_not_retried(guard, monkeypatch):
    """A parse failure is a guard MALFUNCTION, not a transport fault: it fails closed
    immediately (``parse_error``) with no second call."""
    llm = SeqLLM("totally unparseable ###", _ALLOW)
    monkeypatch.setattr(guard, "_llm_service", lambda: llm)
    attempts = _counter(guard_retry.CODE_RETRY_ATTEMPT)
    v = _check_input()
    assert (v.action, v.source) == ("block", "error") and len(llm.calls) == 1
    assert _counter(guard_retry.CODE_RETRY_ATTEMPT) == attempts


def test_the_output_direction_gets_the_same_one_retry(guard, monkeypatch):
    """``check_output`` shares the ONE model-call door, so R-4 gets the same single
    retry — the fix is at the shared tier, not per direction."""
    llm = SeqLLM(httpx.ConnectError("refused"), _ALLOW)
    monkeypatch.setattr(guard, "_llm_service", lambda: llm)
    v = engine.check_output("nghỉ phép mấy ngày", "Nhân viên nghỉ 12 ngày [c:1].",
                            conn=None, surface="kb_chat", tenant_id="fptshop", turn_id=None)
    assert (v.action, v.direction, v.source) == ("allow", "output", "model")
    assert len(llm.calls) == 2


def test_the_retry_inherits_only_the_remaining_budget(guard, monkeypatch):
    """Total guard budget stays bounded by ``guard_timeout_s`` instead of doubling:
    the retry's timeout is what is LEFT of the budget after the failed attempt and
    the backoff — strictly less than the first call's, and still positive."""
    from services.api.config import settings

    llm = SeqLLM(httpx.ConnectError("refused"), _ALLOW)
    monkeypatch.setattr(guard, "_llm_service", lambda: llm)

    _check_input()

    first, second = llm.calls[0]["timeout"], llm.calls[1]["timeout"]
    assert first == float(settings.guard_timeout_s)
    assert 0 < second < first, "the retry must not restart the whole budget"
    assert first + second <= 2 * first  # i.e. never a doubled wall-clock budget


def test_the_retry_is_skipped_when_the_budget_is_already_spent(guard, monkeypatch):
    """Budget guard, deterministically: when the backoff alone would exceed what is
    left of ``guard_timeout_s``, the guard does NOT retry — it fails closed inside
    its own budget rather than overrunning it."""
    llm = SeqLLM(httpx.ConnectError("refused"), _ALLOW)
    monkeypatch.setattr(guard, "_llm_service", lambda: llm)
    monkeypatch.setattr(guard, "_guard_timeout_s", lambda: 0.2)
    monkeypatch.setattr(guard.random, "uniform", lambda _a, _b: 0.3)  # backoff > budget

    v = _check_input()

    assert (v.action, v.source) == ("block", "error")
    assert len(llm.calls) == 1, "no retry may outlive the guard's own timeout budget"


def test_the_backoff_is_jittered_and_bounded_at_300ms(monkeypatch):
    """Short + jittered (§6.6: backoff with jitter, never a fixed sleep). Bounded at
    300 ms because a refused connection fails in milliseconds — the pause only lets
    a restarting endpoint finish binding, it must never be felt as latency."""
    monkeypatch.setattr(engine, "_redis", lambda: None)
    slept: list[float] = []
    monkeypatch.setattr(time, "sleep", lambda s: slept.append(s))

    for _ in range(12):
        llm = SeqLLM(httpx.ConnectError("refused"), _ALLOW)
        monkeypatch.setattr(engine, "_llm_service", lambda llm=llm: llm)
        _check_input()

    assert len(slept) == 12
    assert all(0 < s <= 0.3 for s in slept), slept
    assert len(set(slept)) > 1, "a fixed sleep is not jitter"
