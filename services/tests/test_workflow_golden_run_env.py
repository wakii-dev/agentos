"""W3-fix2 — the workflow golden runner reads its login password through the config
home (``config_tunables.get_kb_eval_auth_env``), not ``os.environ`` (rules §6.3).

The single-config-home guards (``test_sot_guard`` / ``test_config_sot_p5_clean``) are
the red-on-revert check for the raw read itself; this pins that the env-var NAME the
runbooks use still works end to end.
"""
from __future__ import annotations

from services.api import config_tunables as tun
from services.runtime.ai.eval import kb_eval_auth
from services.runtime.ai.eval import workflow_golden_run as run


def test_config_home_reads_the_same_env_name_the_auth_rule_documents():
    assert tun.KB_EVAL_PASSWORD_ENV == kb_eval_auth.PASSWORD_ENV


def test_password_from_env_reaches_the_runner_via_config(monkeypatch):
    seen: dict[str, object] = {}

    def fake_resolve(base_url, cli_password, env):
        seen["env"] = dict(env)
        raise ValueError("stop here")  # main() returns 2 before any side effect

    monkeypatch.setenv("KB_CHECK_PASSWORD", "from-env")
    monkeypatch.setattr(run, "resolve_password", fake_resolve)
    assert run.main(["--golden", "x.jsonl", "--out", "never",
                     "--base-url", "https://factory.example.com/api"]) == 2
    assert seen["env"] == {"KB_CHECK_PASSWORD": "from-env"}


def test_unset_env_is_empty_not_defaulted(monkeypatch):
    monkeypatch.delenv("KB_CHECK_PASSWORD", raising=False)
    assert tun.get_kb_eval_auth_env() == {"KB_CHECK_PASSWORD": ""}


# ── #1567: a shared sandbox gives every account its OWN password (dev EKS) ──────────────

import asyncio  # noqa: E402
import json  # noqa: E402

import httpx  # noqa: E402
import pytest  # noqa: E402


def _write(tmp_path, data, mode=0o600):
    path = tmp_path / "accounts.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    path.chmod(mode)
    return path


def test_password_file_reads_both_account_shapes(tmp_path):
    flat = _write(tmp_path, {"e2e.finance.lead": "p1"})
    assert kb_eval_auth.load_password_file(flat) == {"e2e.finance.lead": "p1"}
    nested = _write(tmp_path, {"users": {
        "finance.lead": {"username": "e2e.finance.lead", "password": "p1"},
        "finance.approver": {"password": "p2"}}})
    assert kb_eval_auth.load_password_file(nested) == {
        "e2e.finance.lead": "p1", "finance.approver": "p2"}


@pytest.mark.parametrize("data", [[], {"users": {"a": {"username": "a"}}}, {"a": ""}])
def test_password_file_refuses_other_shapes(tmp_path, data):
    with pytest.raises(ValueError):
        kb_eval_auth.load_password_file(_write(tmp_path, data))


def test_password_file_refuses_group_readable(tmp_path):
    with pytest.raises(ValueError, match="chmod 600"):
        kb_eval_auth.load_password_file(_write(tmp_path, {"a": "p"}, mode=0o644))


def test_each_account_logs_in_with_its_own_password():
    sent: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"access_token": "t"})

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            client = run.PlatformClient(http, "https://sandbox.example.com/api",
                                        {"lead": "p1", "approver": "p2"})
            await client._login("lead")
            await client._login("approver")
            with pytest.raises(RuntimeError, match="no account 'stranger'"):
                await client._login("stranger")

    asyncio.run(go())
    assert sent == [{"username": "lead", "password": "p1"},
                    {"username": "approver", "password": "p2"}]


def test_password_file_wins_over_the_env_and_needs_no_local_host(tmp_path, monkeypatch):
    path = _write(tmp_path, {"lead": "p1"})
    seen: dict[str, object] = {}

    def fake_execute(*_a, **kw):
        seen["password"], seen["insecure_tls"] = kw["password"], kw["insecure_tls"]
        return {"completed": 0, "stopped_on_budget": False, "elapsed_s": 0.0}

    async def fake(*a, **kw):
        return fake_execute(*a, **kw)

    golden = tmp_path / "g.jsonl"
    golden.write_text(json.dumps({"golden_config": {
        "workflow_id": "wf_x", "users": {"requester": "lead"},
        "mock_servers": {"m": "http://m"}}}) + "\n" + json.dumps({
            "id": "c1", "kind": "k", "trigger": {"type": "run", "inputs": {}},
            "as_user": "requester", "expect": {
                "decisions": {"run.status": "succeeded"},
                "evidence": [{"conclusion": "run.status", "tools": ["m.t"]}]}}) + "\n",
        encoding="utf-8")
    monkeypatch.setenv("KB_CHECK_PASSWORD", "from-env")
    monkeypatch.setattr(run, "execute", fake)
    rc = run.main(["--golden", str(golden), "--out", str(tmp_path / "out"),
                   "--base-url", "https://sandbox.example.com/api",
                   "--password-file", str(path), "--insecure-tls"], mocks=object())
    assert rc == 0
    assert seen == {"password": {"lead": "p1"}, "insecure_tls": True}
