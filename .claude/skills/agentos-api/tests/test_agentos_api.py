"""Tests of the agentos-api skill script — no infrastructure.

The API is a local ``http.server`` from the standard library; the script runs as a
subprocess with ``HOME`` pointed at a temp dir, so the real profile dir is never read.
"""
from __future__ import annotations

import importlib.util
import atexit
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parent.parent
# A copy of the skill: a real .env.<profile> in the checkout's skill folder is never read.
_COPY = Path(tempfile.mkdtemp(prefix="agentos-api-skill-"))
shutil.copytree(SKILL / "scripts", _COPY / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
shutil.copy(SKILL / "routes.json", _COPY / "routes.json")
atexit.register(shutil.rmtree, _COPY, True)
SCRIPT = _COPY / "scripts" / "agentos_api.py"
ROUTES = json.loads((SKILL / "routes.json").read_text(encoding="utf-8"))

USERNAME = "test.user"
PASSWORD = "fixture-pass-not-real"     # test fixture, never a real credential

_spec = importlib.util.spec_from_file_location("agentos_api_under_test", SCRIPT)
api = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(api)


class FakeApi:
    """State of the fake API: what it received and how it should answer."""

    def __init__(self):
        self.requests: list[tuple[str, str, dict]] = []   # (method, path, body)
        self.auth_headers: list[str] = []
        self.logins = 0
        self.refreshes = 0
        self.expires_in = 3600
        self.reject_tokens: set[str] = set()
        self.login_status = 200
        self.fail_next: list[int] = []                    # statuses for the next API calls

    def paths(self, method: str | None = None) -> list[str]:
        return [p for m, p, _ in self.requests if method in (None, m)]


def _handler(state: FakeApi):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_a):                       # keep pytest output clean
            pass

        def _send(self, status: int, body, ctype="application/json"):
            raw = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _handle(self):
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length) or b"{}") if length else {}
            path = self.path
            state.requests.append((self.command, path, body))
            if path == "/api/auth/login":
                state.logins += 1
                if state.login_status != 200 or body != {"username": USERNAME,
                                                         "password": PASSWORD}:
                    return self._send(state.login_status if state.login_status != 200 else 401,
                                      {"detail": "invalid credentials"})
                return self._send(200, {"access_token": f"access-{state.logins}",
                                        "refresh_token": f"refresh-{state.logins}",
                                        "expires_in": state.expires_in,
                                        "user": {"username": USERNAME}})
            if path == "/api/auth/refresh":
                state.refreshes += 1
                if not str(body.get("refresh_token", "")).startswith("refresh-"):
                    return self._send(401, {"detail": "invalid refresh token"})
                return self._send(200, {"access_token": f"renewed-{state.refreshes}",
                                        "refresh_token": f"refresh-r{state.refreshes}",
                                        "expires_in": state.expires_in})
            auth = self.headers.get("Authorization", "")
            state.auth_headers.append(auth)
            if not auth.startswith("Bearer ") or auth[7:] in state.reject_tokens:
                return self._send(401, {"detail": "invalid token"})
            if state.fail_next:
                return self._send(state.fail_next.pop(0), {"detail": "upstream"})
            if path == "/api/auth/me":
                return self._send(200, {"username": USERNAME, "email": "u@example.com",
                                        "name": "Test User", "roles": ["admin"],
                                        "tenant_id": "t1"})
            if path.startswith("/api/workflows/wf_conflict"):
                return self._send(409, {
                    "type": "/problems/resource-conflict", "title": "Conflict", "status": 409,
                    "code": "RESOURCE_CONFLICT", "detail": "cannot edit in place",
                    "resolution": {"summary": "clone a draft"}, "trace_id": "t-1",
                }, ctype="application/problem+json")
            if path.startswith("/api/runs/moved"):
                self.send_response(307)
                self.send_header("Location", f"{state.url}/api/admin/users")
                self.send_header("Content-Length", "0")
                return self.end_headers()
            if path.startswith("/api/runs/stream"):
                return self._send(200, b"data: x\n\n", ctype="text/event-stream")
            if path.startswith("/api/admin/mcp/servers"):
                return self._send(200, {"servers": [{
                    "server_key": "s1", "token_strategy": "user", "client_secret": "s3cr3t-value",
                    "password": "hunter2-value", "nested": {"access_token": "tok-value",
                                                            "Authorization": "Bearer abcdefghijk"},
                    "note": "jwt eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ4eHh4In0.c2lnbmF0dXJl here",
                    "max_tokens": 32}]})
            if path.startswith("/api/workflows"):
                return self._send(200, {"items": [{"id": "wf_1", "name": "x" * 4000}],
                                        "page": 1, "page_size": 20, "total": 1})
            return self._send(200, {"ok": True, "echo": body})

        do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = _handle

    return Handler


