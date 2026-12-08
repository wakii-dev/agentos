"""``/cowork/releases`` — latest version + download link from App Center (spec
``cowork-appcenter-distribution`` R-4/R-5, T-1).

The HTTP layer is stubbed at the ONE outbound door (``http_gateway.fetch``), so the
route, the client, the retry, the shape checks and the link allowlist all run for real
and no byte leaves the test.
"""
from __future__ import annotations

import json
import logging

import pytest

from services.api import _cowork_appcenter as appcenter
from services.runtime.activities.api_fetch import ApiFetchError
from services.runtime.tools import http_gateway
from services.runtime.tools.http_gateway import HttpFetchResult
from services.tests._de_support import OWNER, register_device_permissions

APP_ID = "3a2519c9-0000-0000-0000-000000000001"
OS_IDS = {
    "macos": "3a2519ba-0000-0000-0000-00000000000a",
    "windows": "3a0c6032-0000-0000-0000-00000000000b",
    "ios": "3a0c36d0-0000-0000-0000-00000000000c",
    "android": "3a0c36d0-0000-0000-0000-00000000000d",
}
BASE = "http://appcenter.test"
DL_HOST = "download.example.com"
VERSION_ID = "3a25aaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
SIGNED = f"https://{DL_HOST}/files/rai-cowork-1.0.3.zip?sig=SECRETSIG123"


def _ok(payload) -> HttpFetchResult:
    body = b"" if payload is None else json.dumps(payload).encode()
    return HttpFetchResult(status_code=200, body=body, content_type="application/json")


def _version(**over) -> dict:
    data = {"id": VERSION_ID, "isLatest": False, "isForce": False, "isShowPopup": True,
            "isShowHeader": False, "versionName": "1.0.3", "versionCode": 9,
            "releaseNotes": "Sửa lỗi"}
    data.update(over)
    return data


class FakeAppCenter:
    """Stands in for ``http_gateway.fetch``: replays ``responses`` (last one repeats)."""

    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.responses: list = [_ok(_version())]
        #: When set, ``version/latest`` answers with this (recorded in ``latest_calls``,
        #: not ``calls``): the link route first checks the id is the current latest.
        self.latest = None
        self.latest_calls: list[dict] = []

    async def __call__(self, client, method, url, *, cap, policy, headers=None, params=None,
                       **_kw):
        if self.latest is not None and url.endswith(appcenter.LATEST_PATH):
            self.latest_calls.append({"url": url, "params": params})
            return self.latest
        self.calls.append({"method": method, "url": url, "params": params, "policy": policy})
        item = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture
def fake(monkeypatch):
    stub = FakeAppCenter()
    monkeypatch.setattr(http_gateway, "fetch", stub)
    monkeypatch.setattr(appcenter, "RETRY_BASE_DELAY_S", 0.0)
    monkeypatch.setenv("AGENTOS_COWORK_APPCENTER_URL", BASE)
    monkeypatch.setenv("AGENTOS_COWORK_APPCENTER_APP_ID", APP_ID)
    monkeypatch.setenv("AGENTOS_COWORK_APPCENTER_OS_IDS", json.dumps(OS_IDS))
    monkeypatch.setenv("AGENTOS_COWORK_DOWNLOAD_HOSTS", f" {DL_HOST} ,other.example.com")
    appcenter.clear_cache()
    yield stub
    appcenter.clear_cache()


@pytest.fixture
def client(pg_store, fake):
    from unittest.mock import patch

    from fastapi.testclient import TestClient

    register_device_permissions()
    from services.api.auth import make_dev_token

    with patch("services.api.app._store", pg_store):
        from services.api.app import app

        c = TestClient(app, raise_server_exceptions=False)
        yield c, {"Authorization": f"Bearer {make_dev_token(OWNER)}"}


def _latest(c, h, **params):
    return c.get("/cowork/releases/latest", params=params, headers=h)


def _link(c, h, version_id=VERSION_ID, platform="macos"):
    return c.get(f"/cowork/releases/{version_id}/download-link",
                 params={"platform": platform}, headers=h)


def _counter(endpoint: str, outcome: str) -> float:
    return appcenter.APPCENTER_REQUESTS.labels(endpoint=endpoint, outcome=outcome)._value.get()


# ── Latest: contract per platform ────────────────────────────────────────────

