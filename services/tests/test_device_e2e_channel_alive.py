"""#1567 — the simulated Cowork host must not go silent while the driver waits.

The real host keeps heartbeating while a job or a wait runs (``apps/cowork/src-tauri/
src/channel.rs`` A1/M2); the gateway closes an attached machine silent for more than
60 s. ``device_recon`` once waited for a run with a *blocking* ``L.wait_for`` while
its machine stayed connected: the event loop froze, the WebSocket keepalive pings
stopped, and on EKS (runs slower than on kind) the channel was closed under scenario
C. Red when ``wait_for_async`` blocks the loop again, or when the lane goes back to a
blocking wait inside a coroutine."""
from __future__ import annotations

import ast
import asyncio
import sys
import time
from pathlib import Path

_E2E = Path(__file__).resolve().parents[2] / "scripts" / "e2e"
if str(_E2E) not in sys.path:
    sys.path.insert(0, str(_E2E))

import device_e2e_lib as L  # noqa: E402


def test_wait_for_async_keeps_the_event_loop_serving_while_a_probe_blocks():
    async def scenario() -> tuple[int, str]:
        ticks = 0
        stop = asyncio.Event()

        async def keepalive() -> None:  # stands in for the socket's ping task
            nonlocal ticks
            while not stop.is_set():
                ticks += 1
                await asyncio.sleep(0.02)

        task = asyncio.create_task(keepalive())
        calls = iter([None, None, "done"])

        def slow_probe():
            time.sleep(0.15)  # a blocking HTTP / kubectl call
            return next(calls)

        result = await L.wait_for_async(slow_probe, timeout=5, what="probe", interval=0.01)
        stop.set()
        await task
        return ticks, result

    ticks, result = asyncio.run(scenario())
    assert result == "done"
    # 3 probes x 150 ms with the loop free => many keepalive ticks; a blocking
    # wait would leave the keepalive task at most one tick.
    assert ticks >= 10, ticks


def test_wait_for_async_times_out_loudly():
    async def scenario():
        await L.wait_for_async(lambda: None, timeout=0.1, what="never", interval=0.02)

    try:
        asyncio.run(scenario())
    except TimeoutError as exc:
        assert "never" in str(exc)
    else:
        raise AssertionError("an unmet wait must raise")


def test_device_recon_never_blocks_its_loop_with_a_sync_wait():
    tree = ast.parse((_E2E / "device_recon_e2e.py").read_text(encoding="utf-8"))
    offenders = []
    for fn in ast.walk(tree):
        if not isinstance(fn, ast.AsyncFunctionDef):
            continue
        for node in ast.walk(fn):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr == "wait_for"
                    and isinstance(node.func.value, ast.Name) and node.func.value.id == "L"):
                offenders.append(f"{fn.name}:{node.lineno}")
    sync_waits = [n for n in tree.body if isinstance(n, ast.FunctionDef)
                  and n.name == "wait_terminal"]
    assert not offenders, f"blocking L.wait_for inside a coroutine: {offenders}"
    assert not sync_waits, "wait_terminal must be a coroutine (it waits with a channel open)"