@pytest.fixture()
def fake():
    state = FakeApi()
    server = ThreadingHTTPServer(("127.0.0.1", 0), _handler(state))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    state.url = f"http://127.0.0.1:{server.server_address[1]}"
    yield state
    server.shutdown()
    server.server_close()


@pytest.fixture()
def home(tmp_path):
    (tmp_path / ".config" / "agentos-api").mkdir(parents=True, mode=0o700)
    return tmp_path


def write_profile(home: Path, url: str, *, name="ci", tier: str | None = "ci", mode=0o600,
                  password=PASSWORD) -> Path:
    lines = [f"AGENTOS_URL={url}", f"AGENTOS_USERNAME={USERNAME}", f"AGENTOS_PASSWORD={password}"]
    if tier is not None:
        lines.append(f"AGENTOS_TIER={tier}")
    path = home / ".config" / "agentos-api" / f"{name}.env"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    path.chmod(mode)
    return path


def cli(home: Path, *args: str, stdin: str | None = None, env: dict | None = None):
    full_env = {"HOME": str(home), "PATH": os.environ.get("PATH", ""), **(env or {})}
    return subprocess.run([sys.executable, str(SCRIPT), *args], input=stdin, env=full_env,
                          capture_output=True, text=True, timeout=60)


def cache_file(home: Path, name="ci") -> Path:
    return home / ".config" / "agentos-api" / f"{name}.token.json"


# ── allowlist as data ────────────────────────────────────────────────────────

def test_routes_file_shape_and_write_flag_matches_method():
    assert ROUTES, "allowlist must not be empty"
    for route in ROUTES:
        assert set(route) - {"multipart"} == {"method", "path", "write", "note"}
        assert route.get("multipart", True) is True             # the flag is only ever true
        assert route["method"] in {"GET", "POST", "PUT", "PATCH"}        # no DELETE in v1
        assert route["path"].startswith("/") and not route["path"].startswith("/api")
        assert route["write"] is (route["method"] != "GET")


def test_no_credential_route_in_allowlist():
    for route in ROUTES:
        assert "credential" not in route["path"].lower()
        assert not route["path"].startswith("/auth/login")
        assert not route["path"].startswith("/auth/refresh")
    for method in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        for path in ("/mcp/credentials", "/mcp/credentials/abc", "/admin/mcp/credentials",
                     "/admin/mcp/credentials/s1/owner"):
            assert api.match_route(ROUTES, method, path) is None


def test_only_run_start_is_a_run_write_and_it_is_ci_only():
    run_writes = {(r["method"], r["path"]) for r in ROUTES
                  if r["write"] and r["path"].startswith("/runs")}
    assert run_writes == {("POST", "/runs")} == set(api.CI_ONLY)


def test_cannot_edit_a_workflow_definition_through_the_allowlist():
    assert api.match_route(ROUTES, "PUT", "/workflows/wf_1") is None
    assert api.match_route(ROUTES, "POST", "/workflows/wf_1/clone") is None
    assert api.match_route(ROUTES, "DELETE", "/workflows/wf_1") is None


def test_skill_catalog_is_readable_but_never_writable():
    # spec skill-catalog-api R-6 (#3147)
    assert api.match_route(ROUTES, "GET", "/skill-catalog") is not None
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        assert api.match_route(ROUTES, method, "/skill-catalog") is None