@pytest.mark.parametrize("platform", ["macos", "windows", "ios", "android"])
def test_latest_returns_the_contract_for_each_platform(client, fake, platform):
    c, h = client
    before = _counter("latest", "ok")
    r = _latest(c, h, platform=platform)
    assert r.status_code == 200, r.text
    assert r.json() == {
        "platform": platform, "version_id": VERSION_ID, "version": "1.0.3",
        "version_code": 9, "release_notes": "Sửa lỗi", "is_force": False,
        "show_popup": True, "update_available": False,
    }
    (call,) = fake.calls
    assert call["method"] == "GET"
    assert call["url"] == f"{BASE}/api/v1/version/latest"
    assert call["params"] == {"VersionName": "0.0.0", "VersionCode": 0,
                              "AppId": APP_ID, "OsId": OS_IDS[platform]}
    # The one outbound door, pinned to the configured host only.
    assert call["policy"].allowed_hosts == frozenset({"appcenter.test"})
    assert call["policy"].trusted_hosts == frozenset({"appcenter.test"})
    assert call["policy"].redirect == "reject"
    assert _counter("latest", "ok") == before + 1


def test_latest_sends_the_clients_own_version(client, fake):
    c, h = client
    assert _latest(c, h, platform="ios", current_version="1.0.2",
                   current_code=8).status_code == 200
    assert fake.calls[0]["params"]["VersionName"] == "1.0.2"
    assert fake.calls[0]["params"]["VersionCode"] == 8


def test_bad_platform_is_400(client, fake):
    c, h = client
    r = _latest(c, h, platform="linux")
    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "cowork_release_bad_platform"
    assert fake.calls == []


@pytest.mark.parametrize("payload", [None, {"id": None}, {"id": ""}])
def test_no_version_published_yet(client, fake, payload):
    c, h = client
    fake.responses = [_ok(payload)]
    body = _latest(c, h, platform="windows", current_code=3).json()
    assert body["version_id"] is None and body["version"] is None
    assert body["update_available"] is False and body["show_popup"] is False
    assert body["is_force"] is False


# ── Not configured (503) ─────────────────────────────────────────────────────

@pytest.mark.parametrize("unset", ["AGENTOS_COWORK_APPCENTER_URL",
                                   "AGENTOS_COWORK_APPCENTER_APP_ID",
                                   "AGENTOS_COWORK_APPCENTER_OS_IDS"])
def test_missing_config_is_503(client, fake, monkeypatch, unset):
    c, h = client
    monkeypatch.delenv(unset)
    r = _latest(c, h, platform="macos")
    assert r.status_code == 503
    assert r.json()["detail"]["code"] == "cowork_release_not_configured"
    assert fake.calls == []


def test_platform_without_os_id_is_503(client, fake, monkeypatch):
    c, h = client
    monkeypatch.setenv("AGENTOS_COWORK_APPCENTER_OS_IDS", json.dumps({"macos": OS_IDS["macos"]}))
    assert _latest(c, h, platform="macos").status_code == 200
    r = _latest(c, h, platform="android")
    assert r.status_code == 503
    assert r.json()["detail"]["code"] == "cowork_release_not_configured"


@pytest.mark.parametrize("raw", ["{not json", "[1, 2]", '{"macos": 3}'])
def test_malformed_os_ids_raise_when_read_and_endpoint_says_503(client, monkeypatch, raw):
    from services.api import cowork_appcenter_config

    monkeypatch.setenv("AGENTOS_COWORK_APPCENTER_OS_IDS", raw)
    with pytest.raises(ValueError):
        cowork_appcenter_config.get_cowork_appcenter_os_ids()
    c, h = client
    r = _latest(c, h, platform="macos")
    assert r.status_code == 503
    assert r.json()["detail"]["code"] == "cowork_release_not_configured"


# ── Source failures (503), retry ─────────────────────────────────────────────

def test_unreachable_source_is_503_after_retries(client, fake):
    c, h = client
    before = _counter("latest", "unreachable")
    fake.responses = [ApiFetchError("Không phân giải được host")]
    r = _latest(c, h, platform="macos")
    assert r.status_code == 503
    assert r.json()["detail"]["code"] == "cowork_release_source_failed"
    assert len(fake.calls) == appcenter.ATTEMPTS
    assert _counter("latest", "unreachable") == before + 1


