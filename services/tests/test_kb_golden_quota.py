"""Quota pacing + 429 retry for the golden runner (kb-golden-90 R-8, TD-0351).

No cluster, no model, no real waiting: ``asyncio.sleep`` is recorded instead of
slept, and the retry path drives the REAL :meth:`KbChatClient.ask` over an
``httpx.MockTransport`` that rejects the way ``rate_limit_redis.quota_guard``
does — ``Retry-After`` header **and** the structured ``detail`` body — so these
tests pin the contract both sides actually speak rather than a paraphrase of it.

Run:
    .venv/bin/python -m pytest services/tests/test_kb_golden_quota.py -q
"""
from __future__ import annotations

import asyncio

import httpx
import pytest

from services.runtime.ai.eval import kb_golden_quota as quota
from services.runtime.ai.eval import kb_golden_run as runner

_DONE_SSE = (b'event: done\ndata: {"verdict": "answered", "tier": "T2", '
             b'"reply": "Ban duoc nghi 12 ngay.", "conversation_id": "c1"}\n\n')


def _record_sleeps(monkeypatch, module) -> list[float]:
    """Make ``module``'s ``asyncio.sleep`` a recorder — deterministic, no wall time."""
    slept: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        slept.append(seconds)

    monkeypatch.setattr(module.asyncio, "sleep", fake_sleep)
    return slept


def _quota_response(request: httpx.Request, *, retry_after: int = 2) -> httpx.Response:
    """What ``quota_guard`` returns: 429 + header + ``detail`` (api-contract.md)."""
    return httpx.Response(
        429, headers={"Retry-After": str(retry_after)},
        json={"detail": {"error": "RATE_LIMITED", "scope": "user",
                         "retry_after": retry_after,
                         "message_vi": "Bạn đang gửi yêu cầu hơi nhanh."}})


def _client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _chat_server(chat_responses: list[httpx.Response], seen: list[str]):
    """Login always succeeds; ``/kb/chat`` replays ``chat_responses`` in order."""
    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        if request.url.path.endswith("/auth/login"):
            return httpx.Response(200, json={"access_token": "tok"})
        index = min(len([p for p in seen if p.endswith("/kb/chat")]) - 1,
                    len(chat_responses) - 1)
        return chat_responses[index]

    return handle


# ── the derived pace ─────────────────────────────────────────────────────────


def test_default_interval_stays_under_the_server_quota():
    # The point of the default: ~18 req/min against a 20/min limit, so a run does
    # not spend its turns being rejected. A pace ABOVE the quota is the bug.
    assert 60.0 / quota.DEFAULT_MIN_INTERVAL_S <= quota.QUOTA_USER_RPM
    assert quota.DEFAULT_MIN_INTERVAL_S == pytest.approx(3.33, abs=0.01)
    assert runner.DEFAULT_MIN_INTERVAL_S == quota.DEFAULT_MIN_INTERVAL_S


def test_pacer_spaces_the_same_user_and_leaves_other_users_alone(monkeypatch):
    slept = _record_sleeps(monkeypatch, quota)
    pacer = quota.UserPacer(3.0)

    async def go():
        await pacer.wait("finance.lead")     # first turn: nothing to wait for
        await pacer.wait("finance.lead")     # same user: must be spaced
        await pacer.wait("admin.platform")   # other user: own budget, no wait

    asyncio.run(go())
    assert len(slept) == 1
    assert slept[0] == pytest.approx(3.0, abs=0.1)


def test_pacer_disabled_never_sleeps(monkeypatch):
    slept = _record_sleeps(monkeypatch, quota)
    pacer = quota.UserPacer(0.0)

    async def go():
        for _ in range(3):
            await pacer.wait("finance.lead")

    asyncio.run(go())
    assert slept == []
    assert pacer.interval_s == 0.0


# ── how long the server said to wait ────────────────────────────────────────


def test_retry_after_prefers_header_then_body_then_fallback():
    assert quota.retry_after_s(
        httpx.Response(429, headers={"Retry-After": "7"})) == 7.0
    # No header (a different gateway): the structured detail still carries it.
    assert quota.retry_after_s(httpx.Response(
        429, json={"detail": {"error": "RATE_LIMITED", "retry_after": 12}})) == 12.0
    # Unparseable header must fall THROUGH to the body, not become the fallback.
    assert quota.retry_after_s(httpx.Response(
        429, headers={"Retry-After": "soon"},
        json={"detail": {"retry_after": 4}})) == 4.0
    assert quota.retry_after_s(
        httpx.Response(429, text="too many")) == quota.QUOTA_RETRY_FALLBACK_S
    # A nonsense negative wait is clamped, never used to busy-loop.
    assert quota.retry_after_s(
        httpx.Response(429, headers={"Retry-After": "-5"})) == 0.0