def test_skill_library_is_readable_but_never_writable():
    # agentos-workflow-design reads the published library to map a new process (#3134)
    for path in ("/skills", "/skills/mcp_lc_x", "/skill-types"):
        assert api.match_route(ROUTES, "GET", path) is not None
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        for path in ("/skills", "/skills/mcp_lc_x", "/skill-types"):
            assert api.match_route(ROUTES, method, path) is None


def test_routes_flag_prints_the_allowlist_without_a_profile(home):
    out = cli(home, "--routes")
    assert out.returncode == 0
    assert "/admin/pack-tables/{name}/versions" in out.stdout
    assert out.stdout.count("\n") == len(ROUTES)


# ── gates (nothing may reach the server) ─────────────────────────────────────

def test_env_file_mode_wider_than_0600_is_refused(home, fake):
    for mode in (0o644, 0o640, 0o604):
        write_profile(home, fake.url, mode=mode)
        out = cli(home, "GET", "/workflows")
        assert out.returncode == 2, out.stderr
        assert "0600" in out.stderr
    assert fake.requests == []


def test_missing_profile_is_refused(home, fake):
    out = cli(home, "GET", "/workflows")
    assert out.returncode == 2 and "no profile file" in out.stderr


def test_path_outside_allowlist_is_refused_before_any_request(home, fake):
    write_profile(home, fake.url)
    for method, path in (("GET", "/admin/users"), ("GET", "/mcp/credentials"),
                         ("POST", "/admin/mcp/credentials"), ("DELETE", "/workflows/wf_1"),
                         ("GET", "/workflows/../admin/users"), ("GET", "/workflows?x=1"),
                         ("GET", "/api/workflows"), ("GET", "/workflows/%2e%2e/x"),
                         ("PUT", "/workflows/wf_1")):
        out = cli(home, method, path, "--write")
        assert out.returncode == 2, (method, path, out.stdout, out.stderr)
    assert fake.requests == []


def test_non_get_without_write_flag_is_refused(home, fake):
    write_profile(home, fake.url)
    for route in (r for r in ROUTES if r["write"]):
        path = route["path"].replace("{", "").replace("}", "")
        out = cli(home, route["method"], path, "--data", "-", stdin="{}")
        assert out.returncode == 2, route
        assert "--write" in out.stderr
    assert fake.requests == []


def test_write_flag_sends_the_json_body(home, fake):
    write_profile(home, fake.url)
    body = {"tenant_id": "t1", "base_version": "1.0.0", "rows": [{"a": 1}]}
    out = cli(home, "POST", "/admin/pack-tables/tbl/versions", "--write", "--data", "-",
              stdin=json.dumps(body))
    assert out.returncode == 0, out.stderr
    assert ("POST", "/api/admin/pack-tables/tbl/versions", body) in fake.requests


def test_path_tricks_are_refused_before_any_request(home, fake):
    write_profile(home, fake.url)
    for path in ("/workflows/", "//workflows", "/workflows//versions", "/workflows/wf 1",
                 "/workflows/wf\u00e9", "/workflows/a\\..\\b", "/runs#x", "workflows",
                 "/workflows/wf_1/versions/1.0.0/restore", "/runs/a/b"):
        out = cli(home, "GET", path)
        assert out.returncode == 2, (path, out.stdout, out.stderr)
        assert "Traceback" not in out.stderr
    assert fake.requests == []


def test_method_is_case_insensitive_but_still_gated(home, fake):
    write_profile(home, fake.url)
    assert cli(home, "get", "/runs").returncode == 0
    assert cli(home, "post", "/runs", "--data", "-", stdin="{}").returncode == 2
    assert cli(home, "delete", "/runs/r1", "--write").returncode == 2
    assert fake.paths("POST") == ["/api/auth/login"] and fake.paths("DELETE") == []


def test_redirect_is_not_followed_and_the_token_goes_nowhere_else(home, fake):
    write_profile(home, fake.url)
    out = cli(home, "GET", "/runs/moved")
    assert out.returncode == 1 and json.loads(out.stdout)["http_status"] == 307
    assert "/api/admin/users" not in fake.paths()
    assert len(fake.auth_headers) == 1


