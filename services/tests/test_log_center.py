"""Log Center shipping (spec agentos-log-center-shipping, #1865) — no network: every
test drives ``LogCenterHandler`` through a fake transport."""
from __future__ import annotations

import json
import logging
import threading
import time
from datetime import UTC, datetime

import pytest

from services.api.config_infra import get_log_center_settings
from services.infra import log_center
from services.infra.log_center import LogCenterHandler, index_for, install_log_center
from services.infra.metrics import LOG_CENTER_RECORDS, LOG_CENTER_STATE

# Built at runtime so no credential-shaped literal sits in the repo.
SECRET_AUTH = "ApiKey " + "q" * 6 + "-not-a-real-key-" + "7" * 6


def _count(outcome: str) -> float:
    return LOG_CENTER_RECORDS.labels(outcome=outcome)._value.get()


def _state(state: str) -> float:
    return LOG_CENTER_STATE.labels(state=state)._value.get()


class FakeTransport:
    def __init__(self, responses=None, hang: threading.Event | None = None):
        self.calls: list[tuple[str, bytes, dict[str, str]]] = []
        self.responses = list(responses or [])
        self.hang = hang
        self.called = threading.Event()

    def __call__(self, url, body, headers):
        self.calls.append((url, body, dict(headers)))
        self.called.set()
        if self.hang is not None:
            self.hang.wait(10)
        if self.responses:
            resp = self.responses.pop(0)
            if isinstance(resp, Exception):
                raise resp
            return resp
        return 200, b'{"errors": false, "items": []}'


def _handler(transport, **kw) -> LogCenterHandler:
    args = dict(service="api", url="https://log-center.example.com/", auth=SECRET_AUTH,
                index="logs-ci-agentos-api-{yyyy.MM.dd}", batch_size=3, flush_seconds=0.05,
                environment="ci", transport=transport, backoff_base_s=0.001)
    args.update(kw)
    return LogCenterHandler(**args)


def _record(msg="hello %s", args=("world",), name="agentos.test", level=logging.INFO,
            **extra) -> logging.LogRecord:
    rec = logging.LogRecord(name, level, __file__, 1, msg, args, None)
    for k, v in extra.items():
        setattr(rec, k, v)
    return rec


def _wait(pred, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.01)
    return False


def _docs(body: bytes) -> list[tuple[dict, dict]]:
    lines = [json.loads(x) for x in body.decode().splitlines() if x]
    return list(zip(lines[0::2], lines[1::2], strict=True))


def test_batches_with_create_op_ecs_fields_and_auth_header():
    t = FakeTransport()
    h = _handler(t)
    shipped0 = _count("shipped")
    try:
        for i in range(3):
            h.emit(_record(run_id=f"run_{i}", tenant_id="t1"))
        assert _wait(lambda: t.calls)
    finally:
        h.close()
    url, body, headers = t.calls[0]
    assert url == "https://log-center.example.com/_bulk"
    assert headers["Authorization"] == SECRET_AUTH
    assert headers["Content-Type"] == "application/x-ndjson"
    pairs = _docs(body)
    assert len(pairs) == 3  # one batch of batch_size
    day = datetime.now(UTC).strftime("%Y.%m.%d")
    for i, (action, doc) in enumerate(pairs):
        assert action == {"create": {"_index": f"logs-ci-agentos-api-{day}"}}
        assert doc["message"] == "hello world"
        assert doc["log"] == {"level": "INFO", "logger": "agentos.test"}
        assert doc["service"] == {"name": "api", "environment": "ci"}
        assert doc["run_id"] == f"run_{i}" and doc["tenant_id"] == "t1"
        assert doc["@timestamp"].endswith("Z")
    assert _count("shipped") - shipped0 == 3


def test_index_for_accepts_serilog_token():
    when = datetime(2026, 11, 6, 23, 0, tzinfo=UTC)
    assert index_for("logs-ci-agentos-worker-{0:yyyy.MM.dd}", when) == \
        "logs-ci-agentos-worker-2026.11.06"


