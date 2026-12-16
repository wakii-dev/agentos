"""S4: a failing shadow never changes the legacy reply, never raises, and never leaks text."""
from __future__ import annotations

import logging
import socket
import time

import pytest

from services.runtime.ai import kb_answer
from services.runtime.ai.guard import GuardVerdict
from services.tests._guard_plane_shadow_support import (
    TEXT,
    TOKEN,
    EngineStub,
    fake_turn,
    install_shadow,
    shadow_lines,
    shadow_module,
)

BLOCK = GuardVerdict("block", "politics", "input", "model", 7)
VALID_VERDICT = (
    b'{"action":"allow","category":"none","direction":"input","source":"model",'
    b'"policy_version":7,"tainted":false}'
)


def _closed_url() -> str:
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    return f"http://127.0.0.1:{port}"


def _real_shadow(url: str):
    from services.runtime.ai.guard.guard_plane_client import GuardPlaneClient, Shadow

    client = GuardPlaneClient(url, TOKEN, timeout_s=shadow_module()._TIMEOUT_S)
    return Shadow(client, allow_rate=1.0)


class _RaisingShadow:
    def submit(self, **kwargs):
        raise RuntimeError(f"boom {kwargs['text']}")


def _legacy_reply(monkeypatch) -> object:
    monkeypatch.setattr(kb_answer, "check_input", lambda *a, **kw: BLOCK)
    monkeypatch.setattr(kb_answer, "_guard_context", lambda turn: None)
    monkeypatch.setattr(kb_answer, "emit_done", lambda turn, **kw: {"done": kw})
    return kb_answer._guard_input(fake_turn())


@pytest.mark.parametrize(
    ("case", "expected_error"),
    [
        ("ok", None),
        ("submit_raises", None),
        ("closed_port", "transport"),
        ("http_500", "http_500"),
        ("bad_json", "bad_response"),
        ("slow", "timeout"),
    ],
)
def test_shadow_error_keeps_legacy_reply(monkeypatch, caplog, case, expected_error):
    caplog.set_level(logging.DEBUG)
    expected = _legacy_reply(monkeypatch)
    stub_args = {
        "ok": dict(status=200, body=VALID_VERDICT),
        "http_500": dict(status=500, body=b"boom"),
        "bad_json": dict(status=200, body=b"not json"),
        "slow": dict(status=200, body=VALID_VERDICT, delay_s=3.0),
    }

    if case == "submit_raises":
        install_shadow(monkeypatch, _RaisingShadow())
        url_ctx = None
    elif case == "closed_port":
        install_shadow(monkeypatch, _real_shadow(_closed_url()))
        url_ctx = None
    else:
        stub = EngineStub(**stub_args[case])
        url = stub.__enter__()
        install_shadow(monkeypatch, _real_shadow(url))
        url_ctx = stub

    try:
        started = time.monotonic()
        reply = _legacy_reply(monkeypatch)
        elapsed = time.monotonic() - started
        assert reply == expected
        assert elapsed < 1.0
        if case == "submit_raises":
            warnings = [r for r in caplog.records if r.name == "agentos.runtime.ai.guard.shadow"]
            assert len(warnings) == 1
            assert warnings[0].levelno == logging.WARNING
            assert "RuntimeError" in warnings[0].getMessage()
        else:
            rows = shadow_lines(caplog)
            assert [row["error"] for row in rows] == [expected_error]
            if case == "ok":
                assert rows[0]["engine"]["action"] == "allow"
    finally:
        if url_ctx is not None:
            url_ctx.__exit__(None, None, None)

    assert TEXT not in caplog.text
    assert TOKEN not in caplog.text


def test_pool_refusal_does_not_leak_the_slot(caplog):
    """Five refused pool submits must not exhaust the slots: the 6th check still runs."""
    caplog.set_level(logging.DEBUG)
    from services.runtime.ai.guard.guard_plane_client import Shadow, Verdict

    class _RefusingPool:
        def __init__(self, pool) -> None:
            self._pool = pool
            self.calls = 0

        def submit(self, fn, *args):
            self.calls += 1
            if self.calls <= 5:
                raise RuntimeError("pool closed")
            return self._pool.submit(fn, *args)

    class _EngineClient:
        def check(self, **kwargs):
            return Verdict("allow", "none", "input", "model", 7, False)

    shadow = Shadow(_EngineClient(), allow_rate=1.0)
    pool = _RefusingPool(shadow._pool)
    shadow._pool = pool
    legacy = Verdict("block", "politics", "input", "model", 7, False)
    for n in range(6):
        shadow.submit(
            check_id=f"check-{n}",
            surface="input",
            hook="kb",
            text=TEXT,
            context=None,
            legacy=legacy,
        )

    assert pool.calls == 6
    rows = shadow_lines(caplog)
    assert [row["error"] for row in rows] == [None]
    assert rows[0]["check_id"] == "check-5"
    assert rows[0]["engine"]["action"] == "allow"


def test_client_timeout_exceeds_engine_deadline_plus_grace():
    assert shadow_module()._TIMEOUT_S >= 2.0 + 0.05