def test_stream_answer_is_refused(home, fake):
    write_profile(home, fake.url)
    out = cli(home, "GET", "/runs/stream")
    assert out.returncode == 1 and "stream" in out.stdout


def test_plain_http_to_a_remote_host_is_refused(home, fake):
    for url in ("http://ci.example.com", "http://127.0.0.1.example.com", "ftp://127.0.0.1"):
        write_profile(home, url)
        out = cli(home, "GET", "/workflows")
        assert out.returncode == 2 and "http" in out.stderr, (url, out.stderr)
        assert PASSWORD not in out.stderr and USERNAME not in out.stderr


def test_profile_directory_writable_by_others_is_refused(home, fake):
    write_profile(home, fake.url)
    (home / ".config" / "agentos-api").chmod(0o777)
    out = cli(home, "GET", "/workflows")
    assert out.returncode == 2 and "directory" in out.stderr
    assert fake.requests == []


def test_token_cache_is_not_written_through_a_link_and_leaves_no_temp_file(home, fake):
    write_profile(home, fake.url)
    target = home / "elsewhere.json"
    target.write_text("{}")
    target.chmod(0o600)
    cache_file(home).symlink_to(target)
    assert cli(home, "GET", "/runs").returncode == 0
    assert target.read_text() == "{}"
    assert not cache_file(home).is_symlink()
    assert (cache_file(home).stat().st_mode & 0o777) == 0o600
    assert sorted(p.name for p in cache_file(home).parent.iterdir()) == ["ci.env", "ci.token.json"]


def test_unreachable_host_fails_sign_in_without_a_traceback(home, fake):
    write_profile(home, "http://127.0.0.1:1")
    out = cli(home, "GET", "/workflows")
    assert out.returncode == 3 and "Traceback" not in out.stderr
    assert PASSWORD not in out.stderr + out.stdout


@pytest.mark.parametrize("tier", [None, "production", "prod", "uat", ""])
def test_run_start_is_refused_unless_tier_is_ci(home, fake, tier):
    write_profile(home, fake.url, tier=tier)
    out = cli(home, "POST", "/runs", "--write", "--data", "-",
              stdin='{"workflow_id": "wf_1", "inputs": {}}')
    assert out.returncode == 2, out.stderr
    assert "AGENTOS_TIER=ci" in out.stderr
    assert fake.requests == []


def test_run_start_is_sent_for_a_ci_profile_and_other_writes_for_production(home, fake):
    write_profile(home, fake.url, tier="ci")
    out = cli(home, "POST", "/runs", "--write", "--data", "-",
              stdin='{"workflow_id": "wf_1", "inputs": {}}')
    assert out.returncode == 0, out.stderr
    write_profile(home, fake.url, name="prod", tier="production")
    out = cli(home, "--profile", "prod", "POST", "/workflows/wf_1/republish-latest-tables",
              "--write")
    assert out.returncode == 0, out.stderr
    assert fake.paths("POST").count("/api/runs") == 1


@pytest.mark.parametrize("url", ["https://agentops.test", "http://127.0.0.1:1/agentops",
                                 "https://ho-AgentOps.example.com"])
def test_url_naming_agentops_is_refused(home, fake, url):
    write_profile(home, url)
    out = cli(home, "GET", "/workflows")
    assert out.returncode == 2 and "agentops" in out.stderr
    assert fake.requests == []


def test_profile_is_picked_by_flag_then_env_then_default(home, fake):
    write_profile(home, fake.url, name="other")
    assert cli(home, "GET", "/runs").returncode == 2               # default ci: missing
    assert cli(home, "GET", "/runs", env={"AGENTOS_PROFILE": "other"}).returncode == 0
    assert cli(home, "--profile", "other", "GET", "/runs").returncode == 0
    assert cli(home, "--profile", "../x", "GET", "/runs").returncode == 2


# ── sign-in, token reuse and renewal ─────────────────────────────────────────

