"""scripts/m365_probe.py: mock run, argument validation, step classification, live guard.

Spec docs/specs/m365-connector.html R-10, R-12. Nothing here signs in or hits the network.
"""
from __future__ import annotations

import argparse
import asyncio
import importlib.util
import re
import sys
from pathlib import Path

import pytest

from services.runtime.m365_connector import M365Error, MockM365Connector

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "m365_probe.py"
GUID = "11111111-2222-3333-4444-555555555555"


def _load():
    spec = importlib.util.spec_from_file_location("m365_probe", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["m365_probe"] = mod  # @dataclass resolves cls.__module__ here
    spec.loader.exec_module(mod)
    return mod


probe = _load()


def _run(coro):
    return asyncio.run(coro)


def _args(**over):
    base = dict(list_mail=True, list_calendar=False, send_to_self=False,
                confirm_send=False, show_subjects=False, top=5, days=7)
    base.update(over)
    return argparse.Namespace(**base)


# ── mock run ────────────────────────────────────────────────────────────────

def test_mock_main_passes_every_step(capsys):
    assert probe.main(["--mock"]) == 0
    out = capsys.readouterr().out
    for step in ("whoami", "send-dry-run", "send-to-self", "list-mail", "list-calendar"):
        assert re.search(rf"\[PASS\]\s+{step}\b", out), step
    assert "exit code: 0" in out


def test_mock_output_is_masked_and_has_no_bearer(capsys):
    probe.main(["--mock"])
    out = capsys.readouterr().out
    assert "Bearer" not in out
    assert "s***@example.com" in out
    assert not re.search(r"(?<![*\w])\w{2,}@example\.com", out)


def test_subjects_only_with_flag(capsys):
    subjects = [m.subject for m in _run(MockM365Connector().list_messages(top=5))]
    assert subjects and all(subjects)
    probe.main(["--mock"])
    hidden = capsys.readouterr().out
    assert not any(s in hidden for s in subjects)
    probe.main(["--mock", "--show-subjects"])
    shown = capsys.readouterr().out
    assert all(s in shown for s in subjects)


# ── argument validation ─────────────────────────────────────────────────────

@pytest.mark.parametrize("argv", [
    ["--live"],
    ["--live", "--tenant-id", "contoso.com", "--client-id", "nope"],
    ["--confirm-send"],
    ["--days", "0"],
    ["--top", "99"],
    ["--mock", "--live"],
])
def test_bad_arguments_exit_2(argv):
    with pytest.raises(SystemExit) as ei:
        probe.main(argv)
    assert ei.value.code == 2


# ── pure helpers ────────────────────────────────────────────────────────────

def test_parse_scopes_drops_reserved():
    assert probe.parse_scopes("User.Read openid offline_access Mail.Send") == (
        ["User.Read", "Mail.Send"], ["openid", "offline_access"])


def test_parse_scopes_splits_on_commas():
    assert probe.parse_scopes("User.Read,Mail.Send, profile") == (
        ["User.Read", "Mail.Send"], ["profile"])


def _s(status):
    return probe.Step("x", status)


@pytest.mark.parametrize("statuses,expected", [
    (["PASS", "PASS"], 0),
    (["PASS", "FAIL"], 1),
    (["BLOCKED", "FAIL"], 1),
    (["PASS", "BLOCKED"], 2),
    (["PASS", "SKIP"], 0),
    (["SKIP", "BLOCKED"], 2),
])
def test_exit_code(statuses, expected):
    assert probe.exit_code([_s(x) for x in statuses]) == expected


# ── run_steps classification ────────────────────────────────────────────────

class Failing(MockM365Connector):
    def __init__(self, exc):
        super().__init__()
        self._exc = exc

    async def list_messages(self, **kw):
        raise self._exc


def _list_mail_step(exc):
    steps = _run(probe.run_steps(Failing(exc), _args()))
    return steps, next(s for s in steps if s.name == "list-mail")


def test_consent_error_is_blocked_naming_scope():
    steps, step = _list_mail_step(M365Error("no", reason="consent", scopes_hint=("Mail.Read",)))
    assert step.status == "BLOCKED" and "Mail.Read" in step.detail
    assert probe.exit_code(steps) == 2


def test_auth_error_is_fail():
    steps, step = _list_mail_step(M365Error("expired", reason="auth"))
    assert step.status == "FAIL"
    assert probe.exit_code(steps) == 1


def test_unexpected_error_reports_type_only():
    _, step = _list_mail_step(RuntimeError("alice@corp.com"))
    assert step.status == "FAIL"
    assert "RuntimeError" in step.detail and "alice" not in step.detail


# ── live without msal ───────────────────────────────────────────────────────

def test_live_without_msal_fails_cleanly(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "msal", None)
    code = probe.main(["--live", "--tenant-id", "contoso.com", "--client-id", GUID])
    out = capsys.readouterr().out
    assert code == 1
    assert re.search(r"\[FAIL\].*msal", out)


# ── R-12 ────────────────────────────────────────────────────────────────────

def test_script_embeds_no_guid_and_no_environ():
    src = SCRIPT.read_text(encoding="utf-8")
    guid = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
    assert guid.findall(src) == []
    # The only environment read is the variable the operator names via --token-env.
    assert src.count("os.environ") == 1
    assert "os.environ.get(args.token_env)" in src