def test_5xx_is_retried_then_503(client, fake):
    c, h = client
    fake.responses = [HttpFetchResult(status_code=503, body=b"")]
    r = _latest(c, h, platform="macos")
    assert r.status_code == 503
    assert len(fake.calls) == appcenter.ATTEMPTS


def test_transient_5xx_then_success_recovers(client, fake):
    c, h = client
    fake.responses = [HttpFetchResult(status_code=502, body=b""), _ok(_version())]
    assert _latest(c, h, platform="macos").status_code == 200
    assert len(fake.calls) == 2


@pytest.mark.parametrize("error", [
    HttpFetchResult(status_code=404, body=b"{}"),
    ApiFetchError("redirect", reason="redirect"),
    ApiFetchError("blocked", reason="ssrf"),
])
def test_final_failures_are_not_retried(client, fake, error):
    c, h = client
    fake.responses = [error]
    assert _latest(c, h, platform="macos").status_code == 503
    assert len(fake.calls) == 1


@pytest.mark.parametrize("result", [
    HttpFetchResult(status_code=200, body=b"<html>login</html>"),
    _ok([1, 2]),
    _ok(_version(versionName=None)),
    _ok(_version(versionCode="nine")),
    _ok(_version(versionCode=-1)),
    _ok(_version(id="not-a-uuid")),
    _ok(_version(isForce="yes")),
    _ok(_version(releaseNotes=7)),
])
def test_wrong_shape_is_503_never_a_guess(client, fake, result):
    c, h = client
    before = _counter("latest", "bad_shape")
    fake.responses = [result]
    r = _latest(c, h, platform="macos")
    assert r.status_code == 503
    assert r.json()["detail"]["code"] == "cowork_release_source_failed"
    assert _counter("latest", "bad_shape") == before + 1


def test_numeric_string_version_code_is_accepted(client, fake):
    c, h = client
    fake.responses = [_ok(_version(versionCode="9"))]
    assert _latest(c, h, platform="macos").json()["version_code"] == 9


# ── update_available + show_popup (deterministic) ────────────────────────────

@pytest.mark.parametrize("params, expected", [
    ({"current_code": 8}, True),
    ({"current_code": 9}, False),
    ({"current_code": 10}, False),
    ({"current_version": "1.0.2"}, True),
    ({"current_version": "1.0.3"}, False),
    ({"current_version": "1.0.10"}, False),  # numeric, not lexical
    ({"current_version": "0.9.99"}, True),
    ({"current_version": "9.0.0", "current_code": 8}, True),  # the build code wins
    ({}, False),
])
def test_update_available(client, fake, params, expected):
    c, h = client
    r = _latest(c, h, platform="macos", **params)
    assert r.status_code == 200, r.text
    assert r.json()["update_available"] is expected


@pytest.mark.parametrize("bad", ["1.0", "v1.0.2", "1.0.2-dev", "1.0.2.3"])
def test_current_version_must_be_semver(client, fake, bad):
    c, h = client
    assert _latest(c, h, platform="macos", current_version=bad).status_code == 422
    assert fake.calls == []


def test_semver_compare_fails_loud_on_a_non_semver_source(client, fake):
    c, h = client
    fake.responses = [_ok(_version(versionName="Build 9"))]
    assert _latest(c, h, platform="macos", current_code=8).status_code == 200
    appcenter.clear_cache()
    r = _latest(c, h, platform="macos", current_version="1.0.2")
    assert r.status_code == 503


@pytest.mark.parametrize("is_latest, is_show_popup, expected", [
    (False, True, True), (False, False, False), (True, True, False), (True, False, False),
])
def test_show_popup_follows_the_mobile_rule(client, fake, is_latest, is_show_popup, expected):
    c, h = client
    fake.responses = [_ok(_version(isLatest=is_latest, isShowPopup=is_show_popup,
                                   isForce=True))]
    body = _latest(c, h, platform="ios").json()
    assert body["show_popup"] is expected
    assert body["is_force"] is True


# ── Cache (60 s per AppId/OsId/sent version) ─────────────────────────────────

def test_latest_is_cached_within_ttl(client, fake):
    c, h = client
    assert _latest(c, h, platform="macos").status_code == 200
    assert _latest(c, h, platform="macos").status_code == 200
    assert len(fake.calls) == 1
    assert appcenter.CACHE_TTL_S == 60.0
    # A different platform is a different OsId ⇒ its own entry.
    assert _latest(c, h, platform="windows").status_code == 200
    assert len(fake.calls) == 2