def test_overflow_drops_and_counts_without_blocking():
    gate = threading.Event()
    t = FakeTransport(hang=gate)
    h = _handler(t, queue_max=2, batch_size=1)
    dropped0 = _count("dropped_overflow")
    try:
        h.emit(_record())
        assert t.called.wait(5)  # shipper is now stuck inside the transport
        started = time.monotonic()
        for _ in range(10):
            h.emit(_record())
        assert time.monotonic() - started < 0.5
        assert _count("dropped_overflow") - dropped0 == 8  # 2 fit in the queue
    finally:
        gate.set()
        h.close()


def test_hanging_endpoint_does_not_block_logging():
    gate = threading.Event()
    t = FakeTransport(hang=gate)
    h = _handler(t, batch_size=1)
    try:
        h.emit(_record())
        assert t.called.wait(5)
        started = time.monotonic()
        for _ in range(200):
            h.emit(_record())
        assert time.monotonic() - started < 0.5
    finally:
        gate.set()
        h.close()


def test_retries_5xx_then_ships_and_drops_on_4xx():
    t = FakeTransport(responses=[(503, b""), OSError("boom"), (200, b'{"errors":false}')])
    h = _handler(t, batch_size=1)
    try:
        h.emit(_record())
        assert _wait(lambda: len(t.calls) == 3)
    finally:
        h.close()

    t2 = FakeTransport(responses=[(401, b"")])
    h2 = _handler(t2, batch_size=1)
    err0 = _count("dropped_error")
    try:
        h2.emit(_record())
        assert _wait(lambda: _count("dropped_error") - err0 == 1)
    finally:
        h2.close()
    assert len(t2.calls) == 1  # 401 is not retried


def test_rejected_items_are_counted():
    resp = json.dumps({"errors": True, "items": [
        {"create": {"status": 201}}, {"create": {"status": 400}}]}).encode()
    t = FakeTransport(responses=[(200, resp)])
    h = _handler(t, batch_size=2)
    rej0 = _count("rejected")
    try:
        h.emit(_record())
        h.emit(_record())
        assert _wait(lambda: _count("rejected") - rej0 == 1)
    finally:
        h.close()


def test_a_rejection_names_the_cause_without_the_log_value(caplog):
    resp = json.dumps({"errors": True, "items": [{"create": {"status": 403, "error": {
        "type": "security_exception",
        "reason": "action denied. Preview of field's value: 'customer text'"}}}]}).encode()
    t = FakeTransport(responses=[(200, resp)])
    h = _handler(t, batch_size=1)
    rej0 = _count("rejected")
    try:
        with caplog.at_level(logging.WARNING, logger="agentos.log_center"):
            h.emit(_record())
            assert _wait(lambda: _count("rejected") - rej0 == 1)
    finally:
        h.close()
    assert "status 403 security_exception: action denied." in caplog.text
    assert "customer text" not in caplog.text


def test_secrets_and_pii_are_masked_and_exceptions_ship_type_only():
    t = FakeTransport()
    h = _handler(t, batch_size=1)
    fake_key = "glpat-" + "A" * 24
    try:
        try:
            raise ValueError("dsn " + "postgres://u:" + "pw@db/x")
        except ValueError:
            import sys
            rec = _record("token %s mail %s", (fake_key, "nguyen.van.a@example.com"),
                          level=logging.ERROR)
            rec.exc_info = sys.exc_info()
        h.emit(rec)
        assert _wait(lambda: t.calls)
    finally:
        h.close()
    _action, doc = _docs(t.calls[0][1])[0]
    assert fake_key not in doc["message"]
    assert "nguyen.van.a@example.com" not in doc["message"]
    assert doc["error"] == {"type": "ValueError"}
    assert "postgres://" not in json.dumps(doc)


