"""#2232 — a device1 "refused" check passes only on the edge-gateway's own refusal.

``O-6 credential của máy A trên device_id khác ⇒ bị chặn trước upgrade`` used to pass
on ANY exception from ``Machine.connect`` — a ``ConnectionRefusedError`` (gateway not
reachable at all) read as "blocked". The gateway answers a credential minted for
another ``device_id`` with ``401 unauthorized`` before the upgrade and a revoked machine
with ``403`` + ``X-Edge-Refusal: revoked`` (``services/edge-gateway/src/app.rs::
refusal_response``). Red when the check goes back to "not connected = refused".
"""
from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest
from websockets.datastructures import Headers
from websockets.exceptions import InvalidStatus
from websockets.http11 import Response

_E2E = Path(__file__).resolve().parents[2] / "scripts" / "e2e"
if str(_E2E) not in sys.path:
    sys.path.insert(0, str(_E2E))

import device_e2e as lane  # noqa: E402
import device_e2e_lib as L  # noqa: E402


def _http_refusal(status: int, body: bytes, reason: str | None = None) -> InvalidStatus:
    headers = Headers()
    if reason is not None:
        headers["X-Edge-Refusal"] = reason
    return InvalidStatus(Response(status, "", headers, body))


class _Socket:
    closed = False

    async def close(self) -> None:
        _Socket.closed = True


def _machine(outcome: BaseException | None) -> L.Machine:
    machine = L.Machine(display_name="e2e-dev-test")

    async def connect() -> dict:
        if outcome is not None:
            raise outcome
        machine.socket = _Socket()
        return {}

    machine.connect = connect  # type: ignore[method-assign]
    return machine


@pytest.mark.parametrize("error", [
    ConnectionRefusedError(61, "Connection refused"),
    ConnectionResetError(54, "Connection reset by peer"),
    TimeoutError("timed out during opening handshake"),
])
def test_a_gateway_that_never_answered_is_not_a_refusal(error):
    ok, detail = asyncio.run(L.expect_refusal(_machine(error), L.TOKEN_REFUSAL))
    assert ok is False
    assert type(error).__name__ in detail


def test_the_gateways_401_for_another_devices_credential_passes():
    error = _http_refusal(401, b"unauthorized\n")
    ok, detail = asyncio.run(L.expect_refusal(_machine(error), L.TOKEN_REFUSAL))
    assert ok is True, detail


@pytest.mark.parametrize("error", [
    _http_refusal(403, b"forbidden\n", "revoked"),   # the other kind of refusal
    _http_refusal(404, b"not found"),                 # ingress: route missing
    _http_refusal(502, b"bad gateway"),               # ingress: gateway down
    _http_refusal(401, b"<html>401 Authorization Required</html>"),  # not the gateway
])
def test_any_other_http_answer_is_not_the_token_refusal(error):
    ok, _ = asyncio.run(L.expect_refusal(_machine(error), L.TOKEN_REFUSAL))
    assert ok is False


def test_a_revoked_machine_must_get_the_403_that_names_it():
    revoked = _http_refusal(403, b"forbidden\n", "revoked")
    assert asyncio.run(L.expect_refusal(_machine(revoked), L.machine_refusal("revoked")))[0]
    not_owner = _http_refusal(403, b"forbidden\n", "not_owner")
    assert not asyncio.run(L.expect_refusal(_machine(not_owner),
                                            L.machine_refusal("revoked")))[0]
    token = _http_refusal(401, b"unauthorized\n")
    assert not asyncio.run(L.expect_refusal(_machine(token), L.machine_refusal("revoked")))[0]


def test_a_channel_that_opens_fails_and_is_closed():
    _Socket.closed = False
    machine = _machine(None)
    ok, detail = asyncio.run(L.expect_refusal(machine, L.TOKEN_REFUSAL))
    assert ok is False and detail == "channel opened"
    assert _Socket.closed and machine.socket is None


# ── the lane scenario itself (red when device_e2e.py goes back to "any exception") ──

class _Http:
    def get(self, *_a, **_k):
        return type("R", (), {"status_code": 404})()

    patch = get


class _Session:
    headers: dict = {}

    def __init__(self, _persona: str) -> None:
        pass


CHECK = "O-6 credential của máy A trên device_id khác ⇒ bị chặn trước upgrade"


def _run_other_person(monkeypatch, outcome: BaseException) -> L.Outcome:
    monkeypatch.setitem(vars(L), "OTHER", "other")  # no account lookup
    monkeypatch.setattr(L, "Session", _Session)

    async def connect(self) -> dict:
        raise outcome

    monkeypatch.setattr(L.Machine, "connect", connect)
    machine = L.Machine(display_name="e2e-dev-a", device_id="dev_a", credential="cred",
                        gateway_url="wss://example.test/edge/connect")
    report = L.Report()
    asyncio.run(lane.scenario_other_person({"http": _Http(), "machine": machine}, report))
    return next(r for r in report.rows if r.name == CHECK)


def test_lane_o6_check_fails_when_the_gateway_is_unreachable(monkeypatch):
    row = _run_other_person(monkeypatch, ConnectionRefusedError(61, "Connection refused"))
    assert row.ok is False, row.detail


def test_lane_o6_check_passes_on_the_gateways_401(monkeypatch):
    row = _run_other_person(monkeypatch, _http_refusal(401, b"unauthorized\n"))
    assert row.ok is True, row.detail
