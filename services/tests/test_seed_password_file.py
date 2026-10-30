"""Spec dev-env-eks: an env reachable beyond the Mac seeds demo users with per-user random
passwords kept ONLY in a 0600 file (``seed-local-users.py --password-file``)."""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _seed(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "infra" / "keycloak"))
    spec = importlib.util.spec_from_file_location(
        "seed_local_users_pw", ROOT / "infra" / "keycloak" / "seed-local-users.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_generates_missing_keeps_existing_and_writes_0600(monkeypatch, tmp_path):
    mod = _seed(monkeypatch)
    path = tmp_path / "demo-users.json"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump({"finance.lead": "kept-value"}, fh)
    got = mod.load_password_file(str(path), ["finance.lead", "hr.lead"], apply=True)
    assert got["finance.lead"] == "kept-value"
    assert got["hr.lead"] and got["hr.lead"] != mod.DEFAULT_PASSWORD and len(got["hr.lead"]) >= 20
    assert json.loads(path.read_text()) == got
    assert (path.stat().st_mode & 0o777) == 0o600
    # idempotent: a second run generates nothing new
    assert mod.load_password_file(str(path), ["finance.lead", "hr.lead"], apply=True) == got


def test_dry_run_does_not_write(monkeypatch, tmp_path):
    mod = _seed(monkeypatch)
    path = tmp_path / "demo-users.json"
    mod.load_password_file(str(path), ["finance.lead"], apply=False)
    assert not path.exists()


def test_refuses_a_world_readable_file(monkeypatch, tmp_path):
    mod = _seed(monkeypatch)
    path = tmp_path / "demo-users.json"
    path.write_text("{}")
    path.chmod(0o644)
    with pytest.raises(SystemExit):
        mod.load_password_file(str(path), ["finance.lead"], apply=True)