def test_first_call_signs_in_and_next_call_reuses_the_token(home, fake):
    write_profile(home, fake.url)
    assert cli(home, "GET", "/workflows", "--query", "page_size=5").returncode == 0
    assert cli(home, "GET", "/runs").returncode == 0
    assert fake.logins == 1 and fake.refreshes == 0
    assert fake.auth_headers == ["Bearer access-1", "Bearer access-1"]
    assert "/api/workflows?page_size=5" in fake.paths("GET")
    cache = cache_file(home)
    assert (cache.stat().st_mode & 0o777) == 0o600


def test_expired_token_is_renewed_with_the_refresh_token(home, fake):
    write_profile(home, fake.url)
    fake.expires_in = 1                                   # inside the renewal margin
    assert cli(home, "GET", "/runs").returncode == 0
    assert cli(home, "GET", "/runs").returncode == 0
    assert fake.logins == 1 and fake.refreshes == 1
    assert fake.auth_headers == ["Bearer access-1", "Bearer renewed-1"]


def test_rejected_refresh_token_falls_back_to_sign_in(home, fake):
    write_profile(home, fake.url)
    fake.expires_in = 1
    assert cli(home, "GET", "/runs").returncode == 0
    data = json.loads(cache_file(home).read_text())
    data["refresh_token"] = "stale"
    cache_file(home).write_text(json.dumps(data))
    assert cli(home, "GET", "/runs").returncode == 0
    assert fake.logins == 2 and fake.refreshes == 1


def test_token_refused_by_the_api_is_renewed_once_and_the_call_resent(home, fake):
    write_profile(home, fake.url)
    assert cli(home, "GET", "/runs").returncode == 0
    fake.reject_tokens.add("access-1")
    assert cli(home, "GET", "/runs").returncode == 0
    assert fake.auth_headers[-2:] == ["Bearer access-1", "Bearer renewed-1"]


def test_token_cache_with_wide_mode_is_refused(home, fake):
    write_profile(home, fake.url)
    assert cli(home, "GET", "/runs").returncode == 0
    cache_file(home).chmod(0o644)
    out = cli(home, "GET", "/runs")
    assert out.returncode == 2 and "token cache" in out.stderr


def test_wrong_password_exits_3_and_prints_no_credential(home, fake):
    write_profile(home, fake.url, password="wrong-fixture-pass")
    out = cli(home, "GET", "/workflows")
    assert out.returncode == 3
    assert "HTTP 401" in out.stderr
    for text in (out.stdout, out.stderr):
        assert USERNAME not in text and "wrong-fixture-pass" not in text
    assert not cache_file(home).exists()


# ── output: exit codes, masking, size cap ────────────────────────────────────

def test_api_problem_exits_1_and_prints_code_detail_resolution(home, fake):
    write_profile(home, fake.url)
    out = cli(home, "GET", "/workflows/wf_conflict")
    assert out.returncode == 1
    shown = json.loads(out.stdout)
    assert shown["http_status"] == 409 and shown["code"] == "RESOURCE_CONFLICT"
    assert shown["detail"] == "cannot edit in place"
    assert shown["resolution"] == {"summary": "clone a draft"}


def test_get_is_retried_on_a_gateway_error_but_a_write_is_not(home, fake):
    write_profile(home, fake.url)
    fake.fail_next = [503]
    assert cli(home, "GET", "/runs").returncode == 0
    assert fake.paths("GET").count("/api/runs") == 2
    fake.fail_next = [503]
    out = cli(home, "POST", "/admin/mcp/refresh", "--write", "--data", "-",
              stdin='{"tenant_id": "t1"}')
    assert out.returncode == 1
    assert fake.paths("POST").count("/api/admin/mcp/refresh") == 1


def test_secret_like_values_are_masked_and_tokens_never_printed(home, fake):
    write_profile(home, fake.url)
    out = cli(home, "GET", "/admin/mcp/servers", "--query", "tenant_id=t1")
    assert out.returncode == 0
    server = json.loads(out.stdout)["servers"][0]
    assert server["client_secret"] == "***" and server["password"] == "***"
    assert server["nested"] == {"access_token": "***", "Authorization": "***"}
    assert server["token_strategy"] == "user" and server["max_tokens"] == 32
    assert "eyJhbGci" not in out.stdout
    for text in (out.stdout, out.stderr):
        for leak in ("s3cr3t-value", "hunter2-value", "tok-value", "abcdefghijk", "access-1",
                     USERNAME, PASSWORD):
            assert leak not in text