def test_redaction_failure_withholds_message(monkeypatch):
    class Boom:
        def redact(self, *_a, **_k):
            raise RuntimeError("x")

    monkeypatch.setattr(log_center, "_redactor", Boom())
    monkeypatch.setattr(log_center, "_policy", object())
    assert log_center.scrub("anything") == log_center._WITHHELD


def test_own_and_http_client_records_are_not_shipped():
    t = FakeTransport()
    h = _handler(t, batch_size=1)
    try:
        h.emit(_record(name="httpx"))
        h.emit(_record(name="agentos.log_center"))
        h.emit(_record(name="httpcore.connection"))
        time.sleep(0.2)
    finally:
        h.close()
    assert t.calls == []


@pytest.fixture
def clean_root():
    root = logging.getLogger()
    before = list(root.handlers)
    yield root
    for h in list(root.handlers):
        if h not in before:
            root.removeHandler(h)
            h.close()


def test_disabled_by_default_attaches_nothing(clean_root, monkeypatch):
    for k in ("ENABLED", "URL", "AUTH", "INDEX", "BATCH_SIZE", "FLUSH_SECONDS"):
        monkeypatch.delenv(f"AGENTOS_LOG_CENTER_{k}", raising=False)
    cfg = get_log_center_settings()
    assert cfg["enabled"] is False and cfg["batch_size"] == 200 and cfg["flush_seconds"] == 2.0
    assert install_log_center("api") is None
    assert not any(isinstance(h, LogCenterHandler) for h in clean_root.handlers)
    assert _state("disabled") == 1


@pytest.mark.parametrize("env", [
    {"AGENTOS_LOG_CENTER_URL": "https://log-center.example.com"},          # no auth
    {"AGENTOS_LOG_CENTER_AUTH": SECRET_AUTH},                              # no url
    {"AGENTOS_LOG_CENTER_URL": "ftp://x", "AGENTOS_LOG_CENTER_AUTH": SECRET_AUTH},
])
def test_enabled_but_misconfigured_stays_off_with_one_error(clean_root, monkeypatch,
                                                            caplog, env):
    for k in ("URL", "AUTH"):
        monkeypatch.delenv(f"AGENTOS_LOG_CENTER_{k}", raising=False)
    monkeypatch.setenv("AGENTOS_LOG_CENTER_ENABLED", "true")
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    with caplog.at_level(logging.ERROR, logger="agentos.log_center"):
        assert install_log_center("worker") is None
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1
    assert SECRET_AUTH not in caplog.text
    assert _state("misconfigured") == 1 and _state("active") == 0
    assert not any(isinstance(h, LogCenterHandler) for h in clean_root.handlers)


def test_enabled_installs_once_and_never_logs_the_credential(clean_root, monkeypatch, caplog):
    monkeypatch.setenv("AGENTOS_LOG_CENTER_ENABLED", "true")
    monkeypatch.setenv("AGENTOS_LOG_CENTER_URL", "https://log-center.example.com")
    monkeypatch.setenv("AGENTOS_LOG_CENTER_AUTH", SECRET_AUTH)
    monkeypatch.setenv("AGENTOS_LOG_CENTER_BATCH_SIZE", "nonsense")
    t = FakeTransport()
    with caplog.at_level(logging.DEBUG):
        h = install_log_center("worker", transport=t)
        assert isinstance(h, LogCenterHandler)
        assert install_log_center("worker", transport=t) is h
        assert h._batch_size == 200 and h._index == "logs-agentos-worker-{yyyy.MM.dd}"
        logging.getLogger("agentos.test").info("visible")
        assert _wait(lambda: t.calls)
    assert _state("active") == 1
    assert SECRET_AUTH not in caplog.text
    assert SECRET_AUTH not in repr(h)
    assert all(SECRET_AUTH.encode() not in body for _u, body, _h in t.calls)
