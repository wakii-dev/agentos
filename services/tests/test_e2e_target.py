"""Spec dev-env-eks T-5: ONE resolver for where the E2E lanes run and who logs in.

``scripts/e2e/e2e_target.py`` (Python lanes) and its shell twin ``scripts/lib/e2e-target.sh``
target the dev EKS env only (the kind sandbox was removed, GitLab #1579 / #1588). Spec
e2e-public-dial: ``E2E_DIAL=public`` (default) dials the public host directly with TLS verified;
``E2E_DIAL=nginx`` maps the public host onto the local ingress port-forward without changing
URLs. An accounts file maps demo personas to realm accounts and fails loud on anything it does
not know.
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import ssl
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
RESOLVER = ROOT / "scripts" / "e2e" / "e2e_target.py"
SHELL_LIB = ROOT / "scripts" / "lib" / "e2e-target.sh"
ISSUER = "https://realm.example.test/realms/dev"


def _load(monkeypatch, **env: str):
    for key in ("E2E_TARGET", "E2E_DIAL", "E2E_HOST", "E2E_PORT", "E2E_DIAL_PORT",
                "E2E_S3_DIAL_PORT",
                "E2E_KCTX", "E2E_PASSWORD_FILE", "E2E_OIDC_ISSUER", "E2E_OIDC_CLIENT_FILE",
                "E2E_CONFIRM_TARGET", "E2E_PREPROD_HOST", "E2E_PREPROD_OIDC_ISSUER", "KUBECONFIG"):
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
    assert (t.TARGET, t.DIAL_MODE, t.KCTX, t.PORT, t.DIAL_PORT, t.S3_DIAL_PORT) == \
        ("eks", "public", "eks-agentos-dev", 443, 9443, 9080)
    t.assert_sandbox()


def test_public_dial_is_the_default_and_goes_to_the_public_host(monkeypatch):
    t = _load(monkeypatch, E2E_HOST="dev-agentos.example.vn")
    assert t.DIAL == t.ORIGIN == "https://dev-agentos.example.vn"
    assert t.DIAL_HOST == "dev-agentos.example.vn"
    assert (t.dial_port("https"), t.dial_port("http")) == (443, 80)
    ctx = t.dial_tls()                          # the Cloudflare edge certificate IS verified
    assert (ctx.verify_mode, ctx.check_hostname) == (ssl.CERT_REQUIRED, True)
    assert t.insecure_tls is t.dial_tls         # former name follows the mode too
    t.assert_sandbox()


def test_nginx_dial_keeps_the_port_forward_and_unverified_tls(monkeypatch):
    t = _load(monkeypatch, E2E_HOST="dev-agentos.example.vn", E2E_DIAL="nginx")
    assert t.DIAL == "https://127.0.0.1:9443" and t.DIAL_HOST == "127.0.0.1"
    assert (t.dial_port("https"), t.dial_port("http")) == (9443, 9080)
    ctx = t.dial_tls()
    assert (ctx.verify_mode, ctx.check_hostname) == (ssl.CERT_NONE, False)
    with pytest.raises(ValueError, match="scheme"):
        t.dial_port("wss")


def test_dial_url_is_identity_on_public(monkeypatch):
    t = _load(monkeypatch, E2E_HOST="dev-agentos.example.vn")
    for url in ("https://dev-agentos.example.vn/api/x?a=1",
                "https://s3.dev-agentos.example.vn/bucket/k?X-Amz-Signature=s",
                "http://s3.dev-agentos.example.vn/bucket/k"):
        assert t.dial_url(url) == url
    with pytest.raises(ValueError, match="scheme"):
        t.dial_url("wss://dev-agentos.example.vn/edge")


def test_dial_url_rewrites_to_the_forward_on_nginx(monkeypatch):
    t = _load(monkeypatch, E2E_HOST="dev-agentos.example.vn", E2E_DIAL="nginx")
    assert t.dial_url("https://s3.dev-agentos.example.vn/b/k?sig=1") == \
        "https://127.0.0.1:9443/b/k?sig=1"
    assert t.dial_url("http://s3.dev-agentos.example.vn/b/k") == "http://127.0.0.1:9080/b/k"
    assert t.dial_url("https://dev-agentos.example.vn/api") == "https://127.0.0.1:9443/api"
    with pytest.raises(ValueError, match="not the target host"):
        t.dial_url("https://elsewhere.example.vn/b/k")   # never silently sent to the forward


def test_lanes_take_the_dial_from_the_resolver_not_loopback():
    """public dials the edge: no lane lib may connect to a hard-coded 127.0.0.1 ingress
    (the device WS + presigned upload/download regressed on exactly that)."""
    libs = [ROOT / "scripts" / "e2e" / n for n in ("device_e2e_lib.py",
                                                    "sheet_row_enrich_lib.py")]
    hard = re.compile(r'create_connection\(\("127\.0\.0\.1"|f"127\.0\.0\.1:\{')
    hits = [f"{p.name}:{n}" for p in libs
            for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1)
            if hard.search(line)]
    assert hits == []


def test_unknown_dial_mode_is_refused(monkeypatch):
    with pytest.raises(SystemExit, match="E2E_DIAL must be public or nginx"):
        _load(monkeypatch, E2E_HOST="dev-agentos.example.vn", E2E_DIAL="kind")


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
    t = _load(monkeypatch, E2E_TARGET="eks", E2E_HOST="dev-agentos.example.vn", E2E_DIAL="nginx")
    assert t.ORIGIN == "https://dev-agentos.example.vn"          # no :443 in public URLs
    assert (t.PORT, t.DIAL_PORT, t.S3_DIAL_PORT) == (443, 9443, 9080)
    assert t.DIAL == "https://127.0.0.1:9443"
    t.assert_sandbox()


@pytest.mark.parametrize("dial", ["public", "nginx"])
@pytest.mark.parametrize("port", ["443", "8443", "80", "8080"])
def test_eks_refuses_ports_owned_by_v2_or_kind(monkeypatch, port, dial):
    # public too: a client that still hard-codes 127.0.0.1:<dial port> must not reach v2
    t = _load(monkeypatch, E2E_TARGET="eks", E2E_HOST="dev-agentos.example.vn",
              E2E_DIAL_PORT=port, E2E_DIAL=dial)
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
    assert verify is True                          # the realm's public cert IS verified
    # urllib's default UA is refused by Cloudflare (1010) before Keycloak sees it (#2248)
    assert headers == {"User-Agent": t.E2E_USER_AGENT}
    assert not headers["User-Agent"].lower().startswith("python-urllib")


def _shell(target: str, extra: str = "") -> dict[str, str]:
    script = (f'set -u; {extra} {target} . "$0"; e2e_target_init; '
              'printf "%s\\n" "$E2E_ORIGIN" "$E2E_DIAL_PORT" '
              '"${E2E_CURL_MAP[*]+${E2E_CURL_MAP[*]}}" "${E2E_HOST_RESOLVER_RULES:-}" '
              '"$E2E_DIAL"')
    out = subprocess.run(["bash", "-c", script, str(SHELL_LIB)], capture_output=True,
                         text=True, check=True).stdout.split("\n")
    return dict(zip(("origin", "dial", "curl", "rules", "mode"), out))


_SHELL_ENV = 'export DEV_EKS_HOST=dev-agentos.example.vn E2E_PASSWORD_FILE="$0";'


def test_shell_twin_eks_mapping_is_the_default():
    eks = _shell("E2E_TARGET=eks;", _SHELL_ENV)
    # #1579: eks is the only target, so it is also what an unset E2E_TARGET resolves to
    assert _shell("unset E2E_TARGET;", _SHELL_ENV) == eks
    assert eks["origin"] == "https://dev-agentos.example.vn" and eks["dial"] == "9443"


def test_shell_twin_public_dial_is_the_default_and_maps_nothing():
    pub = _shell("unset E2E_DIAL;", _SHELL_ENV)
    assert pub == _shell("E2E_DIAL=public;", _SHELL_ENV)
    assert (pub["mode"], pub["curl"], pub["rules"]) == ("public", "", "")


def test_shell_twin_nginx_dial_keeps_the_port_forward_mapping():
    ngx = _shell("E2E_DIAL=nginx;", _SHELL_ENV)
    assert ngx["mode"] == "nginx"
    assert ngx["curl"].startswith("-k --connect-to dev-agentos.example.vn:443:127.0.0.1:9443")
    assert ngx["rules"].startswith("MAP dev-agentos.example.vn:443 127.0.0.1:9443")


def test_shell_twin_refuses_an_unknown_dial():
    proc = subprocess.run(["bash", "-c", f'{_SHELL_ENV} E2E_DIAL=kind; . "$0"; e2e_target_init',
                           str(SHELL_LIB)], capture_output=True, text=True)
    assert proc.returncode != 0 and "E2E_DIAL must be public or nginx" in proc.stderr


def test_shell_twin_public_dial_opens_no_port_forward(tmp_path):
    # a kubectl on PATH that records any call: public must never invoke it
    fake = tmp_path / "kubectl"
    fake.write_text(f'#!/bin/sh\necho called >"{tmp_path}/called"\nexit 1\n')
    fake.chmod(0o755)
    proc = subprocess.run(
        ["bash", "-c", f'{_SHELL_ENV} export PATH="{tmp_path}:$PATH"; . "$0"; e2e_target_init; '
         'e2e_pf_start /dev/null && e2e_pf_stop && echo ok', str(SHELL_LIB)],
        capture_output=True, text=True)
    assert proc.stdout.strip() == "ok", proc.stderr
    assert not (tmp_path / "called").exists()


def test_every_curl_map_expansion_is_safe_when_empty():
    """public leaves E2E_CURL_MAP empty; bash 3.2 + ``set -u`` aborts on a bare
    ``"${E2E_CURL_MAP[@]}"`` of an empty array, so every expansion must be guarded."""
    bare = re.compile(r'(?<!\+)"\$\{E2E_CURL_MAP\[@\]\}"')   # not preceded by the `+` guard
    hits = [f"{path.relative_to(ROOT)}:{n}"
            for path in sorted((ROOT / "scripts").rglob("*.sh"))
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
            if bare.search(line)]
    assert hits == []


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


# ── GitLab #2292: the pre-prod target (the prod cluster before go-live) ──────────────────────

_PREPROD = {"E2E_TARGET": "preprod", "E2E_HOST": "preprod.example.vn"}


def test_preprod_is_refused_without_the_confirming_host(monkeypatch):
    with pytest.raises(SystemExit, match="E2E_CONFIRM_TARGET must name the same host"):
        _load(monkeypatch, **_PREPROD)
    with pytest.raises(SystemExit, match="E2E_CONFIRM_TARGET must name the same host"):
        _load(monkeypatch, **_PREPROD, E2E_CONFIRM_TARGET="other.example.vn")


def test_preprod_dials_public_and_has_no_kube_context(monkeypatch):
    t = _load(monkeypatch, **_PREPROD, E2E_CONFIRM_TARGET="preprod.example.vn",
              KUBECONFIG="/somewhere/else.yaml")
    assert (t.TARGET, t.PREPROD, t.DIAL_MODE) == ("preprod", True, "public")
    # a lane that still builds `kubectl --context <KCTX>` names a context no kubeconfig has
    # ("does not exist"), never "" (= the current-context of whatever KUBECONFIG points at)
    assert t.KCTX == t.NO_KUBE_KCTX and t.KCTX not in ("", t.SANDBOX_KCTX)
    assert os.environ["KUBECONFIG"] == "/dev/null"     # a bare kubectl has no cluster either
    assert t.DIAL == t.ORIGIN == "https://preprod.example.vn"
    t.assert_sandbox()
    with pytest.raises(SystemExit, match="has no kube context"):
        t.require_kube("a check")
    with pytest.raises(SystemExit, match="has no kube context"):
        t.pg_exec("psql", "-c", "select 1")


def test_preprod_refuses_the_nginx_dial_and_a_kube_context(monkeypatch):
    confirmed = {**_PREPROD, "E2E_CONFIRM_TARGET": "preprod.example.vn"}
    with pytest.raises(SystemExit, match="dials public only"):
        _load(monkeypatch, **confirmed, E2E_DIAL="nginx")
    with pytest.raises(SystemExit, match="unset E2E_KCTX"):
        _load(monkeypatch, **confirmed, E2E_KCTX="eks-agentos-dev")
    t = _load(monkeypatch, **confirmed, E2E_KCTX="preprod-no-kube-context")  # what the shell exports
    assert t.KCTX == t.NO_KUBE_KCTX


def test_eks_keeps_its_context_for_kube_steps(monkeypatch):
    t = _load(monkeypatch, E2E_HOST="dev-agentos.example.vn")
    assert t.require_kube("a check") == "eks-agentos-dev"
    assert t.pg_exec("psql")[:3] == ["kubectl", "--context", "eks-agentos-dev"]


def _shell_preprod(extra: str) -> subprocess.CompletedProcess:
    script = (f'set -u; export E2E_PASSWORD_FILE="$0"; E2E_TARGET=preprod; {extra} . "$0"; '
              'e2e_target_init; printf "%s\\n" "$E2E_ORIGIN" "$E2E_KCTX" "$KUBECONFIG" "$E2E_DIAL" '
              '"$E2E_OIDC_ISSUER"; e2e_has_kube && echo kube || echo no-kube')
    env = {k: v for k, v in os.environ.items() if not k.startswith(("E2E_", "KUBECONFIG"))}
    return subprocess.run(["bash", "-c", script, str(SHELL_LIB)], capture_output=True, text=True,
                          env=env)


def test_shell_twin_preprod_needs_the_confirming_host():
    for extra in ("", "E2E_CONFIRM_TARGET=other.example.vn;"):
        proc = _shell_preprod(extra)
        assert proc.returncode != 0 and "set E2E_CONFIRM_TARGET=oshin.frt.vn" in proc.stderr


def test_shell_twin_preprod_is_public_with_no_kubeconfig():
    proc = _shell_preprod("E2E_CONFIRM_TARGET=oshin.frt.vn;")
    assert proc.returncode == 0, proc.stderr
    origin, kctx, kubeconfig, dial, issuer, kube = proc.stdout.split("\n")[:6]
    assert (origin, kctx, kubeconfig, dial, kube) == (
        "https://oshin.frt.vn", "preprod-no-kube-context", "/dev/null", "public", "no-kube")
    assert issuer == "https://keycloak.frt.vn/realms/ain-prod"
    proc = _shell_preprod("E2E_CONFIRM_TARGET=oshin.frt.vn; E2E_DIAL=nginx;")
    assert proc.returncode != 0 and "dials public only" in proc.stderr
