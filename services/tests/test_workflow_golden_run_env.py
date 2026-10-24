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
