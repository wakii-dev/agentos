"""TD-1201: the golden runner's BFF OIDC transport, against a fake BFF + Keycloak.

``httpx.MockTransport`` plays both servers the way the real ones answer
(``services/bff/src/oidcRoutes.ts`` / ``cookies.ts`` / ``csrf.ts`` / ``proxy.ts`` and
Keycloak's ``kc-form-login`` page), so the tests pin what each side actually speaks:
the redirect chain, the cookie names, the double-submit header and ``Origin``. The real
end-to-end proof is the kind smoke run (``--transport bff --limit 2``) in the handoff.

No cluster, no model, no real waiting.
"""
from __future__ import annotations

import asyncio
import json
from urllib.parse import parse_qs

import httpx
import pytest

from services.runtime.ai.eval import kb_golden_run as runner
from services.runtime.ai.eval import kb_golden_transport_bff as bff

BASE = "https://agentos.test:8443/api"
ORIGIN = "https://agentos.test:8443"
FORM = ('<html><form id="kc-form-login" class="pf" onsubmit="x" '
        'action="https://agentos.test:8443/auth/realms/agentos/login-actions/'
        'authenticate?session_code=S&amp;execution=E&amp;tab_id=T" method="post">'
        '<input name="username"/><input name="password"/></form></html>')
DONE = {"verdict": "answered", "tier": "T2", "reply": "12 ngày",
        "citations": [{"title": "Quy định"}], "conversation_id": "c1"}


class FakeBff:
    """BFF + Keycloak. ``password`` is the only one Keycloak accepts."""

    def __init__(self, *, password: str = "pw", expire_after: int | None = None):
        self.password = password
        self.sessions: dict[str, str] = {}   # sid → user
        self.seen: list[httpx.Request] = []
        self.chat_bodies: list[dict] = []
        self.ended: list[str] = []           # sids whose IdP session /oidc/start ended
        self._expire_after = expire_after
        self._n = 0

    @staticmethod
    def _cookies(request: httpx.Request) -> dict[str, str]:
        raw = request.headers.get("cookie", "")
        return dict(p.strip().split("=", 1) for p in raw.split(";") if "=" in p)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        path, cookies = request.url.path, self._cookies(request)
        if path == "/bff/auth/oidc/start":
            if "__Host-agentos_session" in cookies:
                self.ended.append(cookies["__Host-agentos_session"])
            return httpx.Response(302, headers={
                "location": f"{ORIGIN}/auth/realms/agentos/protocol/openid-connect/auth?x=1",
                "set-cookie": "__Host-agentos_oidc_tx=tx1; Path=/; HttpOnly; Secure"})
        if path.endswith("/openid-connect/auth"):
            return httpx.Response(200, text=FORM, headers={
                "set-cookie": "AUTH_SESSION_ID=kc1; Path=/auth/realms/agentos/"})
        if path.endswith("/login-actions/authenticate"):
            assert request.url.params["execution"] == "E"  # &amp; was unescaped
            assert cookies.get("AUTH_SESSION_ID") == "kc1"
            form = parse_qs(request.content.decode())
            if form["password"] != [self.password]:
                return httpx.Response(200, text=FORM)
            user = form["username"][0]
            return httpx.Response(302, headers={
                "location": f"{ORIGIN}/bff/auth/callback?code=code-{user}&state=s"})
        if path == "/bff/auth/callback":
            assert cookies.get("__Host-agentos_oidc_tx") == "tx1"
            user = request.url.params["code"].removeprefix("code-")
            sid = f"sid-{user}-{len(self.sessions)}"
            self.sessions[sid] = user
            return httpx.Response(302, headers=[  # several Set-Cookie, as the BFF sends
                ("location", "/"),
                ("set-cookie", "__Host-agentos_oidc_tx=; Max-Age=0; Path=/"),
                ("set-cookie", f"__Host-agentos_session={sid}; Path=/; HttpOnly; Secure"),
                ("set-cookie", f"__Host-agentos_csrf=csrf-{sid}; Path=/; Secure")])
        if path == "/":
            return httpx.Response(200, text="<html>portal</html>")
        if path == "/bff/api/kb/chat-switch/notice":
            if cookies.get("__Host-agentos_session") not in self.sessions:
                return httpx.Response(401)
            return httpx.Response(200, json={"state": "on"})
        if path == "/bff/api/kb/chat":
            return self._chat(request, cookies)
        return httpx.Response(404)

    def _chat(self, request: httpx.Request, cookies: dict[str, str]) -> httpx.Response:
        sid = cookies.get("__Host-agentos_session")
        if sid not in self.sessions:
            return httpx.Response(401, json={"error": "unauthenticated"})
        self._n += 1
        if self._expire_after is not None and self._n == self._expire_after + 1:
            del self.sessions[sid]
            return httpx.Response(401, json={"error": "session_expired"})
        if request.headers.get("x-csrf-token") != f"csrf-{sid}" \
                or request.headers.get("origin") != ORIGIN:
            return httpx.Response(403, json={"error": "forbidden"})
        self.chat_bodies.append({**json.loads(request.content), "user": self.sessions[sid]})
        body = f"event: done\ndata: {json.dumps(DONE)}\n\n".encode()
        return httpx.Response(200, content=body,
                              headers={"content-type": "text/event-stream"})