def test_whoami_prints_only_name_and_roles(home, fake):
    write_profile(home, fake.url)
    out = cli(home, "--whoami")
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == {"name": "Test User", "roles": ["admin"]}


def test_output_is_cut_at_max_bytes(home, fake):
    write_profile(home, fake.url)
    out = cli(home, "GET", "/workflows", "--max-bytes", "200")
    assert out.returncode == 0
    assert "[cut: 200 of" in out.stdout
    assert len(out.stdout.encode()) < 400
    full = cli(home, "GET", "/workflows", "--max-bytes", "100000")
    assert "[cut:" not in full.stdout and json.loads(full.stdout)["total"] == 1


def test_out_writes_the_whole_masked_answer_and_prints_only_its_size(home, fake, tmp_path):
    write_profile(home, fake.url)
    cut = cli(home, "GET", "/admin/mcp/servers", "--query", "tenant_id=t1", "--max-bytes", "50")
    assert "--out FILE" in cut.stdout                 # the cut tells how to get it whole (#3404)
    target = tmp_path / "servers.json"
    out = cli(home, "GET", "/admin/mcp/servers", "--query", "tenant_id=t1", "--max-bytes", "50",
              "--out", str(target))
    assert out.returncode == 0, out.stderr
    text = target.read_text(encoding="utf-8")
    assert out.stdout.strip() == f"wrote {len(text.encode())} bytes to {target}"
    server = json.loads(text)["servers"][0]           # whole, despite --max-bytes 50
    assert server["client_secret"] == "***" and server["token_strategy"] == "user"
    for leak in ("s3cr3t-value", "hunter2-value", "tok-value", "eyJhbGci", PASSWORD):
        assert leak not in text


def test_out_into_a_missing_folder_is_refused_before_any_request(home, fake, tmp_path):
    write_profile(home, fake.url)
    for target in (tmp_path / "no-such-dir" / "x.json", tmp_path):
        out = cli(home, "GET", "/workflows", "--out", str(target))
        assert out.returncode == 2 and "--out" in out.stderr
    assert fake.requests == []


def test_bad_usage_exits_2(home, fake):
    write_profile(home, fake.url)
    assert cli(home).returncode == 2
    assert cli(home, "GET", "/runs", "--query", "novalue").returncode == 2
    assert cli(home, "POST", "/admin/mcp/refresh", "--write", "--data", "-",
               stdin="not json").returncode == 2
    assert fake.requests == []


def test_mask_unit():
    masked = api.mask({"refresh_token": "a", "tokens": 5, "x-api-key": "k", "secret_ref": "r",
                       "password": "", "items": [{"Cookie": "c", "name": "n"}]})
    assert masked == {"refresh_token": "***", "tokens": 5, "x-api-key": "***",
                      "secret_ref": "***", "password": "", "items": [{"Cookie": "***",
                                                                      "name": "n"}]}


def test_text_edit_routes_read_freely_and_write_only_with_the_flag(home, fake):
    write_profile(home, fake.url)
    assert cli(home, "GET", "/workflows/wf_1/texts").returncode == 0
    refused = cli(home, "POST", "/workflows/wf_1/text-edits", "--data", "-", stdin="{}")
    assert refused.returncode == 2
    assert fake.paths("POST").count("/api/workflows/wf_1/text-edits") == 0
    sent = cli(home, "POST", "/workflows/wf_1/text-edits", "--write", "--data", "-",
               stdin='{"base_version": "1.0.0", "edits": []}')
    assert sent.returncode == 0, sent.stderr
    assert fake.paths("POST").count("/api/workflows/wf_1/text-edits") == 1