def test_cache_entry_expires(client, fake):
    c, h = client
    assert _latest(c, h, platform="macos").status_code == 200
    for key, (_exp, value) in list(appcenter._cache.items()):
        appcenter._cache[key] = (0.0, value)
    assert _latest(c, h, platform="macos").status_code == 200
    assert len(fake.calls) == 2


def test_cache_does_not_serve_one_clients_is_latest_to_another(client, fake):
    c, h = client
    fake.responses = [_ok(_version(isLatest=True)), _ok(_version(isLatest=False))]
    assert _latest(c, h, platform="macos", current_code=9).json()["show_popup"] is False
    assert _latest(c, h, platform="macos", current_code=8).json()["show_popup"] is True
    assert len(fake.calls) == 2


def test_failures_are_not_cached(client, fake):
    c, h = client
    fake.responses = [HttpFetchResult(status_code=404, body=b""), _ok(_version())]
    assert _latest(c, h, platform="macos").status_code == 503
    assert _latest(c, h, platform="macos").status_code == 200


# ── Download link (R-5) ──────────────────────────────────────────────────────

def test_link_https_allowlisted_host(client, fake):
    c, h = client
    fake.latest = _ok(_version())
    fake.responses = [_ok({"url": SIGNED})]
    r = _link(c, h)
    assert r.status_code == 200, r.text
    assert r.json() == {"url": SIGNED}
    assert r.headers["cache-control"] == "no-store"
    assert fake.calls[0]["url"] == f"{BASE}/api/v1/link/dowload/{VERSION_ID}"


def test_link_is_never_cached(client, fake):
    c, h = client
    fake.latest = _ok(_version())
    fake.responses = [_ok({"url": SIGNED})]
    assert _link(c, h).status_code == 200
    assert _link(c, h).status_code == 200
    assert len(fake.calls) == 2


@pytest.mark.parametrize("url", [
    "https://evil.example.org/x.zip",
    f"http://{DL_HOST}/x.zip",
    f"https://{DL_HOST}@evil.example.org/x.zip",
    f"https://{DL_HOST}:8443/x.zip",
    f"ftp://{DL_HOST}/x.zip",
    f"javascript:alert('{DL_HOST}')",
    "",
    None,
    f"itms-services://?action=download-manifest&url=https://{DL_HOST}/m.plist",  # not iOS
])
def test_link_outside_allowlist_is_rejected(client, fake, url):
    c, h = client
    fake.latest = _ok(_version())
    before = _counter("link", "rejected")
    fake.responses = [_ok({"url": url})]
    r = _link(c, h, platform="macos")
    assert r.status_code == 503
    assert r.json()["detail"]["code"] == "cowork_release_link_rejected"
    assert _counter("link", "rejected") == before + 1


def test_link_ios_manifest_with_allowed_inner_url(client, fake):
    c, h = client
    fake.latest = _ok(_version())
    manifest = f"itms-services://?action=download-manifest&url=https://{DL_HOST}/m.plist"
    fake.responses = [_ok({"url": manifest})]
    r = _link(c, h, platform="ios")
    assert r.status_code == 200
    assert r.json()["url"] == manifest


@pytest.mark.parametrize("manifest", [
    "itms-services://?action=download-manifest&url=https://evil.example.org/m.plist",
    f"itms-services://?action=download-manifest&url=http://{DL_HOST}/m.plist",
    f"itms-services://?action=install&url=https://{DL_HOST}/m.plist",
    f"itms-services://?action=download-manifest&url=https://{DL_HOST}/a"
    "&url=https://evil.example.org/b",
    "itms-services://?action=download-manifest",
])
def test_link_ios_manifest_with_bad_inner_url_is_rejected(client, fake, manifest):
    c, h = client
    fake.latest = _ok(_version())
    fake.responses = [_ok({"url": manifest})]
    r = _link(c, h, platform="ios")
    assert r.status_code == 503
    assert r.json()["detail"]["code"] == "cowork_release_link_rejected"


@pytest.mark.parametrize("version_id", ["not-a-uuid", "3a25aaaa-bbbb-cccc-dddd-eeeeeeeeeee",
                                        "3a25aaaa-bbbb-cccc-dddd-eeeeeeeeeeeg"])
