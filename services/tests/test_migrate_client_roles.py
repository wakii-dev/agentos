"""R-3 (spec v3-identity-access-layer): one-shot v2→v3 client-role migration tool.

Offline: a fake Keycloak admin REST transport records every HTTP call and serves an
in-memory realm. Asserts the R-3 acceptance criteria + OQ-4:
  • dry-run table + totals (to_assign / already / unknown / skipped);
  • apply twice ⇒ second run to_assign = 0 (idempotent);
  • only GET/POST ever reach the HTTP layer (never DELETE) — and the client refuses DELETE;
  • a role outside VALID_ROLES - IMPLICIT_ROLES ⇒ UNKNOWN, never assigned, exit 2;
  • platform.admin assigned via a GROUP ⇒ not copied, WARNING line (OQ-4);
  • credentials come from env/stdin only (no CLI flag) and never appear in output;
  • realm guard (ain-dev only unless --allow-realm) + no default Keycloak URL.
"""
from __future__ import annotations

import importlib.util
import json
import re
import urllib.error
import urllib.parse
from pathlib import Path

import pytest

_MODULE_PATH = (
    Path(__file__).resolve().parents[2] / "infra" / "keycloak" / "migrate_client_roles_v2_to_v3.py"
)
_BASE = "https://kc.example.test"
_SECRET = "s3cr3t-admin-pass-xyz"
_TOKEN = "tok-abcdef-should-never-print"