def _run(fake: FakeBff, coro_fn):
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(fake)) as http:
            client = bff.BffKbChatClient(http, BASE, fake.password)
            return await coro_fn(client)
    return asyncio.run(go())


def test_login_form_action_is_found_and_unescaped():
    action = bff.login_form_action(FORM)
    assert action is not None and "&amp;" not in action and "execution=E" in action
    assert bff.login_form_action("<html><form id='other'></form></html>") is None


def test_bff_turn_goes_through_oidc_login_and_carries_cookie_csrf_origin():
    fake = FakeBff()
    observed = _run(fake, lambda c: c.ask("finance.lead", "Phép năm?",
                                          conversation_id=None))
    # Same record shape as the ROPC lane: the runner's parser folded the frames.
    assert observed["done"] == DONE and observed["error"] is None
    assert fake.chat_bodies == [{"message": "Phép năm?", "user": "finance.lead"}]
    chat = [r for r in fake.seen if r.url.path == "/bff/api/kb/chat"][0]
    assert "authorization" not in chat.headers  # cookie auth, not Bearer
    assert chat.headers["accept"] == "text/event-stream"


def test_sessions_are_per_user_and_never_cross():
    """A second user's /oidc/start must not carry the first user's session cookie —
    the BFF would end that user's IdP session (``endBrowserIdpSessions``)."""
    fake = FakeBff()

    async def two(client):
        await client.ask("finance.lead", "a", conversation_id=None)
        await client.ask("admin.platform", "b", conversation_id=None)
        await client.ask("finance.lead", "c", conversation_id="c1")

    _run(fake, two)
    assert fake.ended == []
    assert [b["user"] for b in fake.chat_bodies] == ["finance.lead", "admin.platform",
                                                    "finance.lead"]
    assert fake.chat_bodies[2]["conversation_id"] == "c1"
    starts = [r for r in fake.seen if r.url.path == "/bff/auth/oidc/start"]
    assert len(starts) == 2  # one login per user, then cached


def test_an_expired_session_logs_in_again_once():
    fake = FakeBff(expire_after=1)

    async def two(client):
        await client.ask("finance.lead", "a", conversation_id=None)
        return await client.ask("finance.lead", "b", conversation_id=None)

    observed = _run(fake, two)
    assert observed["done"] == DONE
    assert len([r for r in fake.seen if r.url.path == "/bff/auth/oidc/start"]) == 2


def test_refused_credentials_fail_loud_without_the_password():
    fake = FakeBff(password="right")

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(fake)) as http:
            client = bff.BffKbChatClient(http, BASE, "wrong-secret")
            await client.ask("finance.lead", "a", conversation_id=None)

    with pytest.raises(bff.BffLoginError) as exc:
        asyncio.run(go())
    assert "refused" in str(exc.value) and "wrong-secret" not in str(exc.value)


def test_no_session_cookie_after_callback_fails_loud():
    class NoTenant(FakeBff):
        def __call__(self, request):
            if request.url.path == "/bff/auth/callback":
                return httpx.Response(302, headers={"location": "/login?error=no_tenant"})
            return super().__call__(request)

    fake = NoTenant()
    with pytest.raises(bff.BffLoginError, match="no_tenant"):
        _run(fake, lambda c: c.ask("finance.lead", "a", conversation_id=None))


