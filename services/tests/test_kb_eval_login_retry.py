"""Login retry for the KB eval runners (kb-v2-port S4: one 504 from a busy local
Keycloak aborted a multi-hour golden run)."""
from __future__ import annotations

import asyncio

import httpx
import pytest

from services.runtime.ai.eval.kb_eval_auth import login_with_retry


class _Resp:
    def __init__(self, status: int) -> None:
        self.status_code = status


def _post(script):
    calls = []

    async def post(url, json):
        calls.append(json)
        item = script.pop(0)
        if isinstance(item, Exception):
            raise item
        return _Resp(item)
    return post, calls


async def _no_sleep(_s):
    return None


def test_a_gateway_timeout_is_retried_then_succeeds():
    post, calls = _post([504, 502, 200])
    resp = asyncio.run(login_with_retry(post, "u", {"username": "a"}, sleep=_no_sleep))
    assert resp.status_code == 200 and len(calls) == 3


def test_a_transport_error_is_retried():
    post, calls = _post([httpx.ConnectError("boom"), 200])
    resp = asyncio.run(login_with_retry(post, "u", {}, sleep=_no_sleep))
    assert resp.status_code == 200 and len(calls) == 2


def test_auth_errors_are_not_retried_and_the_last_failure_is_loud():
    post, calls = _post([401])
    assert asyncio.run(login_with_retry(post, "u", {}, sleep=_no_sleep)).status_code == 401
    assert len(calls) == 1
    post, _ = _post([httpx.ConnectError("x")] * 4)
    with pytest.raises(httpx.ConnectError):
        asyncio.run(login_with_retry(post, "u", {}, attempts=4, sleep=_no_sleep))


def test_each_retry_is_logged_without_the_payload(caplog):
    """T-22 pass 3: a flaky Keycloak must be visible; the password never is."""
    post, _calls = _post([503, 200])
    with caplog.at_level("WARNING"):
        asyncio.run(login_with_retry(post, "u", {"password": "s3cr3t-pw"}, sleep=_no_sleep))
    text = caplog.text
    assert "HTTP 503" in text and "retry 1/3" in text
    assert "s3cr3t-pw" not in text