def test_source_edit_routes_read_freely_and_write_only_with_the_flag(home, fake):
    write_profile(home, fake.url)
    assert cli(home, "GET", "/workflows/wf_1/source").returncode == 0
    body = '{"base_version": "1.0.0", "definition": {"steps": []}, "dry_run": true}'
    refused = cli(home, "POST", "/workflows/wf_1/source-edits", "--data", "-", stdin=body)
    assert refused.returncode == 2
    assert fake.paths("POST").count("/api/workflows/wf_1/source-edits") == 0
    sent = cli(home, "POST", "/workflows/wf_1/source-edits", "--write", "--data", "-", stdin=body)
    assert sent.returncode == 0, sent.stderr
    assert fake.paths("POST").count("/api/workflows/wf_1/source-edits") == 1


def test_source_create_is_allowed_and_write_only_with_the_flag(home, fake):
    # spec workflow-create-api R-5 (#3182)
    assert api.match_route(ROUTES, "POST", "/workflows/source-creates")["write"] is True
    write_profile(home, fake.url)
    body = ('{"pack_id": "p1", "workflow_id": "wf_new", "name": "n", "description": "d", '
            '"definition": {"steps": []}, "dry_run": true}')
    refused = cli(home, "POST", "/workflows/source-creates", "--data", "-", stdin=body)
    assert refused.returncode == 2
    assert fake.paths("POST").count("/api/workflows/source-creates") == 0
    sent = cli(home, "POST", "/workflows/source-creates", "--write", "--data", "-", stdin=body)
    assert sent.returncode == 0, sent.stderr
    assert fake.paths("POST").count("/api/workflows/source-creates") == 1


def test_publish_is_write_only_and_sends_its_query_on_post(home, fake):
    # spec workflow-create-api R-10: version_id / force / reason travel as query params
    assert api.match_route(ROUTES, "POST", "/workflows/wf_1/publish")["write"] is True
    write_profile(home, fake.url)
    refused = cli(home, "POST", "/workflows/wf_1/publish", "--query", "version_id=wfv_1")
    assert refused.returncode == 2
    assert not [p for p in fake.paths("POST") if p.startswith("/api/workflows/wf_1/publish")]
    sent = cli(home, "POST", "/workflows/wf_1/publish", "--write", "--query", "version_id=wfv_1",
               "--query", "force=true", "--query", "reason=no test data")
    assert sent.returncode == 0, sent.stderr
    assert fake.paths("POST") == [
        "/api/auth/login",
        "/api/workflows/wf_1/publish?version_id=wfv_1&force=true&reason=no+test+data"]


def test_a_body_that_carries_a_masked_value_is_not_sent(home, fake):
    """What the script printed as *** is not the real value: sending it back would save it."""
    write_profile(home, fake.url)
    body = ('{"base_version": "1.0.0", "definition": {"steps": [{"id": "a", "params": '
            '{"page_token": "***"}}]}}')
    refused = cli(home, "POST", "/workflows/wf_1/source-edits", "--write", "--data", "-",
                  stdin=body)
    assert refused.returncode == 2
    assert "definition.steps[0].params.page_token" in refused.stderr
    assert fake.paths("POST").count("/api/workflows/wf_1/source-edits") == 0




# ── Windows: the 0600 rule on the access list (#3385) ────────────────────────

acl = api.private_file
USER = "S-1-5-21-1-2-3-1001"
LOGON = "S-1-5-5-0-123456"


@pytest.mark.parametrize("aces,ok", [
    ([(0, 0, USER), (0, 0, "S-1-5-18"), (0, 0, "S-1-5-32-544")], True),   # usual home folder
    ([(0, 0, USER), (0, 0x08, "S-1-3-0")], True),                         # inherit-only entry
    ([(0, 0, USER), (1, 0, "S-1-1-0")], True),                            # a deny entry
    ([(0, 0, USER), (0, 0, "S-1-5-32-545")], False),                      # Users can read
    ([(0, 0, USER), (0, 0, "S-1-1-0")], False),                           # Everyone
    ([(0, 0, "S-1-5-21-1-2-3-1002")], False),                             # another account
    ([(0, 0, USER), (5, 0, None)], False),                                # unread entry type
    (None, False),                                                        # no access list
    ([(0, 0, USER), (0, 0, LOGON)], True),               # own logon session (agent, #3389)
    ([(0, 0, USER), (0, 0, "S-1-5-5-0-999")], False),    # another logon session
])
def test_windows_access_list_rule(aces, ok):
    assert (acl.acl_problem(aces, {USER, LOGON})[0] is None) is ok


