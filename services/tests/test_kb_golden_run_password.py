"""R-11 — the golden runner may not try ``demo`` against a real host, and may not
measure a real deployment under the wrong identity.

No server and no model: every test here either calls the pure resolution rule or
runs ``kb_golden_run.main`` on a path that returns BEFORE the first request
(refused credential, or a run whose only conversation is already in
``results.jsonl``). What this pins:

* the refusal itself — a non-local host with no password raises, and ``main``
  turns that into exit 2 *before* it creates the run dir (red when the guard is
  removed, and red again if the guard moves below the first side effect);
* that ``--password`` carries NO default any more: pointing the runner at a
  remote host without one must fail, not silently log in as ``demo``;
* that the rule exists ONCE — ``kb_golden_run``, ``kb_release_check`` and
  ``kb_eval_auth`` must hand back the SAME function object, so a second copy of
  "what counts as local" cannot drift back in;
* that a run without ``--user-for`` says so loudly: the golden file's own
  accounts carry no ``departments`` claim (only ``finance.approver`` does), so a
  silent run measures ask-backs a real employee never sees.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.ai.eval import kb_eval_auth as auth
from services.runtime.ai.eval import kb_golden_run as runner
from services.runtime.ai.eval import kb_release_check as rc

LOCAL_BASE = "https://agentops.test/api"
LOCALHOST_BASE = "https://localhost:8443/api"
#: The CI ingress — a REAL deployment with real accounts, not a self-signed host.
REMOTE_BASE = "https://kb.example.com/api"  # any shared, non-local host

_CONV = {"id": "g_000001", "kind": "direct", "tenant": "fptshop",
         "turns": [{"user": "Định mức công tác phí là bao nhiêu?"}]}


def _golden(tmp_path: Path) -> Path:
    path = tmp_path / "conversations.jsonl"
    path.write_text(json.dumps(_CONV, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def _already_done(out_dir: Path) -> Path:
    """A run dir whose only conversation is finished ⇒ ``main`` prints its banner
    and returns 0 without opening a connection."""
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.jsonl").write_text(
        json.dumps({"id": _CONV["id"], "turns": []}) + "\n", encoding="utf-8")
    return out_dir


# ── the rule (pure, no process env) ─────────────────────────────────────────


def test_password_cli_wins_over_env():
    assert runner.resolve_password(REMOTE_BASE, "from-cli",
                                   {auth.PASSWORD_ENV: "from-env"}) == "from-cli"


def test_password_from_env_for_a_remote_host():
    assert runner.resolve_password(REMOTE_BASE, None,
                                   {auth.PASSWORD_ENV: "from-env"}) == "from-env"


@pytest.mark.parametrize("base", [LOCAL_BASE, LOCALHOST_BASE])
def test_password_defaults_only_on_a_local_dev_host(base):
    assert runner.resolve_password(base, None, {}) == auth.LOCAL_DEV_PASSWORD


def test_password_refused_for_a_remote_host_without_one():
    with pytest.raises(ValueError, match="no password for non-local host"):
        runner.resolve_password(REMOTE_BASE, None, {})


def test_password_refusal_names_the_env_var_and_blank_env_is_not_a_password():
    """A whitespace-only env var is "no password", not an empty credential."""
    with pytest.raises(ValueError, match=auth.PASSWORD_ENV):
        runner.resolve_password(REMOTE_BASE, None, {auth.PASSWORD_ENV: "   "})


# ── one rule, every runner (no second copy) ─────────────────────────────────


def test_every_runner_shares_one_password_rule():
    assert runner.resolve_password is auth.resolve_password
    assert rc.resolve_password is auth.resolve_password
    assert rc.PASSWORD_ENV == auth.PASSWORD_ENV == "KB_CHECK_PASSWORD"
    assert rc.LOCAL_DEV_PASSWORD == auth.LOCAL_DEV_PASSWORD


def test_one_host_allowlist_behind_tls_and_the_password_default():
    """"TLS off" and "a password may default" must never disagree about local."""
    assert runner.tls_verify_for is auth.tls_verify_for
    for base in (LOCAL_BASE, LOCALHOST_BASE):
        assert auth.is_local_dev_host(base) is True
        assert runner.tls_verify_for(base) is False
    assert auth.is_local_dev_host(REMOTE_BASE) is False
    assert runner.tls_verify_for(REMOTE_BASE) is True


# ── the CLI contract ────────────────────────────────────────────────────────


def test_the_cli_no_longer_defaults_the_demo_password(monkeypatch, capsys, tmp_path):
    """The whole point of R-11: a remote host with no credential must FAIL.

    If ``--password`` ever defaults to ``demo`` again, resolution succeeds and
    this run walks past the guard into the golden file / run dir.
    """
    monkeypatch.delenv(auth.PASSWORD_ENV, raising=False)
    out = tmp_path / "run"
    code = runner.main(["--base-url", REMOTE_BASE, "--out", str(out),
                        "--golden", str(_golden(tmp_path))])
    assert code == 2
    err = capsys.readouterr().err
    assert "no password for non-local host" in err
    # The refusal must tell the operator BOTH ways in (it names 'demo' only to
    # say the default is local-only — that is documentation, not a credential).
    assert "--password" in err and auth.PASSWORD_ENV in err
    assert not out.exists(), "must refuse BEFORE creating the run dir"


def test_the_cli_source_does_not_default_the_shared_constant():
    """The spec's grep gate, as a test: ``--password`` must not be wired to the
    demo constant (the alias survives only for ``kb_load_test``, TD-0518)."""
    source = Path(runner.__file__).read_text(encoding="utf-8")
    assert "default=DEFAULT_PASSWORD" not in source
    assert "default=LOCAL_DEV_PASSWORD" not in source


def test_env_password_lets_a_remote_run_start(monkeypatch, capsys, tmp_path):
    """Preferred path on a shared host: the credential comes from the env, never
    from ``argv`` (``ps``-readable)."""
    monkeypatch.setenv(auth.PASSWORD_ENV, "not-a-real-password")
    out = _already_done(tmp_path / "run")
    code = runner.main(["--base-url", REMOTE_BASE, "--out", str(out),
                        "--golden", str(_golden(tmp_path)),
                        "--user-for", "fptshop=finance.approver"])
    assert code == 0
    err = capsys.readouterr().err
    assert "no password" not in err
    assert "not-a-real-password" not in err, "never echo the credential"


def test_local_host_still_runs_on_the_seeded_demo_password(monkeypatch, capsys,
                                                           tmp_path):
    monkeypatch.delenv(auth.PASSWORD_ENV, raising=False)
    out = _already_done(tmp_path / "run")
    code = runner.main(["--base-url", LOCAL_BASE, "--out", str(out),
                        "--golden", str(_golden(tmp_path)),
                        "--user-for", "fptshop=finance.approver"])
    assert code == 0
    assert "ERROR" not in capsys.readouterr().err


# ── identity (R-11, second half) ────────────────────────────────────────────


def test_a_run_without_user_for_warns_about_the_missing_claim(monkeypatch, capsys,
                                                             tmp_path):
    monkeypatch.delenv(auth.PASSWORD_ENV, raising=False)
    out = _already_done(tmp_path / "run")
    code = runner.main(["--base-url", LOCAL_BASE, "--out", str(out),
                        "--golden", str(_golden(tmp_path))])
    assert code == 0
    err = capsys.readouterr().err
    assert "WARNING: no --user-for" in err
    assert "departments" in err and "finance.approver" in err


def test_user_for_is_logged_and_replaces_the_golden_identity(monkeypatch, capsys,
                                                             tmp_path):
    monkeypatch.delenv(auth.PASSWORD_ENV, raising=False)
    out = _already_done(tmp_path / "run")
    code = runner.main(["--base-url", LOCAL_BASE, "--out", str(out),
                        "--golden", str(_golden(tmp_path)),
                        "--user-for", "fptshop=finance.approver"])
    assert code == 0
    err = capsys.readouterr().err
    assert "identity override: {'fptshop': 'finance.approver'}" in err
    assert "WARNING: no --user-for" not in err
    # The identity the run actually used, resolved the same way the worker does.
    assert runner.resolve_user(_CONV, {"fptshop": "finance.approver"}) == \
        "finance.approver"
    assert runner.resolve_user(_CONV, {}) == "finance.lead", (
        "without the override the golden file's own account is used — the one "
        "with no departments claim")
