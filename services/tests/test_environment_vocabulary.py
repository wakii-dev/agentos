"""One deployment-environment vocabulary for every security decision (TD-0126 / TD-0110).

A 2026-07-27 audit found ``AGENTOPS_ENVIRONMENT`` classified by two independent tuples:
the dev-auth fail-safe blocked ``("production", "staging")`` while the browser TLS policy
treated ``("production", "prod")`` as production. The measured consequence was
``AGENTOPS_ENVIRONMENT=prod`` refusing the TLS bypass (correct) while leaving
``DEV_AUTH=True`` (a P0 shape — dev auth in a production-like environment). Nothing was
exposed because all nine Helm values files say ``production``, but a typo or a new tier was
one edit away.

The vocabulary now lives in the config owner and the dev-auth guard is an ALLOWLIST, so an
unrecognised name refuses instead of qualifying. This file pins the whole table — both
decisions, every name — because the bug was not in either decision alone but in the two of
them disagreeing.
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]

from services.api.config_infra import (  # noqa: E402
    CI_ENVIRONMENTS,
    DEVELOPMENT_ENVIRONMENTS,
    PRODUCTION_ENVIRONMENTS,
    STAGING_ENVIRONMENTS,
    TLS_BYPASS_ENVIRONMENTS,
    classify_environment,
    dev_auth_allowed,
    is_ci_environment,
    is_production_environment,
    resolve_dev_auth,
)

# environment value -> (classification, dev auth may be enabled, TLS bypass honoured)
TRUTH_TABLE: tuple[tuple[str, str, bool, bool], ...] = (
    ("production", "production", False, False),
    ("prod", "production", False, False),
    ("PRODUCTION", "production", False, False),
    ("  prod  ", "production", False, False),
    ("staging", "staging", False, False),
    ("stage", "staging", False, False),
    ("uat", "staging", False, True),
    ("preprod", "staging", False, False),
    ("pre-prod", "staging", False, False),
    ("ci", "ci", False, True),
    ("CI", "ci", False, True),
    ("development", "development", True, False),
    ("dev", "development", True, False),
    ("local", "development", True, False),
    ("test", "development", True, False),
    # Everything unrecognised — typos, new tiers, an explicitly empty value — is untrusted.
    ("producton", "unknown", False, False),
    ("prd", "unknown", False, False),
    ("staging-2", "unknown", False, False),
    ("", "unknown", False, False),
    ("   ", "unknown", False, False),
    ("weird", "unknown", False, False),
)


@pytest.mark.parametrize("value,expected,_dev,_tls", TRUTH_TABLE)
def test_classification_is_stable_and_normalised(value, expected, _dev, _tls):
    assert classify_environment(value) == expected


@pytest.mark.parametrize("value,expected,dev,_tls", TRUTH_TABLE)
def test_dev_auth_is_allowed_only_in_a_development_tier(value, expected, dev, _tls):
    assert dev_auth_allowed(value) is dev
    if not dev:
        # The point of the inversion: refusing is the DEFAULT, not a special case.
        assert classify_environment(value) != "development"


@pytest.mark.parametrize("value,expected,_dev,_tls", TRUTH_TABLE)
def test_production_and_ci_predicates_agree_with_the_classification(
    value, expected, _dev, _tls
):
    assert is_production_environment(value) is (expected == "production")
    assert is_ci_environment(value) is (expected == "ci")


@pytest.mark.parametrize("value,expected,_dev,tls", TRUTH_TABLE)
def test_the_tls_column_of_the_table_is_actually_asserted(value, expected, _dev, tls):
    """The commit claimed BOTH decisions were pinned; the TLS column was decorative until
    this test existed (2026-07-27 review finding). Runs in a subprocess for the same
    isolation reason as the dev-auth guard."""
    env = dict(
        os.environ,
        AGENTOPS_ENVIRONMENT=value,
        AGENTOPS_BROWSER_IGNORE_HTTPS_ERRORS="true",
    )
    result = subprocess.run(
        [sys.executable, "-c",
         "from services.runtime.browser_context_opts import apply_tls_opts;"
         "print(apply_tls_opts({}).get('ignore_https_errors', False))"],
        capture_output=True, text=True, env=env, cwd=str(ROOT),
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == str(tls), f"{value!r} expected bypass={tls}"


def test_ci_is_not_a_development_tier():
    """The CI cluster is production-like and holds real secrets (TD-0110)."""
    assert dev_auth_allowed("ci") is False
    assert "ci" not in DEVELOPMENT_ENVIRONMENTS


def test_the_tiers_are_disjoint():
    """A name may not belong to two tiers — that is how the two vocabularies drifted."""
    groups = {
        "production": set(PRODUCTION_ENVIRONMENTS),
        "staging": set(STAGING_ENVIRONMENTS),
        "ci": set(CI_ENVIRONMENTS),
        "development": set(DEVELOPMENT_ENVIRONMENTS),
    }
    seen: dict[str, str] = {}
    for tier, names in groups.items():
        for name in names:
            assert name not in seen, f"{name!r} is in both {seen.get(name)} and {tier}"
            seen[name] = tier


def test_the_tls_policy_does_not_own_a_second_vocabulary():
    """``browser_context_opts`` must READ the shared tuples, not declare its own."""
    from services.api import config_infra
    from services.runtime import browser_context_opts

    assert browser_context_opts.PRODUCTION_ENVIRONMENTS is config_infra.PRODUCTION_ENVIRONMENTS
    assert browser_context_opts.BYPASS_ENVIRONMENTS is config_infra.TLS_BYPASS_ENVIRONMENTS


@pytest.mark.parametrize("value,expected,_dev,tls", TRUTH_TABLE)
def test_the_tls_decision_matches_the_table(monkeypatch, value, expected, _dev, tls):
    """The FOURTH column, asserted — not documentation.

    Reviewed 2026-07-27: the table claimed to pin both decisions but only the dev-auth
    column was ever checked, so a change to ``BYPASS_ENVIRONMENTS`` could widen the bypass
    for a name listed here as refusing and this file would stay green.
    """
    from services.runtime.browser_context_opts import apply_tls_opts, resolve_tls_policy

    monkeypatch.setenv("AGENTOPS_BROWSER_IGNORE_HTTPS_ERRORS", "true")  # worst case: asked for
    monkeypatch.setenv("AGENTOPS_ENVIRONMENT", value)
    assert resolve_tls_policy().bypass is tls
    # The kwargs the caller actually receives, not just the decision object.
    assert apply_tls_opts().get("ignore_https_errors", False) is tls


def _guard_in_a_fresh_process(environment: str | None, dev_auth: str = "1") -> str:
    """Import ``config.py`` in a SUBPROCESS and report the resulting DEV_AUTH.

    A subprocess, not a re-import: the first version of this test deleted
    ``services.api.config*`` from ``sys.modules`` and re-imported it, which handed every later
    test in the same worker a different module object. Three unrelated suites failed
    (a store singleton and a patched writer held the stale instance). Isolation belongs in a
    process boundary, not in sys.modules surgery.
    """
    env = dict(os.environ, AGENTOPS_DEV_AUTH=dev_auth)
    if environment is None:
        env.pop("AGENTOPS_ENVIRONMENT", None)
    else:
        env["AGENTOPS_ENVIRONMENT"] = environment
    result = subprocess.run(
        [sys.executable, "-c", "import services.api.config as c; print(c.DEV_AUTH)"],
        capture_output=True, text=True, env=env, cwd=str(ROOT),
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


@pytest.mark.parametrize("value,expected,dev,tls", TRUTH_TABLE)
def test_the_module_level_guard_matches_the_table(value, expected, dev, tls):
    """End to end, in a clean interpreter: the guard that actually runs must follow the rule."""
    assert _guard_in_a_fresh_process(value) == str(dev), f"{value!r} classified {expected}"


def test_the_pure_rule_matches_the_table():
    """The same decision as a function — this is what the guard now calls."""
    for value, _expected, dev, _tls in TRUTH_TABLE:
        assert resolve_dev_auth(True, value) is dev, value
        assert resolve_dev_auth(False, value) is False, value


def test_an_unset_variable_keeps_local_development_working():
    """Denying an unset variable would be "safer" in the abstract and would break every local
    login, because nothing in the local flow sets AGENTOPS_ENVIRONMENT."""
    assert resolve_dev_auth(True, None) is True
    assert _guard_in_a_fresh_process(None) == "True"


def test_dev_auth_off_stays_off_everywhere():
    """The rule may only ever turn dev auth OFF, never on."""
    for value in ("development", "production", "ci", "nonsense", None):
        assert resolve_dev_auth(False, value) is False
    assert _guard_in_a_fresh_process("development", dev_auth="0") == "False"


# ── TD-0112 [P2]: the Settings object itself yields ONE canonical environment ──
# The vocabulary above (classify/resolve/guard) already normalised INSIDE each
# security decision. TD-0112 pushes the normalisation up to the source so EVERY
# consumer that reads ``settings.environment`` — not only the dev-auth guard —
# sees the same trimmed + lower-cased value. Pins both settings surfaces: the
# pydantic ``@field_validator`` and the pydantic-missing ``_Fallback``.

@pytest.mark.parametrize(
    "raw,canonical",
    [
        (" PROD ", "prod"),
        ("PRODUCTION", "production"),
        ("  CI  ", "ci"),
        ("Development", "development"),
        ("uAt", "uat"),
    ],
)
def test_settings_environment_is_normalised_by_the_field_validator(raw, canonical):
    """A provided ``environment`` is stripped + lower-cased by the before-validator."""
    from services.api.config import Settings

    assert Settings(environment=raw).environment == canonical


def test_settings_environment_default_is_untouched():
    """Before-validators do not run on defaults, so the unset default is identical."""
    from services.api.config import Settings

    assert Settings().environment == "development"


def test_fallback_environment_is_also_normalised():
    """The pydantic-missing ``_Fallback`` mirrors the same strip+lower (read at import
    time), verified in a fresh process so the env is set BEFORE the class body runs."""
    env = dict(os.environ, AGENTOPS_ENVIRONMENT=" PROD ")
    result = subprocess.run(
        [sys.executable, "-c",
         "import services.api.config_fallback as f; print(f._Fallback().environment)"],
        capture_output=True, text=True, env=env, cwd=str(ROOT),
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "prod"


def test_this_module_does_not_mutate_sys_modules():
    """Anti-recurrence: a test that re-imports the config poisons its whole worker.

    Checked over the PARSED code, not the text — the prose above deliberately names
    ``sys.modules`` to explain why it is not used, and a grep-based guard would flag itself.
    """
    import ast

    tree = ast.parse(pathlib.Path(__file__).read_text(encoding="utf-8"))
    touched = {
        f"{node.value.id}.{node.attr}"
        for node in ast.walk(tree)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
    }
    assert "sys.modules" not in touched, "isolation belongs in a process boundary"
    imported = {
        alias.name.split(".")[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    }
    assert "importlib" not in imported
