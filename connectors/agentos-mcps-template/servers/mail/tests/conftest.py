"""Shared fixtures: run the server for real (uvicorn on a free port) and talk to it with the
conformance checker's own client, like servers/jira-confluence/tests. No network beyond
127.0.0.1: Graph is the m365_connector mock adapter or a fake Transport, the object store
an in-memory fake."""
from __future__ import annotations

import socket
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE.parents[2]
AGENTOS = TEMPLATE.parents[1]
for p in (HERE, HERE.parent, TEMPLATE / "sdk", TEMPLATE / "conformance",
          AGENTOS / "services" / "runtime"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import uvicorn  # noqa: E402


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def serve() -> Iterator:
    """``serve(app) -> "http://127.0.0.1:<port>"``; every server is stopped at teardown."""
    servers: list[tuple[uvicorn.Server, threading.Thread]] = []

    def _start(app) -> str:
        port = _free_port()
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port,
                                               log_level="warning"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        deadline = time.monotonic() + 10
        while not server.started:
            if time.monotonic() > deadline:
                raise RuntimeError("server did not start")
            time.sleep(0.02)
        servers.append((server, thread))
        return f"http://127.0.0.1:{port}"

    yield _start
    for server, thread in servers:
        server.should_exit = True
        thread.join(timeout=5)