def test_windows_hint_removes_the_entries_set_on_the_file_itself():
    # /grant:r leaves an explicit entry in place (seen on Windows 11, #3389): name it.
    why, others = acl.acl_problem([(0, 0, USER), (0, 0, "S-1-5-5-0-999")], {USER})
    assert others == ["S-1-5-5-0-999"]
    hint = acl.fix_hint(Path("C:/x/.env.ci"), folder=False, remove=others)
    assert hint.endswith('"%USERNAME%:F" /remove *S-1-5-5-0-999')


def test_the_token_cache_is_restricted_before_the_token_is_written(home, monkeypatch):
    seen = []
    monkeypatch.setattr(api.private_file, "restrict",
                        lambda p: seen.append((p.name, p.read_text(encoding="utf-8"))))
    path = home / ".config" / "agentos-api" / "ci.token.json"
    api._write_cache(path, "https://x.test", {"access_token": "t", "expires_in": 60})
    assert seen and seen[0][1] == ""          # empty when the access list is set
    assert path.is_file()


def test_windows_profile_is_checked_on_the_access_list(home, monkeypatch):
    # stat says 0666 on Windows for every file: the mode bits are not read there,
    # the access list decides, and an unreadable or shared one is refused.
    path = home / "wide.env"
    path.write_text("x=1\n", encoding="utf-8")
    path.chmod(0o666)
    monkeypatch.setattr(api.private_file, "WINDOWS", True)
    monkeypatch.setattr(api.private_file, "private_problem", lambda p: (None, []))
    api._assert_private(path, "profile file")
    monkeypatch.setattr(api.private_file, "private_problem",
                        lambda p: ("other accounts can open it (S-1-5-32-545)",
                                   ["S-1-5-32-545"]))
    with pytest.raises(api.Refused, match=r"icacls .* /remove \*S-1-5-32-545"):
        api._assert_private(path, "profile file")
    monkeypatch.setattr(api.private_file, "WINDOWS", False)
    with pytest.raises(api.Refused, match="0600"):
        api._assert_private(path, "profile file")


# ── the profile beside the skill (#3388) ─────────────────────────────────────

def test_profile_in_the_skill_folder_wins_and_keeps_its_cache_beside_it(tmp_path):
    skill, home_dir = tmp_path / "skill", tmp_path / "home"
    skill.mkdir()
    assert api.private_file.locate("ci", skill, home_dir) == (home_dir / "ci.env",
                                                              home_dir / "ci.token.json")
    (skill / ".env.ci").write_text("x=1\n", encoding="utf-8")
    assert api.private_file.locate("ci", skill, home_dir) == (skill / ".env.ci",
                                                              skill / ".env.ci.token.json")


def test_cli_reads_the_profile_from_the_skill_folder(home, fake, tmp_path):
    env = SCRIPT.parent.parent / ".env.ci"
    env.write_text(f"AGENTOS_URL={fake.url}\nAGENTOS_USERNAME={USERNAME}\n"
                   f"AGENTOS_PASSWORD={PASSWORD}\nAGENTOS_TIER=ci\n", encoding="utf-8")
    try:
        env.chmod(0o644)
        out = cli(home, "--whoami")
        assert out.returncode == 2 and "chmod 600" in out.stderr   # still must be private
        env.chmod(0o600)
        out = cli(home, "--whoami")
        assert out.returncode == 0, out.stderr
        assert (SCRIPT.parent.parent / ".env.ci.token.json").is_file()
        assert not cache_file(home).exists()
    finally:
        env.unlink()
        (SCRIPT.parent.parent / ".env.ci.token.json").unlink(missing_ok=True)


def test_git_ignores_the_profile_in_the_skill_folder():
    ignore = (SKILL / ".gitignore").read_text(encoding="utf-8").split()
    assert ".env.*" in ignore and "!env.example" in ignore
