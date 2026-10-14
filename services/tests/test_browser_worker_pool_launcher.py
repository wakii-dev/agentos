"""Browser-worker container entrypoint = `playwright run-server` POOL launcher.

Covers the code-side deploy fix (docs/specs/browser-worker-deploy-codeside-fix.html):
the shared oneclick overlay invokes this pod as
``sh -c "python -m services.runtime.browser_worker"`` and that ``command:`` drops the
image's tini ENTRYPOINT, so the module's __main__ must (a) launch the run-server pool
(not the retired in-process consumer) and (b) re-introduce tini so zombie chromium
children are reaped.
"""
from __future__ import annotations

import services.runtime.browser_worker as bw


def test_run_server_argv_uses_settings(monkeypatch):
    """argv is built from the configured pool port / max-clients."""

    class _S:
        browser_pool_server_port = 9444
        browser_pool_max_clients = 7

    monkeypatch.setattr("services.api.config.settings", _S, raising=False)
    argv = bw._pool_run_server_argv()
    assert argv == [
        "playwright",
        "run-server",
        "--host",
        "0.0.0.0",
        "--port",
        "9444",
        "--max-clients",
        "7",
    ]


def test_run_server_argv_failsafe_defaults(monkeypatch):
    """A settings-import failure must NOT block the launch — fall back to literals
    that match infra/helm/agentops-worker values.yaml (9333 / 16)."""

    import builtins

    real_import = builtins.__import__

    def _boom(name, *a, **k):
        if name == "services.api.config":
            raise RuntimeError("config blew up at boot")
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", _boom)
    argv = bw._pool_run_server_argv()
    assert argv[:2] == ["playwright", "run-server"]
    assert argv[argv.index("--port") + 1] == str(bw._DEFAULT_POOL_PORT) == "9333"
    assert argv[argv.index("--max-clients") + 1] == str(bw._DEFAULT_POOL_MAX_CLIENTS) == "16"


def test_exec_wraps_run_server_in_tini(monkeypatch):
    """When tini is present the launcher execs `tini -s -- playwright run-server …`
    so zombie chromium children are reaped even though the overlay dropped the
    image ENTRYPOINT."""
    import shutil as _shutil

    monkeypatch.setattr(_shutil, "which", lambda _x: "/usr/bin/tini")
    monkeypatch.setattr(bw.os.path, "exists", lambda _p: True)

    captured: dict = {}

    def _fake_execvp(file, args):
        captured["file"] = file
        captured["args"] = args
        raise SystemExit(0)  # execvp never returns; emulate the process replacement

    monkeypatch.setattr(bw.os, "execvp", _fake_execvp)
    try:
        bw._exec_browser_server()
    except SystemExit:
        pass

    assert captured["file"] == "/usr/bin/tini"
    assert captured["args"][:3] == ["/usr/bin/tini", "-s", "--"]
    assert captured["args"][3:5] == ["playwright", "run-server"]


def test_exec_falls_back_to_run_server_without_tini(monkeypatch):
    """If tini is somehow missing the pool still serves (reaping degrades, k8s
    restarts on OOM) — we must not crash the entrypoint."""
    import shutil as _shutil

    monkeypatch.setattr(_shutil, "which", lambda _x: None)
    monkeypatch.setattr(bw.os.path, "exists", lambda _p: False)

    captured: dict = {}

    def _fake_execvp(file, args):
        captured["file"] = file
        captured["args"] = args
        raise SystemExit(0)

    monkeypatch.setattr(bw.os, "execvp", _fake_execvp)
    try:
        bw._exec_browser_server()
    except SystemExit:
        pass

    assert captured["file"] == "playwright"
    assert captured["args"][:2] == ["playwright", "run-server"]