def test_preflight_reads_the_kill_switch_through_the_bff_as_that_user():
    from services.runtime.ai.eval.kb_golden_switch import assert_answering

    fake = FakeBff()

    async def go(client):
        http, base, token = client.preflight()
        assert base == f"{ORIGIN}/bff/api"
        await assert_answering(http, base, {"fptshop": "finance.lead"}, token)

    _run(fake, go)
    notice = [r for r in fake.seen if r.url.path == "/bff/api/kb/chat-switch/notice"]
    assert len(notice) == 1 and "agentos_session=sid-finance.lead" in notice[0].headers["cookie"]


def test_cli_flag_selects_the_transport_and_defaults_to_ropc(tmp_path, monkeypatch):
    assert runner.TRANSPORTS == {"ropc": runner.KbChatClient, "bff": bff.BffKbChatClient}
    golden = tmp_path / "g.jsonl"
    golden.write_text(json.dumps({"id": "g1", "kind": "direct", "tenant": "fptshop",
                                  "turns": [{"user": "q"}]}) + "\n", encoding="utf-8")
    seen: list[str] = []

    async def fake_execute(pending, **kwargs):
        seen.append(kwargs["transport_kind"])
        return {"completed": len(pending)}

    monkeypatch.setattr(runner, "execute", fake_execute)
    for extra in ([], ["--transport", "bff"]):
        out = tmp_path / f"run{len(seen)}"
        assert runner.main(["--golden", str(golden), "--out", str(out), *extra]) == 0
        assert json.loads((out / "run.json").read_text())["transport"] == seen[-1]
    assert seen == ["ropc", "bff"]
    with pytest.raises(SystemExit):
        runner.main(["--golden", str(golden), "--out", str(tmp_path), "--transport", "x"])


def test_execute_runs_a_conversation_over_the_bff(tmp_path):
    fake = FakeBff()
    conv = {"id": "g1", "kind": "direct", "tenant": "fptshop",
            "turns": [{"user": "Phép năm?"}]}
    results = tmp_path / "results.jsonl"

    real_client = httpx.AsyncClient

    def mocked(**kwargs):
        kwargs.pop("transport", None)
        return real_client(transport=httpx.MockTransport(fake), **kwargs)

    import unittest.mock as um
    with um.patch.object(runner.httpx, "AsyncClient", mocked):
        summary = asyncio.run(runner.execute(
            [conv], base_url=BASE, password="pw", concurrency=1, max_cost_usd=0,
            results_path=results, timeout=5, preflight=True, transport_kind="bff"))
    assert summary["completed"] == 1
    record = json.loads(results.read_text().strip())
    assert record["conversation_id"] == "c1" and record["turns"][0]["done"] == DONE


def test_a_redirect_to_a_third_host_fails_before_the_password_is_sent():
    """RED when ``_follow`` follows a hop outside the BFF + IdP pair again."""
    class Hijacked(FakeBff):
        def __call__(self, request):
            if request.url.path.endswith("/openid-connect/auth"):
                self.seen.append(request)
                return httpx.Response(302, headers={"location": "https://evil.example/login"})
            return super().__call__(request)

    class FarIdp(Hijacked):  # the IdP lives on its own host, as on CI
        def __call__(self, request):
            if request.url.path == "/bff/auth/oidc/start":
                self.seen.append(request)
                return httpx.Response(302, headers={
                    "location": "https://sso.example/auth/realms/a/protocol/"
                                "openid-connect/auth?x=1"})
            return super().__call__(request)

    fake = FarIdp()
    with pytest.raises(bff.BffLoginError, match="outside the BFF"):
        _run(fake, lambda c: c.ask("finance.lead", "a", conversation_id=None))
    assert not any(r.method == "POST" for r in fake.seen)
    assert "evil.example" not in {r.url.host for r in fake.seen}


def test_a_login_form_posting_to_another_origin_never_gets_the_password():
    """RED when the form ``action`` host is not checked against the login page."""
    class Phish(FakeBff):
        def __call__(self, request):
            if request.url.path.endswith("/openid-connect/auth"):
                self.seen.append(request)
                return httpx.Response(200, text=FORM.replace(
                    "https://agentos.test:8443/auth", "https://evil.example/auth"))
            return super().__call__(request)

    fake = Phish()
    with pytest.raises(bff.BffLoginError, match="another origin") as exc:
        _run(fake, lambda c: c.ask("finance.lead", "a", conversation_id=None))
    assert not any(r.method == "POST" for r in fake.seen) and "pw" not in str(exc.value)
