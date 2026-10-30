"""Spec dev-env-eks T-5: ONE resolver for where the E2E lanes run and who logs in.

``scripts/e2e/e2e_target.py`` (Python lanes) and its shell twin ``scripts/lib/e2e-target.sh``
target the dev EKS env only (the kind sandbox was removed, GitLab #1579 / #1588): they map its
public host onto the local ingress port-forward without changing URLs; an accounts file maps
demo personas to realm accounts and fails loud on anything it does not know.
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
RESOLVER = ROOT / "scripts" / "e2e" / "e2e_target.py"
SHELL_LIB = ROOT / "scripts" / "lib" / "e2e-target.sh"
ISSUER = "https://realm.example.test/realms/dev"


def _load(monkeypatch, **env: str):
    for key in ("E2E_TARGET", "E2E_HOST", "E2E_PORT", "E2E_DIAL_PORT", "E2E_S3_DIAL_PORT",
                "E2E_KCTX", "E2E_PASSWORD_FILE", "E2E_OIDC_ISSUER", "E2E_OIDC_CLIENT_FILE"):
        monkeypatch.delenv(key, raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    spec = importlib.util.spec_from_file_location("e2e_target_under_test", RESOLVER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _secret(tmp_path: Path, name: str, data: object, mode: int = 0o600) -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(data), encoding="utf-8")
    path.chmod(mode)
    return path


def test_eks_is_the_default_target(monkeypatch):
    t = _load(monkeypatch, E2E_HOST="dev-agentos.example.vn")
    assert (t.TARGET, t.KCTX, t.PORT, t.DIAL_PORT, t.S3_DIAL_PORT) == \
        ("eks", "eks-agentos-dev", 443, 9443, 9080)
    t.assert_sandbox()


def test_removed_kind_target_and_context_are_refused(monkeypatch):
    with pytest.raises(SystemExit, match="must be eks"):
        _load(monkeypatch, E2E_TARGET="kind")
    with pytest.raises(SystemExit, match="not the v3 sandbox context"):
        _load(monkeypatch, E2E_KCTX="kind-agentos")


def test_no_host_and_no_accounts_file_fail_loud(monkeypatch):
    t = _load(monkeypatch)                                  # no E2E_HOST: no kind fallback
    with pytest.raises(SystemExit, match="E2E_HOST is required"):
        t.assert_sandbox()
    with pytest.raises(SystemExit, match="E2E_PASSWORD_FILE is required"):
        t.account("finance.lead")                           # no "demo" fallback either


def test_eks_keeps_public_url_and_dials_the_port_forward(monkeypatch):
    t = _load(monkeypatch, E2E_TARGET="eks", E2E_HOST="dev-agentos.example.vn")
    assert t.ORIGIN == "https://dev-agentos.example.vn"          # no :443 in public URLs
    assert (t.PORT, t.DIAL_PORT, t.S3_DIAL_PORT) == (443, 9443, 9080)
    assert t.DIAL == "https://127.0.0.1:9443"
    t.assert_sandbox()


@pytest.mark.parametrize("port", ["443", "8443", "80", "8080"])
def test_eks_refuses_ports_owned_by_v2_or_kind(monkeypatch, port):
    t = _load(monkeypatch, E2E_TARGET="eks", E2E_HOST="dev-agentos.example.vn",
              E2E_DIAL_PORT=port)
    with pytest.raises(SystemExit, match="refusing local ports"):
        t.assert_sandbox()


def test_v2_target_is_refused(monkeypatch):
    t = _load(monkeypatch, E2E_HOST="agentops.test")  # naming-ignore: v2 name is the refused input under test
    with pytest.raises(SystemExit, match="v2"):
        t.assert_sandbox()


def test_mapped_accounts_resolve_persona_and_login_name(monkeypatch, tmp_path):
    f = _secret(tmp_path, "users.json", {"users": {
        "finance.lead": {"username": "e2e.finance.lead", "password": "pw-1"}}})
    t = _load(monkeypatch, E2E_PASSWORD_FILE=str(f))
    assert t.account("finance.lead") == ("e2e.finance.lead", "pw-1")
    assert t.username("finance.lead") == "e2e.finance.lead"
    assert t.account("e2e.finance.lead") == ("e2e.finance.lead", "pw-1")   # reverse lookup
    with pytest.raises(SystemExit, match="no account for 'hr.lead'"):
        t.account("hr.lead")


def test_flat_accounts_file(monkeypatch, tmp_path):
    f = _secret(tmp_path, "flat.json", {"finance.lead": "pw-2"})
    t = _load(monkeypatch, E2E_PASSWORD_FILE=str(f))
    assert t.account("finance.lead") == ("finance.lead", "pw-2")


@pytest.mark.parametrize("data", [[], {"users": {"x": {"username": "y"}}}, {"x": 1}, {}])
def test_bad_accounts_shape_fails_loud(monkeypatch, tmp_path, data):
    f = _secret(tmp_path, "bad.json", data)
    t = _load(monkeypatch, E2E_PASSWORD_FILE=str(f))
    with pytest.raises(SystemExit, match="E2E_PASSWORD_FILE"):
        t.account("x")


def test_group_readable_accounts_file_is_refused(monkeypatch, tmp_path):
    f = _secret(tmp_path, "open.json", {"finance.lead": "pw"}, mode=0o644)
    t = _load(monkeypatch, E2E_PASSWORD_FILE=str(f))
    with pytest.raises(SystemExit, match="chmod 600"):
        t.account("finance.lead")


def test_eks_without_accounts_file_fails_loud(monkeypatch):
    t = _load(monkeypatch, E2E_TARGET="eks", E2E_HOST="dev-agentos.example.vn")
    with pytest.raises(SystemExit, match="E2E_PASSWORD_FILE is required"):
        t.account("finance.lead")


def test_eks_token_request_targets_the_realm_with_the_env_client(monkeypatch, tmp_path):
    users = _secret(tmp_path, "users.json", {"users": {
        "finance.lead": {"username": "e2e.finance.lead", "password": "pw-1"}}})
    client = _secret(tmp_path, "client.json", {"client_id": "bff-dev", "client_secret": "s"})
    t = _load(monkeypatch, E2E_TARGET="eks", E2E_HOST="dev-agentos.example.vn",
              E2E_PASSWORD_FILE=str(users), E2E_OIDC_ISSUER=ISSUER,
              E2E_OIDC_CLIENT_FILE=str(client))
    url, form, headers, verify = t.token_request("finance.lead")
    assert url == f"{ISSUER}/protocol/openid-connect/token"
    assert (form["username"], form["client_id"]) == ("e2e.finance.lead", "bff-dev")
    assert headers == {} and verify is True        # the realm's public cert IS verified


def test_shell_twin_eks_mapping_is_the_default():
    def run(target: str, extra: str = "") -> dict[str, str]:
        script = (f'{extra} {target} . "$0"; e2e_target_init; '
                  'printf "%s\\n" "$E2E_ORIGIN" "$E2E_DIAL_PORT" "${E2E_CURL_MAP[*]}" '
                  '"${E2E_HOST_RESOLVER_RULES:-}"')
        out = subprocess.run(["bash", "-c", script, str(SHELL_LIB)], capture_output=True,
                             text=True, check=True).stdout.splitlines()
        return dict(zip(("origin", "dial", "curl", "rules"), out))

    env = 'export DEV_EKS_HOST=dev-agentos.example.vn E2E_PASSWORD_FILE="$0";'
    eks = run("E2E_TARGET=eks;", env)
    # #1579: eks is the only target, so it is also what an unset E2E_TARGET resolves to
    assert run("unset E2E_TARGET;", env) == eks
    assert eks["origin"] == "https://dev-agentos.example.vn" and eks["dial"] == "9443"
    assert "--connect-to dev-agentos.example.vn:443:127.0.0.1:9443" in eks["curl"]
    assert eks["rules"].startswith("MAP dev-agentos.example.vn:443 127.0.0.1:9443")


def test_shell_twin_refuses_the_removed_kind_target():
    proc = subprocess.run(["bash", "-c", 'E2E_TARGET=kind; . "$0"; e2e_target_init',
                           str(SHELL_LIB)], capture_output=True, text=True)
    assert proc.returncode != 0 and "must be eks" in proc.stderr


def test_shell_twin_refuses_reserved_ports():
    proc = subprocess.run(
        ["bash", "-c", 'export DEV_EKS_HOST=dev-agentos.example.vn E2E_DIAL_PORT=8443 '
         'E2E_PASSWORD_FILE="$0" E2E_TARGET=eks; . "$0"; e2e_target_init', str(SHELL_LIB)],
        capture_output=True, text=True)
    assert proc.returncode != 0 and "must not be" in proc.stderr