def test_an_absurd_retry_after_is_clamped_to_one_window():
    """The retry COUNT being bounded is not the WAIT being bounded.

    ``quota_guard`` can never ask for more than one fixed window, but a 429 from
    something in FRONT of it (ingress ``limit_req``, a CDN, a WAF) routinely carries
    minutes or hours — honouring that parks a 200-conversation run with no way to
    tell it apart from a slow model. Red when the ``min(QUOTA_MAX_WAIT_S, …)`` in
    ``retry_after_s`` is removed: the first assertion returns 7200.0.
    """
    assert quota.retry_after_s(
        httpx.Response(429, headers={"Retry-After": "7200"})) == quota.QUOTA_MAX_WAIT_S
    assert quota.retry_after_s(httpx.Response(
        429, json={"detail": {"retry_after": 86400}})) == quota.QUOTA_MAX_WAIT_S
    # What the API's own quota may legitimately ask for is honoured exactly.
    assert quota.QUOTA_MAX_WAIT_S >= 60.0
    assert quota.retry_after_s(
        httpx.Response(429, headers={"Retry-After": "41"})) == 41.0


# ── the retry, through the real client ───────────────────────────────────────


def test_ask_retries_a_quota_rejection_and_waits_what_the_server_asked():
    seen: list[str] = []
    responses = [_quota_response(None, retry_after=2),
                 httpx.Response(200, content=_DONE_SSE,
                                headers={"content-type": "text/event-stream"})]

    async def go():
        async with _client(_chat_server(responses, seen)) as http:
            client = runner.KbChatClient(http, "https://agentos.test:8443/api", "demo")
            return await client.ask("finance.lead", "Phép năm mấy ngày?",
                                    conversation_id=None)

    with pytest.MonkeyPatch.context() as patch:
        slept = _record_sleeps(patch, runner)
        observed = asyncio.run(go())

    assert observed["error"] is None
    assert (observed["done"] or {})["verdict"] == "answered"
    assert slept == [2.0]                                   # honoured, not guessed
    assert [p for p in seen if p.endswith("/kb/chat")] == ["/api/kb/chat"] * 2


def test_ask_gives_up_after_the_cap_and_reports_the_quota_error():
    # Bounded on purpose: the release gate fails a lane on a turn left with 429
    # (kb_release_check_steps), so an endlessly retrying run would hide a quota
    # problem as a slow run.
    seen: list[str] = []

    async def go():
        async with _client(_chat_server([_quota_response(None, retry_after=1)],
                                        seen)) as http:
            client = runner.KbChatClient(http, "https://agentos.test:8443/api", "demo")
            return await client.ask("finance.lead", "Phép năm mấy ngày?",
                                    conversation_id=None)

    with pytest.MonkeyPatch.context() as patch:
        slept = _record_sleeps(patch, runner)
        observed = asyncio.run(go())

    assert observed["error"]["status"] == runner.QUOTA_STATUS
    assert observed["error"]["retry_after"] == 1.0
    assert len(slept) == runner.MAX_QUOTA_RETRIES
    assert len([p for p in seen if p.endswith("/kb/chat")]) == \
        runner.MAX_QUOTA_RETRIES + 1


def test_ask_does_not_retry_a_non_quota_http_error():
    seen: list[str] = []

    async def go():
        async with _client(_chat_server([httpx.Response(503, text="unavailable")],
                                        seen)) as http:
            client = runner.KbChatClient(http, "https://agentos.test:8443/api", "demo")
            return await client.ask("finance.lead", "Phép năm mấy ngày?",
                                    conversation_id=None)

    with pytest.MonkeyPatch.context() as patch:
        slept = _record_sleeps(patch, runner)
        observed = asyncio.run(go())

    assert observed["error"]["status"] == 503
    assert "retry_after" not in observed["error"]
    assert slept == [] and len([p for p in seen if p.endswith("/kb/chat")]) == 1


def test_an_expired_token_is_refreshed_once_and_the_turn_is_replayed():
    # kb-v2-port S4: a 10-minute run outlived the realm's access token, and 108 of 275
    # turns came back "401 Signature has expired" — a harness gap scored as quality.
    seen: list[str] = []
    responses = [httpx.Response(401, json={"detail": "invalid token: Signature has expired"}),
                 httpx.Response(200, content=_DONE_SSE,
                                headers={"content-type": "text/event-stream"})]

    async def go():
        async with _client(_chat_server(responses, seen)) as http:
            client = runner.KbChatClient(http, "https://agentos.test:8443/api", "demo")
            await client.token("finance.lead")            # cached before the turn
            return await client.ask("finance.lead", "Phép năm mấy ngày?",
                                    conversation_id=None)

    with pytest.MonkeyPatch.context() as patch:
        _record_sleeps(patch, runner)
        observed = asyncio.run(go())

    assert observed["error"] is None
    assert [p.rsplit("/", 1)[-1] for p in seen] == ["login", "chat", "login", "chat"]
