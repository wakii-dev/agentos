"""mcp-external-gateway T-13 C2/C4/C8 — vendor profile DATA rules (no DB).

* C2: on ci (kind) every URL the platform/adapter DIALS — base, token (exchange/upgrade/
  refresh/revoke), accounts request, MCP — is the in-zone vendor mock; real hosts only for
  uat/prod. And the mock ANSWERS every such OAuth call of every shipped profile (SAMPLE data).
* C4: the authorize URL (opened by the person's browser) is validated but is never an
  egress host.
* C8: every ``audience=direct`` tool names a ``recipient_arg`` that the tool really reads.
"""
from __future__ import annotations

import copy
import importlib.util
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from services.runtime.tools import vendor_profiles as vp

ROOT = Path(__file__).resolve().parents[2]
CHART = ROOT / "infra" / "helm" / "agentos-mcp-external-gateway"
FIXTURES = ROOT / "tools" / "mcp_mock" / "fixtures"
MOCK = "http://vendor-mock.agentos-external.svc.cluster.local:8000"
SHIPPED = sorted(p.stem for p in vp.SHIPPED_DIR.glob("*.json"))
ALL = [*SHIPPED, "acme-social"]


def _profile(key: str) -> dict:
    path = vp.SHIPPED_DIR / f"{key}.json"
    if not path.exists():
        path = vp.SHIPPED_DIR / "synthetic" / f"{key}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _oauth_requests(profile: dict, env: str) -> list[tuple[str, str, str]]:
    """(op, method, url) of every OAuth call the adapter makes in ``env`` — the same URL
    rule as ``vr_oauth.OAuthService._url`` + ``_accounts_request`` (base URL + path)."""
    oauth = (profile.get("auth") or {}).get("oauth") or {}
    if not oauth:
        return []
    base = profile["base_url_by_env"][env].rstrip("/")
    token = urlsplit(oauth["token_url_by_env"][env])
    variables = profile.get("vars") or {}

    def render(path: str) -> str:
        return re.sub(r"\{([a-z_][a-z0-9_]*)\}", lambda m: str(variables[m.group(1)]), path)

    out = []
    exchange = oauth.get("exchange") or {"method": "POST"}
    for op in ("exchange", "upgrade", "refresh_request", "revoke"):
        req = exchange if op == "exchange" else oauth.get(op)
        if not isinstance(req, dict):
            continue
        if req.get("url_from") == "base_url":
            url = base + render(req.get("path") or "")
        else:
            url = f"{token.scheme}://{token.netloc}" + render(req.get("path") or token.path)
        out.append((op, req["method"], url))
    accounts = oauth.get("accounts") or {}
    if accounts.get("from") == "request":
        out.append(("accounts", "GET", base + render(accounts["request"]["path"])))
    return out


# ── C2: ci dials only the in-zone mock ──────────────────────────────────────────────────

@pytest.mark.parametrize("key", SHIPPED)
def test_every_ci_url_the_platform_dials_is_the_in_zone_mock(key):
    profile = _profile(key)
    dialed = [u for _p, env, u in vp._dialed_urls(profile) if env == "ci"]
    dialed += [u for _op, _m, u in _oauth_requests(profile, "ci")]
    assert dialed, key
    real = [u for u in dialed if not u.startswith(f"{MOCK}/")]
    assert real == [], f"{key}: ci dials a real vendor host {real}"
    for env in ("uat", "prod"):          # and the mock never leaks out of ci
        assert not [u for _p, e, u in vp._urls(profile) if e == env and "svc.cluster" in u]


def _mock_client():
    from starlette.testclient import TestClient

    sys.path.insert(0, str(ROOT / "connectors/agentos-mcps-template/servers/vendor-rest/tests"))
    spec = importlib.util.spec_from_file_location("vendor_mock_c2", CHART / "files" /
                                                  "vendor_mock.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    vendors = module.load_vendors(vp.SHIPPED_DIR, FIXTURES)
    vendors.update(module.load_vendors(vp.SHIPPED_DIR / "synthetic", FIXTURES))
    return TestClient(module.create_app(vendors))


@pytest.mark.parametrize("key", ALL)
def test_the_mock_answers_every_ci_oauth_call(key):
    calls = _oauth_requests(_profile(key), "ci")
    if not calls:
        pytest.skip(f"{key} has no OAuth")
    client = _mock_client()
    for op, method, url in calls:
        assert url.startswith(MOCK), url
        res = client.request(method, url[len(MOCK):])
        assert res.status_code == 200, (key, op, url, res.text)
        assert isinstance(res.json(), dict), (key, op)
    by_op = client.get("/__requests").json()[key]
    assert "unrouted" not in by_op, by_op


def test_an_ambiguous_or_unknown_unprefixed_path_is_still_404():
    client = _mock_client()
    assert client.get("/no-such-vendor/x").status_code == 404
    assert client.get("/v26.0/oauth/access_token").status_code == 404   # 2 meta vendors own it


# ── C4: authorize URL validated, never an egress host ───────────────────────────────────

def test_authorize_url_is_validated_but_not_dialed():
    doc = _profile("meta-pages")
    assert not [p for p, _e, _u in vp._dialed_urls(doc) if "authorize_url" in p]
    assert [p for p, _e, _u in vp._urls(doc) if "authorize_url" in p]
    bad = copy.deepcopy(doc)
    bad["auth"]["oauth"]["authorize_url_by_env"]["prod"] = "http://www.facebook.com/x"
    with pytest.raises(vp.VendorProfileRefused) as exc:
        vp.validate_profile(bad)
    assert exc.value.code == "insecure_scheme"


# ── C8: recipient_arg ────────────────────────────────────────────────────────────────────

def _direct_tools():
    for key in ALL:
        for name, tool in _profile(key)["tools"].items():
            if tool["audience"] == "direct":
                yield key, name, tool


def test_every_direct_tool_names_a_real_recipient_argument():
    seen = list(_direct_tools())
    assert {(k, n) for k, n, _ in seen} >= {("zalo-oa", "send_cs_message"),
                                            ("meta-whatsapp", "send_text")}
    for key, name, tool in seen:
        arg = tool.get("recipient_arg")
        fixture = json.loads((FIXTURES / f"{key}.json").read_text(encoding="utf-8"))
        schema = next(t for t in fixture["tools"] if t["name"] == name)["input_schema"]
        assert arg in schema["properties"] and arg in schema.get("required", []), (key, name)


@pytest.mark.parametrize("mutate", [
    lambda t: t.pop("recipient_arg"),
    lambda t: t.update(recipient_arg="nobody"),        # not read by path/query/body
    lambda t: t.update(recipient_arg="account_ref"),   # the sender, never the recipient
])
def test_a_direct_tool_without_a_real_recipient_arg_is_refused(mutate):
    doc = _profile("zalo-oa")
    mutate(doc["tools"]["send_cs_message"])
    with pytest.raises(vp.VendorProfileRefused) as exc:
        vp.validate_profile(doc)
    assert exc.value.code == "recipient_arg_required"
    assert exc.value.path == "tools/send_cs_message/recipient_arg"


def test_recipient_arg_from_a_path_placeholder_is_accepted():
    doc = _profile("tiktok-shop")
    assert doc["tools"]["send_cs_message"]["recipient_arg"] == "conversation_id"
    assert vp.validate_profile(doc)["tools"]["send_cs_message"]["recipient_arg"] == \
        "conversation_id"