def _load():
    spec = importlib.util.spec_from_file_location("migrate_client_roles_v2_to_v3", _MODULE_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def mig():
    return _load()


VALID = frozenset({"finance.operator", "finance.approver", "platform.admin", "hr.lead"})


class FakeKC:
    """In-memory realm ``ain-dev`` behind the tool's ``transport.send`` contract."""

    def __init__(self, page_size_users: int = 0):
        self.calls: list[tuple[str, str]] = []
        self.clients = {
            "agentops-api": "c-v2",  # naming-ignore: v2 SOURCE client of the v2→v3 migration
            "agentos-api": "c-v3",
            "other": "c-x",
        }
        # v3 client roles (provisioned); hr.lead deliberately missing on v3 in one test.
        self.v3_roles = {"finance.operator", "finance.approver", "platform.admin", "hr.lead"}
        self.users = [{"id": f"u{i}", "username": f"user{i}"} for i in range(page_size_users)]
        self.users += [{"id": "ua", "username": "alice"}, {"id": "ub", "username": "bob"}]
        self.groups = {"g1": {"id": "g1", "name": "fin", "path": "/fin", "children": ["g2"]},
                       "g2": {"id": "g2", "name": "ops", "path": "/fin/ops", "children": []}}
        self.top_groups = ["g1"]
        # role mappings: (kind, id, client_uuid) -> set(names)
        self.maps: dict[tuple[str, str, str], set[str]] = {
            ("users", "ua", "c-v2"): {"finance.operator", "platform.admin", "legacy.weird"},
            ("users", "ua", "c-v3"): {"finance.operator"},
            ("users", "ub", "c-v2"): {"finance.approver"},
            ("groups", "g2", "c-v2"): {"finance.approver", "platform.admin"},
        }

    @staticmethod
    def _page(items, q):
        first = int(q.get("first", ["0"])[0])
        mx = int(q.get("max", ["100"])[0])
        return items[first:first + mx]

    def send(self, method, url, data, headers):
        path = urllib.parse.urlsplit(url).path
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
        self.calls.append((method, url))
        if path.endswith("/protocol/openid-connect/token"):
            return json.dumps({"access_token": _TOKEN}).encode()
        assert headers.get("Authorization") == f"Bearer {_TOKEN}"
        m = re.match(r"^/admin/realms/([^/]+)(/.*)$", path)
        assert m, url
        rest = m.group(2)
        if method == "GET" and rest == "/clients":
            cid = q["clientId"][0]
            return json.dumps([{"id": self.clients[cid], "clientId": cid}]
                              if cid in self.clients else []).encode()
        if method == "GET" and rest == "/clients/c-v3/roles":
            roles = [{"id": f"r-{n}", "name": n} for n in sorted(self.v3_roles)]
            return json.dumps(self._page(roles, q)).encode()
        if method == "GET" and rest == "/users":
            return json.dumps(self._page(self.users, q)).encode()
        if method == "GET" and rest == "/groups":
            return json.dumps(self._page([self._g(g) for g in self.top_groups], q)).encode()
        gm = re.match(r"^/groups/([^/]+)/children$", rest)
        if method == "GET" and gm:
            kids = [self._g(c) for c in self.groups[gm.group(1)]["children"]]
            return json.dumps(self._page(kids, q)).encode()
        rm = re.match(r"^/(users|groups)/([^/]+)/role-mappings/clients/([^/]+)$", rest)
        if rm:
            key = (rm.group(1), rm.group(2), rm.group(3))
            if method == "GET":
                return json.dumps([{"id": f"r-{n}", "name": n}
                                   for n in sorted(self.maps.get(key, set()))]).encode()
            if method == "POST":
                self.maps.setdefault(key, set()).update(r["name"] for r in json.loads(data))
                return b""
        raise AssertionError(f"unexpected call {method} {url}")

    def _g(self, gid):
        g = self.groups[gid]
        return {"id": g["id"], "name": g["name"], "path": g["path"]}


def _kc(mig, fake):
    return mig.KC(_BASE, "ain-dev", fake, _TOKEN)


def _totals(out: str) -> dict[str, int]:
    line = next(ln for ln in out.splitlines() if " totals: " in ln)
    return {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", line)}


def test_dry_run_table_and_totals(mig, capsys):
    fake = FakeKC()
    rc = mig.migrate(_kc(mig, fake), VALID, apply=False)
    out = capsys.readouterr().out
    assert "DRY-RUN" in out
    assert re.search(r"user\s+alice\s+finance\.operator\s+already", out)
    assert re.search(r"user\s+alice\s+platform\.admin\s+assign", out)  # per-user ⇒ copied
    assert re.search(r"user\s+alice\s+legacy\.weird\s+UNKNOWN", out)
    assert re.search(r"user\s+bob\s+finance\.approver\s+assign", out)
    assert re.search(r"group\s+/fin/ops\s+finance\.approver\s+assign", out)  # subgroup found
    assert _totals(out) == {"to_assign": 3, "already": 1, "unknown": 1, "skipped": 1}
    assert rc == 2  # unknown > 0
    assert all(m == "GET" for m, _ in fake.calls)  # dry-run never writes


def test_apply_twice_is_idempotent(mig, capsys):
    fake = FakeKC()
    mig.migrate(_kc(mig, fake), VALID, apply=True)
    first = _totals(capsys.readouterr().out)
    assert first["to_assign"] == 3
    assert fake.maps[("users", "ub", "c-v3")] == {"finance.approver"}
    assert fake.maps[("groups", "g2", "c-v3")] == {"finance.approver"}
    mig.migrate(_kc(mig, fake), VALID, apply=True)
    second = _totals(capsys.readouterr().out)
    assert second["to_assign"] == 0
    assert second["already"] == 4


def test_never_deletes_at_http_layer(mig, capsys):
    fake = FakeKC()
    mig.migrate(_kc(mig, fake), VALID, apply=True)
    mig.migrate(_kc(mig, fake), VALID, apply=True)
    methods = {m for m, _ in fake.calls}
    assert methods <= {"GET", "POST"}, methods
    assert "DELETE" not in methods
    # v2 assignments untouched (nothing removed anywhere)
    assert fake.maps[("users", "ua", "c-v2")] == {"finance.operator", "platform.admin",
                                                    "legacy.weird"}
    with pytest.raises(RuntimeError):
        _kc(mig, fake)._req("DELETE", "/users/ua/role-mappings/clients/c-v3", [])
    with pytest.raises(RuntimeError):
        _kc(mig, fake)._req("PUT", "/users/ua", {})


def test_unknown_role_never_assigned_and_exit_2(mig, capsys):
    fake = FakeKC()
    rc = mig.migrate(_kc(mig, fake), VALID, apply=True)
    assert rc == 2
    assert "legacy.weird" not in fake.maps.get(("users", "ua", "c-v3"), set())
    assert "UNKNOWN" in capsys.readouterr().out


def test_platform_admin_via_group_not_copied_but_warned(mig, capsys):
    fake = FakeKC()
    mig.migrate(_kc(mig, fake), VALID, apply=True)
    out = capsys.readouterr().out
    assert "platform.admin" not in fake.maps[("groups", "g2", "c-v3")]
    assert re.search(r"WARNING group /fin/ops holds platform\.admin", out)
    # per-user platform.admin IS copied (OQ-4 per-user model)
    assert "platform.admin" in fake.maps[("users", "ua", "c-v3")]


def test_role_missing_on_target_is_skipped_exit_3(mig, capsys):
    fake = FakeKC()
    fake.v3_roles.discard("finance.approver")
    del fake.maps[("users", "ua", "c-v2")]  # no unknown roles ⇒ exit reflects target-missing
    rc = mig.migrate(_kc(mig, fake), VALID, apply=True)
    assert rc == 3
    assert "finance.approver" not in fake.maps.get(("users", "ub", "c-v3"), set())
    assert "missing on agentos-api" in capsys.readouterr().out


def test_users_are_paginated(mig, capsys):
    fake = FakeKC(page_size_users=mig.PAGE + 5)  # forces a 2nd page; alice/bob are on it
    mig.migrate(_kc(mig, fake), VALID, apply=False)
    out = capsys.readouterr().out
    assert re.search(r"user\s+bob\s+finance\.approver\s+assign", out)
    user_pages = [u for m, u in fake.calls if "/users?" in u]
    assert len(user_pages) == 2


def test_cli_has_no_credential_flags_and_says_one_shot(mig):
    parser = mig.build_parser()
    opts = {o for a in parser._actions for o in a.option_strings}
    assert not any(re.search(r"pass|secret|token|user|cred", o) for o in opts), opts
    help_text = parser.format_help()
    assert "ONE-SHOT" in help_text and "One-shot" in help_text
    assert "ONE-SHOT" in (mig.__doc__ or "")
    with pytest.raises(SystemExit):
        parser.parse_args(["--password", _SECRET])


def test_realm_guard_and_no_default_url(mig, monkeypatch):
    monkeypatch.delenv("KC_URL", raising=False)
    monkeypatch.delenv("KC_REALM", raising=False)
    with pytest.raises(SystemExit, match="not allowed"):
        mig.main(["--realm", "ain-prod", "--url", _BASE], transport=FakeKC())
    with pytest.raises(SystemExit, match="KC_URL required"):
        mig.main(["--realm", "ain-dev"], transport=FakeKC())


def test_main_env_credentials_no_secret_in_output(mig, monkeypatch, capsys):
    monkeypatch.setenv("KC_ADMIN_USER", "admin")
    monkeypatch.setenv("KC_ADMIN_PASS", _SECRET)
    monkeypatch.setattr(mig, "valid_target_roles", lambda: VALID)
    fake = FakeKC()
    rc = mig.main(["--url", _BASE, "--apply"], transport=fake)
    captured = capsys.readouterr()
    assert rc == 2
    blob = captured.out + captured.err
    assert _SECRET not in blob and _TOKEN not in blob
    # the password travelled only in the token POST body, never in a URL
    assert not any(_SECRET in u for _, u in fake.calls)


def test_valid_target_roles_is_valid_minus_implicit(mig):
    from services.api import auth

    assert mig.valid_target_roles() == auth.VALID_ROLES - auth.IMPLICIT_ROLES
    assert not (mig.valid_target_roles() & auth.IMPLICIT_ROLES)


class ExpiringKC(FakeKC):
    """Admin tokens that die after ``ttl`` admin calls (master ``admin-cli`` lives 60 s;
    a shared realm has thousands of users ⇒ the per-user walk outlives one token)."""

    def __init__(self, ttl: int):
        super().__init__()
        self.ttl, self.issued, self.used, self.current = ttl, 0, 0, ""

    def send(self, method, url, data, headers):
        if urllib.parse.urlsplit(url).path.endswith("/protocol/openid-connect/token"):
            self.issued += 1
            self.current, self.used = f"tok-{self.issued}-should-never-print", 0
            self.calls.append((method, url))
            return json.dumps({"access_token": self.current}).encode()
        if headers.get("Authorization") != f"Bearer {self.current}" or self.used >= self.ttl:
            raise urllib.error.HTTPError(url, 401, "Unauthorized", {}, None)
        self.used += 1
        return super().send(method, url, data, {**headers, "Authorization": f"Bearer {_TOKEN}"})


def test_expired_admin_token_is_renewed_mid_run(mig, monkeypatch, capsys):
    monkeypatch.setenv("KC_ADMIN_USER", "admin")
    monkeypatch.setenv("KC_ADMIN_PASS", _SECRET)
    monkeypatch.setattr(mig, "valid_target_roles", lambda: VALID)
    fake = ExpiringKC(ttl=3)
    rc = mig.main(["--url", _BASE, "--apply"], transport=fake)
    out = capsys.readouterr()
    assert rc == 2  # same verdict as an unexpiring run (legacy.weird is UNKNOWN)
    assert fake.issued > 1  # renewed, not crashed
    assert _totals(out.out)["to_assign"] == 3
    assert fake.maps[("users", "ub", "c-v3")] == {"finance.approver"}
    assert "should-never-print" not in out.out + out.err


def test_token_rejected_after_renewal_fails_loud(mig, monkeypatch):
    monkeypatch.setenv("KC_ADMIN_USER", "admin")
    monkeypatch.setenv("KC_ADMIN_PASS", _SECRET)
    monkeypatch.setattr(mig, "valid_target_roles", lambda: VALID)
    with pytest.raises(urllib.error.HTTPError):
        mig.main(["--url", _BASE, "--dry-run"], transport=ExpiringKC(ttl=0))
