"""Offline tests for ``infra/keycloak/verify-pkce-login.py`` (spec prod-readiness R-10).

Pure: flag parsing + target resolution + the host allow-list. No network, no Keycloak —
``Session.request`` is only exercised up to the guard, which refuses before dialling.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parents[2] / "infra" / "keycloak" / "verify-pkce-login.py"


@pytest.fixture(scope="module")
def mod():
    spec = importlib.util.spec_from_file_location("verify_pkce_login", _PATH)
    assert spec and spec.loader
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _target(mod, *argv):
    return mod.resolve_target(mod.parse_args(list(argv)))


def test_local_defaults_unchanged(mod, monkeypatch):
    monkeypatch.delenv("AGENTOS_HOST", raising=False)
    monkeypatch.delenv("KC_REALM", raising=False)
    t = _target(mod)
    assert not t.remote
    assert t.issuer == "https://agentos.test:8443/auth/realms/agentos"
    assert t.kc_root == "https://agentos.test:8443/auth"
    assert t.app_host == "agentos.test:8443" and t.me_path == "/api/auth/me"
    assert t.allowed == frozenset({"agentos.test"})
    assert mod.read_password(mod.parse_args([]), t) == "demo"


def test_local_mode_still_refuses_other_hosts(mod):
    with pytest.raises(SystemExit):
        _target(mod, "--host", "example.org:443")


def test_remote_mode_parses_issuer_and_app_host(mod):
    t = _target(mod, "--issuer", "https://sso.example.vn/realms/ain-prod",
                "--app-host", "agentos.example.vn", "--me-path", "/api/me")
    assert t.remote and t.realm == "ain-prod"
    assert t.issuer == "https://sso.example.vn/realms/ain-prod"
    assert t.kc_root == "https://sso.example.vn"
    assert t.app_host == "agentos.example.vn" and t.me_path == "/api/me"
    assert t.allowed == frozenset({"agentos.test", "sso.example.vn", "agentos.example.vn"})
    legacy = _target(mod, "--issuer", "https://sso.example.vn/auth/realms/ain-prod/",
                     "--app-host", "agentos.example.vn")
    assert legacy.kc_root == "https://sso.example.vn/auth"
    assert legacy.me_path == "/api/auth/me"


@pytest.mark.parametrize("argv", [
    ["--issuer", "https://sso.example.vn/realms/ain-prod"],                  # no app host
    ["--app-host", "agentos.example.vn"],                                    # no issuer
    ["--issuer", "http://sso.example.vn/realms/x", "--app-host", "a.example.vn"],
    ["--issuer", "https://sso.example.vn/x", "--app-host", "a.example.vn"],
    ["--issuer", "https://u@sso.example.vn/realms/x", "--app-host", "a.example.vn"],
    ["--issuer", "https://sso.example.vn/realms/x", "--app-host", "*.example.vn"],
    ["--issuer", "https://sso.example.vn/realms/x", "--app-host", "https://a.example.vn"],
    ["--issuer", "https://sso.example.vn/realms/x", "--app-host", "a.example.vn",
     "--realm", "other"],
    ["--issuer", "https://sso.example.vn/realms/x", "--app-host", "a.example.vn",
     "--host", "agentos.test:8443"],
    ["--issuer", "https://sso.example.vn/realms/x", "--app-host", "a.example.vn",
     "--me-path", "https://evil.example/me"],
    ["--issuer", "https://agentops.example.vn/realms/x", "--app-host", "a.example.vn"],  # naming-ignore: the v2 host must be refused
])
def test_remote_mode_rejects_bad_flags(mod, argv):
    with pytest.raises(SystemExit):
        _target(mod, *argv)


def test_remote_session_refuses_unlisted_host_before_dialling(mod, monkeypatch):
    t = _target(mod, "--issuer", "https://sso.example.vn/realms/ain-prod",
                "--app-host", "agentos.example.vn")
    sess = mod.Session("sso.example.vn", True, t.allowed)

    def no_network(*_a, **_k):
        raise AssertionError("dialled the network")

    monkeypatch.setattr(mod.urllib.request, "build_opener", no_network)
    for url in ("https://keycloak.internal.svc/realms/ain-prod/protocol/openid-connect/auth",
                "https://sso.example.vn.evil.test/x",
                "http://sso.example.vn/realms/ain-prod"):
        with pytest.raises(SystemExit):
            sess.request("GET", url)


def test_remote_password_is_prompted_not_defaulted(mod, monkeypatch):
    args = mod.parse_args(["--issuer", "https://sso.example.vn/realms/ain-prod",
                           "--app-host", "agentos.example.vn"])
    t = mod.resolve_target(args)
    monkeypatch.setattr(mod.getpass, "getpass", lambda _prompt: "typed-in")
    assert mod.read_password(args, t) == "typed-in"


def test_remote_refuses_password_on_argv(mod):
    args = mod.parse_args(["--issuer", "https://sso.example.vn/realms/ain-prod",
                           "--app-host", "agentos.example.vn", "--password", "x"])
    with pytest.raises(SystemExit):
        mod.read_password(args, mod.resolve_target(args))
