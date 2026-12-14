"""S5: the shadow is built only when a Guard Plane URL is set, and the token never leaks."""
from __future__ import annotations

import logging
import threading
import time

from services.api.config import settings
from services.runtime.ai import kb_answer
from services.runtime.ai.guard import GuardVerdict
from services.tests._guard_plane_shadow_support import (
    TEXT,
    TOKEN,
    fake_turn,
    shadow_lines,
    shadow_module,
)

URL = "http://127.0.0.1:9"


def test_shadow_off_without_url(monkeypatch):
    from services.runtime.ai.guard import guard_plane_client

    built: list = []
    monkeypatch.setattr(guard_plane_client, "GuardPlaneClient",
                        lambda *a, **kw: built.append(a) or None)
    monkeypatch.setattr(settings, "guard_plane_url", "")
    shadow = shadow_module()
    assert shadow.get_shadow() is None
    assert built == []

    monkeypatch.setattr(kb_answer, "check_input",
                        lambda *a, **kw: GuardVerdict("block", "politics", "input", "model", 7))
    monkeypatch.setattr(kb_answer, "_guard_context", lambda turn: None)
    monkeypatch.setattr(kb_answer, "emit_done", lambda turn, **kw: {"done": kw})
    frame = kb_answer._guard_input(fake_turn())

    assert frame is not None
    assert built == []


def test_shadow_built_from_settings(monkeypatch):
    monkeypatch.setattr(settings, "guard_plane_url", URL)
    monkeypatch.setattr(settings, "guard_plane_token", TOKEN)
    monkeypatch.setattr(settings, "guard_plane_shadow_allow_rate", 0.25)

    built = shadow_module().get_shadow()

    assert built is not None
    assert str(built._client._http.base_url).rstrip("/") == URL
    assert built._client._http.headers["Authorization"] == f"Bearer {TOKEN}"
    assert built._allow_rate == 0.25
    assert built._pool._max_workers >= 2


def test_shadow_built_once_under_concurrent_first_use(monkeypatch):
    monkeypatch.setattr(settings, "guard_plane_url", URL)
    shadow = shadow_module()
    builds: list = []

    def slow_build(*args, **kwargs):
        builds.append(args)
        time.sleep(0.05)
        return object()

    monkeypatch.setattr(shadow, "GuardPlaneClient", slow_build)
    monkeypatch.setattr(shadow, "Shadow", lambda client, **kw: object())
    start = threading.Barrier(8)
    seen: list = []

    def first_use():
        start.wait()
        seen.append(shadow.get_shadow())

    threads = [threading.Thread(target=first_use) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert len(builds) == 1
    assert len({id(s) for s in seen}) == 1


def test_token_never_logged_or_in_repr(monkeypatch, caplog):
    from services.api.guard_plane_settings import GuardPlaneSettings

    caplog.set_level(logging.DEBUG)
    shadow_module()
    monkeypatch.setenv("AGENTOS_GUARD_PLANE_TOKEN", TOKEN)
    monkeypatch.setenv("AGENTOS_GUARD_PLANE_URL", URL)
    assert TOKEN not in repr(GuardPlaneSettings())

    monkeypatch.setattr(settings, "guard_plane_url", "http://127.0.0.1:9")
    monkeypatch.setattr(settings, "guard_plane_token", TOKEN)
    assert TOKEN not in repr(settings)

    monkeypatch.setattr(kb_answer, "check_input",
                        lambda *a, **kw: GuardVerdict("block", "politics", "input", "model", 7))
    monkeypatch.setattr(kb_answer, "_guard_context", lambda turn: None)
    monkeypatch.setattr(kb_answer, "emit_done", lambda turn, **kw: {"done": kw})
    kb_answer._guard_input(fake_turn())

    shadow_lines(caplog)
    assert TOKEN not in caplog.text
    assert TEXT not in caplog.text