def test_link_validates_version_id_before_calling_out(client, fake, version_id):
    c, h = client
    fake.latest = _ok(_version())
    r = _link(c, h, version_id=version_id)
    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "cowork_release_bad_version_id"
    assert fake.calls == []


def test_link_without_download_hosts_is_503(client, fake, monkeypatch):
    c, h = client
    fake.latest = _ok(_version())
    monkeypatch.setenv("AGENTOS_COWORK_DOWNLOAD_HOSTS", " , ")
    r = _link(c, h)
    assert r.status_code == 503
    assert r.json()["detail"]["code"] == "cowork_release_not_configured"
    assert fake.calls == []


def test_link_source_down_is_503(client, fake):
    c, h = client
    fake.latest = _ok(_version())
    fake.responses = [ApiFetchError("down")]
    r = _link(c, h)
    assert r.status_code == 503
    assert r.json()["detail"]["code"] == "cowork_release_source_failed"


def test_link_never_reaches_logs_or_metric_labels(client, fake, caplog):
    from prometheus_client import REGISTRY

    c, h = client
    fake.latest = _ok(_version())
    caplog.set_level(logging.DEBUG)
    fake.responses = [_ok({"url": SIGNED})]
    assert _link(c, h).status_code == 200
    rejected = "https://evil.example.org/x.zip?sig=SECRETSIG123"
    fake.responses = [_ok({"url": rejected})]
    assert _link(c, h).status_code == 503
    assert "SECRETSIG123" not in caplog.text
    for metric in REGISTRY.collect():
        for sample in metric.samples:
            assert not any("SECRETSIG123" in str(v) for v in sample.labels.values())


@pytest.mark.parametrize("latest", [
    _version(id="3a25ffff-bbbb-cccc-dddd-eeeeeeeeeeee"),  # a newer release replaced it
    None,                                                # nothing published
])
def test_link_only_for_the_current_latest_version(client, fake, latest):
    """App Center's link endpoint is keyed by id alone, unauthenticated: the route must
    not mint a link for an id that is not this environment's latest (confused deputy)."""
    c, h = client
    fake.latest = _ok(latest)
    r = _link(c, h)
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "cowork_release_version_not_latest"
    assert fake.calls == []  # the link endpoint was never called
    assert fake.latest_calls[0]["params"]["OsId"] == OS_IDS["macos"]


@pytest.mark.parametrize("manifest", [
    f"itms-services://evil.example.org/?action=download-manifest&url=https://{DL_HOST}/m.plist",
    f"itms-services://?action=download-manifest&url=https://{DL_HOST}/m.plist&x=1",
    f"itms-services://?action=download-manifest&url=https://{DL_HOST}/m.plist#frag",
])
def test_link_ios_manifest_shape_matches_the_host_check(client, fake, manifest):
    c, h = client
    fake.latest = _ok(_version())
    fake.responses = [_ok({"url": manifest})]
    r = _link(c, h, platform="ios")
    assert r.status_code == 503
    assert r.json()["detail"]["code"] == "cowork_release_link_rejected"


# ── Auth (default-DENY, devices.link) ────────────────────────────────────────

def test_routes_require_a_token(client, fake):
    c, _ = client
    assert c.get("/cowork/releases/latest", params={"platform": "macos"}).status_code == 401
    assert c.get(f"/cowork/releases/{VERSION_ID}/download-link",
                 params={"platform": "macos"}).status_code == 401
    assert fake.calls == []


def test_routes_are_permission_gated(client, fake):
    from unittest.mock import patch

    c, h = client
    with patch("services.api.authz_evaluator.authorize") as authorize:
        authorize.return_value = type("D", (), {"allow": False, "allowed_roles": ()})()
        assert _latest(c, h, platform="macos").status_code == 403
        assert _link(c, h).status_code == 403
    assert fake.calls == []


def test_routes_resolve_the_devices_link_permission():
    """RED if a route drops to ``current_principal``: both must name ``devices.link``."""
    import inspect

    from services.api import routes_cowork_releases as routes

    for fn in (routes.cowork_release_latest, routes.cowork_release_download_link):
        dep = inspect.signature(fn).parameters["_p"].default.dependency
        assert "devices.link" in inspect.getclosurevars(dep).nonlocals.values()
